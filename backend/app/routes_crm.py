"""CRM lead intake/dedupe, AI enrichment, timezone outreach scheduling, inbound reply, and inbox."""
from __future__ import annotations

from datetime import datetime
import json
from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel
from .auth import actor_owner, require_perm, require_user, require_any_perm
from .country_scope import allowed_country_variants, assert_country_allowed, assert_lead_allowed, assert_leads_allowed
from .db import pool
from .events import emit_event
from .gz_crm_index import match_gz_customer
from .llm_service import run_task
from .routes_crm_outreach import router as crm_outreach_router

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


class LeadLevelReq(BaseModel):
    customer_level: str


class LeadNoteReq(BaseModel):
    review_note: str = ""


class ConfirmCrmReq(BaseModel):
    customer_level: str = ""
    review_note: str | None = None


class BulkConfirmReq(BaseModel):
    lead_ids: list[int] | None = None
    lead_levels: dict[str, str] | None = None
    default_level: str = ""
    lead_notes: dict[str, str] | None = None
    bulk_note: str = ""


VALID_GZ_LEVELS = ("P0", "P1", "P2", "P3", "P4", "P5", "Blacklist")
GZ_LEVEL_LOOKUP = {v.lower(): v for v in VALID_GZ_LEVELS}


def _norm_gz_level(val: str) -> str:
    return GZ_LEVEL_LOOKUP.get(str(val or "").strip().lower(), "")


def _suggest_gz_level(lead: dict) -> str:
    cur_lvl = _norm_gz_level(lead.get("customer_level") or "")
    if cur_lvl:
        return cur_lvl
    rj = lead.get("research_json") or {}
    pj = lead.get("profile_json") or {}
    raw_score = rj.get("fit_score") or (pj.get("fit_score") or {}).get("v") or 0
    try:
        sc = int(float(raw_score))
    except (TypeError, ValueError):
        sc = 0
    if sc >= 92:
        return "P1"
    if sc >= 85:
        return "P2"
    if sc >= 70:
        return "P3"
    if sc > 0:
        return "P4"
    return "P3"


def _norm_domain(site: str, email: str) -> str:
    raw = (site or "").strip().lower()
    if not raw and "@" in email:
        raw = email.split("@", 1)[1].strip().lower()
    raw = raw.replace("https://", "").replace("http://", "").split("/")[0]
    return raw[4:] if raw.startswith("www.") else raw


