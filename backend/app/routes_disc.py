"""API for the lead-search agent: plans, presets, channels, runs, timeline, results, hit actions, imports and history.

Old endpoints keep their paths and fields (/discovery/campaigns, /discovery/run, /discovery/runs, /discovery/runs/{id}).
"""
import json
from datetime import datetime, timezone
from typing import Any
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from .auth import require_perm, require_user, require_any_perm
from .country_scope import assert_country_allowed, filter_by_country
from .disc_channels import METHODS, availability
from .disc_channels_extra import hunter_quota
from .disc_config import CUSTOMER_TYPES, LANGS, SEA_MARKETS, WEB_SOURCES, merge, normalize, summary_lines
from .disc_samples import SAMPLES, samples_enabled
from .disc_schedule import WEEKDAYS_ZH, describe, next_run, validate_rule, when_payload
from .disc_store import plan_view, q, save_plan
from .gz_crm_index import gz_crm_index_stats
from .routes_disc_runs import router as disc_runs_router

router = APIRouter(prefix="/api/v1", tags=["lead-search-agent"])


class PlanReq(BaseModel):
    name: str
    config: dict[str, Any]
    rule: dict[str, Any]
    enabled: bool = True


class PlanPatch(BaseModel):
    enabled: bool | None = None
    keywords: str | None = None
    min_new: int | None = None
    target_new: int | None = None
    max_rounds: int | None = None
    channels: dict[str, Any] | None = None


class PresetReq(BaseModel):
    name: str
    config: dict[str, Any]


def _cfg(raw: dict[str, Any]) -> dict[str, Any]:
    try:
        cfg = normalize(raw)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if cfg.get("sample") and (not samples_enabled() or cfg["sample"] not in SAMPLES):
        raise HTTPException(status_code=400, detail="本地测试样例只在开发环境开放（DISCOVERY_ALLOW_SAMPLES=1）")
    return cfg


def _plan_row(plan_id: int) -> dict[str, Any]:
    row = q("SELECT * FROM lead_search_campaigns WHERE id=%s", (plan_id,), one=True)
    if not row:
        raise HTTPException(status_code=404, detail="计划不存在")
    return row


@router.get("/discovery/meta")
def meta(user: dict = Depends(require_any_perm("view_discovery", "can_run_discovery", "agent_discovery_plan"))):
    return {"customer_types": {k: v[0] for k, v in CUSTOMER_TYPES.items()}, "web_sources": WEB_SOURCES, "langs": LANGS,
            "methods": METHODS, "weekdays": WEEKDAYS_ZH, "samples": SAMPLES if samples_enabled() else {},
            "gz_crm_index": gz_crm_index_stats(),
            "markets": [{"label": m[0], "country": m[1], "city": m[2], "timezone": m[3]} for m in SEA_MARKETS]}


@router.get("/discovery/channels")
def channels(user: dict = Depends(require_any_perm("view_discovery", "can_run_discovery", "agent_discovery_plan"))):
    avail = availability()
    out = []
    for key, m in METHODS.items():
        ch, method = key.split(":")
        last = q("""SELECT c.run_id, c.status, c.error, c.hit_count, c.finished_at, COALESCE(r.config_json->>'sample', '') AS sample
                    FROM discovery_channel_runs c JOIN lead_discovery_runs r ON r.id = c.run_id
                    WHERE c.channel=%s AND c.method=%s AND c.finished_at IS NOT NULL ORDER BY (COALESCE(r.config_json->>'sample', '') = '') DESC, c.id DESC LIMIT 1""", (ch, method), one=True)
        item = {"key": key, **m, **avail.get(key, {}), "last": {**last, "finished_at": last["finished_at"].isoformat()} if last else None}
        if key == "hunter:domain_search" and item.get("state") == "ok":
            item["quota"] = hunter_quota()
        out.append(item)
    return out


@router.put("/discovery/channels/{channel}/credential")
def set_channel_key(channel: str, body: dict[str, str], user: dict = Depends(require_perm("agent_discovery_channel"))):
    if channel not in ("youtube", "google_maps", "apollo", "hunter"):
        raise HTTPException(status_code=400, detail="不支持配置凭据的渠道")
    key = (body.get("api_key") or "").strip()
    q("""INSERT INTO discovery_credentials (channel, api_key) VALUES (%s, %s)
         ON CONFLICT (channel) DO UPDATE SET api_key=EXCLUDED.api_key, updated_at=NOW() RETURNING channel""", (channel, key), one=True)
    return {"ok": True, "channel": channel, "configured": bool(key)}


@router.get("/discovery/presets")
def list_presets(user: dict = Depends(require_any_perm("view_discovery", "can_run_discovery", "agent_discovery_plan"))):
    return [{"id": r["id"], "name": r["name"], "config": r["config_json"]} for r in q("SELECT * FROM discovery_presets ORDER BY id")]


@router.post("/discovery/presets")
def create_preset(req: PresetReq, user: dict = Depends(require_perm("agent_discovery_plan"))):
    cfg = _cfg(req.config)
    r = q("INSERT INTO discovery_presets (name, config_json) VALUES (%s, %s::jsonb) RETURNING *", (req.name.strip() or "未命名市场", json.dumps(cfg, ensure_ascii=False)), one=True)
    return {"id": r["id"], "name": r["name"], "config": r["config_json"]}


