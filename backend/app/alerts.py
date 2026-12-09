"""运维告警：规则检查（每 5 分钟）、去重、仍未恢复提醒、恢复通知，以及每日待办摘要。

- 发送通道按主备顺序：WhatsApp 官方 Cloud API → WhatsApp CallMeBot → 群机器人 Webhook（见 alert_channels.py）
- 规则只做计数查询，结果超过阈值即「触发」；同一规则触发后只发一次，12 小时仍未恢复再提醒，恢复时发「已恢复」
- 同一轮检查里的多条变化合并成一条消息发送，避免刷屏
- 告警关闭或没有任何通道时不检查、不记录状态，这样开启后第一次检查就能把当前的问题发出来
- 每日摘要在设定的整点（北京时间）发一次，同时证明告警通道本身是通的
- 服务器层面（API 挂掉、磁盘、备份、证书）由主机上的 deploy/alert/raxlio-watchdog.py 检查，记录写进同一张事件表
"""
import asyncio
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from . import alert_channels as ch
from .db import pool

BJT = timezone(timedelta(hours=8))
CHECK_EVERY = 300
REMIND_AFTER = timedelta(hours=12)

DDL = [
    """CREATE TABLE IF NOT EXISTS ops_alert_config (
           id INT PRIMARY KEY DEFAULT 1, enabled BOOLEAN NOT NULL DEFAULT FALSE, webhook_url TEXT NOT NULL DEFAULT '',
           digest_hour INT NOT NULL DEFAULT 9, rules_json JSONB NOT NULL DEFAULT '{}'::jsonb, updated_by TEXT NOT NULL DEFAULT '',
           updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW())""",
    """CREATE TABLE IF NOT EXISTS ops_alert_state (
           key TEXT PRIMARY KEY, firing BOOLEAN NOT NULL DEFAULT FALSE, value INT NOT NULL DEFAULT 0,
           since TIMESTAMPTZ, last_sent TIMESTAMPTZ, updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW())""",
    """CREATE TABLE IF NOT EXISTS ops_alert_events (
           id SERIAL PRIMARY KEY, source TEXT NOT NULL DEFAULT 'app', key TEXT NOT NULL, kind TEXT NOT NULL,
           level TEXT NOT NULL DEFAULT 'warn', title TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '',
           sent_ok BOOLEAN NOT NULL DEFAULT FALSE, error TEXT NOT NULL DEFAULT '', created_at TIMESTAMPTZ NOT NULL DEFAULT NOW())""",
    "CREATE INDEX IF NOT EXISTS ops_alert_events_created ON ops_alert_events (created_at DESC)",
    "ALTER TABLE ops_alert_config ADD COLUMN IF NOT EXISTS wa_to TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE ops_alert_config ADD COLUMN IF NOT EXISTS wa_template TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE ops_alert_config ADD COLUMN IF NOT EXISTS wa_lang TEXT NOT NULL DEFAULT 'zh_CN'",
    "ALTER TABLE ops_alert_config ADD COLUMN IF NOT EXISTS cmb_phone TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE ops_alert_config ADD COLUMN IF NOT EXISTS cmb_apikey TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE ops_alert_events ADD COLUMN IF NOT EXISTS channel TEXT NOT NULL DEFAULT ''",
    "INSERT INTO ops_alert_config (id) VALUES (1) ON CONFLICT (id) DO NOTHING",
]

