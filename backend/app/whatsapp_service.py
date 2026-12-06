"""Meta WhatsApp Cloud API service: config, Graph API messaging/media/templates, webhook & AI copy."""
import hashlib
import hmac
import json
from pathlib import Path
import re
import secrets
from typing import Any
import httpx
from .auth_security import decrypt_secret, encrypt_secret
from .db import pool
from .events import emit_event
from .llm_service import run_task
from .pricing import parse_command

WEBHOOK_URL = "https://raxlio.com/api/v1/whatsapp/webhook"
GRAPH_BASE = "https://graph.facebook.com"


def normalize_wa_phone(raw: str) -> str:
    return re.sub(r"\D", "", raw or "")


def _ensure_config_row(cur) -> dict[str, Any]:
    cur.execute("SELECT * FROM whatsapp_config WHERE id = 1")
    row = cur.fetchone()
    if not row:
        vt = f"artdon_wa_{secrets.token_hex(12)}"
        cur.execute("INSERT INTO whatsapp_config (id, verify_token) VALUES (1, %s) ON CONFLICT (id) DO NOTHING", (vt,))
        cur.execute("SELECT * FROM whatsapp_config WHERE id = 1")
        row = cur.fetchone()
    if not (row.get("verify_token") or "").strip():
        vt = f"artdon_wa_{secrets.token_hex(12)}"
        cur.execute("UPDATE whatsapp_config SET verify_token = %s, updated_at = NOW() WHERE id = 1 RETURNING *", (vt,))
        row = cur.fetchone()
    return row


def get_wa_config(include_secrets: bool = False) -> dict[str, Any]:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            row = _ensure_config_row(cur)
        conn.commit()
    out: dict[str, Any] = {
        "enabled": bool(row["enabled"]), "phone_number_id": row["phone_number_id"], "waba_id": row["waba_id"],
        "display_phone": row["display_phone"], "verified_name": row["verified_name"], "quality_rating": row["quality_rating"],
        "graph_version": row["graph_version"] or "v22.0", "verify_token": row["verify_token"], "webhook_url": WEBHOOK_URL,
        "has_access_token": bool(row["access_token_enc"]), "has_app_secret": bool(row["app_secret_enc"]),
        "last_test_status": row["last_test_status"], "last_webhook_at": row["last_webhook_at"], "updated_at": row["updated_at"],
    }
    if include_secrets:
        out["access_token"] = decrypt_secret(row["access_token_enc"]) if row["access_token_enc"] else ""
        out["app_secret"] = decrypt_secret(row["app_secret_enc"]) if row["app_secret_enc"] else ""
    return out


def save_wa_config(data: dict[str, Any]) -> dict[str, Any]:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            _ensure_config_row(cur)
            updates, vals = ["updated_at = NOW()"], []
            for k in ("enabled", "phone_number_id", "waba_id", "graph_version"):
                if data.get(k) is not None:
                    updates.append(f"{k} = %s")
                    vals.append(data[k].strip() if isinstance(data[k], str) else bool(data[k]))
            for raw_k, clr_k, col in (("access_token", "clear_access_token", "access_token_enc"), ("app_secret", "clear_app_secret", "app_secret_enc")):
                if data.get(clr_k):
                    updates.append(f"{col} = ''")
                elif (data.get(raw_k) or "").strip():
                    updates.append(f"{col} = %s")
                    vals.append(encrypt_secret(data[raw_k].strip()))
            cur.execute(f"UPDATE whatsapp_config SET {', '.join(updates)} WHERE id = %s RETURNING *", (*vals, 1))
            row = cur.fetchone()
            sy_st = "connected" if (row["enabled"] and row["phone_number_id"] and row["access_token_enc"]) else "ready"
            cur.execute("UPDATE system_configs SET status = %s, endpoint_url = %s WHERE sys_key = 'wa'", (sy_st, WEBHOOK_URL))
        conn.commit()
    return get_wa_config(False)


def _set_test_status(st: str) -> None:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE whatsapp_config SET last_test_status=%s, updated_at=NOW() WHERE id = 1", (st[:220],))
        conn.commit()


