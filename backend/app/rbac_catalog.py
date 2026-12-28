"""Single source of truth for per-account Agent-grouped permissions (44 total, including 12 view_* permissions)."""
from __future__ import annotations

import json
import time
from typing import Any

ROLE_ORDER: tuple[str, ...] = ("super_admin", "member", "admin", "manager", "sales", "engineer", "viewer")

ROLE_LABEL: dict[str, str] = {
    "super_admin": "超级管理员",
    "member": "普通账号",
    "admin": "普通账号",
    "manager": "普通账号",
    "sales": "普通账号",
    "engineer": "普通账号",
    "viewer": "普通账号",
}

PRIVILEGED_ROLES: set[str] = {"super_admin"}

AGENT_GROUPS: tuple[dict[str, str], ...] = (
    {"key": "discovery", "icon": "🔍", "name": "客户搜索 Agent", "desc": "查看搜索到的客户、市场搜客、图片/名单查公司、搜索计划与渠道密钥"},
    {"key": "research", "icon": "🔎", "name": "企业背调 Agent", "desc": "查看背调报告、深度企业背调、街景社媒情报与策略"},
    {"key": "crm", "icon": "◈", "name": "客户审核与 CRM Agent", "desc": "查看客户档案、线索录入、客户等级、审核备注、确认入库与同步广州 CRM"},
    {"key": "outreach", "icon": "✉", "name": "开发信与 WhatsApp Agent", "desc": "查看开发信与回复、起草与外发、发信邮箱与 WhatsApp 通道"},
    {"key": "sourcing", "icon": "🧩", "name": "智能选型与资料 Agent", "desc": "查看广州资料库、需求解析、检索供应商与第三方灯具库、候选选型确认"},
    {"key": "quotation", "icon": "💰", "name": "智能报价与快速报价 Agent", "desc": "查看报价单、一句话/识图报价、快速报价、核价、审批与推送广州 ERP"},
    {"key": "wf_email", "icon": "📨", "name": "报价邮件与回复跟进 Agent", "desc": "查看报价邮件与跟进、撰写审核发送、回复意图分析与广州同步"},
    {"key": "order", "icon": "📦", "name": "订单交接 Agent", "desc": "查看订单与交接记录、订单确认资料整理与一键导入广州 ERP"},
    {"key": "orchestrator", "icon": "🤖", "name": "多 Agent 编排中枢", "desc": "查看编排看板与费用、发起与控制流水线、人工节点审批、提示词与预算"},
    {"key": "gpt_ppt", "icon": "✨", "name": "GPT 通用助手与 PPT Agent", "desc": "查看与使用 GPT 助手对话与任务、AI 生图放大、PPT 方案生成"},
    {"key": "docs_wf", "icon": "▤", "name": "技术资料与画布 Agent", "desc": "查看技术资料与 Data Sheet、STEP/CAD 上传渲染、审批与自定义画布"},
    {"key": "system", "icon": "⚙", "name": "系统与安全管理", "desc": "查看系统状态与用量、账号逐项授权、操作日志、模型密钥与告警配置"},
)

_SA_ADM = ("super_admin", "admin")
_MGMT = ("super_admin", "admin", "manager")
_SALES = ("super_admin", "admin", "manager", "sales")
_WORK = ("super_admin", "admin", "manager", "sales", "engineer")
_ENG = ("super_admin", "admin", "manager", "engineer")
_ALL = ("super_admin", "admin", "manager", "sales", "engineer", "viewer")


def _p(key: str, agent: str, action: str, label: str, desc: str, risk: str, roles: tuple[str, ...]) -> dict[str, Any]:
    return {"key": key, "agent": agent, "action": action, "label": label, "desc": desc, "risk": risk, "roles": roles}


