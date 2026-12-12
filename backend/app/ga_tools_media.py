"""Image analysis, AI background removal, white-background & 3K upscale tools for GPT Agent."""
import io
import re
from typing import Any
from . import ga_files as F
from .ga_image import alpha_of, check_ai_cutout, check_cutout, remove_background, rgba_to_white, white_version
from .ga_llm import CapError, chat, config, image_part, image_request, mode_of


class ToolFailed(Exception):
    def __init__(self, status: str, message: str, retryable: bool = True):
        super().__init__(message)
        self.status, self.retryable = status, retryable


async def t_analyze_image(c: Any, a: dict) -> dict:
    row = c.file(a["file_id"])
    doc = F.read_document(row)
    out = {"name": row["name"], **doc.get("image", {}), "note": f"{row['name']}：{doc['image']['width']}×{doc['image']['height']}"}
    try:
        if mode_of("vision") == "real":
            res = await chat(c.owner, [{"role": "user", "content": [{"type": "text", "text": "Describe this product photo in one sentence: product type, background, any thin cables, labels or translucent parts."},
                                                                    image_part(F.data(row), row["mime"])]}], cap="vision", task=c.task["id"])
            out["vision"] = res["text"]
    except CapError as exc:
        out["vision_status"] = str(exc)
    return out


async def t_remove_background(c: Any, a: dict) -> dict:
    row = c.file(a["file_id"])
    raw = F.data(row)
    if not a.get("local_only"):
        try:
            if mode_of("image_edit") == "real":
                mdl = config("image_edit")["model"]
                png = await image_request(c.owner, "edit", "Remove the background completely, keeping only the main foreground subject intact with sharp natural edges on a transparent background.",
                                          image=raw, size="auto", bg="transparent", task=c.task["id"])
                chk = check_ai_cutout(png)
                if chk["ok"]:
                    art = c.artifact(row["name"].rsplit(".", 1)[0] + "-transparent.png", png, "cutout", "image/png", parent=row["id"], meta={"check": chk, "engine": f"OpenAI {mdl}"})
                    return {"file_id": art["id"], "check": chk, "note": f"AI 去背（{mdl}）：透明 {chk['transparent_pct']}%，尺寸 {chk['width']}×{chk['height']}", "files": [art["id"]]}
        except Exception:
            pass
    tol = float(a.get("tolerance", 16))
    png, _alpha, meta = remove_background(raw, tol_low=tol, tol_high=tol + 28)
    chk = check_cutout(raw, png)
    art = c.artifact(row["name"].rsplit(".", 1)[0] + "-transparent.png", png, "cutout", "image/png", parent=row["id"], meta={"check": chk, **meta, "engine": "本地前景蒙版（保留原像素）"})
    if not chk["ok"]:
        raise ToolFailed("quality", "去背检查未通过：" + "；".join(chk["problems"]), True)
    return {"file_id": art["id"], "check": chk, "note": f"透明 {chk['transparent_pct']}%，主体像素未改动，细线保留 {chk['dark_detail_kept_pct']}%", "files": [art["id"]]}


async def t_white_background(c: Any, a: dict) -> dict:
    orig = c.file(a["file_id"])
    cut_id = (c.outputs.get(a.get("cutout_step", "cutout")) or {}).get("file_id") or a.get("cutout_file_id")
    cut = c.file(cut_id)
    if str((cut.get("meta_json") or {}).get("engine") or "").startswith("OpenAI"):
        png, meta = rgba_to_white(F.data(cut))
    else:
        png, meta = white_version(F.data(orig), alpha_of(F.data(cut)), keep_shadow=bool(a.get("keep_shadow", True)))
    art = c.artifact(orig["name"].rsplit(".", 1)[0] + "-white.png", png, "white", "image/png", parent=cut["id"], meta=meta)
    return {"file_id": art["id"], "note": meta["note"] + "；引用上一张透明图，原图保留", "files": [art["id"]]}


