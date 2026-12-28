"""CRM outreach drafting/approval, inbound replies, opt-out, and unified inbox endpoints."""
import json
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from .auth import actor_owner, require_perm, require_user
from .country_scope import allowed_country_variants, assert_lead_allowed
from .db import pool
from .events import emit_event
from .outreach_email import create_outreach_draft
from .pricing import parse_command

router = APIRouter(tags=["crm-leads"])


class OutreachDraftReq(BaseModel):
    subject: str = ""
    body: str = ""
    send_hour_local: str = "09:30"
    gap_days: int = 3
    max_touches: int = 3
    mailbox_id: int | None = None
    layout_style: str = ""
    product_slugs: list[str] = []
    custom_brief: str = ""
    force_new_layout: bool = False


class ApproveOutreachReq(BaseModel):
    mailbox_id: int | None = None


class InboundMsgReq(BaseModel):
    channel: str = "email"
    body: str
    attachment: str = ""


@router.post("/leads/{lead_id}/outreach/draft")
async def draft_outreach(lead_id: int, req: OutreachDraftReq, user: dict = Depends(require_perm("agent_outreach_draft"))):
    assert_lead_allowed(user, lead_id)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM crm_leads WHERE id = %s", (lead_id,))
            lead = cur.fetchone()
            if not lead:
                raise HTTPException(status_code=404, detail="Lead not found")
    return await create_outreach_draft(
        lead, req.subject, req.body, req.send_hour_local, req.gap_days, req.max_touches,
        req.mailbox_id, req.layout_style, req.product_slugs, req.custom_brief, req.force_new_layout,
    )


@router.post("/leads/{lead_id}/onboard-and-draft")
async def onboard_and_draft(lead_id: int, req: OutreachDraftReq | None = None, user: dict = Depends(require_perm("can_onboard_crm"))):
    assert_lead_allowed(user, lead_id)
    act_sub, act_name, act_gz_uid = actor_owner(user)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE crm_leads
                   SET in_crm = TRUE, status = 'confirmed',
                       confirmed_by = %s, confirmed_by_name = %s, confirmed_by_gz_uid = %s, confirmed_at = NOW(),
                       gz_sync_status = CASE WHEN gz_sync_status IN ('synced', 'linked_existing') THEN gz_sync_status ELSE 'pending' END,
                       gz_owner_name = CASE WHEN gz_sync_status IN ('synced', 'linked_existing') AND gz_customer_uuid <> '' AND gz_owner_name <> '' THEN gz_owner_name ELSE %s END,
                       gz_sync_error = '', updated_at = NOW()
                   WHERE id = %s RETURNING *""",
                (act_sub, act_name, act_gz_uid, act_name, lead_id),
            )
            lead = cur.fetchone()
            if not lead:
                raise HTTPException(status_code=404, detail="Lead not found")
        conn.commit()
    r = req or OutreachDraftReq()
    res = await create_outreach_draft(
        lead, r.subject, r.body, r.send_hour_local, r.gap_days, r.max_touches,
        r.mailbox_id, r.layout_style, r.product_slugs, r.custom_brief, r.force_new_layout,
    )
    return {"lead": lead, **res}


@router.post("/leads/{lead_id}/outreach/approve")
async def approve_outreach(lead_id: int, req: ApproveOutreachReq | None = None, user: dict = Depends(require_perm("can_send_outreach"))):
    assert_lead_allowed(user, lead_id)
    from .outreach_sender import pick_mailbox
    mb = pick_mailbox(req.mailbox_id) if req and req.mailbox_id else None
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE outreach_touches SET status = 'scheduled',
                          mailbox_id = COALESCE(%s, mailbox_id), sender_email = COALESCE(NULLIF(%s, ''), sender_email)
                   WHERE lead_id = %s AND status = 'pending_approval' RETURNING *""",
                (mb["id"] if mb else None, mb["email"] if mb else "", lead_id),
            )
            rows = cur.fetchall()
            cur.execute("UPDATE crm_leads SET status = 'outreach_scheduled', updated_at = NOW() WHERE id = %s", (lead_id,))
        conn.commit()
    await emit_event("lead", "lead", lead_id, "done", f"已批准排程 {len(rows)} 次触达（按客户当地时区）")
    return {"scheduled": len(rows), "touches": rows}


async def mark_opt_out(lead_id: int) -> int:
    """客户拒收：取消未发送的触达并标记客户（也供收信模块在识别到退订邮件时调用）。"""
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE outreach_touches SET status = 'cancelled_optout' WHERE lead_id = %s AND status IN ('pending_approval', 'scheduled') RETURNING id", (lead_id,))
            cancelled = len(cur.fetchall())
            cur.execute("UPDATE crm_leads SET status = 'opt_out', updated_at = NOW() WHERE id = %s", (lead_id,))
        conn.commit()
    await emit_event("lead", "lead", lead_id, "rev", f"客户拒收：已取消 {cancelled} 条未发送触达")
    return cancelled


@router.post("/leads/{lead_id}/outreach/opt-out")
async def opt_out(lead_id: int, user: dict = Depends(require_perm("agent_outreach_draft"))):
    assert_lead_allowed(user, lead_id)
    return {"cancelled": await mark_opt_out(lead_id)}


