-- Soulighting AI Workflow Center PostgreSQL Schema

CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'admin',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS llm_providers (
    provider TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    base_url TEXT NOT NULL DEFAULT '',
    api_key TEXT NOT NULL DEFAULT '',
    default_model TEXT NOT NULL DEFAULT '',
    models_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    last_status TEXT NOT NULL DEFAULT '',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS llm_task_routes (
    task_key TEXT PRIMARY KEY,
    task_name TEXT NOT NULL,
    mode TEXT NOT NULL DEFAULT 'demo',
    provider TEXT NOT NULL DEFAULT 'openai',
    model TEXT NOT NULL DEFAULT '',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS llm_usage_logs (
    id SERIAL PRIMARY KEY,
    task_key TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    ok BOOLEAN NOT NULL,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    tokens_in INTEGER NOT NULL DEFAULT 0,
    tokens_out INTEGER NOT NULL DEFAULT 0,
    error TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS erp_materials (
    sku TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    unit_cost_usd NUMERIC(12, 4),
    stock_qty INTEGER NOT NULL DEFAULT 0,
    lead_days INTEGER NOT NULL DEFAULT 20,
    source TEXT NOT NULL DEFAULT 'baseline',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS erp_fx_rates (
    currency TEXT PRIMARY KEY,
    rate_from_usd NUMERIC(14, 6) NOT NULL,
    as_of DATE NOT NULL DEFAULT CURRENT_DATE,
    source TEXT NOT NULL DEFAULT 'baseline',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS crm_leads (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    country TEXT NOT NULL DEFAULT '',
    city TEXT NOT NULL DEFAULT '',
    tz_offset INTEGER NOT NULL DEFAULT 0,
    lang TEXT NOT NULL DEFAULT '英语',
    domain TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL DEFAULT '',
    contact TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '手动录入',
    status TEXT NOT NULL DEFAULT 'new',
    in_crm BOOLEAN NOT NULL DEFAULT FALSE,
    manual_takeover BOOLEAN NOT NULL DEFAULT FALSE,
    profile_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    ai_note TEXT NOT NULL DEFAULT '',
    review_note TEXT NOT NULL DEFAULT '',
    research_status TEXT NOT NULL DEFAULT 'pending',
    research_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    dossier_pdf_path TEXT NOT NULL DEFAULT '',
    researched_at TIMESTAMPTZ,
    gz_sync_status TEXT NOT NULL DEFAULT 'none',
    gz_customer_code TEXT NOT NULL DEFAULT '',
    gz_customer_uuid TEXT NOT NULL DEFAULT '',
    gz_owner_name TEXT NOT NULL DEFAULT 'SUKIE',
    gz_sync_error TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS outreach_touches (
    id SERIAL PRIMARY KEY,
    lead_id INTEGER NOT NULL REFERENCES crm_leads(id) ON DELETE CASCADE,
    seq INTEGER NOT NULL,
    touch_name TEXT NOT NULL,
    subject TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    html_body TEXT NOT NULL DEFAULT '',
    scheduled_utc TIMESTAMPTZ,
    status TEXT NOT NULL DEFAULT 'draft',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS lead_messages (
    id SERIAL PRIMARY KEY,
    lead_id INTEGER NOT NULL REFERENCES crm_leads(id) ON DELETE CASCADE,
    channel TEXT NOT NULL DEFAULT 'email',
    direction TEXT NOT NULL DEFAULT 'in',
    body TEXT NOT NULL,
    attachment TEXT NOT NULL DEFAULT '',
    extracted_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    missing_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    reply_draft TEXT NOT NULL DEFAULT '',
    reply_status TEXT NOT NULL DEFAULT 'none',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS quotes (
    id SERIAL PRIMARY KEY,
    qid TEXT UNIQUE NOT NULL,
    lead_id INTEGER REFERENCES crm_leads(id) ON DELETE SET NULL,
    customer TEXT NOT NULL,
    product TEXT NOT NULL,
    power INTEGER NOT NULL,
    chip TEXT NOT NULL,
    driver TEXT NOT NULL,
    acc TEXT NOT NULL DEFAULT '无',
    qty INTEGER NOT NULL,
    currency TEXT NOT NULL DEFAULT 'USD',
    margin NUMERIC(6, 4) NOT NULL DEFAULT 0.28,
    version INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'draft',
    reject_reason TEXT NOT NULL DEFAULT '',
    rules_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    cost_items_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    missing_skus_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    unit_cost_usd NUMERIC(12, 4),
    unit_price NUMERIC(12, 2),
    total_price NUMERIC(14, 2),
    lead_days INTEGER NOT NULL DEFAULT 20,
    pdf_path TEXT NOT NULL DEFAULT '',
    source_command TEXT NOT NULL DEFAULT '',
    parsed_by TEXT NOT NULL DEFAULT 'rules',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS orders (
    id SERIAL PRIMARY KEY,
    oid TEXT UNIQUE NOT NULL,
    quote_id INTEGER NOT NULL REFERENCES quotes(id) ON DELETE RESTRICT,
    lead_id INTEGER REFERENCES crm_leads(id) ON DELETE SET NULL,
    customer TEXT NOT NULL,
    currency TEXT NOT NULL,
    total_price NUMERIC(14, 2) NOT NULL,
    status TEXT NOT NULL DEFAULT 'created_tokyo',
    erp_sync_status TEXT NOT NULL DEFAULT 'pending_gz',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS doc_jobs (
    id SERIAL PRIMARY KEY,
    model_code TEXT NOT NULL,
    filename TEXT NOT NULL,
    file_path TEXT NOT NULL,
    machine TEXT NOT NULL DEFAULT '办公室 M4 Max · 64GB',
    render_status TEXT NOT NULL DEFAULT 'queued',
    cad_status TEXT NOT NULL DEFAULT 'queued',
    ds_status TEXT NOT NULL DEFAULT 'waiting',
    approval_status TEXT NOT NULL DEFAULT 'pending',
    version INTEGER NOT NULL DEFAULT 1,
    reject_reason TEXT NOT NULL DEFAULT '',
    render_artifact TEXT NOT NULL DEFAULT '',
    cad_artifact TEXT NOT NULL DEFAULT '',
    specs_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    pdf_path TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS idempotency_keys (
    idem_key TEXT PRIMARY KEY,
    result_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS workflow_events (
    id SERIAL PRIMARY KEY,
    scene TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    message TEXT NOT NULL,
    payload_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS system_configs (
    sys_key TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    description TEXT NOT NULL,
    endpoint_url TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'unconnected',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS worker_heartbeats (
    worker_name TEXT PRIMARY KEY,
    capabilities_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    last_seen TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS lead_search_campaigns (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    country TEXT NOT NULL,
    city TEXT NOT NULL DEFAULT '',
    tz_offset INTEGER NOT NULL DEFAULT 7,
    keywords TEXT NOT NULL,
    max_results INTEGER NOT NULL DEFAULT 5,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    schedule_hour_utc INTEGER NOT NULL DEFAULT 1,
    last_run_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS lead_discovery_runs (
    id SERIAL PRIMARY KEY,
    campaign_id INTEGER REFERENCES lead_search_campaigns(id) ON DELETE SET NULL,
    country TEXT NOT NULL,
    city TEXT NOT NULL DEFAULT '',
    keywords TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'running',
    found_raw INTEGER NOT NULL DEFAULT 0,
    verified_sites INTEGER NOT NULL DEFAULT 0,
    created_leads INTEGER NOT NULL DEFAULT 0,
    skipped_duplicates INTEGER NOT NULL DEFAULT 0,
    error TEXT NOT NULL DEFAULT '',
    details_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS product_catalog (
    slug TEXT PRIMARY KEY,
    category TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL,
    headline TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    image_url TEXT NOT NULL DEFAULT '',
    scene_image_url TEXT NOT NULL DEFAULT '',
    catalogue_pdf_url TEXT NOT NULL DEFAULT '',
    specs_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    url TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS artdon_projects (
    slug TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    sector TEXT NOT NULL DEFAULT '',
    location TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    image_url TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
