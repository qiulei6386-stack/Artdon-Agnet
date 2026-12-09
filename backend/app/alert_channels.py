"""告警发送通道：群机器人 Webhook。按地址自动识别企业微信 / 钉钉 / 飞书，其余按通用 JSON 发送。

消息统一用简单的 Markdown（标题 + 若干行），各通道按自己的格式包装；钉钉若开了「自定义关键词」安全设置，关键词请填 Artdon。
"""
import re
from typing import Any
from urllib.parse import urlparse

import httpx

KEYWORD = "Artdon"


def channel_of(url: str) -> str:
    host = (urlparse(url or "").hostname or "").lower()
    if host.endswith("qyapi.weixin.qq.com"):
        return "wecom"
    if host.endswith("dingtalk.com"):
        return "dingtalk"
    if host.endswith("feishu.cn") or host.endswith("larksuite.com"):
        return "feishu"
    return "generic" if host else ""


CHANNEL_LABEL = {"wecom": "企业微信群机器人", "dingtalk": "钉钉群机器人", "feishu": "飞书群机器人", "generic": "通用 Webhook（JSON）", "": "未配置"}


def valid_url(url: str) -> bool:
    p = urlparse(url or "")
    local = p.scheme == "http" and p.hostname in ("127.0.0.1", "localhost")  # 仅供本机测试
    return (p.scheme == "https" and bool(p.hostname)) or local


def mask(url: str) -> str:
    """只显示服务商和末尾 4 位，完整地址不回传浏览器。"""
    if not url:
        return ""
    host = urlparse(url).hostname or ""
    return f"{host} …{url[-4:]}"


def _plain(md: str) -> str:
    t = re.sub(r"</?font[^>]*>", "", md)
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", t)
    return re.sub(r"\[(.+?)\]\((.+?)\)", r"\1 \2", t)


def build_payload(url: str, title: str, lines: list[str], level: str = "warn") -> dict[str, Any]:
    color = {"crit": "warning", "warn": "warning", "ok": "info", "info": "comment"}.get(level, "comment")
    head = f"**{KEYWORD} · {title}**"
    body = "\n".join(lines)
    ch = channel_of(url)
    if ch == "wecom":
        return {"msgtype": "markdown", "markdown": {"content": f'<font color="{color}">{head}</font>\n{body}'}}
    if ch == "dingtalk":
        return {"msgtype": "markdown", "markdown": {"title": f"{KEYWORD} {title}", "text": f"### {KEYWORD} · {title}\n\n" + "\n\n".join(lines)}}
    if ch == "feishu":
        return {"msg_type": "text", "content": {"text": _plain(f"{head}\n{body}")}}
    return {"source": KEYWORD, "title": title, "level": level, "text": _plain(body)}


def send(url: str, title: str, lines: list[str], level: str = "warn") -> tuple[bool, str]:
    """返回 (是否成功, 错误说明)。各家机器人即使 HTTP 200 也可能在 JSON 里报错，这里一起判断。"""
    if not valid_url(url):
        return False, "Webhook 地址无效（必须是 https:// 开头）"
    try:
        r = httpx.post(url, json=build_payload(url, title, lines, level), timeout=8.0)
    except Exception as e:  # 网络错误
        return False, f"发送失败：{type(e).__name__}"
    if r.status_code >= 300:
        return False, f"HTTP {r.status_code}"
    try:
        data = r.json()
    except Exception:
        return True, ""
    if isinstance(data, dict):
        code = data.get("errcode", data.get("code", data.get("StatusCode", 0)))
        if code not in (0, "0", None):
            return False, str(data.get("errmsg") or data.get("msg") or data.get("StatusMessage") or f"错误码 {code}")[:200]
    return True, ""