# key, 名称, 说明, 计数 SQL, 阈值, 级别
RULES: list[tuple[str, str, str, str, int, str]] = [
    ("gz_crm_failed", "广州 CRM 同步失败", "已入库客户写入广州 CRM 失败",
     "SELECT COUNT(*) AS n FROM crm_leads WHERE in_crm AND gz_sync_status = 'failed'", 1, "crit"),
    ("gz_crm_stuck", "广州 CRM 同步卡住", "已入库客户排队超过 30 分钟还没写进广州",
     "SELECT COUNT(*) AS n FROM crm_leads WHERE in_crm AND gz_sync_status = 'pending' AND updated_at < NOW() - INTERVAL '30 minutes'", 1, "warn"),
    ("gz_quote_failed", "广州报价同步失败", "报价推送到广州 ERP 失败",
     "SELECT COUNT(*) AS n FROM gz_quotes WHERE gz_sync_status = 'failed'", 1, "crit"),
    ("mail_failed", "开发信发送失败", "过去 24 小时有开发信发送失败",
     "SELECT COUNT(*) AS n FROM outreach_touches WHERE status = 'failed' AND created_at > NOW() - INTERVAL '24 hours'", 1, "crit"),
    ("mailbox_error", "发信邮箱报错", "有启用中的发信邮箱出现错误",
     "SELECT COUNT(*) AS n FROM outreach_mailboxes WHERE enabled AND last_error <> ''", 1, "warn"),
    ("discovery_failed", "客户搜索失败", "过去 6 小时有客户搜索任务失败",
     "SELECT COUNT(*) AS n FROM lead_discovery_runs WHERE status = 'failed' AND COALESCE(finished_at, started_at) > NOW() - INTERVAL '6 hours'", 1, "warn"),
    ("research_failed", "背调任务失败", "过去 6 小时有深度背调任务失败",
     "SELECT COUNT(*) AS n FROM research_tasks WHERE status = 'failed' AND COALESCE(finished_at, created_at) > NOW() - INTERVAL '6 hours'", 1, "warn"),
    ("imap_error", "收信失败", "有开启收信的邮箱连接 IMAP 失败（密码改了、客户端专用密码失效或服务商故障）",
     "SELECT COUNT(*) AS n FROM outreach_mailboxes WHERE enabled AND imap_enabled AND imap_last_error <> ''", 1, "warn"),
    ("mail_bounced", "开发信被退回", "过去 24 小时有开发信被退回（客户邮箱可能无效）",
     "SELECT COUNT(*) AS n FROM mail_inbound_log WHERE kind = 'bounce' AND created_at > NOW() - INTERVAL '24 hours'", 1, "warn"),
    ("llm_errors", "模型调用连续出错", "过去 1 小时模型调用失败 ≥ 5 次（可能是额度用完、密钥失效或服务商故障）",
     "SELECT COUNT(*) AS n FROM llm_usage_logs WHERE NOT ok AND created_at > NOW() - INTERVAL '1 hour'", 5, "crit"),
]
RULE_KEYS = [r[0] for r in RULES]
EXTRA_RULES = [("gz_bridge_offline", "广州链路离线", "广州桥接程序超过 5 分钟没有心跳（曾经在线过才检查）", "crit")]

_last_check = 0.0


def ensure_schema() -> None:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            for sql in DDL:
                cur.execute(sql)
        conn.commit()


def load_config() -> dict[str, Any]:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM ops_alert_config WHERE id = 1")
        return cur.fetchone() or {"enabled": False, "webhook_url": "", "digest_hour": 9, "rules_json": {}}


def record(key: str, kind: str, level: str, title: str, detail: str, ok: bool, err: str, channel: str = "", source: str = "app") -> None:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO ops_alert_events (source, key, kind, level, title, detail, sent_ok, error, channel) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        (source, key, kind, level, title[:120], detail[:500], ok, err[:300], channel))
        conn.commit()


def notify(cfg: dict[str, Any], key: str, kind: str, level: str, title: str, lines: list[str]) -> bool:
    ok, err, via = ch.send(cfg, title, lines, level)
    record(key, kind, level, title, " / ".join(lines), ok, err, via)
    return ok


def _count(cur, sql: str) -> int:
    try:
        cur.execute(sql)
        row = cur.fetchone()
        return int((row or {}).get("n") or 0)
    except Exception:
        cur.connection.rollback()
        return -1  # 查询出错（表不存在等）：本轮不判断


def _bridge_offline() -> int:
    try:
        from .system_telemetry import _load_bridges
        bridges, _ = _load_bridges()
        seen = [b for b in bridges if b.get("age_sec") is not None]
        return 1 if seen and not any(b.get("online") for b in seen) and min(b["age_sec"] for b in seen) > 300 else 0
    except Exception:
        return -1


def evaluate() -> dict[str, int]:
    out: dict[str, int] = {}
    with pool.connection() as conn, conn.cursor() as cur:
        for key, _n, _d, sql, _t, _l in RULES:
            out[key] = _count(cur, sql)
    out["gz_bridge_offline"] = _bridge_offline()
    return out


