"""Stage 9 API routes: Live Agent Monitor, Cost/Performance Telemetry, SSE Stream, Task Center & Prompt Rollback."""
from __future__ import annotations

import asyncio
import json
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
import redis.asyncio as aioredis

from .auth import decode_jwt, require_any_perm, require_perm, require_user
from .config import settings
from .model_router import redis_health
from .orch_engine import resume_task
from .orch_store import rollback_agent_prompt
from .wf_telemetry import (
    get_cost_and_performance_report,
    get_live_monitor_snapshot,
    get_task_buckets,
    list_recent_model_calls,
    list_tasks_filtered,
)

router = APIRouter(prefix="/api/v1/orch", tags=["orchestrator-viz"])


def _actor(user: dict) -> str:
    return str(user.get("sub") or "admin")


@router.get("/monitor")
async def api_orch_monitor(user: dict = Depends(require_any_perm("view_orchestrator", "agent_orch_run", "agent_orch_approve", "agent_orch_config"))):
    snap = get_live_monitor_snapshot(_actor(user))
    snap["redis"] = await redis_health()
    return snap


@router.get("/telemetry")
async def api_orch_telemetry(days: int = Query(default=14, ge=3, le=30), user: dict = Depends(require_any_perm("view_orchestrator", "agent_orch_run", "agent_orch_approve", "agent_orch_config"))):
    rep = get_cost_and_performance_report(days=days)
    rep["redis"] = await redis_health()
    return rep


@router.get("/calls")
def api_orch_calls(
    agent_key: str = "", provider: str = "", ok: str = "", limit: int = Query(default=60, ge=1, le=150),
    user: dict = Depends(require_any_perm("view_orchestrator", "agent_orch_run", "agent_orch_approve", "agent_orch_config")),
):
    return {"calls": list_recent_model_calls(agent_key=agent_key, provider=provider, ok_filter=ok, limit=limit)}


@router.get("/tasks-center")
def api_orch_tasks_center(
    bucket: str = "all", customer: str = "", agent_key: str = "", trigger: str = "",
    date_from: str = "", date_to: str = "", q: str = "", limit: int = Query(default=50, ge=1, le=100),
    user: dict = Depends(require_any_perm("view_orchestrator", "agent_orch_run", "agent_orch_approve", "agent_orch_config")),
):
    act = _actor(user)
    return {
        "tasks": list_tasks_filtered(
            bucket=bucket, actor=act, customer=customer, agent_key=agent_key,
            trigger=trigger, date_from=date_from, date_to=date_to, q_txt=q, limit=limit,
        ),
        "buckets": get_task_buckets(act),
    }


@router.post("/tasks/{task_id}/resume")
async def api_orch_resume_task(task_id: int, user: dict = Depends(require_perm("agent_orch_run"))):
    try:
        return await resume_task(task_id, _actor(user))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/agents/{agent_key}/prompts/{version}/rollback")
def api_orch_rollback_prompt(agent_key: str, version: int, user: dict = Depends(require_any_perm("agent_orch_config", "can_manage_llm"))):
    try:
        return {"agent": rollback_agent_prompt(agent_key, version, _actor(user))}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/stream")
async def api_orch_stream(request: Request, token: str = Query(default="")):
    auth_h = request.headers.get("authorization", "")
    raw_tok = auth_h[7:].strip() if auth_h.lower().startswith("bearer ") else token.strip()
    if not raw_tok:
        raise HTTPException(status_code=401, detail="缺少认证凭据")
    decode_jwt(raw_tok)

    async def event_gen():
        r = aioredis.from_url(settings.redis_url, decode_responses=True)
        ps = r.pubsub()
        await ps.subscribe("wf:orch:events")
        try:
            yield 'event: ready\ndata: {"ok":true}\n\n'
            last_ping = asyncio.get_running_loop().time()
            while True:
                if await request.is_disconnected():
                    break
                msg = await ps.get_message(ignore_subscribe_messages=True, timeout=1.0)
                if msg and msg.get("data"):
                    payload = str(msg["data"])
                    try:
                        json.loads(payload)
                    except Exception:
                        payload = json.dumps({"raw": payload}, ensure_ascii=False)
                    yield f"event: orch\ndata: {payload}\n\n"
                    last_ping = asyncio.get_running_loop().time()
                now = asyncio.get_running_loop().time()
                if now - last_ping >= 15.0:
                    yield ": heartbeat\n\n"
                    last_ping = now
        finally:
            try:
                await ps.unsubscribe("wf:orch:events")
                await ps.close()
                await r.aclose()
            except Exception:
                pass

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
    )
