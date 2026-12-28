"""FastAPI routes for the dedicated PPT Agent: themes, custom .pptx masters, source uploads, generation & download."""
import asyncio
import json
from pathlib import Path
from typing import Any
from urllib.parse import quote
from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel
from . import ga_files as F
from .auth import require_perm, require_user, require_any_perm
from .db import pool
from .events import emit_event
from .ppt_planner import plan_ppt
from .ppt_renderer import render_pptx
from .ppt_templates import BUILTIN_THEMES, delete_template, get_template, list_templates, ppt_root, save_template

router = APIRouter(prefix="/api/v1/ppt", tags=["ppt-agent"])


class GenerateReq(BaseModel):
    title: str = ""
    prompt: str = ""
    file_ids: list[int] = []
    lead_id: int | None = None
    include_lead_images: bool = True
    theme_key: str = "obsidian_gold"
    template_id: int | None = None
    provider: str = "auto"
    language: str = "zh"
    slide_count: int = 0


class RegenerateReq(BaseModel):
    theme_key: str | None = None
    template_id: int | None = None
    outline: dict[str, Any] | None = None


def _deck_pub(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    out.pop("file_path", None)
    for k in ("created_at", "updated_at"):
        if out.get(k):
            out[k] = out[k].isoformat()
    return out


@router.get("/meta")
def ppt_meta(user: dict = Depends(require_any_perm("view_gpt_ppt", "agent_ppt_generate"))):
    owner = str(user["sub"])
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT provider, display_name, default_model, (api_key <> '') AS has_key FROM llm_providers WHERE provider IN ('gemini', 'openai')")
            provs = cur.fetchall()
    return {"themes": list(BUILTIN_THEMES.values()), "templates": list_templates(owner), "providers": provs}


@router.post("/templates")
async def upload_template(file: UploadFile = File(...), name: str = Form(""), description: str = Form(""), user: dict = Depends(require_perm("agent_ppt_generate"))):
    owner = str(user["sub"])
    raw = await file.read()
    if len(raw) > 20 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="母版文件不能超过 20 MB")
    fn = (file.filename or "template.pptx").strip()
    if not fn.lower().endswith(".pptx"):
        raise HTTPException(status_code=400, detail="仅支持 .pptx 格式母版文件")
    try:
        row = save_template(owner, name.strip() or Path(fn).stem, description.strip(), fn, raw)
        row.pop("file_path", None)
        return row
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"母版解析失败：{exc}")


@router.delete("/templates/{tpl_id}")
def remove_template(tpl_id: int, user: dict = Depends(require_perm("agent_ppt_generate"))):
    if not delete_template(str(user["sub"]), tpl_id):
        raise HTTPException(status_code=404, detail="母版不存在")
    return {"ok": True}


@router.post("/upload")
async def upload_source(file: UploadFile = File(...), user: dict = Depends(require_perm("agent_ppt_generate"))):
    owner = str(user["sub"])
    raw = await file.read()
    try:
        row = F.save(owner, file.filename or "upload", raw, "ppt_input", mime=file.content_type or "")
        F.read_document(row)
        return F.public(row)
    except F.FileProblem as exc:
        try:
            Path(row["path"]).unlink(missing_ok=True)
        except Exception:
            pass
        raise HTTPException(status_code=400, detail=str(exc))


async def _run_generate(deck_id: int, owner: str, req: GenerateReq) -> None:
    try:
        await emit_event("lead", "ppt", deck_id, "run", f"PPT #{deck_id} 开始策划大纲与排版")
        res = await plan_ppt(owner, req.prompt, req.file_ids, req.lead_id, req.include_lead_images,
                             provider_pref=req.provider, language=req.language, slide_count=req.slide_count)
        outline, images = res["outline"], res["images"]
        tpl = get_template(owner, req.template_id) if req.template_id else None
        raw_bytes = render_pptx(outline, images, theme_key=req.theme_key, template_path=tpl["file_path"] if tpl else "")
        title = req.title.strip() or outline.get("deck_title") or f"Artdon-PPT-{deck_id}"
        safe_title = "".join(ch for ch in title if ch not in '\\/:*?"<>|\r\n')[:60] or f"deck_{deck_id}"
        out_path = ppt_root(owner) / f"deck_{deck_id}.pptx"
        out_path.write_bytes(raw_bytes)
        if res.get("fallback_reason"):
            outline["fallback_reason"] = res["fallback_reason"]
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """UPDATE ppt_decks SET title=%s, status='done', provider=%s, model=%s, slide_count=%s,
                           outline_json=%s::jsonb, image_map_json=%s::jsonb, file_path=%s, file_name=%s, updated_at=NOW()
                       WHERE id=%s""",
                    (title[:90], res["provider"], res["model"], len(outline.get("slides") or []),
                     json.dumps(outline, ensure_ascii=False), json.dumps(images, ensure_ascii=False),
                     str(out_path), f"{safe_title}.pptx", deck_id),
                )
            conn.commit()
        await emit_event("lead", "ppt", deck_id, "done", f"PPT「{title}」已生成（{len(outline.get('slides') or [])} 页）")
    except Exception as exc:
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE ppt_decks SET status='failed', error=%s, updated_at=NOW() WHERE id=%s", (str(exc)[:300], deck_id))
            conn.commit()
        await emit_event("lead", "ppt", deck_id, "fail", f"PPT #{deck_id} 生成失败：{str(exc)[:100]}")


