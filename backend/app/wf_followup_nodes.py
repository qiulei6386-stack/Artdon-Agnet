"""Stage 7 Orchestrator node handler for Follow-up Agent."""
from __future__ import annotations

import time
from typing import Any

from .wf_followup_agent import analyze_customer_reply
from .wf_followup_store import list_followups
from .wf_followup_sync import pull_gz_inbox_replies, sync_followup_to_gz


async def run_followup_node(task: dict[str, Any], _node: dict[str, Any], ctx: dict[str, Any], _snap: dict[str, Any]) -> dict[str, Any]:
    t0 = time.monotonic()
    actor = str(task.get("created_by") or "admin")
    qid = ctx.get("active_quote_id")
    existing = list_followups(quote_id=int(qid), limit=1) if qid else []
    if existing:
        f = existing[0]
        if f.get("gz_sync_status") != "acked":
            await sync_followup_to_gz(f["id"], actor)
            f = list_followups(quote_id=int(qid), limit=1)[0]
        ctx["followup"] = {"followup_id": f["id"], "reply_type": f["reply_type"], "quote_stage": f["quote_stage"], "gz_sync_status": f["gz_sync_status"]}
        return {
            "output": ctx["followup"],
            "model_res": {"provider": "system", "model": "followup-cache", "latency_ms": 5, "tokens_in": 0, "tokens_out": 0, "thoughts_tokens": 0, "cost_usd": 0.0},
        }

    deliv = ctx.get("delivery") or {}
    email_id = deliv.get("email_id") or (ctx.get("email") or {}).get("email_id")
    qno = str((ctx.get("gz_quote_sync") or {}).get("gz_quote_number") or "")
    inbox = await pull_gz_inbox_replies(actor, q=qno, limit=5) if qno else {"items": []}
    matched = (inbox.get("items") or [])[:1]
    if matched:
        it = matched[0]
        f, mr = await analyze_customer_reply(
            quote_id=int(qid) if qid else None,
            email_id=int(email_id) if email_id else None,
            source_channel="gz_inbox",
            source_message_ref=it.get("reference_hash") or "",
            account_id=it.get("account_id") or "legacy-1",
            from_email=it.get("from_address") or "",
            reply_subject=it.get("subject") or "",
            reply_body=it.get("body_text") or "",
            received_at=it.get("internal_at") or "",
            actor=actor,
        )
        sres = await sync_followup_to_gz(f["id"], actor)
        f = sres.get("followup") or f
        ctx["followup"] = {"followup_id": f["id"], "reply_type": f["reply_type"], "quote_stage": f["quote_stage"], "gz_sync_status": f["gz_sync_status"]}
        return {"output": ctx["followup"], "model_res": mr}

    ms = int((time.monotonic() - t0) * 1000)
    out = {"waiting_for_reply": True, "quote_id": qid, "message": "已开启广州授权收件箱监控，暂无匹配的客户新回复，可在「💬 回复与跟进」面板拉取或分析回信"}
    ctx["followup"] = out
    return {"output": out, "model_res": {"provider": "gz-mail-inbox", "model": "followup-watch", "latency_ms": ms, "tokens_in": 0, "tokens_out": 0, "thoughts_tokens": 0, "cost_usd": 0.0}}


FOLLOWUP_HANDLERS = {"follow_up": run_followup_node}
