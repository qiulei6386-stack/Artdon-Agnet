"""Stage Quick-Quote engine: multi-screenshot + chip/driver instruction -> Yifei costing -> GZ review -> PDF/Excel + Email."""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import json
import re
import uuid
from typing import Any

from .db import pool
from .gz_bridge_client import gz_reserve_quote_number, is_bridge_configured, resolve_bridge_actor
from .model_router import invoke_model
from .orch_engine import create_task
from .wf_email_agent import draft_quote_email
from .wf_email_store import list_email_tasks
from .wf_quick_quote_helpers import (
    QUICK_IMG_DIR,
    crop_row_thumbnail,
    load_rules_and_customer,
    match_chip_and_driver,
    recalc_line_costs,
)
from .wf_quote_calc import calculate_wf_quotation, validate_wf_quotation_deterministic
from .wf_quote_store import create_quotation, get_quotation, log_quote_audit, update_quotation
from .wf_quote_sync import approve_and_sync_quote, dispatch_outbox_item, enqueue_quote_outbox, verify_gz_quote_record


async def parse_quick_quote_screenshots(
    files_data: list[tuple[str, str, bytes]], instruction: str, actor: str, *,
    customer_id: int | None = None, customer_code: str = "", customer_name: str = "",
    currency: str = "", customer_level: str = "", qty: int | None = None,
    pricing_mode: str = "level", multiplier: float | None = None,
) -> dict[str, Any]:
    if not files_data:
        raise ValueError("请至少上传或粘贴 1 张产品截图")
    imgs_b64 = [{"mime": m, "b64": base64.b64encode(raw).decode("ascii")} for _, m, raw in files_data[:8]]
    sys_p = (
        "你是商业照明产品与成本解析工程师。请识别所有截图中的全部产品行及附带配置文字，输出严格 JSON 对象。"
        "bbox 坐标使用 [ymin, xmin, ymax, xmax]（0-1000 归一化整数）精准框出每行左侧灯具产品外观缩略图。"
    )
    usr_p = (
        f"共 {len(imgs_b64)} 张截图（image_index 0..{len(imgs_b64)-1}）。操作员附带配置文字：\n{instruction or '无'}\n"
        '请输出严格 JSON：\n'
        '{"customer_name":"","currency":"USD","default_qty":100,"global_led_query":"","global_driver_query":"","global_cct":"","global_dimming":"",'
        '"ai_summary":"一句话概括提取的产品、套件价格及芯片/驱动配置",'
        '"items":[{"image_index":0,"photo_bbox":[ymin,xmin,ymax,xmax],"supplier_name":"","supplier_model":"","product_name":"",'
        '"reflector_options":"","power_w":12,"beam_angle":"","finish_color":"","dimensions_mm":"","cutout_mm":null,"cob_compat":"",'
        '"kit_cost_rmb":23,"status_note":"","led_query":"","driver_query":"","cct":"","qty":null,"notes":""}]}\n'
        '注：除非操作员单独指定了某行的品牌型号，否则行级 led_query/driver_query 必须留空 ""，严禁把表格中的 cob_compat 数字代号（如 1304/020/1507）填进 led_query。'
    )
    mr = await invoke_model(
        "requirement", sys_p, usr_p, complexity="high", modality="vision",
        json_mode=True, max_tokens=4096, timeout_s=75, images=imgs_b64,
    )
    if not mr.get("ok"):
        raise RuntimeError(mr.get("error") or "视觉模型解析失败")
    raw_txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", str(mr["text"]).strip(), flags=re.I)
    parsed = json.loads(raw_txt)
    items = parsed.get("items") or []
    if not items:
        raise ValueError("未能从截图中识别出产品明细，请补充更清晰截图或说明")

    cust, rules, b_actor = await load_rules_and_customer(
        actor, customer_id=customer_id, customer_code=customer_code, customer_name=customer_name,
        parsed_cust=str(parsed.get("customer_name") or ""),
    )
    g_led = str(parsed.get("global_led_query") or "").strip()
    g_drv = str(parsed.get("global_driver_query") or "").strip()
    g_cct = str(parsed.get("global_cct") or "3000K").strip()
    g_dim = str(parsed.get("global_dimming") or "").strip()
    def_qty = int(qty or parsed.get("default_qty") or 100)

    src_lines: list[dict[str, Any]] = []
    batch_tag = uuid.uuid4().hex[:8]
    for i, it in enumerate(items, start=1):
        im_idx = max(0, min(len(files_data) - 1, int(it.get("image_index") or 0)))
        crop = crop_row_thumbnail(files_data[im_idx][2], it.get("photo_bbox"), f"qq_{batch_tag}_{i}")
        pw = float(it["power_w"]) if it.get("power_w") is not None else None
        row_led = str(it.get("led_query") or "").strip()
        use_led = g_led if (g_led and (not row_led or re.fullmatch(r"[\d/\s.-]+", row_led))) else (row_led or g_led)
        matched = match_chip_and_driver(
            pw, str(it.get("cob_compat") or ""),
            use_led, str(it.get("driver_query") or g_drv),
            str(it.get("cct") or g_cct), g_dim,
        )
        kit = round(max(0.0, float(it.get("kit_cost_rmb") or 0)), 2)
        total_rmb = round(kit + matched["chip_rmb"] + matched["driver_rmb"], 2)
        sup_name = str(it.get("supplier_name") or "")
        sup_model = str(it.get("supplier_model") or f"QQ-ITEM-{i}")
        pname = str(it.get("product_name") or f"{sup_name} {sup_model}".strip() or f"Item {i}")
        src_lines.append({
            "line_no": i,
            "temp_product_id": f"QQ-{batch_tag.upper()}-{i}",
            "supplier_name": sup_name,
            "supplier_model": sup_model,
            "product_name": pname,
            "qty": int(it.get("qty") or def_qty),
            "purchase_price": total_rmb if total_rmb > 0 else None,
            "price_currency": "CNY",
            "price_valid_status": "valid" if total_rmb > 0 else "missing",
            "images": [crop] if crop else [],
            "specs": {
                "power_w": pw,
                "cct": str(it.get("cct") or g_cct),
                "beam_angle": str(it.get("beam_angle") or ""),
                "finish_color": str(it.get("finish_color") or ""),
                "dimensions_mm": str(it.get("dimensions_mm") or ""),
                "cutout_mm": it.get("cutout_mm"),
                "reflector_options": str(it.get("reflector_options") or ""),
                "cob_compat": str(it.get("cob_compat") or ""),
                "status_note": str(it.get("status_note") or ""),
                "chip": matched["chip_name"],
                "driver": matched["driver_name"],
            },
            "cost_breakdown": {"kit_rmb": kit, "misc_rmb": 0.0, **matched},
            "notes": str(it.get("notes") or ""),
        })

    q_cur = (currency or parsed.get("currency") or cust.get("currency") or "USD").upper()
    q_lvl = (customer_level or cust.get("level") or "P3").upper()
    opts = {
        "currency": q_cur, "customer_level": q_lvl, "pricing_mode": pricing_mode, "multiplier": multiplier,
        "customer_id": cust.get("id"), "customer_code": cust["code"], "customer_name": cust["name"],
    }
    calc = calculate_wf_quotation(src_lines, rules, opts)
    merged_lines = [{**cl, "cost_breakdown": src_lines[idx]["cost_breakdown"], "notes": src_lines[idx]["notes"]} for idx, cl in enumerate(calc["lines"])]

    qnum = ""
    if is_bridge_configured():
        try:
            rnum = (await gz_reserve_quote_number(b_actor, cust["code"] or "TEMP", prefix="AT")).get("data") or {}
            qnum = str(rnum.get("quote_number") or "")
        except Exception:
            pass
    if not qnum:
        qnum = f"AT-QQ-{batch_tag.upper()}"

    task = create_task(
        f"[快速报价] {cust['name'] or qnum} ({len(merged_lines)}款)",
        instruction or parsed.get("ai_summary") or f"快速报价截屏识别 ({len(merged_lines)}款)",
        flow_key="quick_quote_flow", customer_name=cust["name"] or cust["code"], actor=actor, start=False,
    )
    rules_snap = {**rules, "quick_quote_meta": {"instruction": instruction, "ai_summary": parsed.get("ai_summary") or "", "image_count": len(files_data)}}
    valid_until = (datetime.now(timezone.utc) + timedelta(days=30)).strftime("%Y-%m-%d")
    q_draft = {
        "quote_number": qnum, "version": 1, "task_id": task["id"],
        "customer_id": cust.get("id"), "customer_code": cust["code"], "customer_name": cust["name"],
        "customer_level": calc["customer_level"], "currency": calc["currency"], "fx_rate": calc["fx_rate"],
        "fx_version": calc["fx_version"], "pricing_mode": calc["pricing_mode"], "multiplier": calc["multiplier"],
        "margin_target_pct": calc["margin_target_pct"], "min_margin_pct": calc["min_margin_pct"],
        "tax_rate_pct": calc["tax_rate_pct"], "subtotal": calc["subtotal"], "grand_total": calc["grand_total"],
        "total_cost_quote": calc["total_cost_quote"], "avg_margin_pct": calc["avg_margin_pct"],
        "payment_terms": "30% Deposit, 70% Balance before shipment",
        "delivery_terms": "25-35 Days After Confirmed",
        "trade_terms": "EXWORK",
        "valid_until": valid_until,
        "lines_json": merged_lines, "rules_snapshot_json": rules_snap, "status": "draft", "created_by": actor,
    }
    q_draft["validation_json"] = validate_wf_quotation_deterministic(q_draft, rules_snap)
    saved = create_quotation(q_draft)
    log_quote_audit(saved["id"], task["id"], 1, "edited", actor, f"快速报价视觉解析生成（{len(merged_lines)}款）")
    return {"ok": True, "quote": saved, "task_id": task["id"], "ai_summary": parsed.get("ai_summary") or "", "model": f"{mr['provider']}/{mr['model']}"}


