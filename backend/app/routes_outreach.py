"""Outreach multi-domain mailboxes, weekly AI templates, visual card assets, and GZ mail bridge API."""
import base64
from pathlib import Path
from typing import Any
from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from .auth import require_perm, require_sync_token, require_user, require_any_perm
from .country_scope import assert_lead_allowed
from .db import pool
from .events import emit_event
from .outreach_sender import (
    encrypt_smtp_pass, list_mailboxes, pick_mailbox, record_send_result, send_custom_smtp_touch,
)
from .outreach_templates import STYLE_LABELS, get_or_create_weekly_template, list_weekly_templates

router = APIRouter(prefix="/api/v1", tags=["outreach"])


class MailboxCreateReq(BaseModel):
    email: str
    display_name: str = ""
    smtp_host: str
    smtp_port: int = 465
    smtp_secure: str = "ssl"
    smtp_user: str = ""
    smtp_pass: str
    daily_limit: int = 30
    is_default: bool = False


class MailboxPatchReq(BaseModel):
    enabled: bool | None = None
    is_default: bool | None = None
    daily_limit: int | None = None
    display_name: str | None = None
    smtp_host: str | None = None
    smtp_port: int | None = None
    smtp_secure: str | None = None
    smtp_user: str | None = None
    smtp_pass: str | None = None


class TemplateRegenReq(BaseModel):
    layout_style: str = ""
    custom_brief: str = ""
    product_slugs: list[str] = []


class SendNowReq(BaseModel):
    mailbox_id: int | None = None
    test_to_email: str = ""


class GzMailboxesSyncReq(BaseModel):
    accounts: list[dict[str, Any]] = []


class GzMailAckReq(BaseModel):
    ok: bool = False
    message_id: str = ""
    receipt: str = ""
    error: str = ""


@router.get("/outreach/mailboxes")
def api_list_mailboxes(user: dict = Depends(require_any_perm("view_outreach", "agent_outreach_draft", "can_send_outreach", "agent_outreach_mailbox"))):
    return {"mailboxes": list_mailboxes()}


@router.post("/outreach/mailboxes")
def api_add_mailbox(req: MailboxCreateReq, user: dict = Depends(require_perm("agent_outreach_mailbox"))):
    email_addr = req.email.strip().lower()
    if "@" not in email_addr or " " in email_addr:
        raise HTTPException(status_code=400, detail="发件邮箱格式无效")
    dom = email_addr.split("@", 1)[1]
    enc = encrypt_smtp_pass(req.smtp_pass.strip())
    if not enc:
        raise HTTPException(status_code=400, detail="请填写 SMTP 密码或授权码")
    with pool.connection() as conn:
        with conn.cursor() as cur:
            if req.is_default:
                cur.execute("UPDATE outreach_mailboxes SET is_default = FALSE")
            cur.execute(
                """INSERT INTO outreach_mailboxes
                   (email, domain, display_name, source, smtp_host, smtp_port, smtp_secure,
                    smtp_user, smtp_pass_enc, enabled, is_default, daily_limit)
                   VALUES (%s,%s,%s,'custom_smtp',%s,%s,%s,%s,%s,TRUE,%s,%s)
                   ON CONFLICT (email) DO UPDATE SET
                     domain=EXCLUDED.domain, display_name=EXCLUDED.display_name, source='custom_smtp',
                     smtp_host=EXCLUDED.smtp_host, smtp_port=EXCLUDED.smtp_port, smtp_secure=EXCLUDED.smtp_secure,
                     smtp_user=EXCLUDED.smtp_user, smtp_pass_enc=EXCLUDED.smtp_pass_enc,
                     enabled=TRUE, is_default=EXCLUDED.is_default, daily_limit=EXCLUDED.daily_limit, updated_at=NOW()
                   RETURNING id, email, domain, display_name, source, smtp_host, smtp_port, smtp_secure, enabled, is_default, daily_limit""",
                (email_addr, dom, req.display_name.strip() or dom, req.smtp_host.strip(),
                 max(1, min(65535, int(req.smtp_port))), req.smtp_secure.lower() if req.smtp_secure.lower() in ("ssl", "tls") else "ssl",
                 req.smtp_user.strip() or email_addr, enc, bool(req.is_default), max(1, min(500, int(req.daily_limit)))),
            )
            row = cur.fetchone()
        conn.commit()
    return {"ok": True, "mailbox": row}


