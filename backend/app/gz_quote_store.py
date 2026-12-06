"""PostgreSQL persistence & smart search for synced Guangzhou ERP BOMs, Yifei components, FX, and quotes."""
import json
import re
from typing import Any
from .db import pool

ALIASES = {
    "cree": "科锐", "科锐": "cree", "tridonic": "锐高", "锐高": "tridonic",
    "philips": "飞利浦", "飞利浦": "philips", "bridgelux": "普瑞", "普瑞": "bridgelux",
    "citizen": "西铁城", "西铁城": "citizen", "eaglerise": "伊戈尔", "伊戈尔": "eaglerise",
    "lifud": "莱福德", "莱福德": "lifud", "sunricher": "晟瑞", "晟瑞": "sunricher",
    "osram": "欧司朗", "欧司朗": "osram", "herculux": "恒坤", "恒坤": "herculux",
    "inventronics": "英飞特", "英飞特": "inventronics", "euchips": "欧切斯", "欧切斯": "euchips",
    "meanwell": "明纬", "明纬": "meanwell", "sanan": "三安", "三安": "sanan",
    "cxa1820": "1820", "cxa": "cxa", "v10a": "v10a", "v8e": "v8e",
}

DEFAULT_POLICY = {
    "tiers": [
        {"from": 1, "discountPct": 0}, {"from": 30, "discountPct": 5}, {"from": 50, "discountPct": 10},
        {"from": 100, "discountPct": 15}, {"from": 300, "discountPct": 20},
        {"from": 500, "discountPct": 25}, {"from": 1000, "discountPct": 30},
    ],
    "levels": {"P0": 1.5, "P1": 1.6, "P2": 1.7, "P3": 1.8, "P4": 2.0},
    "rounding": 0.05,
    "minMarginPct": 30.0,
}


