"""Stage 6 Email Agent: multi-language commercial lighting email drafting & anti-leak safety validation."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import html
import json
import re
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .gz_bridge_client import gz_get_customer, is_bridge_configured, resolve_bridge_actor
from .model_router import invoke_model
from .wf_email_store import create_email_task
from .wf_quote_store import get_quotation

LANG_MAP: dict[str, str] = {
    "en": "English",
    "zh": "简体中文 (Simplified Chinese)",
    "vi": "Tiếng Việt (Vietnamese)",
    "es": "Español (Spanish)",
    "fr": "Français (French)",
    "ar": "العربية (Arabic)",
    "de": "Deutsch (German)",
}

COUNTRY_TZ_LANG: dict[str, tuple[str, str]] = {
    "VN": ("vi", "Asia/Ho_Chi_Minh"),
    "CN": ("zh", "Asia/Shanghai"),
    "HK": ("zh", "Asia/Hong_Kong"),
    "TW": ("zh", "Asia/Taipei"),
    "SA": ("en", "Asia/Riyadh"),
    "AE": ("en", "Asia/Dubai"),
    "EG": ("en", "Africa/Cairo"),
    "MA": ("fr", "Africa/Casablanca"),
    "TN": ("fr", "Africa/Tunis"),
    "US": ("en", "America/New_York"),
    "CA": ("en", "America/Toronto"),
    "GB": ("en", "Europe/London"),
    "DE": ("de", "Europe/Berlin"),
    "FR": ("fr", "Europe/Paris"),
    "ES": ("es", "Europe/Madrid"),
    "AU": ("en", "Australia/Sydney"),
    "MY": ("en", "Asia/Kuala_Lumpur"),
    "SG": ("en", "Asia/Singapore"),
}

_FORBIDDEN_INTERNAL_TERMS = (
    "采购成本", "采购价", "出厂底价", "毛利率", "内部利润", "供应商底价", "核价底表",
    "purchase_cost", "supplier_cost", "cost_rmb", "profit_margin", "margin_pct", "draft only",
)
_EMAIL_RE = re.compile(r"\A[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+\Z")


def sha256_file(path: str) -> str:
    p = Path(path or "")
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else ""


def compute_customer_work_hour_utc(tz_name: str, now_utc: datetime | None = None) -> datetime:
    base = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    try:
        tz = ZoneInfo(tz_name or "UTC")
    except Exception:
        tz = timezone.utc
    local = base.astimezone(tz)
    if local.weekday() < 5 and 9 <= local.hour < 17 and not (local.hour == 16 and local.minute >= 30):
        return (local + timedelta(minutes=15)).astimezone(timezone.utc)
    nxt = local
    if local.weekday() < 5 and (local.hour < 9 or (local.hour == 9 and local.minute < 30)):
        target = nxt.replace(hour=9, minute=30, second=0, microsecond=0)
    else:
        nxt = nxt + timedelta(days=1)
        while nxt.weekday() >= 5:
            nxt = nxt + timedelta(days=1)
        target = nxt.replace(hour=9, minute=30, second=0, microsecond=0)
    return target.astimezone(timezone.utc)


def build_customer_safe_attachments(quote: dict[str, Any]) -> list[dict[str, Any]]:
    snap = quote.get("locked_snapshot_json") or {}
    out: list[dict[str, Any]] = []
    for kind, pkey, skey in (
        ("pdf", "pdf_path", "pdf_sha256"),
        ("excel", "excel_path", "excel_sha256"),
    ):
        raw_p = str(quote.get(pkey) or snap.get(pkey) or "").strip()
        if not raw_p:
            continue
        p = Path(raw_p)
        if not p.is_file():
            continue
        live_sha = hashlib.sha256(p.read_bytes()).hexdigest()
        exp_sha = str(snap.get(skey) or "").strip().lower()
        out.append({
            "kind": kind,
            "name": p.name,
            "path": str(p),
            "sha256": live_sha,
            "expected_sha256": exp_sha,
            "hash_match": (not exp_sha) or (live_sha == exp_sha),
            "size_bytes": p.stat().st_size,
        })
    return out


def run_email_safety_check(email_row: dict[str, Any], quote: dict[str, Any] | None = None) -> dict[str, Any]:
    blocking: list[str] = []
    warnings: list[str] = []
    to_raw = str(email_row.get("to_email") or "").strip()
    addrs = [a.strip() for a in re.split(r"[,;]+", to_raw) if a.strip()]
    if not addrs:
        blocking.append("缺少收件人邮箱 (to_email)")
    elif any(not _EMAIL_RE.match(a) or "\r" in a or "\n" in a for a in addrs):
        blocking.append("收件人邮箱格式无效或包含非法换行符")

    subj = str(email_row.get("subject") or "").strip()
    body = str(email_row.get("body_text") or "").strip()
    body_html = str(email_row.get("body_html") or "")
    if not subj or "\r" in subj or "\n" in subj:
        blocking.append("邮件主题不能为空或包含换行符")
    if len(body) < 15:
        blocking.append("邮件正文过短或为空")

    hay = f"{subj}\n{body}\n{body_html}".lower()
    for term in _FORBIDDEN_INTERNAL_TERMS:
        if term.lower() in hay:
            blocking.append(f"防泄密拦截：邮件内容包含内部敏感词「{term}」")

    if quote:
        for ln in (quote.get("lines_json") or []):
            if not isinstance(ln, dict):
                continue
            for skey in ("supplier_name", "supplier_code"):
                sv = str(ln.get(skey) or "").strip()
                if len(sv) >= 4 and sv.lower() not in ("artdon", "novlight") and sv.lower() in hay:
                    blocking.append(f"防泄密拦截：邮件正文泄露供应商内部标识「{sv}」")
        if quote.get("status") != "approved":
            blocking.append("关联报价单尚未批准，不允许对外发送")

    atts = email_row.get("attachments_json") or []
    checked_atts: list[dict[str, Any]] = []
    if not atts:
        warnings.append("当前邮件未附带报价单 PDF/Excel 附件")
    for att in atts:
        if not isinstance(att, dict):
            continue
        p = Path(str(att.get("path") or ""))
        name = str(att.get("name") or p.name or "file")
        if not p.is_file():
            blocking.append(f"附件文件缺失：{name}")
            continue
        size = p.stat().st_size
        if size <= 0 or size > 10 * 1024 * 1024:
            blocking.append(f"附件大小异常（须 1B~10MB）：{name}")
            continue
        live_sha = hashlib.sha256(p.read_bytes()).hexdigest()
        rec_sha = str(att.get("sha256") or "").lower()
        if rec_sha and live_sha != rec_sha:
            blocking.append(f"附件 SHA-256 校验不一致：{name}")
        checked_atts.append({"name": name, "size_bytes": size, "sha256": live_sha})

    return {
        "passed": len(blocking) == 0,
        "blocking_issues": blocking,
        "warnings": warnings,
        "checked_attachments": checked_atts,
    }


def render_corporate_html(greeting: str, body_text: str, quote_no: str, summary_line: str, signature: str) -> str:
    paras = "".join(
        f"<p style='margin:0 0 12px;line-height:1.6;color:#1e293b'>{html.escape(p.strip())}</p>"
        for p in str(body_text or "").splitlines() if p.strip()
    )
    greet_html = f"<p style='margin:0 0 12px;font-weight:600;color:#0f172a'>{html.escape(greeting)}</p>" if greeting else ""
    sig_html = (
        f"<div style='margin-top:18px;padding-top:12px;border-top:1px solid #e2e8f0;"
        f"font-size:13px;color:#334155;white-space:pre-line'>{html.escape(signature)}</div>"
    ) if signature else ""
    return (
        "<div style='font-family:Segoe UI,Helvetica,Arial,sans-serif;max-width:680px;margin:0 auto;"
        "padding:24px;border:1px solid #e2e8f0;border-radius:10px;background:#ffffff'>"
        f"<div style='border-bottom:2px solid #0f172a;padding-bottom:10px;margin-bottom:16px'>"
        f"<strong style='font-size:15px;color:#0f172a'>Artdon Commercial Lighting · Quotation {html.escape(quote_no)}</strong>"
        f"<div style='font-size:12px;color:#475569;margin-top:4px'>{html.escape(summary_line)}</div></div>"
        f"{greet_html}{paras}{sig_html}</div>"
    )


async def _resolve_customer_context(quote: dict[str, Any], actor: str) -> dict[str, Any]:
    out = {"contact": "", "email": "", "country": "", "language": "", "timezone": "UTC"}
    cid = quote.get("customer_id") or quote.get("customer_code")
    if cid and is_bridge_configured():
        try:
            b_actor = resolve_bridge_actor(actor)
            det = await gz_get_customer(b_actor, str(cid))
            data_obj = det.get("data") if isinstance(det, dict) and isinstance(det.get("data"), dict) else det
            cust = (data_obj.get("customer") if isinstance(data_obj, dict) else {}) or {}
            if isinstance(cust, dict):
                country = str(cust.get("country_code") or "").upper()
                lang_def, tz_def = COUNTRY_TZ_LANG.get(country, ("en", "UTC"))
                out.update({
                    "contact": str(cust.get("contact_name") or ""),
                    "email": str(cust.get("email") or ""),
                    "country": country,
                    "language": str(cust.get("language") or lang_def or "en").lower(),
                    "timezone": tz_def,
                })
        except Exception:
            pass
    return out


async def draft_quote_email(
    quote_id: int, actor: str, *, language: str = "", to_email: str = "", cc_emails: str = "",
    account_id: str = "legacy-1", custom_note: str = "", task_id: int | None = None,
    snapshot: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    quote = get_quotation(quote_id)
    if not quote:
        raise ValueError("报价单不存在")
    if quote["status"] != "approved":
        raise ValueError("仅已人工批准的报价单才允许生成客户报价邮件")

    cust_ctx = await _resolve_customer_context(quote, actor)
    lang_code = (language or cust_ctx.get("language") or "en").strip().lower()
    if lang_code not in LANG_MAP:
        lang_code = "en"
    lang_label = LANG_MAP[lang_code]
    safe_lines = [
        {
            "line_no": ln.get("line_no"),
            "model_code": ln.get("model_code"),
            "product_name": ln.get("product_name"),
            "specs": ln.get("specs_summary"),
            "config": ln.get("config_desc"),
            "qty": ln.get("qty"),
            "unit_price": ln.get("unit_price_quote"),
            "line_total": ln.get("line_total_quote"),
        }
        for ln in (quote.get("lines_json") or []) if isinstance(ln, dict)
    ]
    quote_no = str(quote.get("gz_quote_number") or quote.get("quote_number") or quote.get("quote_uid"))
    cur = str(quote.get("currency") or "USD")
    total = float(quote.get("grand_total") or 0)
    sys_p = (
        "You are a senior export sales engineer for Artdon Commercial Lighting. "
        "Write a concise, natural, B2B commercial-lighting quotation email strictly using the provided customer-visible fields. "
        "NEVER mention internal purchase cost, RMB cost, margin percentage, or factory supplier identity. Output strict JSON."
    )
    usr_p = (
        f"Target Language: {lang_label} ({lang_code})\n"
        f"Customer Name: {quote.get('customer_name') or 'Valued Partner'} (Contact: {cust_ctx.get('contact') or 'Procurement Team'})\n"
        f"Quotation No: {quote_no} | Currency: {cur} | Grand Total: {total:,.2f}\n"
        f"Trade Terms: {quote.get('trade_terms')} | Payment: {quote.get('payment_terms')} | Lead Time: {quote.get('delivery_terms')} | Valid Until: {quote.get('valid_until')}\n"
        f"Customer-Safe Line Items:\n{json.dumps(safe_lines, ensure_ascii=False)}\n"
        f"Operator Note: {custom_note or 'None'}\n"
        'Return strict JSON keys: {"subject":"","greeting":"","body_text":"","signature":"","followup_suggestion":""}'
    )
    mr = await invoke_model("email", sys_p, usr_p, task_id=task_id or quote.get("task_id"), json_mode=True, snapshot=snapshot)
    parsed: dict[str, Any] = {}
    if mr.get("ok") and mr.get("text"):
        raw_t = re.sub(r"^```(?:json)?\s*|\s*```$", "", str(mr["text"]).strip(), flags=re.I)
        try:
            d = json.loads(raw_t)
            if isinstance(d, dict):
                parsed = d
        except Exception:
            pass

    subj = str(parsed.get("subject") or f"Artdon Commercial Lighting Quotation {quote_no} ({cur} {total:,.2f})").strip()
    greeting = str(parsed.get("greeting") or f"Dear {cust_ctx.get('contact') or quote.get('customer_name') or 'Partner'},").strip()
    body_text = str(parsed.get("body_text") or (
        f"Please find attached our official quotation {quote_no} ({cur} {total:,.2f}) for your requested commercial lighting fixtures "
        f"(PDF & Excel schedule enclosed).\n\nTrade terms: {quote.get('trade_terms')} | Delivery: {quote.get('delivery_terms')} | Valid until: {quote.get('valid_until')}."
    )).strip()
    signature = str(parsed.get("signature") or "Best regards,\nArtdon Commercial Lighting Export Team").strip()
    followup_sugg = str(parsed.get("followup_suggestion") or "3个工作日内跟进客户对光效参数及交期的反馈").strip()

    full_text = f"{greeting}\n\n{body_text}\n\n{signature}".strip()
    atts = build_customer_safe_attachments(quote)
    summary_line = f"{quote.get('customer_name') or ''} · {cur} {total:,.2f} · {len(safe_lines)} items"
    body_html = render_corporate_html(greeting, body_text, quote_no, summary_line, signature)
    final_to = (to_email or cust_ctx.get("email") or "").strip()

    draft_rec = {
        "task_id": task_id or quote.get("task_id"),
        "quote_id": quote["id"],
        "gz_quote_id": str(quote.get("gz_quote_id") or ""),
        "gz_quote_number": quote_no,
        "customer_id": quote.get("customer_id"),
        "customer_code": str(quote.get("customer_code") or ""),
        "customer_name": str(quote.get("customer_name") or ""),
        "language": lang_code,
        "account_id": account_id or "legacy-1",
        "to_email": final_to,
        "cc_emails": cc_emails.strip(),
        "subject": subj,
        "greeting": greeting,
        "body_text": full_text,
        "body_html": body_html,
        "signature": signature,
        "followup_suggestion": followup_sugg,
        "attachments_json": atts,
        "customer_timezone": cust_ctx.get("timezone") or "UTC",
        "status": "draft",
        "created_by": actor,
    }
    draft_rec["safety_check_json"] = run_email_safety_check(draft_rec, quote)
    saved = create_email_task(draft_rec)
    return saved, mr