@router.post("/leads")
async def create_lead(req: LeadCreateReq, user: dict = Depends(require_perm("agent_crm_edit"))):
    assert_country_allowed(user, req.country)
    dom, eml = _norm_domain(req.domain, req.email), req.email.strip().lower()
    ph = "".join(c for c in req.phone if c.isdigit())
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT * FROM crm_leads WHERE (domain <> '' AND lower(domain) = %s)
                      OR (email <> '' AND lower(email) = %s) OR (phone <> '' AND regexp_replace(phone, '\\D', '', 'g') = %s AND %s <> '') LIMIT 1""",
                (dom, eml, ph, ph),
            )
            existing = cur.fetchone()
            if existing:
                assert_country_allowed(user, existing.get("country"))
                return {"deduped": True, "lead": existing}
            prof = {
                "name": {"v": req.name, "c": "f"},
                "site": {"v": dom, "c": "f" if dom else "u"},
                "country": {"v": req.country, "c": "f"},
                "email": {"v": eml, "c": "f" if eml else "u"},
                "phone": {"v": req.phone, "c": "f" if req.phone else "u"},
                "contact": {"v": req.contact, "c": "f" if req.contact else "u"},
            }
            gz = match_gz_customer(cur, domain=dom, name=req.name, emails=[eml] if eml else [], phones=[req.phone] if req.phone else [])
            gz_st = "linked_existing" if gz else "none"
            gz_code = gz["code"][:40] if gz else ""
            gz_uuid = gz["public_id"][:60] if gz else ""
            gz_owner = (gz["owner_name"] or "")[:60] if gz else ""
            cur.execute(
                """INSERT INTO crm_leads
                   (name, country, city, tz_offset, lang, domain, email, phone, contact, source, status,
                    profile_json, gz_sync_status, gz_customer_code, gz_customer_uuid, gz_owner_name)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'pending_confirm',%s::jsonb,%s,%s,%s,%s) RETURNING *""",
                (req.name, req.country, req.city, req.tz_offset, req.lang, dom, eml, req.phone, req.contact, req.source,
                 json.dumps(prof, ensure_ascii=False), gz_st, gz_code, gz_uuid, gz_owner),
            )
            lead = cur.fetchone()
        conn.commit()
    ev_note = f"广州 CRM 已有客户（{gz_code} · 归属 {gz_owner}）" if gz else "待负责人确认入库"
    await emit_event("lead", "lead", lead["id"], "rev", f"新线索「{lead['name']}」{ev_note}")
    return {"deduped": False, "gz_matched": bool(gz), "lead": lead}


@router.get("/leads")
def list_leads(user: dict = Depends(require_any_perm("view_crm", "view_discovery", "agent_crm_edit", "can_onboard_crm"))):
    up, cv = user.get("perms") or {}, allowed_country_variants(user)
    wh = [] if any(up.get(k) for k in ("view_crm", "agent_crm_edit", "can_onboard_crm")) else ["source NOT IN ('广州CRM自建', 'manual')"]
    if cv: wh.append("LOWER(TRIM(country)) = ANY(%s)")
    flt = ("WHERE " + " AND ".join(wh)) if wh else ""
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(f"""SELECT *, (SELECT COUNT(*) FROM outreach_touches t WHERE t.lead_id = crm_leads.id) AS touch_count, (SELECT t.status FROM outreach_touches t WHERE t.lead_id = crm_leads.id ORDER BY t.seq LIMIT 1) AS draft_status FROM crm_leads {flt} ORDER BY id DESC LIMIT 300""", (cv,) if cv else ())
        return cur.fetchall()


@router.get("/leads/{lead_id}")
def get_lead(lead_id: int, user: dict = Depends(require_any_perm("view_crm", "view_discovery", "agent_crm_edit", "can_onboard_crm"))):
    assert_lead_allowed(user, lead_id)
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM crm_leads WHERE id = %s", (lead_id,))
        lead = cur.fetchone()
        if not lead: raise HTTPException(status_code=404, detail="Lead not found")
        cur.execute("SELECT * FROM outreach_touches WHERE lead_id = %s ORDER BY seq", (lead_id,))
        touches = cur.fetchall()
        cur.execute("SELECT * FROM lead_messages WHERE lead_id = %s ORDER BY id", (lead_id,))
        return {"lead": lead, "touches": touches, "messages": cur.fetchall()}


@router.post("/leads/{lead_id}/enrich")
async def enrich_lead(lead_id: int, user: dict = Depends(require_perm("agent_crm_edit"))):
    assert_lead_allowed(user, lead_id)
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM crm_leads WHERE id = %s", (lead_id,))
        lead = cur.fetchone()
        if not lead: raise HTTPException(status_code=404, detail="Lead not found")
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


@router.put("/leads/{lead_id}/level")
async def update_lead_level(lead_id: int, req: LeadLevelReq, user: dict = Depends(require_perm("agent_crm_edit"))):
    assert_lead_allowed(user, lead_id)
    lvl = _norm_gz_level(req.customer_level)
    if not lvl:
        raise HTTPException(status_code=400, detail="无效客户等级，可选：P0-P5 / Blacklist")
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE crm_leads SET customer_level = %s, updated_at = NOW() WHERE id = %s RETURNING *",
                (lvl, lead_id),
            )
            lead = cur.fetchone()
            if not lead:
                raise HTTPException(status_code=404, detail="Lead not found")
        conn.commit()
    return lead


@router.put("/leads/{lead_id}/note")
async def update_lead_note(lead_id: int, req: LeadNoteReq, user: dict = Depends(require_perm("agent_crm_edit"))):
    assert_lead_allowed(user, lead_id)
    note = req.review_note.strip()[:600]
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE crm_leads
                   SET review_note = %s,
                       gz_sync_status = CASE
                           WHEN in_crm = TRUE AND gz_sync_status IN ('synced', 'linked_existing') AND %s <> '' THEN 'pending'
                           ELSE gz_sync_status
                       END,
                       updated_at = NOW()
                   WHERE id = %s RETURNING *""",
                (note, note, lead_id),
            )
            lead = cur.fetchone()
            if not lead:
                raise HTTPException(status_code=404, detail="Lead not found")
        conn.commit()
    if lead.get("in_crm") and lead.get("gz_sync_status") == "pending" and note:
        await emit_event("lead", "lead", lead_id, "info", f"已更新审核备注并加入广州CRM同步队列：{lead['name']}")
    return lead


@router.post("/leads/{lead_id}/confirm-crm")
async def confirm_crm(lead_id: int, req: ConfirmCrmReq | None = Body(default=None), user: dict = Depends(require_perm("can_onboard_crm"))):
    assert_lead_allowed(user, lead_id)
    act_sub, act_name, act_gz_uid = actor_owner(user)
    req_lvl = _norm_gz_level(req.customer_level if req else "")
    has_req_note = req is not None and req.review_note is not None
    req_note = (req.review_note or "").strip()[:600] if has_req_note else ""
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, name, customer_level, review_note, research_json, profile_json FROM crm_leads WHERE id = %s",
                (lead_id,),
            )
            existing = cur.fetchone()
            if not existing:
                raise HTTPException(status_code=404, detail="Lead not found")
            final_lvl = req_lvl or _suggest_gz_level(existing)
            final_note = req_note if has_req_note else str(existing.get("review_note") or "").strip()[:600]
            cur.execute(
                """UPDATE crm_leads
                   SET in_crm = TRUE, status = 'confirmed', customer_level = %s, review_note = %s,
                       confirmed_by = %s, confirmed_by_name = %s, confirmed_by_gz_uid = %s, confirmed_at = NOW(),
                       gz_sync_status = 'pending',
                       gz_owner_name = CASE WHEN gz_sync_status IN ('synced', 'linked_existing') AND gz_customer_uuid <> '' AND gz_owner_name <> '' THEN gz_owner_name ELSE %s END,
                       gz_sync_error = '', updated_at = NOW()
                   WHERE id = %s RETURNING *""",
                (final_lvl, final_note, act_sub, act_name, act_gz_uid, act_name, lead_id),
            )
            lead = cur.fetchone()
        conn.commit()
    await emit_event("lead", "lead", lead_id, "done", f"{act_name} 已确认入库（{final_lvl}）并加入广州CRM队列（归属 {lead.get('gz_owner_name') or act_name}）：{lead['name']}")
    return lead


