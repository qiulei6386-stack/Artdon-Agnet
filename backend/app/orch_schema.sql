-- Stage 1: Multi-Agent Orchestrator & Unified Model Router schema (additive, idempotent)

CREATE TABLE IF NOT EXISTS wf_agents (
    agent_key TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    role_desc TEXT NOT NULL DEFAULT '',
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    modality TEXT NOT NULL DEFAULT 'text',
    complexity TEXT NOT NULL DEFAULT 'medium',
    primary_provider TEXT NOT NULL DEFAULT '',
    primary_model TEXT NOT NULL DEFAULT '',
    fallback_provider TEXT NOT NULL DEFAULT '',
    fallback_model TEXT NOT NULL DEFAULT '',
    system_prompt TEXT NOT NULL DEFAULT '',
    prompt_version INTEGER NOT NULL DEFAULT 1,
    api_scopes_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    require_human_approval BOOLEAN NOT NULL DEFAULT FALSE,
    timeout_s INTEGER NOT NULL DEFAULT 45,
    max_retries INTEGER NOT NULL DEFAULT 1,
    max_tokens INTEGER NOT NULL DEFAULT 2048,
    daily_budget_usd NUMERIC(10, 4) NOT NULL DEFAULT 5.0000,
    priority INTEGER NOT NULL DEFAULT 50,
    trigger_modes_json JSONB NOT NULL DEFAULT '["manual","api"]'::jsonb,
    updated_by TEXT NOT NULL DEFAULT 'system',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS wf_agent_prompt_versions (
    id SERIAL PRIMARY KEY,
    agent_key TEXT NOT NULL REFERENCES wf_agents(agent_key) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    system_prompt TEXT NOT NULL DEFAULT '',
    model_snapshot_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    note TEXT NOT NULL DEFAULT '',
    created_by TEXT NOT NULL DEFAULT 'system',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (agent_key, version)
);

CREATE TABLE IF NOT EXISTS wf_model_policies (
    policy_key TEXT PRIMARY KEY,
    provider TEXT NOT NULL DEFAULT '',
    model_pattern TEXT NOT NULL DEFAULT '*',
    input_usd_per_1m NUMERIC(10, 4) NOT NULL DEFAULT 0.0000,
    output_usd_per_1m NUMERIC(10, 4) NOT NULL DEFAULT 0.0000,
    max_concurrency INTEGER NOT NULL DEFAULT 4,
    daily_budget_usd NUMERIC(10, 4) NOT NULL DEFAULT 15.0000,
    monthly_budget_usd NUMERIC(10, 4) NOT NULL DEFAULT 250.0000,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS wf_tasks (
    id SERIAL PRIMARY KEY,
    task_uid TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    trigger_type TEXT NOT NULL DEFAULT 'manual',
    created_by TEXT NOT NULL DEFAULT 'admin',
    customer_name TEXT NOT NULL DEFAULT '',
    gz_customer_uuid TEXT NOT NULL DEFAULT '',
    gz_customer_code TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'queued',
    current_step_no INTEGER NOT NULL DEFAULT 0,
    input_text TEXT NOT NULL DEFAULT '',
    context_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    config_snapshot_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    error TEXT NOT NULL DEFAULT '',
    total_tokens_in INTEGER NOT NULL DEFAULT 0,
    total_tokens_out INTEGER NOT NULL DEFAULT 0,
    total_cost_usd NUMERIC(12, 6) NOT NULL DEFAULT 0,
    gz_sync_status TEXT NOT NULL DEFAULT 'none',
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS wf_task_nodes (
    id SERIAL PRIMARY KEY,
    task_id INTEGER NOT NULL REFERENCES wf_tasks(id) ON DELETE CASCADE,
    step_no INTEGER NOT NULL,
    agent_key TEXT NOT NULL,
    label TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    require_approval BOOLEAN NOT NULL DEFAULT FALSE,
    approved_by TEXT NOT NULL DEFAULT '',
    approved_at TIMESTAMPTZ,
    provider TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    prompt_version INTEGER NOT NULL DEFAULT 1,
    attempt INTEGER NOT NULL DEFAULT 0,
    input_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    output_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    error TEXT NOT NULL DEFAULT '',
    latency_ms INTEGER NOT NULL DEFAULT 0,
    tokens_in INTEGER NOT NULL DEFAULT 0,
    tokens_out INTEGER NOT NULL DEFAULT 0,
    thoughts_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd NUMERIC(12, 6) NOT NULL DEFAULT 0,
    idempotency_key TEXT NOT NULL DEFAULT '',
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (task_id, step_no)
);

CREATE TABLE IF NOT EXISTS wf_model_calls (
    id SERIAL PRIMARY KEY,
    task_id INTEGER,
    node_id INTEGER,
    agent_key TEXT NOT NULL DEFAULT '',
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    modality TEXT NOT NULL DEFAULT 'text',
    is_fallback BOOLEAN NOT NULL DEFAULT FALSE,
    ok BOOLEAN NOT NULL DEFAULT TRUE,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    tokens_in INTEGER NOT NULL DEFAULT 0,
    tokens_out INTEGER NOT NULL DEFAULT 0,
    thoughts_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd NUMERIC(12, 6) NOT NULL DEFAULT 0,
    error TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_wf_tasks_status_created ON wf_tasks (status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_wf_task_nodes_task_step ON wf_task_nodes (task_id, step_no);
CREATE INDEX IF NOT EXISTS idx_wf_model_calls_created ON wf_model_calls (created_at DESC, agent_key, provider);

CREATE TABLE IF NOT EXISTS wf_bridge_audit_logs (
    id BIGSERIAL PRIMARY KEY,
    direction TEXT NOT NULL DEFAULT 'outbound',
    method TEXT NOT NULL,
    endpoint TEXT NOT NULL,
    actor TEXT NOT NULL DEFAULT '',
    status_code INTEGER NOT NULL DEFAULT 0,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    ok BOOLEAN NOT NULL DEFAULT FALSE,
    error TEXT NOT NULL DEFAULT '',
    request_nonce TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS wf_gz_sync_outbox (
    id BIGSERIAL PRIMARY KEY,
    idempotency_key TEXT UNIQUE NOT NULL,
    entity_type TEXT NOT NULL,
    task_id INTEGER REFERENCES wf_tasks(id) ON DELETE SET NULL,
    payload_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'syncing', 'acked', 'failed')),
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT NOT NULL DEFAULT '',
    gz_ref_id TEXT NOT NULL DEFAULT '',
    next_retry_at TIMESTAMPTZ,
    acked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_wf_bridge_audit_created ON wf_bridge_audit_logs (created_at DESC, ok);
CREATE INDEX IF NOT EXISTS idx_wf_gz_outbox_status ON wf_gz_sync_outbox (status, next_retry_at, created_at);

CREATE TABLE IF NOT EXISTS wf_sourcing_candidates (
    id SERIAL PRIMARY KEY,
    task_id INTEGER NOT NULL REFERENCES wf_tasks(id) ON DELETE CASCADE,
    temp_product_id TEXT NOT NULL,
    supplier_code TEXT NOT NULL DEFAULT '',
    supplier_name TEXT NOT NULL DEFAULT '',
    supplier_model TEXT NOT NULL DEFAULT '',
    product_name TEXT NOT NULL DEFAULT '',
    source_doc_id TEXT NOT NULL DEFAULT '',
    source_version_id TEXT NOT NULL DEFAULT '',
    source_title TEXT NOT NULL DEFAULT '',
    source_location TEXT NOT NULL DEFAULT '',
    data_version TEXT NOT NULL DEFAULT 'v1',
    match_tier TEXT NOT NULL DEFAULT 'near_match' CHECK (match_tier IN ('exact', 'near_match', 'alternative', 'manual')),
    match_score NUMERIC(5, 2) NOT NULL DEFAULT 0,
    hard_checks_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    differences_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    recommendation_reason TEXT NOT NULL DEFAULT '',
    specs_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    images_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    purchase_price NUMERIC(12, 4),
    price_currency TEXT NOT NULL DEFAULT 'CNY',
    tax_note TEXT NOT NULL DEFAULT '',
    moq INTEGER,
    lead_time_days TEXT NOT NULL DEFAULT '',
    price_valid_until TEXT NOT NULL DEFAULT '',
    price_valid_status TEXT NOT NULL DEFAULT 'unverified',
    review_status TEXT NOT NULL DEFAULT 'candidate',
    selected BOOLEAN NOT NULL DEFAULT FALSE,
    sort_order INTEGER NOT NULL DEFAULT 0,
    data_card_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_wf_sourcing_cand_task ON wf_sourcing_candidates (task_id, selected DESC, match_score DESC, id ASC);

CREATE TABLE IF NOT EXISTS wf_quotations (
    id SERIAL PRIMARY KEY,
    quote_uid TEXT UNIQUE NOT NULL,
    quote_number TEXT NOT NULL DEFAULT '',
    version INTEGER NOT NULL DEFAULT 1,
    parent_quote_id INTEGER,
    task_id INTEGER REFERENCES wf_tasks(id) ON DELETE SET NULL,
    customer_id INTEGER,
    customer_code TEXT NOT NULL DEFAULT '',
    customer_name TEXT NOT NULL DEFAULT '',
    customer_level TEXT NOT NULL DEFAULT 'P3',
    currency TEXT NOT NULL DEFAULT 'USD',
    fx_rate NUMERIC(10, 4) NOT NULL DEFAULT 6.5,
    fx_version INTEGER NOT NULL DEFAULT 1,
    pricing_mode TEXT NOT NULL DEFAULT 'level',
    multiplier NUMERIC(6, 3) NOT NULL DEFAULT 1.8,
    margin_target_pct NUMERIC(5, 2) NOT NULL DEFAULT 35.0,
    min_margin_pct NUMERIC(5, 2) NOT NULL DEFAULT 30.0,
    tax_rate_pct NUMERIC(5, 2) NOT NULL DEFAULT 0.0,
    header_id INTEGER NOT NULL DEFAULT 1,
    bank_id INTEGER NOT NULL DEFAULT 3,
    terms_id INTEGER NOT NULL DEFAULT 3,
    payment_terms TEXT NOT NULL DEFAULT '30% Deposit, 70% Balance before shipment',
    delivery_terms TEXT NOT NULL DEFAULT '25-35 Days After Confirmed',
    trade_terms TEXT NOT NULL DEFAULT 'EXWORK',
    valid_until TEXT NOT NULL DEFAULT '',
    packaging_fee NUMERIC(12, 2) NOT NULL DEFAULT 0,
    freight_fee NUMERIC(12, 2) NOT NULL DEFAULT 0,
    other_fee NUMERIC(12, 2) NOT NULL DEFAULT 0,
    subtotal NUMERIC(14, 2) NOT NULL DEFAULT 0,
    grand_total NUMERIC(14, 2) NOT NULL DEFAULT 0,
    total_cost_quote NUMERIC(14, 2) NOT NULL DEFAULT 0,
    avg_margin_pct NUMERIC(6, 2) NOT NULL DEFAULT 0,
    lines_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    rules_snapshot_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    validation_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    locked_snapshot_json JSONB,
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'pending_review', 'approved', 'rejected', 'superseded')),
    pdf_path TEXT NOT NULL DEFAULT '',
    excel_path TEXT NOT NULL DEFAULT '',
    created_by TEXT NOT NULL DEFAULT '',
    approved_by TEXT NOT NULL DEFAULT '',
    approved_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_wf_quotations_task ON wf_quotations (task_id, version DESC, id DESC);

ALTER TABLE wf_quotations ADD COLUMN IF NOT EXISTS gz_quote_id TEXT NOT NULL DEFAULT '';
ALTER TABLE wf_quotations ADD COLUMN IF NOT EXISTS gz_quote_number TEXT NOT NULL DEFAULT '';
ALTER TABLE wf_quotations ADD COLUMN IF NOT EXISTS gz_sync_status TEXT NOT NULL DEFAULT 'not_synced';
ALTER TABLE wf_quotations ADD COLUMN IF NOT EXISTS gz_synced_at TIMESTAMPTZ;
ALTER TABLE wf_quotations ADD COLUMN IF NOT EXISTS gz_sync_error TEXT NOT NULL DEFAULT '';

CREATE TABLE IF NOT EXISTS wf_quote_audit_logs (
    id SERIAL PRIMARY KEY,
    quote_id INTEGER NOT NULL REFERENCES wf_quotations(id) ON DELETE CASCADE,
    task_id INTEGER,
    version INTEGER NOT NULL DEFAULT 1,
    action TEXT NOT NULL,
    actor TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    diff_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_wf_quote_audit_qid ON wf_quote_audit_logs (quote_id, id DESC);

CREATE TABLE IF NOT EXISTS wf_email_tasks (
    id SERIAL PRIMARY KEY,
    email_uid TEXT UNIQUE NOT NULL,
    task_id INTEGER REFERENCES wf_tasks(id) ON DELETE SET NULL,
    quote_id INTEGER REFERENCES wf_quotations(id) ON DELETE SET NULL,
    gz_quote_id TEXT NOT NULL DEFAULT '',
    gz_quote_number TEXT NOT NULL DEFAULT '',
    customer_id INTEGER,
    customer_code TEXT NOT NULL DEFAULT '',
    customer_name TEXT NOT NULL DEFAULT '',
    language TEXT NOT NULL DEFAULT 'en',
    account_id TEXT NOT NULL DEFAULT 'legacy-1',
    sender_email TEXT NOT NULL DEFAULT '',
    sender_name TEXT NOT NULL DEFAULT '',
    to_email TEXT NOT NULL DEFAULT '',
    cc_emails TEXT NOT NULL DEFAULT '',
    bcc_emails TEXT NOT NULL DEFAULT '',
    subject TEXT NOT NULL DEFAULT '',
    greeting TEXT NOT NULL DEFAULT '',
    body_text TEXT NOT NULL DEFAULT '',
    body_html TEXT NOT NULL DEFAULT '',
    signature TEXT NOT NULL DEFAULT '',
    followup_suggestion TEXT NOT NULL DEFAULT '',
    attachments_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    safety_check_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    delivery_mode TEXT NOT NULL DEFAULT 'immediate' CHECK (delivery_mode IN ('immediate', 'scheduled', 'local_work_hours')),
    customer_timezone TEXT NOT NULL DEFAULT 'UTC',
    scheduled_at TIMESTAMPTZ,
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'pending_review', 'approved', 'queued', 'sending', 'sent', 'failed', 'unknown', 'cancelled')),
    approved_by TEXT NOT NULL DEFAULT '',
    approved_at TIMESTAMPTZ,
    gz_intent_id TEXT NOT NULL DEFAULT '',
    provider_message_id TEXT NOT NULL DEFAULT '',
    provider_receipt TEXT NOT NULL DEFAULT '',
    sent_copy_state TEXT NOT NULL DEFAULT '',
    sent_at TIMESTAMPTZ,
    attempt_count INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3,
    last_error TEXT NOT NULL DEFAULT '',
    gz_sync_status TEXT NOT NULL DEFAULT 'not_synced' CHECK (gz_sync_status IN ('not_synced', 'pending', 'acked', 'failed')),
    gz_customer_followup_id BIGINT,
    gz_quote_followup_id BIGINT,
    gz_synced_at TIMESTAMPTZ,
    gz_sync_error TEXT NOT NULL DEFAULT '',
    created_by TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_wf_email_tasks_quote ON wf_email_tasks (quote_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_wf_email_tasks_queue ON wf_email_tasks (status, scheduled_at, id);