PERM_DEFS: tuple[dict[str, Any], ...] = (
    # discovery
    _p("view_discovery", "discovery", "view", "查看搜索到的客户与搜客记录", "查看客户搜索结果、搜客任务记录、搜索计划与搜客发现的潜在客户", "normal", _SALES),
    _p("can_run_discovery", "discovery", "run", "运行搜客与指定查公司", "发起搜客任务、批量/重试、图片名单查公司与 CSV 导入", "normal", _SALES),
    _p("agent_discovery_plan", "discovery", "plan", "管理搜索计划与预设", "创建/修改/启停/归档搜索计划、预设与搜客设置", "normal", _SALES),
    _p("agent_discovery_channel", "discovery", "channel", "配置搜索渠道 API 密钥", "修改搜客外部渠道密钥与凭据", "sensitive", _SA_ADM),
    # research
    _p("view_research", "research", "view", "查看企业背调报告与情报", "查看深度背调报告、PDF、图片、社媒情报与背调时间线", "normal", _WORK),
    _p("can_run_research", "research", "run", "运行企业背调与情报补全", "触发深度背调、街景/社媒情报、初筛重评与审核", "normal", _WORK),
    _p("agent_research_config", "research", "config", "配置背调策略与触发阈值", "修改企业背调规则与自动触发设置", "sensitive", _MGMT),
    # crm
    _p("view_crm", "crm", "view", "查看客户档案与入库列表", "查看 CRM 客户列表、客户详情、待审阅线索与转化漏斗", "normal", _SALES),
    _p("agent_crm_edit", "crm", "edit", "录入线索、客户评级与审核备注", "新建线索、补全信息、修改 P 级与审核备注、放弃线索", "normal", _SALES),
    _p("can_onboard_crm", "crm", "onboard", "确认入库并同步广州 CRM", "单条或批量确认入库并向广州 CRM 推送档案", "critical", _MGMT),
    # outreach
    _p("view_outreach", "outreach", "view", "查看开发信、回复、邮箱与 WA", "查看发信邮箱、开发信草稿与记录、客户来信及 WhatsApp 消息", "normal", _SALES),
    _p("agent_outreach_draft", "outreach", "draft", "起草开发信、回复与周度版式", "起草开发信/回复、生成 WA 文本与重生成模板", "normal", _SALES),
    _p("can_send_outreach", "outreach", "send", "批准并对外发送开发信/回复/WA", "批准并发送开发信、邮件回复及 WhatsApp 消息", "sensitive", _SALES),
    _p("agent_outreach_mailbox", "outreach", "mailbox", "管理发信/收信邮箱与 WA 配置", "增删改发信邮箱、收信 IMAP 及 WhatsApp 凭据", "critical", _SA_ADM),
    # sourcing
    _p("view_sourcing", "sourcing", "view", "查看广州资料库与选型候选", "查看广州供应商资料、第三方灯具库与智能选型候选清单", "normal", _WORK),
    _p("agent_sourcing_search", "sourcing", "search", "检索广州资料库与第三方灯具", "调用广州供应商资料检索、参数与文档接口", "normal", _WORK),
    _p("agent_sourcing_select", "sourcing", "select", "编辑与确认选型候选产品", "增删改选型候选清单并确认最终选型", "normal", _WORK),
    # quotation
    _p("view_quotation", "quotation", "view", "查看报价单、核价与快速报价", "查看报价单列表、核价明细、PDF/Excel 与快速报价记录", "normal", _WORK),
    _p("agent_quote_create", "quotation", "create", "一句话/识图拆解与报价草稿", "解析文本或图片、计算核价、保存与修订报价草稿", "normal", _WORK),
    _p("agent_quote_submit", "quotation", "submit", "提交报价审核与推广州草稿", "提交报价审核、推送广州草稿及同步队列重试", "sensitive", _SALES),
    _p("can_approve_quote", "quotation", "approve", "审批/退回报价与补录物料成本", "审批或退回正式报价、提交广州审批、补录成本", "critical", _MGMT),
    _p("agent_quote_send_ext", "quotation", "send_ext", "对外发送正式报价单", "直接向客户外部邮箱发送报价单文件", "sensitive", _SALES),
    # wf_email
    _p("view_wf_email", "wf_email", "view", "查看报价邮件与跟进记录", "查看报价邮件草稿/发送记录与客户跟进分析", "normal", _SALES),
    _p("agent_wf_email_draft", "wf_email", "draft", "撰写与编辑报价邮件草稿", "AI 撰写、编辑、取消报价邮件与快速报价重生成邮件", "normal", _SALES),
    _p("agent_wf_email_send", "wf_email", "send", "审核通过并外发报价邮件", "批准、发送报价邮件并将发信记录回传广州", "sensitive", _SALES),
    _p("agent_followup_run", "wf_email", "followup", "分析客户回复与执行跟进动作", "分析来信意图、生成跟进动作并同步广州", "normal", _SALES),
    # order
    _p("view_order", "order", "view", "查看订单与交接记录", "查看销售订单列表、订单交接包与广州导入状态", "normal", _SALES),
    _p("agent_order_prepare", "order", "prepare", "整理客户订单交接包", "从已审报价生成待确认的订单交接包", "sensitive", _SALES),
    _p("agent_order_handoff", "order", "handoff", "确认正式订单并一键导入广州 ERP", "复核确认正式订单并触发广州建档/BOM/下单", "critical", _MGMT),
    # orchestrator
    _p("view_orchestrator", "orchestrator", "view", "查看多 Agent 编排看板与费用", "查看多 Agent 任务中心、实时监控、调用记录与费用统计", "normal", _WORK),
    _p("agent_orch_run", "orchestrator", "run", "发起与控制多 Agent 编排任务", "新建任务、暂停/恢复/取消及节点重试", "normal", _WORK),
    _p("agent_orch_approve", "orchestrator", "approve", "审批多 Agent 人工确认节点", "通过流水线中需人工把关的关键节点", "critical", _MGMT),
    _p("agent_orch_config", "orchestrator", "config", "配置 Agent 提示词、路由与预算", "增改 Agent、提示词回滚、预算策略与模型测试", "critical", _SA_ADM),
    # gpt_ppt
    _p("view_gpt_ppt", "gpt_ppt", "view", "查看与使用 GPT 助手与 PPT", "查看 GPT 对话记录、任务及 PPT 模板与生成方案", "normal", _ALL),
    _p("agent_gpt_chat", "gpt_ppt", "chat", "使用 GPT 通用助手对话与任务", "对话、上传文件及执行通用文档分析任务", "normal", _ALL),
    _p("agent_gpt_media", "gpt_ppt", "media", "AI 生图、改图与高清放大", "调用图像生成、编辑及高清放大能力", "normal", _WORK),
    _p("agent_ppt_generate", "gpt_ppt", "ppt", "生成 PPT 方案与管理模板", "上传/删除模板、生成与重做 PPT 方案", "normal", _WORK),
    # docs_wf
    _p("view_docs_wf", "docs_wf", "view", "查看技术资料与 Data Sheet", "查看 STEP/CAD 渲染任务、技术参数与 Data Sheet PDF", "normal", _WORK),
    _p("agent_doc_upload", "docs_wf", "upload", "上传 STEP/CAD 与分配渲染机", "上传三维模型并指定渲染节点", "normal", _ENG),
    _p("agent_doc_approve", "docs_wf", "approve", "审批技术资料与 Data Sheet", "审批或退回生成的 Data Sheet PDF", "critical", _MGMT),
    _p("can_edit_workflows", "docs_wf", "workflow", "编辑自定义工作流画布", "新建、修改与删除个人工作流模板", "normal", _WORK),
    # system
    _p("view_system", "system", "view", "查看模型配置、用量与系统状态", "查看模型服务商、任务路由、Token 用量、同步状态与告警日志", "normal", _SA_ADM),
    _p("can_manage_users", "system", "users", "账号、逐项授权与操作日志管理", "审批注册、按账号单独授权、停用、重置密码/2FA 与查看审计日志", "critical", _SA_ADM),
    _p("can_manage_llm", "system", "llm", "模型密钥、能力矩阵、告警与系统配置", "管理 API 密钥、任务路由、告警、目录同步与系统对接", "critical", _SA_ADM),
)

