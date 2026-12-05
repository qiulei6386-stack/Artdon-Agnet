"""Background daily scheduler for Southeast Asia lead discovery campaigns."""
import asyncio
from datetime import datetime, timezone
from .db import pool
from .lead_discovery import execute_discovery_run

_run_lock = asyncio.Lock()
_stop_event = asyncio.Event()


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
    await asyncio.sleep(20)
    while not _stop_event.is_set():
        try:
            await _check_and_run_due_campaigns()
        except Exception:
            pass
        try:
            await asyncio.wait_for(_stop_event.wait(), timeout=900.0)
        except asyncio.TimeoutError:
            continue


def stop_scheduler() -> None:
    _stop_event.set()
