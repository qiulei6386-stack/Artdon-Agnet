"""API for the lead-search agent: plans, presets, channels, runs, timeline, results, hit actions, imports and history.

Old endpoints keep their paths and fields (/discovery/campaigns, /discovery/run, /discovery/runs, /discovery/runs/{id}).
"""
import asyncio
import json
from datetime import datetime, timezone
from typing import Any
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from .auth import require_user
from .db import pool
from .disc_channels import METHODS, availability
from .disc_config import CUSTOMER_TYPES, LANGS, SEA_MARKETS, WEB_SOURCES, merge, normalize, summary_lines
from .disc_engine import compute_stats, create_run, event, execute, retry_failed
from .disc_samples import SAMPLES, samples_enabled, transport_for
from .disc_schedule import WEEKDAYS_ZH, describe, next_run, validate_rule, when_payload
from .disc_store import lead_history, plan_view, q, run_detail, save_plan, timeline, _run_brief
from .disc_verify import Verifier, create_lead, find_by_domain

router = APIRouter(prefix="/api/v1", tags=["lead-search-agent"])


class PlanReq(BaseModel):
    name: str
    config: dict[str, Any]
    rule: dict[str, Any]
    enabled: bool = True


class PlanPatch(BaseModel):
    enabled: bool | None = None
    keywords: str | None = None


class PresetReq(BaseModel):
    name: str
    config: dict[str, Any]


class RunReq(BaseModel):
    plan_id: int | None = None
    campaign_id: int | None = None  # 旧字段
    preset_id: int | None = None
    config: dict[str, Any] | None = None
    overrides: dict[str, Any] | None = None
    client_token: str | None = None
    # 旧版「立即找客户」的参数
    country: str | None = None
    city: str | None = None
    keywords: str | None = None
    max_results: int | None = None


class HitAction(BaseModel):
    action: str
    lead_id: int | None = None


class ImportReq(BaseModel):
    kind: str = "linkedin"
    country: str
    city: str = ""
    timezone: str = "UTC"
    items: list[dict[str, str]]
    client_token: str | None = None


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
def meta(user: dict = Depends(require_user)):
    return {"customer_types": {k: v[0] for k, v in CUSTOMER_TYPES.items()}, "web_sources": WEB_SOURCES, "langs": LANGS,
            "methods": METHODS, "weekdays": WEEKDAYS_ZH, "samples": SAMPLES if samples_enabled() else {},
            "markets": [{"label": m[0], "country": m[1], "city": m[2], "timezone": m[3]} for m in SEA_MARKETS]}


@router.get("/discovery/channels")
def channels(user: dict = Depends(require_user)):
    avail = availability()
    out = []
    for key, m in METHODS.items():
        ch, method = key.split(":")
        last = q("""SELECT c.run_id, c.status, c.error, c.hit_count, c.finished_at, COALESCE(r.config_json->>'sample', '') AS sample
                    FROM discovery_channel_runs c JOIN lead_discovery_runs r ON r.id = c.run_id
                    WHERE c.channel=%s AND c.method=%s AND c.finished_at IS NOT NULL ORDER BY (COALESCE(r.config_json->>'sample', '') = '') DESC, c.id DESC LIMIT 1""", (ch, method), one=True)
        out.append({"key": key, **m, **avail.get(key, {}), "last": {**last, "finished_at": last["finished_at"].isoformat()} if last else None})
    return out


@router.put("/discovery/channels/youtube/credential")
def set_youtube_key(body: dict[str, str], user: dict = Depends(require_user)):
    key = (body.get("api_key") or "").strip()
    q("""INSERT INTO discovery_credentials (channel, api_key) VALUES ('youtube', %s)
         ON CONFLICT (channel) DO UPDATE SET api_key=EXCLUDED.api_key, updated_at=NOW() RETURNING channel""", (key,), one=True)
    return {"ok": True, "configured": bool(key)}


