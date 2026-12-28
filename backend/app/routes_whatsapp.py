"""WhatsApp Cloud API endpoints: Meta webhook verification/events, config, templates, send & inbox."""
import hmac
import json
from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
from .auth import require_any_perm, require_perm, require_user
from .db import pool
from .whatsapp_service import (
    draft_wa_copy, get_wa_config, save_wa_config,
    send_wa_message, sync_wa_templates, test_wa_connection,
)
from .whatsapp_webhook import process_webhook_payload, verify_webhook_signature

router = APIRouter(prefix="/api/v1", tags=["whatsapp"])


class WaConfigReq(BaseModel):
    enabled: bool | None = None
    phone_number_id: str | None = None
    waba_id: str | None = None
    graph_version: str | None = None
    access_token: str | None = None
    app_secret: str | None = None
    clear_access_token: bool = False
    clear_app_secret: bool = False


class WaDraftReq(BaseModel):
    lead_id: int
    mode: str = "outreach"
    inbound_text: str = ""


class WaSendReq(BaseModel):
    lead_id: int | None = None
    to_phone: str
    msg_type: str = "text"
    text: str = ""
    template_name: str = "hello_world"
    template_lang: str = "en_US"
    template_params: list[str] = []
    use_outreach_card: bool = False
    approve_message_id: int | None = None


@router.get("/whatsapp/webhook")
def verify_wa_webhook(
    hub_mode: str = Query("", alias="hub.mode"),
    hub_verify_token: str = Query("", alias="hub.verify_token"),
    hub_challenge: str = Query("", alias="hub.challenge"),
):
    cfg = get_wa_config(False)
    if hub_mode == "subscribe" and cfg.get("verify_token") and hmac.compare_digest(hub_verify_token, cfg["verify_token"]):
        return PlainTextResponse(hub_challenge)
    raise HTTPException(status_code=403, detail="Invalid verify token")


@router.post("/whatsapp/webhook")
async def receive_wa_webhook(request: Request):
    raw = await request.body()
    sig = request.headers.get("X-Hub-Signature-256", "")
    if not verify_webhook_signature(raw, sig):
        raise HTTPException(status_code=403, detail="Invalid webhook signature")
    try:
        payload = json.loads(raw.decode("utf-8") or "{}")
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON")
    res = await process_webhook_payload(payload)
    return {"ok": True, **res}


@router.get("/whatsapp/config")
def api_get_wa_config(user: dict = Depends(require_any_perm("view_outreach", "agent_outreach_draft", "can_send_outreach", "agent_outreach_mailbox"))):
    cfg = get_wa_config(False)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS c FROM whatsapp_templates")
            tpl_cnt = int(cur.fetchone()["c"])
            cur.execute("SELECT COUNT(*) AS c FROM whatsapp_messages")
            msg_cnt = int(cur.fetchone()["c"])
            cur.execute("SELECT COUNT(*) AS c FROM whatsapp_messages WHERE reply_status = 'pending_approval'")
            pend_cnt = int(cur.fetchone()["c"])
    return {**cfg, "templates_count": tpl_cnt, "messages_count": msg_cnt, "pending_replies": pend_cnt}


@router.put("/whatsapp/config")
def api_save_wa_config(req: WaConfigReq, user: dict = Depends(require_any_perm("agent_outreach_mailbox", "can_manage_llm"))):
    return {"ok": True, "config": save_wa_config(req.model_dump())}


@router.post("/whatsapp/test")
async def api_test_wa(user: dict = Depends(require_any_perm("agent_outreach_mailbox", "can_manage_llm"))):
    try:
        return await test_wa_connection()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/whatsapp/templates")
def api_list_wa_templates(user: dict = Depends(require_any_perm("view_outreach", "agent_outreach_draft", "can_send_outreach", "agent_outreach_mailbox"))):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, meta_id, name, language, category, status, components_json, synced_at FROM whatsapp_templates ORDER BY name, language")
            rows = cur.fetchall()
    return {"templates": rows}


@router.post("/whatsapp/templates/sync")
async def api_sync_wa_templates(user: dict = Depends(require_perm("can_send_outreach"))):
    try:
        rows = await sync_wa_templates()
        return {"ok": True, "templates": rows}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/whatsapp/messages")
def api_list_wa_messages(lead_id: int | None = None, limit: int = 50, user: dict = Depends(require_any_perm("view_outreach", "agent_outreach_draft", "can_send_outreach", "agent_outreach_mailbox"))):
    lim = max(1, min(200, int(limit)))
    with pool.connection() as conn:
        with conn.cursor() as cur:
            if lead_id:
                cur.execute(
                    """SELECT id, lead_id, wa_id, contact_name, direction, msg_type, wamid, body,
                              template_name, media_id, media_mime, status, error_detail, reply_draft, reply_status, created_at
                       FROM whatsapp_messages WHERE lead_id = %s ORDER BY id ASC LIMIT %s""",
                    (lead_id, lim),
                )
                rows = cur.fetchall()
                cur.execute(
                    """SELECT EXISTS(
                           SELECT 1 FROM whatsapp_messages
                           WHERE lead_id = %s AND direction = 'in' AND created_at >= NOW() - INTERVAL '24 hours'
                       ) AS open_24h""",
                    (lead_id,),
                )
                win_open = bool(cur.fetchone()["open_24h"])
            else:
                cur.execute(
                    """SELECT m.id, m.lead_id, l.name AS lead_name, m.wa_id, m.contact_name, m.direction,
                              m.msg_type, m.wamid, m.body, m.template_name, m.status, m.error_detail, m.reply_status, m.created_at
                       FROM whatsapp_messages m
                       LEFT JOIN crm_leads l ON l.id = m.lead_id
                       ORDER BY m.id DESC LIMIT %s""",
                    (lim,),
                )
                rows = cur.fetchall()
                win_open = False
    return {"messages": rows, "window_open": win_open}


@router.post("/whatsapp/draft-text")
async def api_draft_wa_text(req: WaDraftReq, user: dict = Depends(require_perm("agent_outreach_draft"))):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM crm_leads WHERE id = %s", (req.lead_id,))
            lead = cur.fetchone()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    txt = await draft_wa_copy(lead, req.mode, req.inbound_text)
    return {"ok": True, "text": txt}


@router.post("/whatsapp/send")
async def api_send_wa(req: WaSendReq, user: dict = Depends(require_perm("can_send_outreach"))):
    media_path = ""
    if req.use_outreach_card and req.lead_id:
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT card_image_path FROM outreach_touches WHERE lead_id=%s AND card_image_path<>'' ORDER BY id DESC LIMIT 1",
                    (req.lead_id,),
                )
                row = cur.fetchone()
                if row:
                    media_path = row["card_image_path"] or ""
        if not media_path:
            raise HTTPException(status_code=400, detail="请先在上方用「生成视觉图 PNG」版式起草开发信，生成产品卡片图后再发送")
    try:
        return await send_wa_message(
            lead_id=req.lead_id,
            to_phone=req.to_phone,
            msg_type=req.msg_type,
            text=req.text,
            template_name=req.template_name,
            template_lang=req.template_lang,
            template_params=req.template_params,
            media_path=media_path,
            approve_message_id=req.approve_message_id,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))
