"""Database connection pool, schema initialization, and baseline seeding."""
from pathlib import Path
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from .auth import hash_password
from .config import settings

pool = ConnectionPool(
    conninfo=settings.database_url,
    min_size=1,
    max_size=10,
    kwargs={"row_factory": dict_row},
    open=False,
)

BASELINE_PROVIDERS = [
    ("openai", "OpenAI（GPT）", "https://api.openai.com/v1", "gpt-6.2-sol"),
    ("gemini", "Google Gemini", "https://generativelanguage.googleapis.com/v1beta", "gemini-3.8-flash"),
    ("claude", "Anthropic Claude", "https://api.anthropic.com/v1", "claude-sonnet-4-5"),
    ("compat", "OpenAI 兼容接口（自定义）", "", ""),
]

BASELINE_TASKS = [
    ("enr", "客户资料补全与分析", "demo", "gemini", "gemini-3.1-flash-lite"),
    ("letter", "开发信起草", "demo", "openai", ""),
    ("reply", "需求提取与回复草稿", "demo", "gemini", ""),
    ("cmd", "一句话指令解析", "demo", "openai", ""),
    ("ppt", "PPT 方案生成", "real", "gemini", ""),
]

BASELINE_SYSTEMS = [
    ("crm", "CRM（自建）", "客户档案、潜在客户名单", "connected_local"),
    ("erp", "易飞 ERP", "物料成本、库存、销售订单", "ready_for_sync"),
    ("mes", "黑湖小工单", "生产工单", "planned"),
    ("quote", "报价系统", "报价单、版本、审批", "connected_local"),
    ("pim", "产品库", "产品、配置规则、资料", "connected_local"),
    ("mail", "邮件服务", "收发、排程、退订", "planned"),
    ("wa", "WhatsApp Cloud API", "Webhook 收消息、API 发消息", "planned"),
    ("web", "官网询盘", "询盘表单 Webhook", "planned"),
]

# Derived from Guangzhou reference_rates (EUR=1, USD=1.0801, CNY=7.2049 => USD base)
BASELINE_FX = [
    ("USD", 1.0),
    ("EUR", 0.925840),
    ("CNY", 6.670586),
]

BASELINE_MATERIALS = [
    ("ACC-AG-01", "防眩罩", 0.45, 500, 15, "baseline"),
    ("ACC-HC-02", "蜂窝防眩网", None, 0, 20, "baseline"),
    ("PK-STD-01", "包装辅料", 0.65, 2000, 7, "baseline"),
    ("LAB-ASM-01", "组装测试工时", 1.20, 9999, 5, "baseline"),
]

BASELINE_CAMPAIGNS = [
    ("越南商业照明经销商", "Vietnam", "Ho Chi Minh City", 7, "commercial lighting distributor track spotlight", 5, True, 1),
    ("泰国照明工程与展厅", "Thailand", "Bangkok", 7, "architectural commercial lighting supplier showroom", 5, True, 1),
    ("新加坡商业照明方案商", "Singapore", "Singapore", 8, "commercial LED lighting specialist distributor", 5, True, 2),
    ("马来西亚商业灯具批发与工程", "Malaysia", "Kuala Lumpur", 8, "commercial track lighting distributor supplier", 5, True, 2),
]


