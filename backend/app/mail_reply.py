"""在系统里回复客户邮件：AI 起草 → 人工修改 → 经收到这封邮件的同一个邮箱发出，并接在原邮件往来下面。

- 发送方式：生成一条「回复客户」触达（status=scheduled），交给现有发信通道（广州邮箱经桥接程序、自建 SMTP 由调度器发送）
- 邮件头带 In-Reply-To / References（广州发信程序需更新到支持这两个字段的版本；旧版本照样能发出，只是可能不自动归到原邮件下）
- 发送是人工点「发送」才发生；同一封客户邮件的回复还在排队时不能重复发送
"""
import html
import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .auth import require_any_perm, require_perm
from .country_scope import assert_lead_allowed
from .db import pool
from .events import emit_event
from .llm_service import run_task
from .pricing import parse_command

router = APIRouter(prefix="/api/v1", tags=["mail-reply"])
FIELD_EN = {"product": "the product type", "power": "the wattage", "qty": "the quantity", "currency": "the currency for the quotation"}


class SendReplyReq(BaseModel):
    body: str
    subject: str = ""


def _load(lead_id: int, msg_id: int) -> tuple[dict[str, Any], dict[str, Any]]:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM lead_messages WHERE id = %s AND lead_id = %s", (msg_id, lead_id))
        m = cur.fetchone()
        cur.execute("SELECT * FROM crm_leads WHERE id = %s", (lead_id,))
        lead = cur.fetchone()
    if not m or not lead:
        raise HTTPException(status_code=404, detail="找不到这封客户邮件")
    if m["direction"] != "in" or m["channel"] != "email":
        raise HTTPException(status_code=400, detail="只能回复客户发来的邮件")
    return m, lead


def _mailbox(cur, m: dict[str, Any], lead_id: int) -> dict[str, Any] | None:
    """优先用收到这封邮件的邮箱，其次用给这个客户发过开发信的邮箱，最后用默认邮箱。"""
    for sql, arg in (("SELECT * FROM outreach_mailboxes WHERE id = %s AND enabled", m.get("mailbox_id")),
                     ("SELECT b.* FROM outreach_touches t JOIN outreach_mailboxes b ON b.id = t.mailbox_id WHERE t.lead_id = %s AND b.enabled ORDER BY t.sent_at DESC NULLS LAST LIMIT 1", lead_id),
                     ("SELECT * FROM outreach_mailboxes WHERE enabled ORDER BY is_default DESC, id LIMIT 1", None)):
        if sql.count("%s") and not arg:
            continue
        cur.execute(sql, (arg,) if arg else None)
        r = cur.fetchone()
        if r:
            return r
    return None


def _subject(m: dict[str, Any]) -> str:
    s = (m.get("email_subject") or "").strip() or (re.match(r"Subject: (.+)", m.get("body") or "") or [None, ""])[1].strip()
    s = s or "Your inquiry"
    return s if re.match(r"(?i)^(re|回复)\s*[:：]", s) else f"Re: {s}"


def _customer_text(m: dict[str, Any]) -> str:
    return re.sub(r"^Subject: .*\n\n", "", m.get("body") or "", count=1).strip()


@router.post("/leads/{lead_id}/messages/{msg_id}/draft-reply")
async def draft_reply(lead_id: int, msg_id: int, user: dict = Depends(require_any_perm("agent_outreach_draft", "can_send_outreach"))):
    assert_lead_allowed(user, lead_id)
    m, lead = _load(lead_id, msg_id)
    with pool.connection() as conn, conn.cursor() as cur:
        mb = _mailbox(cur, m, lead_id)
    sender = (mb or {}).get("gz_owner_name") or (mb or {}).get("display_name") or "Artdon Lighting Sales Team"
    text, contact = _customer_text(m), lead.get("contact") or "there"
    rj = lead.get("research_json") or {}
    prods = ", ".join(x.get("name", "") for x in ((rj.get("artdon_opportunity") or {}).get("matched_artdon_products") or [])[:3] if x.get("name"))
    ext = parse_command(text)
    miss = [FIELD_EN[k] for k in ("product", "power", "qty", "currency") if not ext.get(k)]
    prompt = (f"Customer company: {lead.get('name')} ({lead.get('country') or ''}). Contact: {contact}.\nTheir email:\n{text[:3000]}\n\n"
              f"Artdon products that fit them: {prods or 'track spotlights, downlights'}.\nStill missing for a quotation: {', '.join(miss) or 'nothing'}.\n"
              f"Write the reply email body in English (no subject line), 80-160 words: thank them, answer what they asked, ask only for the missing details, "
              f"propose the next step (quotation / spec sheet / samples). Sign off as: {sender}, Artdon Lighting. Plain text, no markdown.")
    res = await run_task("reply", "You write warm, precise B2B sales emails for Artdon Lighting, a commercial lighting manufacturer.", prompt)
    if res.get("used_llm") and (res.get("text") or "").strip():
        return {"draft": res["text"].strip(), "used_llm": True, "subject": _subject(m)}
    ask = f" To prepare an accurate quotation, could you please confirm {', '.join(miss[:-1]) + ' and ' + miss[-1] if len(miss) > 1 else miss[0]}?" if miss else \
        " We are preparing your quotation now and will send it to you shortly."
    draft = f"Dear {contact},\n\nThank you for your reply and for your interest in Artdon Lighting.{ask}\n\nWe would also be happy to share spec sheets or arrange samples.\n\nBest regards,\n{sender}\nArtdon Lighting"
    return {"draft": draft, "used_llm": False, "subject": _subject(m)}


