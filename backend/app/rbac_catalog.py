"""Single source of truth for Agent-grouped RBAC roles, permissions, and DB-backed role overrides."""
from __future__ import annotations

import json
import time
from typing import Any

ROLE_ORDER: tuple[str, ...] = ("super_admin", "admin", "manager", "sales", "engineer", "viewer")

ROLE_LABEL: dict[str, str] = {
    "super_admin": "超级管理员",
    "admin": "管理员",
    "manager": "主管",
    "sales": "外贸业务",
    "engineer": "工程技术",
    "viewer": "只读访客",
}

PRIVILEGED_ROLES: set[str] = {"super_admin", "admin", "manager"}

AGENT_GROUPS: tuple[dict[str, str], ...] = (
    {"key": "discovery", "icon": "🔍", "name": "客户搜索 Agent", "desc": "市场搜客、图片/名单查公司、搜索计划与渠道密钥"},
    {"key": "research", "icon": "🔎", "name": "企业背调 Agent", "desc": "深度企业背调、街景社媒情报、初筛评分与策略"},
    {"key": "crm", "icon": "◈", "name": "客户审核与 CRM Agent", "desc": "线索录入、客户等级、审核备注、确认入库与同步广州 CRM"},
    {"key": "outreach", "icon": "✉", "name": "开发信与 WhatsApp Agent", "desc": "开发信起草与外发、回复审批、发信邮箱与 WhatsApp 通道"},
    {"key": "sourcing", "icon": "🧩", "name": "智能选型与资料 Agent", "desc": "需求解析、检索广州供应商与第三方灯具库、候选选型确认"},
    {"key": "quotation", "icon": "💰", "name": "智能报价与快速报价 Agent", "desc": "一句话/识图报价、快速报价、成本核价、审批与推送广州 ERP"},
    {"key": "wf_email", "icon": "📨", "name": "报价邮件与回复跟进 Agent", "desc": "报价邮件撰写审核发送、客户回复意图分析与广州跟进同步"},
    {"key": "order", "icon": "📦", "name": "订单交接 Agent", "desc": "客户订单确认资料整理与一键导入广州 ERP 建档/BOM"},
    {"key": "orchestrator", "icon": "🤖", "name": "多 Agent 编排中枢", "desc": "发起与控制多 Agent 流水线、人工节点审批、Agent 提示词与预算"},
    {"key": "gpt_ppt", "icon": "✨", "name": "GPT 通用助手与 PPT Agent", "desc": "GPT 通用对话与文档任务、AI 生图放大、PPT 方案生成"},
    {"key": "docs_wf", "icon": "▤", "name": "技术资料与画布 Agent", "desc": "STEP/CAD 模型上传渲染、Data Sheet 审批、自定义工作流画布"},
    {"key": "system", "icon": "⚙", "name": "系统与安全管理", "desc": "账号角色权限管理、模型密钥、告警通知与外部系统对接"},
)

_SA_ADM = ("super_admin", "admin")
_MGMT = ("super_admin", "admin", "manager")
_SALES = ("super_admin", "admin", "manager", "sales")
_WORK = ("super_admin", "admin", "manager", "sales", "engineer")
_ENG = ("super_admin", "admin", "manager", "engineer")
_ALL = ROLE_ORDER


def _p(key: str, agent: str, action: str, label: str, desc: str, risk: str, roles: tuple[str, ...]) -> dict[str, Any]:
    return {"key": key, "agent": agent, "action": action, "label": label, "desc": desc, "risk": risk, "roles": roles}


