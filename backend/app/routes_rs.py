"""API for enterprise research: settings, rescoring, tasks, reports (per-user unread), PDF, review / onboarding, timelines."""
import json
from datetime import datetime
from pathlib import Path
from typing import Any
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from .auth import actor_owner, require_perm, require_user, require_any_perm
from .country_scope import allowed_country_variants, assert_country_allowed, assert_lead_allowed, assert_leads_allowed, assert_rel_lead_allowed
from .disc_samples import samples_enabled
from .routes_crm import _norm_gz_level, _suggest_gz_level
from .rs_engine import create_task, retry, task_event
from .rs_pdf import render_report_pdf
from .rs_store import DEFAULTS, q, screen, set_setting, settings

router = APIRouter(prefix="/api/v1/research", tags=["enterprise-research"])
SKIP_STATUS = {"dropped": "已标记不跟进", "opt_out": "客户已退订", "opted_out": "客户已退订"}


class ScreenReq(BaseModel):
    lead_ids: list[int]


class TaskReq(BaseModel):
    lead_id: int
    mode: str = "manual"  # manual | rerun


class ReviewItem(BaseModel):
    lead_id: int
    report_id: int
    customer_level: str = ""


class ReviewReq(BaseModel):
    items: list[ReviewItem]
    decision: str = "onboard"  # onboard | hold
    batch_key: str = ""


def me(user: dict) -> str:
    return str(user.get("sub") or "unknown")


@router.get("/settings")
def get_settings(user: dict = Depends(require_any_perm("view_research", "can_run_research"))):
    return {**settings(), "samples": samples_enabled()}


@router.put("/settings")
def put_settings(body: dict[str, Any], user: dict = Depends(require_perm("agent_research_config"))):
    for k, v in body.items():
        if k not in DEFAULTS:
            raise HTTPException(status_code=400, detail=f"未知设置：{k}")
        if k.startswith("dev_") and not samples_enabled():
            raise HTTPException(status_code=400, detail="开发开关只在本地开放")
        if k == "threshold":
            v = int(v)
            if not (0 <= v <= 100):
                raise HTTPException(status_code=400, detail="阈值应在 0–100")
            from .db import pool
            with pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("UPDATE system_configs SET endpoint_url=%s, updated_at=NOW() WHERE sys_key='auto_research_min_score'", (str(v),))
                conn.commit()
        set_setting(k, v)
    return settings()


@router.post("/screen")
async def rescore(req: ScreenReq, user: dict = Depends(require_perm("can_run_research"))):
    """Re-score selected leads from stored evidence only (no external queries)."""
    ids = sorted(set(req.lead_ids))
    if not ids or len(ids) > 50:
        raise HTTPException(status_code=400, detail="请选择 1–50 家客户")
    assert_leads_allowed(user, ids)
    out = []
    for lid in ids:
        if not q("SELECT id FROM crm_leads WHERE id=%s", (lid,), one=True):
            out.append({"lead_id": lid, "error": "客户不存在"})
            continue
        r = await screen(lid, "manual_rescore", me(user))
        out.append({"lead_id": lid, "score": r["screening"]["score"], "crossed": r["crossed"], "task_id": r["task_id"]})
    return out


@router.post("/tasks")
async def start(req: TaskReq, user: dict = Depends(require_perm("can_run_research"))):
    assert_lead_allowed(user, req.lead_id)
    if not q("SELECT id FROM crm_leads WHERE id=%s", (req.lead_id,), one=True):
        raise HTTPException(status_code=404, detail="客户不存在")
    sc = q("SELECT * FROM lead_screenings WHERE lead_id=%s ORDER BY id DESC LIMIT 1", (req.lead_id,), one=True)
    reason = f"销售{'重新背调' if req.mode == 'rerun' else '手动发起'}" + (f"（当前初筛 {sc['score']} 分）" if sc else "（尚未初筛）")
    tid = await create_task(req.lead_id, "rerun" if req.mode == "rerun" else "manual", reason, me(user), force=req.mode == "rerun")
    return {"task_id": tid}


