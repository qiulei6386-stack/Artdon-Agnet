"""API routes for Step 2 Deep Customer Due-Diligence Research & PDF Dossiers."""
import asyncio
from pathlib import Path
import re
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from .auth import require_perm, require_user, require_any_perm
from .config import settings
from .country_scope import allowed_country_variants, assert_lead_allowed
from .db import pool
from .dossier_pdf import generate_lead_dossier_pdf
from .events import emit_event
from .lead_research import run_batch_research, run_deep_research
from .research_live import list_live
from .social_intel_service import refresh_lead_social_intel
from .streetview_service import refresh_lead_streetview

router = APIRouter(prefix="/api/v1", tags=["lead-research"])


@router.post("/leads/{lead_id}/research")
async def trigger_lead_research(lead_id: int, user: dict = Depends(require_perm("can_run_research"))):
    assert_lead_allowed(user, lead_id)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, name FROM crm_leads WHERE id = %s", (lead_id,))
            lead = cur.fetchone()
            if not lead:
                raise HTTPException(status_code=404, detail="Lead not found")
            cur.execute("UPDATE crm_leads SET research_status = 'running', updated_at = NOW() WHERE id = %s", (lead_id,))
        conn.commit()
    asyncio.create_task(run_deep_research(lead_id))
    return {"lead_id": lead_id, "research_status": "running"}


@router.post("/leads/research-pending")
async def trigger_pending_research(user: dict = Depends(require_perm("can_run_research"))):
    cv = allowed_country_variants(user)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            if cv:
                cur.execute(
                    """SELECT id FROM crm_leads
                       WHERE research_status IN ('pending', 'failed') AND status <> 'dropped'
                         AND LOWER(TRIM(country)) = ANY(%s)
                       ORDER BY id ASC LIMIT 15""",
                    (cv,),
                )
            else:
                cur.execute(
                    """SELECT id FROM crm_leads
                       WHERE research_status IN ('pending', 'failed') AND status <> 'dropped'
                       ORDER BY id ASC LIMIT 15"""
                )
            ids = [int(r["id"]) for r in cur.fetchall()]
            if ids:
                cur.execute("UPDATE crm_leads SET research_status = 'running', updated_at = NOW() WHERE id = ANY(%s)", (ids,))
        conn.commit()
    if ids:
        asyncio.create_task(run_batch_research(ids))
    return {"queued": len(ids), "lead_ids": ids}


class ScoreResearchReq(BaseModel):
    min_score: int = 75
    include_unscored: bool = False
    rerun_stale: bool = False
    limit: int = 8


@router.post("/leads/research-by-score")
async def trigger_research_by_score(req: ScoreResearchReq, user: dict = Depends(require_perm("can_run_research"))):
    min_score = max(0, min(100, int(req.min_score)))
    lim = max(1, min(15, int(req.limit)))
    score_expr = """GREATEST(
        COALESCE(sc.score, 0),
        COALESCE(
            NULLIF(l.research_json->>'fit_score','')::int,
            NULLIF(l.profile_json->'fit_score'->>'v','')::int,
            CASE WHEN l.profile_json->'fit_grade'->>'v' = 'A' THEN 88 ELSE 0 END
        )
    )"""
    cv = allowed_country_variants(user)
    c_sql = " AND LOWER(TRIM(l.country)) = ANY(%s)" if cv else ""
    with pool.connection() as conn:
        with conn.cursor() as cur:
            if req.rerun_stale:
                cur.execute(
                    f"""SELECT l.id FROM crm_leads l
                        LEFT JOIN LATERAL (SELECT score FROM lead_screenings s WHERE s.lead_id = l.id ORDER BY s.id DESC LIMIT 1) sc ON TRUE
                        WHERE l.research_status = 'done' AND l.status <> 'dropped'
                          AND {score_expr} >= %s{c_sql}
                          AND (NOT (l.research_json ? 'gallery') OR l.researched_at IS NULL OR l.researched_at < NOW() - INTERVAL '7 days')
                        ORDER BY {score_expr} DESC, l.id ASC LIMIT %s""",
                    (min_score, cv, lim) if cv else (min_score, lim),
                )
            else:
                cur.execute(
                    f"""SELECT l.id FROM crm_leads l
                        LEFT JOIN LATERAL (SELECT score FROM lead_screenings s WHERE s.lead_id = l.id ORDER BY s.id DESC LIMIT 1) sc ON TRUE
                        WHERE l.research_status IN ('pending', 'failed') AND l.status <> 'dropped'
                          AND ({score_expr} >= %s OR (%s AND {score_expr} = 0)){c_sql}
                        ORDER BY {score_expr} DESC, l.id ASC LIMIT %s""",
                    (min_score, req.include_unscored, cv, lim) if cv else (min_score, req.include_unscored, lim),
                )
            ids = [int(r["id"]) for r in cur.fetchall()]
            if ids:
                cur.execute("UPDATE crm_leads SET research_status = 'running', updated_at = NOW() WHERE id = ANY(%s)", (ids,))
        conn.commit()
    if ids:
        asyncio.create_task(run_batch_research(ids))
        label = f"重跑 ≥{min_score} 分旧报告" if req.rerun_stale else f"手动触发 ≥{min_score} 分背调"
        await emit_event("lead", "research", "manual", "run", f"{label}：已启动 {len(ids)} 家客户深度背调")
    return {"queued": len(ids), "lead_ids": ids, "min_score": min_score}


