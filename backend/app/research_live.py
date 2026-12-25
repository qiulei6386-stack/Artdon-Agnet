"""In-memory live stage registry and stale-running recovery for Step 2 Deep Lead Research."""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any

from .db import pool
from .events import emit_event

TOTAL_STEPS = 6
_ACTIVE: dict[int, dict[str, Any]] = {}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def start_live(lead_id: int, name: str) -> dict[str, Any]:
    now = _now_iso()
    item = {
        "lead_id": int(lead_id),
        "name": str(name or f"客户 #{lead_id}"),
        "step": 1,
        "total_steps": TOTAL_STEPS,
        "stage_short": "准备启动",
        "stage": "正在准备抓取官网与全网情报…",
        "pct": 6,
        "started_at": now,
        "updated_at": now,
        "_t0": time.monotonic(),
    }
    _ACTIVE[int(lead_id)] = item
    return {k: v for k, v in item.items() if k != "_t0"}


async def report_stage(lead_id: int, step: int, stage_short: str, detail: str, pct: int) -> dict[str, Any]:
    lid = int(lead_id)
    now = _now_iso()
    cur = _ACTIVE.get(lid)
    if not cur:
        cur = start_live(lid, f"客户 #{lid}")
    cur.update({
        "step": max(1, min(TOTAL_STEPS, int(step))),
        "total_steps": TOTAL_STEPS,
        "stage_short": str(stage_short or "背调中")[:16],
        "stage": str(detail or stage_short)[:120],
        "pct": max(1, min(99, int(pct))),
        "updated_at": now,
    })
    payload = {k: v for k, v in cur.items() if k != "_t0"}
    await emit_event("lead", "research", lid, "run", f"{cur['name']} · {cur['stage']}", payload=payload)
    return payload


def finish_live(lead_id: int) -> None:
    _ACTIVE.pop(int(lead_id), None)


def list_live() -> dict[str, dict[str, Any]]:
    now_mono = time.monotonic()
    out: dict[str, dict[str, Any]] = {}
    for lid, item in list(_ACTIVE.items()):
        clean = {k: v for k, v in item.items() if k != "_t0"}
        clean["elapsed_sec"] = max(0, int(now_mono - float(item.get("_t0", now_mono))))
        out[str(lid)] = clean
    return out


async def recover_stale_lead_research(on_startup: bool = False, max_minutes: int = 12) -> list[int]:
    """Reset crm_leads stuck in research_status='running' when no active in-memory coroutine owns them."""
    active_ids = list(_ACTIVE.keys())
    reason = "服务重启导致上次背调中断，请点击重试" if on_startup else "背调超时中断，请点击重试"
    rows: list[dict[str, Any]] = []
    with pool.connection() as conn:
        with conn.cursor() as cur:
            if on_startup:
                if active_ids:
                    cur.execute(
                        """UPDATE crm_leads
                           SET research_status = 'failed',
                               research_json = COALESCE(research_json, '{}'::jsonb) || %s::jsonb,
                               updated_at = NOW()
                           WHERE research_status = 'running' AND NOT (id = ANY(%s))
                           RETURNING id, name""",
                        (json.dumps({"error": reason}, ensure_ascii=False), active_ids),
                    )
                else:
                    cur.execute(
                        """UPDATE crm_leads
                           SET research_status = 'failed',
                               research_json = COALESCE(research_json, '{}'::jsonb) || %s::jsonb,
                               updated_at = NOW()
                           WHERE research_status = 'running'
                           RETURNING id, name""",
                        (json.dumps({"error": reason}, ensure_ascii=False),),
                    )
            else:
                if active_ids:
                    cur.execute(
                        """UPDATE crm_leads
                           SET research_status = 'failed',
                               research_json = COALESCE(research_json, '{}'::jsonb) || %s::jsonb,
                               updated_at = NOW()
                           WHERE research_status = 'running'
                             AND NOT (id = ANY(%s))
                             AND updated_at < NOW() - make_interval(mins => %s)
                           RETURNING id, name""",
                        (json.dumps({"error": reason}, ensure_ascii=False), active_ids, int(max_minutes)),
                    )
                else:
                    cur.execute(
                        """UPDATE crm_leads
                           SET research_status = 'failed',
                               research_json = COALESCE(research_json, '{}'::jsonb) || %s::jsonb,
                               updated_at = NOW()
                           WHERE research_status = 'running'
                             AND updated_at < NOW() - make_interval(mins => %s)
                           RETURNING id, name""",
                        (json.dumps({"error": reason}, ensure_ascii=False), int(max_minutes)),
                    )
            rows = cur.fetchall() or []
        conn.commit()
    ids: list[int] = []
    for r in rows:
        lid = int(r["id"])
        ids.append(lid)
        await emit_event("lead", "research", lid, "fail", f"{r['name']} · {reason}", payload={"lead_id": lid, "name": r["name"], "error": reason})
    return ids
