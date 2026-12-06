"""Server telemetry aggregator: Tokyo host stats, Guangzhou bridges/RTT, active Agents & LLMs."""
import asyncio
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
import shutil
import time
from typing import Any, Iterator
import uuid
from .db import pool
from .events import get_redis

GZ_BRIDGE_META = {
    "crm": "广州 CRM 同步",
    "quote": "广州报价同步",
    "mail": "广州邮件桥接",
}
_BRIDGES: dict[str, dict[str, Any]] = {}
_ACTIVE_LLM: dict[str, dict[str, Any]] = {}
_RTT_CACHE: dict[str, Any] = {"ts": 0.0, "host": "", "res": None}


def _iso(val: Any) -> str:
    if isinstance(val, datetime):
        return val.astimezone(timezone.utc).isoformat()
    return str(val or "")


def record_gz_bridge(key: str, ip: str = "", ua: str = "", path: str = "") -> None:
    """Record a heartbeat from one of the Guangzhou ERP bridge workers."""
    if key not in GZ_BRIDGE_META:
        return
    now = time.time()
    prev = _BRIDGES.get(key) or {}
    entry = {
        "key": key,
        "label": GZ_BRIDGE_META[key],
        "ts": now,
        "ip": ip or prev.get("ip", ""),
        "ua": ua[:64],
        "path": path[:80],
        "hits": int(prev.get("hits", 0)) + 1,
    }
    _BRIDGES[key] = entry
    try:
        get_redis().set(f"gz:bridge:{key}", json.dumps(entry, ensure_ascii=False), ex=3600)
    except Exception:
        pass


def _load_bridges() -> tuple[list[dict[str, Any]], str]:
    now = time.time()
    out: list[dict[str, Any]] = []
    last_ip = ""
    best_ts = 0.0
    for key, label in GZ_BRIDGE_META.items():
        rec = dict(_BRIDGES.get(key) or {})
        try:
            raw = get_redis().get(f"gz:bridge:{key}")
            if raw:
                rrec = json.loads(raw)
                if float(rrec.get("ts") or 0) > float(rec.get("ts") or 0):
                    rec = rrec
        except Exception:
            pass
        ts = float(rec.get("ts") or 0)
        age = round(max(0.0, now - ts), 1) if ts > 0 else None
        online = age is not None and age < 65.0
        ip = str(rec.get("ip") or "")
        if ip and ts >= best_ts:
            best_ts = ts
            last_ip = ip
        out.append({
            "key": key,
            "label": label,
            "online": online,
            "age_sec": age,
            "ip": ip,
            "ua": str(rec.get("ua") or ""),
            "hits": int(rec.get("hits") or 0),
        })
    return out, last_ip


@contextmanager
def track_llm_call(provider: str, model: str, task: str) -> Iterator[None]:
    """Track an in-flight LLM API call so the UI can show active models in real time."""
    cid = uuid.uuid4().hex[:8]
    _ACTIVE_LLM[cid] = {
        "id": cid,
        "provider": str(provider or ""),
        "model": str(model or ""),
        "task": str(task or ""),
        "started_ts": time.time(),
    }
    try:
        yield
    finally:
        _ACTIVE_LLM.pop(cid, None)


def get_active_llm() -> list[dict[str, Any]]:
    now = time.time()
    items = []
    for rec in list(_ACTIVE_LLM.values()):
        items.append({
            "id": rec["id"],
            "provider": rec["provider"],
            "model": rec["model"],
            "task": rec["task"],
            "elapsed_ms": int(max(0.0, now - rec["started_ts"]) * 1000),
        })
    return items


def collect_server_stats() -> dict[str, Any]:
    cpus = os.cpu_count() or 1
    try:
        load1, load5, load15 = (round(x, 2) for x in os.getloadavg())
    except Exception:
        load1 = load5 = load15 = 0.0
    cpu_pct = min(100.0, round(load1 / cpus * 100.0, 1))

    mem_total_kb = mem_avail_kb = 0
    try:
        with open("/proc/meminfo", encoding="utf-8") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    mem_total_kb = int(line.split()[1])
                elif line.startswith("MemAvailable:"):
                    mem_avail_kb = int(line.split()[1])
    except Exception:
        pass
    mem_total_gb = round(mem_total_kb / (1024 * 1024), 1) if mem_total_kb else 0.0
    mem_used_kb = max(0, mem_total_kb - mem_avail_kb) if mem_total_kb else 0
    mem_used_gb = round(mem_used_kb / (1024 * 1024), 1) if mem_total_kb else 0.0
    mem_pct = round(mem_used_kb / mem_total_kb * 100.0, 1) if mem_total_kb else 0.0

    du = shutil.disk_usage("/")
    gb = 1024 ** 3
    disk_total_gb = round(du.total / gb, 1)
    disk_used_gb = round(du.used / gb, 1)
    disk_pct = round(du.used / du.total * 100.0, 1) if du.total else 0.0

    uptime_sec = 0
    try:
        with open("/proc/uptime", encoding="utf-8") as f:
            uptime_sec = int(float(f.read().split()[0]))
    except Exception:
        pass

    redis_ok = False
    try:
        redis_ok = bool(get_redis().ping())
    except Exception:
        redis_ok = False

    return {
        "region": "东京 Tokyo",
        "cpus": cpus,
        "load": [load1, load5, load15],
        "cpu_pct": cpu_pct,
        "mem_total_gb": mem_total_gb,
        "mem_used_gb": mem_used_gb,
        "mem_pct": mem_pct,
        "disk_total_gb": disk_total_gb,
        "disk_used_gb": disk_used_gb,
        "disk_pct": disk_pct,
        "uptime_sec": uptime_sec,
        "redis_ok": redis_ok,
    }