@router.patch("/outreach/mailboxes/{mid}")
def api_patch_mailbox(mid: int, req: MailboxPatchReq, user: dict = Depends(require_perm("agent_outreach_mailbox"))):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM outreach_mailboxes WHERE id = %s", (mid,))
            mb = cur.fetchone()
            if not mb:
                raise HTTPException(status_code=404, detail="Mailbox not found")
            if req.is_default:
                cur.execute("UPDATE outreach_mailboxes SET is_default = FALSE")
            updates: list[str] = ["updated_at = NOW()"]
            vals: list[Any] = []
            for k in ("enabled", "is_default", "daily_limit", "display_name", "smtp_host", "smtp_port", "smtp_secure", "smtp_user"):
                v = getattr(req, k)
                if v is not None:
                    updates.append(f"{k} = %s")
                    vals.append(v)
            if req.smtp_pass:
                updates.append("smtp_pass_enc = %s")
                vals.append(encrypt_smtp_pass(req.smtp_pass.strip()))
            vals.append(mid)
            cur.execute(f"UPDATE outreach_mailboxes SET {', '.join(updates)} WHERE id = %s RETURNING id", tuple(vals))
        conn.commit()
    return {"ok": True}


@router.delete("/outreach/mailboxes/{mid}")
def api_delete_mailbox(mid: int, user: dict = Depends(require_perm("agent_outreach_mailbox"))):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT source FROM outreach_mailboxes WHERE id = %s", (mid,))
            mb = cur.fetchone()
            if not mb:
                raise HTTPException(status_code=404, detail="Mailbox not found")
            if mb["source"] == "gz_erp":
                raise HTTPException(status_code=400, detail="广州 ERP 同步邮箱请直接点「停用」，不可删除")
            cur.execute("DELETE FROM outreach_mailboxes WHERE id = %s", (mid,))
        conn.commit()
    return {"ok": True}


@router.get("/outreach/templates")
async def api_list_templates(user: dict = Depends(require_any_perm("view_outreach", "agent_outreach_draft", "can_send_outreach", "agent_outreach_mailbox"))):
    current = await get_or_create_weekly_template(force_new=False)
    return {"current": current, "templates": list_weekly_templates(12), "styles": STYLE_LABELS}


@router.post("/outreach/templates/regenerate")
async def api_regen_template(req: TemplateRegenReq, user: dict = Depends(require_perm("agent_outreach_draft"))):
    pnames: list[str] = []
    if req.product_slugs:
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT name FROM product_catalog WHERE slug = ANY(%s)", (req.product_slugs[:4],))
                pnames = [r["name"] for r in cur.fetchall()]
    tpl = await get_or_create_weekly_template(force_new=True, style_override=req.layout_style, custom_brief=req.custom_brief, product_names=pnames)
    return {"ok": True, "current": tpl, "templates": list_weekly_templates(12)}


