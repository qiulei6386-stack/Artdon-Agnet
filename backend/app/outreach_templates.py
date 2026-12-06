"""Weekly & custom AI email layout designer for B2B architectural lighting outreach."""
from datetime import datetime, timezone
import json
import re
from typing import Any
from .db import pool
from .llm_service import run_task

STYLES = ("editorial_magazine", "dark_luxury", "split_catalog", "visual_poster", "ai_custom")
LEGACY_STYLE_MAP = {
    "spec_table": "split_catalog",
    "case_gallery": "editorial_magazine",
    "visual_card": "visual_poster",
    "exec_brief": "editorial_magazine",
}
STYLE_LABELS = {
    "editorial_magazine": "建筑杂志画报",
    "dark_luxury": "暗黑奢华展厅",
    "split_catalog": "双栏产品画册",
    "visual_poster": "视觉海报 PNG + 表",
    "ai_custom": "AI 自由原创版式",
}
_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

DEFAULT_DESIGNS: dict[str, dict[str, Any]] = {
    "editorial_magazine": {
        "name": "Architectural Editorial Magazine",
        "surface_mode": "warm", "font_family": "serif",
        "header_style": "centered_crest", "card_layout": "spotlight_plus_grid",
        "primary": "#292524", "accent": "#b45309", "header_bg": "#1c1917",
        "page_bg": "#f5f0e8", "card_bg": "#fffdf9",
        "badge_text": "ARCHITECTURAL LIGHTING JOURNAL",
        "tagline": "Curated Luminaires · Museum, Hospitality & Retail Editions",
        "cta_text": "Request Architectural Dossier & Samples",
        "table_columns": ["Power", "CCT", "CRI", "Beam Angle", "IP Rating"],
        "card_headline": "ARCHITECTURAL EDITORIAL SELECTION",
        "kpi_highlights": [{"value": "Ra97+", "label": "High-CRI Optics"}, {"value": "15+ Yrs", "label": "OEM Lighting Factory"}, {"value": "IES/CAD", "label": "Project Photometrics"}],
        "section_titles": {"products": "CURATED PRODUCT SPOTLIGHT", "table": "TECHNICAL SPECIFICATION MATRIX", "cases": "SELECTED ARCHITECTURAL INSTALLATIONS"},
    },
    "dark_luxury": {
        "name": "Obsidian Gallery Showroom",
        "surface_mode": "dark", "font_family": "sans",
        "header_style": "split_hero", "card_layout": "two_col_grid",
        "primary": "#090d16", "accent": "#f59e0b", "header_bg": "#0b0f19",
        "page_bg": "#05070c", "card_bg": "#111827",
        "badge_text": "ATELIER DARK EDITION",
        "tagline": "Precision Glare-Free Track & Architectural Accent Systems",
        "cta_text": "Book Private Sample Kit & Photometrics",
        "table_columns": ["Power", "CCT", "CRI", "Beam Angle", "Dimming"],
        "card_headline": "DARK GALLERY PRECISION LINEUP",
        "kpi_highlights": [{"value": "UGR<16", "label": "Anti-Glare Optics"}, {"value": "DALI-2", "label": "Pro Dimming Ready"}, {"value": "5 Yrs", "label": "System Warranty"}],
        "section_titles": {"products": "SIGNATURE GALLERY LUMINAIRES", "table": "ENGINEERING COMPARISON TABLE", "cases": "HOSPITALITY & LUXURY REFERENCES"},
    },
    "split_catalog": {
        "name": "Dual-Column Engineering Catalog",
        "surface_mode": "light", "font_family": "sans",
        "header_style": "top_bar", "card_layout": "horizontal_cards",
        "primary": "#0f172a", "accent": "#2563eb", "header_bg": "#0f172a",
        "page_bg": "#eef2f7", "card_bg": "#ffffff",
        "badge_text": "ENGINEERING CATALOG SPEC",
        "tagline": "Direct Comparison · Modular Optics · Project Lead-Time Ready",
        "cta_text": "Download Full Spec Matrix & Catalogue",
        "table_columns": ["Power", "CCT", "CRI", "Beam Angle", "Lumen"],
        "card_headline": "MODULAR SPECIFICATION CATALOG",
        "kpi_highlights": [{"value": "78+", "label": "Modular Series"}, {"value": "24°/36°", "label": "Interchangeable Lens"}, {"value": "7-14d", "label": "Sample Dispatch"}],
        "section_titles": {"products": "RECOMMENDED LUMINAIRE SERIES", "table": "SIDE-BY-SIDE SPEC COMPARISON", "cases": "COMMERCIAL CASE STUDIES"},
    },
    "visual_poster": {
        "name": "Teal Studio Poster Edition",
        "surface_mode": "light", "font_family": "sans",
        "header_style": "accent_ribbon", "card_layout": "two_col_grid",
        "primary": "#134e4a", "accent": "#0d9488", "header_bg": "#0f3d39",
        "page_bg": "#f0fdfa", "card_bg": "#ffffff",
        "badge_text": "VISUAL SPEC POSTER EDITION",
        "tagline": "Shareable PNG Spec Card + Full Engineering Parameters",
        "cta_text": "Save High-Res Spec Poster & Request Samples",
        "table_columns": ["Power", "CCT", "CRI", "Beam Angle", "Dimming"],
        "card_headline": "TAILORED COMMERCIAL SPEC POSTER",
        "kpi_highlights": [{"value": "PNG+HTML", "label": "Dual Visual Spec"}, {"value": "CREE/OSRAM", "label": "Branded COB"}, {"value": "CE / CB", "label": "Project Certified"}],
        "section_titles": {"products": "FEATURED FIXTURES", "table": "FULL PARAMETER MATRIX", "cases": "REAL INSTALLATION GALLERY"},
    },
    "ai_custom": {
        "name": "Nordic Slate Architectural Studio",
        "surface_mode": "warm", "font_family": "serif",
        "header_style": "split_hero", "card_layout": "spotlight_plus_grid",
        "primary": "#1e293b", "accent": "#e11d48", "header_bg": "#1e293b",
        "page_bg": "#f8fafc", "card_bg": "#ffffff",
        "badge_text": "BESPOKE AI CAMPAIGN",
        "tagline": "Custom Architectural Selection Built Around Your Brief",
        "cta_text": "Reply to Tailor Samples & Pricing",
        "table_columns": ["Power", "CCT", "CRI", "Beam Angle", "Dimming"],
        "card_headline": "BESPOKE PROJECT LIGHTING BRIEF",
        "kpi_highlights": [{"value": "Custom", "label": "Tailored Optics"}, {"value": "Direct", "label": "Factory Engineering"}, {"value": "IES/PDF", "label": "Submittal Package"}],
        "section_titles": {"products": "TAILORED PRODUCT SELECTION", "table": "SPECIFICATION SUMMARY TABLE", "cases": "MATCHING GLOBAL PROJECTS"},
    },
}


