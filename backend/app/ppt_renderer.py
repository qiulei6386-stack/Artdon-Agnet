"""16:9 editable .pptx generator using python-pptx, aspect-safe Pillow placement, built-in themes, or custom masters."""
import io
from pathlib import Path
from typing import Any
from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Inches, Pt
from .ppt_templates import BUILTIN_THEMES

FONT_MAIN = "PingFang SC"


def _rgb(hx: str) -> RGBColor:
    s = hx.lstrip("#")
    return RGBColor(int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def _set_bg(slide: Any, color_hex: str) -> None:
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = _rgb(color_hex)


def _rect(slide: Any, x: float, y: float, w: float, h: float, fill_hex: str, line_hex: str | None = None, radius: bool = False) -> Any:
    shp = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    shp.fill.solid()
    shp.fill.fore_color.rgb = _rgb(fill_hex)
    if line_hex:
        shp.line.color.rgb = _rgb(line_hex)
        shp.line.width = Pt(1)
    else:
        shp.line.fill.background()
    if radius and len(shp.adjustments) > 0:
        shp.adjustments[0] = 0.04
    return shp


def _textbox(slide: Any, x: float, y: float, w: float, h: float, text: str, *, size: int = 16, bold: bool = False,
             color: str = "#FFFFFF", align: int = PP_ALIGN.LEFT, anchor: int = MSO_ANCHOR.TOP) -> Any:
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    p = tf.paragraphs[0]
    p.alignment = align
    r = p.add_run()
    r.text = text
    r.font.name = FONT_MAIN
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.color.rgb = _rgb(color)
    return tb


def _bullets(slide: Any, x: float, y: float, w: float, h: float, items: list[str], color: str, accent: str, size: int = 16) -> None:
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    for idx, line in enumerate(items[:7]):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.space_after = Pt(10)
        p.line_spacing = 1.25
        dot = p.add_run()
        dot.text = "▸ "
        dot.font.name = FONT_MAIN
        dot.font.size = Pt(size)
        dot.font.bold = True
        dot.font.color.rgb = _rgb(accent)
        run = p.add_run()
        run.text = str(line)
        run.font.name = FONT_MAIN
        run.font.size = Pt(size)
        run.font.color.rgb = _rgb(color)


def _place_image(slide: Any, path: str, box_x: float, box_y: float, box_w: float, box_h: float, card_hex: str, line_hex: str) -> bool:
    p = Path(path)
    if not p.is_file():
        return False
    _rect(slide, box_x, box_y, box_w, box_h, card_hex, line_hex, radius=True)
    pad = 0.14
    max_w, max_h = max(0.5, box_w - 2 * pad), max(0.5, box_h - 2 * pad)
    with Image.open(p) as im:
        iw, ih = max(1, im.width), max(1, im.height)
    scale = min(max_w / iw, max_h / ih)
    dw, dh = iw * scale, ih * scale
    dx, dy = box_x + (box_w - dw) / 2, box_y + (box_h - dh) / 2
    slide.shapes.add_picture(str(p), Inches(dx), Inches(dy), width=Inches(dw), height=Inches(dh))
    return True


def _header(slide: Any, s: dict[str, Any], idx: int, total: int, th: dict[str, str], use_master: bool, sw: float, sh: float) -> None:
    if not use_master:
        _set_bg(slide, th["bg"])
        _rect(slide, 0, 0, sw, 0.08, th["accent"])
    _rect(slide, 0.7, 0.48, 0.09, 0.56, th["accent"])
    _textbox(slide, 0.9, 0.42, sw - 2.2, 0.48, str(s.get("title") or ""), size=26, bold=True, color=th["fg"])
    if s.get("subtitle"):
        _textbox(slide, 0.9, 0.92, sw - 2.2, 0.34, str(s["subtitle"]), size=13, color=th["mut"])
    _textbox(slide, 0.7, sh - 0.42, 4.5, 0.28, "Artdon Lighting · AI Workflow Center", size=10, color=th["mut"])
    _textbox(slide, sw - 1.5, sh - 0.42, 0.8, 0.28, f"{idx} / {total}", size=10, color=th["mut"], align=PP_ALIGN.RIGHT)


def _blank_layout(prs: Presentation) -> Any:
    for ly in prs.slide_layouts:
        if "blank" in str(ly.name).lower() or len(ly.placeholders) == 0:
            return ly
    return prs.slide_layouts[-1]


def _clear_slides(prs: Presentation) -> None:
    sld_ids = prs.slides._sldIdLst
    for sld in list(sld_ids):
        r_id = sld.rId
        prs.part.drop_rel(r_id)
        sld_ids.remove(sld)


def render_pptx(outline: dict[str, Any], images: list[dict[str, Any]], theme_key: str = "obsidian_gold", template_path: str = "") -> bytes:
    """Render outline JSON and local images into a downloadable 16:9 .pptx byte stream."""
    th = BUILTIN_THEMES.get(theme_key) or BUILTIN_THEMES["obsidian_gold"]
    use_master = bool(template_path and Path(template_path).is_file())
    if use_master:
        prs = Presentation(template_path)
        _clear_slides(prs)
    else:
        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
    sw = float(prs.slide_width) / 914400.0
    sh = float(prs.slide_height) / 914400.0
    img_by_idx = {int(im["idx"]): im for im in images if "idx" in im}
    slides = outline.get("slides") or []
    total = len(slides)
    layout_ref = _blank_layout(prs)

    for idx, s in enumerate(slides, 1):
        slide = prs.slides.add_slide(layout_ref)
        ly = s.get("layout", "bullets")
        imgs = [img_by_idx[i] for i in (s.get("images") or []) if i in img_by_idx]

        if ly == "cover":
            if not use_master:
                _set_bg(slide, th["bg"])
                _rect(slide, 0, 0, 0.24, sh, th["accent"])
            text_w = sw - (5.9 if imgs else 1.8)
            _rect(slide, 0.9, 1.85, 1.2, 0.08, th["accent"])
            _textbox(slide, 0.9, 2.1, text_w, 1.8, str(s.get("title") or outline.get("deck_title") or "Artdon Presentation"), size=38, bold=True, color=th["fg"])
            _textbox(slide, 0.9, 4.05, text_w, 1.1, str(s.get("subtitle") or outline.get("subtitle") or ""), size=18, color=th["mut"])
            _textbox(slide, 0.9, sh - 0.9, text_w, 0.4, "Artdon Lighting · 商业照明方案呈现", size=12, color=th["accent2"])
            if imgs:
                _place_image(slide, imgs[0]["path"], sw - 5.1, 1.25, 4.4, sh - 2.3, th["card"], th["line"])
        elif ly == "closing":
            if not use_master:
                _set_bg(slide, th["bg"])
            _rect(slide, 1.1, 2.0, sw - 2.2, sh - 3.6, th["card"], th["line"], radius=True)
            _rect(slide, 1.1, 2.0, sw - 2.2, 0.1, th["accent"])
            _textbox(slide, 1.5, 2.55, sw - 3.0, 1.0, str(s.get("title") or "Thank You"), size=34, bold=True, color=th["fg"], align=PP_ALIGN.CENTER)
            _textbox(slide, 1.5, 3.65, sw - 3.0, 0.7, str(s.get("subtitle") or ""), size=16, color=th["accent2"], align=PP_ALIGN.CENTER)
            if s.get("bullets"):
                _textbox(slide, 1.8, 4.45, sw - 3.6, 0.8, "  ·  ".join(str(b) for b in s["bullets"][:3]), size=13, color=th["mut"], align=PP_ALIGN.CENTER)
        else:
            _header(slide, s, idx, total, th, use_master, sw, sh)
            top, body_h = 1.45, sh - 2.05
            if ly == "agenda":
                items = s.get("bullets") or ["项目概述", "产品方案", "实施计划", "合作洽谈"]
                cw, ch = (sw - 1.7) / 2, 1.25
                for k, it in enumerate(items[:6]):
                    col, row = k % 2, k // 2
                    cx, cy = 0.7 + col * (cw + 0.3), top + 0.15 + row * (ch + 0.25)
                    _rect(slide, cx, cy, cw, ch, th["card"], th["line"], radius=True)
                    _textbox(slide, cx + 0.22, cy + 0.18, 0.75, 0.55, f"0{k + 1}", size=24, bold=True, color=th["accent"])
                    _textbox(slide, cx + 1.0, cy + 0.24, cw - 1.2, 0.8, str(it), size=16, bold=True, color=th["fg"])
            elif ly == "split_image" and imgs:
                lw = (sw - 1.7) * 0.52
                rw = (sw - 1.7) - lw
                _rect(slide, 0.7, top, lw, body_h, th["card"], th["line"], radius=True)
                _bullets(slide, 0.95, top + 0.28, lw - 0.5, body_h - 0.5, s.get("bullets") or [], th["fg"], th["accent"])
                _place_image(slide, imgs[0]["path"], 1.0 + lw, top, rw, body_h, th["card"], th["line"])
            elif ly == "gallery" and imgs:
                n = min(len(imgs), 4)
                gap = 0.25
                cw = (sw - 1.4 - gap * (n - 1)) / n
                for gi, im in enumerate(imgs[:n]):
                    gx = 0.7 + gi * (cw + gap)
                    _place_image(slide, im["path"], gx, top, cw, body_h - 0.48, th["card"], th["line"])
                    _textbox(slide, gx, top + body_h - 0.4, cw, 0.36, im["name"][:36], size=12, color=th["mut"], align=PP_ALIGN.CENTER)
            elif ly == "table" and isinstance(s.get("table"), dict) and s["table"].get("headers"):
                tbl_data = s["table"]
                headers = [str(x) for x in tbl_data["headers"][:6]]
                rows = [[str(c) for c in r[:len(headers)]] for r in (tbl_data.get("rows") or [])[:7]]
                shp = slide.shapes.add_table(len(rows) + 1, len(headers), Inches(0.7), Inches(top + 0.1), Inches(sw - 1.4), Inches(min(body_h - 0.2, 0.58 * (len(rows) + 1))))
                tbl = shp.table
                for ci, htxt in enumerate(headers):
                    cell = tbl.cell(0, ci)
                    cell.fill.solid()
                    cell.fill.fore_color.rgb = _rgb(th["accent"])
                    p = cell.text_frame.paragraphs[0]
                    r = p.add_run()
                    r.text = htxt
                    r.font.name, r.font.size, r.font.bold = FONT_MAIN, Pt(13), True
                    r.font.color.rgb = _rgb("#FFFFFF" if th["accent"] != "#F59E0B" else "#0B1120")
                for ri, row_vals in enumerate(rows, 1):
                    bg_c = th["card"] if ri % 2 == 1 else th["tbl_alt"]
                    for ci in range(len(headers)):
                        cell = tbl.cell(ri, ci)
                        cell.fill.solid()
                        cell.fill.fore_color.rgb = _rgb(bg_c)
                        p = cell.text_frame.paragraphs[0]
                        r = p.add_run()
                        r.text = row_vals[ci] if ci < len(row_vals) else ""
                        r.font.name, r.font.size = FONT_MAIN, Pt(12)
                        r.font.color.rgb = _rgb(th["fg"])
            elif ly == "metrics" and s.get("metrics"):
                ms = (s.get("metrics") or [])[:4]
                gap = 0.25
                cw = (sw - 1.4 - gap * (len(ms) - 1)) / len(ms)
                for mi, m in enumerate(ms):
                    mx = 0.7 + mi * (cw + gap)
                    _rect(slide, mx, top + 0.05, cw, 2.25, th["card"], th["line"], radius=True)
                    _textbox(slide, mx + 0.2, top + 0.25, cw - 0.4, 0.35, str(m.get("label") or ""), size=13, color=th["mut"])
                    _textbox(slide, mx + 0.2, top + 0.72, cw - 0.4, 0.75, str(m.get("value") or "—"), size=28, bold=True, color=th["accent"])
                    _textbox(slide, mx + 0.2, top + 1.62, cw - 0.4, 0.55, str(m.get("note") or ""), size=12, color=th["fg"])
                if s.get("bullets"):
                    _rect(slide, 0.7, top + 2.55, sw - 1.4, body_h - 2.65, th["card"], th["line"], radius=True)
                    _bullets(slide, 0.95, top + 2.75, sw - 1.9, body_h - 3.0, s["bullets"], th["fg"], th["accent2"], size=14)
            else:
                _rect(slide, 0.7, top, sw - 1.4, body_h, th["card"], th["line"], radius=True)
                _bullets(slide, 1.0, top + 0.32, sw - 2.0, body_h - 0.6, s.get("bullets") or [str(s.get("subtitle") or "")], th["fg"], th["accent"])
        if s.get("notes"):
            slide.notes_slide.notes_text_frame.text = str(s["notes"])

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()