@router.put("/discovery/channels/google_maps/credential")
def set_google_maps_key(body: dict[str, str], user: dict = Depends(require_user)):
    key = (body.get("api_key") or "").strip()
    q("""INSERT INTO discovery_credentials (channel, api_key) VALUES ('google_maps', %s)
         ON CONFLICT (channel) DO UPDATE SET api_key=EXCLUDED.api_key, updated_at=NOW() RETURNING channel""", (key,), one=True)
    return {"ok": True, "configured": bool(key)}


@router.get("/discovery/presets")
def list_presets(user: dict = Depends(require_user)):
    return [{"id": r["id"], "name": r["name"], "config": r["config_json"]} for r in q("SELECT * FROM discovery_presets ORDER BY id")]


@router.post("/discovery/presets")
def create_preset(req: PresetReq, user: dict = Depends(require_user)):
    cfg = _cfg(req.config)
    r = q("INSERT INTO discovery_presets (name, config_json) VALUES (%s, %s::jsonb) RETURNING *", (req.name.strip() or "未命名市场", json.dumps(cfg, ensure_ascii=False)), one=True)
    return {"id": r["id"], "name": r["name"], "config": r["config_json"]}


@router.put("/discovery/presets/{preset_id}")
def update_preset(preset_id: int, req: PresetReq, user: dict = Depends(require_user)):
    cfg = _cfg(req.config)
    r = q("UPDATE discovery_presets SET name=%s, config_json=%s::jsonb, updated_at=NOW() WHERE id=%s RETURNING *", (req.name.strip(), json.dumps(cfg, ensure_ascii=False), preset_id), one=True)
    if not r:
        raise HTTPException(status_code=404, detail="预设不存在")
    return {"id": r["id"], "name": r["name"], "config": r["config_json"]}


@router.delete("/discovery/presets/{preset_id}")
def delete_preset(preset_id: int, user: dict = Depends(require_user)):
    q("DELETE FROM discovery_presets WHERE id=%s RETURNING id", (preset_id,), one=True)
    return {"ok": True}


@router.post("/discovery/preview")
def preview(body: dict[str, Any], user: dict = Depends(require_user)):
    """Config summary shown before starting; nothing is saved or run."""
    if body.get("preset_id"):
        p = q("SELECT config_json FROM discovery_presets WHERE id=%s", (int(body["preset_id"]),), one=True)
        base = p["config_json"] if p else {}
    else:
        base = body.get("config") or (_plan_row(int(body["plan_id"]))["config_json"] if body.get("plan_id") else {})
    cfg = _cfg(merge(base, body.get("overrides")))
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
def list_plans(user: dict = Depends(require_user)):
    return [plan_view(r) for r in q("SELECT * FROM lead_search_campaigns WHERE NOT archived ORDER BY id")]


@router.post("/discovery/campaigns")
def create_plan(req: PlanReq, user: dict = Depends(require_user)):
    try:
        return save_plan(None, req.name.strip() or "未命名计划", _cfg(req.config), req.rule, req.enabled)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.put("/discovery/campaigns/{plan_id}")
def update_plan(plan_id: int, req: PlanReq, user: dict = Depends(require_user)):
    _plan_row(plan_id)
    try:
        return save_plan(plan_id, req.name.strip() or "未命名计划", _cfg(req.config), req.rule, req.enabled)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/discovery/campaigns/{plan_id}/copy")
def copy_plan(plan_id: int, user: dict = Depends(require_user)):
    row = _plan_row(plan_id)
    return save_plan(None, f"{row['name']}（副本）", normalize(row["config_json"]), row["rule_json"], False)


@router.patch("/discovery/campaigns/{plan_id}")
def patch_plan(plan_id: int, req: PlanPatch, user: dict = Depends(require_user)):
    """Pause / resume (and the old keyword patch)."""
    row = _plan_row(plan_id)
    cfg = row["config_json"]
    if req.keywords is not None:
        cfg = {**cfg, "product_terms": req.keywords.strip()}
    enabled = row["enabled"] if req.enabled is None else req.enabled
    try:
        return save_plan(plan_id, row["name"], normalize(cfg), row["rule_json"], enabled)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/discovery/campaigns/{plan_id}")
