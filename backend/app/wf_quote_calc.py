"""Deterministic quotation pricing engine & 12-point Validation Agent audit (no LLM math)."""
from __future__ import annotations

import math
from typing import Any

DEFAULT_TIERS = [
    {"from": 1, "discountPct": 0},
    {"from": 30, "discountPct": 5},
    {"from": 50, "discountPct": 10},
    {"from": 100, "discountPct": 15},
    {"from": 300, "discountPct": 20},
    {"from": 500, "discountPct": 25},
    {"from": 1000, "discountPct": 30},
]
DEFAULT_LEVELS = {"P0": 1.5, "P1": 1.6, "P2": 1.7, "P3": 1.8, "P4": 2.0, "P5": 2.0}


def ceil_step(val: float, step: float) -> float:
    return round(val, 2) if step <= 0 else round(math.ceil((val - 1e-9) / step) * step, 2)


def tier_discount_pct(qty: int, tiers: list[dict[str, Any]] | None) -> float:
    disc = 0.0
    for t in sorted(tiers or DEFAULT_TIERS, key=lambda x: int(x.get("from") or 0)):
        if qty >= int(t.get("from") or 0):
            disc = float(t.get("discountPct") or 0)
    return max(0.0, min(90.0, disc))


def _fx_for(currency: str, fx_obj: dict[str, Any]) -> float:
    c = currency.upper()
    if c == "CNY":
        return 1.0
    if c == "EUR":
        return max(0.01, float(fx_obj.get("eur_rate") or 7.8))
    return max(0.01, float(fx_obj.get("usd_rate") or 6.5))


def build_customer_desc(line: dict[str, Any]) -> str:
    if (line.get("customer_description") or "").strip():
        return str(line["customer_description"]).strip()
    sp = line.get("specs") if isinstance(line.get("specs"), dict) else {}
    bits = [
        str(line.get("product_name") or "").strip(),
        f"Model: {line['supplier_model']}" if line.get("supplier_model") else "",
        f"Cutout: {sp['cutout_mm']}mm" if sp.get("cutout_mm") is not None else "",
        f"Dim: {sp['dimensions_mm']}" if sp.get("dimensions_mm") else "",
        f"Power: {sp['power_w']}W" if sp.get("power_w") is not None else "",
        f"CCT: {sp['cct']}" if sp.get("cct") else "",
        f"Beam: {sp['beam_angle']}" if sp.get("beam_angle") else "",
        str(sp.get("anti_glare") or "").strip(),
        str(sp.get("material") or "").strip(),
    ]
    return " | ".join(b for b in bits if b)[:260]


