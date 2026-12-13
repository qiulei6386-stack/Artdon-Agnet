-- Stage 8 PostgreSQL schema: Tokyo-retained order handoff packages awaiting Guangzhou one-click import
CREATE TABLE IF NOT EXISTS wf_order_handoffs (
    id SERIAL PRIMARY KEY,
    handoff_uid TEXT UNIQUE NOT NULL,
    task_id INTEGER REFERENCES wf_tasks(id) ON DELETE SET NULL,
    quote_id INTEGER NOT NULL REFERENCES wf_quotations(id) ON DELETE CASCADE,
    followup_id INTEGER REFERENCES wf_followups(id) ON DELETE SET NULL,
    gz_quote_id TEXT NOT NULL DEFAULT '',
    gz_quote_number TEXT NOT NULL DEFAULT '',
    customer_id INTEGER,
    customer_code TEXT NOT NULL DEFAULT '',
    customer_name TEXT NOT NULL DEFAULT '',
    po_number TEXT NOT NULL DEFAULT '',
    confirmation_summary TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'retained_jp' CHECK (status IN ('retained_jp', 'confirmed_ready_import', 'imported_by_gz', 'cancelled')),
    confirmed_by TEXT NOT NULL DEFAULT '',
    confirmed_at TIMESTAMPTZ,
    package_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    gz_import_result_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    imported_by TEXT NOT NULL DEFAULT '',
    imported_at TIMESTAMPTZ,
    created_by TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_wf_order_handoffs_quote ON wf_order_handoffs (quote_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_wf_order_handoffs_status ON wf_order_handoffs (status, id DESC);
