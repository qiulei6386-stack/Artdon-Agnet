"""Meta WhatsApp Cloud API webhook verification, event processing, lead matching & AI reply draft."""
import hashlib
import hmac
import json
from typing import Any
from .db import pool
from .events import emit_event
from .pricing import parse_command
from .whatsapp_service import _ensure_config_row, draft_wa_copy, get_wa_config, normalize_wa_phone


def verify_webhook_signature(raw_body: bytes, sig_header: str) -> bool:
    secret = get_wa_config(True).get("app_secret") or ""
    if not secret:
        return True
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, sig_header or "")


def _match_or_create_lead(cur, wa_id: str, contact_name: str) -> int:
    tail = wa_id[-8:] if len(wa_id) >= 8 else wa_id
    cur.execute(
        """SELECT id FROM crm_leads WHERE (phone <> '' AND (regexp_replace(phone,'\\D','','g')=%s OR right(regexp_replace(phone,'\\D','','g'),8)=%s))
              OR (research_json->'contacts_verified'->'whatsapp')::text ILIKE %s ORDER BY id DESC LIMIT 1""",
        (wa_id, tail, f"%{tail}%"),
    )
    row = cur.fetchone()
    if row:
        return int(row["id"])
    prof = {"name": {"v": contact_name or f"WA +{wa_id}", "c": "f"}, "phone": {"v": f"+{wa_id}", "c": "f"}}
    cur.execute(
        """INSERT INTO crm_leads (name, country, tz_offset, lang, phone, contact, source, status, in_crm, profile_json)
           VALUES (%s, '', 8, '英语', %s, %s, 'WhatsApp 主动询盘', 'replied', TRUE, %s::jsonb) RETURNING id""",
        (contact_name or f"WhatsApp +{wa_id}", f"+{wa_id}", contact_name, json.dumps(prof, ensure_ascii=False)),
    )
    return int(cur.fetchone()["id"])


def _extract_inbound_text(msg: dict[str, Any]) -> tuple[str, str, str]:
    mt = msg.get("type") or "text"
    if mt == "text":
        return mt, str((msg.get("text") or {}).get("body") or ""), ""
    if mt in ("image", "document", "video", "audio"):
        obj = msg.get(mt) or {}
        return mt, str(obj.get("caption") or f"[{mt}]"), str(obj.get("id") or "")
    if mt == "button":
        return mt, str((msg.get("button") or {}).get("text") or "[button]"), ""
    if mt == "interactive":
        inter = msg.get("interactive") or {}
        btn = inter.get("button_reply") or inter.get("list_reply") or {}
        return mt, str(btn.get("title") or "[interactive]"), ""
    return mt, f"[{mt}]", ""


async def process_webhook_payload(payload: dict[str, Any]) -> dict[str, Any]:
    inbound_count = status_count = 0
    pending_drafts: list[tuple[int, int, str]] = []
    with pool.connection() as conn:
        with conn.cursor() as cur:
            _ensure_config_row(cur)
            cur.execute("UPDATE whatsapp_config SET last_webhook_at = NOW() WHERE id = 1")
            for entry in payload.get("entry") or []:
                for ch in entry.get("changes") or []:
                    val, field = ch.get("value") or {}, ch.get("field") or "messages"
                    for st in val.get("statuses") or []:
                        errs = "; ".join(str(e.get("message") or e.get("title") or "") for e in (st.get("errors") or []))
                        cur.execute("UPDATE whatsapp_messages SET status=%s, error_detail=%s, updated_at=NOW() WHERE wamid=%s",
                                    (str(st.get("status") or ""), errs[:240], str(st.get("id") or "")))
                        status_count += 1
                    contacts = {str(c.get("wa_id") or ""): ((c.get("profile") or {}).get("name") or "") for c in (val.get("contacts") or [])}
                    msgs = val.get("messages") or (val.get("message_echoes") if field == "smb_message_echoes" else []) or []
                    for m in msgs:
                        wamid = str(m.get("id") or "")
                        if not wamid:
                            continue
                        cur.execute("SELECT id FROM whatsapp_messages WHERE wamid = %s", (wamid,))
                        if cur.fetchone():
                            continue
                        is_echo = field == "smb_message_echoes"
                        wa_id = normalize_wa_phone(str(m.get("to") if is_echo else m.get("from") or ""))
                        if not wa_id:
                            continue
                        lead_id = _match_or_create_lead(cur, wa_id, contacts.get(wa_id, ""))
                        mt, body, media_id = _extract_inbound_text(m)
                        cur.execute(
                            """INSERT INTO whatsapp_messages
                               (lead_id, wa_id, contact_name, direction, msg_type, wamid, body, media_id, status, reply_status, raw_json)
                               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb) RETURNING id""",
                            (lead_id, wa_id, contacts.get(wa_id, ""), "echo" if is_echo else "in", mt, wamid, body, media_id,
                             "sent" if is_echo else "received", "none" if is_echo else "pending_approval", json.dumps(m, ensure_ascii=False)),
                        )
                        mid = int(cur.fetchone()["id"])
                        inbound_count += 1
                        if not is_echo:
                            cur.execute("UPDATE outreach_touches SET status='cancelled_replied' WHERE lead_id=%s AND status IN ('pending_approval','scheduled')", (lead_id,))
                            cur.execute("UPDATE crm_leads SET status='replied', updated_at=NOW() WHERE id=%s", (lead_id,))
                            pending_drafts.append((mid, lead_id, body))
        conn.commit()
    for mid, lead_id, body in pending_drafts:
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM crm_leads WHERE id = %s", (lead_id,))
                lead = cur.fetchone()
        draft, ext = await draft_wa_copy(lead, "reply", body), parse_command(body)
        miss = [k for k in ("product", "power", "qty", "currency") if not ext.get(k)]
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE whatsapp_messages SET reply_draft=%s, updated_at=NOW() WHERE id=%s", (draft, mid))
                cur.execute(
                    """INSERT INTO lead_messages (lead_id, channel, direction, body, extracted_json, missing_json, reply_draft, reply_status)
                       VALUES (%s,'wa','in',%s,%s::jsonb,%s::jsonb,%s,'pending_approval')""",
                    (lead_id, body, json.dumps(ext, ensure_ascii=False), json.dumps(miss, ensure_ascii=False), draft),
                )
            conn.commit()
        await emit_event("lead", "lead", lead_id, "rev", "收到客户 WhatsApp 消息，AI 已起草回复待审批")
    return {"inbound": inbound_count, "statuses": status_count}
