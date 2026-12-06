"""API routes for Step 2 Deep Customer Due-Diligence Research & PDF Dossiers."""
import asyncio
from pathlib import Path
import re
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from .auth import require_user
from .config import settings
from .db import pool
from .dossier_pdf import generate_lead_dossier_pdf
from .lead_research import run_batch_research, run_deep_research

router = APIRouter(prefix="/api/v1", tags=["lead-research"])


@router.post("/leads/{lead_id}/research")
async def trigger_lead_research(lead_id: int, user: dict = Depends(require_user)):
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
async def trigger_pending_research(user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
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


@router.get("/leads/{lead_id}/research")
def get_lead_research(lead_id: int, user: dict = Depends(require_user)):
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


@router.get("/leads/{lead_id}/research/image/{name}")
def get_lead_research_image(lead_id: int, name: str, user: dict = Depends(require_user)):
    """One product / project photo collected during research (JPEG thumbnail)."""
    if not re.fullmatch(r"[cpg]\d{1,3}\.jpg", name):
        raise HTTPException(status_code=404, detail="Image not found")
    path = Path(settings.pdf_dir) / "dossier_img" / f"lead_{lead_id}" / name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Image not found")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


@router.get("/leads/{lead_id}/dossier.pdf")
def download_lead_dossier_pdf(lead_id: int, user: dict = Depends(require_user)):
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