@router.post("/tasks/{task_id}/retry")
async def retry_task(task_id: int, user: dict = Depends(require_perm("can_run_research"))):
    assert_rel_lead_allowed(user, "research_tasks", task_id)
    try:
        return {"task_id": await retry(task_id, me(user))}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/tasks/{task_id}")
def task_detail(task_id: int, user: dict = Depends(require_any_perm("view_research", "can_run_research"))):
    assert_rel_lead_allowed(user, "research_tasks", task_id)
    t = q("SELECT t.*, l.name AS lead_name, l.country FROM research_tasks t JOIN crm_leads l ON l.id=t.lead_id WHERE t.id=%s", (task_id,), one=True)
    if not t:
        raise HTTPException(status_code=404, detail="任务不存在")
    evs = q("SELECT * FROM research_events WHERE task_id=%s ORDER BY id", (task_id,), many=True)
    reps = q("SELECT id, version, pdf_status FROM research_reports WHERE task_id=%s ORDER BY version", (task_id,), many=True)
    return {"task": t, "events": evs, "reports": reps}


def _latest_sql(where: str) -> str:
    return f"""SELECT r.id, r.lead_id, r.version, r.recommendation, r.evidence_strength, r.screening_score, r.pending_verify, r.pdf_status, r.material_change,
                      r.published_at, r.report_json->'conclusion' AS conclusion, r.report_json->'changes' AS changes, l.name, l.country, l.in_crm, l.status AS lead_status,
                      EXISTS(SELECT 1 FROM research_report_reads x WHERE x.report_id=r.id AND x.username=%(u)s) AS read
               FROM research_reports r JOIN crm_leads l ON l.id=r.lead_id
               WHERE r.published_at IS NOT NULL AND r.version = (SELECT MAX(version) FROM research_reports r2 WHERE r2.lead_id=r.lead_id) {where}
               ORDER BY r.published_at DESC"""


@router.get("/reports")
def list_reports(view: str = "unread", country: str = "", min_score: int = -1, strength: str = "", state: str = "", date_from: str = "", date_to: str = "",
                 user: dict = Depends(require_any_perm("view_research", "can_run_research"))):
    where, args = [], {"u": me(user)}
    cv = allowed_country_variants(user)
    if country:
        assert_country_allowed(user, country)
        where.append("AND l.country = %(country)s"); args["country"] = country
    if cv:
        where.append("AND LOWER(TRIM(l.country)) = ANY(%(cv)s)"); args["cv"] = cv
    if min_score >= 0:
        where.append("AND r.screening_score >= %(ms)s"); args["ms"] = min_score
    if strength:
        where.append("AND r.evidence_strength = %(st)s"); args["st"] = strength
    if date_from:
        where.append("AND r.published_at >= %(df)s"); args["df"] = datetime.fromisoformat(date_from)
    if date_to:
        where.append("AND r.published_at < %(dt)s"); args["dt"] = datetime.fromisoformat(date_to)
    state_sql = {"pending_verify": "AND r.pending_verify", "pending_onboard": "AND NOT l.in_crm AND NOT r.pending_verify AND l.status NOT IN ('dropped','opt_out')",
                 "onboarded": "AND l.in_crm"}
    if state:
        where.append(state_sql.get(state, ""))
    rows = q(_latest_sql(" ".join(where)), args, many=True)  # type: ignore[arg-type]
    unread = sum(1 for r in rows if not r["read"])
    if view == "unread":
        rows = [r for r in rows if not r["read"]]
    elif view == "read":
        rows = [r for r in rows if r["read"]]
    c_all = q(_latest_sql("AND LOWER(TRIM(l.country)) = ANY(%(cv)s)" if cv else ""), {"u": me(user), **({"cv": cv} if cv else {})}, many=True)
    return {"items": rows, "unread": unread, "countries": sorted({r["country"] for r in c_all if r["country"]})}


@router.get("/unread-count")
def unread_count(user: dict = Depends(require_any_perm("view_research", "can_run_research"))):
    cv = allowed_country_variants(user)
    rows = q(_latest_sql("AND LOWER(TRIM(l.country)) = ANY(%(cv)s)" if cv else ""), {"u": me(user), **({"cv": cv} if cv else {})}, many=True)
    return {"unread": sum(1 for r in rows if not r["read"])}