def archive_plan(plan_id: int, user: dict = Depends(require_user)):
    """Plans are archived, not deleted, so their runs keep pointing at a plan name."""
    q("UPDATE lead_search_campaigns SET archived=TRUE, enabled=FALSE, next_run_at=NULL WHERE id=%s RETURNING id", (plan_id,), one=True)
    return {"ok": True}


@router.post("/discovery/run")
async def start_run(req: RunReq, user: dict = Depends(require_user)):
    plan_id = req.plan_id or req.campaign_id
    if plan_id:
        base = _plan_row(plan_id)["config_json"]
    elif req.preset_id:
        p = q("SELECT * FROM discovery_presets WHERE id=%s", (req.preset_id,), one=True)
        if not p:
            raise HTTPException(status_code=404, detail="预设不存在")
        base = p["config_json"]
    elif req.config:
        base = req.config
    else:  # 旧版请求
        base = {"market": {"country": req.country or "", "city": req.city or "", "timezone": "UTC"}, "customer_types": list(CUSTOMER_TYPES),
                "product_terms": req.keywords or "", "channels": {"web": {"enabled": True}}, "target_new": req.max_results or 5}
    cfg = _cfg(merge(base, req.overrides))
    note = "临时修改配置，未改动原计划" if plan_id and req.overrides else ""
    run_id, created = await create_run(cfg, "manual", plan_id, idem_key=f"manual:{req.client_token}" if req.client_token else None, note=note)
    return {"run_id": run_id, "status": "running", "duplicate": not created}


@router.get("/discovery/runs")
def list_runs(user: dict = Depends(require_user)):
    rows = q("SELECT r.*, c.name AS plan_name FROM lead_discovery_runs r LEFT JOIN lead_search_campaigns c ON c.id=r.campaign_id ORDER BY r.id DESC LIMIT 50")
    return [{**{k: v for k, v in r.items() if k not in ("config_json", "details_json")}, **_run_brief(r), "id": r["id"]} for r in rows]


@router.get("/discovery/runs/{run_id}")
def get_run(run_id: int, user: dict = Depends(require_user)):
    d = run_detail(run_id)
    if not d:
        raise HTTPException(status_code=404, detail="运行不存在")
    return d


@router.post("/discovery/runs/{run_id}/retry")
async def retry(run_id: int, user: dict = Depends(require_user)):
    ids = await retry_failed(run_id)
    if not ids:
        raise HTTPException(status_code=400, detail="没有需要重试的失败渠道（或该运行仍在进行）")
    return {"retried_channel_runs": ids}


@router.get("/discovery/timeline")
def get_timeline(date_from: str = "", date_to: str = "", country: str = "", channel: str = "", plan_id: str = "", trigger: str = "", status: str = "",
                 user: dict = Depends(require_user)):
    def dt(s: str) -> datetime | None:
        return datetime.fromisoformat(s) if s else None
    return timeline({"from": dt(date_from), "to": dt(date_to), "country": country, "channel": channel, "plan_id": plan_id, "trigger": trigger, "status": status})