def all_rules() -> list[tuple[str, str, str, int, str]]:
    return [(k, n, d, t, lv) for k, n, d, _s, t, lv in RULES] + [(k, n, d, 1, lv) for k, n, d, lv in EXTRA_RULES]


def check_once(cfg: dict[str, Any]) -> list[str]:
    """检查全部规则；本轮所有变化合并成一条消息发送，发送成功才更新「已发送」时间。返回本轮发出的标题。"""
    enabled_rules = cfg.get("rules_json") or {}
    values, now = evaluate(), datetime.now(timezone.utc)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM ops_alert_state")
            state = {r["key"]: r for r in cur.fetchall()}
    changes, upd = [], {}
    for key, name, desc, thr, level in all_rules():
        n = values.get(key, -1)
        if n < 0 or enabled_rules.get(key, True) is False:
            continue
        firing, prev = n >= thr, state.get(key) or {}
        kind = "fire" if firing and not prev.get("firing") else \
            "remind" if firing and prev.get("last_sent") and now - prev["last_sent"] > REMIND_AFTER else \
            "resolve" if not firing and prev.get("firing") else ""
        upd[key] = {"firing": firing, "value": n, "since": (prev.get("since") if prev.get("firing") else now) if firing else None,
                    "last_sent": prev.get("last_sent"), "kind": kind, "prev_firing": bool(prev.get("firing"))}
        if kind:
            icon = {"fire": "🔴" if level == "crit" else "🟠", "remind": "⏰", "resolve": "✅"}[kind]
            label = {"fire": name, "remind": f"{name}（仍未恢复）", "resolve": f"已恢复：{name}"}[kind]
            extra = f"当前 **{n}**" if kind != "resolve" else f"持续了 {_dur(prev.get('since'), now)}"
            changes.append((key, kind, "ok" if kind == "resolve" else level, label, f"{icon} {label} · {extra}", desc))
    sent: list[str] = []
    if changes:
        title = changes[0][3] if len(changes) == 1 else f"{len(changes)} 条告警变化"
        lines = [c[4] for c in changes] + ([f"> {changes[0][5]}"] if len(changes) == 1 else []) + ["[打开系统后台](https://raxlio.com/#adm/system)"]
        level = "crit" if any(c[2] == "crit" for c in changes) else changes[0][2]
        ok, err, via = ch.send(cfg, title, lines, level)
        for key, kind, lv, label, line, _d in changes:
            record(key, kind, lv, label, line, ok, err, via)
            if ok:
                upd[key]["last_sent"] = now
            elif kind == "fire":
                upd[key].update(firing=False, since=None)  # 没发出去：保持未触发，下一轮再试
        if ok:
            sent = [c[3] for c in changes]
    with pool.connection() as conn:
        with conn.cursor() as cur:
            for key, u in upd.items():
                cur.execute("""INSERT INTO ops_alert_state (key, firing, value, since, last_sent, updated_at) VALUES (%s,%s,%s,%s,%s,NOW())
                               ON CONFLICT (key) DO UPDATE SET firing=EXCLUDED.firing, value=EXCLUDED.value, since=EXCLUDED.since,
                               last_sent=EXCLUDED.last_sent, updated_at=NOW()""", (key, u["firing"], u["value"], u["since"], u["last_sent"]))
        conn.commit()
    return sent


