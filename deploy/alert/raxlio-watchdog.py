#!/usr/bin/env python3
"""raxlio.com 主机看门狗（systemd 定时器每 5 分钟运行一次，只用 Python 标准库）。

检查应用自己发现不了的问题：公网能否访问 API、三个容器是否健康、磁盘、每日备份、TLS 证书。
与应用共用系统后台里的告警通道，按主备顺序：WhatsApp 官方 Cloud API → WhatsApp CallMeBot → 群机器人 Webhook。
通道设置从数据库读取并缓存在本机（令牌仍是加密状态），数据库挂了也能发；官方通道的令牌用服务器上的密钥文件 + openssl 在本机解密。
同一次检查里的多条变化合并成一条消息。
状态变化时才发：触发发一次，6 小时仍未恢复再提醒，恢复时发「已恢复」；记录写进 ops_alert_events（来源=服务器）。
用法：raxlio-watchdog.py [--dry-run]   （--dry-run 只打印检查结果，不发送、不改状态）
"""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from urllib.parse import urlparse

COMPOSE = os.environ.get("RAXLIO_COMPOSE", "/data/soulighting-workflow/backend/docker-compose.yml")
STATE_DIR = os.environ.get("RAXLIO_WD_STATE", "/var/lib/raxlio-watchdog")
HEALTH_URL = "https://raxlio.com/api/v1/health"
LOCAL_HEALTH = "http://127.0.0.1:8100/api/v1/health"  # API 容器只发布在本机 8100 端口
TLS_HOST = "raxlio.com"
BACKUP_STATUS = "/var/backups/raxlio.com/last-status.json"
CONTAINERS = ["backend-api-1", "backend-postgres-1", "backend-redis-1"]
DISKS = ["/", "/data"]
DISK_PCT, BACKUP_MAX_AGE_H, TLS_DAYS, REMIND_S, API_FAILS = 85, 26, 14, 6 * 3600, 2
KEYWORD = "Artdon"
SECRETS_ENV = "/data/secrets/backend.env"
LABEL = {"whatsapp": "WhatsApp 官方", "callmebot": "CallMeBot", "webhook": "群机器人"}


def sh(args: list[str], stdin: str | None = None, timeout: int = 20) -> tuple[int, str]:
    try:
        p = subprocess.run(args, input=stdin, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "").strip()
    except Exception as e:
        return 1, str(e)


def psql(sql: str) -> tuple[int, str]:
    return sh(["docker", "compose", "-f", COMPOSE, "exec", "-T", "postgres", "sh", "-c",
               'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tA -F "\t" -v ON_ERROR_STOP=1'], stdin=sql)


def lit(text: str) -> str:
    """用随机 tag 的美元引号包住文本，内容里不可能出现同样的 tag，不需要转义。"""
    tag = "w" + secrets.token_hex(4)
    return f"${tag}${text}${tag}$"


def load_cfg() -> dict:
    cache = os.path.join(STATE_DIR, "config.json")
    q = ("SELECT a.enabled, a.webhook_url, a.wa_to, a.wa_template, a.wa_lang, a.cmb_phone, a.cmb_apikey, "
         "COALESCE(w.enabled, FALSE), COALESCE(w.phone_number_id, ''), COALESCE(w.graph_version, 'v22.0'), COALESCE(w.access_token_enc, '') "
         "FROM ops_alert_config a LEFT JOIN whatsapp_config w ON w.id = 1 WHERE a.id = 1;")
    rc, out = psql(q)
    if rc == 0 and out:
        f = (out.split("\t") + [""] * 11)[:11]
        cfg = {"enabled": f[0] == "t", "webhook_url": f[1], "wa_to": f[2], "wa_template": f[3], "wa_lang": f[4] or "zh_CN", "cmb_phone": f[5],
               "cmb_apikey": f[6], "wa_enabled": f[7] == "t", "wa_phone_id": f[8], "wa_graph": f[9] or "v22.0", "wa_token_enc": f[10]}
        _write(cache, cfg)
        return cfg
    try:
        with open(cache) as fh:
            return {**json.load(fh), "cached": True}
    except Exception:
        return {"enabled": False}


