"""Audit catalog: Chinese labels, DB snapshot specs, and route-to-audit-action matching for all 12 Agents."""
from __future__ import annotations

import re
from typing import Any

CATEGORY_LABELS: dict[str, str] = {
    "auth": "登录与安全",
    "create": "新增",
    "update": "修改",
    "delete": "删除",
    "action": "业务操作",
}

MODULE_LABELS: dict[str, str] = {
    "discovery": "客户搜索 Agent",
    "research": "企业背调 Agent",
    "crm": "客户审核与 CRM",
    "outreach": "开发信与 WhatsApp",
    "sourcing": "智能选型与资料",
    "quotation": "智能报价与快速报价",
    "wf_email": "报价邮件与跟进",
    "order": "订单交接 Agent",
    "orchestrator": "多 Agent 编排中枢",
    "gpt_ppt": "GPT 助手与 PPT",
    "docs_wf": "技术资料与画布",
    "system": "系统与安全",
}

ACTION_LABELS: dict[str, str] = {
    "login_ok": "登录成功",
    "login_fail": "登录失败",
    "login_locked": "登录被锁定",
    "login_mfa_challenge": "密码通过·待2FA",
    "2fa_setup": "初始化 2FA 密钥",
    "2fa_ok": "2FA 验证通过",
    "2fa_fail": "2FA 验证失败",
    "2fa_locked": "2FA 被锁定",
    "google_ok": "Google 登录",
    "google_unmatched": "Google 未授权",
    "logout": "退出登录",
    "register": "提交注册",
    "password_change": "修改密码",
    "password_change_fail": "修改密码失败",
    "user_create": "新建账号",
    "user_patch": "修改账号",
    "user_reset_2fa": "重置 2FA",
    "user_reset_password": "重置密码",
    "role_perms_update": "修改角色权限表",
    "role_perms_reset": "还原角色权限表",
    "erp_users_sync": "同步广州账号",
}

FIELD_LABELS: dict[str, str] = {
    "username": "账号", "display_name": "姓名", "email": "邮箱", "role": "角色", "status": "状态",
    "require_2fa": "强制2FA", "permissions": "单独权限", "permissions_json": "单独权限", "allowed_countries": "负责国家范围", "name": "名称",
    "country": "国家", "city": "城市", "keywords": "关键词", "max_results": "上限数量", "enabled": "启用",
    "archived": "归档", "schedule_hour_utc": "定时小时(UTC)", "customer_level": "客户等级", "review_note": "审核备注",
    "in_crm": "已入库", "phone": "电话", "domain": "域名", "gz_sync_status": "广州同步状态", "title": "标题",
    "qid": "报价编号", "customer": "客户", "customer_name": "客户名", "product": "产品", "model": "型号",
    "qty": "数量", "currency": "币种", "margin": "利润率", "unit_price": "单价", "total_price": "总价",
    "net_unit_price": "折后单价", "net_total": "折后总价", "gross_margin_pct": "毛利率%", "avg_margin_pct": "平均毛利率%",
    "grand_total": "总金额", "pricing_mode": "定价模式", "notes": "备注", "subject": "主题", "to_email": "收件人",
    "delivery_mode": "发送模式", "selected": "已选中", "review_status": "审核状态", "purchase_price": "采购价",
    "price_currency": "采购币种", "moq": "MOQ", "supplier_name": "供应商", "supplier_model": "供应商型号",
    "product_name": "产品名", "primary_provider": "主模型厂商", "primary_model": "主模型", "fallback_provider": "备用厂商",
    "fallback_model": "备用模型", "require_human_approval": "需人工审批", "max_tokens": "Token上限",
    "daily_budget_usd": "日预算($)", "monthly_budget_usd": "月预算($)", "prompt_version": "提示词版本",
    "system_prompt": "系统提示词", "max_concurrency": "最大并发", "model_pattern": "模型匹配", "default_model": "默认模型",
    "base_url": "接口地址", "api_key": "API密钥", "endpoint_url": "配置值/地址", "mode": "模式",
    "provider": "厂商", "cap": "能力", "api_mode": "调用模式", "machine": "渲染机", "approval_status": "审批状态",
    "reject_reason": "退回原因", "daily_limit": "日发信上限", "is_default": "默认邮箱", "imap_enabled": "收信IMAP",
    "smtp_host": "SMTP主机", "imap_host": "IMAP主机", "smtp_pass": "SMTP密码", "imap_pass": "IMAP密码",
    "password": "密码", "access_token": "访问令牌", "app_secret": "应用密钥", "digest_hour": "汇总小时",
    "wa_to": "WA接收号", "wa_template": "WA模板", "cmb_phone": "告警电话", "cmb_apikey": "告警密钥",
    "webhook_url": "Webhook地址", "phone_number_id": "WA号码ID", "display_phone": "展示号码",
    "verified_name": "认证名称", "po_number": "PO号", "base_scene": "基础场景", "deleted": "已删除",
    "theme_key": "主题", "language": "语言", "slide_count": "页数", "config_json": "配置", "description": "说明",
    "filename": "文件名", "handoff_uid": "交接编号", "quote_number": "报价单号", "version": "版本", "last_status": "检测状态",
}