def _matching_commission_rules(rules: dict[str, Any], ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """Filter Guangzhou commission rules strictly to the quote's target customer."""
    cid = ctx.get("customer_id")
    ccode = str(ctx.get("customer_code") or "").strip().upper()
    cname = str(ctx.get("customer_name") or "").strip().upper()
    if cid is None and not ccode and not cname:
        return []
    matched: list[dict[str, Any]] = []
    for cr in rules.get("commission_rules") or []:
        if not isinstance(cr, dict):
            continue
        cr_cid = cr.get("customer_id")
        tgt = str(cr.get("target_name") or "").strip().upper()
        rname = str(cr.get("rule_name") or "").strip().upper()
        if (
            (cid is not None and cr_cid is not None and str(cr_cid) == str(cid))
            or (ccode and (tgt == ccode or rname.startswith(ccode)))
            or (cname and (tgt == cname or rname == cname))
        ):
            matched.append(cr)
    return matched


def calculate_wf_quotation(lines_in: list[dict[str, Any]], rules: dict[str, Any], opts: dict[str, Any]) -> dict[str, Any]:
    """Compute exact deterministic unit prices, markup vs margin separation, commissions, and totals."""
    fx_obj = rules.get("exchange_rates") or {}
    tpl = next((t for t in (rules.get("price_templates") or []) if "空壳" not in str(t.get("name") or "")), None) or ((rules.get("price_templates") or [])[:1] or [{}])[0]
    levels = tpl.get("levels") or DEFAULT_LEVELS
    tiers = tpl.get("tiers") or DEFAULT_TIERS
    step = float(tpl.get("rounding") or 0.05)
    min_margin = float(tpl.get("minMarginPct") or 30.0)

    cur = str(opts.get("currency") or "USD").upper()
    if cur not in ("USD", "EUR", "CNY"):
        cur = "USD"
    rate = _fx_for(cur, fx_obj)
    fx_ver = int(fx_obj.get("version") or 1)
    level = str(opts.get("customer_level") or "P3").upper()
    lvl_mult = levels.get(level)
    default_mult = float(lvl_mult if lvl_mult is not None else levels.get("P3") or 1.8)
    mult = max(1.0, float(opts.get("multiplier") or default_mult))
    mode = str(opts.get("pricing_mode") or "level")
    if mode not in ("level", "margin", "manual"):
        mode = "level"
    margin_target = max(5.0, min(85.0, float(opts.get("margin_target_pct") or 35.0)))
    tax_rate = max(0.0, min(50.0, float(opts.get("tax_rate_pct") or 0.0)))

    comm_rules = _matching_commission_rules(rules, opts)
    calc_lines: list[dict[str, Any]] = []
    subtotal = 0.0
    total_cost_quote = 0.0

    for idx, src in enumerate(lines_in, start=1):
        qty = max(1, int(src.get("qty") or 100))
        src_cur = str(src.get("price_currency") or "CNY").upper()
        raw_p = src.get("purchase_price")
        raw_cost = float(raw_p) if raw_p is not None and str(raw_p) != "" else None
        has_price = raw_cost is not None and raw_cost > 0

        if has_price:
            src_rate = _fx_for(src_cur, fx_obj)
            cost_cny = raw_cost * src_rate * (1.0 + tax_rate / 100.0)
            unit_cost = round(cost_cny / rate, 4)
        else:
            cost_cny = 0.0
            unit_cost = 0.0

        disc = float(src["discount_pct"]) if src.get("discount_pct") is not None else tier_discount_pct(qty, tiers)
        disc = max(0.0, min(90.0, disc))

        man_up = src.get("manual_unit_price")
        if (mode == "manual" or (man_up is not None and str(man_up) != "")) and float(man_up or 0) > 0:
            list_up = round(float(man_up), 2)
            net_up = ceil_step(list_up * (1.0 - disc / 100.0), step) if disc > 0 else list_up
        elif has_price and mode == "margin":
            list_up = ceil_step(unit_cost / (1.0 - margin_target / 100.0), step)
            net_up = ceil_step(list_up * (1.0 - disc / 100.0), step)
        elif has_price:
            list_up = ceil_step(unit_cost * mult, step)
            net_up = ceil_step(list_up * (1.0 - disc / 100.0), step)
        else:
            list_up = 0.0
            net_up = 0.0

        comm_unit = 0.0
        for cr in comm_rules:
            c_mode = str(cr.get("commission_mode") or "")
            c_val = float(cr.get("commission_value") or 0)
            if c_mode == "percent" and net_up > 0:
                comm_unit += net_up * (c_val / 100.0)
            elif c_mode == "fixed_unit" and c_val > 0:
                comm_unit += c_val * _fx_for(str(cr.get("currency") or "CNY"), fx_obj) / rate
        comm_unit = round(comm_unit, 4)

        line_total = round(net_up * qty, 2)
        line_cost = round(unit_cost * qty, 2)
        markup_ratio = round(net_up / unit_cost, 3) if unit_cost > 0 else 0.0
        gross_margin = round(((net_up - unit_cost) / net_up) * 100.0, 2) if net_up > 0 else 0.0
        net_margin = round(((net_up - unit_cost - comm_unit) / net_up) * 100.0, 2) if net_up > 0 else 0.0

        subtotal = round(subtotal + line_total, 2)
        total_cost_quote = round(total_cost_quote + line_cost, 2)
        calc_lines.append({
            "line_no": idx,
            "candidate_id": src.get("candidate_id"),
            "temp_product_id": src.get("temp_product_id") or f"TMP-LINE-{idx}",
            "supplier_code": src.get("supplier_code") or "",
            "supplier_name": src.get("supplier_name") or "",
            "supplier_model": src.get("supplier_model") or "",
            "product_name": src.get("product_name") or "",
            "customer_description": build_customer_desc(src),
            "specs": src.get("specs") or {},
            "images": src.get("images") or [],
            "source_doc_id": src.get("source_doc_id") or "",
            "source_version_id": src.get("source_version_id") or "",
            "source_title": src.get("source_title") or "",
            "source_location": src.get("source_location") or "",
            "qty": qty,
            "moq": src.get("moq"),
            "purchase_price": raw_cost,
            "price_currency": src_cur,
            "price_valid_until": src.get("price_valid_until") or "",
            "price_valid_status": src.get("price_valid_status") or ("unverified" if has_price else "missing"),
            "tax_note": src.get("tax_note") or "",
            "unit_cost_cny": round(cost_cny, 4),
            "unit_cost_quote": unit_cost,
            "discount_pct": disc,
            "markup_ratio": markup_ratio,
            "list_unit_price": list_up,
            "net_unit_price": net_up,
            "manual_unit_price": float(man_up) if man_up else None,
            "commission_unit": comm_unit,
            "line_total": line_total,
            "gross_margin_pct": gross_margin,
            "net_margin_pct": net_margin,
        })

    pkg = round(max(0.0, float(opts.get("packaging_fee") or 0.0)), 2)
    frt = round(max(0.0, float(opts.get("freight_fee") or 0.0)), 2)
    oth = round(max(0.0, float(opts.get("other_fee") or 0.0)), 2)
    grand = round(subtotal + pkg + frt + oth, 2)
    avg_margin = round(((subtotal - total_cost_quote) / subtotal) * 100.0, 2) if subtotal > 0 else 0.0

    return {
        "currency": cur, "fx_rate": rate, "fx_version": fx_ver,
        "customer_level": level, "pricing_mode": mode, "multiplier": mult,
        "margin_target_pct": margin_target, "min_margin_pct": min_margin, "tax_rate_pct": tax_rate,
        "packaging_fee": pkg, "freight_fee": frt, "other_fee": oth,
        "subtotal": subtotal, "grand_total": grand, "total_cost_quote": total_cost_quote,
        "avg_margin_pct": avg_margin, "lines": calc_lines,
    }


def validate_wf_quotation_deterministic(q: dict[str, Any], rules: dict[str, Any]) -> dict[str, Any]:
    """Run all 12 deterministic validation rules per Stage 10 spec."""
    checks: list[dict[str, Any]] = []
    blockers: list[str] = []
    warnings: list[str] = []
    lines = q.get("lines_json") or q.get("lines") or []
    min_margin = float(q.get("min_margin_pct") or 30.0)
    actor_pol = (rules or {}).get("actor_quote_policy") or {}
    max_disc = float(actor_pol["max_discount_pct"]) if actor_pol.get("max_discount_pct") is not None else None

    def rec(key: str, label: str, status: str, msg: str) -> None:
        checks.append({"key": key, "label": label, "status": status, "message": msg})
        if status == "fail":
            blockers.append(f"[{label}] {msg}")
        elif status == "warn":
            warnings.append(f"[{label}] {msg}")

    rec("customer", "客户信息核验", "pass" if q.get("customer_name") else "fail",
        f"{q.get('customer_code') or '无编码'} {q.get('customer_name') or '缺失客户名称'}")
    rec("model_config", "型号与配置", "pass" if lines and all(l.get("temp_product_id") and l.get("customer_description") for l in lines) else "fail",
        f"共 {len(lines)} 行有效临时产品明细" if lines else "无报价明细行")

    no_img = [l["temp_product_id"] for l in lines if not (l.get("images") or [])]
    rec("images", "产品图片对应", "warn" if no_img else "pass", f"以下行缺少产品图: {', '.join(no_img)}" if no_img else "全部产品均有对应图片")

    unpriced = [l["temp_product_id"] for l in lines if l.get("purchase_price") is None or float(l.get("purchase_price") or 0) <= 0]
    expired = [l["temp_product_id"] for l in lines if l.get("price_valid_status") == "expired"]
    unver = [l["temp_product_id"] for l in lines if l.get("price_valid_status") == "unverified"]
    if unpriced or expired:
        rec("purchase_price", "采购成本与有效期", "fail", f"缺失有效采购价: {unpriced or '无'}; 已过期: {expired or '无'}")
    elif unver:
        rec("purchase_price", "采购成本与有效期", "warn", f"原文档未标截止日期（请复核）: {', '.join(unver)}")
    else:
        rec("purchase_price", "采购成本与有效期", "pass", "采购成本与有效期已核验")

    low_moq = [f"{l['temp_product_id']}(qty {l['qty']}<MOQ {l['moq']})" for l in lines if l.get("moq") and int(l["qty"]) < int(l["moq"])]
    rec("qty_moq", "数量与MOQ校验", "warn" if low_moq else ("pass" if all(int(l.get("qty") or 0) > 0 for l in lines) else "fail"),
        f"低于MOQ: {', '.join(low_moq)}" if low_moq else "数量及MOQ正常")

    fx_ok = float(q.get("fx_rate") or 0) > 0 and q.get("currency") in ("USD", "EUR", "CNY")
    rec("currency_fx", "币种与汇率校验", "pass" if fx_ok else "fail", f"{q.get('currency')} @ {q.get('fx_rate')} (v{q.get('fx_version', 1)})")

    low_m = [f"{l['temp_product_id']}({l['net_margin_pct']}%)" for l in lines if l.get("purchase_price") and float(l.get("net_margin_pct") or 0) < min_margin]
    rec("margin_floor", "最低毛利率红线", "fail" if low_m else "pass",
        f"净毛利率低于最低要求 {min_margin}%: {', '.join(low_m)}" if low_m else f"全部产品净毛利率 >= {min_margin}%")

    over_d = [f"{l['temp_product_id']}({l['discount_pct']}%)" for l in lines if max_disc is not None and float(l.get("discount_pct") or 0) > max_disc]
    rec("discount_limit", "客户/角色折扣权限", "fail" if over_d else "pass",
        f"折扣超出授权上限 {max_disc}%: {', '.join(over_d)}" if over_d else "折扣符合当前授权规则")

    has_comm = bool(_matching_commission_rules(rules or {}, q))
    comm_sum = sum(float(l.get("commission_unit") or 0) for l in lines)
    rec("commission", "佣金规则校验", "warn" if has_comm and comm_sum == 0 else "pass",
        "已计入活跃佣金规则" if comm_sum > 0 else ("存在佣金规则但净单价为0" if has_comm else "该客户无额外佣金"))

    calc_sub = round(sum(round(float(l.get("net_unit_price") or 0) * int(l.get("qty") or 0), 2) for l in lines), 2)
    calc_grand = round(calc_sub + float(q.get("packaging_fee") or 0) + float(q.get("freight_fee") or 0) + float(q.get("other_fee") or 0), 2)
    math_ok = abs(calc_sub - float(q.get("subtotal") or 0)) <= 0.05 and abs(calc_grand - float(q.get("grand_total") or 0)) <= 0.05
    rec("math", "单价/小计/总价一致性", "pass" if math_ok else "fail", f"小计 {calc_sub}，总计 {calc_grand}")

    req_ok = bool(q.get("quote_number") and q.get("payment_terms") and q.get("delivery_terms") and q.get("valid_until") and lines)
    rec("required_fields", "报价单必填项", "pass" if req_ok else "fail", "正式编号与商务条款完整" if req_ok else "缺少报价编号或商务条款")

    leaked = [l.get("temp_product_id") for l in lines if (l.get("supplier_name") and len(str(l["supplier_name"]).strip()) >= 2 and str(l["supplier_name"]).strip().lower() in str(l.get("customer_description") or "").lower())]
    rec("privacy_leak", "对外隐私隔离校验", "fail" if leaked else "pass", f"客户描述包含内部供应商名称: {', '.join(leaked)}" if leaked else "对外描述未泄露供应商或采购成本")

    return {
        "passed": len(blockers) == 0,
        "can_approve": len(blockers) == 0,
        "blocking_issues": blockers,
        "warnings": warnings,
        "checks": checks,
        "ai_review": q.get("validation_json", {}).get("ai_review") if isinstance(q.get("validation_json"), dict) else {},
    }
