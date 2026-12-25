"""Media upscale & enhancement endpoint for GPT Agent image artifacts."""
import io
from fastapi import APIRouter, Depends, HTTPException
from PIL import Image
from . import ga_files as F
from .auth import require_perm
from .ga_llm import CapError, config, image_request

router = APIRouter(prefix="/api/v1/agent", tags=["gpt-agent-media"])


@router.post("/files/{fid}/upscale")
async def upscale_agent_file(fid: int, user: dict = Depends(require_perm("agent_gpt_media"))):
    owner = str(user.get("sub"))
    try:
        row = F.get(owner, fid)
    except PermissionError:
        raise HTTPException(status_code=404, detail="文件不存在或无权访问")
    if not str(row.get("mime") or "").startswith("image/"):
        raise HTTPException(status_code=400, detail="仅支持对图片执行超清放大")
    raw = F.data(row)
    im_in = Image.open(io.BytesIO(raw))
    bg = "transparent" if im_in.mode in ("RGBA", "LA") else "auto"
    prompt = (
        "Upscale and enhance this image to ultra-high-definition 3K clarity with crisp fine details, "
        "clean sharp edges, natural lighting, and zero artifacts. Keep the exact same subject, composition, "
        "colors, and transparency."
    )
    try:
        png = await image_request(owner, "edit", prompt, image=raw, size="auto", bg=bg, quality="high", hd=True, task=row.get("task_id"))
    except CapError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    im_out = Image.open(io.BytesIO(png))
    mdl = config("image_edit")["model"]
    base = row["name"].rsplit(".", 1)[0]
    if base.endswith("-HD"):
        base = base[:-3]
    saved = F.save(
        owner,
        f"{base}-HD.png",
        png,
        "artifact",
        mime="image/png",
        deliverable_key=row.get("deliverable_key") or "upscale",
        parent=row["id"],
        task_id=row.get("task_id"),
        conv=row.get("conversation_id"),
        meta={"engine": f"OpenAI {mdl} (3K HD)", "width": im_out.width, "height": im_out.height, "hd": True},
    )
    return {"ok": True, "file": F.public(saved)}
