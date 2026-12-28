"""Lead-search agent run, timeline, hit action, LinkedIn import & lead history endpoints."""
import asyncio
from datetime import datetime
import json
from typing import Any
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from .auth import require_perm, require_user, require_any_perm
from .country_scope import allowed_country_variants, assert_country_allowed, assert_lead_allowed, assert_rel_lead_allowed, filter_by_country
from .db import pool
from .disc_config import CUSTOMER_TYPES, merge, normalize
from .disc_engine import compute_stats, create_run, event, execute, retry_failed
from .disc_samples import SAMPLES, samples_enabled, transport_for
from .disc_store import lead_history, q, run_detail, timeline, _run_brief
from .disc_target import lookup_target_companies
from .disc_target_img import extract_companies_from_image
from .disc_verify import Verifier, create_lead, find_by_domain

router = APIRouter(tags=["lead-search-agent"])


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


class BatchRunReq(BaseModel):
    plan_ids: list[int] = []
    run_ids: list[int] = []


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


class TargetSearchItem(BaseModel):
    name: str
    country: str = ""
    city: str = ""
    website: str = ""


class TargetSearchReq(BaseModel):
    name: str = ""
    country: str = ""
    city: str = ""
    website: str = ""
    items: list[TargetSearchItem] = []
    auto_research: bool = True
    allow_existing_research: bool = False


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


@router.post("/discovery/run")
async def start_run(req: RunReq, user: dict = Depends(require_perm("can_run_discovery"))):
    plan_id = req.plan_id or req.campaign_id
    if plan_id:
        pr = _plan_row(plan_id)
        assert_country_allowed(user, pr["country"])
        base = pr["config_json"]
    elif req.preset_id:
        p = q("SELECT * FROM discovery_presets WHERE id=%s", (req.preset_id,), one=True)
        if not p:
            raise HTTPException(status_code=404, detail="预设不存在")
        base = p["config_json"]
    elif req.config:
        base = req.config
    else:  # 旧版请求
        base = {"market": {"country": req.country or "", "city": req.city or "", "timezone": "UTC"}, "customer_types": list(CUSTOMER_TYPES),
                "product_terms": req.keywords or "", "channels": {"web": {"enabled": True}}, "min_new": 5, "target_new": req.max_results or 8}
    cfg = _cfg(merge(base, req.overrides))
    assert_country_allowed(user, (cfg.get("market") or {}).get("country"))
    note = "临时修改配置，未改动原计划" if plan_id and req.overrides else ""
    run_id, created = await create_run(cfg, "manual", plan_id, idem_key=f"manual:{req.client_token}" if req.client_token else None, note=note)
    return {"run_id": run_id, "status": "running", "duplicate": not created}


@router.get("/discovery/runs")
def list_runs(user: dict = Depends(require_any_perm("view_discovery", "can_run_discovery", "agent_discovery_plan"))):
    cv = allowed_country_variants(user)
    if cv:
        rows = q("SELECT r.*, c.name AS plan_name FROM lead_discovery_runs r LEFT JOIN lead_search_campaigns c ON c.id=r.campaign_id WHERE LOWER(TRIM(r.country)) = ANY(%s) ORDER BY r.id DESC LIMIT 50", (cv,))
    else:
        rows = q("SELECT r.*, c.name AS plan_name FROM lead_discovery_runs r LEFT JOIN lead_search_campaigns c ON c.id=r.campaign_id ORDER BY r.id DESC LIMIT 50")
    return [{**{k: v for k, v in r.items() if k not in ("config_json", "details_json")}, **_run_brief(r), "id": r["id"]} for r in rows]


@router.get("/discovery/runs/{run_id}")
def get_run(run_id: int, user: dict = Depends(require_any_perm("view_discovery", "can_run_discovery", "agent_discovery_plan"))):
    assert_rel_lead_allowed(user, "lead_discovery_runs", run_id)
    d = run_detail(run_id)
    if not d:
        raise HTTPException(status_code=404, detail="运行不存在")
    return d