@router.get("/reports/{report_id}")
def get_report(report_id: int, mark_read: bool = True, user: dict = Depends(require_any_perm("view_research", "can_run_research"))):
    assert_rel_lead_allowed(user, "research_reports", report_id)
    r = q("SELECT * FROM research_reports WHERE id=%s", (report_id,), one=True)
    if not r:
        raise HTTPException(status_code=404, detail="报告不存在")
    if mark_read:
        q("INSERT INTO research_report_reads (username, report_id) VALUES (%s,%s) ON CONFLICT DO NOTHING", (me(user), report_id))
    versions = q("SELECT id, version, recommendation, evidence_strength, material_change, published_at, pdf_status FROM research_reports WHERE lead_id=%s ORDER BY version DESC", (r["lead_id"],), many=True)
    lead = q("SELECT id, name, country, in_crm, status FROM crm_leads WHERE id=%s", (r["lead_id"],), one=True)
    reviews = q("SELECT decision, result, reason, actor, created_at, report_id FROM research_reviews WHERE lead_id=%s ORDER BY id DESC LIMIT 10", (r["lead_id"],), many=True)
    first_run = q("SELECT MIN(run_id) AS run_id FROM discovery_hits WHERE lead_id=%s", (r["lead_id"],), one=True)
    return {**{k: v for k, v in r.items() if k != "pdf_path"}, "versions": versions, "lead": lead, "reviews": reviews, "first_run_id": first_run["run_id"] if first_run else None}


@router.get("/reports/{report_id}/pdf")
def get_pdf(report_id: int, user: dict = Depends(require_any_perm("view_research", "can_run_research"))):
    assert_rel_lead_allowed(user, "research_reports", report_id)
    r = q("SELECT lead_id, version, pdf_status, pdf_path FROM research_reports WHERE id=%s", (report_id,), one=True)
    if not r or r["pdf_status"] != "ready" or not Path(r["pdf_path"]).exists():
        raise HTTPException(status_code=404, detail="PDF 尚未就绪，可在报告页「仅重试 PDF」")
    return FileResponse(r["pdf_path"], media_type="application/pdf", headers={"Cache-Control": "no-store",
                        "Content-Disposition": f'inline; filename="research_lead_{r["lead_id"]}_v{r["version"]}.pdf"'})


@router.post("/reports/{report_id}/retry-pdf")
async def retry_pdf(report_id: int, user: dict = Depends(require_perm("can_run_research"))):
    assert_rel_lead_allowed(user, "research_reports", report_id)
    if not q("SELECT id FROM research_reports WHERE id=%s", (report_id,), one=True):
        raise HTTPException(status_code=404, detail="报告不存在")
    return {"pdf_status": await render_report_pdf(report_id)}


