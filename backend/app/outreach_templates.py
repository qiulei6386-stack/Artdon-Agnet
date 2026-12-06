"""Weekly AI email layout designer for B2B architectural lighting outreach."""
from datetime import datetime, timezone
import json
import re
from typing import Any
from .db import pool
from .llm_service import run_task

STYLES = ("spec_table", "case_gallery", "visual_card", "exec_brief")
STYLE_LABELS = {
    "spec_table": "产品规格对比表",
    "case_gallery": "工程案例图文画报",
    "visual_card": "生成视觉图文件 (PNG)",
    "exec_brief": "极简工程顾问 + 迷你参数表",
}
_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

DEFAULT_DESIGNS: dict[str, dict[str, Any]] = {
    "spec_table": {
        "name": "Engineering Spec Matrix",
        "primary": "#0f172a", "accent": "#2563eb", "header_bg": "#0f172a", "page_bg": "#eef2f7", "card_bg": "#ffffff",
        "badge_text": "ENGINEERING SPEC MATRIX", "tagline": "Direct Comparison · Photometrics · IES / CAD Ready",
        "cta_text": "Request Full Spec Matrix & Samples",
        "table_columns": ["Power", "CCT", "CRI", "Beam Angle", "Dimming"],
        "card_headline": "COMMERCIAL LIGHTING SPECIFICATION MATRIX",
    },
    "case_gallery": {
        "name": "Architectural Project Showcase",
        "primary": "#14213d", "accent": "#b45309", "header_bg": "#18181b", "page_bg": "#f4f4f5", "card_bg": "#ffffff",
        "badge_text": "ARCHITECTURAL CASE SHOWCASE", "tagline": "Real Hospitality, Retail & Gallery Installations",
        "cta_text": "Explore Project References & IES Files",
        "table_columns": ["Power", "CCT", "CRI", "Beam Angle", "IP Rating"],
        "card_headline": "ARCHITECTURAL REFERENCE & PRODUCT LINEUP",
    },
    "visual_card": {
        "name": "Visual Spec Card Edition",
        "primary": "#1e293b", "accent": "#0d9488", "header_bg": "#134e4a", "page_bg": "#f0fdfa", "card_bg": "#ffffff",
        "badge_text": "WEEKLY VISUAL SPEC CARD", "tagline": "Generated Specification Sheet · Ready for Engineering Review",
        "cta_text": "Download High-Res Spec Card & Samples",
        "table_columns": ["Power", "CCT", "CRI", "Beam Angle", "Lumen"],
        "card_headline": "TAILORED COMMERCIAL LIGHTING SELECTION",
    },
    "exec_brief": {
        "name": "Executive Advisory Brief",
        "primary": "#111827", "accent": "#4338ca", "header_bg": "#1e1b4b", "page_bg": "#f8fafc", "card_bg": "#ffffff",
        "badge_text": "FACTORY DIRECT ADVISORY", "tagline": "Concise Engineering Note · Fast Sample Dispatch",
        "cta_text": "Reply for Direct Factory Pricing & Samples",
        "table_columns": ["Power", "CCT", "CRI", "Beam Angle"],
        "card_headline": "DIRECT FACTORY SPECIFICATION BRIEF",
    },
}


def current_week_key(dt: datetime | None = None) -> str:
    now = dt or datetime.now(timezone.utc)
    iso = now.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def default_style_for_week(week_key: str) -> str:
    m = re.search(r"W(\d{1,2})$", week_key or "")
    wnum = int(m.group(1)) if m else 1
    return STYLES[wnum % len(STYLES)]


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


async def get_or_create_weekly_template(force_new: bool = False, style_override: str = "") -> dict[str, Any]:
    wk = current_week_key()
    style = style_override if style_override in STYLES else default_style_for_week(wk)

    if not force_new:
        with pool.connection() as conn:
            with conn.cursor() as cur:
                if style_override in STYLES:
                    cur.execute(
                        """SELECT * FROM outreach_weekly_templates
                           WHERE week_key = %s AND layout_style = %s ORDER BY is_active DESC, variant_no DESC, id DESC LIMIT 1""",
                        (wk, style),
                    )
                else:
                    cur.execute(
                        """SELECT * FROM outreach_weekly_templates
                           WHERE week_key = %s AND is_active = TRUE ORDER BY variant_no DESC, id DESC LIMIT 1""",
                        (wk,),
                    )
                existing = cur.fetchone()
        if existing:
            return existing

    fallback = dict(DEFAULT_DESIGNS[style])
    sys_p = "You are an art director for architectural LED lighting B2B email templates (Artdon Lighting). Output ONLY valid JSON."
    usr_p = (
        f"Design a fresh B2B outreach email visual theme for ISO Week {wk}.\n"
        f"Required layout archetype: '{style}' ({STYLE_LABELS[style]}).\n"
        "Palette must stay high-contrast, restrained, industrial/architectural (dark header, clean white reading surface, one refined accent color).\n"
        "Return ONLY JSON:\n"
        '{"name":"2-4 word theme title","primary":"#0f172a","accent":"#0d9488","header_bg":"#134e4a",'
        '"page_bg":"#f1f5f9","card_bg":"#ffffff","badge_text":"SHORT UPPERCASE BADGE",'
        '"tagline":"short architectural subtitle (<60 chars)","cta_text":"short CTA button label (<42 chars)",'
        '"table_columns":["Power","CCT","CRI","Beam Angle","Dimming"],"card_headline":"HIGH-IMPACT SHORT CARD TITLE"}'
    )
    res = await run_task("letter", sys_p, usr_p)
    obj = _extract_json(res["text"]) if res.get("used_llm") else None
    gen_by = f"ai:{res.get('provider', 'llm')}" if obj else "curated_palette"
    design = dict(fallback)
    if obj:
        design["name"] = str(obj.get("name") or fallback["name"]).strip()[:60]
        for ck in ("primary", "accent", "header_bg", "page_bg", "card_bg"):
            design[ck] = _clean_hex(obj.get(ck), fallback[ck])
        for tk in ("badge_text", "tagline", "cta_text", "card_headline"):
            v = str(obj.get(tk) or "").strip()
            if v:
                design[tk] = v[:80]
        cols = obj.get("table_columns")
        if isinstance(cols, list):
            clean_cols = [str(x).strip()[:24] for x in cols if str(x).strip()]
            if len(clean_cols) >= 3:
                design["table_columns"] = clean_cols[:5]

    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE outreach_weekly_templates SET is_active = FALSE WHERE week_key = %s", (wk,))
            cur.execute("SELECT COALESCE(MAX(variant_no), 0) AS m FROM outreach_weekly_templates WHERE week_key = %s", (wk,))
            vno = int(cur.fetchone()["m"]) + 1
            cur.execute(
                """INSERT INTO outreach_weekly_templates
                   (week_key, variant_no, layout_style, name, design_json, generated_by, is_active)
                   VALUES (%s, %s, %s, %s, %s::jsonb, %s, TRUE) RETURNING *""",
                (wk, vno, style, design["name"], json.dumps(design, ensure_ascii=False), gen_by),
            )
            row = cur.fetchone()
        conn.commit()
    return row
