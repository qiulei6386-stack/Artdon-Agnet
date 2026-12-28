"""Stage 8 API router: Tokyo-retained order packages, human confirmation & Guangzhou one-click import."""
from __future__ import annotations

from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from .auth import require_perm, require_sync_token, require_user, require_any_perm
from .gz_bridge_client import BridgeError
from .wf_email_store import list_approved_quotes_brief
from .wf_followup_store import list_followups
from .wf_order_handoff import (
    ack_gz_pull_import,
    confirm_order_handoff,
    create_or_get_order_handoff,
    execute_gz_one_click_import,
    get_order_handoff,
    get_order_handoff_by_uid,
    list_order_handoffs,
    verify_gz_order_import,
)

router = APIRouter(prefix="/api/v1", tags=["wf-orders"])


class OrderPrepareReq(BaseModel):
    quote_id: int
    followup_id: int | None = None
    po_number: str = ""
    confirmation_summary: str = ""


class OrderConfirmReq(BaseModel):
    po_number: str = ""
    confirmation_summary: str = ""


class GzImportReq(BaseModel):
    gz_operator_confirmed: bool = False


class GzPullAckReq(BaseModel):
    imported_by: str = "gz_erp"
    gz_result: dict[str, Any] = {}


def _actor_name(user: dict[str, Any]) -> str:
    return str(user.get("sub") or user.get("username") or "admin")


@router.get("/wf-orders")
def api_list_wf_orders(
    status: str = Query(default=""),
    quote_id: int | None = Query(default=None),
    user: dict = Depends(require_any_perm("view_order", "agent_order_prepare", "agent_order_handoff")),
):
    return {
        "handoffs": list_order_handoffs(status=status, quote_id=quote_id, limit=50),
        "approved_quotes": list_approved_quotes_brief(30),
        "order_followups": list_followups(reply_type="order_confirmed", limit=20),
    }


@router.get("/wf-orders/{handoff_id}")
def api_get_wf_order(handoff_id: int, user: dict = Depends(require_any_perm("view_order", "agent_order_prepare", "agent_order_handoff"))):
    row = get_order_handoff(handoff_id)
    if not row:
        raise HTTPException(status_code=404, detail="订单资料包不存在")
    return {"handoff": row}


@router.post("/wf-orders/prepare")
def api_prepare_wf_order(req: OrderPrepareReq, user: dict = Depends(require_perm("agent_order_prepare"))):
    try:
        row = create_or_get_order_handoff(
            req.quote_id, _actor_name(user),
            followup_id=req.followup_id, po_number=req.po_number, confirmation_summary=req.confirmation_summary,
        )
        return {"ok": True, "handoff": row}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/wf-orders/{handoff_id}/confirm")
def api_confirm_wf_order(handoff_id: int, req: OrderConfirmReq, user: dict = Depends(require_perm("agent_order_handoff"))):
    try:
        row = confirm_order_handoff(
            handoff_id, _actor_name(user),
            po_number=req.po_number, confirmation_summary=req.confirmation_summary,
        )
        return {"ok": True, "handoff": row}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/wf-orders/{handoff_id}/gz-import")
async def api_gz_one_click_import(handoff_id: int, req: GzImportReq, user: dict = Depends(require_perm("agent_order_handoff"))):
    try:
        return await execute_gz_one_click_import(
            handoff_id, _actor_name(user), gz_operator_confirmed=req.gz_operator_confirmed,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except BridgeError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("/wf-orders/{handoff_id}/gz-verify")
async def api_gz_verify_import(handoff_id: int, user: dict = Depends(require_any_perm("view_order", "agent_order_prepare", "agent_order_handoff"))):
    try:
        return await verify_gz_order_import(handoff_id, _actor_name(user))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except BridgeError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("/erp/order-handoffs")
def api_erp_list_ready_handoffs(_tok: str = Depends(require_sync_token)):
    items = list_order_handoffs(status="confirmed_ready_import", limit=50)
    return {"ok": True, "ready": items, "count": len(items)}


@router.get("/erp/order-handoffs/{handoff_uid}")
def api_erp_get_handoff(handoff_uid: str, _tok: str = Depends(require_sync_token)):
    row = get_order_handoff_by_uid(handoff_uid)
    if not row:
        raise HTTPException(status_code=404, detail="订单资料包不存在")
    if row["status"] == "retained_jp":
        raise HTTPException(status_code=409, detail="订单尚未人工确认，资料仅留存日本")
    return {"ok": True, "handoff": row}


@router.post("/erp/order-handoffs/{handoff_uid}/import-ack")
def api_erp_ack_import(handoff_uid: str, req: GzPullAckReq, _tok: str = Depends(require_sync_token)):
    try:
        row = ack_gz_pull_import(handoff_uid, req.gz_result, req.imported_by)
        return {"ok": True, "handoff": row}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
