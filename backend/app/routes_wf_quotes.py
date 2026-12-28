"""REST API routes for Stage 4 workflow quotation management, live recalculation, validation, and PDF/Excel export."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .auth import require_perm, require_user, require_any_perm
from .gz_bridge_client import resolve_bridge_actor
from .orch_engine import approve_node
from .orch_store import get_task_detail
from .wf_quote_calc import calculate_wf_quotation, validate_wf_quotation_deterministic
from .wf_quote_files import fetch_quote_images, render_wf_quote_excel, render_wf_quote_pdf
from .wf_quote_store import get_quotation, list_quote_audit, list_task_quotations, log_quote_audit, save_quote_files, update_quotation
from .wf_quote_sync import (
    approve_and_sync_quote,
    create_quote_revision,
    dispatch_outbox_item,
    enqueue_quote_outbox,
    list_outbox_items,
    reject_quote,
    submit_quote,
    verify_gz_quote_record,
)

router = APIRouter(prefix="/api/v1/wf-quotes", tags=["wf-quotes"])


class QuoteLinePatch(BaseModel):
    line_no: int | None = None
    temp_product_id: str | None = None
    qty: int | None = None
    purchase_price: float | None = None
    price_currency: str | None = None
    discount_pct: float | None = None
    manual_unit_price: float | None = None
    customer_description: str | None = None
    tax_note: str | None = None
    moq: int | None = None
    price_valid_until: str | None = None
    price_valid_status: str | None = None


class QuotePatchReq(BaseModel):
    customer_level: str | None = None
    currency: str | None = None
    pricing_mode: str | None = None
    multiplier: float | None = None
    margin_target_pct: float | None = None
    tax_rate_pct: float | None = None
    header_id: int | None = None
    bank_id: int | None = None
    terms_id: int | None = None
    payment_terms: str | None = None
    delivery_terms: str | None = None
    trade_terms: str | None = None
    valid_until: str | None = None
    packaging_fee: float | None = None
    freight_fee: float | None = None
    other_fee: float | None = None
    lines: list[QuoteLinePatch] | None = None


def _pack(q: dict[str, Any]) -> dict[str, Any]:
    return {
        **q,
        "pdf_ready": bool(q.get("pdf_path") and Path(q["pdf_path"]).is_file()),
        "excel_ready": bool(q.get("excel_path") and Path(q["excel_path"]).is_file()),
    }


@router.get("/tasks/{task_id}")
def get_task_quotes(task_id: int, _user: dict = Depends(require_any_perm("view_quotation", "agent_quote_create", "agent_quote_submit", "can_approve_quote"))):
    det = get_task_detail(task_id)
    if not det:
        raise HTTPException(status_code=404, detail="任务不存在")
    ctx = det.get("context_json") or {}
    quotes = [_pack(x) for x in list_task_quotations(task_id)]
    return {
        "task": {"id": det["id"], "task_uid": det["task_uid"], "title": det["title"], "status": det["status"], "input_text": det.get("input_text") or ""},
        "requirements": ctx.get("requirements") or {},
        "crm_candidates": ctx.get("gz_crm_candidates") or [],
        "quotes": quotes,
        "active_quote": quotes[0] if quotes else None,
        "outbox": list_outbox_items(task_id=task_id, limit=20),
    }


@router.get("/{quote_id}")
def get_quote_detail(quote_id: int, _user: dict = Depends(require_any_perm("view_quotation", "agent_quote_create", "agent_quote_submit", "can_approve_quote"))):
    q = get_quotation(quote_id)
    if not q:
        raise HTTPException(status_code=404, detail="报价单不存在")
    return _pack(q)


@router.patch("/{quote_id}")
def patch_quote(quote_id: int, body: QuotePatchReq, user: dict = Depends(require_perm("agent_quote_create"))):
    cur = get_quotation(quote_id)
    if not cur:
        raise HTTPException(status_code=404, detail="报价单不存在")
    if cur["status"] == "approved":
        raise HTTPException(status_code=409, detail="已批准的不可变报价快照不可直接覆盖，请创建新版本")

    merged = {**cur}
    req_dict = body.model_dump(exclude_none=True, exclude={"lines"})
    merged.update(req_dict)

    cur_lines = list(cur.get("lines_json") or [])
    if body.lines is not None:
        by_no = {int(l.get("line_no") or idx): dict(l) for idx, l in enumerate(cur_lines, start=1)}
        for idx, lp in enumerate(body.lines, start=1):
            lno = int(lp.line_no or idx)
            base = by_no.get(lno, {})
            for k, v in lp.model_dump(exclude_none=True, exclude={"line_no"}).items():
                base[k] = v
                if k == "purchase_price" and float(v or 0) > 0 and base.get("price_valid_status") == "missing":
                    base["price_valid_status"] = "unverified"
            by_no[lno] = base
        cur_lines = [by_no[k] for k in sorted(by_no.keys())]

    rules = cur.get("rules_snapshot_json") or {}
    calc = calculate_wf_quotation(
        cur_lines, rules,
        {
            "currency": merged["currency"],
            "customer_level": merged["customer_level"],
            "pricing_mode": merged["pricing_mode"],
            "multiplier": merged["multiplier"] if "multiplier" in req_dict else None,
            "margin_target_pct": merged["margin_target_pct"],
            "tax_rate_pct": merged["tax_rate_pct"],
            "packaging_fee": merged["packaging_fee"],
            "freight_fee": merged["freight_fee"],
            "other_fee": merged["other_fee"],
        },
    )
    temp_q = {
        **merged,
        "fx_rate": calc["fx_rate"], "fx_version": calc["fx_version"],
        "multiplier": calc["multiplier"], "min_margin_pct": calc["min_margin_pct"],
        "subtotal": calc["subtotal"], "grand_total": calc["grand_total"],
        "total_cost_quote": calc["total_cost_quote"], "avg_margin_pct": calc["avg_margin_pct"],
        "lines_json": calc["lines"],
    }
    val = validate_wf_quotation_deterministic(temp_q, rules)
    updated = update_quotation(quote_id, {
        **req_dict,
        "fx_rate": calc["fx_rate"], "fx_version": calc["fx_version"],
        "multiplier": calc["multiplier"], "min_margin_pct": calc["min_margin_pct"],
        "subtotal": calc["subtotal"], "grand_total": calc["grand_total"],
        "total_cost_quote": calc["total_cost_quote"], "avg_margin_pct": calc["avg_margin_pct"],
        "lines_json": calc["lines"],
        "validation_json": val,
        "status": "pending_review" if val["passed"] else "draft",
    })
    log_quote_audit(quote_id, cur.get("task_id"), cur["version"], "edited", user["sub"], f"修改报价字段，总计 {calc['currency']} {calc['grand_total']}")
    return _pack(updated or cur)


@router.post("/{quote_id}/generate-files")
async def generate_quote_files(quote_id: int, user: dict = Depends(require_perm("agent_quote_create"))):
    q = get_quotation(quote_id)
    if not q:
        raise HTTPException(status_code=404, detail="报价单不存在")
    actor = resolve_bridge_actor(user)
    img_map = await fetch_quote_images(actor, q.get("lines_json") or [])
    profiles = (q.get("rules_snapshot_json") or {}).get("document_profiles") or {}
    pdf_path = render_wf_quote_pdf(q, profiles, img_map)
    xls_path = render_wf_quote_excel(q, profiles, img_map)
    saved = save_quote_files(quote_id, pdf_path, xls_path)
    return {
        "ok": True,
        "quote": _pack(saved or q),
        "pdf_bytes": Path(pdf_path).stat().st_size,
        "excel_bytes": Path(xls_path).stat().st_size,
        "images_embedded": len(img_map),
    }


@router.get("/{quote_id}/pdf")
def download_quote_pdf(quote_id: int, _user: dict = Depends(require_any_perm("view_quotation", "agent_quote_create", "agent_quote_submit", "can_approve_quote"))):
    q = get_quotation(quote_id)
    if not q or not q.get("pdf_path") or not Path(q["pdf_path"]).is_file():
        raise HTTPException(status_code=404, detail="PDF 尚未生成")
    fn = f"{q['quote_number'] or q['quote_uid']}_v{q['version']}.pdf"
    return FileResponse(q["pdf_path"], media_type="application/pdf", filename=fn)


@router.get("/{quote_id}/excel")
def download_quote_excel(quote_id: int, _user: dict = Depends(require_any_perm("view_quotation", "agent_quote_create", "agent_quote_submit", "can_approve_quote"))):
    q = get_quotation(quote_id)
    if not q or not q.get("excel_path") or not Path(q["excel_path"]).is_file():
        raise HTTPException(status_code=404, detail="Excel 尚未生成")
    fn = f"{q['quote_number'] or q['quote_uid']}_v{q['version']}.xlsx"
    mt = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return FileResponse(q["excel_path"], media_type=mt, filename=fn)


class ReviewActionReq(BaseModel):
    note: str = ""
    reason: str = ""
    target_action: str = "submit"


@router.get("/outbox/list")
def get_outbox_list(task_id: int | None = None, limit: int = 40, _user: dict = Depends(require_any_perm("view_quotation", "agent_quote_create", "agent_quote_submit", "can_approve_quote"))):
    return {"items": list_outbox_items(task_id=task_id, limit=limit)}


@router.post("/outbox/{outbox_id}/retry")
async def retry_outbox_api(outbox_id: int, user: dict = Depends(require_perm("agent_quote_submit"))):
    return await dispatch_outbox_item(outbox_id, resolve_bridge_actor(user), audit_actor=user["sub"])


@router.get("/{quote_id}/audit")
def get_quote_audit_api(quote_id: int, _user: dict = Depends(require_any_perm("view_quotation", "agent_quote_create", "agent_quote_submit", "can_approve_quote"))):
    return {"logs": list_quote_audit(quote_id)}


@router.post("/{quote_id}/submit")
def submit_quote_api(quote_id: int, body: ReviewActionReq, user: dict = Depends(require_perm("agent_quote_submit"))):
    try:
        return _pack(submit_quote(quote_id, user["sub"], body.note))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/{quote_id}/reject")
def reject_quote_api(quote_id: int, body: ReviewActionReq, user: dict = Depends(require_perm("can_approve_quote"))):
    try:
        return _pack(reject_quote(quote_id, user["sub"], body.reason or body.note))
    except ValueError as exc:
        raise HTTPException(status_code=409 if "不可" in str(exc) else 422, detail=str(exc)) from exc


@router.post("/{quote_id}/approve")
async def approve_quote_api(quote_id: int, body: ReviewActionReq, user: dict = Depends(require_perm("can_approve_quote"))):
    try:
        res = await approve_and_sync_quote(quote_id, user["sub"], resolve_bridge_actor(user), note=body.note, target_action=body.target_action)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    q = res["quote"]
    if q.get("task_id"):
        det = get_task_detail(int(q["task_id"])) or {}
        val_node = next((n for n in (det.get("nodes") or []) if n["agent_key"] == "validation" and n["status"] == "waiting_approval"), None)
        if val_node:
            await approve_node(int(q["task_id"]), int(val_node["step_no"]), user["sub"], context_patch={"active_quote_id": q["id"]})
    return {**res, "quote": _pack(q)}


@router.post("/{quote_id}/new-version")
async def new_quote_version_api(quote_id: int, body: ReviewActionReq, user: dict = Depends(require_perm("agent_quote_create"))):
    try:
        nq = await create_quote_revision(quote_id, user["sub"], resolve_bridge_actor(user), reason=body.reason or body.note)
        return _pack(nq)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{quote_id}/sync-gz")
async def sync_quote_gz_api(quote_id: int, body: ReviewActionReq, user: dict = Depends(require_perm("agent_quote_submit"))):
    q = get_quotation(quote_id)
    if not q:
        raise HTTPException(status_code=404, detail="报价单不存在")
    if q["status"] != "approved":
        raise HTTPException(status_code=409, detail="请先审核批准该报价单，再回传广州 ERP")
    ob = enqueue_quote_outbox(q, user["sub"], target_action=body.target_action)
    res = await dispatch_outbox_item(ob["id"], resolve_bridge_actor(user), audit_actor=user["sub"])
    return {**res, "quote": _pack(get_quotation(quote_id) or q)}


@router.get("/{quote_id}/gz-status")
async def check_quote_gz_status_api(quote_id: int, user: dict = Depends(require_any_perm("view_quotation", "agent_quote_create", "agent_quote_submit", "can_approve_quote"))):
    return await verify_gz_quote_record(quote_id, resolve_bridge_actor(user))