@router.post("/discovery/hits/{hit_id}/action")
async def hit_action(hit_id: int, req: HitAction, user: dict = Depends(require_user)):
    """Manual review of one source hit: confirm as new customer, merge into an existing one, mark irrelevant, or reopen."""
    h = q("SELECT * FROM discovery_hits WHERE id=%s", (hit_id,), one=True)
    if not h:
        raise HTTPException(status_code=404, detail="来源记录不存在")
    run = q("SELECT * FROM lead_discovery_runs WHERE id=%s", (h["run_id"],), one=True)
    lead_id, outcome, reason = h["lead_id"], h["outcome"], h["outcome_reason"]
    if req.action == "irrelevant":
        outcome, reason = "irrelevant", "人工标记不相关"
    elif req.action == "reopen":
        outcome, reason = "pending_review", "人工重新打开待确认"
    elif req.action == "link":
        if not req.lead_id or not q("SELECT id FROM crm_leads WHERE id=%s", (req.lead_id,), one=True):
            raise HTTPException(status_code=400, detail="请选择要合并到的客户")
        lead_id, outcome, reason = req.lead_id, "existing", f"人工合并到客户 #{req.lead_id}"
    elif req.action == "confirm_new":
        sample = run["config_json"].get("sample")
        v = await Verifier(run, transport_for(sample) if sample else None).check(h)
        if v["verify_status"] != "verified":
            raise HTTPException(status_code=400, detail=f"未核验的候选不能直接入库：{v['verify_reason']}")
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (v["verified_domain"],))
                ex = find_by_domain(cur, v["verified_domain"])
                lead_id = ex["id"] if ex else create_lead(cur, run, h, v)
            conn.commit()
        outcome, reason = ("existing", "官网与已有客户一致，已关联") if ex else ("new", "人工确认为新客户")
    else:
        raise HTTPException(status_code=400, detail="不支持的操作")
    q("UPDATE discovery_hits SET lead_id=%s, outcome=%s, outcome_reason=%s, updated_at=NOW() WHERE id=%s RETURNING id", (lead_id, outcome, reason, hit_id), one=True)
    st = compute_stats(h["run_id"])
    q("UPDATE lead_discovery_runs SET stats_json=%s::jsonb, created_leads=%s WHERE id=%s RETURNING id", (json.dumps(st, ensure_ascii=False), st["new"], h["run_id"]), one=True)
    await event(h["run_id"], "manual", f"人工操作：{h['title'] or h['url']} → {reason}", h["channel"], h["channel_run_id"], hit_id, lead_id)
    return {"ok": True, "lead_id": lead_id, "outcome": outcome}


@router.post("/discovery/imports")
async def import_links(req: ImportReq, user: dict = Depends(require_user)):
    """「导入」入口：销售手里的 LinkedIn 企业页链接，标为人工导入，走同样的核验与去重。"""
    if req.kind != "linkedin":
        raise HTTPException(status_code=400, detail="目前支持导入 LinkedIn 企业页链接；CSV 名单请用「批量导入名单」")
    items = [i for i in req.items if "linkedin.com/company/" in (i.get("url") or "")]
    if not items:
        raise HTTPException(status_code=400, detail="没有有效的 linkedin.com/company/ 链接")
    cfg = _cfg({"market": {"country": req.country, "city": req.city, "timezone": req.timezone}, "customer_types": list(CUSTOMER_TYPES),
                "product_terms": "人工导入", "channels": {"linkedin": {"enabled": True, "modes": ["manual_import"]}}})
    run_id, created = await create_run(cfg, "import", None, idem_key=f"import:{req.client_token}" if req.client_token else None, start=False)
    if created:
        cr = q("""INSERT INTO discovery_channel_runs (run_id, channel, method, provider, status, hit_count, started_at, finished_at, sent_queries)
                  VALUES (%s,'linkedin','manual_import','manual','ok',%s,NOW(),NOW(),'[]'::jsonb) RETURNING id""", (run_id, len(items)), one=True)
        for it in items:
            url = it["url"].strip().split("?")[0]
            q("""INSERT INTO discovery_hits (run_id, channel_run_id, channel, method, provider, source_kind, url, title, claimed_name, claimed_website)
                 VALUES (%s,%s,'linkedin','manual_import','manual','linkedin_company',%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id""",
              (run_id, cr["id"], url, it.get("name", ""), it.get("name", ""), it.get("website", "")), one=True)
        await event(run_id, "channel_result", f"LinkedIn 人工导入 {len(items)} 条企业页链接", "linkedin", cr["id"])
        asyncio.create_task(execute(run_id))
    return {"run_id": run_id}


@router.get("/leads/{lead_id}/discovery-history")
def discovery_history(lead_id: int, user: dict = Depends(require_user)):
    return lead_history(lead_id)
