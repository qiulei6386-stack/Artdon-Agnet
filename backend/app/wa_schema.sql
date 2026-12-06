CREATE TABLE IF NOT EXISTS whatsapp_config (
    id INT PRIMARY KEY DEFAULT 1,
    enabled BOOLEAN NOT NULL DEFAULT FALSE,
    phone_number_id TEXT NOT NULL DEFAULT '',
    waba_id TEXT NOT NULL DEFAULT '',
    display_phone TEXT NOT NULL DEFAULT '',
    verified_name TEXT NOT NULL DEFAULT '',
    quality_rating TEXT NOT NULL DEFAULT '',
    graph_version TEXT NOT NULL DEFAULT 'v22.0',
    access_token_enc TEXT NOT NULL DEFAULT '',
    app_secret_enc TEXT NOT NULL DEFAULT '',
    verify_token TEXT NOT NULL DEFAULT '',
    last_test_status TEXT NOT NULL DEFAULT '',
    last_webhook_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS whatsapp_templates (
    id SERIAL PRIMARY KEY,
    meta_id TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'en_US',
    category TEXT NOT NULL DEFAULT 'MARKETING',
    status TEXT NOT NULL DEFAULT 'APPROVED',
    components_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    synced_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(name, language)
);

CREATE TABLE IF NOT EXISTS whatsapp_messages (
    id SERIAL PRIMARY KEY,
    lead_id INT REFERENCES crm_leads(id) ON DELETE SET NULL,
    wa_id TEXT NOT NULL,
    contact_name TEXT NOT NULL DEFAULT '',
    direction TEXT NOT NULL,
    msg_type TEXT NOT NULL DEFAULT 'text',
    wamid TEXT UNIQUE,
    body TEXT NOT NULL DEFAULT '',
    template_name TEXT NOT NULL DEFAULT '',
    media_id TEXT NOT NULL DEFAULT '',
    media_mime TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'received',
    error_detail TEXT NOT NULL DEFAULT '',
    reply_draft TEXT NOT NULL DEFAULT '',
    reply_status TEXT NOT NULL DEFAULT 'none',
    raw_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_wa_msg_lead ON whatsapp_messages(lead_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_wa_msg_waid ON whatsapp_messages(wa_id, created_at DESC);