SNAPSHOT_SPECS: dict[str, dict[str, Any]] = {
    "crm_leads": {"table": "crm_leads", "pk": "id", "int_pk": True, "label": "name", "cols": ["name", "country", "city", "status", "in_crm", "customer_level", "review_note", "email", "phone", "domain", "gz_sync_status"]},
    "lead_search_campaigns": {"table": "lead_search_campaigns", "pk": "id", "int_pk": True, "label": "name", "cols": ["name", "country", "city", "keywords", "max_results", "enabled", "archived", "schedule_hour_utc"]},
    "discovery_presets": {"table": "discovery_presets", "pk": "id", "int_pk": True, "label": "name", "cols": ["name", "config_json"]},
    "outreach_mailboxes": {"table": "outreach_mailboxes", "pk": "id", "int_pk": True, "label": "email", "cols": ["email", "display_name", "domain", "enabled", "is_default", "daily_limit", "imap_enabled", "smtp_host", "imap_host"]},
    "quotes": {"table": "quotes", "pk": "id", "int_pk": True, "label": "qid", "cols": ["qid", "customer", "product", "power", "chip", "driver", "acc", "qty", "currency", "margin", "status", "unit_price", "total_price", "reject_reason"]},
    "gz_quotes": {"table": "gz_quotes", "pk": "id", "int_pk": True, "label": "qid", "cols": ["qid", "customer", "model", "qty", "currency", "customer_level", "pricing_mode", "net_unit_price", "net_total", "gross_margin_pct", "status", "notes", "gz_sync_status"]},
    "wf_quotations": {"table": "wf_quotations", "pk": "id", "int_pk": True, "label": "quote_number", "cols": ["quote_number", "version", "customer_name", "customer_level", "currency", "pricing_mode", "grand_total", "avg_margin_pct", "status", "gz_sync_status"]},
    "wf_email_tasks": {"table": "wf_email_tasks", "pk": "id", "int_pk": True, "label": "subject", "cols": ["customer_name", "to_email", "subject", "delivery_mode", "status", "gz_sync_status"]},
    "wf_sourcing_candidates": {"table": "wf_sourcing_candidates", "pk": "id", "int_pk": True, "label": "supplier_model", "cols": ["supplier_name", "supplier_model", "product_name", "purchase_price", "price_currency", "moq", "selected", "review_status"]},
    "wf_order_handoffs": {"table": "wf_order_handoffs", "pk": "id", "int_pk": True, "label": "customer_name", "cols": ["handoff_uid", "customer_name", "po_number", "status"]},
    "wf_agents": {"table": "wf_agents", "pk": "agent_key", "int_pk": False, "label": "name", "cols": ["name", "enabled", "primary_provider", "primary_model", "fallback_provider", "fallback_model", "require_human_approval", "max_tokens", "daily_budget_usd", "prompt_version", "system_prompt"]},
    "wf_model_policies": {"table": "wf_model_policies", "pk": "policy_key", "int_pk": False, "label": "policy_key", "cols": ["provider", "model_pattern", "max_concurrency", "daily_budget_usd", "monthly_budget_usd", "enabled"]},
    "user_workflows": {"table": "user_workflows", "pk": "wf_key", "int_pk": False, "user_id_col": "user_id", "label": "title", "cols": ["wf_key", "title", "base_scene"]},
    "llm_providers": {"table": "llm_providers", "pk": "provider", "int_pk": False, "label": "display_name", "cols": ["provider", "display_name", "base_url", "default_model", "last_status"]},
    "llm_task_routes": {"table": "llm_task_routes", "pk": "task_key", "int_pk": False, "label": "task_name", "cols": ["task_key", "task_name", "mode", "provider", "model"]},
    "system_configs": {"table": "system_configs", "pk": "sys_key", "int_pk": False, "label": "display_name", "cols": ["sys_key", "display_name", "endpoint_url", "status"]},
    "agent_capabilities": {"table": "agent_capabilities", "pk": "cap", "int_pk": False, "label": "cap", "cols": ["cap", "provider", "model", "api_mode", "enabled"]},
    "ppt_templates": {"table": "ppt_templates", "pk": "id", "int_pk": True, "label": "name", "cols": ["name", "filename", "description"]},
    "ppt_decks": {"table": "ppt_decks", "pk": "id", "int_pk": True, "label": "title", "cols": ["title", "status", "theme_key", "language", "slide_count"]},
    "agent_conversations": {"table": "agent_conversations", "pk": "id", "int_pk": True, "label": "title", "cols": ["title", "deleted"]},
    "doc_jobs": {"table": "doc_jobs", "pk": "id", "int_pk": True, "label": "model_code", "cols": ["model_code", "filename", "machine", "approval_status", "reject_reason"]},
    "ops_alert_config": {"table": "ops_alert_config", "singleton": True, "label": "enabled", "cols": ["enabled", "digest_hour", "wa_to", "wa_template", "cmb_phone"]},
    "whatsapp_config": {"table": "whatsapp_config", "singleton": True, "label": "display_phone", "cols": ["enabled", "phone_number_id", "display_phone", "verified_name"]},
}

