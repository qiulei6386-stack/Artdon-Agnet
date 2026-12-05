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
    ("openai", "OpenAI（GPT）", "https://api.openai.com/v1", "gpt-4o-mini"),
    ("gemini", "Google Gemini", "https://generativelanguage.googleapis.com/v1beta", "gemini-2.5-flash"),
    ("claude", "Anthropic Claude", "https://api.anthropic.com/v1", "claude-sonnet-4-5"),
    ("compat", "OpenAI 兼容接口（自定义）", "", ""),
]

BASELINE_TASKS = [
    ("enr", "客户资料补全与分析", "demo", "gemini", ""),
    ("letter", "开发信起草", "demo", "openai", ""),
    ("reply", "需求提取与回复草稿", "demo", "gemini", ""),
    ("cmd", "一句话指令解析", "demo", "openai", ""),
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


def init_db() -> None:
    pool.open(wait=True)
    sql = (Path(__file__).parent / "schema.sql").read_text(encoding="utf-8")
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
            pw_hash = hash_password(settings.admin_password)
            cur.execute(
                """INSERT INTO users (username, password_hash, role)
                   VALUES (%s, %s, 'admin')
                   ON CONFLICT (username) DO UPDATE SET password_hash = EXCLUDED.password_hash""",
                (settings.admin_user, pw_hash),
            )
            for prov, name, base, model in BASELINE_PROVIDERS:
                cur.execute(
                    """INSERT INTO llm_providers (provider, display_name, base_url, default_model)
                       VALUES (%s, %s, %s, %s) ON CONFLICT (provider) DO NOTHING""",
                    (prov, name, base, model),
                )
            for key, name, mode, prov, model in BASELINE_TASKS:
                cur.execute(
                    """INSERT INTO llm_task_routes (task_key, task_name, mode, provider, model)
                       VALUES (%s, %s, %s, %s, %s) ON CONFLICT (task_key) DO NOTHING""",
                    (key, name, mode, prov, model),
                )
            for key, name, desc, status in BASELINE_SYSTEMS:
                cur.execute(
                    """INSERT INTO system_configs (sys_key, display_name, description, status)
                       VALUES (%s, %s, %s, %s) ON CONFLICT (sys_key) DO NOTHING""",
                    (key, name, desc, status),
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
        conn.commit()