async def probe_gz_rtt(host: str = "", force: bool = False) -> dict[str, Any]:
    target = (os.environ.get("GZ_PROBE_HOST") or host or "119.91.27.19").strip()
    port = int(os.environ.get("GZ_PROBE_PORT", "443"))
    now = time.time()
    cached = _RTT_CACHE.get("res")
    if not force and cached and _RTT_CACHE.get("host") == target and (now - float(_RTT_CACHE.get("ts") or 0)) < 20.0:
        return cached
    t0 = time.perf_counter()
    res: dict[str, Any]
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(target, port), timeout=2.0)
        rtt_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass
        res = {"ok": True, "host": target, "port": port, "rtt_ms": rtt_ms, "checked_at": datetime.now(timezone.utc).isoformat(), "error": ""}
    except Exception as exc:
        res = {"ok": False, "host": target, "port": port, "rtt_ms": None, "checked_at": datetime.now(timezone.utc).isoformat(), "error": str(exc)[:100]}
    _RTT_CACHE["ts"] = now
    _RTT_CACHE["host"] = target
    _RTT_CACHE["res"] = res
    return res


def _fetch_db_telemetry() -> dict[str, Any]:
    data: dict[str, Any] = {
        "db_ok": False,
        "discovery": [],
        "research": [],
        "gpt_agent": [],
        "queues": {"crm_pending": 0, "quote_pending": 0, "mail_pending": 0},
        "providers": [],
        "recent_calls": [],
        "mailboxes": {"active_count": 0, "sent_today": 0, "daily_limit": 0, "err_count": 0},
        "whatsapp": {"enabled": False, "configured": False},
        "alerts": {"pending_quotes": 0, "pending_docs": 0, "failed_crm_gz": 0, "failed_quote_gz": 0, "failed_mail_24h": 0},
    }
    try:
        with pool.connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT 1")
            data["db_ok"] = cur.fetchone() is not None

            cur.execute("SELECT id, country, city, keywords, status, created_at FROM lead_discovery_runs WHERE status IN ('queued','running') ORDER BY id DESC LIMIT 6")
            data["discovery"] = [
                {"id": r["id"], "target": f"{r['country']} {r['city']}".strip() or r["keywords"], "keywords": r["keywords"], "status": r["status"], "ts": _iso(r["created_at"])}
                for r in cur.fetchall()
            ]

            cur.execute(
                """SELECT t.id, t.lead_id, COALESCE(l.name,'') AS lead_name, t.status, COALESCE(t.started_at, t.created_at) AS ts
                   FROM research_tasks t LEFT JOIN crm_leads l ON l.id = t.lead_id
                   WHERE t.status IN ('queued','running') ORDER BY t.id DESC LIMIT 6"""
            )
            data["research"] = [
                {"id": r["id"], "lead_id": r["lead_id"], "name": r["lead_name"] or f"Lead #{r['lead_id']}", "status": r["status"], "ts": _iso(r["ts"])}
                for r in cur.fetchall()
            ]

            cur.execute("SELECT id, goal, status, tool_calls, COALESCE(started_at, created_at) AS ts FROM agent_tasks WHERE status IN ('queued','running') ORDER BY id DESC LIMIT 6")
            data["gpt_agent"] = [
                {"id": r["id"], "goal": r["goal"][:60], "status": r["status"], "tool_calls": int(r["tool_calls"] or 0), "ts": _iso(r["ts"])}
                for r in cur.fetchall()
            ]

            cur.execute("SELECT COUNT(*) AS c FROM crm_leads WHERE in_crm=TRUE AND gz_sync_status='pending' AND status<>'dropped'")
            crm_p = int((cur.fetchone() or {}).get("c") or 0)
            cur.execute("SELECT COUNT(*) AS c FROM gz_quotes WHERE gz_sync_status IN ('queued_draft','queued_submit')")
            quote_p = int((cur.fetchone() or {}).get("c") or 0)
            cur.execute("SELECT COUNT(*) AS c FROM outreach_touches WHERE status='queued_test' OR (status='scheduled' AND scheduled_utc <= NOW())")
            mail_p = int((cur.fetchone() or {}).get("c") or 0)
            data["queues"] = {"crm_pending": crm_p, "quote_pending": quote_p, "mail_pending": mail_p}

            cur.execute("SELECT provider, display_name, default_model, (api_key <> '') AS has_key, last_status FROM llm_providers ORDER BY provider")
            data["providers"] = cur.fetchall()

            cur.execute("SELECT task_key, provider, model, ok, latency_ms, error, created_at FROM llm_usage_logs ORDER BY id DESC LIMIT 6")
            rows_llm = [
                {"source": "task", "task": r["task_key"], "provider": r["provider"], "model": r["model"], "ok": bool(r["ok"]),
                 "latency_ms": int(r["latency_ms"] or 0), "error": r["error"] or "", "created_at": _iso(r["created_at"])}
                for r in cur.fetchall()
            ]
            cur.execute("SELECT cap, provider, model, ok, ms, error, created_at FROM agent_usage ORDER BY id DESC LIMIT 6")
            rows_ga = [
                {"source": "ga", "task": f"ga:{r['cap']}", "provider": r["provider"], "model": r["model"], "ok": bool(r["ok"]),
                 "latency_ms": int(r["ms"] or 0), "error": r["error"] or "", "created_at": _iso(r["created_at"])}
                for r in cur.fetchall()
            ]
            combined = sorted(rows_llm + rows_ga, key=lambda x: x["created_at"], reverse=True)
            data["recent_calls"] = combined[:8]

            cur.execute(
                """SELECT COUNT(*) FILTER (WHERE enabled) AS active_count,
                          COALESCE(SUM(CASE WHEN enabled AND sent_today_date = CURRENT_DATE THEN sent_today ELSE 0 END), 0) AS sent_today,
                          COALESCE(SUM(CASE WHEN enabled THEN daily_limit ELSE 0 END), 0) AS daily_limit,
                          COUNT(*) FILTER (WHERE enabled AND last_error <> '') AS err_count
                   FROM outreach_mailboxes"""
            )
            mb = cur.fetchone() or {}
            data["mailboxes"] = {
                "active_count": int(mb.get("active_count") or 0),
                "sent_today": int(mb.get("sent_today") or 0),
                "daily_limit": int(mb.get("daily_limit") or 0),
                "err_count": int(mb.get("err_count") or 0),
            }

            try:
                cur.execute("SELECT enabled, (phone_number_id <> '') AS configured FROM whatsapp_config WHERE id=1")
                wa = cur.fetchone()
                if wa:
                    data["whatsapp"] = {"enabled": bool(wa.get("enabled")), "configured": bool(wa.get("configured"))}
            except Exception:
                pass

            cur.execute("SELECT COUNT(*) AS c FROM quotes WHERE status='pending_approval'")
            pq = int((cur.fetchone() or {}).get("c") or 0)
            cur.execute("SELECT COUNT(*) AS c FROM doc_jobs WHERE ds_status='ready' AND approval_status='pending'")
            pd = int((cur.fetchone() or {}).get("c") or 0)
            cur.execute("SELECT COUNT(*) AS c FROM crm_leads WHERE in_crm=TRUE AND gz_sync_status='failed'")
            fc = int((cur.fetchone() or {}).get("c") or 0)
            cur.execute("SELECT COUNT(*) AS c FROM gz_quotes WHERE gz_sync_status='failed'")
            fq = int((cur.fetchone() or {}).get("c") or 0)
            cur.execute("SELECT COUNT(*) AS c FROM outreach_touches WHERE status='failed' AND created_at > NOW() - INTERVAL '24 hours'")
            fm = int((cur.fetchone() or {}).get("c") or 0)
            data["alerts"] = {"pending_quotes": pq, "pending_docs": pd, "failed_crm_gz": fc, "failed_quote_gz": fq, "failed_mail_24h": fm}
    except Exception:
        pass
    return data


