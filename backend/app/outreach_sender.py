"""Multi-domain sender pool (Guangzhou bridge mailboxes + custom SMTP) & MIME delivery."""
import asyncio
from datetime import datetime, timezone
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr, formatdate, make_msgid
from pathlib import Path
import smtplib
from typing import Any
from .auth_security import decrypt_secret, encrypt_secret
from .db import pool
from .events import emit_event


def encrypt_smtp_pass(plain: str) -> str:
    return encrypt_secret(plain) if plain else ""


def decrypt_smtp_pass(enc: str) -> str:
    return decrypt_secret(enc) if enc else ""


def list_mailboxes() -> list[dict[str, Any]]:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT id, email, domain, display_name, source, gz_account_id, gz_owner_name,
                          smtp_host, smtp_port, smtp_secure, smtp_user,
                          (smtp_pass_enc <> '') AS has_password,
                          enabled, is_default, daily_limit,
                          CASE WHEN sent_today_date = CURRENT_DATE THEN sent_today ELSE 0 END AS sent_today,
                          last_sent_at, last_error, created_at, updated_at
                   FROM outreach_mailboxes
                   ORDER BY is_default DESC, (source = 'gz_erp') DESC, id ASC"""
            )
            return cur.fetchall()


def pick_mailbox(mailbox_id: int | None = None) -> dict[str, Any] | None:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            if mailbox_id:
                cur.execute("SELECT * FROM outreach_mailboxes WHERE id = %s AND enabled = TRUE LIMIT 1", (mailbox_id,))
                row = cur.fetchone()
                if row:
                    return row
            cur.execute(
                """SELECT * FROM outreach_mailboxes
                   WHERE enabled = TRUE
                     AND (CASE WHEN sent_today_date = CURRENT_DATE THEN sent_today ELSE 0 END) < daily_limit
                   ORDER BY is_default DESC,
                            (CASE WHEN sent_today_date = CURRENT_DATE THEN sent_today ELSE 0 END) ASC,
                            id ASC
                   LIMIT 1"""
            )
            row = cur.fetchone()
            if row:
                return row
            cur.execute("SELECT * FROM outreach_mailboxes WHERE enabled = TRUE ORDER BY is_default DESC, id ASC LIMIT 1")
            return cur.fetchone()


def build_mime_bytes(
    from_email: str, from_name: str, to_email: str, subject: str, text_body: str, html_body: str, card_path: str = "",
    in_reply_to: str = "", references: str = "",
) -> tuple[str, bytes]:
    domain = from_email.split("@", 1)[1] if "@" in from_email else "artdonlighting.com"
    msg_id = make_msgid(domain=domain)
    root = MIMEMultipart("related")
    root["Subject"] = subject
    root["From"] = formataddr((from_name or "Artdon Lighting", from_email))
    root["To"] = to_email
    root["Date"] = formatdate(localtime=True)
    root["Message-ID"] = msg_id
    if in_reply_to:  # 回复客户时接在原邮件往来下面
        root["In-Reply-To"] = in_reply_to
        root["References"] = references or in_reply_to

    alt = MIMEMultipart("alternative")
    alt.attach(MIMEText(text_body or "", "plain", "utf-8"))

    clean_html = html_body or ""
    p = Path(card_path) if card_path else None
    has_card = bool(p and p.is_file())
    if has_card:
        clean_html = clean_html.replace("__ARTDON_CARD_CID__", "cid:artdon_card")
    else:
        clean_html = clean_html.replace("__ARTDON_CARD_CID__", "")
    alt.attach(MIMEText(clean_html, "html", "utf-8"))
    root.attach(alt)

    if has_card and p is not None:
        img = MIMEImage(p.read_bytes(), _subtype="png")
        img.add_header("Content-ID", "<artdon_card>")
        img.add_header("Content-Disposition", "inline", filename="Artdon_Lighting_Spec_Card.png")
        root.attach(img)

    return msg_id, root.as_bytes()


def _smtp_deliver_sync(mailbox: dict[str, Any], to_email: str, raw_bytes: bytes) -> str:
    host = str(mailbox.get("smtp_host") or "").strip()
    port = int(mailbox.get("smtp_port") or 465)
    secure = str(mailbox.get("smtp_secure") or "ssl").lower()
    user = str(mailbox.get("smtp_user") or mailbox["email"]).strip()
    pwd = decrypt_smtp_pass(str(mailbox.get("smtp_pass_enc") or ""))
    if not host or not pwd:
        raise RuntimeError("SMTP host or password not configured")

    if secure == "ssl" or port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=20) as srv:
            srv.login(user, pwd)
            srv.sendmail(mailbox["email"], [to_email], raw_bytes)
    else:
        with smtplib.SMTP(host, port, timeout=20) as srv:
            srv.starttls()
            srv.login(user, pwd)
            srv.sendmail(mailbox["email"], [to_email], raw_bytes)
    return f"smtp:{host}:{port} OK"


async def send_custom_smtp_touch(mailbox: dict[str, Any], touch: dict[str, Any], to_email: str) -> tuple[bool, str, str]:
    msg_id, raw = build_mime_bytes(
        mailbox["email"], mailbox.get("display_name") or mailbox.get("gz_owner_name") or "Artdon Lighting",
        to_email, touch["subject"], touch.get("body") or "", touch.get("html_body") or "", touch.get("card_image_path") or "",
        touch.get("in_reply_to") or "", touch.get("references_hdr") or "",
    )
    try:
        receipt = await asyncio.to_thread(_smtp_deliver_sync, mailbox, to_email, raw)
        return True, msg_id, receipt
    except Exception as exc:
        return False, msg_id, str(exc)[:220]


def record_send_result(touch_id: int, mailbox_id: int | None, ok: bool, msg_id: str, detail: str) -> None:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            if ok:
                cur.execute(
                    """UPDATE outreach_touches
                       SET status = 'sent', sent_at = NOW(), message_id = %s, provider_receipt = %s, send_error = ''
                       WHERE id = %s""",
                    (msg_id[:160], detail[:220], touch_id),
                )
                if mailbox_id:
                    cur.execute(
                        """UPDATE outreach_mailboxes
                           SET sent_today = CASE WHEN sent_today_date = CURRENT_DATE THEN sent_today + 1 ELSE 1 END,
                               sent_today_date = CURRENT_DATE, last_sent_at = NOW(), last_error = '', updated_at = NOW()
                           WHERE id = %s""",
                        (mailbox_id,),
                    )
            else:
                cur.execute("UPDATE outreach_touches SET status = 'failed', send_error = %s WHERE id = %s", (detail[:220], touch_id))
                if mailbox_id:
                    cur.execute("UPDATE outreach_mailboxes SET last_error = %s, updated_at = NOW() WHERE id = %s", (detail[:220], mailbox_id))
        conn.commit()


async def dispatch_due_outreach() -> int:
    """Dispatch scheduled touches assigned to direct custom_smtp mailboxes."""
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT t.*, l.email AS to_email, l.name AS lead_name
                   FROM outreach_touches t
                   JOIN crm_leads l ON l.id = t.lead_id
                   LEFT JOIN outreach_mailboxes m ON m.id = t.mailbox_id
                   WHERE t.status = 'scheduled' AND t.scheduled_utc <= NOW()
                     AND l.email <> '' AND COALESCE(m.source, 'custom_smtp') = 'custom_smtp'
                   ORDER BY t.scheduled_utc ASC, t.id ASC LIMIT 10"""
            )
            due = cur.fetchall()
    sent = 0
    for t in due:
        mb = pick_mailbox(t.get("mailbox_id"))
        if not mb or mb.get("source") != "custom_smtp":
            continue
        ok, mid, detail = await send_custom_smtp_touch(mb, t, t["to_email"])
        record_send_result(t["id"], mb["id"], ok, mid, detail)
        if ok:
            sent += 1
        await emit_event("lead", "lead", t["lead_id"], "done" if ok else "fail",
                         f"{mb['email']} {'已发送' if ok else '发送失败'}至 {t['to_email']}（{t['touch_name']}）" + ("" if ok else f"：{detail}"))
    return sent
