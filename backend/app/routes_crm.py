"""CRM lead intake/dedupe, AI enrichment, timezone outreach scheduling, inbound reply, and inbox."""
from datetime import datetime, timedelta, timezone
import json
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from .auth import require_user
from .catalog_sync import pick_matching_products
from .db import pool
from .events import emit_event
from .llm_service import run_task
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


def _compute_slots(tz_offset: int, hm: str, gap_days: int, count: int) -> list[datetime]:
    hh, mm = (int(x) for x in hm.split(":"))
    tz = timezone(timedelta(hours=tz_offset))
    now_local = datetime.now(tz)
    cand = now_local.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if cand <= now_local:
        cand += timedelta(days=1)
    out: list[datetime] = []
    for _ in range(count):
        while cand.weekday() >= 5:
            cand += timedelta(days=1)
        out.append(cand.astimezone(timezone.utc))
        cand += timedelta(days=max(1, gap_days))
    return out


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
async def confirm_crm(lead_id: int, user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE crm_leads SET in_crm = TRUE, status = 'confirmed', updated_at = NOW() WHERE id = %s RETURNING *", (lead_id,))
            lead = cur.fetchone()
            if not lead:
                raise HTTPException(status_code=404, detail="Lead not found")
        conn.commit()
    await emit_event("lead", "lead", lead_id, "done", f"负责人已确认入库：{lead['name']}")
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
async def bulk_confirm_crm(req: BulkConfirmReq, user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            if req.lead_ids:
                cur.execute("UPDATE crm_leads SET in_crm = TRUE, status = 'confirmed', updated_at = NOW() WHERE id = ANY(%s) RETURNING id", (req.lead_ids,))
            else:
                cur.execute("UPDATE crm_leads SET in_crm = TRUE, status = 'confirmed', updated_at = NOW() WHERE status = 'pending_confirm' RETURNING id")
            cnt = len(cur.fetchall())
        conn.commit()
    await emit_event("lead", "lead", "bulk", "done", f"已批量确认入库 {cnt} 家客户")
    return {"confirmed": cnt}


async def _create_outreach_draft(lead: dict, req: OutreachDraftReq) -> dict:
    matched = pick_matching_products(lead, limit=3)
    subject, body, generated_by = req.subject, req.body, "manual"
    if not subject or not body:
        prod_lines = "\n".join(f"- {p['name']} ({p['category']}): {p['headline']} | {p['summary'][:140]} | URL: {p['url']}" for p in matched)
        sys_p = (
            "You are a senior B2B sales specialist at Artdon Lighting (https://artdonlighting.com), an architectural and commercial lighting manufacturer. "
            "Write natural, concise outreach emails grounded ONLY in the client info and Artdon product list provided. "
            "Never invent prices, MOQ, lead times, or certifications."
        )
        usr_p = (
            f"Client: {lead['name']} | Country: {lead['country']} | Website: {lead['domain']}\n"
            f"Client Profile/Summary: {lead.get('ai_note') or ''}\n\n"
            f"Matched Artdon Lighting Products (from artdonlighting.com):\n{prod_lines or 'Commercial Track Lights, Recessed Downlights, Magnetic Track Systems (https://artdonlighting.com)'}\n\n"
            "Write an English B2B outreach email under 150 words. Line 1 MUST be `Subject: ...`, followed by a blank line and body. "
            "Recommend 2-3 specific Artdon products above with their exact artdonlighting.com URLs, ask if they'd like spec sheets/samples, and sign `Artdon Lighting Sales Team`."
        )
        llm_res = await run_task("letter", sys_p, usr_p)
        if llm_res["used_llm"] and llm_res["text"].strip():
            lines = llm_res["text"].strip().splitlines()
            if lines[0].lower().startswith("subject:"):
                subject = subject or lines[0].split(":", 1)[1].strip()
                body = body or "\n".join(lines[1:]).strip()
            else:
                subject = subject or f"Architectural & Commercial Lighting Solutions for {lead['name']}"
                body = body or llm_res["text"].strip()
            generated_by = f"llm:{llm_res['provider']}"
        else:
            p_links = "\n".join(f"- {p['name']}: {p['url']}" for p in matched)
            subject = subject or f"Commercial Lighting Partnership with Artdon Lighting — {lead['name']}"
            body = body or f"Dear {lead['contact'] or 'Team'},\n\nWe are Artdon Lighting (https://artdonlighting.com), an architectural & commercial LED lighting manufacturer.\nBased on your projects, you may be interested in:\n{p_links}\n\nWould you like our latest catalog and spec sheets?\n\nBest regards,\nArtdon Lighting Sales Team"
            generated_by = "template"
    slots = _compute_slots(int(lead["tz_offset"]), req.send_hour_local, req.gap_days, max(1, min(4, req.max_touches)))
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM outreach_touches WHERE lead_id = %s AND status IN ('draft', 'pending_approval', 'scheduled')", (lead["id"],))
            rows = []
            for idx, dt_utc in enumerate(slots, 1):
                cur.execute(
                    """INSERT INTO outreach_touches (lead_id, seq, touch_name, subject, body, scheduled_utc, status)
                       VALUES (%s, %s, %s, %s, %s, %s, 'pending_approval') RETURNING *""",
                    (lead["id"], idx, "开发信" if idx == 1 else f"跟进 {idx - 1}", subject, body, dt_utc),
                )
                rows.append(cur.fetchone())
        conn.commit()
    await emit_event("lead", "lead", lead["id"], "rev", f"已起草 {lead['name']} 开发信（{generated_by}，含 {len(matched)} 款官网产品）")
    return {"generated_by": generated_by, "matched_products": matched, "touches": rows}


@router.post("/leads/{lead_id}/outreach/draft")
async def draft_outreach(lead_id: int, req: OutreachDraftReq, user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM crm_leads WHERE id = %s", (lead_id,))
            lead = cur.fetchone()
            if not lead:
                raise HTTPException(status_code=404, detail="Lead not found")
    return await _create_outreach_draft(lead, req)


@router.post("/leads/{lead_id}/onboard-and-draft")
async def onboard_and_draft(lead_id: int, req: OutreachDraftReq | None = None, user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE crm_leads SET in_crm = TRUE, status = 'confirmed', updated_at = NOW() WHERE id = %s RETURNING *", (lead_id,))
            lead = cur.fetchone()
            if not lead:
                raise HTTPException(status_code=404, detail="Lead not found")
        conn.commit()
    res = await _create_outreach_draft(lead, req or OutreachDraftReq())
    return {"lead": lead, **res}


@router.post("/leads/{lead_id}/outreach/approve")
async def approve_outreach(lead_id: int, user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE outreach_touches SET status = 'scheduled' WHERE lead_id = %s AND status = 'pending_approval' RETURNING *", (lead_id,))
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
async def approve_reply(lead_id: int, user: dict = Depends(require_user)):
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