async def collect_telemetry(force_probe: bool = False) -> dict[str, Any]:
    srv = collect_server_stats()
    bridges, last_ip = _load_bridges()
    db_info, rtt = await asyncio.gather(asyncio.to_thread(_fetch_db_telemetry), probe_gz_rtt(last_ip, force=force_probe))
    srv["db_ok"] = db_info["db_ok"]
    online_count = sum(1 for b in bridges if b["online"])
    running_total = len(db_info["discovery"]) + len(db_info["research"]) + len(db_info["gpt_agent"])
    alerts = db_info["alerts"]
    alerts_total = sum(alerts.values()) + db_info["mailboxes"]["err_count"]
    return {
        "ts": datetime.now(timezone.utc).isoformat(),
        "server": srv,
        "guangzhou": {"rtt": rtt, "bridges": bridges, "online_count": online_count, "bridge_total": len(bridges)},
        "agents": {
            "running_total": running_total,
            "discovery": db_info["discovery"],
            "research": db_info["research"],
            "gpt_agent": db_info["gpt_agent"],
            "queues": db_info["queues"],
        },
        "models": {"in_flight": get_active_llm(), "providers": db_info["providers"], "recent": db_info["recent_calls"]},
        "ops": {"mailboxes": db_info["mailboxes"], "whatsapp": db_info["whatsapp"], "alerts": alerts, "alerts_total": alerts_total},
    }
