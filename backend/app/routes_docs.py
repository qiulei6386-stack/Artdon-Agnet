"""Technical documentation pipeline: STEP upload, machine assignment, worker queue, and Data Sheet PDF."""
import json
from pathlib import Path
import re
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from .auth import require_any_perm, require_perm, require_user, require_worker_token
from .config import settings
from .db import pool
from .events import emit_event
from .pdf_service import generate_datasheet_pdf

router = APIRouter(prefix="/api/v1", tags=["docs-workers"])
ALLOWED_EXT = {".step", ".stp", ".igs", ".iges", ".stl"}


class MachineReq(BaseModel):
    machine: str


class DocRejectReq(BaseModel):
    target: str = "ds"
    reason: str = "请调整后再提交审批"


class WorkerCompleteReq(BaseModel):
    job_type: str
    artifact: str
    specs: dict | None = None


class WorkerHeartbeatReq(BaseModel):
    worker_name: str
    capabilities: list[str] = ["blender", "freecad"]


@router.post("/docs/upload")
async def upload_cad(
    file: UploadFile = File(...),
    model_code: str = Form("TL-20"),
    machine: str = Form("办公室 M4 Max · 64GB"),
    user: dict = Depends(require_perm("agent_doc_upload")),
):
    orig = Path(file.filename or "model.step").name
    ext = Path(orig).suffix.lower()
    if ext not in ALLOWED_EXT:
        raise HTTPException(status_code=400, detail=f"不支持的文件格式 {ext}，仅允许 {', '.join(sorted(ALLOWED_EXT))}")
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", orig)
    up_dir = Path(settings.upload_dir)
    up_dir.mkdir(parents=True, exist_ok=True)
    content = await file.read()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO doc_jobs (model_code, filename, file_path, machine, render_status, cad_status, ds_status, approval_status)
                   VALUES (%s, %s, '', %s, 'queued', 'queued', 'waiting', 'pending') RETURNING *""",
                (model_code.strip() or "TL-20", safe_name, machine),
            )
            job = cur.fetchone()
            save_path = up_dir / f"job_{job['id']}_{safe_name}"
            save_path.write_bytes(content)
            cur.execute("UPDATE doc_jobs SET file_path = %s WHERE id = %s RETURNING *", (str(save_path), job["id"]))
            job = cur.fetchone()
        conn.commit()
    await emit_event("doc", "doc_job", job["id"], "info", f"已上传 {safe_name}（{len(content)} B），进入渲染与 CAD 队列")
    return job


@router.get("/docs")
def list_docs(user: dict = Depends(require_any_perm("view_docs_wf", "agent_doc_upload", "agent_doc_approve"))):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM doc_jobs ORDER BY id DESC LIMIT 100")
            return cur.fetchall()


@router.get("/docs/{doc_id}")
def get_doc(doc_id: int, user: dict = Depends(require_any_perm("view_docs_wf", "agent_doc_upload", "agent_doc_approve"))):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM doc_jobs WHERE id = %s", (doc_id,))
            row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Doc job not found")
    return row


@router.post("/docs/{doc_id}/assign-machine")
async def assign_machine(doc_id: int, req: MachineReq, user: dict = Depends(require_perm("agent_doc_upload"))):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE doc_jobs SET machine = %s, updated_at = NOW() WHERE id = %s RETURNING *", (req.machine, doc_id))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Doc job not found")
        conn.commit()
    await emit_event("doc", "doc_job", doc_id, "info", f"渲染机已改派至 {req.machine}")
    return row


@router.post("/docs/{doc_id}/approve")
async def approve_doc(doc_id: int, user: dict = Depends(require_any_perm("agent_doc_approve", "can_approve_quote"))):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM doc_jobs WHERE id = %s", (doc_id,))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Doc job not found")
            if row["render_status"] != "done" or row["cad_status"] != "done":
                raise HTTPException(status_code=400, detail="渲染与 CAD 两个分支均完成后才可审批归档")
            cur.execute("UPDATE doc_jobs SET approval_status = 'approved', ds_status = 'archived', updated_at = NOW() WHERE id = %s RETURNING *", (doc_id,))
            row = cur.fetchone()
            pdf_path = generate_datasheet_pdf(row)
            cur.execute("UPDATE doc_jobs SET pdf_path = %s WHERE id = %s RETURNING *", (pdf_path, doc_id))
            row = cur.fetchone()
        conn.commit()
    await emit_event("doc", "doc_job", doc_id, "done", f"{row['model_code']} Data Sheet v{row['version']} 审批通过并已生成 PDF")
    return row


@router.post("/docs/{doc_id}/reject")
async def reject_doc(doc_id: int, req: DocRejectReq, user: dict = Depends(require_any_perm("agent_doc_approve", "can_approve_quote"))):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM doc_jobs WHERE id = %s", (doc_id,))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Doc job not found")
            ver = int(row["version"]) + 1
            r_st = "queued" if req.target == "render" else row["render_status"]
            c_st = "queued" if req.target == "cad" else row["cad_status"]
            d_st = "waiting" if req.target in ("render", "cad") else "ready"
            cur.execute(
                """UPDATE doc_jobs SET version=%s, render_status=%s, cad_status=%s, ds_status=%s,
                   approval_status='pending', reject_reason=%s, updated_at=NOW() WHERE id=%s RETURNING *""",
                (ver, r_st, c_st, d_st, req.reason, doc_id),
            )
            row = cur.fetchone()
        conn.commit()
    await emit_event("doc", "doc_job", doc_id, "rev", f"{row['model_code']} 已退回（{req.target}）：{req.reason}")
    return row


@router.get("/docs/{doc_id}/pdf")
def download_doc_pdf(doc_id: int, user: dict = Depends(require_any_perm("view_docs_wf", "agent_doc_upload", "agent_doc_approve"))):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM doc_jobs WHERE id = %s", (doc_id,))
            row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Doc job not found")
    path = Path(row["pdf_path"]) if row["pdf_path"] else Path(generate_datasheet_pdf(row))
    if not path.exists():
        path = Path(generate_datasheet_pdf(row))
    return FileResponse(path, media_type="application/pdf", filename=f"{row['model_code']}_v{row['version']}_datasheet.pdf")


@router.post("/workers/heartbeat")
def worker_heartbeat(req: WorkerHeartbeatReq, _tok: str = Depends(require_worker_token)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO worker_heartbeats (worker_name, capabilities_json, last_seen)
                   VALUES (%s, %s::jsonb, NOW())
                   ON CONFLICT (worker_name) DO UPDATE SET capabilities_json = EXCLUDED.capabilities_json, last_seen = NOW()""",
                (req.worker_name, json.dumps(req.capabilities)),
            )
        conn.commit()
    return {"ok": True}


