"""告警发送通道（主备顺序）：WhatsApp 官方 Cloud API → WhatsApp CallMeBot → 群机器人 Webhook（可选）。

- 按顺序尝试，第一个发送成功就停止；全部失败时返回每个通道的错误
- 官方 Cloud API 复用系统里的 WhatsApp 连接（whatsapp_config），配置了审核通过的模板时用模板发送（不受 24 小时窗口限制），
  否则发普通文本（只有对方 24 小时内给企业号发过消息才能送达）
- CallMeBot：用户自己的 WhatsApp 号码 + 从 CallMeBot 拿到的 apikey；消息会经过 CallMeBot 的服务器
- 消息内容只有系统状态与数量，不含客户资料
"""
import re
from typing import Any
from urllib.parse import urlparse

import httpx

KEYWORD = "Artdon"
CHANNEL_LABEL = {"whatsapp": "WhatsApp 官方", "callmebot": "WhatsApp CallMeBot", "webhook": "群机器人 Webhook"}


def valid_url(url: str) -> bool:
    p = urlparse(url or "")
    local = p.scheme == "http" and p.hostname in ("127.0.0.1", "localhost")  # 仅供本机测试
    return (p.scheme == "https" and bool(p.hostname)) or local


def mask(s: str, keep: int = 4) -> str:
    if not s:
        return ""
    host = urlparse(s).hostname if s.startswith("http") else ""
    return f"{host + ' ' if host else ''}…{s[-keep:]}"


def phones(raw: str) -> list[str]:
    """号码之间用逗号、分号或换行分隔；号码内部的空格、横线、括号会被去掉。"""
    return [p for p in (re.sub(r"\D", "", x) for x in re.split(r"[,，;；\n]+", raw or "")) if 7 <= len(p) <= 15]


def to_whatsapp(title: str, lines: list[str]) -> str:
    """WhatsApp 文本：*粗体*，链接写成「文字: 地址」。"""
    body = "\n".join(lines)
    body = re.sub(r"\*\*(.+?)\*\*", r"*\1*", body)
    body = re.sub(r"\[(.+?)\]\((.+?)\)", r"\1: \2", body)
    return f"*{KEYWORD} · {title}*\n{body}"


def flat(title: str, lines: list[str]) -> str:
    """模板变量不允许换行、制表符或连续 4 个以上空格，最长 1024。"""
    t = to_whatsapp(title, lines).replace("*", "")
    t = re.sub(r"\s*\n+\s*", "；", t)
    return re.sub(r"\s{2,}", " ", t)[:1000]


def _webhook_payload(url: str, title: str, lines: list[str], level: str) -> dict[str, Any]:
    host, body = (urlparse(url).hostname or "").lower(), "\n".join(lines)
    plain = re.sub(r"\*\*(.+?)\*\*", r"\1", re.sub(r"\[(.+?)\]\((.+?)\)", r"\1 \2", body))
    if host.endswith("qyapi.weixin.qq.com"):
        return {"msgtype": "markdown", "markdown": {"content": f"**{KEYWORD} · {title}**\n{body}"}}
    if host.endswith("dingtalk.com"):
        return {"msgtype": "markdown", "markdown": {"title": f"{KEYWORD} {title}", "text": f"### {KEYWORD} · {title}\n\n" + "\n\n".join(lines)}}
    if host.endswith("feishu.cn") or host.endswith("larksuite.com"):
        return {"msg_type": "text", "content": {"text": f"{KEYWORD} · {title}\n{plain}"}}
    return {"source": KEYWORD, "title": title, "level": level, "text": plain}


def _json_err(r: httpx.Response) -> str:
    try:
        d = r.json()
    except Exception:
        return "" if r.status_code < 300 else f"HTTP {r.status_code}"
    if isinstance(d, dict):
        if isinstance(d.get("error"), dict):
            e = d["error"]
            return f"{e.get('message', '错误')}（代码 {e.get('code', '?')}）"[:200]
        code = d.get("errcode", d.get("code", d.get("StatusCode", 0)))
        if code not in (0, "0", None):
            return str(d.get("errmsg") or d.get("msg") or f"错误码 {code}")[:200]
    return "" if r.status_code < 300 else f"HTTP {r.status_code}"


def send_webhook(url: str, title: str, lines: list[str], level: str) -> tuple[bool, str]:
    if not valid_url(url):
        return False, "Webhook 地址无效"
    try:
        r = httpx.post(url, json=_webhook_payload(url, title, lines, level), timeout=8.0)
    except Exception as e:
        return False, f"发送失败：{type(e).__name__}"
    err = _json_err(r)
    return not err, err