@router.post("/review")
async def review(req: ReviewReq, user: dict = Depends(require_perm("can_run_research"))):
    """Onboard (or hold) exactly the submitted leads. Empty selection does nothing; duplicates are removed server-side;
    already-onboarded, outdated reports, conflicts, dropped or opted-out leads keep their state with a stated reason."""
    if req.decision not in ("onboard", "hold"):
        raise HTTPException(status_code=400, detail="不支持的决定")
    if req.decision == "onboard" and not (user.get("perms") or {}).get("can_onboard_crm"):
        raise HTTPException(status_code=403, detail="权限不足：需要 can_onboard_crm（且需完成 Google 验证）")
    seen: dict[int, ReviewItem] = {}
    for it in req.items:
        seen.setdefault(it.lead_id, it)
    if not seen:
        raise HTTPException(status_code=400, detail="没有选择任何客户，未执行任何操作")
    if len(seen) > 200:
        raise HTTPException(status_code=400, detail="单次最多 200 家")
    assert_leads_allowed(user, list(seen.keys()))
    results = []
    for lid, it in seen.items():
        lead = q("SELECT id, name, in_crm, status, customer_level, research_json, profile_json FROM crm_leads WHERE id=%s", (lid,), one=True)
        rep = q("SELECT id, version, pending_verify FROM research_reports WHERE id=%s AND lead_id=%s", (it.report_id, lid), one=True)
        latest = q("SELECT id, version FROM research_reports WHERE lead_id=%s ORDER BY version DESC LIMIT 1", (lid,), one=True)
        if not lead or not rep:
            res, why = "failed", "客户或报告不存在，或报告不属于该客户"
        elif lead["status"] in SKIP_STATUS:
            res, why = "skipped", SKIP_STATUS[lead["status"]] + "，保留原状态"
        elif latest and latest["id"] != rep["id"]:
            res, why = "needs_review", f"报告已有新版 v{latest['version']}，请先查看新版再决定"
        elif rep["pending_verify"] and req.decision == "onboard":
            res, why = "needs_review", "主体冲突待人工核验，未入库"
        elif req.decision == "hold":
            res, why = "held", "保持待审阅"
        elif lead["in_crm"]:
            res, why = "already_onboarded", "此前已入库，未重复操作"
        else:
            lvl = _norm_gz_level(it.customer_level) or _suggest_gz_level(lead)
            act_sub, act_name, act_gz_uid = actor_owner(user)
            q("""UPDATE crm_leads
                 SET in_crm=TRUE, status='confirmed', customer_level=%s,
                     confirmed_by=%s, confirmed_by_name=%s, confirmed_by_gz_uid=%s, confirmed_at=NOW(),
                     gz_sync_status = CASE WHEN gz_sync_status IN ('synced','linked_existing') THEN gz_sync_status ELSE 'pending' END,
                     gz_owner_name = CASE WHEN gz_sync_status IN ('synced','linked_existing') AND gz_customer_uuid <> '' AND gz_owner_name <> '' THEN gz_owner_name ELSE %s END,
                     gz_sync_error = '',
                     updated_at=NOW()
                 WHERE id=%s AND NOT in_crm""", (lvl, act_sub, act_name, act_gz_uid, act_name, lid))
            res, why = "onboarded", f"已由 {act_name} 确认入库 CRM（{lvl}）并排队同步广州（归属 {act_name}）；保留原 lead_id、来源证据与报告历史"
        q("INSERT INTO research_reviews (lead_id, report_id, decision, result, reason, batch_key, actor) VALUES (%s,%s,%s,%s,%s,%s,%s)",
          (lid, it.report_id if rep else None, req.decision, res, why, req.batch_key[:80], me(user)))
        if lead:
            await task_event(None, lid, "review", f"{me(user)} 审阅报告 v{rep['version'] if rep else '?'}：{ {'onboarded': '入库', 'already_onboarded': '已入库', 'needs_review': '需要复核', 'skipped': '跳过', 'held': '保持待审', 'failed': '失败'}[res]}（{why}）", actor=me(user))
        results.append({"lead_id": lid, "name": lead["name"] if lead else "", "report_id": it.report_id, "result": res, "reason": why})
    summary: dict[str, int] = {}
    for r in results:
        summary[r["result"]] = summary.get(r["result"], 0) + 1
    return {"submitted": len(req.items), "unique": len(seen), "summary": summary, "results": results}


@router.get("/timeline/tasks")
def task_timeline(date_from: str = "", date_to: str = "", market: str = "", status: str = "", source: str = "", user: dict = Depends(require_any_perm("view_research", "can_run_research"))):
    where, args, cv = ["TRUE"], [], allowed_country_variants(user)
    if date_from:
        where.append("t.created_at >= %s"); args.append(datetime.fromisoformat(date_from))
    if date_to:
        where.append("t.created_at < %s"); args.append(datetime.fromisoformat(date_to))
    if market:
        assert_country_allowed(user, market)
        where.append("l.country = %s"); args.append(market)
    if cv:
        where.append("LOWER(TRIM(l.country)) = ANY(%s)"); args.append(cv)
    if status:
        where.append("t.status = %s"); args.append(status)
    rows = q(f"""SELECT t.*, l.name AS lead_name, l.country FROM research_tasks t JOIN crm_leads l ON l.id=t.lead_id WHERE {' AND '.join(where)} ORDER BY t.id DESC LIMIT 100""", tuple(args), many=True)
    for t in rows:
        evs = q("SELECT kind, actor, source, message, evidence_ids, created_at FROM research_events WHERE task_id=%s ORDER BY id", (t["id"],), many=True)
        t["events"] = [e for e in evs if not source or e["source"] == source]
    return [t for t in rows if not source or t["events"]]


