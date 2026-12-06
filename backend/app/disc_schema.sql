-- 客户搜索 Agent：在原有 lead_search_campaigns / lead_discovery_runs / crm_leads 之上做加法，旧数据与 id 全部保留

CREATE TABLE IF NOT EXISTS discovery_presets (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    config_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 计划 = 原 lead_search_campaigns，补充完整配置与本地时区规则
ALTER TABLE lead_search_campaigns ADD COLUMN IF NOT EXISTS config_json JSONB NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE lead_search_campaigns ADD COLUMN IF NOT EXISTS rule_json JSONB NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE lead_search_campaigns ADD COLUMN IF NOT EXISTS next_run_at TIMESTAMPTZ;
ALTER TABLE lead_search_campaigns ADD COLUMN IF NOT EXISTS preset_id INTEGER;
ALTER TABLE lead_search_campaigns ADD COLUMN IF NOT EXISTS archived BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE lead_search_campaigns ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

-- 运行 = 原 lead_discovery_runs，补充冻结配置、触发方式、心跳与幂等键
ALTER TABLE lead_discovery_runs ADD COLUMN IF NOT EXISTS trigger TEXT NOT NULL DEFAULT 'legacy';
ALTER TABLE lead_discovery_runs ADD COLUMN IF NOT EXISTS config_json JSONB NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE lead_discovery_runs ADD COLUMN IF NOT EXISTS scheduled_for TIMESTAMPTZ;
ALTER TABLE lead_discovery_runs ADD COLUMN IF NOT EXISTS idem_key TEXT;
ALTER TABLE lead_discovery_runs ADD COLUMN IF NOT EXISTS stats_json JSONB NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE lead_discovery_runs ADD COLUMN IF NOT EXISTS heartbeat_at TIMESTAMPTZ;
ALTER TABLE lead_discovery_runs ADD COLUMN IF NOT EXISTS note TEXT NOT NULL DEFAULT '';
CREATE UNIQUE INDEX IF NOT EXISTS lead_discovery_runs_idem ON lead_discovery_runs (idem_key) WHERE idem_key IS NOT NULL;

CREATE TABLE IF NOT EXISTS discovery_channel_runs (
    id SERIAL PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES lead_discovery_runs(id) ON DELETE CASCADE,
    channel TEXT NOT NULL,
    method TEXT NOT NULL,
    provider TEXT NOT NULL DEFAULT '',
    attempt INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'queued',
    user_terms TEXT NOT NULL DEFAULT '',
    sent_queries JSONB NOT NULL DEFAULT '[]'::jsonb,
    returned_queries JSONB,
    hit_count INTEGER NOT NULL DEFAULT 0,
    quota_used INTEGER NOT NULL DEFAULT 0,
    error TEXT NOT NULL DEFAULT '',
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS discovery_channel_runs_run ON discovery_channel_runs (run_id);

-- 每一次来源命中；公司（crm_leads）与来源一对多
CREATE TABLE IF NOT EXISTS discovery_hits (
    id SERIAL PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES lead_discovery_runs(id) ON DELETE CASCADE,
    channel_run_id INTEGER REFERENCES discovery_channel_runs(id) ON DELETE SET NULL,
    channel TEXT NOT NULL,
    method TEXT NOT NULL,
    provider TEXT NOT NULL DEFAULT '',
    source_kind TEXT NOT NULL DEFAULT 'company_site',
    url TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    snippet TEXT NOT NULL DEFAULT '',
    platform_id TEXT NOT NULL DEFAULT '',
    claimed_name TEXT NOT NULL DEFAULT '',
    claimed_website TEXT NOT NULL DEFAULT '',
    query_sent TEXT NOT NULL DEFAULT '',
    verify_status TEXT NOT NULL DEFAULT 'pending',
    verify_reason TEXT NOT NULL DEFAULT '',
    verified_domain TEXT NOT NULL DEFAULT '',
    verified_url TEXT NOT NULL DEFAULT '',
    located_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    link_evidence JSONB NOT NULL DEFAULT '[]'::jsonb,
    lead_id INTEGER REFERENCES crm_leads(id) ON DELETE SET NULL,
    outcome TEXT NOT NULL DEFAULT 'pending',
    outcome_reason TEXT NOT NULL DEFAULT '',
    review_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS discovery_hits_once ON discovery_hits (run_id, channel, method, url);
CREATE INDEX IF NOT EXISTS discovery_hits_lead ON discovery_hits (lead_id);

-- 带时间戳的运行事件（时间线实录）
CREATE TABLE IF NOT EXISTS discovery_events (
    id SERIAL PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES lead_discovery_runs(id) ON DELETE CASCADE,
    channel_run_id INTEGER,
    hit_id INTEGER,
    lead_id INTEGER,
    kind TEXT NOT NULL,
    channel TEXT NOT NULL DEFAULT '',
    message TEXT NOT NULL,
    payload_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS discovery_events_run ON discovery_events (run_id, id);

-- 渠道凭据（只存在服务器数据库，接口不回显）
CREATE TABLE IF NOT EXISTS discovery_credentials (
    channel TEXT PRIMARY KEY,
    api_key TEXT NOT NULL DEFAULT '',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
