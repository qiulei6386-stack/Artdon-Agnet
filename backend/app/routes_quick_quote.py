"""Quick-Quote API router: multi-screenshot parse, component search, inline edit, GZ review submit, PDF/Excel + email."""
from __future__ import annotations

import re
from typing import Any
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .auth import require_any_perm, require_perm, require_user
from .gz_bridge_client import BridgeError, resolve_bridge_actor
from .gz_quote_store import search_components
from .wf_quick_quote import (
    QUICK_IMG_DIR,
    finalize_quick_quote_after_review,
    list_quick_quotes,
    parse_quick_quote_screenshots,
    regenerate_quick_quote_email,
    submit_quick_quote_to_gz,
    update_quick_quote,
)
from .wf_quote_store import get_quotation
from .wf_quote_sync import verify_gz_quote_record

router = APIRouter(prefix="/api/v1/quick-quote", tags=["quick-quote"])
_ALLOWED_MIMES = {"image/png", "image/jpeg", "image/jpg", "image/webp"}
_SAFE_IMG_RE = re.compile(r"\A[a-zA-Z0-9._-]+\.(?:png|jpg|jpeg|webp)\Z")


class QuickFinalizeReq(BaseModel):
    email_language: str = "en"
    to_email: str = ""
    cc_emails: str = ""
    account_id: str = "legacy-1"
    email_brief: str = ""
    force_confirm: bool = False


class QuickRegenEmailReq(BaseModel):
    language: str = "en"
    to_email: str = ""
    cc_emails: str = ""
    account_id: str = "legacy-1"
    email_brief: str = ""


class QuickSubmitReq(BaseModel):
    note: str = ""


def _actor(user: dict[str, Any]) -> str:
    return str(user.get("sub") or user.get("username") or "admin")


@router.post("/parse")
async def api_qq_parse(
    files: list[UploadFile] = File(...),
    instruction: str = Form(default=""),
    customer_id: int | None = Form(default=None),
    customer_code: str = Form(default=""),
    customer_name: str = Form(default=""),
    currency: str = Form(default=""),
    customer_level: str = Form(default=""),
    qty: int | None = Form(default=None),
    pricing_mode: str = Form(default="level"),
    multiplier: float | None = Form(default=None),
    user: dict = Depends(require_perm("agent_quote_create")),
):
    blobs: list[tuple[str, str, bytes]] = []
    for f in files[:8]:
        mime = (f.content_type or "image/png").split(";")[0].strip().lower()
        if mime == "image/jpg":
            mime = "image/jpeg"
        if mime not in _ALLOWED_MIMES:
            raise HTTPException(status_code=400, detail=f"不支持的图片类型：{mime}")
        raw = await f.read()
        if not raw or len(raw) > 10 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="单张图片须在 1B~10MB 之间")
        blobs.append((f.filename or "shot.png", mime, raw))
    try:
        return await parse_quick_quote_screenshots(
            blobs, instruction, _actor(user),
            customer_id=customer_id, customer_code=customer_code, customer_name=customer_name,
            currency=currency, customer_level=customer_level, qty=qty,
            pricing_mode=pricing_mode, multiplier=multiplier,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"快速报价解析异常: {exc}")


@router.get("/img/{filename}")
def api_qq_img(filename: str):
    if not _SAFE_IMG_RE.match(filename):
        raise HTTPException(status_code=404, detail="Invalid image name")
    p = (QUICK_IMG_DIR / filename).resolve()
    if p.parent != QUICK_IMG_DIR.resolve() or not p.is_file():
        raise HTTPException(status_code=404, detail="Image not found")
    return FileResponse(p, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


@router.get("/components")
def api_qq_components(
    slot: str = Query(default="led"),
    q: str = Query(default=""),
    user: dict = Depends(require_any_perm("view_quotation", "agent_quote_create", "agent_quote_submit", "can_approve_quote")),
):
    s = slot if slot in ("led", "driver", "optic", "connector") else "led"
    return {"items": search_components(s, q, limit=15)}


@router.get("/list")
def api_qq_list(limit: int = Query(default=30, ge=1, le=100), user: dict = Depends(require_any_perm("view_quotation", "agent_quote_create", "agent_quote_submit", "can_approve_quote"))):
    return {"quotes": list_quick_quotes(limit)}


@router.get("/{quote_id}")
def api_qq_get(quote_id: int, user: dict = Depends(require_any_perm("view_quotation", "agent_quote_create", "agent_quote_submit", "can_approve_quote"))):
    q = get_quotation(quote_id)
    if not q:
        raise HTTPException(status_code=404, detail="报价单不存在")
    from .wf_email_store import list_email_tasks
    return {"quote": q, "emails": list_email_tasks(quote_id=quote_id, limit=10)}


@router.patch("/{quote_id}")
def api_qq_patch(quote_id: int, body: dict[str, Any], user: dict = Depends(require_perm("agent_quote_create"))):
    try:
        upd = update_quick_quote(quote_id, body, _actor(user))
        return {"ok": True, "quote": upd}
    except ValueError as exc:
        raise HTTPException(status_code=400 if "不存在" in str(exc) else 409, detail=str(exc))


@router.post("/{quote_id}/submit-gz")
async def api_qq_submit_gz(quote_id: int, req: QuickSubmitReq | None = None, user: dict = Depends(require_perm("agent_quote_submit"))):
    try:
        return await submit_quick_quote_to_gz(quote_id, _actor(user), note=(req.note if req else ""))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except BridgeError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("/{quote_id}/gz-review-status")
async def api_qq_gz_status(quote_id: int, user: dict = Depends(require_any_perm("view_quotation", "agent_quote_create", "agent_quote_submit", "can_approve_quote"))):
    try:
        return await verify_gz_quote_record(quote_id, resolve_bridge_actor(user))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except BridgeError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("/{quote_id}/finalize")
async def api_qq_finalize(quote_id: int, req: QuickFinalizeReq | None = None, user: dict = Depends(require_any_perm("agent_quote_submit", "can_approve_quote"))):
    r = req or QuickFinalizeReq()
    try:
        return await finalize_quick_quote_after_review(
            quote_id, _actor(user),
            email_language=r.email_language, to_email=r.to_email, cc_emails=r.cc_emails,
            account_id=r.account_id, email_brief=r.email_brief, force_confirm=r.force_confirm,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except BridgeError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("/{quote_id}/regen-email")
async def api_qq_regen_email(quote_id: int, req: QuickRegenEmailReq, user: dict = Depends(require_perm("agent_wf_email_draft"))):
    try:
        return await regenerate_quick_quote_email(
            quote_id, _actor(user),
            language=req.language, to_email=req.to_email, cc_emails=req.cc_emails,
            account_id=req.account_id, email_brief=req.email_brief,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except BridgeError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