PERM_DEFS: tuple[dict[str, Any], ...] = (
    # discovery
    _p("can_run_discovery", "discovery", "run", "运行搜客与指定查公司", "发起搜客任务、批量/重试、图片名单查公司与 CSV 导入", "normal", _SALES),
    _p("agent_discovery_plan", "discovery", "plan", "管理搜索计划与预设", "创建/修改/启停/归档搜索计划、预设与搜客设置", "normal", _SALES),
    _p("agent_discovery_channel", "discovery", "channel", "配置搜索渠道 API 密钥", "修改搜客外部渠道密钥与凭据", "sensitive", _SA_ADM),
    # research
    _p("can_run_research", "research", "run", "运行企业背调与情报补全", "触发深度背调、街景/社媒情报、初筛重评与审核", "normal", _WORK),
    _p("agent_research_config", "research", "config", "配置背调策略与触发阈值", "修改企业背调规则与自动触发设置", "sensitive", _MGMT),
    # crm
    _p("agent_crm_edit", "crm", "edit", "录入线索、客户评级与审核备注", "新建线索、补全信息、修改 P 级与审核备注、放弃线索", "normal", _SALES),
    _p("can_onboard_crm", "crm", "onboard", "确认入库并同步广州 CRM", "单条或批量确认入库并向广州 CRM 推送档案", "critical", _MGMT),
    # outreach
    _p("agent_outreach_draft", "outreach", "draft", "起草开发信、回复与周度版式", "起草开发信/回复、生成 WA 文本与重生成模板", "normal", _SALES),
    _p("can_send_outreach", "outreach", "send", "批准并对外发送开发信/回复/WA", "批准并发送开发信、邮件回复及 WhatsApp 消息", "sensitive", _SALES),
    _p("agent_outreach_mailbox", "outreach", "mailbox", "管理发信/收信邮箱与 WA 配置", "增删改发信邮箱、收信 IMAP 及 WhatsApp 凭据", "critical", _SA_ADM),
    # sourcing
    _p("agent_sourcing_search", "sourcing", "search", "检索广州资料库与第三方灯具", "调用广州供应商资料检索、参数与文档接口", "normal", _WORK),
    _p("agent_sourcing_select", "sourcing", "select", "编辑与确认选型候选产品", "增删改选型候选清单并确认最终选型", "normal", _WORK),
    # quotation
    _p("agent_quote_create", "quotation", "create", "一句话/识图拆解与报价草稿", "解析文本或图片、计算核价、保存与修订报价草稿", "normal", _WORK),
    _p("agent_quote_submit", "quotation", "submit", "提交报价审核与推广州草稿", "提交报价审核、推送广州草稿及同步队列重试", "sensitive", _SALES),
    _p("can_approve_quote", "quotation", "approve", "审批/退回报价与补录物料成本", "审批或退回正式报价、提交广州审批、补录成本", "critical", _MGMT),
    _p("agent_quote_send_ext", "quotation", "send_ext", "对外发送正式报价单", "直接向客户外部邮箱发送报价单文件", "sensitive", _SALES),
    # wf_email
    _p("agent_wf_email_draft", "wf_email", "draft", "撰写与编辑报价邮件草稿", "AI 撰写、编辑、取消报价邮件与快速报价重生成邮件", "normal", _SALES),
    _p("agent_wf_email_send", "wf_email", "send", "审核通过并外发报价邮件", "批准、发送报价邮件并将发信记录回传广州", "sensitive", _SALES),
    _p("agent_followup_run", "wf_email", "followup", "分析客户回复与执行跟进动作", "分析来信意图、生成跟进动作并同步广州", "normal", _SALES),
    # order
    _p("agent_order_prepare", "order", "prepare", "整理客户订单交接包", "从已审报价生成待确认的订单交接包", "sensitive", _SALES),
    _p("agent_order_handoff", "order", "handoff", "确认正式订单并一键导入广州 ERP", "复核确认正式订单并触发广州建档/BOM/下单", "critical", _MGMT),
    # orchestrator
    _p("agent_orch_run", "orchestrator", "run", "发起与控制多 Agent 编排任务", "新建任务、暂停/恢复/取消及节点重试", "normal", _WORK),
    _p("agent_orch_approve", "orchestrator", "approve", "审批多 Agent 人工确认节点", "通过流水线中需人工把关的关键节点", "critical", _MGMT),
    _p("agent_orch_config", "orchestrator", "config", "配置 Agent 提示词、路由与预算", "增改 Agent、提示词回滚、预算策略与模型测试", "critical", _SA_ADM),
    # gpt_ppt
    _p("agent_gpt_chat", "gpt_ppt", "chat", "使用 GPT 通用助手对话与任务", "对话、上传文件及执行通用文档分析任务", "normal", _ALL),
    _p("agent_gpt_media", "gpt_ppt", "media", "AI 生图、改图与高清放大", "调用图像生成、编辑及高清放大能力", "normal", _WORK),
    _p("agent_ppt_generate", "gpt_ppt", "ppt", "生成 PPT 方案与管理模板", "上传/删除模板、生成与重做 PPT 方案", "normal", _WORK),
    # docs_wf
    _p("agent_doc_upload", "docs_wf", "upload", "上传 STEP/CAD 与分配渲染机", "上传三维模型并指定渲染节点", "normal", _ENG),
    _p("agent_doc_approve", "docs_wf", "approve", "审批技术资料与 Data Sheet", "审批或退回生成的 Data Sheet PDF", "critical", _MGMT),
    _p("can_edit_workflows", "docs_wf", "workflow", "编辑自定义工作流画布", "新建、修改与删除个人工作流模板", "normal", _WORK),
    # system
    _p("can_manage_users", "system", "users", "账号、角色与权限表管理", "审批注册、改角色、自定义权限表、停用与重置 2FA", "critical", _SA_ADM),
    _p("can_manage_llm", "system", "llm", "模型密钥、能力矩阵、告警与系统配置", "管理 API 密钥、任务路由、告警、目录同步与系统对接", "critical", _SA_ADM),
)