def migrate_gz_quote(cur: Any) -> None:
    """Create Guangzhou quote mirror & generated quotes tables (idempotent, additive only)."""
    cur.execute(
        """CREATE TABLE IF NOT EXISTS gz_bom_models (
               model TEXT PRIMARY KEY,
               sheet_uid TEXT NOT NULL DEFAULT '',
               name TEXT NOT NULL DEFAULT '',
               stage TEXT NOT NULL DEFAULT '',
               category TEXT NOT NULL DEFAULT '',
               series TEXT NOT NULL DEFAULT '',
               dimensions TEXT NOT NULL DEFAULT '',
               cutout TEXT NOT NULL DEFAULT '',
               image_url TEXT NOT NULL DEFAULT '',
               drawing_url TEXT NOT NULL DEFAULT '',
               notes TEXT NOT NULL DEFAULT '',
               labor_cny DOUBLE PRECISION NOT NULL DEFAULT 0,
               packaging_cny DOUBLE PRECISION NOT NULL DEFAULT 0,
               base_cost_cny DOUBLE PRECISION NOT NULL DEFAULT 0,
               rows_json JSONB NOT NULL DEFAULT '[]'::jsonb,
               source_updated_at TEXT NOT NULL DEFAULT '',
               synced_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
           )"""
    )
    cur.execute(
        """CREATE TABLE IF NOT EXISTS gz_quote_components (
               item_code TEXT PRIMARY KEY,
               slot TEXT NOT NULL DEFAULT 'extra',
               item_name TEXT NOT NULL DEFAULT '',
               spec TEXT NOT NULL DEFAULT '',
               std_material DOUBLE PRECISION,
               latest_purchase DOUBLE PRECISION,
               unit_cost_cny DOUBLE PRECISION,
               source_synced_at TEXT NOT NULL DEFAULT '',
               synced_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
           )"""
    )
    cur.execute("CREATE INDEX IF NOT EXISTS idx_gz_comp_slot ON gz_quote_components (slot, item_code)")
    cur.execute(
        """CREATE TABLE IF NOT EXISTS gz_quote_std_configs (
               id TEXT PRIMARY KEY,
               name TEXT NOT NULL DEFAULT '',
               power_range TEXT NOT NULL DEFAULT '',
               installation TEXT NOT NULL DEFAULT '',
               dimming_tag TEXT NOT NULL DEFAULT '',
               series TEXT NOT NULL DEFAULT '',
               components_json JSONB NOT NULL DEFAULT '[]'::jsonb,
               specs_json JSONB NOT NULL DEFAULT '{}'::jsonb,
               synced_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
           )"""
    )
    cur.execute(
        """CREATE TABLE IF NOT EXISTS gz_quote_policy (
               id INT PRIMARY KEY DEFAULT 1,
               usd_rate DOUBLE PRECISION NOT NULL DEFAULT 6.5,
               eur_rate DOUBLE PRECISION NOT NULL DEFAULT 7.8,
               fx_version INT NOT NULL DEFAULT 1,
               fx_updated_at TEXT NOT NULL DEFAULT '',
               policy_json JSONB NOT NULL DEFAULT '{}'::jsonb,
               profiles_json JSONB NOT NULL DEFAULT '{}'::jsonb,
               synced_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
           )"""
    )
    cur.execute("ALTER TABLE gz_quote_policy ADD COLUMN IF NOT EXISTS profiles_json JSONB NOT NULL DEFAULT '{}'::jsonb")
    cur.execute(
        """CREATE TABLE IF NOT EXISTS gz_erp_customers (
               public_id TEXT PRIMARY KEY,
               code TEXT NOT NULL DEFAULT '',
               name TEXT NOT NULL DEFAULT '',
               name_en TEXT NOT NULL DEFAULT '',
               country_code TEXT NOT NULL DEFAULT '',
               address TEXT NOT NULL DEFAULT '',
               owner_user_id INT NOT NULL DEFAULT 0,
               synced_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
           )"""
    )
    cur.execute("CREATE INDEX IF NOT EXISTS idx_gz_cust_code ON gz_erp_customers (code, name)")
    cur.execute(
        """CREATE TABLE IF NOT EXISTS gz_quotes (
               id SERIAL PRIMARY KEY,
               qid TEXT UNIQUE NOT NULL,
               owner TEXT NOT NULL,
               lead_id INT,
               customer TEXT NOT NULL DEFAULT '',
               model TEXT NOT NULL DEFAULT '',
               led_code TEXT NOT NULL DEFAULT '',
               driver_code TEXT NOT NULL DEFAULT '',
               optic_code TEXT NOT NULL DEFAULT '',
               qty INT NOT NULL DEFAULT 100,
               currency TEXT NOT NULL DEFAULT 'USD',
               customer_level TEXT NOT NULL DEFAULT 'P3',
               pricing_mode TEXT NOT NULL DEFAULT 'level',
               unit_cost_cny DOUBLE PRECISION,
               unit_price DOUBLE PRECISION,
               net_unit_price DOUBLE PRECISION,
               net_total DOUBLE PRECISION,
               gross_margin_pct DOUBLE PRECISION,
               status TEXT NOT NULL DEFAULT 'draft',
               source_command TEXT NOT NULL DEFAULT '',
               breakdown_json JSONB NOT NULL DEFAULT '{}'::jsonb,
               pdf_path TEXT NOT NULL DEFAULT '',
               created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
               updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
           )"""
    )
    for ddl in (
        "ALTER TABLE gz_quotes ADD COLUMN IF NOT EXISTS gz_customer_uuid TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE gz_quotes ADD COLUMN IF NOT EXISTS gz_customer_code TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE gz_quotes ADD COLUMN IF NOT EXISTS customer_address TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE gz_quotes ADD COLUMN IF NOT EXISTS header_id INT NOT NULL DEFAULT 1",
        "ALTER TABLE gz_quotes ADD COLUMN IF NOT EXISTS terms_id INT NOT NULL DEFAULT 3",
        "ALTER TABLE gz_quotes ADD COLUMN IF NOT EXISTS bank_id INT NOT NULL DEFAULT 3",
        "ALTER TABLE gz_quotes ADD COLUMN IF NOT EXISTS finish_color TEXT NOT NULL DEFAULT 'Matt Black'",
        "ALTER TABLE gz_quotes ADD COLUMN IF NOT EXISTS customer_code TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE gz_quotes ADD COLUMN IF NOT EXISTS notes TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE gz_quotes ADD COLUMN IF NOT EXISTS payment_terms TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE gz_quotes ADD COLUMN IF NOT EXISTS trade_terms TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE gz_quotes ADD COLUMN IF NOT EXISTS delivery_terms TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE gz_quotes ADD COLUMN IF NOT EXISTS valid_until TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE gz_quotes ADD COLUMN IF NOT EXISTS gz_sync_status TEXT NOT NULL DEFAULT 'local'",
        "ALTER TABLE gz_quotes ADD COLUMN IF NOT EXISTS gz_quote_id TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE gz_quotes ADD COLUMN IF NOT EXISTS gz_quote_number TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE gz_quotes ADD COLUMN IF NOT EXISTS gz_status TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE gz_quotes ADD COLUMN IF NOT EXISTS gz_version INT NOT NULL DEFAULT 0",
        "ALTER TABLE gz_quotes ADD COLUMN IF NOT EXISTS gz_revision INT NOT NULL DEFAULT 1",
        "ALTER TABLE gz_quotes ADD COLUMN IF NOT EXISTS gz_owner_name TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE gz_quotes ADD COLUMN IF NOT EXISTS gz_sync_error TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE gz_quotes ADD COLUMN IF NOT EXISTS gz_synced_at TIMESTAMPTZ",
        "ALTER TABLE gz_quotes ADD COLUMN IF NOT EXISTS gz_snapshot_json JSONB NOT NULL DEFAULT '{}'::jsonb",
        "ALTER TABLE gz_quotes ADD COLUMN IF NOT EXISTS external_sent_at TIMESTAMPTZ",
    ):
        cur.execute(ddl)