async def t_edit_image(c: Any, a: dict) -> dict:
    row = c.file(a["file_id"])
    mdl = config("image_edit")["model"]
    png = await image_request(c.owner, "edit", a.get("prompt") or c.task["goal"], image=F.data(row), size="auto", bg="auto", task=c.task["id"])
    art = c.artifact(row["name"].rsplit(".", 1)[0] + "-edited.png", png, "image_edit", "image/png", parent=row["id"], meta={"engine": f"OpenAI {mdl}"})
    return {"file_id": art["id"], "note": f"AI 改图完成（{mdl}）", "files": [art["id"]]}


def gen_size(prompt: str) -> str:
    """横版（效果图、全景、横幅）1536×1024，竖版（海报、手机）1024×1536，其余方图。"""
    if re.search(r"竖|海报|手机|封面|portrait|poster", prompt, re.I):
        return "1024x1536"
    if re.search(r"横|宽屏|全景|效果图|大平层|客厅|餐厅|空间|banner|landscape|wide|interior", prompt, re.I):
        return "1536x1024"
    return "1024x1024"


async def t_generate_image(c: Any, a: dict) -> dict:
    from .ga_imgprompt import compose
    raw, mdl = a.get("prompt") or c.task["goal"], config("image_generate")["model"]
    if a.get("final"):  # 对话里的 GPT 已经结合上下文写好了完整描述
        prompt, base = raw, raw
    else:
        prompt, base = await compose(c.task, raw)  # 「重新生成图片」这类追问会接上前面的画面描述
    size = a.get("size") or (gen_size(base) if gen_size(base) != "1024x1024" else gen_size(prompt))
    if mode_of("image_generate") == "sample":  # 本地没有配置 API Key：生成一张标明「测试样例」的占位图，流程照常走完
        from PIL import Image, ImageDraw
        w, h = (int(x) for x in size.split("x"))
        im = Image.new("RGB", (w, h), (52, 58, 74))
        ImageDraw.Draw(im).text((40, 40), "LOCAL SAMPLE - not a real AI image\n" + prompt[:80].encode("ascii", "ignore").decode(), fill=(230, 230, 240))
        buf = io.BytesIO()
        im.save(buf, "PNG")
        art = c.artifact("generated-image-sample.png", buf.getvalue(), "image_gen", "image/png", meta={"engine": "本地测试样例", "sample": True, "prompt": prompt})
        return {"file_id": art["id"], "note": f"本地测试样例（未配置真实生图模型）· {size} · 画面：{prompt[:120]}", "files": [art["id"]], "prompt": prompt}
    png = await image_request(c.owner, "generate", prompt, size=size, bg="auto", task=c.task["id"])
    art = c.artifact("generated-image.png", png, "image_gen", "image/png", meta={"engine": f"OpenAI {mdl}", "size": size, "prompt": prompt})
    return {"file_id": art["id"], "note": f"AI 生成图片完成（{mdl} · {size}）· 画面：{prompt[:160]}", "files": [art["id"]], "prompt": prompt}


async def t_upscale_image(c: Any, a: dict) -> dict:
    from PIL import Image
    row = c.file(a["file_id"])
    raw = F.data(row)
    bg = "transparent" if Image.open(io.BytesIO(raw)).mode in ("RGBA", "LA") else "auto"
    mdl = config("image_edit")["model"]
    png = await image_request(c.owner, "edit", "Upscale to ultra-high-definition 3K clarity with sharp edges and preserve exact subject and transparency.",
                              image=raw, size="auto", bg=bg, quality="high", hd=True, task=c.task["id"])
    im = Image.open(io.BytesIO(png))
    art = c.artifact(row["name"].rsplit(".", 1)[0] + "-HD.png", png, "upscale", "image/png", parent=row["id"],
                     meta={"engine": f"OpenAI {mdl} (3K HD)", "width": im.width, "height": im.height, "hd": True})
    return {"file_id": art["id"], "note": f"AI 超清放大（{im.width}×{im.height} · {mdl}）", "files": [art["id"]]}
