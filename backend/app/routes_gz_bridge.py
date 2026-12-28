"""FastAPI routes proxying Tokyo requests through signed HMAC bridge to Guangzhou ERP."""
from __future__ import annotations

import urllib.parse
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field

from .auth import require_perm, require_user, require_any_perm
from .config import settings
from .gz_bridge_client import (
    BridgeError,
    bridge_audit_summary,
    gz_fetch_supplier_asset,
    gz_get_customer,
    gz_get_quote_rules,
    gz_get_supplier_doc,
    gz_health,
    gz_search_customers,
    gz_supplier_params,
    is_bridge_configured,
    resolve_bridge_actor,
)
from .gz_third_party_lookup import smart_search_suppliers

router = APIRouter(prefix="/api/v1/gz-bridge", tags=["gz-bridge"])


class SupplierSearchPayload(BaseModel):
    q: str = ""
    doc_type: str = ""
    supplier: str = "all"
    category: str = "all"
    params: dict[str, Any] | str = Field(default_factory=dict)
    limit: int = 10


def _actor_or_403(user: dict[str, Any]) -> str:
    try:
        return resolve_bridge_actor(user)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


def _raise_bridge(exc: BridgeError) -> None:
    raise HTTPException(status_code=exc.status_code if 400 <= exc.status_code < 600 else 502, detail=exc.message)


@router.get("/health")
async def bridge_health(user: dict = Depends(require_any_perm("view_sourcing", "agent_sourcing_search", "agent_sourcing_select", "view_quotation"))):
    configured = is_bridge_configured()
    parsed = urllib.parse.urlsplit(settings.gz_bridge_url) if settings.gz_bridge_url else None
    url_host = f"{parsed.scheme}://{parsed.netloc}{parsed.path}" if parsed and parsed.netloc else ""
    audit = bridge_audit_summary(15)
    actor = ""
    remote: dict[str, Any] = {}
    remote_err = ""
    if configured:
        try:
            actor = _actor_or_403(user)
            res = await gz_health(actor)
            remote = res.get("data") or {}
            remote["latency_ms"] = res.get("latency_ms", 0)
        except HTTPException as exc:
            remote_err = str(exc.detail)
        except BridgeError as exc:
            remote_err = exc.message
    return {
        "configured": configured,
        "url_host": url_host,
        "key_id": settings.gz_bridge_key_id,
        "actor": actor,
        "remote": remote,
        "remote_error": remote_err,
        "audit": audit,
    }


@router.get("/crm/customers")
async def bridge_crm_customers(
    q: str = "", country: str = "", level: str = "", limit: int = Query(default=20, ge=1, le=50),
    user: dict = Depends(require_any_perm("view_crm", "view_quotation", "view_sourcing", "agent_sourcing_search")),
):
    actor = _actor_or_403(user)
    try:
        res = await gz_search_customers(actor, q=q, country=country, level=level, limit=limit)
        return {**(res.get("data") or {}), "latency_ms": res.get("latency_ms", 0)}
    except BridgeError as exc:
        _raise_bridge(exc)


@router.get("/crm/customers/{id_or_code}")
async def bridge_crm_customer_detail(id_or_code: str, user: dict = Depends(require_any_perm("view_crm", "view_quotation", "view_sourcing", "agent_sourcing_search"))):
    actor = _actor_or_403(user)
    try:
        res = await gz_get_customer(actor, id_or_code)
        return {**(res.get("data") or {}), "latency_ms": res.get("latency_ms", 0)}
    except BridgeError as exc:
        _raise_bridge(exc)


@router.get("/suppliers/params")
async def bridge_suppliers_params_api(user: dict = Depends(require_perm("agent_sourcing_search"))):
    actor = _actor_or_403(user)
    try:
        res = await gz_supplier_params(actor)
        return {**(res.get("data") or {}), "latency_ms": res.get("latency_ms", 0)}
    except BridgeError as exc:
        _raise_bridge(exc)


@router.post("/suppliers/search")
async def bridge_suppliers_search_api(body: SupplierSearchPayload, user: dict = Depends(require_perm("agent_sourcing_search"))):
    actor = _actor_or_403(user)
    try:
        prm = body.params if isinstance(body.params, dict) else {}
        res = await smart_search_suppliers(
            actor, q=body.q, params=prm, doc_type=body.doc_type,
            supplier=body.supplier, category=body.category, limit=body.limit,
        )
        return {**res, "latency_ms": 0}
    except BridgeError as exc:
        _raise_bridge(exc)


@router.get("/suppliers/documents/{version_id}")
async def bridge_supplier_doc_api(version_id: str, user: dict = Depends(require_perm("agent_sourcing_search"))):
    actor = _actor_or_403(user)
    try:
        res = await gz_get_supplier_doc(actor, version_id)
        return {**(res.get("data") or {}), "latency_ms": res.get("latency_ms", 0)}
    except BridgeError as exc:
        _raise_bridge(exc)


@router.get("/suppliers/assets/{version_id}/{kind}/{slot}")
async def bridge_supplier_asset_api(version_id: str, kind: str, slot: str, user: dict = Depends(require_any_perm("view_sourcing", "agent_sourcing_search", "agent_sourcing_select", "view_quotation"))):
    actor = _actor_or_403(user)
    try:
        res = await gz_fetch_supplier_asset(actor, version_id, kind, slot)
        return Response(
            content=res["content"],
            media_type=res.get("content_type") or "application/octet-stream",
            headers={"Cache-Control": "private, max-age=300", "X-Content-Type-Options": "nosniff"},
        )
    except BridgeError as exc:
        _raise_bridge(exc)


@router.get("/quote/rules")
async def bridge_quote_rules_api(customer_id: str = "", user: dict = Depends(require_any_perm("view_quotation", "agent_quote_create", "agent_quote_submit", "can_approve_quote"))):
    actor = _actor_or_403(user)
    try:
        res = await gz_get_quote_rules(actor, customer_id=customer_id)
        return {**(res.get("data") or {}), "latency_ms": res.get("latency_ms", 0)}
    except BridgeError as exc:
        _raise_bridge(exc)


@router.get("/audit")
def bridge_audit_api(limit: int = Query(default=30, ge=1, le=100), _user: dict = Depends(require_any_perm("view_system", "can_manage_llm"))):
    return bridge_audit_summary(limit)
