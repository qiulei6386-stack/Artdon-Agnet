"""Evidence, screening and auto-trigger for enterprise research.

Auto-trigger rule: a task is created automatically only when a lead's screening score reaches the threshold for the
first time (previous best < threshold <= new score). Same lead + same input evidence + same rule version share one
task (idempotency key), so repeated searches that hit the same company never create a second task.
"""
import hashlib
import json
from pathlib import Path
from typing import Any
from .db import pool
from .rs_rules import RULE_VERSION, extract_facts, input_hash, score

DEFAULTS = {"threshold": 85, "max_queries": 12, "concurrency": 2, "task_timeout_s": 300, "fetch_retries": 2,
            "directories": [], "dev_fail_pdf_next": False, "dev_slow_directory": False}


def q(sql: str, args: tuple = (), one: bool = False, many: bool = False) -> Any:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, args)
            out = cur.fetchone() if one else cur.fetchall() if many else None
        conn.commit()
    return out


def migrate(cur: Any) -> None:
    cur.execute((Path(__file__).parent / "rs_schema.sql").read_text(encoding="utf-8"))


def settings() -> dict[str, Any]:
    out = dict(DEFAULTS)
    for r in q("SELECT key, value FROM research_settings", many=True):
        out[r["key"]] = r["value"]
    return out


def set_setting(key: str, value: Any) -> None:
    q("""INSERT INTO research_settings (key, value) VALUES (%s, %s::jsonb)
         ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value, updated_at=NOW()""", (key, json.dumps(value)))


def _norm(text: str) -> str:
    return " ".join((text or "").lower().split())


def save_evidence(lead_id: int, url: str, title: str, body: str, source_type: str, origin: str, *, run_id: int | None = None,
                  hit_id: int | None = None, task_id: int | None = None, published_at: str = "", sample: str = "") -> int | None:
    """One row per (lead, url, content). The independent key ignores the URL so a reposted announcement counts once."""
    body = (body or "")[:6000]
    chash = hashlib.sha1(_norm(title + " " + body).encode()).hexdigest()[:20]
    ikey = hashlib.sha1(_norm(body)[:600].encode()).hexdigest()[:16] if len(_norm(body)) > 80 else chash
    row = q("""INSERT INTO research_evidence (lead_id, task_id, run_id, hit_id, origin, source_type, url, title, excerpt, body, content_hash,
                                              independent_key, published_at, sample)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (lead_id, url, content_hash) DO NOTHING RETURNING id""",
            (lead_id, task_id, run_id, hit_id, origin, source_type, url[:600], (title or "")[:300], body[:400], body, chash, ikey, published_at, sample), one=True)
    if row:
        return int(row["id"])
    found = q("SELECT id FROM research_evidence WHERE lead_id=%s AND url=%s AND content_hash=%s", (lead_id, url[:600], chash), one=True)
    return int(found["id"]) if found else None


def lead_evidence(lead_id: int) -> list[dict[str, Any]]:
    rows = q("SELECT * FROM research_evidence WHERE lead_id=%s ORDER BY id", (lead_id,), many=True)
    located = q("""SELECT located_json FROM discovery_hits WHERE lead_id=%s AND located_json <> '{}'::jsonb ORDER BY id DESC LIMIT 1""", (lead_id,), one=True)
    loc = located["located_json"] if located else {}
    for r in rows:  # 官网核验得到的所在地证据挂在官网页面上
        r["located"] = loc if r["source_type"] in ("company_site", "site_page") else {}
    return rows


def target_of(lead_id: int) -> tuple[str, str, list[str]]:
    """Target market of the search that found the lead (not where the company is)."""
    r = q("""SELECT r.config_json FROM discovery_hits h JOIN lead_discovery_runs r ON r.id=h.run_id
             WHERE h.lead_id=%s AND r.config_json ? 'market' ORDER BY h.id LIMIT 1""", (lead_id,), one=True)
    if r:
        m = r["config_json"]["market"]
        return m.get("country", ""), m.get("city", ""), r["config_json"].get("customer_types") or []
    lead = q("SELECT country, city FROM crm_leads WHERE id=%s", (lead_id,), one=True) or {}
    return lead.get("country", ""), lead.get("city", ""), []


async def screen(lead_id: int, trigger: str = "discovery", actor: str = "system", run_id: int | None = None) -> dict[str, Any]:
    """Compute the screening score from stored evidence only (no external queries) and maybe auto-start research."""
    from .rs_engine import create_task, task_event
    ev = lead_evidence(lead_id)
    country, city, types = target_of(lead_id)
    facts = extract_facts(ev)
    total, items = score(facts, country, city, types)
    ihash = input_hash(ev)
    st = settings()
    thr = int(st["threshold"])
    prev = q("SELECT MAX(score) AS m FROM lead_screenings WHERE lead_id=%s AND rule_version=%s", (lead_id, RULE_VERSION), one=True)
    prev_best = prev["m"] if prev and prev["m"] is not None else -1
    crossed = total >= thr and prev_best < thr
    row = q("""INSERT INTO lead_screenings (lead_id, run_id, score, breakdown_json, facts_json, rule_version, input_hash, trigger, actor, crossed_threshold)
               VALUES (%s,%s,%s,%s::jsonb,%s::jsonb,%s,%s,%s,%s,%s) RETURNING *""",
            (lead_id, run_id, total, json.dumps(items, ensure_ascii=False), json.dumps(facts, ensure_ascii=False, default=str),
             RULE_VERSION, ihash, trigger, actor, crossed), one=True)
    await task_event(None, lead_id, "screened", f"初筛匹配分 {total}（规则 {RULE_VERSION}，阈值 {thr}）" + ("，首次达到阈值" if crossed else ""),
                     actor=actor, evidence_ids=sorted({e for i in items for e in i["evidence_ids"]}), payload={"screening_id": row["id"], "score": total})
    task_id = None
    if crossed:
        task_id = await create_task(lead_id, "auto_threshold", f"初筛匹配分 {total} 首次达到阈值 {thr}（此前最高 {max(prev_best, 0) if prev_best >= 0 else '无'}）",
                                    actor="system", screening=row)
    return {"screening": row, "task_id": task_id, "crossed": crossed}


def latest_screening(lead_id: int) -> dict[str, Any] | None:
    return q("SELECT * FROM lead_screenings WHERE lead_id=%s ORDER BY id DESC LIMIT 1", (lead_id,), one=True)