@router.post("/leads/{lead_id}/sync-gz")
async def retry_sync_gz(lead_id: int, user: dict = Depends(require_perm("can_onboard_crm"))):
    assert_lead_allowed(user, lead_id)
    act_sub, act_name, act_gz_uid = actor_owner(user)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE crm_leads
                   SET in_crm = TRUE,
                       confirmed_by = CASE WHEN confirmed_by <> '' THEN confirmed_by ELSE %s END,
                       confirmed_by_name = CASE WHEN confirmed_by <> '' THEN confirmed_by_name ELSE %s END,
                       confirmed_by_gz_uid = CASE WHEN confirmed_by <> '' THEN confirmed_by_gz_uid ELSE %s END,
                       confirmed_at = COALESCE(confirmed_at, NOW()),
                       gz_sync_status = 'pending',
                       gz_owner_name = CASE WHEN gz_sync_status IN ('synced', 'linked_existing') AND gz_customer_uuid <> '' AND gz_owner_name <> '' THEN gz_owner_name WHEN confirmed_by <> '' AND gz_owner_name <> '' THEN gz_owner_name ELSE %s END,
                       gz_sync_error = '', updated_at = NOW()
                   WHERE id = %s RETURNING *""",
                (act_sub, act_name, act_gz_uid, act_name, lead_id),
            )
            lead = cur.fetchone()
            if not lead:
                raise HTTPException(status_code=404, detail="Lead not found")
        conn.commit()
    await emit_event("lead", "lead", lead_id, "info", f"{act_name} 已触发重推广州CRM（归属 {lead.get('gz_owner_name') or act_name}）：{lead['name']}")
    return lead


@router.post("/leads/{lead_id}/drop")
async def drop_lead(lead_id: int, user: dict = Depends(require_perm("agent_crm_edit"))):
    assert_lead_allowed(user, lead_id)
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
    act_sub, act_name, act_gz_uid = actor_owner(user)
    lvl_map, note_map, bulk_note, def_lvl = req.lead_levels or {}, req.lead_notes or {}, req.bulk_note.strip()[:240], _norm_gz_level(req.default_level)
    cv = allowed_country_variants(user)
    if req.lead_ids: assert_leads_allowed(user, req.lead_ids)
    with pool.connection() as conn, conn.cursor() as cur:
        if req.lead_ids: cur.execute("SELECT id, customer_level, review_note, research_json, profile_json FROM crm_leads WHERE id = ANY(%s)", (req.lead_ids,))
        elif cv: cur.execute("SELECT id, customer_level, review_note, research_json, profile_json FROM crm_leads WHERE status = 'pending_confirm' AND LOWER(TRIM(country)) = ANY(%s)", (cv,))
        else: cur.execute("SELECT id, customer_level, review_note, research_json, profile_json FROM crm_leads WHERE status = 'pending_confirm'")
        rows = cur.fetchall()
        for r in rows:
            lid = int(r["id"])
            final_lvl = _norm_gz_level(lvl_map.get(str(lid), "")) or _norm_gz_level(r.get("customer_level") or "") or def_lvl or _suggest_gz_level(r)
            base_note = (note_map[str(lid)] if str(lid) in note_map else (r.get("review_note") or "")).strip()
            final_note = (f"{base_note}；{bulk_note}" if base_note else bulk_note)[:600] if (bulk_note and bulk_note not in base_note) else base_note[:600]
            cur.execute("UPDATE crm_leads SET in_crm = TRUE, status = 'confirmed', customer_level = %s, review_note = %s, confirmed_by = %s, confirmed_by_name = %s, confirmed_by_gz_uid = %s, confirmed_at = NOW(), gz_sync_status = 'pending', gz_owner_name = CASE WHEN gz_sync_status IN ('synced', 'linked_existing') AND gz_customer_uuid <> '' AND gz_owner_name <> '' THEN gz_owner_name ELSE %s END, gz_sync_error = '', updated_at = NOW() WHERE id = %s", (final_lvl, final_note, act_sub, act_name, act_gz_uid, act_name, lid))
        cnt = len(rows)
        conn.commit()
    await emit_event("lead", "lead", "bulk", "done", f"{act_name} 已批量确认入库 {cnt} 家客户并推入广州CRM队列（归属 {act_name}）")
    return {"confirmed": cnt, "owner_name": act_name}


router.include_router(crm_outreach_router)