@router.put("/discovery/presets/{preset_id}")
def update_preset(preset_id: int, req: PresetReq, user: dict = Depends(require_perm("agent_discovery_plan"))):
    cfg = _cfg(req.config)
    r = q("UPDATE discovery_presets SET name=%s, config_json=%s::jsonb, updated_at=NOW() WHERE id=%s RETURNING *", (req.name.strip(), json.dumps(cfg, ensure_ascii=False), preset_id), one=True)
    if not r:
        raise HTTPException(status_code=404, detail="预设不存在")
    return {"id": r["id"], "name": r["name"], "config": r["config_json"]}


@router.delete("/discovery/presets/{preset_id}")
def delete_preset(preset_id: int, user: dict = Depends(require_perm("agent_discovery_plan"))):
    q("DELETE FROM discovery_presets WHERE id=%s RETURNING id", (preset_id,), one=True)
    return {"ok": True}


@router.post("/discovery/preview")
def preview(body: dict[str, Any], user: dict = Depends(require_perm("can_run_discovery"))):
    """Config summary shown before starting; nothing is saved or run."""
    if body.get("preset_id"):
        p = q("SELECT config_json FROM discovery_presets WHERE id=%s", (int(body["preset_id"]),), one=True)
        base = p["config_json"] if p else {}
    else:
        if body.get("plan_id"):
            assert_country_allowed(user, _plan_row(int(body["plan_id"]))["country"])
        base = body.get("config") or (_plan_row(int(body["plan_id"]))["config_json"] if body.get("plan_id") else {})
    cfg = _cfg(merge(base, body.get("overrides")))
    assert_country_allowed(user, (cfg.get("market") or {}).get("country"))
    out: dict[str, Any] = {"config": cfg, "summary": summary_lines(cfg)}
    if body.get("rule"):
        try:
            out["rule"] = validate_rule(body["rule"])
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        out["rule_text"] = describe(out["rule"])
        out["next_run"] = when_payload(next_run(out["rule"], datetime.now(timezone.utc)), out["rule"]["timezone"])
    return out


@router.get("/discovery/campaigns")
def list_plans(user: dict = Depends(require_any_perm("view_discovery", "can_run_discovery", "agent_discovery_plan"))):
    return filter_by_country(user, [plan_view(r) for r in q("SELECT * FROM lead_search_campaigns WHERE NOT archived ORDER BY id")])


@router.post("/discovery/campaigns")
def create_plan(req: PlanReq, user: dict = Depends(require_perm("agent_discovery_plan"))):
    cfg = _cfg(req.config)
    assert_country_allowed(user, (cfg.get("market") or {}).get("country"))
    try:
        return save_plan(None, req.name.strip() or "未命名计划", cfg, req.rule, req.enabled)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.put("/discovery/campaigns/{plan_id}")
def update_plan(plan_id: int, req: PlanReq, user: dict = Depends(require_perm("agent_discovery_plan"))):
    assert_country_allowed(user, _plan_row(plan_id)["country"])
    cfg = _cfg(req.config)
    assert_country_allowed(user, (cfg.get("market") or {}).get("country"))
    try:
        return save_plan(plan_id, req.name.strip() or "未命名计划", cfg, req.rule, req.enabled)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/discovery/campaigns/{plan_id}/copy")
def copy_plan(plan_id: int, user: dict = Depends(require_perm("agent_discovery_plan"))):
    row = _plan_row(plan_id)
    assert_country_allowed(user, row["country"])
    return save_plan(None, f"{row['name']}（副本）", normalize(row["config_json"]), row["rule_json"], False)


@router.patch("/discovery/campaigns/{plan_id}")
def patch_plan(plan_id: int, req: PlanPatch, user: dict = Depends(require_perm("agent_discovery_plan"))):
    """Pause / resume / update quota / keyword patch."""
    row = _plan_row(plan_id)
    assert_country_allowed(user, row["country"])
    cfg = dict(row["config_json"] or {})
    if req.keywords is not None:
        cfg["product_terms"] = req.keywords.strip()
    if req.min_new is not None:
        cfg["min_new"] = req.min_new
    if req.target_new is not None:
        cfg["target_new"] = req.target_new
    if req.max_rounds is not None:
        cfg["max_rounds"] = req.max_rounds
    if req.channels is not None:
        merged = dict(cfg.get("channels") or {})
        for ck, cv in req.channels.items():
            if isinstance(cv, dict):
                merged[ck] = {**(merged.get(ck) if isinstance(merged.get(ck), dict) else {}), **cv}
        cfg["channels"] = merged
    if req.min_new is not None and req.target_new is None and int(cfg["min_new"]) > int(cfg.get("target_new") or 8):
        cfg["target_new"] = cfg["min_new"]
    elif req.target_new is not None and req.min_new is None and cfg.get("min_new") is not None and int(cfg["min_new"]) > int(cfg["target_new"]):
        cfg["min_new"] = cfg["target_new"]
    enabled = row["enabled"] if req.enabled is None else req.enabled
    try:
        return save_plan(plan_id, row["name"], normalize(cfg), row["rule_json"], enabled)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/discovery/campaigns/{plan_id}")
def archive_plan(plan_id: int, user: dict = Depends(require_perm("agent_discovery_plan"))):
    """Plans are archived, not deleted, so their runs keep pointing at a plan name."""
    assert_country_allowed(user, _plan_row(plan_id)["country"])
    q("UPDATE lead_search_campaigns SET archived=TRUE, enabled=FALSE, next_run_at=NULL WHERE id=%s RETURNING id", (plan_id,), one=True)
    return {"ok": True}


router.include_router(disc_runs_router)
