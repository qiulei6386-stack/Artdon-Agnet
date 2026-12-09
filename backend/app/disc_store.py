"""Migration and read models for the lead-search agent (plans, timeline, run detail, company discovery history)."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from .db import pool
from .disc_config import SEA_MARKETS, DEFAULT_CONFIG, from_legacy_campaign, legacy_rule, summary_lines
from .disc_schedule import describe, next_run, occurrences, validate_rule, when_payload

UTC = timezone.utc
NOT_RECORDED = "历史未记录"


def migrate(cur: Any) -> None:
    """Additive schema change + fill new fields on existing plans without changing what they do."""
    cur.execute((Path(__file__).parent / "disc_schema.sql").read_text(encoding="utf-8"))
    cur.execute("SELECT * FROM lead_search_campaigns WHERE rule_json = '{}'::jsonb OR config_json = '{}'::jsonb")
    now = datetime.now(UTC)
    for row in cur.fetchall():
        cfg = row["config_json"] or from_legacy_campaign(row)
        rule = row["rule_json"] or legacy_rule(row)
        nxt = next_run(rule, now) if row["enabled"] else None
        cur.execute("UPDATE lead_search_campaigns SET config_json=%s::jsonb, rule_json=%s::jsonb, next_run_at=%s WHERE id=%s",
                    (json.dumps(cfg, ensure_ascii=False), json.dumps(rule), nxt, row["id"]))
    cur.execute("SELECT id, max_results, config_json FROM lead_search_campaigns WHERE config_json ? 'market' AND NOT (config_json ? 'min_new')")
    for row in cur.fetchall():
        cfg = dict(row["config_json"] or {})
        tnew = max(int(cfg.get("target_new") or row.get("max_results") or 5), 8)
        cfg["min_new"] = 5
        cfg["target_new"] = tnew
        cfg["max_rounds"] = 3
        cfg["per_channel_limit"] = max(int(cfg.get("per_channel_limit") or 1), 2)
        cur.execute("UPDATE lead_search_campaigns SET config_json=%s::jsonb, max_results=%s WHERE id=%s",
                    (json.dumps(cfg, ensure_ascii=False), tnew, row["id"]))
    cur.execute("SELECT name FROM discovery_presets")
    existing_presets = {r["name"] for r in cur.fetchall()}
    for label, country, city, tz, lang, local in SEA_MARKETS:
        if label in existing_presets:
            continue
        cfg = json.loads(json.dumps(DEFAULT_CONFIG))
        cfg["market"] = {"country": country, "city": city, "timezone": tz}
        cfg["search_lang"] = lang if lang in ("en", "fr") else "en"
        cfg["local_synonyms"] = local
        cur.execute("INSERT INTO discovery_presets (name, config_json) VALUES (%s, %s::jsonb)", (label, json.dumps(cfg, ensure_ascii=False)))


def q(sql: str, args: tuple = (), one: bool = False) -> Any:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, args)
            out = cur.fetchone() if one else cur.fetchall()
        conn.commit()
    return out


def plan_view(row: dict[str, Any]) -> dict[str, Any]:
    rule, cfg = row["rule_json"], row["config_json"]
    tz = rule.get("timezone", "UTC")
    return {
        "id": row["id"], "name": row["name"], "enabled": row["enabled"], "archived": row.get("archived", False),
        "config": cfg, "rule": rule, "rule_text": describe(rule) if rule else "",
        "summary": summary_lines(cfg) if cfg.get("market") and cfg.get("customer_types") else [],
        "next_run": when_payload(row.get("next_run_at"), tz) if row["enabled"] else None,
        "last_run_at": row["last_run_at"].isoformat() if row.get("last_run_at") else None,
        "legacy_migrated": bool(cfg.get("legacy_migrated")),
        "min_new": cfg.get("min_new", 5),
        "target_new": cfg.get("target_new", row["max_results"] or 8),
        "max_rounds": cfg.get("max_rounds", 3),
        "channels": [k for k, v in (cfg.get("channels") or {}).items() if isinstance(v, dict) and v.get("enabled")],
        # 旧字段继续返回，旧界面与其他代码不受影响
        "country": row["country"], "city": row["city"], "keywords": row["keywords"], "max_results": row["max_results"],
        "schedule_hour_utc": row["schedule_hour_utc"], "tz_offset": row["tz_offset"],
    }


def save_plan(plan_id: int | None, name: str, cfg: dict[str, Any], rule: dict[str, Any], enabled: bool) -> dict[str, Any]:
    rule = validate_rule(rule)
    nxt = next_run(rule, datetime.now(UTC)) if enabled else None
    m = cfg["market"]
    legacy = (m["country"], m["city"], cfg["product_terms"], cfg["target_new"])
    with pool.connection() as conn:
        with conn.cursor() as cur:
            if plan_id is None:
                cur.execute("""INSERT INTO lead_search_campaigns (name, country, city, keywords, max_results, enabled, config_json, rule_json, next_run_at)
                               VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s) RETURNING *""",
                            (name, *legacy, enabled, json.dumps(cfg, ensure_ascii=False), json.dumps(rule), nxt))
            else:
                cur.execute("""UPDATE lead_search_campaigns SET name=%s, country=%s, city=%s, keywords=%s, max_results=%s, enabled=%s,
                               config_json=%s::jsonb, rule_json=%s::jsonb, next_run_at=%s, updated_at=NOW() WHERE id=%s RETURNING *""",
                            (name, *legacy, enabled, json.dumps(cfg, ensure_ascii=False), json.dumps(rule), nxt, plan_id))
            row = cur.fetchone()
        conn.commit()
    return plan_view(row)


def _run_brief(r: dict[str, Any]) -> dict[str, Any]:
    cfg = r.get("config_json") or {}
    legacy = not cfg.get("market")
    st = r.get("stats_json") or {}
    dur = (r["finished_at"] - r["started_at"]).total_seconds() if r.get("finished_at") and r.get("started_at") else None
    tz = (cfg.get("market") or {}).get("timezone") or "Asia/Shanghai"
    return {
        "kind": "run", "run_id": r["id"], "plan_id": r["campaign_id"], "plan_name": r.get("plan_name") or "", "status": r["status"],
        "trigger": NOT_RECORDED if legacy else r["trigger"], "legacy": legacy,
        "country": r["country"], "city": r["city"], "keywords": r["keywords"],
        "scheduled": when_payload(r["scheduled_for"], (cfg.get("schedule") or {}).get("timezone") or tz) if r.get("scheduled_for") else None,
        "started": when_payload(r["started_at"], tz), "finished": when_payload(r["finished_at"], tz) if r.get("finished_at") else None,
        "duration_s": dur,
        "channels": sorted((st.get("channels") or {}).keys()) or (["web:gemini_google_search"] if legacy else []),
        "channel_status": {k: v["status"] for k, v in (st.get("channels") or {}).items()},
        "candidates": st.get("candidates") if not legacy else r["verified_sites"],
        "new": st.get("new") if not legacy else r["created_leads"],
        "existing": st.get("existing") if not legacy else r["skipped_duplicates"],
        "hits": sum((st.get("channel_hits") or {}).values()) if not legacy else r["found_raw"],
        "min_new": st.get("min_new", cfg.get("min_new", 0)),
        "target_new": st.get("target_new", cfg.get("target_new", 8)),
        "rounds_used": st.get("rounds_used", 1),
        "pre_deduped": st.get("pre_deduped", 0),
        "target_met": st.get("target_met"),
        "error": r["error"], "note": r.get("note", ""), "sample": cfg.get("sample", ""),
    }


def timeline(f: dict[str, Any]) -> list[dict[str, Any]]:
    now = datetime.now(UTC)
    start = f.get("from") or now - timedelta(days=14)
    end = f.get("to") or now + timedelta(days=14)
    rows = q("""SELECT r.*, c.name AS plan_name FROM lead_discovery_runs r LEFT JOIN lead_search_campaigns c ON c.id = r.campaign_id
                WHERE COALESCE(r.scheduled_for, r.started_at) BETWEEN %s AND %s ORDER BY COALESCE(r.scheduled_for, r.started_at) DESC LIMIT 400""", (start, end))
    items = [_run_brief(r) for r in rows]
    if end > now:  # 未来：按计划规则展开，标为「预计」
        for p in q("SELECT * FROM lead_search_campaigns WHERE enabled AND NOT archived AND rule_json <> '{}'::jsonb"):
            rule, cfg = p["rule_json"], p["config_json"]
            for t in occurrences(rule, max(now, start), end, limit=60):
                items.append({"kind": "planned", "plan_id": p["id"], "plan_name": p["name"], "status": "planned", "trigger": "schedule",
                              "country": cfg["market"]["country"], "city": cfg["market"]["city"], "keywords": cfg.get("product_terms", ""),
                              "scheduled": when_payload(t, rule["timezone"]), "channels": [k for k, v in cfg["channels"].items() if v.get("enabled")],
                              "rule_text": describe(rule), "sample": cfg.get("sample", "")})

    def keep(it: dict[str, Any]) -> bool:
        if f.get("country") and it["country"] != f["country"]:
            return False
        if f.get("plan_id") and str(it.get("plan_id")) != str(f["plan_id"]):
            return False
        if f.get("trigger") and it["trigger"] != f["trigger"]:
            return False
        if f.get("status") and it["status"] != f["status"]:
            return False
        if f.get("channel") and not any(c.startswith(f["channel"]) for c in it["channels"]):
            return False
        return True

    items = [i for i in items if keep(i)]
    items.sort(key=lambda i: (i.get("scheduled") or i.get("started") or {}).get("utc", ""), reverse=True)
    return items


def run_detail(run_id: int) -> dict[str, Any] | None:
    r = q("SELECT r.*, c.name AS plan_name FROM lead_discovery_runs r LEFT JOIN lead_search_campaigns c ON c.id=r.campaign_id WHERE r.id=%s", (run_id,), one=True)
    if not r:
        return None
    brief = _run_brief(r)
    cfg = r["config_json"] or {}
    if brief["legacy"]:
        # 旧记录：只展示已保存的字段，不补造查询词与事件时间
        return {**brief, "config": None, "summary": [], "channel_runs": [], "events": [], "stats": None,
                "companies": [{"key": str(d.get("lead_id") or d.get("domain") or d.get("name")), "name": d.get("name", ""), "lead_id": d.get("lead_id"),
                               "domain": d.get("domain", ""), "legacy_status": d.get("status", ""), "sources": []} for d in (r["details_json"] or [])],
                "legacy_note": "这是改造前的运行记录：只保存了起止时间、统计和结果名单；查询词、逐步事件与来源证据为「历史未记录」。"}
    crs = q("SELECT * FROM discovery_channel_runs WHERE run_id=%s ORDER BY id", (run_id,))
    evs = q("SELECT * FROM discovery_events WHERE run_id=%s ORDER BY id", (run_id,))
    hits = q("""SELECT h.*, l.name AS lead_name, l.status AS lead_status, l.in_crm AS lead_in_crm, l.created_at AS lead_created_at,
                       l.gz_sync_status AS lead_gz_status, l.gz_customer_code AS lead_gz_code, l.gz_owner_name AS lead_gz_owner
                FROM discovery_hits h LEFT JOIN crm_leads l ON l.id = h.lead_id WHERE h.run_id=%s ORDER BY h.id""", (run_id,))
    groups: dict[str, dict[str, Any]] = {}
    for h in hits:
        key = f"lead:{h['lead_id']}" if h["lead_id"] else (f"dom:{h['verified_domain']}" if h["verified_domain"] else f"hit:{h['id']}")
        g = groups.setdefault(key, {"key": key, "lead_id": h["lead_id"], "name": h["lead_name"] or h["claimed_name"] or h["title"], "domain": h["verified_domain"],
                                    "website": h["verified_url"], "located": h["located_json"], "lead_status": h["lead_status"], "lead_in_crm": h["lead_in_crm"],
                                    "gz_crm": None, "outcome": h["outcome"], "sources": []})
        if h["outcome"] == "new":
            g["outcome"] = "new"
        rj_gz = (h.get("review_json") or {}).get("gz_crm")
        if rj_gz:
            g["gz_crm"] = rj_gz
        elif not g["gz_crm"] and h.get("lead_gz_status") in ("synced", "linked_existing") and h.get("lead_gz_code"):
            g["gz_crm"] = {"code": h["lead_gz_code"], "owner_name": h.get("lead_gz_owner") or "SUKIE", "name": g["name"], "domain": g["domain"]}
        g["sources"].append({k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in h.items()
                             if k not in ("lead_name", "lead_status", "lead_in_crm", "lead_created_at", "lead_gz_status", "lead_gz_code", "lead_gz_owner")})
    lead_ids = [g["lead_id"] for g in groups.values() if g["lead_id"]]
    seen = {}
    if lead_ids:
        for s in q("""SELECT lead_id, MIN(created_at) AS first_seen, MAX(created_at) AS last_seen, COUNT(DISTINCT run_id) AS runs
                      FROM discovery_hits WHERE lead_id = ANY(%s) GROUP BY lead_id""", (lead_ids,)):
            seen[s["lead_id"]] = s
    tz = cfg["market"]["timezone"]
    for g in groups.values():
        s = seen.get(g["lead_id"])
        g["first_seen"] = when_payload(s["first_seen"], tz) if s else None
        g["last_seen"] = when_payload(s["last_seen"], tz) if s else None
        g["run_count"] = int(s["runs"]) if s else 1
    order = {"new": 0, "existing": 1, "pending_review": 2, "unverified": 3, "skipped": 4, "irrelevant": 5}
    return {**brief, "config": cfg, "summary": cfg.get("summary") or summary_lines(cfg), "stats": r["stats_json"] or None,
            "channel_runs": [{**c, "started_at": c["started_at"].isoformat() if c["started_at"] else None,
                              "finished_at": c["finished_at"].isoformat() if c["finished_at"] else None} for c in crs],
            "events": [{**e, "at": when_payload(e["created_at"], tz), "created_at": e["created_at"].isoformat()} for e in evs],
            "companies": sorted(groups.values(), key=lambda g: (order.get(g["outcome"], 9), g["name"] or ""))}


def lead_history(lead_id: int) -> dict[str, Any]:
    rows = q("""SELECT h.id, h.run_id, h.channel, h.method, h.source_kind, h.url, h.title, h.query_sent, h.outcome, h.verify_status, h.link_evidence, h.created_at,
                       r.trigger, r.campaign_id, c.name AS plan_name, r.config_json->'market'->>'timezone' AS tz
                FROM discovery_hits h JOIN lead_discovery_runs r ON r.id = h.run_id LEFT JOIN lead_search_campaigns c ON c.id = r.campaign_id
                WHERE h.lead_id = %s ORDER BY h.created_at, h.id""", (lead_id,))
    legacy = q("""SELECT id, started_at, finished_at FROM lead_discovery_runs WHERE config_json = '{}'::jsonb AND details_json @> %s::jsonb ORDER BY id""",
               (json.dumps([{"lead_id": lead_id}]),))
    tz = (rows[0]["tz"] if rows else None) or "Asia/Shanghai"
    return {
        "lead_id": lead_id,
        "first_seen": when_payload(rows[0]["created_at"], tz) if rows else None,
        "last_seen": when_payload(rows[-1]["created_at"], tz) if rows else None,
        "runs": sorted({r["run_id"] for r in rows} | {r["id"] for r in legacy}),
        "sources": [{**r, "created_at": r["created_at"].isoformat(), "at": when_payload(r["created_at"], r["tz"] or tz)} for r in rows],
        "legacy_runs": [{"run_id": r["id"], "started": when_payload(r["started_at"], tz), "note": "旧版运行：只记录了结果，来源证据为「历史未记录」"} for r in legacy],
    }
