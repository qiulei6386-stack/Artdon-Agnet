"""Daily / Weekly / Custom Date-Range customer discovery timeline & >=85 auto-research sweep."""
import asyncio
from datetime import date as date_cls, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from .auth import require_perm, require_user, require_any_perm
from .country_scope import allowed_country_variants
from .db import pool
from .events import emit_event
from .lead_discovery import get_auto_research_config
from .lead_research import run_batch_research

router = APIRouter(prefix="/api/v1", tags=["lead-timeline"])
CST = ZoneInfo("Asia/Shanghai")
WEEKDAYS_ZH = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")

EFFECTIVE_SCORE_SQL = """GREATEST(
    COALESCE(sc.score, 0),
    CASE WHEN COALESCE(l.research_json->>'fit_score','') ~ '^[0-9]+$' THEN (l.research_json->>'fit_score')::int ELSE 0 END,
    CASE WHEN COALESCE(l.profile_json->'fit_score'->>'v','') ~ '^[0-9]+$' THEN (l.profile_json->'fit_score'->>'v')::int ELSE 0 END,
    CASE WHEN l.profile_json->'fit_grade'->>'v' = 'A' THEN 88 ELSE 0 END
)"""


class AutoResRangeReq(BaseModel):
    start: str = ""
    end: str = ""
    limit: int = 20


def _parse_day(s: str, fallback: date_cls) -> date_cls:
    try:
        return date_cls.fromisoformat((s or "").strip()[:10])
    except Exception:
        return fallback


def _resolve_range(mode: str, date_str: str, start_str: str, end_str: str) -> tuple[date_cls, date_cls, str]:
    today = datetime.now(CST).date()
    m = (mode or "day").strip().lower()
    if m == "yesterday":
        d = today - timedelta(days=1)
        return d, d, f"昨日日结（{d.isoformat()}）"
    if m == "week":
        end_d = _parse_day(end_str or date_str, today)
        start_d = end_d - timedelta(days=6)
        return start_d, end_d, f"近7天周结（{start_d.isoformat()} 至 {end_d.isoformat()}）"
    if m == "range":
        s_d = _parse_day(start_str or date_str, today - timedelta(days=6))
        e_d = _parse_day(end_str or date_str, today)
        if s_d > e_d:
            s_d, e_d = e_d, s_d
        if (e_d - s_d).days > 89:
            s_d = e_d - timedelta(days=89)
        lbl = f"日结（{s_d.isoformat()}）" if s_d == e_d else f"时段汇总（{s_d.isoformat()} 至 {e_d.isoformat()}）"
        return s_d, e_d, lbl
    d = _parse_day(date_str, today)
    lbl = "今日日结" if d == today else "昨日日结" if d == today - timedelta(days=1) else "指定日结"
    return d, d, f"{lbl}（{d.isoformat()}）"


def _day_bounds_utc(start_d: date_cls, end_d: date_cls) -> tuple[datetime, datetime]:
    s_cst = datetime.combine(start_d, time.min, tzinfo=CST)
    e_cst = datetime.combine(end_d + timedelta(days=1), time.min, tzinfo=CST)
    return s_cst.astimezone(timezone.utc), e_cst.astimezone(timezone.utc)


def _research_state(row: dict[str, Any]) -> str:
    rs = str(row.get("research_status") or "pending")
    rt = str(row.get("rt_status") or "")
    if rs == "done":
        return "done"
    if rs == "running" or rt in ("queued", "running"):
        return "running"
    if rs == "failed" or rt == "failed":
        return "failed"
    return "pending"


def _pick_summary(prof: dict[str, Any], res: dict[str, Any]) -> str:
    for val in (res.get("fit_reason"), res.get("main_business"), res.get("summary"),
                (prof.get("fit") or {}).get("v") if isinstance(prof.get("fit"), dict) else "",
                (prof.get("biz") or {}).get("v") if isinstance(prof.get("biz"), dict) else ""):
        s = str(val or "").strip()
        if s:
            return s[:120]
    return ""