@router.post("/leads/{lead_id}/messages/inbound")
async def inbound_message(lead_id: int, req: InboundMsgReq, user: dict = Depends(require_perm("agent_outreach_draft"))):
    assert_lead_allowed(user, lead_id)
    return await handle_inbound(lead_id, req.channel, req.body, req.attachment)


async def handle_inbound(lead_id: int, channel: str, body: str, attachment: str = "") -> dict:
    """收到客户消息：记录、取消未发送跟进、生成回复草稿待审批（也供收信模块调用）。"""
    req = InboundMsgReq(channel=channel, body=body, attachment=attachment)
    extracted = parse_command(req.body)
    missing = [k for k in ("product", "power", "qty", "currency") if not extracted.get(k)]
    reply_draft = (
        f"Thank you for your reply. Could you please confirm: {', '.join(missing)}?"
        if missing
        else "Thank you for your inquiry. We are preparing your quotation and will send it shortly."
    )
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE outreach_touches SET status = 'cancelled_replied' WHERE lead_id = %s AND status IN ('pending_approval', 'scheduled') RETURNING id", (lead_id,))
            cancelled = len(cur.fetchall())
            cur.execute(
                """INSERT INTO lead_messages (lead_id, channel, direction, body, attachment, extracted_json, missing_json, reply_draft, reply_status)
                   VALUES (%s, %s, 'in', %s, %s, %s::jsonb, %s::jsonb, %s, 'pending_approval') RETURNING *""",
                (lead_id, req.channel, req.body, req.attachment, json.dumps(extracted, ensure_ascii=False), json.dumps(missing, ensure_ascii=False), reply_draft),
            )
            msg = cur.fetchone()
            cur.execute("UPDATE crm_leads SET status = 'replied', updated_at = NOW() WHERE id = %s", (lead_id,))
        conn.commit()
    await emit_event("lead", "lead", lead_id, "rev", f"收到客户消息，已取消 {cancelled} 条未发送跟进，回复草稿待审批")
    return {"cancelled_touches": cancelled, "message": msg}


@router.post("/leads/{lead_id}/messages/approve-reply")
async def approve_reply(lead_id: int, user: dict = Depends(require_perm("can_send_outreach"))):
    assert_lead_allowed(user, lead_id)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE lead_messages SET reply_status = 'sent_simulated'
                   WHERE lead_id = %s AND reply_status = 'pending_approval' RETURNING *""",
                (lead_id,),
            )
            rows = cur.fetchall()
        conn.commit()
    await emit_event("lead", "lead", lead_id, "done", f"已批准并模拟发送 {len(rows)} 条回复")
    return {"approved": len(rows)}


@router.get("/inbox")
def get_inbox(user: dict = Depends(require_user)):
    cv = allowed_country_variants(user)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            if cv:
                cur.execute("SELECT id, name, source, status FROM crm_leads WHERE status = 'pending_confirm' AND LOWER(TRIM(country)) = ANY(%s) ORDER BY id DESC", (cv,))
                leads_pending = cur.fetchall()
                cur.execute("SELECT q.id, q.qid, q.customer, q.version, q.status FROM quotes q JOIN crm_leads l ON l.id = q.lead_id WHERE q.status IN ('missing_cost', 'pending_approval', 'config_invalid') AND LOWER(TRIM(l.country)) = ANY(%s) ORDER BY q.id DESC", (cv,))
                quotes_pending = cur.fetchall()
                cur.execute("SELECT m.id, m.lead_id, m.channel, m.reply_status FROM lead_messages m JOIN crm_leads l ON l.id = m.lead_id WHERE m.reply_status = 'pending_approval' AND LOWER(TRIM(l.country)) = ANY(%s) ORDER BY m.id DESC", (cv,))
                replies_pending = cur.fetchall()
            else:
                cur.execute("SELECT id, name, source, status FROM crm_leads WHERE status = 'pending_confirm' ORDER BY id DESC")
                leads_pending = cur.fetchall()
                cur.execute("SELECT id, qid, customer, version, status FROM quotes WHERE status IN ('missing_cost', 'pending_approval', 'config_invalid') ORDER BY id DESC")
                quotes_pending = cur.fetchall()
                cur.execute("SELECT id, lead_id, channel, reply_status FROM lead_messages WHERE reply_status = 'pending_approval' ORDER BY id DESC")
                replies_pending = cur.fetchall()
            cur.execute("SELECT id, model_code, version, approval_status FROM doc_jobs WHERE ds_status = 'ready' AND approval_status = 'pending' ORDER BY id DESC")
            docs_pending = cur.fetchall()
    up = user.get("perms") or {}
    return {
        "leads_pending": leads_pending if any(up.get(k) for k in ("view_crm", "view_discovery", "can_onboard_crm")) else [],
        "quotes_pending": quotes_pending if any(up.get(k) for k in ("view_quotation", "can_approve_quote")) else [],
        "docs_pending": docs_pending if any(up.get(k) for k in ("view_docs_wf", "agent_doc_approve")) else [],
        "replies_pending": replies_pending if any(up.get(k) for k in ("view_outreach", "can_send_outreach")) else [],
    }