@router.post("/discovery/runs/batch")
async def batch_runs(req: BatchRunReq, user: dict = Depends(require_perm("can_run_discovery"))):
    """Execute multiple scheduled plans and/or repeat multiple historical discovery runs."""
    started: list[int] = []
    errors: list[str] = []
    pids = list(dict.fromkeys(int(x) for x in req.plan_ids if x))[:10]
    rids = list(dict.fromkeys(int(x) for x in req.run_ids if x))[:10]
    for pid in pids:
        if len(started) >= 15:
            break
        row = q("SELECT id, name, country, config_json FROM lead_search_campaigns WHERE id=%s", (pid,), one=True)
        if not row:
            errors.append(f"计划 #{pid} 不存在")
            continue
        assert_country_allowed(user, row.get("country"))
        try:
            cfg = _cfg(row["config_json"] or {})
            nid, _ = await create_run(cfg, "manual", pid, note="批量执行搜索计划")
            started.append(nid)
        except Exception as exc:
            errors.append(f"计划 #{pid}: {str(exc)[:80]}")
    for rid in rids:
        if len(started) >= 15:
            break
        r = q("SELECT * FROM lead_discovery_runs WHERE id=%s", (rid,), one=True)
        if not r:
            errors.append(f"运行 #{rid} 不存在")
            continue
        assert_country_allowed(user, r.get("country"))
        base = dict(r["config_json"]) if isinstance(r.get("config_json"), dict) and r["config_json"].get("market") else None
        camp_cfg = None
        if r.get("campaign_id"):
            p = q("SELECT config_json FROM lead_search_campaigns WHERE id=%s", (r["campaign_id"],), one=True)
            if p and isinstance(p.get("config_json"), dict) and p["config_json"].get("market"):
                camp_cfg = p["config_json"]
        if not base:
            base = camp_cfg
        elif "min_new" not in base and camp_cfg:
            for k in ("min_new", "target_new", "max_rounds", "per_channel_limit"):
                if k in camp_cfg:
                    base[k] = camp_cfg[k]
        if not base:
            base = {
                "market": {"country": r.get("country") or "Vietnam", "city": r.get("city") or "", "timezone": "Asia/Shanghai"},
                "customer_types": list(CUSTOMER_TYPES),
                "product_terms": r.get("keywords") or "commercial lighting",
                "channels": {"web": {"enabled": True}},
                "min_new": 5,
                "target_new": 8,
            }
        try:
            cfg = _cfg(base)
            nid, _ = await create_run(cfg, "manual", r.get("campaign_id"), note=f"重复执行自运行 #{rid}")
            started.append(nid)
        except Exception as exc:
            errors.append(f"运行 #{rid}: {str(exc)[:80]}")
    return {"started": len(started), "run_ids": started, "errors": errors}


@router.post("/discovery/runs/{run_id}/retry")
async def retry(run_id: int, user: dict = Depends(require_perm("can_run_discovery"))):
    assert_rel_lead_allowed(user, "lead_discovery_runs", run_id)
    ids = await retry_failed(run_id)
    if not ids:
        raise HTTPException(status_code=400, detail="没有需要重试的失败渠道（或该运行仍在进行）")
    return {"retried_channel_runs": ids}


@router.get("/discovery/timeline")
def get_timeline(date_from: str = "", date_to: str = "", country: str = "", channel: str = "", plan_id: str = "", trigger: str = "", status: str = "",
                 user: dict = Depends(require_any_perm("view_discovery", "can_run_discovery", "agent_discovery_plan"))):
    if country.strip():
        assert_country_allowed(user, country)
    def dt(s: str) -> datetime | None:
        return datetime.fromisoformat(s) if s else None
    return filter_by_country(user, timeline({"from": dt(date_from), "to": dt(date_to), "country": country, "channel": channel, "plan_id": plan_id, "trigger": trigger, "status": status}))


@router.post("/discovery/hits/{hit_id}/action")
async def hit_action(hit_id: int, req: HitAction, user: dict = Depends(require_perm("can_run_discovery"))):
    """Manual review of one source hit: confirm as new customer, merge into an existing one, mark irrelevant, or reopen."""
    assert_rel_lead_allowed(user, "discovery_hits", hit_id)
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
        assert_lead_allowed(user, req.lead_id)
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
async def import_links(req: ImportReq, user: dict = Depends(require_perm("can_run_discovery"))):
    """「导入」入口：销售手里的 LinkedIn 企业页链接，标为人工导入，走同样的核验与去重。"""
    assert_country_allowed(user, req.country)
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
def discovery_history(lead_id: int, user: dict = Depends(require_any_perm("view_discovery", "can_run_discovery", "agent_discovery_plan"))):
    assert_lead_allowed(user, lead_id)
    return lead_history(lead_id)


@router.post("/discovery/target-search")
async def target_search(req: TargetSearchReq, user: dict = Depends(require_perm("can_run_discovery"))):
    items = [it.model_dump() for it in req.items if it.name.strip()]
    if not items and req.name.strip():
        items = [{"name": req.name, "country": req.country, "city": req.city, "website": req.website}]
    if not items:
        raise HTTPException(status_code=400, detail="请至少填写一家公司名称")
    for it in items:
        assert_country_allowed(user, it.get("country") or req.country)
    return await lookup_target_companies(items, auto_research=req.auto_research, allow_existing_research=req.allow_existing_research)


@router.post("/discovery/target-search/extract-image")
async def target_extract_image(
    file: UploadFile = File(...),
    country: str = Form(""),
    user: dict = Depends(require_perm("can_run_discovery")),
):
    if country.strip():
        assert_country_allowed(user, country)
    data = await file.read()
    mime = (file.content_type or "image/png").strip()
    return await extract_companies_from_image(data, mime, hint_country=country)
