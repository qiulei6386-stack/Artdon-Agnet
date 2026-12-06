"""Generate crisp PNG visual specification & showcase cards for outreach emails."""
from io import BytesIO
from pathlib import Path
import time
from typing import Any
import httpx
from PIL import Image, ImageDraw, ImageFont
from .config import settings

_FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
_FONT_REG = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    path = _FONT_BOLD if bold else _FONT_REG
    try:
        if Path(path).exists():
            return ImageFont.truetype(path, size=size)
    except Exception:
        pass
    return ImageFont.load_default()


def _hex_rgb(code: str, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
    s = (code or "").lstrip("#")
    if len(s) == 6:
        try:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
        except ValueError:
            pass
    return fallback


def _fit_text(text: str, max_chars: int) -> str:
    s = " ".join(str(text or "").split())
    return s if len(s) <= max_chars else (s[: max(1, max_chars - 1)] + "…")


async def _fetch_thumbs(products: list[dict[str, Any]], project: dict[str, Any] | None) -> list[Image.Image | None]:
    urls = [str(p.get("image_url") or p.get("scene_image_url") or "") for p in products[:3]]
    if project and project.get("image_url"):
        urls.append(str(project["image_url"]))

    async def get_one(c: httpx.AsyncClient, url: str) -> Image.Image | None:
        if not url.startswith("http"):
            return None
        try:
            r = await c.get(url)
            if r.status_code >= 400 or not r.content:
                return None
            with Image.open(BytesIO(r.content)) as im:
                return im.convert("RGB")
        except Exception:
            return None

    async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
        out: list[Image.Image | None] = []
        for u in urls:
            out.append(await get_one(client, u))
        return out


def _paste_contain(canvas: Image.Image, img: Image.Image | None, box: tuple[int, int, int, int], bg: tuple[int, int, int]) -> None:
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    draw = ImageDraw.Draw(canvas)
    draw.rectangle([x0, y0, x1, y1], fill=bg, outline=(226, 232, 240), width=1)
    if not img:
        draw.text((x0 + 18, y0 + h // 2 - 6), "Artdon Fixture", fill=(148, 163, 184), font=_font(11))
        return
    im = img.copy()
    im.thumbnail((w - 14, h - 14), Image.Resampling.LANCZOS)
    px = x0 + (w - im.width) // 2
    py = y0 + (h - im.height) // 2
    canvas.paste(im, (px, py))


async def generate_outreach_card_png(
    lead: dict[str, Any], products: list[dict[str, Any]], projects: list[dict[str, Any]], template: dict[str, Any]
) -> str:
    """Render a 680px wide PNG spec-matrix & product-showcase card and return its local path."""
    out_dir = Path(settings.pdf_dir) / "outreach_img"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"card_lead_{lead['id']}_{int(time.time())}.png"

    design = template.get("design_json") or {}
    hdr_rgb = _hex_rgb(design.get("header_bg", "#0f172a"), (15, 23, 42))
    acc_rgb = _hex_rgb(design.get("accent", "#2563eb"), (37, 99, 235))
    wk = str(template.get("week_key") or "WEEKLY")
    prods = products[:3]
    cols = [str(c) for c in (design.get("table_columns") or ["Power", "CCT", "CRI", "Beam Angle", "Dimming"])[:5]]
    thumbs = await _fetch_thumbs(prods, projects[0] if projects else None)

    W = 680
    table_rows = max(1, len(prods))
    H = 315 + 34 + table_rows * 34 + 62
    canvas = Image.new("RGB", (W, H), (255, 255, 255))
    draw = ImageDraw.Draw(canvas)

    # Top architectural banner
    draw.rectangle([0, 0, W, 86], fill=hdr_rgb)
    draw.rectangle([0, 82, W, 86], fill=acc_rgb)
    draw.text((24, 16), _fit_text(design.get("badge_text") or "ARTDON ARCHITECTURAL SPEC CARD", 48), fill=(148, 163, 184), font=_font(10, True))
    draw.text((24, 34), _fit_text(design.get("card_headline") or "TAILORED LIGHTING SELECTION", 44), fill=(255, 255, 255), font=_font(17, True))
    draw.text((24, 60), _fit_text(f"Prepared for {lead.get('name', '')} ({lead.get('country', '')})  |  {wk}", 74), fill=(203, 213, 225), font=_font(11))

    # 3-up product visual cards
    card_y0, card_y1 = 104, 294
    slot_w = 200
    gap = 16
    for i in range(3):
        x0 = 24 + i * (slot_w + gap)
        x1 = x0 + slot_w
        draw.rectangle([x0, card_y0, x1, card_y1], fill=(248, 250, 252), outline=(226, 232, 240), width=1)
        if i < len(prods):
            p = prods[i]
            _paste_contain(canvas, thumbs[i] if i < len(thumbs) else None, (x0 + 8, card_y0 + 8, x1 - 8, card_y0 + 132), (255, 255, 255))
            cat = str(p.get("category") or "FIXTURE").replace("-", " ").upper()
            draw.text((x0 + 10, card_y0 + 140), _fit_text(cat, 24), fill=acc_rgb, font=_font(9, True))
            draw.text((x0 + 10, card_y0 + 155), _fit_text(p.get("name") or "", 24), fill=(15, 23, 42), font=_font(12, True))
            draw.text((x0 + 10, card_y0 + 172), _fit_text(p.get("headline") or "Architectural LED", 28), fill=(71, 85, 105), font=_font(10))
        else:
            draw.text((x0 + 28, card_y0 + 86), "Custom OEM / ODM", fill=(148, 163, 184), font=_font(11))

    # Parameter Comparison Matrix
    ty = 314
    draw.rectangle([24, ty, W - 24, ty + 32], fill=hdr_rgb)
    name_w = 180
    col_w = (W - 48 - name_w) // max(1, len(cols))
    draw.text((34, ty + 9), "ARTDON MODEL", fill=(255, 255, 255), font=_font(10, True))
    for ci, cname in enumerate(cols):
        cx = 24 + name_w + ci * col_w
        draw.text((cx + 6, ty + 9), _fit_text(cname.upper(), 13), fill=(226, 232, 240), font=_font(10, True))

    for ri, p in enumerate(prods):
        ry = ty + 32 + ri * 34
        bg = (255, 255, 255) if ri % 2 == 0 else (248, 250, 252)
        draw.rectangle([24, ry, W - 24, ry + 34], fill=bg, outline=(226, 232, 240), width=1)
        draw.text((34, ry + 10), _fit_text(p.get("name") or "", 22), fill=(15, 23, 42), font=_font(11, True))
        specs = p.get("specs_json") or {}
        for ci, cname in enumerate(cols):
            cx = 24 + name_w + ci * col_w
            val = ""
            for sk, sv in specs.items():
                if sk.lower() == cname.lower() or cname.lower() in sk.lower():
                    val = str(sv)
                    break
            draw.text((cx + 6, ry + 10), _fit_text(val or "Option", 14), fill=(51, 65, 85), font=_font(10))

    # Footer bar
    fy = H - 46
    draw.rectangle([0, fy, W, H], fill=(241, 245, 249))
    draw.text((24, fy + 15), _fit_text(design.get("tagline") or "Artdon Lighting · Precision Track & Downlight Factory", 68), fill=(51, 65, 85), font=_font(10))
    draw.text((W - 160, fy + 15), "artdonlighting.com", fill=acc_rgb, font=_font(10, True))

    canvas.save(out_path, format="PNG", optimize=True)
    return str(out_path)