def update_quick_quote(quote_id: int, patch: dict[str, Any], actor: str) -> dict[str, Any]:
    q = get_quotation(quote_id)
    if not q:
        raise ValueError("快速报价单不存在")
    if q["status"] == "approved":
        raise ValueError("已批准的不可变报价快照不可直接修改，请创建新版本")
    raw_lines = patch["lines"] if isinstance(patch.get("lines"), list) else (q.get("lines_json") or [])
    prepped = recalc_line_costs(raw_lines)
    rules = q.get("rules_snapshot_json") or {}
    opts = {k: patch.get(k, q.get(k)) for k in ("currency", "customer_level", "pricing_mode", "multiplier", "margin_target_pct", "tax_rate_pct", "packaging_fee", "freight_fee", "other_fee", "customer_id", "customer_code", "customer_name")}
    calc = calculate_wf_quotation(prepped, rules, opts)
    merged_lines = [{**cl, "cost_breakdown": prepped[idx].get("cost_breakdown") or {}, "notes": prepped[idx].get("notes") or ""} for idx, cl in enumerate(calc["lines"])]
    upd_fields: dict[str, Any] = {
        **{k: calc[k] for k in ("currency", "fx_rate", "fx_version", "customer_level", "pricing_mode", "multiplier", "margin_target_pct", "min_margin_pct", "tax_rate_pct", "packaging_fee", "freight_fee", "other_fee", "subtotal", "grand_total", "total_cost_quote", "avg_margin_pct")},
        "lines_json": merged_lines,
    }
    for k in ("customer_id", "customer_code", "customer_name", "payment_terms", "delivery_terms", "trade_terms", "valid_until"):
        if k in patch and patch[k] is not None:
            upd_fields[k] = patch[k]
    if not (upd_fields.get("valid_until") or q.get("valid_until")):
        upd_fields["valid_until"] = (datetime.now(timezone.utc) + timedelta(days=30)).strftime("%Y-%m-%d")
    merged_q = {**q, **upd_fields}
    upd_fields["validation_json"] = validate_wf_quotation_deterministic(merged_q, rules)
    upd = update_quotation(quote_id, upd_fields) or merged_q
    log_quote_audit(quote_id, upd.get("task_id"), upd["version"], "edited", actor, "快速报价人工调整配置/单价重算")
    return upd