@router.get("/leads/timeline")
def get_leads_timeline(mode: str = "day", date: str = "", start: str = "", end: str = "", user: dict = Depends(require_any_perm("view_crm", "view_discovery", "agent_crm_edit", "can_onboard_crm"))):
    start_d, end_d, label = _resolve_range(mode, date, start, end)
    start_utc, end_utc = _day_bounds_utc(start_d, end_d)
    enabled, min_score = get_auto_research_config()
    cv = allowed_country_variants(user)
    c_sql = " AND LOWER(TRIM(l.country)) = ANY(%s)" if cv else ""

    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            f"""SELECT l.id, l.name, l.country, l.city, l.domain, l.email, l.phone, l.source,
                       l.status, l.in_crm, l.research_status, l.gz_sync_status, l.gz_customer_code,
                       l.gz_owner_name, l.created_at, l.researched_at, l.dossier_pdf_path,
                       l.profile_json, l.research_json,
                       sc.score AS sc_score,
                       (SELECT status FROM research_tasks t WHERE t.lead_id = l.id ORDER BY t.id DESC LIMIT 1) AS rt_status,
                       (SELECT COUNT(*) FROM outreach_touches o WHERE o.lead_id = l.id AND o.status = 'sent') AS out_sent,
                       (SELECT COUNT(*) FROM outreach_touches o WHERE o.lead_id = l.id AND o.status IN ('draft','approved','scheduled','queued_test')) AS out_draft,
                       {EFFECTIVE_SCORE_SQL} AS eff_score
                FROM crm_leads l
                LEFT JOIN LATERAL (
                    SELECT score FROM lead_screenings s WHERE s.lead_id = l.id ORDER BY s.id DESC LIMIT 1
                ) sc ON TRUE
                WHERE l.created_at >= %s AND l.created_at < %s{c_sql}
                ORDER BY l.created_at DESC, l.id DESC LIMIT 300""",
            (start_utc, end_utc, cv) if cv else (start_utc, end_utc),
        )
        rows = cur.fetchall()
        if cv:
            cur.execute(
                """SELECT DATE(created_at AT TIME ZONE 'Asia/Shanghai') AS d, COUNT(*) AS cnt
                   FROM crm_leads WHERE LOWER(TRIM(country)) = ANY(%s) GROUP BY 1 ORDER BY 1 DESC LIMIT 7""",
                (cv,),
            )
        else:
            cur.execute(
                """SELECT DATE(created_at AT TIME ZONE 'Asia/Shanghai') AS d, COUNT(*) AS cnt
                   FROM crm_leads GROUP BY 1 ORDER BY 1 DESC LIMIT 7"""
            )
        active_days = [{"date": r["d"].isoformat(), "count": int(r["cnt"] or 0)} for r in cur.fetchall() if r.get("d")]

    by_day: dict[str, list[dict[str, Any]]] = {}
    countries: dict[str, int] = {}
    kpi = {"total": 0, "high_score": 0, "high_researched": 0, "high_pending": 0, "researched": 0,
           "researching": 0, "research_pending": 0, "in_crm": 0, "gz_synced": 0, "gz_pending": 0, "gz_failed": 0, "dropped": 0}

    for r in rows:
        dt_cst = r["created_at"].astimezone(CST)
        day_k = dt_cst.date().isoformat()
        prof = r.get("profile_json") if isinstance(r.get("profile_json"), dict) else {}
        resj = r.get("research_json") if isinstance(r.get("research_json"), dict) else {}
        score_val = int(r.get("eff_score") or 0)
        grade = str((resj.get("fit_grade") or (prof.get("fit_grade") or {}).get("v") or "")).strip()[:4]
        hi = score_val >= min_score
        rstate = _research_state(r)
        dropped = r.get("status") == "dropped"
        in_crm = bool(r.get("in_crm")) and not dropped
        cstate = "dropped" if dropped else ("in_crm" if in_crm else "pending")
        gz_st = str(r.get("gz_sync_status") or "none")
        res_hm = r["researched_at"].astimezone(CST).strftime("%H:%M") if r.get("researched_at") else ""

        kpi["total"] += 1
        if hi:
            kpi["high_score"] += 1
            if rstate == "done":
                kpi["high_researched"] += 1
            elif not dropped:
                kpi["high_pending"] += 1
        if rstate == "done":
            kpi["researched"] += 1
        elif rstate == "running":
            kpi["researching"] += 1
        else:
            kpi["research_pending"] += 1
        if in_crm:
            kpi["in_crm"] += 1
            if gz_st in ("synced", "linked_existing"):
                kpi["gz_synced"] += 1
            elif gz_st == "failed":
                kpi["gz_failed"] += 1
            else:
                kpi["gz_pending"] += 1
        if dropped:
            kpi["dropped"] += 1

        ctry = str(r.get("country") or "其他").strip() or "其他"
        countries[ctry] = countries.get(ctry, 0) + 1

        item = {
            "id": int(r["id"]), "name": r["name"], "country": ctry, "city": r.get("city") or "",
            "domain": r.get("domain") or "", "email": r.get("email") or "", "phone": r.get("phone") or "",
            "source": r.get("source") or "", "found_day": day_k, "found_hm": dt_cst.strftime("%H:%M"),
            "found_full": dt_cst.strftime("%Y-%m-%d %H:%M:%S"), "researched_hm": res_hm,
            "score": score_val, "grade": grade, "high_score": hi,
            "research_state": rstate, "crm_state": cstate,
            "gz_sync_status": gz_st, "gz_customer_code": r.get("gz_customer_code") or "",
            "gz_owner_name": r.get("gz_owner_name") or "SUKIE",
            "out_sent": int(r.get("out_sent") or 0), "out_draft": int(r.get("out_draft") or 0),
            "has_pdf": bool(r.get("dossier_pdf_path")), "summary": _pick_summary(prof, resj),
        }
        by_day.setdefault(day_k, []).append(item)

    days_out = []
    for dk in sorted(by_day.keys(), reverse=True):
        items = by_day[dk]
        d_obj = date_cls.fromisoformat(dk)
        days_out.append({
            "date": dk,
            "weekday": WEEKDAYS_ZH[d_obj.weekday()],
            "stats": {
                "total": len(items),
                "high_score": sum(1 for x in items if x["high_score"]),
                "researched": sum(1 for x in items if x["research_state"] == "done"),
                "in_crm": sum(1 for x in items if x["crm_state"] == "in_crm"),
            },
            "items": items,
        })

    kpi["by_country"] = sorted(countries.items(), key=lambda kv: kv[1], reverse=True)[:6]
    return {
        "range": {"mode": mode, "start": start_d.isoformat(), "end": end_d.isoformat(), "label": label, "days_span": (end_d - start_d).days + 1},
        "auto_research": {"enabled": enabled, "min_score": min_score},
        "summary": kpi,
        "days": days_out,
        "recent_active_days": active_days,
    }


