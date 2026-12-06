"""Deterministic Guangzhou ERP BOM + Yifei component quotation calculator and command parser."""
import json
import math
import re
from typing import Any
from .gz_quote_store import (
    DEFAULT_POLICY, find_bom, get_component, get_policy_and_fx, recommend_driver, search_components,
)
from .llm_service import run_task

LED_KW = re.compile(r"芯片|光源|cob|led|cxa|bxre|clu\d|slm|cree|科锐|普瑞|飞利浦.*芯片|西铁城|欧司朗|bridgelux", re.I)
DRV_KW = re.compile(r"驱动|电源|driver|tridonic|锐高|伊戈尔|莱福德|飞利浦.*驱动|晟瑞|英飞特|欧切斯", re.I)
OPT_KW = re.compile(r"透镜|反光杯|lens|reflector|恒坤|herculux|光学组件", re.I)
MODEL_RE = re.compile(r"\b([A-Z0-9]{1,3}\.\d{4,6})\b", re.I)
PCT_LEVEL = {"P0": 1.5, "P1": 1.6, "P2": 1.7, "P3": 1.8, "P4": 2.0}


def detect_core_slots(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Identify replaceable LED, driver, and optic lines inside a synced Guangzhou BOM."""
    out: dict[str, list[dict[str, Any]]] = {"led": [], "driver": [], "optic": []}
    for r in rows or []:
        txt = f"{r.get('code', '')} {r.get('name', '')} {r.get('spec', '')} {r.get('category', '')}"
        if "支架" in str(r.get("name") or "") and not OPT_KW.search(str(r.get("name") or "")):
            continue
        if LED_KW.search(txt) and not DRV_KW.search(txt):
            out["led"].append(r)
        elif DRV_KW.search(txt):
            out["driver"].append(r)
        elif OPT_KW.search(txt) and "透镜支架" not in str(r.get("name") or ""):
            out["optic"].append(r)
    return out


def _tier_discount(qty: int, tiers: list[dict[str, Any]]) -> float:
    disc = 0.0
    for t in sorted(tiers or DEFAULT_POLICY["tiers"], key=lambda x: int(x.get("from", 0))):
        if qty >= int(t.get("from", 0)):
            disc = float(t.get("discountPct") or 0)
    return max(0.0, min(90.0, disc))


def _round_step(val: float, step: float) -> float:
    if step <= 0:
        return round(val, 2)
    return round(math.ceil((val - 1e-9) / step) * step, 2)


def calculate_gz_quote(
    bom: dict[str, Any],
    *,
    led: dict[str, Any] | None = None,
    driver: dict[str, Any] | None = None,
    optic: dict[str, Any] | None = None,
    exclude_driver: bool = False,
    qty: int = 100,
    currency: str = "USD",
    customer_level: str = "P3",
    pricing_mode: str = "level",
    multiplier: float | None = None,
    margin_pct: float | None = None,
    manual_price: float | None = None,
) -> dict[str, Any]:
    """Compute exact Guangzhou ERP unit cost, tier pricing, gross margin, and volume table."""
    cfg = get_policy_and_fx()
    pol = cfg["policy"]
    cur = currency.upper() if currency.upper() in ("USD", "EUR", "CNY") else "USD"
    rate = 1.0 if cur == "CNY" else (cfg["usd_rate"] if cur == "USD" else cfg["eur_rate"])

    rows = list(bom.get("rows_json") or [])
    base_cost_cny = float(bom.get("base_cost_cny") or 0.0)
    core = detect_core_slots(rows)

    replaced_cny = 0.0
    replaced_ids: set[str] = set()
    chosen_comps: list[dict[str, Any]] = []
    warnings: list[str] = []

    def apply_slot(slot: str, label: str, comp: dict[str, Any] | None, omit: bool = False) -> None:
        nonlocal replaced_cny
        if omit or comp:
            for r in core.get(slot, []):
                rid = str(r.get("id") or r.get("name"))
                if rid not in replaced_ids:
                    replaced_ids.add(rid)
                    replaced_cny += float(r.get("subtotal") or 0.0)
        if comp:
            cny = comp.get("unit_cost_cny")
            if cny is None or float(cny) <= 0:
                warnings.append(f"{label}「{comp['item_code']}」在易飞镜像中暂无核定单价，按待核价提示")
                cny_val = 0.0
            else:
                cny_val = float(cny)
            chosen_comps.append({
                "slot": slot, "label": label, "item_code": comp["item_code"],
                "item_name": comp["item_name"], "spec": comp.get("spec") or "",
                "unit_cost_cny": round(cny_val, 4), "has_price": cny is not None and float(cny) > 0,
            })

    apply_slot("led", "光源芯片", led, False)
    apply_slot("driver", "驱动电源", None if exclude_driver else driver, exclude_driver)
    apply_slot("optic", "光学透镜", optic, False)

    comp_cost_cny = sum(c["unit_cost_cny"] for c in chosen_comps)
    unit_cost_cny = round(max(0.0, base_cost_cny - replaced_cny + comp_cost_cny), 4)
    unit_cost = round(unit_cost_cny / rate, 4)

    levels = pol.get("levels") or PCT_LEVEL
    mult = float(multiplier if multiplier and multiplier > 0 else levels.get(customer_level, 1.8) or 1.8)
    step = float(pol.get("rounding") or 0.05)
    min_margin = float(pol.get("minMarginPct") or 30.0)
    tiers = pol.get("tiers") or DEFAULT_POLICY["tiers"]

    def price_for(q_val: int) -> dict[str, Any]:
        disc = _tier_discount(q_val, tiers)
        if pricing_mode == "manual" and manual_price is not None and manual_price >= 0:
            up = round(float(manual_price), 2)
            net_up = _round_step(up * (1.0 - disc / 100.0), step) if disc > 0 else up
        elif pricing_mode == "margin":
            m_ratio = max(0.05, min(0.90, float(margin_pct or 35.0) / 100.0))
            up = _round_step(unit_cost / (1.0 - m_ratio), step)
            net_up = _round_step(up * (1.0 - disc / 100.0), step)
        else:
            up = _round_step(unit_cost * mult, step)
            net_up = _round_step(up * (1.0 - disc / 100.0), step)
        tot = round(net_up * q_val, 2)
        gm = round(((net_up - unit_cost) / net_up) * 100.0, 1) if net_up > 0 else 0.0
        return {"qty": q_val, "discount_pct": disc, "list_unit_price": up, "net_unit_price": net_up, "net_total": tot, "gross_margin_pct": gm}

    cur_q = max(1, int(qty))
    cur_p = price_for(cur_q)
    if cur_p["gross_margin_pct"] < min_margin:
        warnings.append(f"当前折后毛利率 {cur_p['gross_margin_pct']}% 低于广州 ERP 警戒线 {min_margin}%（{customer_level} 等级）")
    if float(bom.get("labor_cny") or 0) == 0 and float(bom.get("packaging_cny") or 0) == 0:
        warnings.append("BOM 快照未单独单列人工费/额外包装费，已按纸箱/包材子件成本计入")

    tier_table = [price_for(int(t.get("from", 1))) for t in sorted(tiers, key=lambda x: int(x.get("from", 0)))]
    return {
        "currency": cur, "rate_cny": rate, "qty": cur_q,
        "customer_level": customer_level, "pricing_mode": pricing_mode, "multiplier": mult,
        "bom_base_cost_cny": round(base_cost_cny, 2),
        "replaced_cost_cny": round(replaced_cny, 2),
        "components_cost_cny": round(comp_cost_cny, 2),
        "unit_cost_cny": round(unit_cost_cny, 2),
        "unit_cost": round(unit_cost, 2),
        "discount_pct": cur_p["discount_pct"],
        "list_unit_price": cur_p["list_unit_price"],
        "net_unit_price": cur_p["net_unit_price"],
        "net_total": cur_p["net_total"],
        "gross_margin_pct": cur_p["gross_margin_pct"],
        "min_margin_pct": min_margin,
        "components": chosen_comps,
        "tier_table": tier_table,
        "warnings": warnings,
        "bom_rows_count": len(rows),
    }


def _extract_regex(text: str) -> dict[str, Any]:
    out: dict[str, Any] = {
        "customer": "", "model_query": "", "led_query": "", "cct": "", "driver_query": "",
        "dimming": "", "optic_query": "", "qty": 100, "currency": "USD", "level": "P3",
        "exclude_driver": bool(re.search(r"空壳|不含驱动|不配驱动|without driver", text, re.I)),
    }
    m_mod = MODEL_RE.search(text)
    if m_mod:
        out["model_query"] = m_mod.group(1).upper()
    m_cust = re.search(r"(?:给|为)\s*([A-Za-z][A-Za-z0-9 &.\-]{1,40})\s*(?:做|出|报|写|[，,])", text)
    if m_cust:
        out["customer"] = m_cust.group(1).strip()
    m_qty = re.search(r"(\d[\d,]*)\s*(?:套|个|只|台|件|pcs|sets?)", text, re.I)
    if m_qty:
        out["qty"] = max(1, int(m_qty.group(1).replace(",", "")))
    if re.search(r"人民币|RMB|CNY|[￥¥]", text, re.I):
        out["currency"] = "CNY"
    elif re.search(r"欧元|EUR|€", text, re.I):
        out["currency"] = "EUR"
    elif re.search(r"美元|美金|USD|\$", text, re.I):
        out["currency"] = "USD"
    m_lvl = re.search(r"\b(P[0-4])\b", text, re.I)
    if m_lvl:
        out["level"] = m_lvl.group(1).upper()
    m_cct = re.search(r"\b(2700|3000|3500|4000|5000|6000)\s*K?\b", text, re.I)
    if m_cct:
        out["cct"] = m_cct.group(1) + "K"
    if re.search(r"dali", text, re.I):
        out["dimming"] = "DALI"
    elif re.search(r"0[-–]10\s*v", text, re.I):
        out["dimming"] = "0-10V"
    led_tokens = re.findall(r"(cree|科锐|bridgelux|普瑞|citizen|西铁城|philips|飞利浦|osram|欧司朗|1820|1816|1306|1507|2590|v8e|v10a|v13c|clu\d+|cxa\d+|2700k|3000k|3500k|4000k|5000k)", text, re.I)
    if led_tokens:
        out["led_query"] = " ".join(dict.fromkeys(t for t in led_tokens))
    drv_tokens = re.findall(r"(tridonic|锐高|eaglerise|伊戈尔|philips|飞利浦驱动|lifud|莱福德|sunricher|晟瑞|euchips|欧切斯|inventronics|英飞特)", text, re.I)
    if drv_tokens:
        out["driver_query"] = " ".join(dict.fromkeys(drv_tokens + ([out["dimming"]] if out["dimming"] else [])))
    return out


async def parse_gz_command(text: str) -> dict[str, Any]:
    """Parse natural language quotation request using regex + optional LLM, then resolve live Guangzhou ERP records."""
    parsed = _extract_regex(text)
    parsed_by = "rules+gz_erp"
    llm_res = await run_task(
        "cmd",
        "你是照明报价参数提取器，只输出合法 JSON。",
        f"提取字段：customer, model_query(如52.08516), led_query(如CREE 1820), cct(如3000K), driver_query, dimming, qty(整数), currency(USD|CNY|EUR), exclude_driver(bool)。未提及填 null。\n句子：{text}",
    )
    if llm_res.get("used_llm"):
        m = re.search(r"\{[\s\S]*\}", llm_res["text"])
        if m:
            try:
                j = json.loads(m.group(0))
                for k in ("customer", "model_query", "led_query", "cct", "driver_query", "dimming"):
                    if j.get(k) and not parsed.get(k):
                        parsed[k] = str(j[k])[:60]
                if j.get("qty") and int(float(j["qty"])) > 0:
                    parsed["qty"] = int(float(j["qty"]))
                if j.get("currency") in ("USD", "EUR", "CNY"):
                    parsed["currency"] = j["currency"]
                parsed_by = f"llm:{llm_res.get('provider')}+gz_erp"
            except Exception:
                pass

    bom, bom_cands = find_bom(parsed["model_query"] or text[:40])
    led_cands = search_components("led", parsed["led_query"], limit=12) if parsed["led_query"] else []
    led = led_cands[0] if led_cands else None

    driver, drv_cands, driver_assumed = None, [], False
    if not parsed["exclude_driver"]:
        if parsed["driver_query"]:
            drv_cands = search_components("driver", parsed["driver_query"], limit=12)
            driver = drv_cands[0] if drv_cands else None
        if not driver:
            driver, drv_cands = recommend_driver(led, parsed["dimming"])
            driver_assumed = True

    assumptions: list[str] = []
    if parsed["exclude_driver"]:
        assumptions.append("按「不含驱动/空壳」计算")
    elif driver_assumed and driver:
        assumptions.append(f"原句未指定驱动，已按芯片功率自动匹配「{driver['item_name']}（¥{driver['unit_cost_cny']}）」")
    if led and not parsed["cct"]:
        assumptions.append(f"原句未指定色温，默认按「{led['item_code']} {led['item_name']}」试算（可在下方切换 2700K/3000K/4000K）")
    if not re.search(r"\d+\s*(?:套|pcs|sets)", text, re.I):
        assumptions.append("未写明数量，默认按 100 套（含 15% 阶梯折扣）试算，并同步给出全阶梯价格")

    calc = calculate_gz_quote(
        bom, led=led, driver=driver, exclude_driver=parsed["exclude_driver"],
        qty=parsed["qty"], currency=parsed["currency"], customer_level=parsed["level"],
    ) if bom else None

    def _brief_bom(b: dict[str, Any] | None) -> dict[str, Any] | None:
        if not b:
            return None
        return {k: b.get(k) for k in ("model", "name", "stage", "series", "dimensions", "cutout", "image_url", "notes", "base_cost_cny")} | {
            "rows": b.get("rows_json") or [],
        }

    return {
        "parsed": parsed, "parsed_by": parsed_by, "assumptions": assumptions,
        "bom": _brief_bom(bom), "bom_candidates": bom_cands,
        "led": led, "led_candidates": led_cands,
        "driver": driver, "driver_candidates": drv_cands,
        "calc": calc,
    }
