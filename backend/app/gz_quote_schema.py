"""PostgreSQL DDL migration for Guangzhou ERP BOMs, components, std configs, FX & quote mirror."""
from typing import Any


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
    cur.execute(
        """CREATE TABLE IF NOT EXISTS gz_bom_visual (
               model TEXT PRIMARY KEY,
               image_sha TEXT NOT NULL DEFAULT '',
               image_url TEXT NOT NULL DEFAULT '',
               vec BYTEA NOT NULL,
               updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
           )"""
    )