@router.post("/leads/{lead_id}/messages/{msg_id}/send-reply")
async def send_reply(lead_id: int, msg_id: int, req: SendReplyReq, user: dict = Depends(require_perm("can_send_outreach"))):
    assert_lead_allowed(user, lead_id)
    m, lead = _load(lead_id, msg_id)
    body = (req.body or "").strip()
    if len(body) < 5:
        raise HTTPException(status_code=400, detail="回复内容太短")
    if not lead.get("email"):
        raise HTTPException(status_code=400, detail="这个客户没有邮箱")
    if lead.get("email_status") == "bounced":
        raise HTTPException(status_code=400, detail="这个客户的邮箱退过信，请先核实邮箱")
    subject = (req.subject or "").strip()[:200] or _subject(m)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            if m.get("reply_touch_id"):
                cur.execute("SELECT status FROM outreach_touches WHERE id = %s", (m["reply_touch_id"],))
                t = cur.fetchone()
                if t and t["status"] in ("scheduled", "queued_test"):
                    raise HTTPException(status_code=409, detail="这封邮件的回复还在排队发送，请稍等")
            mb = _mailbox(cur, m, lead_id)
            if not mb:
                raise HTTPException(status_code=400, detail="没有可用的发信邮箱")
            refs = " ".join(dict.fromkeys(x for x in ((m.get("email_references") or "").split() + [m.get("email_message_id") or ""]) if x))[-900:]
            orig = _customer_text(m)
            quote_txt = "\n".join("> " + ln for ln in orig[:1500].splitlines())
            text = f"{body}\n\n{lead.get('name')} wrote:\n{quote_txt}"
            html_body = (f'<div style="font-family:Arial,sans-serif;font-size:14px;line-height:1.6">{html.escape(body).replace(chr(10), "<br>")}</div>'
                         f'<br><div style="color:#666;font-size:13px">{html.escape(lead.get("name") or "")} wrote:</div>'
                         f'<blockquote style="margin:6px 0 0 4px;padding-left:10px;border-left:3px solid #ddd;color:#555;font-size:13px">{html.escape(orig[:1500]).replace(chr(10), "<br>")}</blockquote>')
            cur.execute("SELECT COALESCE(MAX(seq), 0) + 1 AS n FROM outreach_touches WHERE lead_id = %s", (lead_id,))
            seq = cur.fetchone()["n"]
            cur.execute("""INSERT INTO outreach_touches (lead_id, seq, touch_name, subject, body, html_body, status, scheduled_utc, mailbox_id, sender_email,
                                                         in_reply_to, references_hdr)
                           VALUES (%s,%s,'回复客户',%s,%s,%s,'scheduled',NOW(),%s,%s,%s,%s) RETURNING id""",
                        (lead_id, seq, subject, text, html_body, mb["id"], mb["email"], (m.get("email_message_id") or "")[:200], refs))
            tid = cur.fetchone()["id"]
            cur.execute("UPDATE lead_messages SET reply_status = 'queued', reply_draft = %s, reply_touch_id = %s WHERE id = %s", (body, tid, msg_id))
        conn.commit()
    await emit_event("lead", "lead", lead_id, "run", f"{user.get('sub', '')} 回复了客户邮件，经 {mb['email']} 排队发送")
    return {"ok": True, "touch_id": tid, "mailbox": mb["email"], "subject": subject}