@router.get("/research/active")
def get_active_research(user: dict = Depends(require_any_perm("view_research", "can_run_research"))):
    act = list_live()
    cv = allowed_country_variants(user)
    if cv and act:
        ids = [int(k) for k in act if str(k).isdigit()]
        with pool.connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT id FROM crm_leads WHERE id = ANY(%s) AND LOWER(TRIM(country)) = ANY(%s)", (ids, cv))
            ok = {str(r["id"]) for r in cur.fetchall()}
        act = {k: v for k, v in act.items() if k in ok}
    return {"active": act}


@router.get("/leads/{lead_id}/research")
def get_lead_research(lead_id: int, user: dict = Depends(require_any_perm("view_research", "can_run_research"))):
    assert_lead_allowed(user, lead_id)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT id, name, country, city, domain, email, phone, status, in_crm,
                          research_status, research_json, dossier_pdf_path, researched_at
                   FROM crm_leads WHERE id = %s""",
                (lead_id,),
            )
            row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Lead not found")
    pdf_path = row.get("dossier_pdf_path") or ""
    row["has_pdf"] = bool(pdf_path and Path(pdf_path).exists()) or bool((row.get("research_json") or {}).get("executive_summary"))
    return row


@router.post("/leads/{lead_id}/research/streetview")
async def trigger_lead_streetview(lead_id: int, user: dict = Depends(require_perm("can_run_research"))):
    assert_lead_allowed(user, lead_id)
    try:
        return await refresh_lead_streetview(lead_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Lead not found")


@router.post("/leads/{lead_id}/research/enrich-intel")
async def trigger_lead_social_intel(lead_id: int, user: dict = Depends(require_perm("can_run_research"))):
    assert_lead_allowed(user, lead_id)
    try:
        return await refresh_lead_social_intel(lead_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Lead not found")


@router.get("/leads/{lead_id}/research/image/{name}")
def get_lead_research_image(lead_id: int, name: str, user: dict = Depends(require_any_perm("view_research", "can_run_research"))):
    """One product / project / Google Street View photo collected during research (JPEG thumbnail)."""
    assert_lead_allowed(user, lead_id)
    if not re.fullmatch(r"(?:[cpg]|sv|gp|gm)\d{1,3}\.jpg", name):
        raise HTTPException(status_code=404, detail="Image not found")
    path = Path(settings.pdf_dir) / "dossier_img" / f"lead_{lead_id}" / name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Image not found")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


@router.get("/leads/{lead_id}/dossier.pdf")
def download_lead_dossier_pdf(lead_id: int, user: dict = Depends(require_any_perm("view_research", "can_run_research"))):
    assert_lead_allowed(user, lead_id)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM crm_leads WHERE id = %s", (lead_id,))
            lead = cur.fetchone()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    pdf_path = lead.get("dossier_pdf_path") or ""
    if not pdf_path or not Path(pdf_path).exists():
        res_json = lead.get("research_json") or {}
        if not res_json.get("executive_summary"):
            raise HTTPException(status_code=404, detail="Dossier PDF 尚未生成，请先执行深度背调")
        pdf_path = generate_lead_dossier_pdf(lead, res_json)
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE crm_leads SET dossier_pdf_path = %s WHERE id = %s", (pdf_path, lead_id))
            conn.commit()

    return FileResponse(
        pdf_path,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="artdon_dossier_lead_{lead_id}.pdf"', "Cache-Control": "no-store"},
    )
