"""REST API routes for Multi-Agent Orchestrator, Prompt Versioning & Unified Model Router."""
from __future__ import annotations

from typing import Any
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from .auth import require_any_perm, require_perm, require_user
from .db import pool
from .model_router import invoke_model, resolve_route, router_stats
from .orch_engine import PRESET_FLOWS, approve_node, cancel_task, create_task, pause_task, retry_from_node
from .orch_store import (
    get_task_detail, list_agents, list_policies, list_prompt_versions, list_tasks, update_policy, upsert_agent,
)

router = APIRouter(prefix="/api/v1/orch", tags=["orchestrator"])


class AgentPayload(BaseModel):
    agent_key: str = ""
    name: str = ""
    role_desc: str = ""
    enabled: bool = True
    modality: str = "text"
    complexity: str = "medium"
    primary_provider: str = ""
    primary_model: str = ""
    fallback_provider: str = ""
    fallback_model: str = ""
    system_prompt: str = ""
    prompt_note: str = ""
    api_scopes_json: list[str] = []
    require_human_approval: bool = False
    timeout_s: int = 45
    max_retries: int = 1
    max_tokens: int = 2048
    daily_budget_usd: float = 5.0
    priority: int = 50
    trigger_modes_json: list[str] = ["manual", "api"]


class PolicyPayload(BaseModel):
    input_usd_per_1m: float = 0.0
    output_usd_per_1m: float = 0.0
    max_concurrency: int = 4
    daily_budget_usd: float = 15.0
    monthly_budget_usd: float = 250.0
    enabled: bool = True


class ModelTestPayload(BaseModel):
    agent_key: str = "orchestrator"
    prompt: str = "请回复 OK 并简述当前模型可用状态。"
    complexity: str = ""
    modality: str = ""


class TaskCreatePayload(BaseModel):
    title: str = ""
    input_text: str
    flow_key: str = "requirement_demo"
    trigger_type: str = "manual"
    customer_name: str = ""
    start: bool = True


class ApprovePayload(BaseModel):
    context_patch: dict[str, Any] | None = None


def _actor(user: dict) -> str:
    return str(user.get("sub") or "admin")


def _providers_catalog() -> list[dict[str, Any]]:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT provider, display_name, base_url, default_model, models_json, last_status,
                      (api_key <> '' AND base_url <> '') AS configured
               FROM llm_providers ORDER BY provider"""
        )
        return cur.fetchall() or []


@router.get("/overview")
async def orch_overview(user: dict = Depends(require_any_perm("view_orchestrator", "agent_orch_run", "agent_orch_approve", "agent_orch_config"))):
    agents = list_agents()
    for a in agents:
        a["resolved_route"] = resolve_route(a["agent_key"])
    return {
        "agents": agents,
        "policies": list_policies(),
        "providers": _providers_catalog(),
        "flows": PRESET_FLOWS,
        "stats": await router_stats(),
    }


@router.get("/agents")
def api_list_agents(user: dict = Depends(require_any_perm("view_orchestrator", "agent_orch_run", "agent_orch_approve", "agent_orch_config"))):
    agents = list_agents()
    for a in agents:
        a["resolved_route"] = resolve_route(a["agent_key"])
    return {"agents": agents}


@router.post("/agents")
def api_create_agent(req: AgentPayload, user: dict = Depends(require_any_perm("agent_orch_config", "can_manage_llm"))):
    try:
        return {"agent": upsert_agent(req.agent_key, req.model_dump(), _actor(user), create=True)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.put("/agents/{agent_key}")
def api_update_agent(agent_key: str, req: AgentPayload, user: dict = Depends(require_any_perm("agent_orch_config", "can_manage_llm"))):
    try:
        data = req.model_dump()
        data["agent_key"] = agent_key
        return {"agent": upsert_agent(agent_key, data, _actor(user), create=False)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/agents/{agent_key}/prompts")
def api_prompt_versions(agent_key: str, user: dict = Depends(require_any_perm("view_orchestrator", "agent_orch_run", "agent_orch_approve", "agent_orch_config"))):
    return {"versions": list_prompt_versions(agent_key)}


@router.get("/policies")
def api_list_policies(user: dict = Depends(require_any_perm("view_orchestrator", "agent_orch_run", "agent_orch_approve", "agent_orch_config"))):
    return {"policies": list_policies()}


@router.put("/policies/{policy_key}")
def api_update_policy(policy_key: str, req: PolicyPayload, user: dict = Depends(require_any_perm("agent_orch_config", "can_manage_llm"))):
    try:
        return {"policy": update_policy(policy_key, req.model_dump())}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/model-test")
async def api_model_test(req: ModelTestPayload, user: dict = Depends(require_any_perm("agent_orch_config", "can_manage_llm"))):
    res = await invoke_model(
        req.agent_key, "你是 Artdon AI 工作流模型路由连通性检测助手。", req.prompt,
        complexity=req.complexity, modality=req.modality or "text", max_tokens=200,
    )
    return res


@router.get("/tasks")
def api_list_tasks(status: str = "", trigger: str = "", q: str = "", limit: int = 40, user: dict = Depends(require_any_perm("view_orchestrator", "agent_orch_run", "agent_orch_approve", "agent_orch_config"))):
    return {"tasks": list_tasks(status=status, trigger=trigger, q_txt=q, limit=limit)}


@router.get("/tasks/{task_id}")
def api_get_task(task_id: int, user: dict = Depends(require_any_perm("view_orchestrator", "agent_orch_run", "agent_orch_approve", "agent_orch_config"))):
    detail = get_task_detail(task_id)
    if not detail:
        raise HTTPException(status_code=404, detail="任务不存在")
    return detail


@router.post("/tasks")
async def api_create_task(req: TaskCreatePayload, user: dict = Depends(require_perm("agent_orch_run"))):
    if not req.input_text.strip():
        raise HTTPException(status_code=400, detail="请输入任务内容")
    return create_task(
        req.title, req.input_text, flow_key=req.flow_key,
        trigger_type=req.trigger_type, customer_name=req.customer_name,
        actor=_actor(user), start=req.start,
    )


@router.post("/tasks/{task_id}/pause")
def api_pause_task(task_id: int, user: dict = Depends(require_perm("agent_orch_run"))):
    return pause_task(task_id, _actor(user))


@router.post("/tasks/{task_id}/cancel")
def api_cancel_task(task_id: int, user: dict = Depends(require_perm("agent_orch_run"))):
    return cancel_task(task_id, _actor(user))


@router.post("/tasks/{task_id}/nodes/{step_no}/approve")
async def api_approve_node(task_id: int, step_no: int, req: ApprovePayload | None = None, user: dict = Depends(require_perm("agent_orch_approve"))):
    try:
        return await approve_node(task_id, step_no, _actor(user), req.context_patch if req else None)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/tasks/{task_id}/nodes/{step_no}/retry")
async def api_retry_node(task_id: int, step_no: int, user: dict = Depends(require_perm("agent_orch_run"))):
    try:
        return await retry_from_node(task_id, step_no, _actor(user))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
