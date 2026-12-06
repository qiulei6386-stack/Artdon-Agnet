"""Background scheduler for lead-search plans.

Each tick claims every due plan with a compare-and-set on next_run_at and an idempotency key
`plan:<id>:<scheduled UTC>`, so several plans due at the same moment each get exactly one run, and a restart or a
second worker cannot create the same run twice. Missed runs follow the policy in disc_schedule.
"""
import asyncio
import json
from datetime import datetime, timezone
from .db import pool
from .disc_config import normalize
from .disc_engine import create_run, event, recover_after_restart, watchdog
from .disc_schedule import due_decision, next_run, when_payload

TICK_SECONDS = 30
_stop_event = asyncio.Event()


async def check_due_plans(now: datetime | None = None) -> list[int]:
    now = now or datetime.now(timezone.utc)
    started: list[int] = []
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT * FROM lead_search_campaigns WHERE enabled AND NOT archived AND next_run_at IS NOT NULL AND next_run_at <= %s
                           ORDER BY next_run_at, id""", (now,))
            due = cur.fetchall()
    for plan in due:
        due_at = plan["next_run_at"]
        nxt = next_run(plan["rule_json"], max(now, due_at))
        with pool.connection() as conn:
            with conn.cursor() as cur:
                # 抢占：只有 next_run_at 仍是这一刻的那个事务能继续
                cur.execute("UPDATE lead_search_campaigns SET next_run_at=%s, enabled=%s WHERE id=%s AND next_run_at=%s RETURNING id",
                            (nxt, plan["enabled"] and nxt is not None, plan["id"], due_at))
                claimed = cur.fetchone()
            conn.commit()
        if not claimed:
            continue
        decision = due_decision(due_at, now)
        key = f"plan:{plan['id']}:{due_at.astimezone(timezone.utc).isoformat()}"
        try:
            cfg = normalize(plan["config_json"])
        except ValueError as exc:
            cfg = None
            err = str(exc)
        if decision == "missed" or cfg is None:
            with pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("""INSERT INTO lead_discovery_runs (campaign_id, country, city, keywords, status, trigger, config_json, scheduled_for, idem_key,
                                                                     note, error, started_at, finished_at)
                                   VALUES (%s,%s,%s,%s,%s,'schedule',%s::jsonb,%s,%s,%s,%s,NOW(),NOW()) ON CONFLICT (idem_key) WHERE idem_key IS NOT NULL DO NOTHING RETURNING id""",
                                (plan["id"], plan["country"], plan["city"], plan["keywords"], "missed" if cfg else "failed",
                                 json.dumps(cfg or {}, ensure_ascii=False), due_at, key,
                                 "错过执行：服务当时未运行或超过 6 小时，按规则不补跑" if cfg else "", "" if cfg else f"计划配置无效：{err}"))
                    row = cur.fetchone()
                conn.commit()
            if row and cfg:
                await event(int(row["id"]), "missed", f"错过执行（预计 {when_payload(due_at, plan['rule_json']['timezone'])['local']} 当地时间），超过 6 小时不补跑，下次按计划执行")
            continue
        late = (now - due_at).total_seconds()
        note = f"补跑：比计划晚 {int(late // 60)} 分钟" if late > 120 else ""
        cfg["schedule"] = plan["rule_json"]  # 冻结时记下当时的执行规则，时间线按计划时区显示计划时间
        run_id, created = await create_run(cfg, "schedule", plan["id"], scheduled_for=due_at, idem_key=key, note=note)
        if created:
            started.append(run_id)
    return started


async def scheduler_loop() -> None:
    _stop_event.clear()
    try:
        await recover_after_restart()
        from .rs_engine import recover_after_restart as rs_recover
        await rs_recover()
        from .ga_engine import recover_after_restart as ga_recover
        await ga_recover()
    except Exception:
        pass
    while not _stop_event.is_set():
        try:
            await check_due_plans()
            await watchdog()
            from .rs_engine import watchdog as rs_watchdog
            await rs_watchdog()
        except Exception:
            pass
        try:
            await asyncio.wait_for(_stop_event.wait(), timeout=TICK_SECONDS)
        except asyncio.TimeoutError:
            continue


def stop_scheduler() -> None:
    _stop_event.set()