@router.get("/leads/{lead_id}/outreach/card.png")
def api_get_outreach_card(lead_id: int, user: dict = Depends(require_any_perm("view_outreach", "agent_outreach_draft", "can_send_outreach", "agent_outreach_mailbox"))):
    assert_lead_allowed(user, lead_id)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT card_image_path FROM outreach_touches
                   WHERE lead_id = %s AND card_image_path <> '' ORDER BY id DESC LIMIT 1""",
                (lead_id,),
            )
            row = cur.fetchone()
    p = Path(row["card_image_path"]) if row and row.get("card_image_path") else None
    if not p or not p.is_file():
        raise HTTPException(status_code=404, detail="Outreach card image not found")
    return FileResponse(p, media_type="image/png", headers={"Cache-Control": "private, no-store"})


@router.post("/leads/{lead_id}/outreach/send-now")
async def api_send_outreach_now(lead_id: int, req: SendNowReq | None = Body(default=None), user: dict = Depends(require_perm("can_send_outreach"))):
    assert_lead_allowed(user, lead_id)
    r = req or SendNowReq()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM crm_leads WHERE id = %s", (lead_id,))
            lead = cur.fetchone()
            cur.execute("SELECT * FROM outreach_touches WHERE lead_id = %s ORDER BY seq ASC, id ASC LIMIT 1", (lead_id,))
            touch = cur.fetchone()
    if not lead or not touch:
        raise HTTPException(status_code=404, detail="请先起草开发信")

    mb = pick_mailbox(r.mailbox_id or touch.get("mailbox_id"))
    if not mb:
        raise HTTPException(status_code=400, detail="没有可用的发件邮箱（请等待广州邮箱同步或新增自建 SMTP 邮箱）")

    test_to = r.test_to_email.strip()
    if test_to:
        if mb["source"] == "custom_smtp":
            fake = {**touch, "subject": f"[TEST] {touch['subject']}"}
            ok, mid, detail = await send_custom_smtp_touch(mb, fake, test_to)
            return {"ok": ok, "mode": "custom_smtp_test", "to": test_to, "from": mb["email"], "detail": detail}
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO outreach_touches
                       (lead_id, seq, touch_name, subject, body, html_body, scheduled_utc, status,
                        mailbox_id, sender_email, template_id, layout_style, card_image_path, target_email_override)
                       VALUES (%s, 99, '测试发信', %s, %s, %s, NOW(), 'queued_test', %s, %s, %s, %s, %s, %s) RETURNING id""",
                    (lead_id, f"[TEST] {touch['subject']}", touch["body"], touch["html_body"], mb["id"], mb["email"],
                     touch.get("template_id"), touch.get("layout_style") or "", touch.get("card_image_path") or "", test_to),
                )
                tid = int(cur.fetchone()["id"])
            conn.commit()
        return {"ok": True, "mode": "gz_bridge_test", "touch_id": tid, "from": mb["email"], "to": test_to}

    target_to = (lead.get("email") or "").strip()
    if not target_to:
        raise HTTPException(status_code=400, detail="客户暂无收件邮箱，请先在客户档案补充邮箱")
    if mb["source"] == "custom_smtp":
        ok, mid, detail = await send_custom_smtp_touch(mb, touch, target_to)
        record_send_result(touch["id"], mb["id"], ok, mid, detail)
        await emit_event("lead", "lead", lead_id, "done" if ok else "fail", f"{mb['email']} {'已发送' if ok else '发送失败'}至 {target_to}")
        return {"ok": ok, "mode": "custom_smtp", "from": mb["email"], "to": target_to, "detail": detail}

    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE outreach_touches SET status='scheduled', scheduled_utc=NOW(), mailbox_id=%s, sender_email=%s WHERE id=%s",
                (mb["id"], mb["email"], touch["id"]),
            )
            cur.execute("UPDATE crm_leads SET status = 'outreach_scheduled', updated_at = NOW() WHERE id = %s", (lead_id,))
        conn.commit()
    return {"ok": True, "mode": "gz_bridge", "touch_id": touch["id"], "from": mb["email"], "to": target_to}


