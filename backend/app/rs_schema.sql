-- 企业深度背调：只做加法。初筛分、背调任务、证据、结论、报告版本、按用户的阅读状态、CRM 审阅决定分别保存

CREATE TABLE IF NOT EXISTS research_settings (
    key TEXT PRIMARY KEY,
    value JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 证据：每条来源一行。同一条公告被多个网站转载时 independent_key 相同，只算一个独立出处
CREATE TABLE IF NOT EXISTS research_evidence (
    id SERIAL PRIMARY KEY,
    lead_id INTEGER NOT NULL REFERENCES crm_leads(id) ON DELETE CASCADE,
    task_id INTEGER,
    run_id INTEGER,
    hit_id INTEGER,
    origin TEXT NOT NULL DEFAULT 'discovery',
    source_type TEXT NOT NULL DEFAULT 'company_site',
    url TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    excerpt TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    content_hash TEXT NOT NULL,
    independent_key TEXT NOT NULL,
    published_at TEXT NOT NULL DEFAULT '',
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    sample TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS research_evidence_once ON research_evidence (lead_id, url, content_hash);
CREATE INDEX IF NOT EXISTS research_evidence_lead ON research_evidence (lead_id);

-- 初筛匹配分（0–100），与历史 fit_grade 并存；旧等级不换算
CREATE TABLE IF NOT EXISTS lead_screenings (
    id SERIAL PRIMARY KEY,
    lead_id INTEGER NOT NULL REFERENCES crm_leads(id) ON DELETE CASCADE,
    run_id INTEGER,
    score INTEGER NOT NULL,
    breakdown_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    facts_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    rule_version TEXT NOT NULL,
    input_hash TEXT NOT NULL,
    trigger TEXT NOT NULL DEFAULT 'discovery',
    actor TEXT NOT NULL DEFAULT 'system',
    crossed_threshold BOOLEAN NOT NULL DEFAULT FALSE,
    scored_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS lead_screenings_lead ON lead_screenings (lead_id, id);

-- 背调任务：同一客户 + 同一输入证据 + 同一规则版本只有一个有效任务
CREATE TABLE IF NOT EXISTS research_tasks (
    id SERIAL PRIMARY KEY,
    lead_id INTEGER NOT NULL REFERENCES crm_leads(id) ON DELETE CASCADE,
    screening_id INTEGER,
    trigger TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    actor TEXT NOT NULL DEFAULT 'system',
    input_hash TEXT NOT NULL,
    rule_version TEXT NOT NULL,
    idem_key TEXT,
    status TEXT NOT NULL DEFAULT 'queued',
    budget_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    queries_used INTEGER NOT NULL DEFAULT 0,
    done_steps JSONB NOT NULL DEFAULT '[]'::jsonb,
    missing_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    stop_reason TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT '',
    sample TEXT NOT NULL DEFAULT '',
    attempt INTEGER NOT NULL DEFAULT 1,
    heartbeat_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ
);
CREATE UNIQUE INDEX IF NOT EXISTS research_tasks_idem ON research_tasks (idem_key) WHERE idem_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS research_tasks_lead ON research_tasks (lead_id, id);

CREATE TABLE IF NOT EXISTS research_events (
    id SERIAL PRIMARY KEY,
    task_id INTEGER,
    lead_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    actor TEXT NOT NULL DEFAULT 'system',
    source TEXT NOT NULL DEFAULT '',
    message TEXT NOT NULL,
    evidence_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    payload_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS research_events_task ON research_events (task_id, id);
CREATE INDEX IF NOT EXISTS research_events_lead ON research_events (lead_id, id);

-- 报告：先存结构化版本，网页和 PDF 都从它渲染；PDF 失败不影响结构化结果
CREATE TABLE IF NOT EXISTS research_reports (
    id SERIAL PRIMARY KEY,
    lead_id INTEGER NOT NULL REFERENCES crm_leads(id) ON DELETE CASCADE,
    task_id INTEGER NOT NULL,
    version INTEGER NOT NULL,
    report_json JSONB NOT NULL,
    recommendation TEXT NOT NULL,
    evidence_strength TEXT NOT NULL,
    screening_score INTEGER,
    pending_verify BOOLEAN NOT NULL DEFAULT FALSE,
    changes_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    material_change BOOLEAN NOT NULL DEFAULT TRUE,
    pdf_status TEXT NOT NULL DEFAULT 'pending',
    pdf_path TEXT NOT NULL DEFAULT '',
    pdf_error TEXT NOT NULL DEFAULT '',
    generated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    published_at TIMESTAMPTZ
);
CREATE UNIQUE INDEX IF NOT EXISTS research_reports_ver ON research_reports (lead_id, version);

CREATE TABLE IF NOT EXISTS research_report_reads (
    username TEXT NOT NULL,
    report_id INTEGER NOT NULL REFERENCES research_reports(id) ON DELETE CASCADE,
    read_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (username, report_id)
);

-- 销售对报告的 CRM 决定（与阅读状态、报告就绪状态分开）
CREATE TABLE IF NOT EXISTS research_reviews (
    id SERIAL PRIMARY KEY,
    lead_id INTEGER NOT NULL REFERENCES crm_leads(id) ON DELETE CASCADE,
    report_id INTEGER,
    decision TEXT NOT NULL,
    result TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    batch_key TEXT NOT NULL DEFAULT '',
    actor TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS research_reviews_lead ON research_reviews (lead_id, id);