ALL_PERMS: tuple[str, ...] = tuple(p["key"] for p in PERM_DEFS)
PERM_MAP: dict[str, dict[str, Any]] = {p["key"]: p for p in PERM_DEFS}
AGENT_MAP: dict[str, dict[str, str]] = {a["key"]: a for a in AGENT_GROUPS}

DEFAULT_ROLE_PERMS: dict[str, dict[str, bool]] = {
    role: {p["key"]: (role == "super_admin" or role in p["roles"]) for p in PERM_DEFS}
    for role in ("super_admin", "admin", "manager", "sales", "engineer", "viewer")
}
DEFAULT_ROLE_PERMS["member"] = {p["key"]: False for p in PERM_DEFS}
ROLE_PERMS = DEFAULT_ROLE_PERMS
PRIVILEGED_PERMS: set[str] = {p["key"] for p in PERM_DEFS if p["risk"] == "critical"}

_CACHE_TTL = 10.0
_override_cache: dict[str, dict[str, bool]] = {}
_cache_at: float = 0.0


def legacy_initial_perms(role: str, overrides: dict[str, Any] | None = None) -> dict[str, bool]:
    """One-time migration helper: materialize legacy role defaults + overrides into explicit granted keys."""
    if role == "super_admin":
        return {k: True for k in ALL_PERMS}
    base = dict(DEFAULT_ROLE_PERMS.get(role, DEFAULT_ROLE_PERMS["member"]))
    if isinstance(overrides, dict):
        for k, v in overrides.items():
            if k in base and isinstance(v, bool):
                base[k] = v
    return {k: True for k, v in base.items() if v}