ALL_PERMS: tuple[str, ...] = tuple(p["key"] for p in PERM_DEFS)
PERM_MAP: dict[str, dict[str, Any]] = {p["key"]: p for p in PERM_DEFS}
AGENT_MAP: dict[str, dict[str, str]] = {a["key"]: a for a in AGENT_GROUPS}

DEFAULT_ROLE_PERMS: dict[str, dict[str, bool]] = {
    role: {p["key"]: (role == "super_admin" or role in p["roles"]) for p in PERM_DEFS}
    for role in ROLE_ORDER
}
ROLE_PERMS = DEFAULT_ROLE_PERMS
PRIVILEGED_PERMS: set[str] = {p["key"] for p in PERM_DEFS if p["risk"] == "critical"}

_CACHE_TTL = 10.0
_override_cache: dict[str, dict[str, bool]] = {}
_cache_at: float = 0.0


def invalidate_role_cache() -> None:
    global _cache_at
    _cache_at = 0.0


def load_role_overrides(force: bool = False) -> dict[str, dict[str, bool]]:
    """Read custom role overrides from rbac_role_perms with a short TTL cache."""
    global _override_cache, _cache_at
    now = time.monotonic()
    if not force and _cache_at > 0 and (now - _cache_at) < _CACHE_TTL:
        return _override_cache
    overrides: dict[str, dict[str, bool]] = {}
    try:
        from .db import pool
        if not getattr(pool, "closed", True):
            with pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT role, perms_json FROM rbac_role_perms")
                    for row in cur.fetchall() or []:
                        role = str(row.get("role") or "")
                        raw = row.get("perms_json") or {}
                        if role in ROLE_ORDER and role != "super_admin" and isinstance(raw, dict):
                            overrides[role] = {k: bool(v) for k, v in raw.items() if k in PERM_MAP and isinstance(v, bool)}
    except Exception:
        return _override_cache if _override_cache else {}
    _override_cache = overrides
    _cache_at = now
    return overrides


