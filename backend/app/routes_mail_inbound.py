"""收信设置接口（需要「模型与系统配置」权限）：每个发信邮箱的 IMAP 收信开关与密码、测试连接、立即收一次、最近收到的邮件记录。

收信密码加密保存在服务器，接口只回传「是否已填写」。腾讯企业邮开启安全登录时需要使用「客户端专用密码」。
"""
import asyncio
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import mail_inbound as mi
from .auth import require_any_perm
from .db import pool

router = APIRouter(prefix="/api/v1/mail-inbound", tags=["mail-inbound"])
ADMIN = require_any_perm("agent_outreach_mailbox", "can_manage_llm")
KIND_LABEL = {"reply": "客户回复", "optout": "退订", "bounce": "退信", "auto": "自动回复", "unmatched": "未对应到客户"}


class ImapReq(BaseModel):
    imap_enabled: bool | None = None
    imap_host: str | None = None
    imap_port: int | None = None
    imap_user: str | None = None
    imap_pass: str | None = None
    clear_pass: bool = False


def _row(mb: dict[str, Any]) -> dict[str, Any]:
    return {"id": mb["id"], "email": mb["email"], "owner": mb.get("gz_owner_name") or mb.get("display_name") or "", "source": mb.get("source"),
            "enabled": bool(mb.get("enabled")), "imap_enabled": bool(mb.get("imap_enabled")), "imap_host": mb.get("imap_host") or "",
            "imap_host_default": mi.default_host(mb), "imap_port": mb.get("imap_port") or 993, "imap_user": mb.get("imap_user") or "",
            "has_pass": bool(mb.get("imap_pass_enc")), "last_check": mb.get("imap_last_check"), "last_error": mb.get("imap_last_error") or "",
            "watching": bool(mb.get("imap_uidvalidity"))}


def _get(mid: int) -> dict[str, Any]:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM outreach_mailboxes WHERE id = %s", (mid,))
        mb = cur.fetchone()
    if not mb:
        raise HTTPException(status_code=404, detail="邮箱不存在")
    return mb


@router.get("/mailboxes")
def list_boxes(user: dict = Depends(ADMIN)):
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM outreach_mailboxes ORDER BY is_default DESC, id ASC")
        rows = [_row(r) for r in cur.fetchall()]
        cur.execute("SELECT kind, COUNT(*) AS n FROM mail_inbound_log WHERE created_at > NOW() - INTERVAL '7 days' GROUP BY kind")
        week = {r["kind"]: r["n"] for r in cur.fetchall()}
        cur.execute("SELECT COUNT(*) AS n FROM crm_leads WHERE email_status = 'bounced'")
        bounced = cur.fetchone()["n"]
    return {"mailboxes": rows, "week": week, "bounced_leads": bounced, "labels": KIND_LABEL}


@router.put("/mailboxes/{mid}")
def update_box(mid: int, req: ImapReq, user: dict = Depends(ADMIN)):
    mb = _get(mid)
    host = (mb.get("imap_host") or "") if req.imap_host is None else req.imap_host.strip()[:120]
    port = (mb.get("imap_port") or 993) if req.imap_port is None else req.imap_port
    usr = (mb.get("imap_user") or "") if req.imap_user is None else req.imap_user.strip()[:160]
    enc = "" if req.clear_pass else (mi.save_password(req.imap_pass.strip()) if req.imap_pass and req.imap_pass.strip() else mb.get("imap_pass_enc") or "")
    enabled = bool(mb.get("imap_enabled")) if req.imap_enabled is None else req.imap_enabled
    if not (1 <= int(port) <= 65535):
        raise HTTPException(status_code=400, detail="端口无效")
    if enabled and not enc:
        raise HTTPException(status_code=400, detail="请先填写收信密码再开启")
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""UPDATE outreach_mailboxes SET imap_enabled=%s, imap_host=%s, imap_port=%s, imap_user=%s, imap_pass_enc=%s,
                           imap_last_error=CASE WHEN %s THEN '' ELSE imap_last_error END, updated_at=NOW() WHERE id=%s""",
                        (enabled, host, port, usr, enc, enc != (mb.get("imap_pass_enc") or ""), mid))
        conn.commit()
    return _row(_get(mid))


@router.post("/mailboxes/{mid}/test")
async def test_box(mid: int, user: dict = Depends(ADMIN)):
    mb = _get(mid)

    def probe() -> str:
        m = mi.connect(mb)
        try:
            typ, data = m.select("INBOX", readonly=True)
            return f"连接成功，收件箱共 {int(data[0]) if typ == 'OK' else '?'} 封"
        finally:
            m.logout()
    try:
        return {"ok": True, "message": await asyncio.to_thread(probe)}
    except Exception as e:
        msg = str(e)
        hint = "（腾讯企业邮开启安全登录时要用「客户端专用密码」，并确认已开启 IMAP 服务）" if "LOGIN" in msg.upper() or "AUTH" in msg.upper() else ""
        return {"ok": False, "message": f"{type(e).__name__}: {msg[:160]}{hint}"}


@router.post("/check-now")
async def check_now(user: dict = Depends(ADMIN)):
    return {"result": await mi.poll_all(force=True)}


@router.get("/log")
def recent_log(limit: int = 30, user: dict = Depends(ADMIN)):
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("""SELECT g.id, g.kind, g.from_addr, g.subject, g.note, g.lead_id, l.name AS lead_name, m.email AS mailbox, g.created_at
                       FROM mail_inbound_log g LEFT JOIN crm_leads l ON l.id = g.lead_id LEFT JOIN outreach_mailboxes m ON m.id = g.mailbox_id
                       ORDER BY g.id DESC LIMIT %s""", (max(1, min(limit, 100)),))
        return cur.fetchall()
