"""Background scheduler for daily lead discovery and >=85 auto-research sweep."""
import asyncio
from datetime import datetime, timezone
from .db import pool
from .events import emit_event
from .lead_discovery import execute_discovery_run, get_auto_research_config
from .lead_research import run_batch_research

_run_lock = asyncio.Lock()
_stop_event = asyncio.Event()


async def sweep_auto_research() -> list[int]:
    enabled, min_score = get_auto_research_config()
    if not enabled:
        return []
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT id FROM crm_leads
                   WHERE research_status = 'pending' AND status <> 'dropped'
                     AND COALESCE(
                           NULLIF(research_json->>'fit_score','')::int,
                           NULLIF(profile_json->'fit_score'->>'v','')::int,
                           CASE WHEN profile_json->'fit_grade'->>'v' = 'A' THEN 88 ELSE 0 END
                         ) >= %s
                   ORDER BY id ASC LIMIT 5""",
                (min_score,),
            )
            ids = [int(r["id"]) for r in cur.fetchall()]
            if ids:
                cur.execute("UPDATE crm_leads SET research_status = 'running', updated_at = NOW() WHERE id = ANY(%s)", (ids,))
        conn.commit()
    if ids:
        asyncio.create_task(run_batch_research(ids))
        await emit_event("lead", "research", "auto", "run", f"命中 ≥{min_score} 分规则：已自动触发 {len(ids)} 家客户深度背调")
    return ids


async def _check_and_run_due_campaigns() -> None:
    if _run_lock.locked():
        return
    async with _run_lock:
        now_utc = datetime.now(timezone.utc)
        today_utc = now_utc.date()
        hour_utc = now_utc.hour
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """SELECT * FROM lead_search_campaigns
                       WHERE enabled = TRUE
                         AND schedule_hour_utc <= %s
                         AND (last_run_at IS NULL OR (last_run_at AT TIME ZONE 'UTC')::date < %s)
                       ORDER BY id ASC LIMIT 1""",
                    (hour_utc, today_utc),
                )
                camp = cur.fetchone()
                if not camp:
                    return
                cur.execute(
                    """INSERT INTO lead_discovery_runs (campaign_id, country, city, keywords, status)
                       VALUES (%s, %s, %s, %s, 'running') RETURNING id""",
                    (camp["id"], camp["country"], camp["city"], camp["keywords"]),
                )
                run_id = cur.fetchone()["id"]
            conn.commit()
        await execute_discovery_run(
            run_id, camp["country"], camp["city"], int(camp["tz_offset"]), camp["keywords"], int(camp["max_results"]), camp["id"]
        )


async def scheduler_loop() -> None:
    _stop_event.clear()
    await asyncio.sleep(15)
    while not _stop_event.is_set():
        try:
            await _check_and_run_due_campaigns()
            await sweep_auto_research()
        except Exception:
            pass
        try:
            await asyncio.wait_for(_stop_event.wait(), timeout=60.0)
        except asyncio.TimeoutError:
            continue


def stop_scheduler() -> None:
    _stop_event.set()