def get_role_perms(role: str) -> dict[str, bool]:
    if role == "super_admin":
        return {k: True for k in ALL_PERMS}
    base = dict(DEFAULT_ROLE_PERMS.get(role, DEFAULT_ROLE_PERMS["viewer"]))
    ov = load_role_overrides().get(role) or {}
    for k, v in ov.items():
        if k in base and isinstance(v, bool):
            base[k] = v
    return base


def save_role_perms(role: str, perms: dict[str, bool], actor: str) -> dict[str, bool]:
    """Persist only deltas from DEFAULT_ROLE_PERMS[role]; delete row if identical to defaults."""
    if role not in ROLE_ORDER or role == "super_admin":
        raise ValueError("不可修改该角色默认权限")
    defaults = DEFAULT_ROLE_PERMS[role]
    diff = {k: bool(v) for k, v in perms.items() if k in PERM_MAP and bool(v) != defaults[k]}
    from .db import pool
    with pool.connection() as conn:
        with conn.cursor() as cur:
            if not diff:
                cur.execute("DELETE FROM rbac_role_perms WHERE role = %s", (role,))
            else:
                cur.execute(
                    """INSERT INTO rbac_role_perms (role, perms_json, updated_by, updated_at)
                       VALUES (%s, %s::jsonb, %s, NOW())
                       ON CONFLICT (role) DO UPDATE SET
                           perms_json = EXCLUDED.perms_json,
                           updated_by = EXCLUDED.updated_by,
                           updated_at = NOW()""",
                    (role, json.dumps(diff), actor[:80]),
                )
        conn.commit()
    invalidate_role_cache()
    return get_role_perms(role)


def reset_role_perms(role: str) -> None:
    if role not in ROLE_ORDER or role == "super_admin":
        raise ValueError("不可重置该角色")
    from .db import pool
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM rbac_role_perms WHERE role = %s", (role,))
        conn.commit()
    invalidate_role_cache()


def perm_display_name(perm_key: str) -> str:
    p = PERM_MAP.get(perm_key)
    if not p:
        return perm_key
    ag = AGENT_MAP.get(p["agent"], {})
    return f"{ag.get('name', p['agent'])} · {p['label']}"


def build_roles_payload(env_admin: str, can_edit: bool = False) -> dict[str, Any]:
    overrides = load_role_overrides(force=True)
    role_matrix = {r: get_role_perms(r) for r in ROLE_ORDER}
    roles_list = [
        {"key": r, "label": ROLE_LABEL[r], "customized": bool(overrides.get(r)), "locked": r == "super_admin"}
        for r in ROLE_ORDER
    ]
    flat_perms: list[dict[str, Any]] = []
    agents_out: list[dict[str, Any]] = []
    by_agent: dict[str, list[dict[str, Any]]] = {a["key"]: [] for a in AGENT_GROUPS}
    for p in PERM_DEFS:
        ag = AGENT_MAP[p["agent"]]
        item = {
            "key": p["key"],
            "group": ag["name"],
            "agent": p["agent"],
            "agent_label": ag["name"],
            "action": p["action"],
            "label": p["label"],
            "desc": p["desc"],
            "risk": p["risk"],
            "privileged": p["risk"] == "critical",
            "roles": [r for r in ROLE_ORDER if role_matrix[r].get(p["key"])],
            "default_roles": [r for r in ROLE_ORDER if DEFAULT_ROLE_PERMS[r].get(p["key"])],
        }
        flat_perms.append(item)
        by_agent[p["agent"]].append(item)
    for a in AGENT_GROUPS:
        agents_out.append({**a, "perms": by_agent[a["key"]]})
    return {
        "roles": roles_list,
        "agents": agents_out,
        "perms": flat_perms,
        "role_matrix": role_matrix,
        "default_matrix": {r: dict(DEFAULT_ROLE_PERMS[r]) for r in ROLE_ORDER},
        "env_admin": env_admin,
        "can_edit_roles": can_edit,
    }
