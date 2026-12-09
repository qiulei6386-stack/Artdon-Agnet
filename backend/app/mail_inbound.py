"""收信（IMAP）：轮询发信邮箱的收件箱，把客户回信、退信、自动回复、退订分别处理。

- 只读打开收件箱（不标已读、不移动、不删除）；第一次连接只记下当前位置，不导入历史邮件
- 对应客户：先看回信头里的 In-Reply-To / References 是否是我们发出的开发信 Message-ID，再看发件人邮箱，最后看公司域名
- 退信：开发信标记为 bounced，客户邮箱标记为无效，停止该客户剩余的跟进
- 自动回复（休假等）：只记录，不当作客户回复
- 退订：按现有「客户拒收」处理，停止联系
- 真实回复：交给现有的收信流程（记录消息、取消未发送跟进、生成回复草稿待审批）
邮件正文是不可信内容，只当文本保存，不执行、不打开其中的链接和附件。
"""
import asyncio
import email
import imaplib
import re
import time
from email.header import decode_header, make_header
from email.message import Message
from email.utils import getaddresses, parseaddr
from typing import Any

from .auth_security import decrypt_secret, encrypt_secret
from .db import pool
from .events import emit_event

CHECK_EVERY = 300
MAX_PER_RUN = 40
GENERIC = {"gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "live.com", "qq.com", "163.com", "126.com", "icloud.com", "foxmail.com", "sina.com", "aol.com", "gmx.com", "msn.com"}
DDL = [
    "ALTER TABLE outreach_mailboxes ADD COLUMN IF NOT EXISTS imap_enabled BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE outreach_mailboxes ADD COLUMN IF NOT EXISTS imap_host TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE outreach_mailboxes ADD COLUMN IF NOT EXISTS imap_port INT NOT NULL DEFAULT 993",
    "ALTER TABLE outreach_mailboxes ADD COLUMN IF NOT EXISTS imap_user TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE outreach_mailboxes ADD COLUMN IF NOT EXISTS imap_pass_enc TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE outreach_mailboxes ADD COLUMN IF NOT EXISTS imap_last_uid BIGINT NOT NULL DEFAULT 0",
    "ALTER TABLE outreach_mailboxes ADD COLUMN IF NOT EXISTS imap_uidvalidity BIGINT NOT NULL DEFAULT 0",
    "ALTER TABLE outreach_mailboxes ADD COLUMN IF NOT EXISTS imap_last_check TIMESTAMPTZ",
    "ALTER TABLE outreach_mailboxes ADD COLUMN IF NOT EXISTS imap_last_error TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE crm_leads ADD COLUMN IF NOT EXISTS email_status TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE lead_messages ADD COLUMN IF NOT EXISTS email_message_id TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE lead_messages ADD COLUMN IF NOT EXISTS email_references TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE lead_messages ADD COLUMN IF NOT EXISTS email_subject TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE lead_messages ADD COLUMN IF NOT EXISTS mailbox_id INT",
    "ALTER TABLE lead_messages ADD COLUMN IF NOT EXISTS reply_touch_id INT",
    "ALTER TABLE outreach_touches ADD COLUMN IF NOT EXISTS in_reply_to TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE outreach_touches ADD COLUMN IF NOT EXISTS references_hdr TEXT NOT NULL DEFAULT ''",
    """CREATE TABLE IF NOT EXISTS mail_inbound_log (
           id SERIAL PRIMARY KEY, mailbox_id INT REFERENCES outreach_mailboxes(id) ON DELETE CASCADE, uid BIGINT NOT NULL DEFAULT 0,
           message_id TEXT NOT NULL DEFAULT '', from_addr TEXT NOT NULL DEFAULT '', subject TEXT NOT NULL DEFAULT '', kind TEXT NOT NULL,
           lead_id INT REFERENCES crm_leads(id) ON DELETE SET NULL, touch_id INT, note TEXT NOT NULL DEFAULT '',
           received_at TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), UNIQUE (mailbox_id, uid))""",
    "CREATE INDEX IF NOT EXISTS mail_inbound_log_created ON mail_inbound_log (created_at DESC)",
]
_last = 0.0


def ensure_schema() -> None:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            for sql in DDL:
                cur.execute(sql)
        conn.commit()


def default_host(mb: dict[str, Any]) -> str:
    h = (mb.get("smtp_host") or "").strip()
    return ("imap." + h[5:]) if h.startswith("smtp.") else (h or "imap.exmail.qq.com")


def imap_settings(mb: dict[str, Any]) -> tuple[str, int, str, str]:
    return ((mb.get("imap_host") or default_host(mb)).strip(), int(mb.get("imap_port") or 993),
            (mb.get("imap_user") or mb.get("email") or "").strip(), decrypt_secret(mb["imap_pass_enc"]) if mb.get("imap_pass_enc") else "")


def connect(mb: dict[str, Any]) -> imaplib.IMAP4_SSL:
    host, port, user, pwd = imap_settings(mb)
    if not pwd:
        raise RuntimeError("没有填写收信密码")
    m = imaplib.IMAP4_SSL(host, port, timeout=25)
    m.login(user, pwd)
    return m


def _h(msg: Message, name: str) -> str:
    try:
        return str(make_header(decode_header(msg.get(name, "") or "")))
    except Exception:
        return str(msg.get(name, "") or "")


def _text(msg: Message) -> str:
    """优先纯文本；没有就把 HTML 去掉标签。只取正文，不处理附件。"""
    plain, html = [], []
    for part in msg.walk() if msg.is_multipart() else [msg]:
        if part.get_content_maintype() == "multipart" or part.get("Content-Disposition", "").lower().startswith("attachment"):
            continue
        try:
            raw = part.get_payload(decode=True) or b""
            txt = raw.decode(part.get_content_charset() or "utf-8", "replace")
        except Exception:
            continue
        (plain if part.get_content_type() == "text/plain" else html if part.get_content_type() == "text/html" else []).append(txt)
    if plain:
        return "\n".join(plain)
    t = re.sub(r"(?is)<(script|style).*?</\1>", " ", "\n".join(html))
    t = re.sub(r"(?i)<br\s*/?>|</p>|</div>", "\n", t)
    return re.sub(r"[ \t]+", " ", re.sub(r"<[^>]+>", " ", t)).replace("&nbsp;", " ").replace("&amp;", "&")


def strip_quoted(text: str) -> str:
    """去掉回信里引用的历史邮件，只留客户新写的部分。"""
    out = []
    for line in (text or "").splitlines():
        s = line.strip()
        if re.match(r"^(On .+wrote:|-{2,}\s*Original Message|-{2,}\s*原始邮件|发件人[:：]|From:\s.+|在 .+写道[:：]?)", s, re.I):
            break
        if s.startswith(">"):
            continue
        out.append(line.rstrip())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()[:8000]


def attachments(msg: Message) -> str:
    names = [p.get_filename() for p in msg.walk() if p.get_filename()]
    return ", ".join(str(make_header(decode_header(n))) for n in names)[:300]


def classify(msg: Message, body: str) -> str:
    frm, subj = parseaddr(msg.get("From", ""))[1].lower(), _h(msg, "Subject")
    ctype = msg.get_content_type()
    if ctype == "multipart/report" or re.match(r"^(mailer-daemon|postmaster)@", frm) or \
            re.search(r"undeliver|delivery status notification|delivery failure|returned mail|退信|未能送达|投递失败", subj, re.I):
        return "bounce"
    auto = (msg.get("Auto-Submitted", "no") or "no").lower()
    if auto != "no" or msg.get("X-Autoreply") or msg.get("X-Autorespond") or (msg.get("Precedence", "") or "").lower() in ("auto_reply", "bulk", "junk") or \
            re.search(r"out of (the )?office|automatic reply|auto[- ]?reply|自动回复|休假", subj, re.I):
        return "auto"
    if re.search(r"\b(unsubscribe|remove me|stop (emailing|sending)|do not (contact|email))\b|退订|不要再发|别再发", body[:2000], re.I):
        return "optout"
    return "reply"


def _ids(msg: Message) -> list[str]:
    raw = " ".join([msg.get("In-Reply-To", "") or "", msg.get("References", "") or ""])
    return re.findall(r"<[^<>\s]+>", raw)


def match_lead(cur, msg: Message, raw_text: str = "") -> tuple[int | None, int | None, str]:
    """返回 (lead_id, touch_id, 依据)。"""
    ids = _ids(msg) or re.findall(r"<[^<>\s]+@[^<>\s]+>", raw_text)[:20]
    if ids:
        cur.execute("SELECT id, lead_id FROM outreach_touches WHERE message_id = ANY(%s) ORDER BY id DESC LIMIT 1", (ids,))
        r = cur.fetchone()
        if r:
            return r["lead_id"], r["id"], "回信头"
    addrs = [a.lower() for _n, a in getaddresses([msg.get("From", ""), msg.get("Reply-To", "")]) if a]
    if raw_text:  # 退信：从正文里找原收件人
        addrs += [a.lower() for a in re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", raw_text)[:30]]
    for a in addrs:
        cur.execute("SELECT id FROM crm_leads WHERE lower(email) = %s ORDER BY id DESC LIMIT 1", (a,))
        r = cur.fetchone()
        if r:
            cur.execute("SELECT id FROM outreach_touches WHERE lead_id = %s AND status IN ('sent','bounced') ORDER BY sent_at DESC NULLS LAST LIMIT 1", (r["id"],))
            t = cur.fetchone()
            return r["id"], (t or {}).get("id"), "发件人邮箱"
    if not raw_text:
        dom = addrs[0].split("@", 1)[1] if addrs and "@" in addrs[0] else ""
        if dom and dom not in GENERIC:
            cur.execute("SELECT id FROM crm_leads WHERE lower(domain) IN (%s, %s) ORDER BY id DESC LIMIT 1", (dom, "www." + dom))
            r = cur.fetchone()
            if r:
                return r["id"], None, "公司域名"
    return None, None, ""


async def handle_message(mb: dict[str, Any], uid: int, raw: bytes) -> str:
    msg = email.message_from_bytes(raw)
    mid, frm, subj = (msg.get("Message-ID", "") or "")[:200], parseaddr(msg.get("From", ""))[1][:200], _h(msg, "Subject")[:200]
    full = _text(msg)
    kind = classify(msg, full)
    # 退信的原始 Message-ID 和收件人在技术附件（message/delivery-status、rfc822 头）里，所以退信用整封原文来找
    blob = (raw.decode("utf-8", "replace") + "\n" + full) if kind == "bounce" else ""
    with pool.connection() as conn, conn.cursor() as cur:
        lead_id, touch_id, how = match_lead(cur, msg, blob)
    note = how
    if kind == "bounce" and lead_id:
        diag = (re.search(r"(?im)^(diagnostic-code|status)\s*:\s*(.+)$", blob) or [None, None, ""])[2].strip()[:150]
        with pool.connection() as conn:
            with conn.cursor() as cur:
                if touch_id:
                    cur.execute("UPDATE outreach_touches SET status='bounced', send_error=%s WHERE id=%s", (f"退信：{diag}"[:220], touch_id))
                cur.execute("UPDATE outreach_touches SET status='cancelled_bounced' WHERE lead_id=%s AND status IN ('pending_approval','scheduled') RETURNING id", (lead_id,))
                n = len(cur.fetchall())
                cur.execute("UPDATE crm_leads SET email_status='bounced', updated_at=NOW() WHERE id=%s", (lead_id,))
            conn.commit()
        note = f"{how} · 退信 {diag}".strip()
        await emit_event("lead", "lead", lead_id, "fail", f"开发信被退回（{diag or '邮箱可能无效'}），已停止 {n} 条后续跟进")
    elif kind in ("reply", "optout") and lead_id:
        from .routes_crm_outreach import handle_inbound, mark_opt_out
        res = await handle_inbound(lead_id, "email", f"Subject: {subj}\n\n{strip_quoted(full)}", attachments(msg))
        chain = re.findall(r"<[^<>\s]+>", msg.get("References", "") or "") + re.findall(r"<[^<>\s]+>", msg.get("In-Reply-To", "") or "")
        refs = " ".join(dict.fromkeys(chain))[-900:]  # 回复时接在原邮件往来下面：按时间顺序（最早在前）、去重
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE crm_leads SET email_status='ok' WHERE id=%s AND email_status<>'bounced'", (lead_id,))
                cur.execute("UPDATE lead_messages SET email_message_id=%s, email_references=%s, email_subject=%s, mailbox_id=%s WHERE id=%s",
                            (mid, refs, subj, mb["id"], ((res or {}).get("message") or {}).get("id")))
            conn.commit()
        if kind == "optout":
            await mark_opt_out(lead_id)
    elif kind == "auto" and lead_id:
        await emit_event("lead", "lead", lead_id, "run", f"收到自动回复：{subj[:60]}")
    if not lead_id:
        kind = "unmatched" if kind in ("reply", "optout") else kind
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""INSERT INTO mail_inbound_log (mailbox_id, uid, message_id, from_addr, subject, kind, lead_id, touch_id, note, received_at)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,NOW()) ON CONFLICT (mailbox_id, uid) DO NOTHING""",
                        (mb["id"], uid, mid, frm, subj, kind, lead_id, touch_id, note[:200]))
        conn.commit()
    return kind


async def poll_mailbox(mb: dict[str, Any]) -> dict[str, int]:
    stats: dict[str, int] = {}
    m = await asyncio.to_thread(connect, mb)
    try:
        typ, _ = m.select("INBOX", readonly=True)
        if typ != "OK":
            raise RuntimeError("打不开收件箱")
        uv = int((m.untagged_responses.get("UIDVALIDITY") or [b"0"])[0])
        typ, data = m.uid("SEARCH", None, "ALL")
        uids = [int(x) for x in (data[0] or b"").split()] if typ == "OK" else []
        last = int(mb.get("imap_last_uid") or 0)
        if uv != int(mb.get("imap_uidvalidity") or 0):
            last = max(uids or [0])  # 第一次连接（或服务商重建了邮箱）：从现在开始，不导入历史邮件
        else:
            for uid in [u for u in uids if u > last][:MAX_PER_RUN]:
                typ, d = m.uid("FETCH", str(uid), "(BODY.PEEK[])")
                if typ == "OK" and d and isinstance(d[0], tuple):
                    k = await handle_message(mb, uid, d[0][1])
                    stats[k] = stats.get(k, 0) + 1
                last = uid
    finally:
        try:
            m.logout()
        except Exception:
            pass
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE outreach_mailboxes SET imap_last_uid=%s, imap_uidvalidity=%s, imap_last_check=NOW(), imap_last_error='' WHERE id=%s", (last, uv, mb["id"]))
        conn.commit()
    return stats


async def poll_all(force: bool = False) -> dict[str, Any]:
    global _last
    if not force and time.time() - _last < CHECK_EVERY:
        return {}
    _last = time.time()
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM outreach_mailboxes WHERE enabled AND imap_enabled AND imap_pass_enc <> '' ORDER BY id")
        boxes = cur.fetchall()
    out: dict[str, Any] = {}
    for mb in boxes:
        try:
            out[mb["email"]] = await poll_mailbox(mb)
        except Exception as e:
            err = f"{type(e).__name__}: {str(e)[:160]}"
            with pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("UPDATE outreach_mailboxes SET imap_last_check=NOW(), imap_last_error=%s WHERE id=%s", (err, mb["id"]))
                conn.commit()
            out[mb["email"]] = {"error": err}
    return out


async def mail_tick() -> None:
    try:
        await poll_all()
    except Exception:
        pass


def save_password(plain: str) -> str:
    return encrypt_secret(plain) if plain else ""