@router.post("/leads/timeline/auto-research")
async def trigger_timeline_auto_research(req: AutoResRangeReq, user: dict = Depends(require_perm("can_run_research"))):
    _, min_score = get_auto_research_config()
    lim = max(1, min(30, int(req.limit or 20)))
    where = [f"l.research_status IN ('pending', 'failed') AND l.status <> 'dropped' AND {EFFECTIVE_SCORE_SQL} >= %s"]
    args: list[Any] = [min_score]
    if req.start or req.end:
        s_d, e_d, _ = _resolve_range("range", "", req.start or req.end, req.end or req.start)
        s_utc, e_utc = _day_bounds_utc(s_d, e_d)
        where.append("l.created_at >= %s AND l.created_at < %s")
        args.extend([s_utc, e_utc])
    cv = allowed_country_variants(user)
    if cv:
        where.append("LOWER(TRIM(l.country)) = ANY(%s)")
        args.append(cv)
    sql = f"""SELECT l.id FROM crm_leads l
              LEFT JOIN LATERAL (SELECT score FROM lead_screenings s WHERE s.lead_id = l.id ORDER BY s.id DESC LIMIT 1) sc ON TRUE
              WHERE {' AND '.join(where)} ORDER BY l.id DESC LIMIT %s"""
    args.append(lim)
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(sql, tuple(args))
        ids = [int(r["id"]) for r in cur.fetchall()]
        if ids:
            cur.execute("UPDATE crm_leads SET research_status = 'running', updated_at = NOW() WHERE id = ANY(%s)", (ids,))
        conn.commit()
    if ids:
        asyncio.create_task(run_batch_research(ids))
        await emit_event("lead", "research", "timeline", "run", f"已触发 {len(ids)} 家 ≥{min_score} 分客户深度背调")
    return {"queued": len(ids), "lead_ids": ids, "min_score": min_score}