@router.get("/workers/jobs/next")
def worker_next_job(_tok: str = Depends(require_worker_token)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM doc_jobs WHERE render_status = 'queued' OR cad_status = 'queued' ORDER BY id ASC LIMIT 1"
            )
            row = cur.fetchone()
    if not row:
        return {"job": None}
    tasks = []
    if row["render_status"] == "queued":
        tasks.append("render")
    if row["cad_status"] == "queued":
        tasks.append("cad")
    return {"job": {"id": row["id"], "model_code": row["model_code"], "filename": row["filename"], "machine": row["machine"], "tasks": tasks}}


@router.post("/workers/jobs/{doc_id}/complete")
async def worker_complete_job(doc_id: int, req: WorkerCompleteReq, _tok: str = Depends(require_worker_token)):
    if req.job_type not in ("render", "cad"):
        raise HTTPException(status_code=400, detail="job_type must be render or cad")
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM doc_jobs WHERE id = %s", (doc_id,))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Doc job not found")
            if req.job_type == "render":
                cur.execute("UPDATE doc_jobs SET render_status = 'done', render_artifact = %s, updated_at = NOW() WHERE id = %s RETURNING *", (req.artifact, doc_id))
            else:
                specs = dict(row["specs_json"] or {})
                if req.specs:
                    specs.update(req.specs)
                cur.execute(
                    "UPDATE doc_jobs SET cad_status = 'done', cad_artifact = %s, specs_json = %s::jsonb, updated_at = NOW() WHERE id = %s RETURNING *",
                    (req.artifact, json.dumps(specs, ensure_ascii=False), doc_id),
                )
            row = cur.fetchone()
            if row["render_status"] == "done" and row["cad_status"] == "done":
                cur.execute("UPDATE doc_jobs SET ds_status = 'ready', updated_at = NOW() WHERE id = %s RETURNING *", (doc_id,))
                row = cur.fetchone()
                pdf_path = generate_datasheet_pdf(row)
                cur.execute("UPDATE doc_jobs SET pdf_path = %s WHERE id = %s RETURNING *", (pdf_path, doc_id))
                row = cur.fetchone()
        conn.commit()
    await emit_event("doc", "doc_job", doc_id, "done" if row["ds_status"] == "ready" else "info", f"Worker 完成 {req.job_type}：{row['model_code']}")
    return row