def fernet_decrypt(token: str) -> str:
    """解密应用用 Fernet 加密的令牌（密钥 = sha256("totp-v1:" + JWT_SECRET)），AES 部分交给系统 openssl。"""
    try:
        with open(SECRETS_ENV) as f:
            jwt = next(l.split("=", 1)[1].strip().strip('"\'') for l in f if l.startswith("JWT_SECRET="))
        key = hashlib.sha256(("totp-v1:" + jwt).encode()).digest()
        raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
        if raw[0] != 0x80 or not hmac.compare_digest(hmac.new(key[:16], raw[:-32], hashlib.sha256).digest(), raw[-32:]):
            return ""
        p = subprocess.run(["openssl", "enc", "-d", "-aes-128-cbc", "-K", key[16:].hex(), "-iv", raw[9:25].hex()], input=raw[25:-32], capture_output=True, timeout=10)
        return p.stdout.decode() if p.returncode == 0 else ""
    except Exception:
        return ""


def nums(raw: str) -> list[str]:
    return [p for p in (re.sub(r"\D", "", x) for x in re.split(r"[,，;；\n]+", raw or "")) if 7 <= len(p) <= 15]


def wa_text(title: str, lines: list[str]) -> str:
    body = re.sub(r"\[(.+?)\]\((.+?)\)", r"\1: \2", re.sub(r"\*\*(.+?)\*\*", r"*\1*", "\n".join(lines)))
    return f"*{KEYWORD} · {title}*\n{body}"


def http(url: str, data: dict | None = None, headers: dict | None = None, timeout: int = 15) -> tuple[int, str]:
    body = json.dumps(data, ensure_ascii=False).encode("utf-8") if data is not None else None
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json; charset=utf-8", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except Exception as e:
        return 0, type(e).__name__


def send_whatsapp(cfg: dict, title: str, lines: list[str]) -> tuple[bool, str]:
    token = fernet_decrypt(cfg.get("wa_token_enc", ""))
    if not token:
        return False, "解不开 WhatsApp 令牌"
    url, errs = f"https://graph.facebook.com/{cfg.get('wa_graph') or 'v22.0'}/{cfg['wa_phone_id']}/messages", []
    flat = re.sub(r"\s{2,}", " ", re.sub(r"\s*\n+\s*", "；", wa_text(title, lines).replace("*", "")))[:1000]
    for to in nums(cfg.get("wa_to", "")):
        if cfg.get("wa_template"):
            msg = {"messaging_product": "whatsapp", "to": to, "type": "template", "template": {"name": cfg["wa_template"], "language": {"code": cfg.get("wa_lang") or "zh_CN"},
                   "components": [{"type": "body", "parameters": [{"type": "text", "text": flat}]}]}}
        else:
            msg = {"messaging_product": "whatsapp", "to": to, "type": "text", "text": {"body": wa_text(title, lines)[:4000]}}
        code, out = http(url, msg, {"Authorization": f"Bearer {token}"})
        if code >= 300 or '"messages"' not in out:
            errs.append(f"{to[-4:]}: HTTP {code} {out[:120]}")
    return not errs, "；".join(errs)


def send_callmebot(cfg: dict, title: str, lines: list[str]) -> tuple[bool, str]:
    q = urllib.parse.urlencode({"phone": "+" + nums(cfg["cmb_phone"])[0], "text": wa_text(title, lines), "apikey": cfg["cmb_apikey"]})
    code, out = http(f"{cfg.get('cmb_base') or 'https://api.callmebot.com'}/whatsapp.php?{q}", timeout=20)
    txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", out))
    ok = code < 300 and re.search(r"queued|sent", txt, re.I) and not re.search(r"error|invalid|not allowed", txt, re.I)
    return bool(ok), "" if ok else txt.strip()[:160]


def channels(cfg: dict) -> list[str]:
    out = []
    if cfg.get("wa_enabled") and cfg.get("wa_phone_id") and cfg.get("wa_token_enc") and nums(cfg.get("wa_to", "")):
        out.append("whatsapp")
    if nums(cfg.get("cmb_phone", "")) and cfg.get("cmb_apikey"):
        out.append("callmebot")
    if (cfg.get("webhook_url") or "").startswith(("https://", "http://127.0.0.1")):
        out.append("webhook")
    return out


