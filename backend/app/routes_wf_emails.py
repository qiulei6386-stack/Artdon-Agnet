"""Stage 6 API router: AI quotation email drafting, safety checks, human review, authorized delivery & GZ sync."""
from __future__ import annotations

from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from .auth import require_perm, require_user, require_any_perm
from .db import pool
from .gz_bridge_client import BridgeError, gz_mail_accounts, resolve_bridge_actor
from .wf_email_agent import LANG_MAP, draft_quote_email, render_corporate_html, run_email_safety_check
from .wf_email_delivery import (
    approve_email_task,
    cancel_email_task,
    dispatch_email_task,
    reconcile_email_status,
    sync_email_record_to_gz,
)
from .wf_email_store import (
    get_email_task,
    list_approved_quotes_brief,
    list_email_tasks,
    update_email_task,
)
from .wf_quote_store import get_quotation

router = APIRouter(prefix="/api/v1/wf-emails", tags=["wf-emails"])


class EmailDraftReq(BaseModel):
    quote_id: int
    language: str = ""
    to_email: str = ""
    cc_emails: str = ""
    account_id: str = "legacy-1"
    custom_note: str = ""
    task_id: int | None = None


class EmailPatchReq(BaseModel):
    account_id: str | None = None
    language: str | None = None
    to_email: str | None = None
    cc_emails: str | None = None
    bcc_emails: str | None = None
    subject: str | None = None
    body_text: str | None = None
    body_html: str | None = None
    followup_suggestion: str | None = None
    delivery_mode: str | None = None
    customer_timezone: str | None = None
    scheduled_at: str | None = None


class EmailApproveReq(BaseModel):
    delivery_mode: str = "immediate"
    scheduled_at: str = ""
    customer_timezone: str = ""


class EmailSendReq(BaseModel):
    schedule_only: bool = False


def _actor_name(user: dict[str, Any]) -> str:
    return str(user.get("sub") or user.get("username") or "admin")


@router.get("/accounts")
async def api_wf_mail_accounts(user: dict = Depends(require_any_perm("view_wf_email", "agent_wf_email_draft", "agent_wf_email_send", "agent_followup_run"))):
    try:
        actor = resolve_bridge_actor(user)
        res = await gz_mail_accounts(actor)
        data = res.get("data") or {}
        return {
            "ok": True,
            "actor": data.get("actor") or actor,
            "accounts": data.get("accounts") or [],
            "languages": LANG_MAP,
            "approved_quotes": list_approved_quotes_brief(30),
        }
    except BridgeError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("")
def api_wf_list_emails(
    task_id: int | None = Query(default=None),
    quote_id: int | None = Query(default=None),
    status: str = Query(default=""),
    user: dict = Depends(require_any_perm("view_wf_email", "agent_wf_email_draft", "agent_wf_email_send", "agent_followup_run")),
):
    return {
        "emails": list_email_tasks(task_id=task_id, quote_id=quote_id, status=status, limit=50),
        "approved_quotes": list_approved_quotes_brief(30),
    }


@router.get("/{email_id}")
def api_wf_get_email(email_id: int, user: dict = Depends(require_any_perm("view_wf_email", "agent_wf_email_draft", "agent_wf_email_send", "agent_followup_run"))):
    row = get_email_task(email_id)
    if not row:
        raise HTTPException(status_code=404, detail="邮件任务不存在")
    idem = f"wfmail_sync_{row['email_uid']}"
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM wf_gz_sync_outbox WHERE idempotency_key = %s LIMIT 1", (idem,))
        outbox = cur.fetchone()
    return {"email": row, "outbox": outbox}


@router.post("/draft")
async def api_wf_draft_email(req: EmailDraftReq, user: dict = Depends(require_perm("agent_wf_email_draft"))):
    try:
        erow, mr = await draft_quote_email(
            req.quote_id, _actor_name(user),
            language=req.language, to_email=req.to_email, cc_emails=req.cc_emails,
            account_id=req.account_id, custom_note=req.custom_note, task_id=req.task_id,
        )
        return {"ok": True, "email": erow, "model": mr.get("model") or "", "provider": mr.get("provider") or ""}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except BridgeError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.patch("/{email_id}")
def api_wf_patch_email(email_id: int, req: EmailPatchReq, user: dict = Depends(require_perm("agent_wf_email_draft"))):
    row = get_email_task(email_id)
    if not row:
        raise HTTPException(status_code=404, detail="邮件任务不存在")
    if row["status"] in ("sent", "sending", "unknown", "cancelled"):
        raise HTTPException(status_code=409, detail=f"当前状态（{row['status']}）不可修改原邮件")

    patch: dict[str, Any] = {}
    for k in ("account_id", "language", "to_email", "cc_emails", "bcc_emails", "subject", "body_text", "followup_suggestion", "delivery_mode", "customer_timezone"):
        v = getattr(req, k)
        if v is not None:
            patch[k] = v.strip() if isinstance(v, str) and k != "body_text" else v
    if req.scheduled_at is not None:
        patch["scheduled_at"] = req.scheduled_at or None
    if req.body_html is not None:
        patch["body_html"] = req.body_html
    elif "body_text" in patch:
        qno = str(row.get("gz_quote_number") or "")
        patch["body_html"] = render_corporate_html("", patch["body_text"], qno, row.get("customer_name") or "", "")

    if row["status"] == "approved":
        patch["status"] = "draft"
        patch["approved_by"] = ""
        patch["approved_at"] = None

    merged = {**row, **patch}
    quote = get_quotation(row["quote_id"]) if row.get("quote_id") else None
    patch["safety_check_json"] = run_email_safety_check(merged, quote)
    upd = update_email_task(email_id, patch)
    return {"ok": True, "email": upd}


@router.post("/{email_id}/approve")
def api_wf_approve_email(email_id: int, req: EmailApproveReq | None = None, user: dict = Depends(require_perm("agent_wf_email_send"))):
    r = req or EmailApproveReq()
    try:
        upd = approve_email_task(
            email_id, _actor_name(user),
            delivery_mode=r.delivery_mode, scheduled_at=r.scheduled_at, customer_timezone=r.customer_timezone,
        )
        return {"ok": True, "email": upd}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/{email_id}/send")
async def api_wf_send_email(email_id: int, req: EmailSendReq | None = None, user: dict = Depends(require_perm("agent_wf_email_send"))):
    r = req or EmailSendReq()
    try:
        res = await dispatch_email_task(email_id, _actor_name(user), schedule_only=r.schedule_only)
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except BridgeError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("/{email_id}/cancel")
def api_wf_cancel_email(email_id: int, user: dict = Depends(require_perm("agent_wf_email_draft"))):
    try:
        upd = cancel_email_task(email_id, _actor_name(user))
        return {"ok": True, "email": upd}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/{email_id}/status")
async def api_wf_email_status(email_id: int, user: dict = Depends(require_any_perm("view_wf_email", "agent_wf_email_draft", "agent_wf_email_send", "agent_followup_run"))):
    try:
        return await reconcile_email_status(email_id, _actor_name(user))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except BridgeError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("/{email_id}/sync-gz")
async def api_wf_email_sync_gz(email_id: int, user: dict = Depends(require_perm("agent_wf_email_send"))):
    try:
        return await sync_email_record_to_gz(email_id, _actor_name(user))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except BridgeError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