def init_db() -> None:
    pool.open(wait=True)
    sql = (Path(__file__).parent / "schema.sql").read_text(encoding="utf-8")
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
            cur.execute("ALTER TABLE crm_leads ADD COLUMN IF NOT EXISTS research_status TEXT NOT NULL DEFAULT 'pending'")
            cur.execute("ALTER TABLE crm_leads ADD COLUMN IF NOT EXISTS research_json JSONB NOT NULL DEFAULT '{}'::jsonb")
            cur.execute("ALTER TABLE crm_leads ADD COLUMN IF NOT EXISTS dossier_pdf_path TEXT NOT NULL DEFAULT ''")
            cur.execute("ALTER TABLE crm_leads ADD COLUMN IF NOT EXISTS researched_at TIMESTAMPTZ")
            cur.execute("ALTER TABLE crm_leads ADD COLUMN IF NOT EXISTS gz_sync_status TEXT NOT NULL DEFAULT 'none'")
            cur.execute("ALTER TABLE crm_leads ADD COLUMN IF NOT EXISTS gz_customer_code TEXT NOT NULL DEFAULT ''")
            cur.execute("ALTER TABLE crm_leads ADD COLUMN IF NOT EXISTS gz_customer_uuid TEXT NOT NULL DEFAULT ''")
            cur.execute("ALTER TABLE crm_leads ADD COLUMN IF NOT EXISTS gz_owner_name TEXT NOT NULL DEFAULT ''")
            cur.execute("ALTER TABLE crm_leads ALTER COLUMN gz_owner_name SET DEFAULT ''")
            cur.execute("ALTER TABLE crm_leads ADD COLUMN IF NOT EXISTS confirmed_by TEXT NOT NULL DEFAULT ''")
            cur.execute("ALTER TABLE crm_leads ADD COLUMN IF NOT EXISTS confirmed_by_name TEXT NOT NULL DEFAULT ''")
            cur.execute("ALTER TABLE crm_leads ADD COLUMN IF NOT EXISTS confirmed_by_gz_uid INT")
            cur.execute("ALTER TABLE crm_leads ADD COLUMN IF NOT EXISTS confirmed_at TIMESTAMPTZ")
            cur.execute("UPDATE crm_leads SET gz_owner_name = '' WHERE in_crm = FALSE AND gz_sync_status = 'none' AND gz_owner_name = 'SUKIE'")
            cur.execute("ALTER TABLE crm_leads ADD COLUMN IF NOT EXISTS gz_sync_error TEXT NOT NULL DEFAULT ''")
            cur.execute("ALTER TABLE crm_leads ADD COLUMN IF NOT EXISTS customer_level TEXT NOT NULL DEFAULT ''")
            cur.execute("ALTER TABLE crm_leads ADD COLUMN IF NOT EXISTS review_note TEXT NOT NULL DEFAULT ''")
            cur.execute("ALTER TABLE outreach_touches ADD COLUMN IF NOT EXISTS html_body TEXT NOT NULL DEFAULT ''")
            cur.execute("ALTER TABLE product_catalog ADD COLUMN IF NOT EXISTS image_url TEXT NOT NULL DEFAULT ''")
            cur.execute("ALTER TABLE product_catalog ADD COLUMN IF NOT EXISTS scene_image_url TEXT NOT NULL DEFAULT ''")
            cur.execute("ALTER TABLE product_catalog ADD COLUMN IF NOT EXISTS catalogue_pdf_url TEXT NOT NULL DEFAULT ''")
            cur.execute("ALTER TABLE product_catalog ADD COLUMN IF NOT EXISTS specs_json JSONB NOT NULL DEFAULT '{}'::jsonb")
            for ddl in (
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS display_name TEXT NOT NULL DEFAULT ''",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS email TEXT NOT NULL DEFAULT ''",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'active'",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS permissions_json JSONB NOT NULL DEFAULT '{}'::jsonb",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS require_2fa BOOLEAN NOT NULL DEFAULT FALSE",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS totp_secret_enc TEXT NOT NULL DEFAULT ''",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS totp_verified BOOLEAN NOT NULL DEFAULT FALSE",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS last_totp_step BIGINT NOT NULL DEFAULT 0",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS totp_recovery_hashes JSONB NOT NULL DEFAULT '[]'::jsonb",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS token_version INT NOT NULL DEFAULT 1",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS google_sub TEXT NOT NULL DEFAULT ''",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS google_email TEXT NOT NULL DEFAULT ''",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS source TEXT NOT NULL DEFAULT 'local'",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS gz_user_id INT",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS gz_dept TEXT NOT NULL DEFAULT ''",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS last_login_at TIMESTAMPTZ",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS perms_initialized BOOLEAN NOT NULL DEFAULT FALSE",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS allowed_countries_json JSONB NOT NULL DEFAULT '[]'::jsonb",
            ):
                cur.execute(ddl)
            cur.execute(
                """CREATE TABLE IF NOT EXISTS user_workflows (
                       id SERIAL PRIMARY KEY,
                       user_id INT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                       wf_key TEXT NOT NULL,
                       title TEXT NOT NULL,
                       base_scene TEXT NOT NULL DEFAULT 'lead',
                       is_builtin BOOLEAN NOT NULL DEFAULT FALSE,
                       agent_ids_json JSONB NOT NULL DEFAULT '[]'::jsonb,
                       edges_json JSONB NOT NULL DEFAULT '[]'::jsonb,
                       layout_json JSONB NOT NULL DEFAULT '{}'::jsonb,
                       created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                       updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                       UNIQUE(user_id, wf_key)
                   )"""
            )
            cur.execute("ALTER TABLE user_workflows ADD COLUMN IF NOT EXISTS views_json JSONB NOT NULL DEFAULT '{}'::jsonb")
            cur.execute(
                """CREATE TABLE IF NOT EXISTS auth_audit_logs (
                       id SERIAL PRIMARY KEY,
                       actor TEXT NOT NULL DEFAULT '',
                       action TEXT NOT NULL,
                       target TEXT NOT NULL DEFAULT '',
                       ip TEXT NOT NULL DEFAULT '',
                       ok BOOLEAN NOT NULL DEFAULT TRUE,
                       detail TEXT NOT NULL DEFAULT '',
                       created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                   )"""
            )
            cur.execute(
                """CREATE TABLE IF NOT EXISTS rbac_role_perms (
                       role TEXT PRIMARY KEY,
                       perms_json JSONB NOT NULL DEFAULT '{}'::jsonb,
                       updated_by TEXT NOT NULL DEFAULT '',
                       updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                   )"""
            )
            cur.execute("ALTER TABLE llm_usage_logs ADD COLUMN IF NOT EXISTS thoughts_tokens INT NOT NULL DEFAULT 0")
            cur.execute("ALTER TABLE llm_usage_logs ADD COLUMN IF NOT EXISTS grounding_queries INT NOT NULL DEFAULT 0")
            cur.execute("ALTER TABLE llm_usage_logs ADD COLUMN IF NOT EXISTS grounded BOOLEAN NOT NULL DEFAULT FALSE")
            pw_hash = hash_password(settings.admin_password)
            cur.execute(
                """INSERT INTO users (username, display_name, password_hash, role, status, require_2fa, source, perms_initialized)
                   VALUES (%s, '系统超管', %s, 'super_admin', 'active', TRUE, 'local', TRUE)
                   ON CONFLICT (username) DO UPDATE SET
                       password_hash = EXCLUDED.password_hash,
                       role = 'super_admin',
                       status = 'active',
                       require_2fa = TRUE,
                       perms_initialized = TRUE""",
                (settings.admin_user, pw_hash),
            )
            # 一次性迁移：将既有非超管账号原角色默认+覆盖权限固化到 permissions_json，之后全走逐账号独立授权
            import json as _json
            from .rbac_catalog import legacy_initial_perms
            cur.execute("UPDATE users SET perms_initialized = TRUE WHERE role = 'super_admin' AND NOT perms_initialized")
            cur.execute("SELECT id, role, permissions_json FROM users WHERE role <> 'super_admin' AND NOT perms_initialized")
            for urow in cur.fetchall():
                granted = legacy_initial_perms(urow["role"] or "member", urow["permissions_json"])
                cur.execute("UPDATE users SET permissions_json = %s::jsonb, perms_initialized = TRUE WHERE id = %s", (_json.dumps(granted), urow["id"]))
            for prov, name, base, model in BASELINE_PROVIDERS:
                cur.execute(
                    """INSERT INTO llm_providers (provider, display_name, base_url, default_model)
                       VALUES (%s, %s, %s, %s) ON CONFLICT (provider) DO NOTHING""",
                    (prov, name, base, model),
                )
            cur.execute(
                """UPDATE llm_providers SET default_model = 'gemini-3.8-flash'
                   WHERE provider = 'gemini' AND default_model IN ('gemini-2.5-flash', 'gemini-2.5-pro')"""
            )
            cur.execute(
                """UPDATE llm_providers SET default_model = 'gpt-6.2-sol', updated_at = NOW()
                   WHERE provider = 'openai' AND default_model IN ('gpt-4o-mini', 'gpt-4o', 'gpt-6-sol', '')"""
            )
            for key, name, mode, prov, model in BASELINE_TASKS:
                cur.execute(
                    """INSERT INTO llm_task_routes (task_key, task_name, mode, provider, model)
                       VALUES (%s, %s, %s, %s, %s) ON CONFLICT (task_key) DO NOTHING""",
                    (key, name, mode, prov, model),
                )
            cur.execute(
                """UPDATE llm_task_routes SET model = 'gemini-3.1-flash-lite'
                   WHERE task_key = 'enr' AND provider = 'gemini' AND model = ''"""
            )
            for key, name, desc, status in BASELINE_SYSTEMS:
                cur.execute(
                    """INSERT INTO system_configs (sys_key, display_name, description, status)
                       VALUES (%s, %s, %s, %s) ON CONFLICT (sys_key) DO NOTHING""",
                    (key, name, desc, status),
                )
            cur.execute(
                """INSERT INTO system_configs (sys_key, display_name, description, endpoint_url, status)
                   VALUES ('auto_research_min_score', '自动背调触发分数线', '初筛评分≥该分值自动触发深度背调', '85', 'enabled')
                   ON CONFLICT (sys_key) DO NOTHING"""
            )
            cur.execute(
                """INSERT INTO system_configs (sys_key, display_name, description, endpoint_url, status)
                   VALUES ('gemini_daily_grounding_limit', 'Gemini 每日联网搜索上限', '每天最多允许执行的 Gemini Google Search 联网调用次数（0 或 disabled 为不限）', '40', 'enabled')
                   ON CONFLICT (sys_key) DO NOTHING"""
            )
            for cur_code, rate in BASELINE_FX:
                cur.execute(
                    """INSERT INTO erp_fx_rates (currency, rate_from_usd, source)
                       VALUES (%s, %s, 'baseline') ON CONFLICT (currency) DO NOTHING""",
                    (cur_code, rate),
                )
            for sku, name, cost, stock, lead, src in BASELINE_MATERIALS:
                cur.execute(
                    """INSERT INTO erp_materials (sku, name, unit_cost_usd, stock_qty, lead_days, source)
                       VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (sku) DO NOTHING""",
                    (sku, name, cost, stock, lead, src),
                )
            cur.execute("SELECT COUNT(*) AS cnt FROM lead_search_campaigns")
            if int(cur.fetchone()["cnt"]) == 0:
                for camp in BASELINE_CAMPAIGNS:
                    cur.execute(
                        """INSERT INTO lead_search_campaigns
                           (name, country, city, tz_offset, keywords, max_results, enabled, schedule_hour_utc)
                           VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                        camp,
                    )
        conn.commit()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            from .disc_store import migrate  # 客户搜索 Agent 的表与旧计划迁移（只做加法）
            migrate(cur)
            from .rs_store import migrate as rs_migrate  # 企业深度背调（只做加法；迁移本身不跑评分、不查外部）
            rs_migrate(cur)
            from .ppt_templates import migrate_ppt  # PPT 方案 Agent（只做加法）
            migrate_ppt(cur)
            from .gz_quote_store import migrate_gz_quote  # 广州 ERP 真实报价引擎（只做加法）
            migrate_gz_quote(cur)
            from .gz_crm_index import migrate_gz_crm  # 广州真实 CRM 已有客户只读索引（只做加法）
            migrate_gz_crm(cur)
            cur.execute((Path(__file__).parent / "ga_schema.sql").read_text(encoding="utf-8"))  # GPT 通用 Agent（只做加法）
            for cap in ("image_edit", "image_generate"):
                cur.execute(
                    """INSERT INTO agent_capabilities (cap, provider, model, api_mode, enabled)
                       VALUES (%s, 'openai', 'gpt-image-2.6-sunburst', 'images', TRUE)
                       ON CONFLICT (cap) DO NOTHING""",
                    (cap,),
                )
            cur.execute((Path(__file__).parent / "outreach_schema.sql").read_text(encoding="utf-8"))  # 多域名发信与每周 AI 版式（只做加法）
            cur.execute((Path(__file__).parent / "wa_schema.sql").read_text(encoding="utf-8"))  # WhatsApp Cloud API 通道（只做加法）
        conn.commit()
    from .audit_service import ensure_audit_schema
    ensure_audit_schema()