async def test_wa_connection() -> dict[str, Any]:
    cfg = get_wa_config(True)
    if not cfg["phone_number_id"] or not cfg["access_token"]:
        raise ValueError("请先填写 Phone Number ID 和 Access Token")
    url = f"{GRAPH_BASE}/{cfg['graph_version']}/{cfg['phone_number_id']}"
    async with httpx.AsyncClient(timeout=20.0) as client:
        r = await client.get(url, params={"fields": "display_phone_number,verified_name,quality_rating,status"},
                             headers={"Authorization": f"Bearer {cfg['access_token']}"})
    if r.status_code >= 400:
        err = f"err:{r.status_code} {r.text[:160]}"
        _set_test_status(err)
        raise RuntimeError(err)
    j = r.json()
    dp, vn, qr = j.get("display_phone_number") or "", j.get("verified_name") or "", j.get("quality_rating") or ""
    st = f"ok:{vn or dp or 'Connected'} ({qr or 'OK'})"
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE whatsapp_config SET display_phone=%s, verified_name=%s, quality_rating=%s, last_test_status=%s, updated_at=NOW() WHERE id=1", (dp, vn, qr, st))
            cur.execute("UPDATE system_configs SET status = 'connected' WHERE sys_key = 'wa'")
        conn.commit()
    return {"ok": True, "display_phone": dp, "verified_name": vn, "quality_rating": qr, "status": j.get("status") or ""}


async def sync_wa_templates() -> list[dict[str, Any]]:
    cfg = get_wa_config(True)
    if not cfg["waba_id"] or not cfg["access_token"]:
        raise ValueError("请先填写 WABA ID（WhatsApp Business Account ID）和 Access Token")
    url = f"{GRAPH_BASE}/{cfg['graph_version']}/{cfg['waba_id']}/message_templates"
    async with httpx.AsyncClient(timeout=25.0) as client:
        r = await client.get(url, params={"limit": 100}, headers={"Authorization": f"Bearer {cfg['access_token']}"})
    if r.status_code >= 400:
        raise RuntimeError(f"同步模板失败 HTTP {r.status_code}: {r.text[:200]}")
    with pool.connection() as conn:
        with conn.cursor() as cur:
            for t in r.json().get("data") or []:
                cur.execute(
                    """INSERT INTO whatsapp_templates (meta_id, name, language, category, status, components_json, synced_at)
                       VALUES (%s,%s,%s,%s,%s,%s::jsonb,NOW()) ON CONFLICT (name, language) DO UPDATE SET
                         meta_id=EXCLUDED.meta_id, category=EXCLUDED.category, status=EXCLUDED.status,
                         components_json=EXCLUDED.components_json, synced_at=NOW()""",
                    (str(t.get("id") or ""), t.get("name") or "", t.get("language") or "en_US",
                     t.get("category") or "MARKETING", t.get("status") or "PENDING", json.dumps(t.get("components") or [], ensure_ascii=False)),
                )
            cur.execute("SELECT id, meta_id, name, language, category, status, components_json, synced_at FROM whatsapp_templates ORDER BY name, language")
            rows = cur.fetchall()
        conn.commit()
    return rows


async def upload_wa_media(cfg: dict[str, Any], file_path: Path, mime_type: str) -> str:
    if not file_path.is_file():
        raise FileNotFoundError(f"媒体文件不存在: {file_path}")
    url = f"{GRAPH_BASE}/{cfg['graph_version']}/{cfg['phone_number_id']}/media"
    files = {"file": (file_path.name, file_path.read_bytes(), mime_type)}
    async with httpx.AsyncClient(timeout=35.0) as client:
        r = await client.post(url, data={"messaging_product": "whatsapp"}, files=files, headers={"Authorization": f"Bearer {cfg['access_token']}"})
    if r.status_code >= 400:
        raise RuntimeError(f"上传媒体失败 HTTP {r.status_code}: {r.text[:200]}")
    return str(r.json().get("id") or "")


async def draft_wa_copy(lead: dict[str, Any] | None, mode: str = "outreach", inbound_text: str = "") -> str:
    name, country, contact = (lead or {}).get("name") or "Partner", (lead or {}).get("country") or "", (lead or {}).get("contact") or "there"
    rj = (lead or {}).get("research_json") or {}
    prods = ", ".join(m.get("name", "") for m in ((rj.get("artdon_opportunity") or {}).get("matched_artdon_products") or [])[:2] if m.get("name"))
    if mode == "reply" and inbound_text:
        ext = parse_command(inbound_text)
        miss = [k for k in ("product", "power", "qty", "currency") if not ext.get(k)]
        prompt = f"Client: {name} ({country}). Message: {inbound_text}\nMatched Artdon lines: {prods or 'Track Light, Downlight'}.\nWrite a concise English WhatsApp reply (<=75 words, no subject)."
        res = await run_task("reply", "Write concise WhatsApp replies for Artdon Lighting sales.", prompt)
        if res.get("used_llm") and res.get("text"):
            return res["text"].strip()
        return f"Hi {contact}, thanks for reaching out to Artdon Lighting! To quote accurately, could you confirm: {', '.join(miss)}?" if miss else f"Hi {contact}, thanks for the details! We're preparing your quotation for {name} and will share it shortly."
    prompt = f"Prospect: {name} ({country}), contact: {contact}. Matched Artdon products: {prods or 'Architectural Track Spotlights'}.\nWrite a short English WhatsApp icebreaker (<=65 words, plain text, no subject)."
    res = await run_task("letter", "Write short B2B WhatsApp outreach messages for Artdon Lighting.", prompt)
    if res.get("used_llm") and res.get("text"):
        return res["text"].strip()
    return f"Hi {contact}, this is Artdon Lighting. We saw {name}'s projects in {country or 'your market'} and thought our {prods or 'architectural track & downlight series'} could fit well. Would you like our latest spec sheet?"