def resolve_style(raw: str) -> str:
    s = (raw or "").strip()
    s = LEGACY_STYLE_MAP.get(s, s)
    return s if s in STYLES else ""


def current_week_key(dt: datetime | None = None) -> str:
    now = dt or datetime.now(timezone.utc)
    iso = now.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def default_style_for_week(week_key: str) -> str:
    m = re.search(r"W(\d{1,2})$", week_key or "")
    return STYLES[(int(m.group(1)) if m else 1) % len(STYLES)]


def _clean_hex(val: Any, fallback: str) -> str:
    s = str(val or "").strip()
    return s if _HEX_RE.match(s) else fallback


def _extract_json(text: str) -> dict[str, Any] | None:
    m = re.search(r"\{[\s\S]*\}", text or "")
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def list_weekly_templates(limit: int = 12) -> list[dict[str, Any]]:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT id, week_key, variant_no, layout_style, name, design_json, generated_by, is_active, created_at
                   FROM outreach_weekly_templates ORDER BY id DESC LIMIT %s""",
                (limit,),
            )
            return cur.fetchall()


async def get_or_create_weekly_template(
    force_new: bool = False, style_override: str = "", custom_brief: str = "", product_names: list[str] | None = None
) -> dict[str, Any]:
    wk = current_week_key()
    style = resolve_style(style_override) or default_style_for_week(wk)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            if not force_new:
                if resolve_style(style_override):
                    cur.execute(
                        "SELECT * FROM outreach_weekly_templates WHERE week_key=%s AND layout_style=%s ORDER BY is_active DESC, variant_no DESC, id DESC LIMIT 1",
                        (wk, style),
                    )
                else:
                    cur.execute("SELECT * FROM outreach_weekly_templates WHERE week_key=%s AND is_active=TRUE ORDER BY variant_no DESC, id DESC LIMIT 1", (wk,))
                existing = cur.fetchone()
                if existing:
                    return existing
            cur.execute("SELECT name, layout_style, design_json FROM outreach_weekly_templates ORDER BY id DESC LIMIT 1")
            prev = cur.fetchone() or {}

    fallback = dict(DEFAULT_DESIGNS[style])
    prev_d = prev.get("design_json") or {}
    prev_note = f"Avoid repeating previous theme ({prev.get('name', '')}, header_bg={prev_d.get('header_bg', '')}, accent={prev_d.get('accent', '')}, header_style={prev_d.get('header_style', '')}). Pick a distinctly new palette and layout combination." if prev else ""
    prods_line = f"Selected Products: {', '.join(product_names[:4])}\n" if product_names else ""
    brief_line = f"User Campaign / Design Brief: {custom_brief.strip()[:500]}\n" if (custom_brief or "").strip() else ""

    sys_p = "You are a senior brand art director for Artdon Lighting (architectural LED factory). Return ONLY valid JSON."
    usr_p = (
        f"Design a distinctive B2B outreach email layout & visual theme for {wk}.\n"
        f"Archetype: '{style}' ({STYLE_LABELS[style]}).\n{prods_line}{brief_line}{prev_note}\n"
        'Return ONLY JSON matching keys:\n'
        '{"name":"2-4 word theme title","surface_mode":"dark|warm|light","font_family":"serif|sans",'
        '"header_style":"centered_crest|split_hero|accent_ribbon|top_bar","card_layout":"spotlight_plus_grid|two_col_grid|horizontal_cards",'
        '"primary":"#1c1917","accent":"#b45309","header_bg":"#0f172a","page_bg":"#f5f0e8","card_bg":"#ffffff",'
        '"badge_text":"SHORT BADGE","tagline":"short subtitle (<60 chars)","cta_text":"CTA button (<40 chars)",'
        '"table_columns":["Power","CCT","CRI","Beam Angle","Dimming"],"card_headline":"HIGH-IMPACT CARD TITLE",'
        '"kpi_highlights":[{"value":"97+","label":"CRI Quality"},{"value":"5 Yrs","label":"Warranty"},{"value":"IES/CAD","label":"Files Ready"}],'
        '"section_titles":{"products":"FEATURED LUMINAIRES","table":"SPECIFICATION MATRIX","cases":"PROJECT REFERENCES"}}'
    )
    res = await run_task("letter", sys_p, usr_p)
    obj = _extract_json(res["text"]) if res.get("used_llm") else None
    gen_by = f"ai:{res.get('provider', 'llm')}" if obj else "curated_palette"
    design = dict(fallback)
    if obj:
        design["name"] = str(obj.get("name") or fallback["name"]).strip()[:60]
        for k, opts in (("surface_mode", ("dark", "warm", "light")), ("font_family", ("serif", "sans")),
                        ("header_style", ("centered_crest", "split_hero", "accent_ribbon", "top_bar")),
                        ("card_layout", ("spotlight_plus_grid", "two_col_grid", "horizontal_cards"))):
            if obj.get(k) in opts:
                design[k] = obj[k]
        for ck in ("primary", "accent", "header_bg", "page_bg", "card_bg"):
            design[ck] = _clean_hex(obj.get(ck), fallback[ck])
        for tk in ("badge_text", "tagline", "cta_text", "card_headline"):
            if str(obj.get(tk) or "").strip():
                design[tk] = str(obj[tk]).strip()[:80]
        if isinstance(obj.get("table_columns"), list):
            cols = [str(x).strip()[:24] for x in obj["table_columns"] if str(x).strip()]
            if len(cols) >= 3:
                design["table_columns"] = cols[:5]
        if isinstance(obj.get("kpi_highlights"), list) and len(obj["kpi_highlights"]) >= 2:
            design["kpi_highlights"] = [{"value": str(x.get("value") or "")[:16], "label": str(x.get("label") or "")[:24]} for x in obj["kpi_highlights"][:3] if isinstance(x, dict)]
        if isinstance(obj.get("section_titles"), dict):
            design["section_titles"] = {sk: str(obj["section_titles"].get(sk) or fallback["section_titles"][sk])[:48] for sk in ("products", "table", "cases")}

    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE outreach_weekly_templates SET is_active = FALSE WHERE week_key = %s", (wk,))
            cur.execute("SELECT COALESCE(MAX(variant_no), 0) AS m FROM outreach_weekly_templates WHERE week_key = %s", (wk,))
            vno = int(cur.fetchone()["m"]) + 1
            cur.execute(
                """INSERT INTO outreach_weekly_templates (week_key, variant_no, layout_style, name, design_json, generated_by, is_active)
                   VALUES (%s, %s, %s, %s, %s::jsonb, %s, TRUE) RETURNING *""",
                (wk, vno, style, design["name"], json.dumps(design, ensure_ascii=False), gen_by),
            )
            row = cur.fetchone()
        conn.commit()
    return row
