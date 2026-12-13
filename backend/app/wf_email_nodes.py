"""Stage 6 Orchestrator node handlers for Email Agent (draft) & Delivery Agent (dispatch)."""
from __future__ import annotations

import time
from typing import Any

from .wf_email_agent import draft_quote_email
from .wf_email_delivery import dispatch_email_task
from .wf_email_store import get_email_task, list_email_tasks
from .wf_quote_store import get_quotation, list_task_quotations


async def run_email_node(task: dict[str, Any], _node: dict[str, Any], ctx: dict[str, Any], snap: dict[str, Any]) -> dict[str, Any]:
    t0 = time.monotonic()
    qid = ctx.get("active_quote_id")
    quote = get_quotation(int(qid)) if qid else None
    if not quote or quote.get("status") != "approved":
        approved = [q for q in list_task_quotations(task["id"]) if q.get("status") == "approved"]
        quote = approved[0] if approved else quote
    if not quote or quote.get("status") != "approved":
        raise RuntimeError("请先审核并批准报价单，再由 Email Agent 生成客户邮件")

    existing = list_email_tasks(quote_id=quote["id"], limit=1)
    if existing and existing[0]["status"] in ("draft", "pending_review", "approved", "queued", "sent"):
        erow = existing[0]
        mr = {"provider": "system", "model": "email-cache", "latency_ms": 5, "tokens_in": 0, "tokens_out": 0, "thoughts_tokens": 0, "cost_usd": 0.0}
    else:
        req_ctx = ctx.get("requirement") or {}
        lang = str(req_ctx.get("language") or "")
        erow, mr = await draft_quote_email(
            quote["id"], str(task.get("created_by") or "admin"),
            language=lang, task_id=task["id"], snapshot=snap,
        )

    safety = erow.get("safety_check_json") or {}
    ctx["email"] = {
        "email_id": erow["id"],
        "email_uid": erow["email_uid"],
        "quote_id": quote["id"],
        "subject": erow["subject"],
        "to_email": erow["to_email"],
        "language": erow["language"],
        "safety_passed": bool(safety.get("passed")),
    }
    return {
        "output": ctx["email"],
        "model_res": mr if mr.get("ok") else {
            "provider": mr.get("provider") or "system",
            "model": mr.get("model") or "email-draft",
            "latency_ms": int((time.monotonic() - t0) * 1000),
            "tokens_in": int(mr.get("tokens_in") or 0),
            "tokens_out": int(mr.get("tokens_out") or 0),
            "thoughts_tokens": int(mr.get("thoughts_tokens") or 0),
            "cost_usd": float(mr.get("cost_usd") or 0.0),
        },
    }


async def run_delivery_node(task: dict[str, Any], _node: dict[str, Any], ctx: dict[str, Any], _snap: dict[str, Any]) -> dict[str, Any]:
    t0 = time.monotonic()
    eid = (ctx.get("email") or {}).get("email_id")
    erow = get_email_task(int(eid)) if eid else (list_email_tasks(task_id=task["id"], limit=1) or [None])[0]
    if not erow:
        raise RuntimeError("未找到待发送的报价邮件草稿")
    if not (erow.get("approved_by") or "").strip():
        raise RuntimeError("邮件尚未在「📧 邮件与发送」工作台人工审核批准，禁止绕过人工确认自动发送")

    res = await dispatch_email_task(erow["id"], str(erow.get("approved_by") or task.get("created_by") or "admin"))
    updated = res.get("email") or erow
    ctx["delivery"] = {
        "email_id": updated["id"],
        "status": updated["status"],
        "gz_intent_id": updated.get("gz_intent_id") or "",
        "gz_sync_status": updated.get("gz_sync_status") or "",
        "gz_customer_followup_id": updated.get("gz_customer_followup_id"),
        "gz_quote_followup_id": updated.get("gz_quote_followup_id"),
    }
    if not res.get("ok") and not res.get("queued"):
        raise RuntimeError(res.get("error") or updated.get("last_error") or f"邮件投递未完成（{updated['status']}）")
    return {
        "output": ctx["delivery"],
        "model_res": {
            "provider": "gz-mail-bridge",
            "model": "delivery-v1",
            "latency_ms": int((time.monotonic() - t0) * 1000),
            "tokens_in": 0, "tokens_out": 0, "thoughts_tokens": 0, "cost_usd": 0.0,
        },
    }


EMAIL_HANDLERS = {
    "email": run_email_node,
    "delivery": run_delivery_node,
}