async def send_wa_message(
    *, lead_id: int | None, to_phone: str, msg_type: str = "text", text: str = "",
    template_name: str = "hello_world", template_lang: str = "en_US", template_params: list[str] | None = None,
    media_path: str = "", approve_message_id: int | None = None,
) -> dict[str, Any]:
    cfg = get_wa_config(True)
    if not cfg["phone_number_id"] or not cfg["access_token"]:
        raise ValueError("请先配置 WhatsApp Cloud API（Phone Number ID 与 Access Token）")
    phone = normalize_wa_phone(to_phone)
    if len(phone) < 7:
        raise ValueError("接收方 WhatsApp 号码无效（需含国家区号，如 60123456789）")

    payload: dict[str, Any] = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": phone}
    media_id, media_mime, body_preview = "", "", text.strip()
    if msg_type == "template":
        comps = []
        if media_path:
            media_id, media_mime = await upload_wa_media(cfg, Path(media_path), "image/png"), "image/png"
            comps.append({"type": "header", "parameters": [{"type": "image", "image": {"id": media_id}}]})
        if template_params:
            comps.append({"type": "body", "parameters": [{"type": "text", "text": str(v)} for v in template_params]})
        tpl_obj: dict[str, Any] = {"name": template_name.strip() or "hello_world", "language": {"code": template_lang.strip() or "en_US"}}
        if comps:
            tpl_obj["components"] = comps
        payload.update({"type": "template", "template": tpl_obj})
        body_preview = body_preview or f"[Template: {tpl_obj['name']} ({tpl_obj['language']['code']})]"
    elif msg_type in ("image", "document"):
        p = Path(media_path)
        media_mime = "application/pdf" if msg_type == "document" else "image/png"
        media_id = await upload_wa_media(cfg, p, media_mime)
        m_obj: dict[str, Any] = {"id": media_id, **({"caption": body_preview[:1024]} if body_preview else {}), **({"filename": p.name} if msg_type == "document" else {})}
        payload.update({"type": msg_type, msg_type: m_obj})
    else:
        if not body_preview:
            raise ValueError("消息内容不能为空")
        payload.update({"type": "text", "text": {"preview_url": True, "body": body_preview}})

    url = f"{GRAPH_BASE}/{cfg['graph_version']}/{cfg['phone_number_id']}/messages"
    async with httpx.AsyncClient(timeout=25.0) as client:
        r = await client.post(url, json=payload, headers={"Authorization": f"Bearer {cfg['access_token']}"})
    rj = r.json() if r.content else {}
    ok = r.status_code < 400 and bool(rj.get("messages"))
    wamid = str(((rj.get("messages") or [{}])[0]).get("id") or f"err_{secrets.token_hex(8)}")
    err = "" if ok else (str((rj.get("error") or {}).get("message") or r.text)[:240])
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO whatsapp_messages
                   (lead_id, wa_id, direction, msg_type, wamid, body, template_name, media_id, media_mime, status, error_detail, raw_json)
                   VALUES (%s,%s,'out',%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb) RETURNING *""",
                (lead_id, phone, msg_type, wamid, body_preview, template_name if msg_type == "template" else "",
                 media_id, media_mime, "sent" if ok else "failed", err, json.dumps(rj, ensure_ascii=False)),
            )
            saved = cur.fetchone()
            if ok and approve_message_id:
                cur.execute("UPDATE whatsapp_messages SET reply_status='sent', updated_at=NOW() WHERE id=%s", (approve_message_id,))
            if ok and lead_id:
                cur.execute("UPDATE lead_messages SET reply_status='sent' WHERE lead_id=%s AND channel='wa' AND reply_status='pending_approval'", (lead_id,))
        conn.commit()
    await emit_event("lead", "lead", lead_id or phone, "done" if ok else "fail",
                     f"WhatsApp {'已发送' if ok else '发送失败'}至 +{phone}" + (f"：{err}" if err else ""))
    if not ok:
        raise RuntimeError(f"WhatsApp 发送失败：{err}")
    return {"ok": True, "wamid": wamid, "message": saved}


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
