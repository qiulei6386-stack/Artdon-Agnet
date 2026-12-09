#!/usr/bin/env python3
"""raxlio.com 主机看门狗（systemd 定时器每 5 分钟运行一次，只用 Python 标准库）。

检查应用自己发现不了的问题：公网能否访问 API、三个容器是否健康、磁盘、每日备份、TLS 证书。
与应用共用系统后台里设置的群机器人 Webhook（从数据库读取，并在本机缓存一份，数据库挂了也能发）。
状态变化时才发：触发发一次，6 小时仍未恢复再提醒，恢复时发「已恢复」；记录写进 ops_alert_events（来源=服务器）。
用法：raxlio-watchdog.py [--dry-run]   （--dry-run 只打印检查结果，不发送、不改状态）
"""
import json
import os
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from urllib.parse import urlparse

COMPOSE = os.environ.get("RAXLIO_COMPOSE", "/data/soulighting-workflow/backend/docker-compose.yml")
STATE_DIR = os.environ.get("RAXLIO_WD_STATE", "/var/lib/raxlio-watchdog")
HEALTH_URL = "https://raxlio.com/api/v1/health"
TLS_HOST = "raxlio.com"
BACKUP_STATUS = "/var/backups/raxlio.com/last-status.json"
CONTAINERS = ["backend-api-1", "backend-postgres-1", "backend-redis-1"]
DISKS = ["/", "/data"]
DISK_PCT, BACKUP_MAX_AGE_H, TLS_DAYS, REMIND_S, API_FAILS = 85, 26, 14, 6 * 3600, 2
KEYWORD = "Artdon"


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
    rc, out = psql("SELECT enabled, webhook_url FROM ops_alert_config WHERE id = 1;")
    if rc == 0 and out:
        en, url = (out.split("\t") + [""])[:2]
        cfg = {"enabled": en == "t", "webhook_url": url}
        _write(cache, cfg)
        return cfg
    try:
        with open(cache) as f:
            return {**json.load(f), "cached": True}
    except Exception:
        return {"enabled": False, "webhook_url": ""}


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


def record(key: str, kind: str, level: str, title: str, detail: str, ok: bool, err: str) -> None:
    psql("INSERT INTO ops_alert_events (source, key, kind, level, title, detail, sent_ok, error) VALUES "
         f"('host', {lit(key)}, {lit(kind)}, {lit(level)}, {lit(title[:120])}, {lit(detail[:500])}, {'TRUE' if ok else 'FALSE'}, {lit(err[:200])});")


# ---------------- 检查：返回 {key: (触发?, 名称, 说明, 级别)} ----------------
def check_api(state: dict) -> tuple[bool, str]:
    try:
        with urllib.request.urlopen(HEALTH_URL, timeout=12) as r:
            ok = r.status == 200
    except Exception:
        ok = False
    fails = 0 if ok else int(state.get("api", {}).get("fails", 0)) + 1
    state.setdefault("api", {})["fails"] = fails
    return fails >= API_FAILS, (f"公网访问 {HEALTH_URL} 连续 {fails} 次失败（每次间隔 5 分钟）" if fails else "正常")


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
    active = cfg.get("enabled") and cfg.get("webhook_url", "").startswith(("https://", "http://127.0.0.1"))
    for key, (firing, name, detail, level) in res.items():
        prev = state.get(key, {})
        if not active:
            break
        kind = "fire" if firing and not prev.get("firing") else "remind" if firing and now - prev.get("last_sent", now) > REMIND_S \
            else "resolve" if not firing and prev.get("firing") else ""
        if kind:
            title = {"fire": name, "remind": f"{name}（仍未恢复）", "resolve": f"已恢复：{name}"}[kind]
            lines = [f"> {detail}" if kind != "resolve" else f"> 持续了约 {int((now - prev.get('since', now)) // 60)} 分钟", f"服务器检查时间：{datetime.now().strftime('%m-%d %H:%M')}"]
            ok, err = send(cfg["webhook_url"], title, lines, "ok" if kind == "resolve" else level)
            record(key, kind, "ok" if kind == "resolve" else level, title, detail, ok, err)
            print(f"  发送 {title}：{'成功' if ok else '失败 ' + err}")
            if not ok and kind == "fire":
                continue
            if ok:
                prev["last_sent"] = now
        prev["since"] = (prev.get("since", now) if prev.get("firing") else now) if firing else None
        prev["firing"] = firing
        state[key] = {**state.get(key, {}), **prev}
    _write(path, state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