def invalidate_role_cache() -> None:
    global _cache_at
    _cache_at = 0.0


def load_role_overrides(force: bool = False) -> dict[str, dict[str, bool]]:
    global _override_cache, _cache_at
    now = time.monotonic()
    if not force and _cache_at > 0 and (now - _cache_at) < _CACHE_TTL:
        return _override_cache
    overrides: dict[str, dict[str, bool]] = {}
    try:
        from .db import pool
        if not getattr(pool, "closed", True):
            with pool.connection() as conn, conn.cursor() as cur:
                cur.execute("SELECT role, perms_json FROM rbac_role_perms")
                for row in cur.fetchall() or []:
                    role = str(row.get("role") or "")
                    raw = row.get("perms_json") or {}
                    if role in DEFAULT_ROLE_PERMS and role != "super_admin" and isinstance(raw, dict):
                        overrides[role] = {k: bool(v) for k, v in raw.items() if k in PERM_MAP and isinstance(v, bool)}
    except Exception:
        return _override_cache if _override_cache else {}
    _override_cache = overrides
    _cache_at = now
    return overrides


def get_role_perms(role: str) -> dict[str, bool]:
    if role == "super_admin":
        return {k: True for k in ALL_PERMS}
    return {k: False for k in ALL_PERMS}


def save_role_perms(role: str, perms: dict[str, bool], actor: str) -> dict[str, bool]:
    raise ValueError("已切换为逐账号单独授权模式，请直接在账号权限表中勾选")


def reset_role_perms(role: str) -> None:
    raise ValueError("已切换为逐账号单独授权模式，请直接在账号权限表中勾选")


def perm_display_name(perm_key: str) -> str:
    p = PERM_MAP.get(perm_key)
    if not p:
        return perm_key
    ag = AGENT_MAP.get(p["agent"], {})
    return f"{ag.get('name', p['agent'])} · {p['label']}"


def build_roles_payload(env_admin: str, can_edit: bool = False) -> dict[str, Any]:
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
        }
        flat_perms.append(item)
        by_agent[p["agent"]].append(item)
    for a in AGENT_GROUPS:
        agents_out.append({**a, "perms": by_agent[a["key"]]})
    try:
        from .country_scope import get_country_catalog
        countries_out = get_country_catalog()
    except Exception:
        countries_out = []
    return {
        "mode": "per_user",
        "roles": [{"key": "super_admin", "label": "超级管理员", "locked": True}, {"key": "member", "label": "普通账号", "locked": False}],
        "agents": agents_out,
        "perms": flat_perms,
        "countries": countries_out,
        "env_admin": env_admin,
        "can_edit_users": can_edit,
        "can_edit_roles": can_edit,
    }