# (method, regex, action, category, module, label, snapshot_spec, resource_type)
_RAW_RULES: tuple[tuple[str, str, str, str, str, str, str | None, str], ...] = (
    # discovery
    ("PUT", r"^/api/v1/discovery/channels/([^/]+)/credential$", "disc_cred_update", "update", "discovery", "配置搜客渠道密钥", None, "channel"),
    ("POST", r"^/api/v1/discovery/presets$", "disc_preset_create", "create", "discovery", "新建搜索预设", None, "preset"),
    ("PUT", r"^/api/v1/discovery/presets/(\d+)$", "disc_preset_update", "update", "discovery", "修改搜索预设", "discovery_presets", "preset"),
    ("DELETE", r"^/api/v1/discovery/presets/(\d+)$", "disc_preset_delete", "delete", "discovery", "删除搜索预设", "discovery_presets", "preset"),
    ("POST", r"^/api/v1/discovery/campaigns$", "disc_plan_create", "create", "discovery", "新建搜索计划", None, "campaign"),
    ("PUT", r"^/api/v1/discovery/campaigns/(\d+)$", "disc_plan_update", "update", "discovery", "修改搜索计划", "lead_search_campaigns", "campaign"),
    ("PATCH", r"^/api/v1/discovery/campaigns/(\d+)$", "disc_plan_patch", "update", "discovery", "启停/修改搜索计划", "lead_search_campaigns", "campaign"),
    ("DELETE", r"^/api/v1/discovery/campaigns/(\d+)$", "disc_plan_delete", "delete", "discovery", "删除/归档搜索计划", "lead_search_campaigns", "campaign"),
    ("POST", r"^/api/v1/discovery/campaigns/(\d+)/copy$", "disc_plan_copy", "create", "discovery", "复制搜索计划", "lead_search_campaigns", "campaign"),
    ("PUT", r"^/api/v1/discovery/settings$", "disc_settings_update", "update", "discovery", "修改搜客设置", None, "settings"),
    ("POST", r"^/api/v1/discovery/run$", "disc_run", "action", "discovery", "发起客户搜索", None, "discovery_run"),
    ("POST", r"^/api/v1/discovery/runs/batch$", "disc_run_batch", "action", "discovery", "批量发起搜客", None, "discovery_run"),
    ("POST", r"^/api/v1/discovery/runs/(\d+)/retry$", "disc_run_retry", "action", "discovery", "重试搜客任务", None, "discovery_run"),
    ("POST", r"^/api/v1/discovery/hits/(\d+)/action$", "disc_hit_action", "action", "discovery", "处理搜客命中项", None, "discovery_hit"),
    ("POST", r"^/api/v1/discovery/imports$", "disc_import", "create", "discovery", "导入搜客名单", None, "import"),
    ("POST", r"^/api/v1/discovery/target-search$", "disc_target_search", "action", "discovery", "指定公司查重搜客", None, "discovery_run"),
    ("POST", r"^/api/v1/discovery/target-search/extract-image$", "disc_extract_image", "action", "discovery", "图片名单提取公司", None, "discovery_run"),
    ("POST", r"^/api/v1/discovery/preview$", "disc_preview", "action", "discovery", "预览搜客规则", None, "campaign"),
    # research
    ("POST", r"^/api/v1/leads/(\d+)/research$", "lead_research", "action", "research", "触发企业深度背调", "crm_leads", "lead"),
    ("POST", r"^/api/v1/leads/research-pending$", "lead_research_batch", "action", "research", "批量触发待背调", None, "lead"),
    ("POST", r"^/api/v1/leads/research-by-score$", "lead_research_score", "action", "research", "按评分批量背调", None, "lead"),
    ("POST", r"^/api/v1/leads/(\d+)/research/streetview$", "lead_streetview", "action", "research", "抓取客户街景", "crm_leads", "lead"),
    ("POST", r"^/api/v1/leads/(\d+)/research/enrich-intel$", "lead_intel", "action", "research", "补充企业社媒情报", "crm_leads", "lead"),
    ("PUT", r"^/api/v1/research/settings$", "rs_settings_update", "update", "research", "修改背调策略配置", None, "settings"),
    ("POST", r"^/api/v1/research/screen$", "rs_screen", "action", "research", "运行客户初筛评分", None, "research"),
    ("POST", r"^/api/v1/research/tasks$", "rs_task_create", "action", "research", "创建背调任务", None, "research_task"),
    ("POST", r"^/api/v1/research/tasks/(\d+)/retry$", "rs_task_retry", "action", "research", "重试背调任务", None, "research_task"),
    ("POST", r"^/api/v1/research/reports/(\d+)/retry-pdf$", "rs_pdf_retry", "action", "research", "重生成背调 PDF", None, "research_report"),
    ("POST", r"^/api/v1/research/review$", "rs_review", "action", "research", "提交背调审核结论", None, "research_report"),
    # crm
    ("POST", r"^/api/v1/leads$", "lead_create", "create", "crm", "新建客户线索", None, "lead"),
    ("POST", r"^/api/v1/leads/import-csv$", "lead_import_csv", "create", "crm", "CSV 导入客户线索", None, "lead"),
    ("POST", r"^/api/v1/leads/(\d+)/enrich$", "lead_enrich", "action", "crm", "补全线索资料", "crm_leads", "lead"),
    ("PUT", r"^/api/v1/leads/(\d+)/level$", "lead_level_update", "update", "crm", "修改客户 P 级", "crm_leads", "lead"),
    ("PUT", r"^/api/v1/leads/(\d+)/note$", "lead_note_update", "update", "crm", "修改审核备注", "crm_leads", "lead"),
    ("POST", r"^/api/v1/leads/(\d+)/confirm-crm$", "lead_confirm_crm", "action", "crm", "确认入库并推广州", "crm_leads", "lead"),
    ("POST", r"^/api/v1/leads/bulk-confirm$", "lead_bulk_confirm", "action", "crm", "批量确认入库", None, "lead"),
    ("POST", r"^/api/v1/leads/(\d+)/sync-gz$", "lead_sync_gz", "action", "crm", "重试同步广州 CRM", "crm_leads", "lead"),
    ("POST", r"^/api/v1/leads/(\d+)/drop$", "lead_drop", "delete", "crm", "放弃/移除线索", "crm_leads", "lead"),
    # outreach & whatsapp & inbound mail
    ("POST", r"^/api/v1/leads/(\d+)/outreach/draft$", "outreach_draft", "action", "outreach", "起草开发信", "crm_leads", "lead"),
    ("POST", r"^/api/v1/leads/(\d+)/onboard-and-draft$", "outreach_onboard_draft", "action", "outreach", "入库并起草开发信", "crm_leads", "lead"),
    ("POST", r"^/api/v1/leads/(\d+)/outreach/approve$", "outreach_approve", "action", "outreach", "批准发送开发信", "crm_leads", "lead"),
    ("POST", r"^/api/v1/leads/(\d+)/outreach/send-now$", "outreach_send_now", "action", "outreach", "立即发送开发信", "crm_leads", "lead"),
    ("POST", r"^/api/v1/leads/(\d+)/outreach/opt-out$", "outreach_opt_out", "update", "outreach", "标记退订免打扰", "crm_leads", "lead"),
    ("POST", r"^/api/v1/leads/(\d+)/messages/inbound$", "mail_inbound_add", "create", "outreach", "录入客户来信", "crm_leads", "message"),
    ("POST", r"^/api/v1/leads/(\d+)/messages/approve-reply$", "mail_reply_approve", "action", "outreach", "批准回复客户", "crm_leads", "message"),
    ("POST", r"^/api/v1/leads/(\d+)/messages/(\d+)/draft-reply$", "mail_reply_draft", "action", "outreach", "起草邮件回复", "crm_leads", "message"),
    ("POST", r"^/api/v1/leads/(\d+)/messages/(\d+)/send-reply$", "mail_reply_send", "action", "outreach", "发送邮件回复", "crm_leads", "message"),
    ("POST", r"^/api/v1/outreach/mailboxes$", "mailbox_create", "create", "outreach", "新增发信邮箱", None, "mailbox"),
    ("PATCH", r"^/api/v1/outreach/mailboxes/(\d+)$", "mailbox_update", "update", "outreach", "修改发信邮箱", "outreach_mailboxes", "mailbox"),
    ("DELETE", r"^/api/v1/outreach/mailboxes/(\d+)$", "mailbox_delete", "delete", "outreach", "删除发信邮箱", "outreach_mailboxes", "mailbox"),
    ("POST", r"^/api/v1/outreach/templates/regenerate$", "outreach_tpl_regen", "action", "outreach", "重生成周度信件模板", None, "template"),
    ("PUT", r"^/api/v1/mail-inbound/mailboxes/(\d+)$", "imap_update", "update", "outreach", "修改收信 IMAP 配置", "outreach_mailboxes", "mailbox"),
    ("POST", r"^/api/v1/mail-inbound/mailboxes/(\d+)/test$", "imap_test", "action", "outreach", "测试收信 IMAP", "outreach_mailboxes", "mailbox"),
    ("POST", r"^/api/v1/mail-inbound/check-now$", "imap_check", "action", "outreach", "立即收取客户来信", None, "mailbox"),
    ("PUT", r"^/api/v1/whatsapp/config$", "wa_config_update", "update", "outreach", "修改 WhatsApp 配置", "whatsapp_config", "whatsapp"),
    ("POST", r"^/api/v1/whatsapp/test$", "wa_test", "action", "outreach", "测试 WhatsApp 连接", None, "whatsapp"),
    ("POST", r"^/api/v1/whatsapp/templates/sync$", "wa_tpl_sync", "action", "outreach", "同步 WhatsApp 模板", None, "whatsapp"),
    ("POST", r"^/api/v1/whatsapp/draft-text$", "wa_draft", "action", "outreach", "生成 WhatsApp 文案", None, "whatsapp"),
    ("POST", r"^/api/v1/whatsapp/send$", "wa_send", "action", "outreach", "发送 WhatsApp 消息", None, "whatsapp"),
    # sourcing
    ("POST", r"^/api/v1/sourcing/tasks/(\d+)/candidates$", "src_cand_add", "create", "sourcing", "添加选型候选产品", None, "candidate"),
    ("PATCH", r"^/api/v1/sourcing/candidates/(\d+)$", "src_cand_update", "update", "sourcing", "修改选型候选产品", "wf_sourcing_candidates", "candidate"),
    ("DELETE", r"^/api/v1/sourcing/candidates/(\d+)$", "src_cand_delete", "delete", "sourcing", "删除选型候选产品", "wf_sourcing_candidates", "candidate"),
    ("POST", r"^/api/v1/sourcing/tasks/(\d+)/confirm-selection$", "src_confirm", "action", "sourcing", "确认最终选型", None, "wf_task"),
    # quotation & quick quote
    ("POST", r"^/api/v1/quotes/parse$", "quote_parse", "action", "quotation", "解析报价需求", None, "quote"),
    ("POST", r"^/api/v1/quotes$", "quote_create", "create", "quotation", "新建报价单", None, "quote"),
    ("PATCH", r"^/api/v1/quotes/(\d+)$", "quote_update", "update", "quotation", "修改报价单", "quotes", "quote"),
    ("POST", r"^/api/v1/quotes/(\d+)/submit$", "quote_submit", "action", "quotation", "提交报价审核", "quotes", "quote"),
    ("POST", r"^/api/v1/quotes/(\d+)/approve$", "quote_approve", "action", "quotation", "审批通过报价", "quotes", "quote"),
    ("POST", r"^/api/v1/quotes/(\d+)/reject$", "quote_reject", "action", "quotation", "退回报价单", "quotes", "quote"),
    ("POST", r"^/api/v1/quotes/(\d+)/confirm$", "quote_confirm", "action", "quotation", "确认报价下单", "quotes", "quote"),
    ("POST", r"^/api/v1/gz-quotes/parse$", "gz_quote_parse", "action", "quotation", "一句话拆解报价", None, "gz_quote"),
    ("POST", r"^/api/v1/gz-quotes/parse-image$", "gz_quote_img", "action", "quotation", "识图拆解报价", None, "gz_quote"),
    ("POST", r"^/api/v1/gz-quotes/calculate$", "gz_quote_calc", "action", "quotation", "核算广州实时报价", None, "gz_quote"),
    ("POST", r"^/api/v1/gz-quotes$", "gz_quote_save", "create", "quotation", "保存广州同款报价", None, "gz_quote"),
    ("POST", r"^/api/v1/gz-quotes/(\d+)/push-gz$", "gz_quote_push", "action", "quotation", "推送广州报价草稿", "gz_quotes", "gz_quote"),
    ("POST", r"^/api/v1/gz-quotes/(\d+)/submit-gz$", "gz_quote_submit", "action", "quotation", "提交广州报价审批", "gz_quotes", "gz_quote"),
    ("POST", r"^/api/v1/gz-quotes/(\d+)/approve$", "gz_quote_approve", "action", "quotation", "审批广州同款报价", "gz_quotes", "gz_quote"),
    ("POST", r"^/api/v1/gz-quotes/(\d+)/send-external$", "gz_quote_send", "action", "quotation", "外发正式报价单", "gz_quotes", "gz_quote"),
    ("POST", r"^/api/v1/wf-quotes/outbox/(\d+)/retry$", "wf_quote_retry", "action", "quotation", "重试推送广州报价", None, "wf_quote"),
    ("PATCH", r"^/api/v1/wf-quotes/(\d+)$", "wf_quote_update", "update", "quotation", "修改工作流报价", "wf_quotations", "wf_quote"),
    ("POST", r"^/api/v1/wf-quotes/(\d+)/generate-files$", "wf_quote_files", "action", "quotation", "生成报价 PDF/Excel", "wf_quotations", "wf_quote"),
    ("POST", r"^/api/v1/wf-quotes/(\d+)/submit$", "wf_quote_submit", "action", "quotation", "提交工作流报价审核", "wf_quotations", "wf_quote"),
    ("POST", r"^/api/v1/wf-quotes/(\d+)/approve$", "wf_quote_approve", "action", "quotation", "审批通过工作流报价", "wf_quotations", "wf_quote"),
    ("POST", r"^/api/v1/wf-quotes/(\d+)/reject$", "wf_quote_reject", "action", "quotation", "退回工作流报价", "wf_quotations", "wf_quote"),
    ("POST", r"^/api/v1/wf-quotes/(\d+)/new-version$", "wf_quote_new_ver", "create", "quotation", "创建报价新版本", "wf_quotations", "wf_quote"),
    ("POST", r"^/api/v1/wf-quotes/(\d+)/sync-gz$", "wf_quote_sync", "action", "quotation", "同步报价回广州", "wf_quotations", "wf_quote"),
    ("POST", r"^/api/v1/quick-quote/parse$", "qq_parse", "action", "quotation", "快速报价解析", None, "wf_quote"),
    ("PATCH", r"^/api/v1/quick-quote/(\d+)$", "qq_update", "update", "quotation", "修改快速报价", "wf_quotations", "wf_quote"),
    ("POST", r"^/api/v1/quick-quote/(\d+)/submit-gz$", "qq_submit", "action", "quotation", "快速报价推广州审", "wf_quotations", "wf_quote"),
    ("POST", r"^/api/v1/quick-quote/(\d+)/finalize$", "qq_finalize", "action", "quotation", "定稿生成报价与邮件", "wf_quotations", "wf_quote"),
    ("POST", r"^/api/v1/quick-quote/(\d+)/regen-email$", "qq_regen_mail", "action", "quotation", "重生成报价邮件", "wf_quotations", "wf_quote"),
    # wf emails & followups & orders
    ("POST", r"^/api/v1/wf-emails/draft$", "wf_email_draft", "create", "wf_email", "撰写报价邮件草稿", None, "wf_email"),
    ("PATCH", r"^/api/v1/wf-emails/(\d+)$", "wf_email_update", "update", "wf_email", "修改报价邮件", "wf_email_tasks", "wf_email"),
    ("POST", r"^/api/v1/wf-emails/(\d+)/approve$", "wf_email_approve", "action", "wf_email", "审核通过报价邮件", "wf_email_tasks", "wf_email"),
    ("POST", r"^/api/v1/wf-emails/(\d+)/send$", "wf_email_send", "action", "wf_email", "发送报价邮件", "wf_email_tasks", "wf_email"),
    ("POST", r"^/api/v1/wf-emails/(\d+)/cancel$", "wf_email_cancel", "delete", "wf_email", "取消报价邮件", "wf_email_tasks", "wf_email"),
    ("POST", r"^/api/v1/wf-emails/(\d+)/sync-gz$", "wf_email_sync", "action", "wf_email", "同步邮件回广州", "wf_email_tasks", "wf_email"),
    ("POST", r"^/api/v1/wf-followups/analyze$", "wf_followup_analyze", "action", "wf_email", "分析客户回复意图", None, "followup"),
    ("POST", r"^/api/v1/wf-followups/(\d+)/action$", "wf_followup_action", "action", "wf_email", "执行跟进动作", None, "followup"),
    ("POST", r"^/api/v1/wf-followups/(\d+)/sync-gz$", "wf_followup_sync", "action", "wf_email", "同步跟进回广州", None, "followup"),
    ("POST", r"^/api/v1/wf-orders/prepare$", "wf_order_prepare", "create", "order", "准备订单交接包", None, "order_handoff"),
    ("POST", r"^/api/v1/wf-orders/(\d+)/confirm$", "wf_order_confirm", "action", "order", "确认客户正式订单", "wf_order_handoffs", "order_handoff"),
    ("POST", r"^/api/v1/wf-orders/(\d+)/gz-import$", "wf_order_import", "action", "order", "导入订单到广州 ERP", "wf_order_handoffs", "order_handoff"),
    # orchestrator
    ("POST", r"^/api/v1/orch/agents$", "orch_agent_create", "create", "orchestrator", "新增编排 Agent", None, "agent"),
    ("PUT", r"^/api/v1/orch/agents/([^/]+)$", "orch_agent_update", "update", "orchestrator", "修改 Agent 配置/提示词", "wf_agents", "agent"),
    ("POST", r"^/api/v1/orch/agents/([^/]+)/prompts/(\d+)/rollback$", "orch_prompt_rollback", "update", "orchestrator", "回滚 Agent 提示词", "wf_agents", "agent"),
    ("PUT", r"^/api/v1/orch/policies/([^/]+)$", "orch_policy_update", "update", "orchestrator", "修改模型预算策略", "wf_model_policies", "policy"),
    ("POST", r"^/api/v1/orch/model-test$", "orch_model_test", "action", "orchestrator", "测试模型路由", None, "policy"),
    ("POST", r"^/api/v1/orch/tasks$", "orch_task_create", "create", "orchestrator", "发起多 Agent 任务", None, "wf_task"),
    ("POST", r"^/api/v1/orch/tasks/(\d+)/(pause|resume|cancel)$", "orch_task_ctrl", "action", "orchestrator", "暂停/恢复/取消任务", None, "wf_task"),
    ("POST", r"^/api/v1/orch/tasks/(\d+)/nodes/(\d+)/(approve|retry)$", "orch_node_act", "action", "orchestrator", "审批/重试任务节点", None, "wf_task"),
    # gpt & ppt
    ("POST", r"^/api/v1/agent/conversations$", "ga_conv_create", "create", "gpt_ppt", "新建 GPT 对话", None, "conversation"),
    ("PATCH", r"^/api/v1/agent/conversations/(\d+)$", "ga_conv_update", "update", "gpt_ppt", "重命名/更新对话", "agent_conversations", "conversation"),
    ("DELETE", r"^/api/v1/agent/conversations/(\d+)$", "ga_conv_delete", "delete", "gpt_ppt", "删除 GPT 对话", "agent_conversations", "conversation"),
    ("POST", r"^/api/v1/agent/conversations/(\d+)/messages$", "ga_msg_send", "action", "gpt_ppt", "发送 GPT 对话消息", "agent_conversations", "conversation"),
    ("POST", r"^/api/v1/agent/messages/(\d+)/(stop|regenerate|edit)$", "ga_msg_act", "action", "gpt_ppt", "停止/重生成/编辑消息", None, "message"),
    ("POST", r"^/api/v1/agent/files$", "ga_file_upload", "create", "gpt_ppt", "上传 GPT 对话文件", None, "file"),
    ("POST", r"^/api/v1/agent/files/(\d+)/upscale$", "ga_file_upscale", "action", "gpt_ppt", "高清放大图片", None, "file"),
    ("POST", r"^/api/v1/agent/tasks$", "ga_task_create", "create", "gpt_ppt", "发起 GPT 通用任务", None, "ga_task"),
    ("POST", r"^/api/v1/agent/tasks/(\d+)/(retry|revise|cancel|supply|handoff)$", "ga_task_act", "action", "gpt_ppt", "控制/交接 GPT 任务", None, "ga_task"),
    ("PUT", r"^/api/v1/agent/capabilities/([^/]+)$", "ga_cap_update", "update", "system", "修改能力模型矩阵", "agent_capabilities", "capability"),
    ("POST", r"^/api/v1/agent/capabilities/([^/]+)/probe$", "ga_cap_probe", "action", "system", "探测能力模型连通性", "agent_capabilities", "capability"),
    ("POST", r"^/api/v1/ppt/templates$", "ppt_tpl_create", "create", "gpt_ppt", "上传 PPT 模板", None, "ppt_template"),
    ("DELETE", r"^/api/v1/ppt/templates/(\d+)$", "ppt_tpl_delete", "delete", "gpt_ppt", "删除 PPT 模板", "ppt_templates", "ppt_template"),
    ("POST", r"^/api/v1/ppt/upload$", "ppt_upload", "create", "gpt_ppt", "上传 PPT 素材", None, "ppt"),
    ("POST", r"^/api/v1/ppt/generate$", "ppt_generate", "create", "gpt_ppt", "生成 PPT 方案", None, "ppt_deck"),
    ("POST", r"^/api/v1/ppt/decks/(\d+)/regenerate$", "ppt_regen", "action", "gpt_ppt", "重新生成 PPT", "ppt_decks", "ppt_deck"),
    ("DELETE", r"^/api/v1/ppt/decks/(\d+)$", "ppt_deck_delete", "delete", "gpt_ppt", "删除 PPT 方案", "ppt_decks", "ppt_deck"),
    # docs & workflows
    ("POST", r"^/api/v1/docs/upload$", "doc_upload", "create", "docs_wf", "上传 STEP/CAD 模型", None, "doc_job"),
    ("POST", r"^/api/v1/docs/(\d+)/assign-machine$", "doc_assign", "update", "docs_wf", "分配渲染机器", "doc_jobs", "doc_job"),
    ("POST", r"^/api/v1/docs/(\d+)/approve$", "doc_approve", "action", "docs_wf", "审批通过 Data Sheet", "doc_jobs", "doc_job"),
    ("POST", r"^/api/v1/docs/(\d+)/reject$", "doc_reject", "action", "docs_wf", "退回 Data Sheet", "doc_jobs", "doc_job"),
    ("POST", r"^/api/v1/workflows$", "wf_create", "create", "docs_wf", "新建自定义工作流", None, "workflow"),
    ("PUT", r"^/api/v1/workflows/([^/]+)$", "wf_update", "update", "docs_wf", "修改自定义工作流", "user_workflows", "workflow"),
    ("PUT", r"^/api/v1/workflows/([^/]+)/layout$", "wf_layout_save", "update", "docs_wf", "保存工作流画布布局", None, "workflow"),
    ("PUT", r"^/api/v1/workflows/([^/]+)/views$", "wf_views_save", "update", "docs_wf", "保存工作流视图", None, "workflow"),
    ("DELETE", r"^/api/v1/workflows/([^/]+)$", "wf_delete", "delete", "docs_wf", "删除自定义工作流", "user_workflows", "workflow"),
    # system & alerts & catalog
    ("PUT", r"^/api/v1/llm/providers/([^/]+)$", "llm_prov_update", "update", "system", "修改模型厂商配置", "llm_providers", "llm_provider"),
    ("POST", r"^/api/v1/llm/providers/([^/]+)/test$", "llm_prov_test", "action", "system", "测试模型厂商连通性", "llm_providers", "llm_provider"),
    ("PUT", r"^/api/v1/llm/tasks/([^/]+)$", "llm_task_update", "update", "system", "修改任务模型路由", "llm_task_routes", "llm_route"),
    ("PUT", r"^/api/v1/systems/([^/]+)$", "sys_cfg_update", "update", "system", "修改系统参数/开关", "system_configs", "system_config"),
    ("PUT", r"^/api/v1/alerts/config$", "alert_cfg_update", "update", "system", "修改告警通知配置", "ops_alert_config", "alert_config"),
    ("POST", r"^/api/v1/alerts/test$", "alert_test", "action", "system", "发送告警测试消息", None, "alert_config"),
    ("POST", r"^/api/v1/alerts/check-now$", "alert_check", "action", "system", "立即执行告警巡检", None, "alert_config"),
    ("POST", r"^/api/v1/catalog/sync$", "catalog_sync", "action", "system", "同步官网产品库", None, "catalog"),
)