def _dur(since, now) -> str:
    if not since:
        return "一段时间"
    m = int((now - since).total_seconds() // 60)
    return f"{m // 60} 小时 {m % 60} 分钟" if m >= 60 else f"{max(m, 1)} 分钟"


def digest_lines() -> list[str]:
    q = {
        "开发信等你审批": "SELECT COUNT(*) AS n FROM outreach_touches WHERE status = 'pending_approval'",
        "背调完成、等你决定是否入库": "SELECT COUNT(*) AS n FROM crm_leads WHERE status = 'pending_confirm' AND research_status = 'done'",
        "报价等你审批": "SELECT (SELECT COUNT(*) FROM quotes WHERE status = 'pending_approval') + (SELECT COUNT(*) FROM gz_quotes WHERE status = 'pending_approval') AS n",
        "客户回复等你批准": "SELECT COUNT(*) AS n FROM lead_messages WHERE reply_status = 'pending_approval'",
        "技术资料等你审批": "SELECT COUNT(*) AS n FROM doc_jobs WHERE ds_status = 'ready' AND approval_status = 'pending'",
        "还没背调的客户": "SELECT COUNT(*) AS n FROM crm_leads WHERE status <> 'dropped' AND research_status IN ('pending', 'failed')",
    }
    y = {
        "新增线索": "SELECT COUNT(*) AS n FROM crm_leads WHERE created_at >= date_trunc('day', NOW() AT TIME ZONE 'Asia/Shanghai') AT TIME ZONE 'Asia/Shanghai' - INTERVAL '1 day' AND created_at < date_trunc('day', NOW() AT TIME ZONE 'Asia/Shanghai') AT TIME ZONE 'Asia/Shanghai'",
        "完成背调": "SELECT COUNT(*) AS n FROM crm_leads WHERE researched_at >= date_trunc('day', NOW() AT TIME ZONE 'Asia/Shanghai') AT TIME ZONE 'Asia/Shanghai' - INTERVAL '1 day' AND researched_at < date_trunc('day', NOW() AT TIME ZONE 'Asia/Shanghai') AT TIME ZONE 'Asia/Shanghai'",
        "发出开发信": "SELECT COUNT(*) AS n FROM outreach_touches WHERE status = 'sent' AND sent_at >= date_trunc('day', NOW() AT TIME ZONE 'Asia/Shanghai') AT TIME ZONE 'Asia/Shanghai' - INTERVAL '1 day' AND sent_at < date_trunc('day', NOW() AT TIME ZONE 'Asia/Shanghai') AT TIME ZONE 'Asia/Shanghai'",
    }
    with pool.connection() as conn, conn.cursor() as cur:
        todo = [(k, _count(cur, s)) for k, s in q.items()]
        yday = [(k, _count(cur, s)) for k, s in y.items()]
    lines = [f"- {k}：**{n}**" for k, n in todo if n > 0]
    lines = lines or ["- 今天没有等你处理的事项"]
    lines.append("昨天：" + " · ".join(f"{k} {max(n, 0)}" for k, n in yday))
    lines.append("[打开 Artdon AI Workflow](https://raxlio.com)")
    return lines


def maybe_digest(cfg: dict[str, Any]) -> bool:
    hour = int(cfg.get("digest_hour") if cfg.get("digest_hour") is not None else 9)
    now = datetime.now(BJT)
    if hour < 0 or now.hour != hour:
        return False
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT 1 FROM ops_alert_events WHERE key = 'digest' AND kind = 'digest' AND sent_ok AND created_at >= %s", (now.replace(hour=0, minute=0, second=0, microsecond=0),))
        if cur.fetchone():
            return False
    return notify(cfg, "digest", "digest", "info", f"每日待办 · {now.strftime('%m-%d')}", digest_lines())


def tick_sync(force: bool = False) -> list[str]:
    global _last_check
    if not force and time.time() - _last_check < CHECK_EVERY:
        return []
    _last_check = time.time()
    cfg = load_config()
    if not cfg.get("enabled") or not ch.configured(cfg):
        return []
    sent = check_once(cfg)
    if maybe_digest(cfg):
        sent.append("每日待办")
    return sent


async def alert_tick() -> None:
    try:
        await asyncio.to_thread(tick_sync)
    except Exception:
        pass


def rule_status() -> list[dict[str, Any]]:
    cfg = load_config()
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM ops_alert_state")
        state = {r["key"]: r for r in cur.fetchall()}
    en = cfg.get("rules_json") or {}
    return [{"key": k, "name": n, "desc": d, "threshold": t, "level": lv, "enabled": en.get(k, True) is not False,
             "firing": bool((state.get(k) or {}).get("firing")), "value": (state.get(k) or {}).get("value", 0),
             "since": ((state.get(k) or {}).get("since") or "") and state[k]["since"].isoformat()} for k, n, d, t, lv in all_rules()]

