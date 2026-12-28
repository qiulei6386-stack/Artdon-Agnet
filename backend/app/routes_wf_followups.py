"""Stage 7 API router: authorized GZ inbox reading, 12-type reply analysis, action execution & 4-table GZ sync."""
from __future__ import annotations

from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from .auth import require_perm, require_user, require_any_perm
from .gz_bridge_client import BridgeError
from .wf_email_store import list_approved_quotes_brief
from .wf_followup_agent import REPLY_TYPES, analyze_customer_reply
from .wf_followup_store import get_followup, list_followups
from .wf_followup_sync import (
    execute_followup_action,
    pull_gz_inbox_replies,
    sync_followup_to_gz,
    verify_gz_followup_records,
)

router = APIRouter(prefix="/api/v1/wf-followups", tags=["wf-followups"])


class AnalyzeReplyReq(BaseModel):
    quote_id: int | None = None
    email_id: int | None = None
    source_channel: str = "gz_inbox"
    source_message_ref: str = ""
    account_id: str = "legacy-1"
    from_email: str = ""
    reply_subject: str = ""
    reply_body: str = ""
    received_at: str = ""
    auto_sync_gz: bool = True
    create_task: bool = True


class FollowupActionReq(BaseModel):
    action: str
    override_discount_pct: float | None = None
    new_qty: int | None = None
    note: str = ""
    auto_start: bool = True


def _actor_name(user: dict[str, Any]) -> str:
    return str(user.get("sub") or user.get("username") or "admin")


@router.get("/inbox")
async def api_wf_followup_inbox(
    account_id: str = Query(default="legacy-1"),
    q: str = Query(default=""),
    limit: int = Query(default=20, ge=1, le=50),
    user: dict = Depends(require_any_perm("view_wf_email", "agent_wf_email_draft", "agent_wf_email_send", "agent_followup_run")),
):
    try:
        return await pull_gz_inbox_replies(_actor_name(user), account_id=account_id, q=q, limit=limit)
    except BridgeError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("")
def api_wf_list_followups(
    quote_id: int | None = Query(default=None),
    reply_type: str = Query(default=""),
    status: str = Query(default=""),
    user: dict = Depends(require_any_perm("view_wf_email", "agent_wf_email_draft", "agent_wf_email_send", "agent_followup_run")),
):
    return {
        "followups": list_followups(quote_id=quote_id, reply_type=reply_type, status=status, limit=50),
        "reply_types": REPLY_TYPES,
        "approved_quotes": list_approved_quotes_brief(30),
    }


@router.get("/quote/{gz_quote_id}/gz-verify")
async def api_wf_verify_gz_followup(gz_quote_id: str, user: dict = Depends(require_any_perm("view_wf_email", "agent_wf_email_draft", "agent_wf_email_send", "agent_followup_run"))):
    try:
        return await verify_gz_followup_records(gz_quote_id, _actor_name(user))
    except BridgeError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("/{followup_id}")
def api_wf_get_followup(followup_id: int, user: dict = Depends(require_any_perm("view_wf_email", "agent_wf_email_draft", "agent_wf_email_send", "agent_followup_run"))):
    row = get_followup(followup_id)
    if not row:
        raise HTTPException(status_code=404, detail="跟进记录不存在")
    return {"followup": row, "reply_types": REPLY_TYPES}


@router.post("/analyze")
async def api_wf_analyze_reply(req: AnalyzeReplyReq, user: dict = Depends(require_perm("agent_followup_run"))):
    if not req.reply_subject.strip() and not req.reply_body.strip():
        raise HTTPException(status_code=400, detail="请提供回复主题或正文")
    actor = _actor_name(user)
    try:
        rec, mr = await analyze_customer_reply(
            quote_id=req.quote_id,
            email_id=req.email_id,
            source_channel=req.source_channel,
            source_message_ref=req.source_message_ref,
            account_id=req.account_id,
            from_email=req.from_email,
            reply_subject=req.reply_subject,
            reply_body=req.reply_body,
            received_at=req.received_at,
            actor=actor,
        )
        gz_sync = None
        if req.auto_sync_gz:
            gz_sync = await sync_followup_to_gz(rec["id"], actor, create_task=req.create_task)
            rec = gz_sync.get("followup") or rec
        return {
            "ok": True,
            "followup": rec,
            "model": mr.get("model") or "",
            "provider": mr.get("provider") or "",
            "gz_sync": (gz_sync or {}).get("data"),
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except BridgeError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("/{followup_id}/action")
async def api_wf_followup_action(followup_id: int, req: FollowupActionReq, user: dict = Depends(require_perm("agent_followup_run"))):
    try:
        return await execute_followup_action(
            followup_id, _actor_name(user), req.action,
            override_discount_pct=req.override_discount_pct,
            new_qty=req.new_qty, note=req.note, auto_start=req.auto_start,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except BridgeError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("/{followup_id}/sync-gz")
async def api_wf_followup_sync_gz(followup_id: int, user: dict = Depends(require_perm("agent_followup_run"))):
    try:
        return await sync_followup_to_gz(followup_id, _actor_name(user))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except BridgeError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