def send_all(cfg: dict, title: str, lines: list[str], level: str) -> tuple[bool, str, str]:
    errs = []
    for c in channels(cfg):
        ok, err = send_whatsapp(cfg, title, lines) if c == "whatsapp" else send_callmebot(cfg, title, lines) if c == "callmebot" else send(cfg["webhook_url"], title, lines, level)
        if ok:
            return True, ("；".join(errs) + "（已改用备用通道）") if errs else "", c
        errs.append(f"{LABEL[c]}：{err}")
    return False, "；".join(errs) or "没有配置任何告警通道", ""


def payload(url: str, title: str, lines: list[str], level: str) -> dict:
    host, body = (urlparse(url).hostname or "").lower(), "\n".join(lines)
    plain = body.replace("**", "")
    if host.endswith("qyapi.weixin.qq.com"):
        color = "info" if level == "ok" else "warning"
        return {"msgtype": "markdown", "markdown": {"content": f'<font color="{color}">**{KEYWORD} · {title}**</font>\n{body}'}}
    if host.endswith("dingtalk.com"):
        return {"msgtype": "markdown", "markdown": {"title": f"{KEYWORD} {title}", "text": f"### {KEYWORD} · {title}\n\n" + "\n\n".join(lines)}}
    if host.endswith("feishu.cn") or host.endswith("larksuite.com"):
        return {"msg_type": "text", "content": {"text": f"{KEYWORD} · {title}\n{plain}"}}
    return {"source": KEYWORD, "title": title, "level": level, "text": plain}