@router.get("/timeline/lead/{lead_id}")
def lead_timeline(lead_id: int, user: dict = Depends(require_any_perm("view_research", "can_run_research"))):
    """One customer: first search, later cross-channel hits, every screening and research, reports and CRM decisions (with who)."""
    assert_lead_allowed(user, lead_id)
    items: list[dict[str, Any]] = []
    for h in q("""SELECT h.id, h.run_id, h.channel, h.source_kind, h.url, h.title, h.outcome, h.created_at FROM discovery_hits h WHERE h.lead_id=%s ORDER BY h.id""", (lead_id,), many=True):
        items.append({"at": h["created_at"], "kind": "discovery", "actor": "system", "source": h["channel"], "message": f"搜客运行 #{h['run_id']} 命中（{h['source_kind']}）：{h['title'] or h['url']}", "run_id": h["run_id"], "hit_id": h["id"]})
    for e in q("SELECT * FROM research_events WHERE lead_id=%s ORDER BY id", (lead_id,), many=True):
        items.append({"at": e["created_at"], "kind": e["kind"], "actor": e["actor"], "source": e["source"], "message": e["message"], "task_id": e["task_id"], "evidence_ids": e["evidence_ids"],
                      "report_id": (e["payload_json"] or {}).get("report_id")})
    lead = q("SELECT id, name, created_at, source FROM crm_leads WHERE id=%s", (lead_id,), one=True)
    if lead:
        items.append({"at": lead["created_at"], "kind": "lead_created", "actor": "system", "source": "", "message": f"客户记录创建（来源：{lead['source']}）"})
    items.sort(key=lambda x: x["at"])
    return {"lead": lead, "items": items}


@router.get("/lead-states")
def lead_states(user: dict = Depends(require_any_perm("view_research", "can_run_research"))):
    """Per lead: latest screening, task and report (for the canvas nodes). Read state is the current user's."""
    cv = allowed_country_variants(user)
    wh, args = ("WHERE LOWER(TRIM(l.country)) = ANY(%s)", (cv,)) if cv else ("", ())
    rows = q(f"""SELECT l.id,
                       (SELECT score FROM lead_screenings s WHERE s.lead_id=l.id ORDER BY s.id DESC LIMIT 1) AS score,
                       (SELECT status FROM research_tasks t WHERE t.lead_id=l.id ORDER BY t.id DESC LIMIT 1) AS task_status,
                       (SELECT id FROM research_reports r WHERE r.lead_id=l.id ORDER BY r.version DESC LIMIT 1) AS report_id,
                       (SELECT recommendation FROM research_reports r WHERE r.lead_id=l.id ORDER BY r.version DESC LIMIT 1) AS recommendation
                FROM crm_leads l {wh}""", args, many=True)
    return {str(r["id"]): r for r in rows if r["score"] is not None or r["task_status"] or r["report_id"]}


@router.get("/leads/{lead_id}")
def lead_summary(lead_id: int, user: dict = Depends(require_any_perm("view_research", "can_run_research"))):
    assert_lead_allowed(user, lead_id)
    sc = q("SELECT id, score, breakdown_json, rule_version, scored_at, crossed_threshold FROM lead_screenings WHERE lead_id=%s ORDER BY id DESC LIMIT 1", (lead_id,), one=True)
    tasks = q("SELECT id, status, trigger, reason, created_at, finished_at, missing_json FROM research_tasks WHERE lead_id=%s ORDER BY id DESC LIMIT 5", (lead_id,), many=True)
    rep = q("""SELECT id, version, recommendation, evidence_strength, pdf_status, report_json->'conclusion' AS conclusion,
                      EXISTS(SELECT 1 FROM research_report_reads x WHERE x.report_id=research_reports.id AND x.username=%s) AS read
               FROM research_reports WHERE lead_id=%s ORDER BY version DESC LIMIT 1""", (me(user), lead_id), one=True)
    return {"screening": sc, "tasks": tasks, "report": rep, "threshold": settings()["threshold"]}
