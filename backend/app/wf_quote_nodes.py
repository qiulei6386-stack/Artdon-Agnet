"""Stage 4 Quotation & Validation Agent workflow node handlers."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import re
import time
from typing import Any

from .gz_bridge_client import gz_get_quote_rules, gz_reserve_quote_number, resolve_bridge_actor
from .model_router import invoke_model
from .sourcing_store import list_task_candidates
from .wf_quote_calc import calculate_wf_quotation, validate_wf_quotation_deterministic
from .wf_quote_files import fetch_quote_images, render_wf_quote_excel, render_wf_quote_pdf
from .wf_quote_store import create_quotation, get_quotation, list_task_quotations, save_quote_files, update_quotation
from .wf_quote_sync import dispatch_outbox_item, enqueue_quote_outbox


def _cards_to_lines(task_id: int, ctx: dict[str, Any], default_qty: int) -> list[dict[str, Any]]:
    cards = ctx.get("product_data_cards") or []
    if not cards:
        cands = [c for c in list_task_candidates(task_id) if c.get("selected")]
        cards = [c.get("data_card_json") or c for c in cands]
    lines: list[dict[str, Any]] = []
    for cd in cards:
        lines.append({
            "candidate_id": cd.get("candidate_id") or cd.get("id"),
            "temp_product_id": cd.get("temp_product_id") or "",
            "supplier_code": cd.get("supplier_code") or "",
            "supplier_name": cd.get("supplier_name") or "",
            "supplier_model": cd.get("supplier_model") or "",
            "product_name": cd.get("product_name") or "",
            "specs": cd.get("specs") or cd.get("specs_json") or {},
            "images": cd.get("images") or cd.get("images_json") or [],
            "source_doc_id": cd.get("source_doc_id") or "",
            "source_version_id": cd.get("source_version_id") or "",
            "source_title": cd.get("source_title") or "",
            "source_location": cd.get("source_location") or "",
            "qty": default_qty,
            "moq": cd.get("moq"),
            "purchase_price": cd.get("purchase_price"),
            "price_currency": cd.get("price_currency") or "CNY",
            "price_valid_until": cd.get("price_valid_until") or "",
            "price_valid_status": cd.get("price_valid_status") or "unverified",
            "tax_note": cd.get("tax_note") or "",
        })
    return lines


async def run_quotation(task: dict[str, Any], _node: dict[str, Any], ctx: dict[str, Any], _snap: dict[str, Any]) -> dict[str, Any]:
    t0 = time.monotonic()
    actor = resolve_bridge_actor(task.get("created_by") or "")
    req = ctx.get("requirements") or ctx.get("requirement") or {}
    req_item = ((req.get("items") or [])[:1] or [{}])[0]
    qty = max(1, int(req_item.get("qty") or 100))

    crm_list = ctx.get("gz_crm_candidates") or []
    crm0 = crm_list[0] if crm_list else {}
    cust_id = crm0.get("id")
    cust_code = str(crm0.get("code") or "TEMP")
    cust_name = str(crm0.get("name") or req.get("customer_name") or task.get("customer_name") or "未绑定客户")
    cust_level = str(crm0.get("level") or crm0.get("grade") or "P3").upper()
    currency = str(req.get("currency") or crm0.get("currency") or "USD").upper()
    if currency not in ("USD", "EUR", "CNY"):
        currency = "USD"

    rules = (await gz_get_quote_rules(actor, customer_id=str(cust_id or ""))).get("data") or {}
    qnum_res = (await gz_reserve_quote_number(actor, cust_code, prefix="AT")).get("data") or {}
    quote_number = str(qnum_res.get("quote_number") or f"AT-TEMP-{task['id']}")

    lines_in = _cards_to_lines(task["id"], ctx, qty)
    calc = calculate_wf_quotation(lines_in, rules, {"currency": currency, "customer_level": cust_level, "pricing_mode": "level"})

    existing = list_task_quotations(task["id"])
    next_ver = (max(int(x.get("version") or 1) for x in existing) + 1) if existing else 1
    valid_until = (datetime.now(timezone.utc) + timedelta(days=15)).strftime("%Y-%m-%d")

    saved = create_quotation({
        "quote_number": quote_number,
        "version": next_ver,
        "task_id": task["id"],
        "customer_id": cust_id,
        "customer_code": cust_code,
        "customer_name": cust_name,
        "customer_level": calc["customer_level"],
        "currency": calc["currency"],
        "fx_rate": calc["fx_rate"],
        "fx_version": calc["fx_version"],
        "pricing_mode": calc["pricing_mode"],
        "multiplier": calc["multiplier"],
        "margin_target_pct": calc["margin_target_pct"],
        "min_margin_pct": calc["min_margin_pct"],
        "tax_rate_pct": calc["tax_rate_pct"],
        "valid_until": valid_until,
        "subtotal": calc["subtotal"],
        "grand_total": calc["grand_total"],
        "total_cost_quote": calc["total_cost_quote"],
        "avg_margin_pct": calc["avg_margin_pct"],
        "lines_json": calc["lines"],
        "rules_snapshot_json": rules,
        "status": "draft",
        "created_by": task.get("created_by") or "admin",
    })
    ctx["active_quote_id"] = saved["id"]
    ctx["quotation_summary"] = {
        "quote_id": saved["id"],
        "quote_uid": saved["quote_uid"],
        "quote_number": quote_number,
        "currency": calc["currency"],
        "grand_total": calc["grand_total"],
        "avg_margin_pct": calc["avg_margin_pct"],
        "line_count": len(calc["lines"]),
    }
    ms = int((time.monotonic() - t0) * 1000)
    return {
        "output": ctx["quotation_summary"],
        "model_res": {"provider": "gz-bridge", "model": "quote-calc-v1", "latency_ms": ms, "tokens_in": 0, "tokens_out": 0, "thoughts_tokens": 0, "cost_usd": 0.0},
    }


async def run_validation(task: dict[str, Any], node: dict[str, Any], ctx: dict[str, Any], snap: dict[str, Any]) -> dict[str, Any]:
    qid = ctx.get("active_quote_id")
    quote = get_quotation(int(qid)) if qid else (list_task_quotations(task["id"])[:1] or [None])[0]
    if not quote:
        raise RuntimeError("未找到待校验的报价单记录")

    rules = quote.get("rules_snapshot_json") or {}
    val = validate_wf_quotation_deterministic(quote, rules)

    ag = snap.get("validation") or {}
    sys_p = ag.get("system_prompt") or "你是独立报价审计员。检查对外描述是否泄露供应商名称或内部成本，并核查参数与条款合理性，输出严格 JSON。"
    cust_lines = [{"temp_product_id": l.get("temp_product_id"), "desc": l.get("customer_description"), "qty": l.get("qty"), "unit_price": l.get("net_unit_price")} for l in (quote.get("lines_json") or [])]
    usr_p = (
        f"报价单号：{quote['quote_number']}，客户：{quote['customer_name']}，币种：{quote['currency']}\n"
        f"程序化检查阻断项：{json.dumps(val['blocking_issues'], ensure_ascii=False)}\n"
        f"对外展示行：{json.dumps(cust_lines, ensure_ascii=False)}\n"
        "注：TMP-开头的 temp_product_id 为授权对外临时产品编号（合法展示）；请仅在 desc 字段中实际出现供应商工厂名称、内部采购单价或内部利润文字时才将 leak_detected 设为 true。\n"
        '严格输出 JSON：{"leak_detected":false,"ai_warnings":[""],"summary":""}'
    )
    mr = await invoke_model("validation", sys_p, usr_p, task_id=task["id"], node_id=node["id"], complexity=ag.get("complexity") or "low", json_mode=True, snapshot=snap)
    ai_rev: dict[str, Any] = {"ok": mr.get("ok", False)}
    if mr.get("ok"):
        txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", str(mr.get("text") or "").strip(), flags=re.I).strip()
        try:
            ai_rev = json.loads(txt)
        except Exception:
            ai_rev = {"summary": txt[:240], "leak_detected": False, "ai_warnings": []}
    if ai_rev.get("leak_detected"):
        val["blocking_issues"].append("[AI防泄露检查] 对外描述中疑似包含供应商或内部成本信息")
        val["passed"] = False
        val["can_approve"] = False
    val["ai_review"] = ai_rev

    actor = resolve_bridge_actor(task.get("created_by") or "")
    img_map = await fetch_quote_images(actor, quote.get("lines_json") or [])
    profiles = rules.get("document_profiles") or {}
    pdf_path = render_wf_quote_pdf(quote, profiles, img_map)
    xls_path = render_wf_quote_excel(quote, profiles, img_map)
    save_quote_files(quote["id"], pdf_path, xls_path)
    update_quotation(quote["id"], {"validation_json": val, "status": "pending_review" if val["passed"] else "draft"})

    return {
        "output": {
            "quote_id": quote["id"],
            "quote_number": quote["quote_number"],
            "passed": val["passed"],
            "blocking_issues": val["blocking_issues"],
            "warnings": val["warnings"],
            "pdf_ready": True,
            "excel_ready": True,
            "ai_summary": ai_rev.get("summary") or "",
        },
        "model_res": mr if mr.get("ok") else {"provider": "system", "model": "validation-det", "latency_ms": 5, "tokens_in": 0, "tokens_out": 0, "thoughts_tokens": 0, "cost_usd": 0.0},
    }


async def run_sync(task: dict[str, Any], _node: dict[str, Any], ctx: dict[str, Any], _snap: dict[str, Any]) -> dict[str, Any]:
    """Dispatch idempotent approved quote writeback to Guangzhou ERP and record ACK state."""
    t0 = time.monotonic()
    qid = ctx.get("active_quote_id")
    quote = get_quotation(int(qid)) if qid else (list_task_quotations(task["id"])[:1] or [None])[0]
    if not quote:
        raise RuntimeError("未找到待回传广州的报价单")
    if quote["status"] != "approved":
        raise RuntimeError(f"报价单 {quote['quote_number']} 状态为 {quote['status']}，必须先审核批准才能回传广州")
    actor = resolve_bridge_actor(task.get("created_by") or "")
    ob = enqueue_quote_outbox(quote, task.get("created_by") or "system")
    res = await dispatch_outbox_item(ob["id"], actor, audit_actor=task.get("created_by") or "system")
    ms = int((time.monotonic() - t0) * 1000)
    if not res.get("ok"):
        raise RuntimeError(res.get("error") or "回传广州失败，已留在 Outbox 待重试")
    ctx["gz_quote_sync"] = {"gz_quote_id": res.get("gz_quote_id"), "gz_quote_number": res.get("gz_quote_number"), "status": "acked"}
    return {
        "output": ctx["gz_quote_sync"],
        "model_res": {"provider": "gz-bridge", "model": "quote-sync-v1", "latency_ms": ms, "tokens_in": 0, "tokens_out": 0, "thoughts_tokens": 0, "cost_usd": 0.0},
    }


QUOTE_HANDLERS = {
    "quotation": run_quotation,
    "validation": run_validation,
    "sync": run_sync,
}
