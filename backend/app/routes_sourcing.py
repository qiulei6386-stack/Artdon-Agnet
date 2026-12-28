"""REST API routes for Stage 3 candidate matching, comparison, manual edits & Product Data Card handoff."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .auth import require_perm, require_user, require_any_perm
from .orch_engine import approve_node, retry_from_node
from .orch_store import get_task_detail
from .sourcing_matcher import score_candidate_deterministic
from .sourcing_store import (
    add_manual_candidate,
    delete_candidate,
    get_candidate,
    list_task_candidates,
    update_candidate,
)

router = APIRouter(prefix="/api/v1/sourcing", tags=["sourcing"])


class CandidatePatch(BaseModel):
    selected: bool | None = None
    supplier_name: str | None = None
    supplier_model: str | None = None
    product_name: str | None = None
    specs_json: dict[str, Any] | None = None
    purchase_price: float | None = None
    price_currency: str | None = None
    tax_note: str | None = None
    moq: int | None = None
    lead_time_days: str | None = None
    price_valid_until: str | None = None
    recommendation_reason: str | None = None


class ManualCandidateReq(BaseModel):
    supplier_code: str = "MANUAL"
    supplier_name: str = "人工补充供应商"
    supplier_model: str
    product_name: str = ""
    specs_json: dict[str, Any] = Field(default_factory=dict)
    purchase_price: float | None = None
    price_currency: str = "CNY"
    tax_note: str = ""
    moq: int | None = None
    lead_time_days: str = ""
    recommendation_reason: str = "人工补充候选"


@router.get("/tasks/{task_id}/candidates")
def get_task_candidates(task_id: int, _user: dict = Depends(require_any_perm("view_sourcing", "agent_sourcing_search", "agent_sourcing_select", "view_quotation"))):
    det = get_task_detail(task_id)
    if not det:
        raise HTTPException(status_code=404, detail="任务不存在")
    cands = list_task_candidates(task_id)
    ctx = det.get("context_json") or {}
    return {
        "task": {
            "id": det["id"],
            "task_uid": det["task_uid"],
            "title": det["title"],
            "status": det["status"],
            "current_step_no": det["current_step_no"],
            "customer_name": det.get("customer_name") or "",
        },
        "nodes": det.get("nodes") or [],
        "requirements": ctx.get("requirements") or ctx.get("requirement") or {},
        "crm_candidates": ctx.get("gz_crm_candidates") or [],
        "candidates": cands,
        "selected_count": sum(1 for c in cands if c.get("selected")),
        "data_cards": ctx.get("product_data_cards") or [],
    }


@router.patch("/candidates/{cand_id}")
def patch_candidate(cand_id: int, body: CandidatePatch, _user: dict = Depends(require_perm("agent_sourcing_select"))):
    cur = get_candidate(cand_id)
    if not cur:
        raise HTTPException(status_code=404, detail="候选产品不存在")
    patch = body.model_dump(exclude_none=True)
    if "specs_json" in patch or "purchase_price" in patch or "price_valid_until" in patch:
        det = get_task_detail(cur["task_id"]) or {}
        req = (det.get("context_json") or {}).get("requirements") or {}
        items = req.get("items") if isinstance(req.get("items"), list) else []
        req_item = items[0] if items else {}
        merged = {**cur, **patch}
        scored = score_candidate_deterministic(
            req_item,
            {**merged, "specs_json": patch.get("specs_json", cur["specs_json"]), "differences_json": []},
            {"supplier_code": merged["supplier_code"], "quote_valid_until": merged.get("price_valid_until") or ""},
        )
        patch.update({
            "match_tier": cur["match_tier"] if cur["match_tier"] == "manual" else scored["match_tier"],
            "match_score": scored["match_score"],
            "hard_checks_json": scored["hard_checks_json"],
            "differences_json": scored["differences_json"],
            "price_valid_status": scored["price_valid_status"],
        })
    return update_candidate(cand_id, patch)


@router.post("/tasks/{task_id}/candidates")
def create_manual_candidate(task_id: int, body: ManualCandidateReq, _user: dict = Depends(require_perm("agent_sourcing_select"))):
    det = get_task_detail(task_id)
    if not det:
        raise HTTPException(status_code=404, detail="任务不存在")
    req = (det.get("context_json") or {}).get("requirements") or {}
    items = req.get("items") if isinstance(req.get("items"), list) else []
    req_item = items[0] if items else {}
    data = body.model_dump()
    scored = score_candidate_deterministic(
        req_item,
        {**data, "match_tier": "manual", "differences_json": []},
        {"supplier_code": data["supplier_code"]},
    )
    data["hard_checks_json"] = scored["hard_checks_json"]
    data["differences_json"] = scored["differences_json"]
    data["match_score"] = scored["match_score"]
    return add_manual_candidate(task_id, data)


@router.delete("/candidates/{cand_id}")
def remove_candidate(cand_id: int, _user: dict = Depends(require_perm("agent_sourcing_select"))):
    if not delete_candidate(cand_id):
        raise HTTPException(status_code=404, detail="候选产品不存在")
    return {"ok": True}


@router.post("/tasks/{task_id}/confirm-selection")
async def confirm_selection(task_id: int, user: dict = Depends(require_perm("agent_sourcing_select"))):
    det = get_task_detail(task_id)
    if not det:
        raise HTTPException(status_code=404, detail="任务不存在")
    cands = list_task_candidates(task_id)
    selected = [c for c in cands if c.get("selected")]
    if not selected:
        raise HTTPException(status_code=422, detail="请至少勾选一款候选产品再确认")

    nodes = det.get("nodes") or []
    match_node = next((n for n in nodes if n["agent_key"] == "product_matching"), None)
    data_node = next((n for n in nodes if n["agent_key"] == "product_data"), None)
    patch = {"selected_candidate_ids": [c["id"] for c in selected]}

    if match_node and match_node["status"] == "waiting_approval":
        return await approve_node(task_id, int(match_node["step_no"]), user["sub"], context_patch=patch)
    if data_node:
        return await retry_from_node(task_id, int(data_node["step_no"]), user["sub"])
    raise HTTPException(status_code=409, detail="当前工作流未包含选型确认或资料整理节点")