@router.post("/erp/mailboxes-sync")
def erp_sync_mailboxes(req: GzMailboxesSyncReq, _tok: str = Depends(require_sync_token)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS c FROM outreach_mailboxes WHERE is_default = TRUE")
            has_def = int(cur.fetchone()["c"]) > 0
            for idx, a in enumerate(req.accounts):
                eml = str(a.get("email") or "").strip().lower()
                if "@" not in eml:
                    continue
                dom = eml.split("@", 1)[1]
                is_def = (not has_def) and (eml.startswith("sukie@") or idx == 0)
                if is_def:
                    has_def = True
                cur.execute(
                    """INSERT INTO outreach_mailboxes
                       (email, domain, display_name, source, gz_account_id, gz_owner_name,
                        smtp_host, smtp_port, smtp_secure, enabled, is_default, daily_limit)
                       VALUES (%s,%s,%s,'gz_erp',%s,%s,%s,%s,%s,TRUE,%s,35)
                       ON CONFLICT (email) DO UPDATE SET
                         gz_account_id=EXCLUDED.gz_account_id, gz_owner_name=EXCLUDED.gz_owner_name,
                         smtp_host=EXCLUDED.smtp_host, smtp_port=EXCLUDED.smtp_port,
                         smtp_secure=EXCLUDED.smtp_secure, updated_at=NOW()""",
                    (eml, dom, str(a.get("display_name") or a.get("gz_owner_name") or dom),
                     str(a.get("gz_account_id") or ""), str(a.get("gz_owner_name") or ""),
                     str(a.get("smtp_host") or ""), int(a.get("smtp_port") or 465), str(a.get("smtp_secure") or "ssl"), is_def),
                )
        conn.commit()
    return {"ok": True, "synced": len(req.accounts)}


@router.get("/erp/outreach-outbox")
def erp_get_outreach_outbox(_tok: str = Depends(require_sync_token)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT t.id AS touch_id, t.lead_id, t.touch_name, t.subject, t.body, t.html_body,
                          t.card_image_path, t.mailbox_id, t.sender_email, t.target_email_override, t.in_reply_to, t.references_hdr,
                          l.email AS lead_email, l.name AS lead_name,
                          m.gz_account_id, m.email AS mb_email, m.display_name AS mb_name, m.gz_owner_name
                   FROM outreach_touches t
                   JOIN crm_leads l ON l.id = t.lead_id
                   JOIN outreach_mailboxes m ON m.id = t.mailbox_id
                   WHERE m.source = 'gz_erp' AND m.enabled = TRUE
                     AND (t.status = 'queued_test' OR (t.status = 'scheduled' AND t.scheduled_utc <= NOW()))
                     AND (t.target_email_override <> '' OR l.email <> '')
                   ORDER BY (t.status = 'queued_test') DESC, t.scheduled_utc ASC, t.id ASC LIMIT 10"""
            )
            rows = cur.fetchall()
    out = []
    for r in rows:
        b64 = ""
        p = Path(r.get("card_image_path") or "")
        if p.is_file():
            b64 = base64.b64encode(p.read_bytes()).decode("ascii")
        out.append({
            "touch_id": r["touch_id"], "lead_id": r["lead_id"], "lead_name": r["lead_name"], "touch_name": r["touch_name"],
            "gz_account_id": r["gz_account_id"], "from_email": r["mb_email"],
            "from_name": r["mb_name"] or r["gz_owner_name"] or "Artdon Lighting",
            "to_email": (r.get("target_email_override") or "").strip() or r["lead_email"],
            "subject": r["subject"], "body": r["body"], "html_body": r["html_body"], "card_png_b64": b64,
            "is_test": bool((r.get("target_email_override") or "").strip()),
            "in_reply_to": r.get("in_reply_to") or "", "references": r.get("references_hdr") or "",
        })
    return {"pending": out}


@router.post("/erp/outreach-outbox/{touch_id}/ack")
async def erp_ack_outreach_outbox(touch_id: int, req: GzMailAckReq, _tok: str = Depends(require_sync_token)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, lead_id, touch_name, mailbox_id, target_email_override FROM outreach_touches WHERE id = %s", (touch_id,))
            t = cur.fetchone()
    if not t:
        raise HTTPException(status_code=404, detail="Touch not found")
    detail = req.receipt if req.ok else (req.error or "Guangzhou SMTP failed")
    record_send_result(touch_id, t.get("mailbox_id"), req.ok, req.message_id, detail)
    await emit_event("lead", "lead", t["lead_id"], "done" if req.ok else "fail",
                     f"广州邮箱{'已发出' if req.ok else '发送失败'}（{t['touch_name']}）：{detail[:120]}")
    return {"ok": True}