for _m, _pat, _act, _cat, _mod, _lbl, _snap, _rt in _RAW_RULES:
    ACTION_LABELS.setdefault(_act, _lbl)

_COMPILED_RULES = [
    (m, re.compile(pat), act, cat, mod, lbl, snap, rt)
    for m, pat, act, cat, mod, lbl, snap, rt in _RAW_RULES
]


def _infer_module(path: str) -> str:
    for prefix, mod in (
        ("/api/v1/discovery", "discovery"), ("/api/v1/research", "research"), ("/api/v1/leads", "crm"),
        ("/api/v1/outreach", "outreach"), ("/api/v1/mail-inbound", "outreach"), ("/api/v1/whatsapp", "outreach"),
        ("/api/v1/sourcing", "sourcing"), ("/api/v1/gz-quotes", "quotation"), ("/api/v1/wf-quotes", "quotation"),
        ("/api/v1/quick-quote", "quotation"), ("/api/v1/quotes", "quotation"), ("/api/v1/wf-emails", "wf_email"),
        ("/api/v1/wf-followups", "wf_email"), ("/api/v1/wf-orders", "order"), ("/api/v1/orch", "orchestrator"),
        ("/api/v1/agent", "gpt_ppt"), ("/api/v1/ppt", "gpt_ppt"), ("/api/v1/docs", "docs_wf"),
        ("/api/v1/workflows", "docs_wf"),
    ):
        if path.startswith(prefix):
            return mod
    return "system"


def match_route(method: str, path: str) -> dict[str, Any]:
    mu = method.upper()
    for rm, rx, act, cat, mod, lbl, snap, rt in _COMPILED_RULES:
        if rm == mu:
            m = rx.match(path)
            if m:
                res_id = m.group(1) if m.groups() else ""
                return {"action": act, "category": cat, "module": mod, "label": lbl, "snapshot_spec": snap, "resource_type": rt, "resource_id": res_id}
    cat = "delete" if mu == "DELETE" else ("update" if mu in ("PUT", "PATCH") else "action")
    mod = _infer_module(path)
    return {"action": f"http_{mu.lower()}", "category": cat, "module": mod, "label": f"执行 {mu} {path}", "snapshot_spec": None, "resource_type": "", "resource_id": ""}