def get_policy_and_fx() -> dict[str, Any]:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM gz_quote_policy WHERE id=1")
            row = cur.fetchone()
    if not row:
        return {"usd_rate": 6.5, "eur_rate": 7.8, "fx_version": 1, "fx_updated_at": "", "policy": DEFAULT_POLICY, "synced_at": None}
    pol = row.get("policy_json") or {}
    merged = {**DEFAULT_POLICY, **{k: v for k, v in pol.items() if v}}
    return {
        "usd_rate": float(row["usd_rate"] or 6.5),
        "eur_rate": float(row["eur_rate"] or 7.8),
        "fx_version": int(row["fx_version"] or 1),
        "fx_updated_at": row.get("fx_updated_at") or "",
        "policy": merged,
        "synced_at": row["synced_at"].isoformat() if row.get("synced_at") else None,
    }


def find_bom(query: str) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    q = (query or "").strip()
    if not q:
        return None, []
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM gz_bom_models WHERE lower(model)=lower(%s) LIMIT 1", (q,))
            exact = cur.fetchone()
            like = f"%{q}%"
            cur.execute(
                """SELECT model, name, stage, series, dimensions, cutout, image_url, base_cost_cny
                   FROM gz_bom_models
                   WHERE model ILIKE %s OR name ILIKE %s OR series ILIKE %s OR notes ILIKE %s
                   ORDER BY (lower(model)=lower(%s)) DESC, (model ILIKE %s) DESC, synced_at DESC LIMIT 12""",
                (like, like, like, like, q, f"{q}%"),
            )
            cands = cur.fetchall()
            if not exact and cands:
                cur.execute("SELECT * FROM gz_bom_models WHERE model=%s LIMIT 1", (cands[0]["model"],))
                exact = cur.fetchone()
    return exact, cands


def get_component(code: str) -> dict[str, Any] | None:
    if not code:
        return None
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM gz_quote_components WHERE item_code=%s", (code.strip(),))
            return cur.fetchone()