def send_callmebot(phone: str, apikey: str, title: str, lines: list[str], base: str = "https://api.callmebot.com") -> tuple[bool, str]:
    nums = phones(phone)
    if not nums or not apikey:
        return False, "没有填写号码或 apikey"
    try:
        r = httpx.get(f"{base}/whatsapp.php", params={"phone": "+" + nums[0], "text": to_whatsapp(title, lines), "apikey": apikey}, timeout=20.0)
    except Exception as e:
        return False, f"发送失败：{type(e).__name__}"
    txt = re.sub(r"<[^>]+>", " ", r.text or "")
    if r.status_code < 300 and re.search(r"queued|sent", txt, re.I) and not re.search(r"error|invalid|not allowed", txt, re.I):
        return True, ""
    return False, (re.sub(r"\s+", " ", txt).strip() or f"HTTP {r.status_code}")[:200]


def wa_cloud(cfg: dict[str, Any]) -> dict[str, Any] | None:
    """官方通道是否可用：系统 WhatsApp 连接已启用且有令牌，并且告警设置里填了接收号码。"""
    if not phones(cfg.get("wa_to", "")):
        return None
    try:
        from .whatsapp_service import get_wa_config
        w = get_wa_config(True)
    except Exception:
        return None
    return w if w.get("enabled") and w.get("phone_number_id") and w.get("access_token") else None


def send_wa_cloud(cfg: dict[str, Any], w: dict[str, Any], title: str, lines: list[str]) -> tuple[bool, str]:
    url = f"https://graph.facebook.com/{w.get('graph_version') or 'v22.0'}/{w['phone_number_id']}/messages"
    tpl, errs, targets = (cfg.get("wa_template") or "").strip(), [], phones(cfg.get("wa_to", ""))
    if not targets:
        return False, "没有有效的接收号码"
    for to in targets:
        if tpl:
            body = {"messaging_product": "whatsapp", "to": to, "type": "template", "template": {"name": tpl, "language": {"code": cfg.get("wa_lang") or "zh_CN"},
                    "components": [{"type": "body", "parameters": [{"type": "text", "text": flat(title, lines)}]}]}}
        else:
            body = {"messaging_product": "whatsapp", "to": to, "type": "text", "text": {"preview_url": False, "body": to_whatsapp(title, lines)[:4000]}}
        try:
            r = httpx.post(url, json=body, headers={"Authorization": f"Bearer {w['access_token']}"}, timeout=15.0)
            err = _json_err(r)
            if not err and not (r.json() or {}).get("messages"):
                err = "接口没有返回消息编号"
        except Exception as e:
            err = f"发送失败：{type(e).__name__}"
        if err:
            if "131047" in err:
                err = "超过 24 小时会话窗口：请配置审核通过的提醒模板"
            errs.append(f"{to[-4:]}: {err}")
    return (not errs), "；".join(errs)


def configured(cfg: dict[str, Any]) -> list[str]:
    out = []
    if wa_cloud(cfg):
        out.append("whatsapp")
    if phones(cfg.get("cmb_phone", "")) and cfg.get("cmb_apikey"):
        out.append("callmebot")
    if valid_url(cfg.get("webhook_url", "")):
        out.append("webhook")
    return out


def send_via(cfg: dict[str, Any], channel: str, title: str, lines: list[str], level: str = "warn") -> tuple[bool, str]:
    if channel == "whatsapp":
        w = wa_cloud(cfg)
        return send_wa_cloud(cfg, w, title, lines) if w else (False, "WhatsApp 官方通道未配置")
    if channel == "callmebot":
        return send_callmebot(cfg.get("cmb_phone", ""), cfg.get("cmb_apikey", ""), title, lines, cfg.get("cmb_base") or "https://api.callmebot.com")
    return send_webhook(cfg.get("webhook_url", ""), title, lines, level)


def send(cfg: dict[str, Any], title: str, lines: list[str], level: str = "warn") -> tuple[bool, str, str]:
    """按主备顺序发送，返回 (是否成功, 失败说明, 实际送达的通道)。"""
    errs = []
    for c in configured(cfg):
        ok, err = send_via(cfg, c, title, lines, level)
        if ok:
            return True, ("；".join(errs) + "（已改用备用通道）") if errs else "", c
        errs.append(f"{CHANNEL_LABEL[c]}：{err}")
    return False, "；".join(errs) or "没有配置任何告警通道", ""