async def submit_quick_quote_to_gz(quote_id: int, actor: str, note: str = "") -> dict[str, Any]:
    q = get_quotation(quote_id)
    if not q:
        raise ValueError("快速报价单不存在")
    val = validate_wf_quotation_deterministic(q, q.get("rules_snapshot_json") or {})
    if not val["passed"]:
        raise ValueError("校验阻断：" + "；".join(val["blocking_issues"]))
    q_sub = update_quotation(quote_id, {"status": "pending_review", "validation_json": val}) or q
    log_quote_audit(quote_id, q_sub.get("task_id"), q_sub["version"], "submitted", actor, note or "快速报价确认并送广州审核")
    ob = enqueue_quote_outbox(q_sub, actor, target_action="submit")
    b_actor = resolve_bridge_actor(actor)
    sres = await dispatch_outbox_item(ob["id"], b_actor, audit_actor=actor)
    return {"ok": bool(sres.get("ok")), "quote": get_quotation(quote_id) or q_sub, "sync_result": sres}


async def finalize_quick_quote_after_review(
    quote_id: int, actor: str, *, email_language: str = "en", to_email: str = "",
    cc_emails: str = "", account_id: str = "legacy-1", email_brief: str = "", force_confirm: bool = False,
) -> dict[str, Any]:
    b_actor = resolve_bridge_actor(actor)
    gz_st = await verify_gz_quote_record(quote_id, b_actor)
    if not force_confirm and gz_st.get("gz_status") != "approved":
        raise ValueError(f"广州审核状态为 {gz_st.get('gz_status') or '未回传'}，请先在广州审核通过（或勾选确认已审核）后再生成正式 PDF/Excel 与写信")
    appr = await approve_and_sync_quote(quote_id, actor, b_actor, note="广州审核通过，锁定版本并生成正式 PDF/Excel")
    em, _ = await draft_quote_email(
        quote_id, actor, language=email_language, to_email=to_email, cc_emails=cc_emails,
        account_id=account_id, custom_note=email_brief, task_id=appr["quote"].get("task_id"),
    )
    return {"ok": True, "quote": appr["quote"], "email": em, "gz_status": gz_st}