def search_components(slot: str, query: str, limit: int = 12) -> list[dict[str, Any]]:
    raw_tokens = [t.strip() for t in re.split(r"[\s,，、/+]+", (query or "").strip()) if t.strip()]
    clauses, args = [], []
    if slot:
        clauses.append("slot = %s")
        args.append(slot)
    for tok in raw_tokens[:6]:
        alts = [tok]
        low = tok.lower()
        if low in ALIASES:
            alts.append(ALIASES[low])
        sub = []
        for a in alts:
            p = f"%{a}%"
            sub.append("(item_code ILIKE %s OR item_name ILIKE %s OR spec ILIKE %s)")
            args.extend([p, p, p])
        clauses.append("(" + " OR ".join(sub) + ")")
    where = " AND ".join(clauses) if clauses else "TRUE"
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""SELECT item_code, slot, item_name, spec, std_material, latest_purchase, unit_cost_cny
                    FROM gz_quote_components WHERE {where}
                    ORDER BY (unit_cost_cny IS NOT NULL AND unit_cost_cny > 0) DESC,
                             (item_name ILIKE '%%3000K%%' OR spec ILIKE '%%3000K%%') DESC,
                             (item_name ~ '不要|作废|停用') ASC,
                             item_code ASC
                    LIMIT %s""",
                (*args, int(limit)),
            )
            return cur.fetchall()


def recommend_driver(led_row: dict[str, Any] | None, dimming: str = "") -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Recommend a compatible constant-current driver with real price based on LED spec (power/voltage)."""
    spec_text = f"{(led_row or {}).get('item_name', '')} {(led_row or {}).get('spec', '')}"
    pw_m = re.search(r"(\d+(?:\.\d+)?)\s*(?:[-–~]\s*(\d+(?:\.\d+)?))?\s*W\b", spec_text, re.I)
    target_w = float(pw_m.group(2) or pw_m.group(1)) if pw_m else 25.0
    target_w = min(max(target_w, 12.0), 45.0)
    is_dali = "dali" in (dimming or "").lower()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT item_code, slot, item_name, spec, std_material, latest_purchase, unit_cost_cny
                   FROM gz_quote_components
                   WHERE slot='driver' AND unit_cost_cny IS NOT NULL AND unit_cost_cny > 0
                     AND NOT (item_name ~ '磁吸|导轨|三线|四线')
                   ORDER BY item_code ASC"""
            )
            rows = cur.fetchall()
    scored: list[tuple[float, dict[str, Any]]] = []
    for r in rows:
        txt = f"{r['item_name']} {r['spec']}"
        if is_dali and "dali" not in txt.lower():
            continue
        if not is_dali and "dali" in txt.lower():
            continue
        wm = re.search(r"(\d+(?:\.\d+)?)\s*(?:[-–~]\s*(\d+(?:\.\d+)?))?\s*W\b", txt, re.I)
        w = float(wm.group(2) or wm.group(1)) if wm else 25.0
        score = abs(w - target_w)
        if "伊戈尔" in txt or "EAGLERISE" in txt.upper():
            score -= 2.0
        if "外置" in txt:
            score -= 1.0
        if "36V" in spec_text and "36" in txt or "40V" in txt or "42V" in txt:
            score -= 0.5
        scored.append((score, r))
    scored.sort(key=lambda x: (x[0], float(x[1]["unit_cost_cny"] or 999)))
    cands = [x[1] for x in scored[:10]]
    return (cands[0] if cands else None), cands


def get_doc_profiles() -> dict[str, Any]:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT profiles_json FROM gz_quote_policy WHERE id=1")
            row = cur.fetchone()
    raw = (row or {}).get("profiles_json") or {}
    return {
        "headers": list(raw.get("headers") or []),
        "banks": list(raw.get("banks") or []),
        "terms": list(raw.get("terms") or []),
    }


def search_gz_customers(q: str, limit: int = 15) -> list[dict[str, Any]]:
    s = (q or "").strip()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            if not s:
                cur.execute(
                    "SELECT public_id, code, name, name_en, country_code, address, owner_user_id FROM gz_erp_customers ORDER BY synced_at DESC, code ASC LIMIT %s",
                    (int(limit),),
                )
            else:
                like = f"%{s}%"
                cur.execute(
                    """SELECT public_id, code, name, name_en, country_code, address, owner_user_id
                       FROM gz_erp_customers
                       WHERE code ILIKE %s OR name ILIKE %s OR name_en ILIKE %s OR address ILIKE %s
                       ORDER BY (lower(code)=lower(%s)) DESC, (code ILIKE %s) DESC, name ASC LIMIT %s""",
                    (like, like, like, like, s, f"{s}%", int(limit)),
                )
            return cur.fetchall()


def get_gz_customer(public_id: str) -> dict[str, Any] | None:
    if not public_id:
        return None
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT public_id, code, name, name_en, country_code, address, owner_user_id FROM gz_erp_customers WHERE public_id=%s LIMIT 1",
                (public_id.strip(),),
            )
            return cur.fetchone()
