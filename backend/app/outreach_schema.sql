CREATE TABLE IF NOT EXISTS outreach_mailboxes (
    id SERIAL PRIMARY KEY,
    email TEXT UNIQUE NOT NULL,
    domain TEXT NOT NULL,
    display_name TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'custom_smtp',
    gz_account_id TEXT NOT NULL DEFAULT '',
    gz_owner_name TEXT NOT NULL DEFAULT '',
    smtp_host TEXT NOT NULL DEFAULT '',
    smtp_port INT NOT NULL DEFAULT 465,
    smtp_secure TEXT NOT NULL DEFAULT 'ssl',
    smtp_user TEXT NOT NULL DEFAULT '',
    smtp_pass_enc TEXT NOT NULL DEFAULT '',
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    is_default BOOLEAN NOT NULL DEFAULT FALSE,
    daily_limit INT NOT NULL DEFAULT 30,
    sent_today INT NOT NULL DEFAULT 0,
    sent_today_date DATE,
    last_sent_at TIMESTAMPTZ,
    last_error TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS outreach_weekly_templates (
    id SERIAL PRIMARY KEY,
    week_key TEXT NOT NULL,
    variant_no INT NOT NULL DEFAULT 1,
    layout_style TEXT NOT NULL,
    name TEXT NOT NULL,
    design_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    generated_by TEXT NOT NULL DEFAULT 'ai',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE outreach_touches ADD COLUMN IF NOT EXISTS mailbox_id INT REFERENCES outreach_mailboxes(id) ON DELETE SET NULL;
ALTER TABLE outreach_touches ADD COLUMN IF NOT EXISTS sender_email TEXT NOT NULL DEFAULT '';
ALTER TABLE outreach_touches ADD COLUMN IF NOT EXISTS template_id INT REFERENCES outreach_weekly_templates(id) ON DELETE SET NULL;
ALTER TABLE outreach_touches ADD COLUMN IF NOT EXISTS layout_style TEXT NOT NULL DEFAULT '';
ALTER TABLE outreach_touches ADD COLUMN IF NOT EXISTS card_image_path TEXT NOT NULL DEFAULT '';
ALTER TABLE outreach_touches ADD COLUMN IF NOT EXISTS sent_at TIMESTAMPTZ;
ALTER TABLE outreach_touches ADD COLUMN IF NOT EXISTS message_id TEXT NOT NULL DEFAULT '';
ALTER TABLE outreach_touches ADD COLUMN IF NOT EXISTS send_error TEXT NOT NULL DEFAULT '';
ALTER TABLE outreach_touches ADD COLUMN IF NOT EXISTS provider_receipt TEXT NOT NULL DEFAULT '';
ALTER TABLE outreach_touches ADD COLUMN IF NOT EXISTS target_email_override TEXT NOT NULL DEFAULT '';