async def regenerate_quick_quote_email(
    quote_id: int, actor: str, *, language: str = "en", to_email: str = "",
    cc_emails: str = "", account_id: str = "legacy-1", email_brief: str = "",
) -> dict[str, Any]:
    q = get_quotation(quote_id)
    if not q or q["status"] != "approved":
        raise ValueError("请先完成报价审核并生成 PDF/Excel，再重新生成客户邮件")
    em, mr = await draft_quote_email(
        quote_id, actor, language=language, to_email=to_email, cc_emails=cc_emails,
        account_id=account_id, custom_note=email_brief, task_id=q.get("task_id"),
    )
    return {"ok": True, "email": em, "model": f"{mr.get('provider')}/{mr.get('model')}"}


def list_quick_quotes(limit: int = 30) -> list[dict[str, Any]]:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT q.id, q.quote_uid, q.quote_number, q.version, q.task_id, q.customer_code, q.customer_name,
                      q.customer_level, q.currency, q.grand_total, q.avg_margin_pct, q.status,
                      q.gz_quote_id, q.gz_quote_number, q.gz_sync_status, q.pdf_path, q.excel_path, q.created_at
               FROM wf_quotations q
               WHERE (q.rules_snapshot_json ? 'quick_quote_meta') OR q.quote_number LIKE 'AT-QQ-%'
               ORDER BY q.id DESC LIMIT %s""",
            (max(1, min(100, int(limit))),),
        )
        rows = [dict(r) for r in cur.fetchall()]
    for r in rows:
        r["grand_total"] = float(r["grand_total"] or 0)
        r["avg_margin_pct"] = float(r["avg_margin_pct"] or 0)
        r["emails"] = list_email_tasks(quote_id=r["id"], limit=5)
    return rows