def send(url: str, title: str, lines: list[str], level: str) -> tuple[bool, str]:
    if not (url.startswith("https://") or url.startswith("http://127.0.0.1")):
        return False, "Webhook 地址无效"
    req = urllib.request.Request(url, data=json.dumps(payload(url, title, lines, level), ensure_ascii=False).encode("utf-8"), headers={"Content-Type": "application/json; charset=utf-8"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            raw = r.read().decode("utf-8", "replace")
    except Exception as e:
        return False, f"发送失败：{type(e).__name__}"
    try:
        d = json.loads(raw)
        code = d.get("errcode", d.get("code", d.get("StatusCode", 0)))
        if code not in (0, "0", None):
            return False, str(d.get("errmsg") or d.get("msg") or code)[:200]
    except Exception:
        pass
    return True, ""


def record(key: str, kind: str, level: str, title: str, detail: str, ok: bool, err: str, channel: str = "") -> None:
    psql("INSERT INTO ops_alert_events (source, key, kind, level, title, detail, sent_ok, error, channel) VALUES "
         f"('host', {lit(key)}, {lit(kind)}, {lit(level)}, {lit(title[:120])}, {lit(detail[:500])}, {'TRUE' if ok else 'FALSE'}, {lit(err[:300])}, {lit(channel)});")


# ---------------- 检查：返回 {key: (触发?, 名称, 说明, 级别)} ----------------
def _status(url: str) -> int:
    try:
        with urllib.request.urlopen(url, timeout=12) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return 0


def check_api(state: dict) -> tuple[bool, str]:
    """两段都要通：本机直连 API 必须 200；公网入口（nginx + HTTPS）有响应且不是 5xx。
    网站开了 IP 白名单，服务器自己访问公网地址会得到 403，这说明 nginx 和证书正常，算通过。"""
    local, edge = _status(LOCAL_HEALTH), _status(HEALTH_URL)
    ok = local == 200 and 0 < edge < 500
    fails = 0 if ok else int(state.get("api", {}).get("fails", 0)) + 1
    state.setdefault("api", {})["fails"] = fails
    if ok:
        return False, "正常"
    return fails >= API_FAILS, f"API 本机 {local or '无响应'}，网站入口 {edge or '无响应'}；连续 {fails} 次（每次间隔 5 分钟）"


def checks(state: dict) -> dict:
    out = {}
    f, d = check_api(state)
    out["api"] = (f, "网站 API 无法访问", d, "crit")
    bad = []
    for c in CONTAINERS:
        rc, s = sh(["docker", "inspect", "-f", "{{.State.Status}}|{{if .State.Health}}{{.State.Health.Status}}{{end}}", c])
        st, _, hl = (s if rc == 0 else "missing|").partition("|")
        if st != "running" or hl == "unhealthy":
            bad.append(f"{c}（{st}{'/' + hl if hl else ''}）")
    out["containers"] = (bool(bad), "容器异常", "、".join(bad) or "全部正常", "crit")
    full = []
    for p in DISKS:
        try:
            u = shutil.disk_usage(p)
            pct = round(u.used * 100 / u.total)
            if pct >= DISK_PCT:
                full.append(f"{p} 已用 {pct}%（剩 {u.free // 2**30} GB）")
        except Exception:
            pass
    out["disk"] = (bool(full), "磁盘空间不足", "；".join(full) or "正常", "warn")
    try:
        with open(BACKUP_STATUS) as fh:
            b = json.load(fh)
        age_h = (time.time() - datetime.fromisoformat(b["at"]).timestamp()) / 3600
        f = (not b.get("ok")) or age_h > BACKUP_MAX_AGE_H
        d = f"最近一次：{b.get('message', '')}，{age_h:.0f} 小时前" if f else "正常"
    except Exception as e:
        f, d = True, f"读不到备份状态文件（{type(e).__name__}）"
    out["backup"] = (f, "每日备份异常", d, "crit")
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((TLS_HOST, 443), timeout=10) as s, ctx.wrap_socket(s, server_hostname=TLS_HOST) as t:
            days = (ssl.cert_time_to_seconds(t.getpeercert()["notAfter"]) - time.time()) / 86400
        out["tls"] = (days < TLS_DAYS, "HTTPS 证书即将过期", f"还剩 {days:.0f} 天" if days < TLS_DAYS else "正常", "warn")
    except Exception as e:
        out["tls"] = (False, "HTTPS 证书", f"本次未能检查（{type(e).__name__}）", "warn")
    return out


def _write(path: str, obj: dict) -> None:
    os.makedirs(STATE_DIR, mode=0o700, exist_ok=True)
    tmp = path + ".tmp"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(obj, f, ensure_ascii=False)
    os.replace(tmp, path)


def main() -> int:
    dry = "--dry-run" in sys.argv
    path = os.path.join(STATE_DIR, "state.json")
    try:
        with open(path) as f:
            state = json.load(f)
    except Exception:
        state = {}
    cfg, now = load_cfg(), time.time()
    res = checks(state)
    print(" | ".join(f"{k}={'告警' if v[0] else 'ok'}" for k, v in res.items()) + (" | 配置来自本机缓存" if cfg.get("cached") else ""))
    if dry:
        for k, v in res.items():
            print(f"  {k}: {v[2]}")
        return 0
    if not (cfg.get("enabled") and channels(cfg)):
        _write(path, state)
        return 0
    changes = []
    for key, (firing, name, detail, level) in res.items():
        prev = state.setdefault(key, {})
        kind = "fire" if firing and not prev.get("firing") else "remind" if firing and now - prev.get("last_sent", now) > REMIND_S \
            else "resolve" if not firing and prev.get("firing") else ""
        if kind:
            label = {"fire": name, "remind": f"{name}（仍未恢复）", "resolve": f"已恢复：{name}"}[kind]
            icon = {"fire": "🔴" if level == "crit" else "🟠", "remind": "⏰", "resolve": "✅"}[kind]
            extra = detail if kind != "resolve" else f"持续了约 {int((now - (prev.get('since') or now)) // 60)} 分钟"
            changes.append((key, kind, "ok" if kind == "resolve" else level, label, f"{icon} {label} · {extra}"))
        prev["new_since"] = (prev.get("since") or now) if (firing and prev.get("firing")) else (now if firing else None)
        prev["new_firing"] = firing
    ok = False
    if changes:
        title = changes[0][3] if len(changes) == 1 else f"服务器 {len(changes)} 条告警变化"
        lines = [c[4] for c in changes] + [f"服务器检查时间：{datetime.now().strftime('%m-%d %H:%M')}"]
        ok, err, via = send_all(cfg, title, lines, "crit" if any(c[2] == "crit" for c in changes) else changes[0][2])
        print(f"  发送 {title}：{'成功（' + LABEL.get(via, via) + '）' if ok else '失败 ' + err}")
        for key, kind, lv, label, line in changes:
            record(key, kind, lv, label, line, ok, err, via)
    sent_kinds = {c[0]: c[1] for c in changes}
    for key, prev in state.items():
        if "new_firing" not in prev:
            continue
        if sent_kinds.get(key) == "fire" and not ok:
            prev["new_firing"], prev["new_since"] = False, None  # 没发出去：下一次再试
        if key in sent_kinds and ok:
            prev["last_sent"] = now
        prev["firing"], prev["since"] = prev.pop("new_firing"), prev.pop("new_since")
    _write(path, state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
