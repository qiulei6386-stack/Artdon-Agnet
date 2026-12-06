"""CRM lead intake/dedupe, AI enrichment, timezone outreach scheduling, inbound reply, and inbox."""
from datetime import datetime
import json
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from .auth import require_perm, require_user
from .db import pool
from .events import emit_event
from .llm_service import run_task
from .outreach_email import create_outreach_draft
from .pricing import parse_command

router = APIRouter(prefix="/api/v1", tags=["crm-leads"])


class LeadCreateReq(BaseModel):
    name: str
    country: str = "德国"
    city: str = ""
    tz_offset: int = 1
    lang: str = "英语"
    domain: str = ""
    email: str = ""
    phone: str = ""
    contact: str = ""
    source: str = "手动录入"


class OutreachDraftReq(BaseModel):
    subject: str = ""
    body: str = ""
    send_hour_local: str = "09:30"
    gap_days: int = 3
    max_touches: int = 3
    mailbox_id: int | None = None
    layout_style: str = ""


class ApproveOutreachReq(BaseModel):
    mailbox_id: int | None = None


class InboundMsgReq(BaseModel):
    channel: str = "email"
    body: str
    attachment: str = ""


class BulkConfirmReq(BaseModel):
    lead_ids: list[int] | None = None


def _norm_domain(site: str, email: str) -> str:
    raw = (site or "").strip().lower()
    if not raw and "@" in email:
        raw = email.split("@", 1)[1].strip().lower()
    raw = raw.replace("https://", "").replace("http://", "").split("/")[0]
    return raw[4:] if raw.startswith("www.") else raw


@router.post("/leads")
async def create_lead(req: LeadCreateReq, user: dict = Depends(require_user)):
    dom = _norm_domain(req.domain, req.email)
    eml = req.email.strip().lower()
    ph = "".join(c for c in req.phone if c.isdigit())
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT * FROM crm_leads
                   WHERE (domain <> '' AND lower(domain) = %s)
                      OR (email <> '' AND lower(email) = %s)
                      OR (phone <> '' AND regexp_replace(phone, '\\D', '', 'g') = %s AND %s <> '')
                   LIMIT 1""",
                (dom, eml, ph, ph),
            )
            existing = cur.fetchone()
            if existing:
                return {"deduped": True, "lead": existing}
            prof = {
                "name": {"v": req.name, "c": "f"},
                "site": {"v": dom, "c": "f" if dom else "u"},
                "country": {"v": req.country, "c": "f"},
                "email": {"v": eml, "c": "f" if eml else "u"},
                "phone": {"v": req.phone, "c": "f" if req.phone else "u"},
                "contact": {"v": req.contact, "c": "f" if req.contact else "u"},
            }
            cur.execute(
                """INSERT INTO crm_leads (name, country, city, tz_offset, lang, domain, email, phone, contact, source, status, profile_json)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'pending_confirm',%s::jsonb) RETURNING *""",
                (req.name, req.country, req.city, req.tz_offset, req.lang, dom, eml, req.phone, req.contact, req.source, json.dumps(prof, ensure_ascii=False)),
            )
            lead = cur.fetchone()
        conn.commit()
    await emit_event("lead", "lead", lead["id"], "rev", f"新线索「{lead['name']}」待负责人确认入库")
    return {"deduped": False, "lead": lead}


@router.get("/leads")
def list_leads(user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT *,
                   (SELECT COUNT(*) FROM outreach_touches t WHERE t.lead_id = crm_leads.id) AS touch_count,
                   (SELECT t.status FROM outreach_touches t WHERE t.lead_id = crm_leads.id ORDER BY t.seq LIMIT 1) AS draft_status
                   FROM crm_leads ORDER BY id DESC LIMIT 100"""
            )
            return cur.fetchall()