@router.post("/generate")
async def generate_ppt(req: GenerateReq, user: dict = Depends(require_perm("agent_ppt_generate"))):
    owner = str(user["sub"])
    for fid in req.file_ids:
        try:
            F.get(owner, int(fid))
        except PermissionError:
            raise HTTPException(status_code=404, detail=f"素材文件 #{fid} 不存在或无权访问")
    if not req.prompt.strip() and not req.file_ids and not req.lead_id:
        raise HTTPException(status_code=400, detail="请至少输入文字说明、上传素材文件/图片，或带入当前客户")
    if req.template_id and not get_template(owner, req.template_id):
        raise HTTPException(status_code=404, detail="所选母版不存在")
    init_title = req.title.strip() or (req.prompt.strip().splitlines()[0][:40] if req.prompt.strip() else "新 PPT 方案")
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO ppt_decks (owner, title, prompt, theme_key, template_id, provider, language, lead_id, status, input_file_ids_json)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'running',%s::jsonb) RETURNING *""",
                (owner, init_title, req.prompt, req.theme_key, req.template_id, req.provider, req.language, req.lead_id, json.dumps(req.file_ids)),
            )
            row = cur.fetchone()
        conn.commit()
    asyncio.create_task(_run_generate(int(row["id"]), owner, req))
    return _deck_pub(row)


@router.post("/decks/{deck_id}/regenerate")
def regenerate_ppt(deck_id: int, req: RegenerateReq, user: dict = Depends(require_perm("agent_ppt_generate"))):
    owner = str(user["sub"])
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM ppt_decks WHERE id=%s AND owner=%s", (deck_id, owner))
            deck = cur.fetchone()
    if not deck:
        raise HTTPException(status_code=404, detail="PPT 记录不存在")
    theme_key = req.theme_key or deck["theme_key"]
    tpl_id = req.template_id if "template_id" in req.model_fields_set else deck["template_id"]
    tpl = get_template(owner, tpl_id) if tpl_id else None
    outline = req.outline or deck["outline_json"]
    images = deck["image_map_json"] or []
    raw_bytes = render_pptx(outline, images, theme_key=theme_key, template_path=tpl["file_path"] if tpl else "")
    out_path = Path(deck["file_path"]) if deck.get("file_path") else (ppt_root(owner) / f"deck_{deck_id}.pptx")
    out_path.write_bytes(raw_bytes)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE ppt_decks SET theme_key=%s, template_id=%s, outline_json=%s::jsonb, slide_count=%s,
                       file_path=%s, status='done', updated_at=NOW() WHERE id=%s RETURNING *""",
                (theme_key, tpl_id, json.dumps(outline, ensure_ascii=False), len(outline.get("slides") or []), str(out_path), deck_id),
            )
            updated = cur.fetchone()
        conn.commit()
    return _deck_pub(updated)


@router.get("/decks")
def list_decks(user: dict = Depends(require_any_perm("view_gpt_ppt", "agent_ppt_generate"))):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM ppt_decks WHERE owner=%s ORDER BY id DESC LIMIT 30", (str(user["sub"]),))
            return [_deck_pub(r) for r in cur.fetchall()]


@router.get("/decks/{deck_id}")
def get_deck(deck_id: int, user: dict = Depends(require_any_perm("view_gpt_ppt", "agent_ppt_generate"))):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM ppt_decks WHERE id=%s AND owner=%s", (deck_id, str(user["sub"])))
            row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="PPT 记录不存在")
    return _deck_pub(row)


@router.get("/decks/{deck_id}/download")
def download_deck(deck_id: int, user: dict = Depends(require_any_perm("view_gpt_ppt", "agent_ppt_generate"))):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM ppt_decks WHERE id=%s AND owner=%s", (deck_id, str(user["sub"])))
            row = cur.fetchone()
    if not row or not row.get("file_path") or not Path(row["file_path"]).is_file():
        raise HTTPException(status_code=404, detail="PPT 文件尚未生成或已删除")
    raw = Path(row["file_path"]).read_bytes()
    fn = row.get("file_name") or f"Artdon-PPT-{deck_id}.pptx"
    return Response(
        content=raw,
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(fn)}"},
    )


@router.delete("/decks/{deck_id}")
def delete_deck(deck_id: int, user: dict = Depends(require_perm("agent_ppt_generate"))):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM ppt_decks WHERE id=%s AND owner=%s RETURNING file_path", (deck_id, str(user["sub"])))
            row = cur.fetchone()
        conn.commit()
    if not row:
        raise HTTPException(status_code=404, detail="PPT 记录不存在")
    try:
        if row.get("file_path"):
            Path(row["file_path"]).unlink(missing_ok=True)
    except Exception:
        pass
    return {"ok": True}
