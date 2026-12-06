-- GPT 通用 Agent：会话、文件与产物、任务与步骤、时间线、能力配置、用量、回传、偏好。只做加法；所有数据按 owner 隔离

CREATE TABLE IF NOT EXISTS agent_capabilities (
    cap TEXT PRIMARY KEY,                 -- text / vision / stream / web_search / image_edit / image_generate / files / voice
    provider TEXT NOT NULL DEFAULT 'openai',
    model TEXT NOT NULL DEFAULT '',       -- 管理员按能力指定；不在代码里写死
    api_mode TEXT NOT NULL DEFAULT '',    -- chat / responses / images
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    is_fallback BOOLEAN NOT NULL DEFAULT FALSE,  -- 回退到其他服务商时必须由管理员明确设置，并向用户标明
    probe_status TEXT NOT NULL DEFAULT 'untested',
    probe_detail TEXT NOT NULL DEFAULT '',
    probed_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS agent_conversations (
    id SERIAL PRIMARY KEY,
    owner TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '新对话',
    summary TEXT NOT NULL DEFAULT '',
    summary_upto INTEGER NOT NULL DEFAULT 0,
    refs_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    deleted BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS agent_conversations_owner ON agent_conversations (owner, updated_at DESC);

CREATE TABLE IF NOT EXISTS agent_messages (
    id SERIAL PRIMARY KEY,
    conversation_id INTEGER NOT NULL REFERENCES agent_conversations(id) ON DELETE CASCADE,
    owner TEXT NOT NULL,
    role TEXT NOT NULL,                    -- user / assistant
    content TEXT NOT NULL DEFAULT '',
    mode TEXT NOT NULL DEFAULT 'auto',
    file_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    parent_id INTEGER,                     -- 回答对应的提问；编辑后的新一轮指向原提问
    edited_from INTEGER,
    variant INTEGER NOT NULL DEFAULT 1,
    superseded BOOLEAN NOT NULL DEFAULT FALSE,
    status TEXT NOT NULL DEFAULT 'done',   -- streaming / done / stopped / failed
    source_kind TEXT NOT NULL DEFAULT '',  -- chat / web_search / tools / sample
    citations_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    task_id INTEGER,
    model_note TEXT NOT NULL DEFAULT '',
    stop_requested BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS agent_messages_conv ON agent_messages (conversation_id, id);

-- 上传的文件与生成的产物都在这里；产物有版本链，原图永远保留
CREATE TABLE IF NOT EXISTS agent_files (
    id SERIAL PRIMARY KEY,
    owner TEXT NOT NULL,
    kind TEXT NOT NULL,                    -- upload / artifact
    name TEXT NOT NULL,
    mime TEXT NOT NULL DEFAULT 'application/octet-stream',
    size INTEGER NOT NULL DEFAULT 0,
    sha256 TEXT NOT NULL DEFAULT '',
    path TEXT NOT NULL,
    deliverable_key TEXT NOT NULL DEFAULT '',
    version INTEGER NOT NULL DEFAULT 1,
    parent_file_id INTEGER,
    task_id INTEGER,
    conversation_id INTEGER,
    meta_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS agent_files_owner ON agent_files (owner, id);

CREATE TABLE IF NOT EXISTS agent_tasks (
    id SERIAL PRIMARY KEY,
    owner TEXT NOT NULL,
    goal TEXT NOT NULL,
    input_file_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    record_refs JSONB NOT NULL DEFAULT '[]'::jsonb,
    source_json JSONB NOT NULL DEFAULT '{}'::jsonb,      -- 来源节点 / 运行
    deliverables_json JSONB NOT NULL DEFAULT '[]'::jsonb,-- 期望交付物
    constraints_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    conversation_id INTEGER,
    message_id INTEGER,
    parent_task_id INTEGER,
    idem_key TEXT,
    status TEXT NOT NULL DEFAULT 'queued', -- queued / running / needs_input / partial / succeeded / failed / cancelled
    plan_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    planner TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    result_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    budget_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    tool_calls INTEGER NOT NULL DEFAULT 0,
    cancel_requested BOOLEAN NOT NULL DEFAULT FALSE,
    question TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT '',
    heartbeat_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ
);
CREATE UNIQUE INDEX IF NOT EXISTS agent_tasks_idem ON agent_tasks (owner, idem_key) WHERE idem_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS agent_tasks_owner ON agent_tasks (owner, id DESC);

CREATE TABLE IF NOT EXISTS agent_steps (
    id SERIAL PRIMARY KEY,
    task_id INTEGER NOT NULL REFERENCES agent_tasks(id) ON DELETE CASCADE,
    key TEXT NOT NULL,                     -- 计划里的步骤名，续跑按它判断
    tool TEXT NOT NULL,
    args_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    depends_on JSONB NOT NULL DEFAULT '[]'::jsonb,
    status TEXT NOT NULL DEFAULT 'pending',-- pending / running / done / failed / skipped
    attempt INTEGER NOT NULL DEFAULT 0,
    output_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    input_file_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    output_file_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    error TEXT NOT NULL DEFAULT '',
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    UNIQUE (task_id, key)
);

CREATE TABLE IF NOT EXISTS agent_events (
    id SERIAL PRIMARY KEY,
    task_id INTEGER NOT NULL REFERENCES agent_tasks(id) ON DELETE CASCADE,
    step_key TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL,
    tool TEXT NOT NULL DEFAULT '',
    message TEXT NOT NULL,
    file_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    sources_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS agent_events_task ON agent_events (task_id, id);

-- 用量：按用户、会话、任务、能力、模型、工具；不写正文、附件和凭据
CREATE TABLE IF NOT EXISTS agent_usage (
    id SERIAL PRIMARY KEY,
    owner TEXT NOT NULL,
    conversation_id INTEGER,
    task_id INTEGER,
    cap TEXT NOT NULL,
    provider TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    tool TEXT NOT NULL DEFAULT '',
    ok BOOLEAN NOT NULL,
    ms INTEGER NOT NULL DEFAULT 0,
    tokens_in INTEGER NOT NULL DEFAULT 0,
    tokens_out INTEGER NOT NULL DEFAULT 0,
    error TEXT NOT NULL DEFAULT '',
    billing_key TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS agent_usage_billing ON agent_usage (billing_key) WHERE billing_key IS NOT NULL;

-- 把选定产物回传给来源节点 / 下一节点（只记录交接，不自动发信或发布）
CREATE TABLE IF NOT EXISTS agent_handoffs (
    id SERIAL PRIMARY KEY,
    owner TEXT NOT NULL,
    task_id INTEGER NOT NULL,
    file_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    target_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    note TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS agent_prefs (
    owner TEXT PRIMARY KEY,
    enabled BOOLEAN NOT NULL DEFAULT FALSE,
    tone TEXT NOT NULL DEFAULT '',
    language TEXT NOT NULL DEFAULT '',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