@router.get("/leads/{lead_id}")
def get_lead(lead_id: int, user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM crm_leads WHERE id = %s", (lead_id,))
            lead = cur.fetchone()
            if not lead:
                raise HTTPException(status_code=404, detail="Lead not found")
            cur.execute("SELECT * FROM outreach_touches WHERE lead_id = %s ORDER BY seq", (lead_id,))
            touches = cur.fetchall()
            cur.execute("SELECT * FROM lead_messages WHERE lead_id = %s ORDER BY id", (lead_id,))
            messages = cur.fetchall()
    return {"lead": lead, "touches": touches, "messages": messages}


@router.post("/leads/{lead_id}/enrich")
async def enrich_lead(lead_id: int, user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM crm_leads WHERE id = %s", (lead_id,))
            lead = cur.fetchone()
            if not lead:
                raise HTTPException(status_code=404, detail="Lead not found")
    sys_p = "你是 Soulighting 外贸销售助理。只根据已知资料总结，严禁编造事实，每项标注「已查到」或「推测」。"
    usr_p = f"客户：{lead['name']}，国家：{lead['country']}，域名：{lead['domain']}，邮箱：{lead['email']}，来源：{lead['source']}。"
    llm_res = await run_task("enr", sys_p, usr_p)
    note = llm_res["text"] if llm_res["used_llm"] else f"【已查到】来源 {lead['source']}，区域 {lead['country']}；【推测】商业照明项目客户，需负责人核实年采购额与决策人。"
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE crm_leads SET ai_note = %s, updated_at = NOW() WHERE id = %s RETURNING *", (note, lead_id))
            updated = cur.fetchone()
        conn.commit()
    await emit_event("lead", "lead", lead_id, "info", f"已完成 {lead['name']} 资料分析")
    return updated


@router.post("/leads/{lead_id}/confirm-crm")
async def confirm_crm(lead_id: int, user: dict = Depends(require_perm("can_onboard_crm"))):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE crm_leads
                   SET in_crm = TRUE, status = 'confirmed',
                       gz_sync_status = CASE WHEN gz_sync_status IN ('synced', 'linked_existing') THEN gz_sync_status ELSE 'pending' END,
                       gz_owner_name = 'SUKIE', gz_sync_error = '', updated_at = NOW()
                   WHERE id = %s RETURNING *""",
                (lead_id,),
            )
            lead = cur.fetchone()
            if not lead:
                raise HTTPException(status_code=404, detail="Lead not found")
        conn.commit()
    await emit_event("lead", "lead", lead_id, "done", f"负责人已确认入库并加入广州CRM队列（归属 SUKIE）：{lead['name']}")
    return lead


@router.post("/leads/{lead_id}/sync-gz")
async def retry_sync_gz(lead_id: int, user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE crm_leads
                   SET in_crm = TRUE,
                       gz_sync_status = CASE WHEN gz_sync_status IN ('synced', 'linked_existing') THEN gz_sync_status ELSE 'pending' END,
                       gz_owner_name = 'SUKIE', gz_sync_error = '', updated_at = NOW()
                   WHERE id = %s RETURNING *""",
                (lead_id,),
            )
            lead = cur.fetchone()
            if not lead:
                raise HTTPException(status_code=404, detail="Lead not found")
        conn.commit()
    await emit_event("lead", "lead", lead_id, "info", f"已触发重推广州CRM（SUKIE）：{lead['name']}")
    return lead


@router.post("/leads/{lead_id}/drop")
async def drop_lead(lead_id: int, user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE crm_leads SET status = 'dropped', updated_at = NOW() WHERE id = %s RETURNING *", (lead_id,))
            lead = cur.fetchone()
            if not lead:
                raise HTTPException(status_code=404, detail="Lead not found")
        conn.commit()
    return lead


@router.post("/leads/bulk-confirm")
async def bulk_confirm_crm(req: BulkConfirmReq, user: dict = Depends(require_perm("can_onboard_crm"))):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            if req.lead_ids:
                cur.execute(
                    """UPDATE crm_leads
                       SET in_crm = TRUE, status = 'confirmed',
                           gz_sync_status = CASE WHEN gz_sync_status IN ('synced', 'linked_existing') THEN gz_sync_status ELSE 'pending' END,
                           gz_owner_name = 'SUKIE', gz_sync_error = '', updated_at = NOW()
                       WHERE id = ANY(%s) RETURNING id""",
                    (req.lead_ids,),
                )
            else:
                cur.execute(
                    """UPDATE crm_leads
                       SET in_crm = TRUE, status = 'confirmed',
                           gz_sync_status = CASE WHEN gz_sync_status IN ('synced', 'linked_existing') THEN gz_sync_status ELSE 'pending' END,
                           gz_owner_name = 'SUKIE', gz_sync_error = '', updated_at = NOW()
                       WHERE status = 'pending_confirm' RETURNING id"""
                )
            cnt = len(cur.fetchall())
        conn.commit()
    await emit_event("lead", "lead", "bulk", "done", f"已批量确认入库 {cnt} 家客户并推入广州CRM队列（归属 SUKIE）")
    return {"confirmed": cnt}


@router.post("/leads/{lead_id}/outreach/draft")
async def draft_outreach(lead_id: int, req: OutreachDraftReq, user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM crm_leads WHERE id = %s", (lead_id,))
            lead = cur.fetchone()
            if not lead:
                raise HTTPException(status_code=404, detail="Lead not found")
    return await create_outreach_draft(lead, req.subject, req.body, req.send_hour_local, req.gap_days, req.max_touches, req.mailbox_id, req.layout_style)


@router.post("/leads/{lead_id}/onboard-and-draft")
async def onboard_and_draft(lead_id: int, req: OutreachDraftReq | None = None, user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE crm_leads
                   SET in_crm = TRUE, status = 'confirmed',
                       gz_sync_status = CASE WHEN gz_sync_status IN ('synced', 'linked_existing') THEN gz_sync_status ELSE 'pending' END,
                       gz_owner_name = 'SUKIE', gz_sync_error = '', updated_at = NOW()
                   WHERE id = %s RETURNING *""",
                (lead_id,),
            )
            lead = cur.fetchone()
            if not lead:
                raise HTTPException(status_code=404, detail="Lead not found")
        conn.commit()
    r = req or OutreachDraftReq()
    res = await create_outreach_draft(lead, r.subject, r.body, r.send_hour_local, r.gap_days, r.max_touches, r.mailbox_id, r.layout_style)
    return {"lead": lead, **res}


@router.post("/leads/{lead_id}/outreach/approve")
async def approve_outreach(lead_id: int, req: ApproveOutreachReq | None = None, user: dict = Depends(require_perm("can_send_outreach"))):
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


@router.post("/leads/{lead_id}/outreach/opt-out")
async def opt_out(lead_id: int, user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE outreach_touches SET status = 'cancelled_optout' WHERE lead_id = %s AND status IN ('pending_approval', 'scheduled') RETURNING id", (lead_id,))
            cancelled = len(cur.fetchall())
            cur.execute("UPDATE crm_leads SET status = 'opt_out', updated_at = NOW() WHERE id = %s", (lead_id,))
        conn.commit()
    await emit_event("lead", "lead", lead_id, "rev", f"客户拒收：已取消 {cancelled} 条未发送触达")
    return {"cancelled": cancelled}


@router.post("/leads/{lead_id}/messages/inbound")
async def inbound_message(lead_id: int, req: InboundMsgReq, user: dict = Depends(require_user)):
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
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, name, source, status FROM crm_leads WHERE status = 'pending_confirm' ORDER BY id DESC")
            leads_pending = cur.fetchall()
            cur.execute("SELECT id, qid, customer, version, status FROM quotes WHERE status IN ('missing_cost', 'pending_approval', 'config_invalid') ORDER BY id DESC")
            quotes_pending = cur.fetchall()
            cur.execute("SELECT id, model_code, version, approval_status FROM doc_jobs WHERE ds_status = 'ready' AND approval_status = 'pending' ORDER BY id DESC")
            docs_pending = cur.fetchall()
            cur.execute("SELECT id, lead_id, channel, reply_status FROM lead_messages WHERE reply_status = 'pending_approval' ORDER BY id DESC")
            replies_pending = cur.fetchall()
    return {
        "leads_pending": leads_pending,
        "quotes_pending": quotes_pending,
        "docs_pending": docs_pending,
        "replies_pending": replies_pending,
    }
