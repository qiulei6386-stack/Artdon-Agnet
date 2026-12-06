"""PPT themes, custom .pptx master template storage, and database table migrations."""
import io
from pathlib import Path
from typing import Any
from pptx import Presentation
from .config import settings
from .db import pool

BUILTIN_THEMES: dict[str, dict[str, Any]] = {
    "obsidian_gold": {
        "key": "obsidian_gold",
        "name": "Artdon 暗曜照明风",
        "desc": "曜石黑底 + 光学金重点，适合高端商业照明方案与新品发布",
        "bg": "#0B1120", "card": "#141E33", "fg": "#F8FAFC", "mut": "#94A3B8",
        "accent": "#F59E0B", "accent2": "#38BDF8", "line": "#24324D", "tbl_alt": "#19253E",
    },
    "editorial_white": {
        "key": "editorial_white",
        "name": "极简画册白",
        "desc": "大留白 + 精致参数表，适合海外客户产品目录与正式报价提案",
        "bg": "#F8FAFC", "card": "#FFFFFF", "fg": "#0F172A", "mut": "#475569",
        "accent": "#2563EB", "accent2": "#0EA5E9", "line": "#CBD5E1", "tbl_alt": "#F1F5F9",
    },
    "architectural_navy": {
        "key": "architectural_navy",
        "name": "国际工程深蓝",
        "desc": "沉稳建筑工程风，适合酒店、商业综合体投标与客户汇报",
        "bg": "#0E1B36", "card": "#17284B", "fg": "#F1F5F9", "mut": "#94A3B8",
        "accent": "#38BDF8", "accent2": "#34D399", "line": "#263E6B", "tbl_alt": "#1D315C",
    },
    "warm_gallery": {
        "key": "warm_gallery",
        "name": "暖光展厅艺术风",
        "desc": "暖米灰 + 柔金重点，适合博物馆、美术馆及高端零售灯光案例",
        "bg": "#F5F2EB", "card": "#FFFFFF", "fg": "#1C1917", "mut": "#57534E",
        "accent": "#B45309", "accent2": "#D97706", "line": "#D6D3CD", "tbl_alt": "#EFEAE0",
    },
}


def migrate_ppt(cur: Any) -> None:
    """Create owner-scoped PPT master templates and generated deck tables (additive only)."""
    cur.execute(
        """CREATE TABLE IF NOT EXISTS ppt_templates (
               id SERIAL PRIMARY KEY,
               owner TEXT NOT NULL,
               name TEXT NOT NULL,
               description TEXT NOT NULL DEFAULT '',
               filename TEXT NOT NULL,
               file_path TEXT NOT NULL,
               slide_width_in DOUBLE PRECISION NOT NULL DEFAULT 13.333,
               slide_height_in DOUBLE PRECISION NOT NULL DEFAULT 7.5,
               layout_names_json JSONB NOT NULL DEFAULT '[]'::jsonb,
               created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
           )"""
    )
    cur.execute(
        """CREATE TABLE IF NOT EXISTS ppt_decks (
               id SERIAL PRIMARY KEY,
               owner TEXT NOT NULL,
               title TEXT NOT NULL,
               prompt TEXT NOT NULL DEFAULT '',
               theme_key TEXT NOT NULL DEFAULT 'obsidian_gold',
               template_id INT REFERENCES ppt_templates(id) ON DELETE SET NULL,
               provider TEXT NOT NULL DEFAULT 'auto',
               model TEXT NOT NULL DEFAULT '',
               language TEXT NOT NULL DEFAULT 'zh',
               lead_id INT,
               status TEXT NOT NULL DEFAULT 'running',
               slide_count INT NOT NULL DEFAULT 0,
               outline_json JSONB NOT NULL DEFAULT '{}'::jsonb,
               input_file_ids_json JSONB NOT NULL DEFAULT '[]'::jsonb,
               image_map_json JSONB NOT NULL DEFAULT '[]'::jsonb,
               file_path TEXT NOT NULL DEFAULT '',
               file_name TEXT NOT NULL DEFAULT '',
               error TEXT NOT NULL DEFAULT '',
               created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
               updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
           )"""
    )


def ppt_root(owner: str) -> Path:
    safe = "".join(ch for ch in (owner or "") if ch.isalnum() or ch in "-_") or "user"
    p = Path(settings.upload_dir) / "ppt" / safe
    p.mkdir(parents=True, exist_ok=True)
    return p


def inspect_pptx_template(raw: bytes) -> dict[str, Any]:
    """Validate uploaded .pptx file and read dimensions + slide layout names."""
    prs = Presentation(io.BytesIO(raw))
    w_in = round(float(prs.slide_width) / 914400.0, 3)
    h_in = round(float(prs.slide_height) / 914400.0, 3)
    layouts = [str(ly.name or f"Layout {i}") for i, ly in enumerate(prs.slide_layouts)]
    return {"width_in": w_in, "height_in": h_in, "layouts": layouts[:24]}


def list_templates(owner: str) -> list[dict[str, Any]]:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT id, name, description, filename, slide_width_in, slide_height_in, layout_names_json, created_at
                   FROM ppt_templates WHERE owner = %s ORDER BY id DESC""",
                (owner,),
            )
            rows = cur.fetchall()
    return [dict(r, created_at=r["created_at"].isoformat() if r.get("created_at") else None) for r in rows]


def save_template(owner: str, name: str, description: str, filename: str, raw: bytes) -> dict[str, Any]:
    meta = inspect_pptx_template(raw)
    import json
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO ppt_templates (owner, name, description, filename, file_path, slide_width_in, slide_height_in, layout_names_json)
                   VALUES (%s,%s,%s,%s,'',%s,%s,%s::jsonb) RETURNING *""",
                (owner, name[:80], description[:200], filename[:180], meta["width_in"], meta["height_in"], json.dumps(meta["layouts"], ensure_ascii=False)),
            )
            row = cur.fetchone()
            path = ppt_root(owner) / f"tpl_{row['id']}.pptx"
            path.write_bytes(raw)
            cur.execute("UPDATE ppt_templates SET file_path=%s WHERE id=%s", (str(path), row["id"]))
        conn.commit()
    row["file_path"] = str(path)
    if row.get("created_at"):
        row["created_at"] = row["created_at"].isoformat()
    return row


def get_template(owner: str, tpl_id: int) -> dict[str, Any] | None:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM ppt_templates WHERE id=%s AND owner=%s", (int(tpl_id), owner))
            return cur.fetchone()


def delete_template(owner: str, tpl_id: int) -> bool:
    row = get_template(owner, tpl_id)
    if not row:
        return False
    try:
        p = Path(row["file_path"])
        if p.is_file():
            p.unlink()
    except Exception:
        pass
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM ppt_templates WHERE id=%s AND owner=%s", (int(tpl_id), owner))
        conn.commit()
    return True
