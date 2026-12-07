"""AI-first semantic product decomposition, multi-attribute BOM matching, and Guangzhou ERP quote calculator."""
import json
import math
import re
from typing import Any
from .gz_quote_match import smart_find_bom, smart_search_connector, smart_search_driver
from .gz_quote_specs import extract_gz_specs, format_gz_spec_lines
from .gz_quote_store import DEFAULT_POLICY, find_bom, get_policy_and_fx, search_components
from .llm_service import run_task

LED_KW = re.compile(r"^(?:光源|芯片|LED)$", re.I)
DRV_NAME_KW = re.compile(r"恒流驱动|驱动电源|LED\s*DRIVER", re.I)
OPT_NAME_KW = re.compile(r"反射杯|防护透镜|光学透镜")
CONN_NAME_KW = re.compile(r"接头|快接端子|连接器|CONNECTOR", re.I)
MODEL_RE = re.compile(r"\b([A-Z0-9]{1,3}\.\d{4,6})\b", re.I)
SERIES_RE = re.compile(r"\b(SPECTRUM\s+E|SPECTRUM|EMMA|BEAMX|ARTAX|ARMI|LANKY|WASHO|ECO|ACTION|FOS|FEEL\s+ZOOM|MAGENTRA|TUBE)\b", re.I)
PCT_LEVEL = {"P0": 1.5, "P1": 1.6, "P2": 1.7, "P3": 1.8, "P4": 2.0}
FILLER_TOKENS = re.compile(r"^(?:芯片|光源|led|cob|电源|驱动|driver|系列|adapter|接头|轨道头)$", re.I)


def _clean_q(q: str) -> str:
    toks = [t for t in re.split(r"[\s,，、/+]+", (q or "").strip()) if t and not FILLER_TOKENS.match(t)]
    return " ".join(toks[:6])


def classify_gz_bom_row(row: dict[str, Any]) -> str:
    """Exact port of Guangzhou QuoteEngine.classify(row) so BOM body exclusions match 1:1."""
    slot = str(row.get("slot") or "").strip()
    if slot in ("led", "connector", "driver", "optic", "extra"):
        return slot
    code = str(row.get("code") or "").strip().upper()
    name = str(row.get("name") or "").strip()
    cat = str(row.get("category") or "").strip()
    if code.startswith(("LED-", "LED_")) or LED_KW.match(cat):
        return "led"
    if code.startswith(("PSU-", "PSU_")) or cat in ("电源", "驱动") or DRV_NAME_KW.search(name):
        return "driver"
    if code.startswith(("OPT-", "OPT_")) or cat in ("光学件", "光学") or OPT_NAME_KW.search(name):
        return "optic"
    if code.startswith(("CON-", "CON_", "CONNECTOR-", "CONNECTOR_")) or cat == "接头" or CONN_NAME_KW.search(name):
        return "connector"
    return "extra"


def detect_core_slots(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Identify replaceable core components (led, driver, optic) matching Guangzhou body mode."""
    out: dict[str, list[dict[str, Any]]] = {"led": [], "driver": [], "optic": [], "connector": []}
    for r in rows or []:
        slot = classify_gz_bom_row(r)
        if slot in ("led", "driver", "optic"):
            out[slot].append(r)
    return out


def _tier_discount(qty: int, tiers: list[dict[str, Any]]) -> float:
    disc = 0.0
    for t in sorted(tiers or DEFAULT_POLICY["tiers"], key=lambda x: int(x.get("from", 0))):
        if qty >= int(t.get("from", 0)):
            disc = float(t.get("discountPct") or 0)
    return max(0.0, min(90.0, disc))


def _round_step(val: float, step: float) -> float:
    return round(val, 2) if step <= 0 else round(math.ceil((val - 1e-9) / step) * step, 2)


def calculate_gz_quote(
    bom: dict[str, Any], *, led: dict[str, Any] | None = None, driver: dict[str, Any] | None = None,
    optic: dict[str, Any] | None = None, connector: dict[str, Any] | None = None,
    exclude_driver: bool = False, qty: int = 100, currency: str = "USD", customer_level: str = "P3",
    pricing_mode: str = "level", multiplier: float | None = None, margin_pct: float | None = None, manual_price: float | None = None,
    finish_color: str = "Matt Black", specs: dict[str, Any] | None = None, dimensions: str = "",
    moq: int = 100, discount_pct: float | None = None, notes: str = "", parsed: dict[str, Any] | None = None,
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
    apply_slot("connector", "轨道接头/配件", connector, False)

    comp_cost_cny = sum(c["unit_cost_cny"] for c in chosen_comps)
    unit_cost_cny = round(max(0.0, base_cost_cny - replaced_cny + comp_cost_cny), 4)
    unit_cost = round(unit_cost_cny / rate, 4)

    levels = pol.get("levels") or PCT_LEVEL
    mult = float(multiplier if multiplier and multiplier > 0 else levels.get(customer_level, 1.8) or 1.8)
    step = float(pol.get("rounding") or 0.05)
    min_margin = float(pol.get("minMarginPct") or 30.0)
    tiers = pol.get("tiers") or DEFAULT_POLICY["tiers"]

    def price_for(q_val: int, override_disc: float | None = None) -> dict[str, Any]:
        disc = max(0.0, min(90.0, float(override_disc))) if override_disc is not None else _tier_discount(q_val, tiers)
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
    cur_p = price_for(cur_q, discount_pct)
    if cur_p["gross_margin_pct"] < min_margin:
        warnings.append(f"当前折后毛利率 {cur_p['gross_margin_pct']}% 低于广州 ERP 警戒线 {min_margin}%（{customer_level} 等级）")
    if float(bom.get("labor_cny") or 0) == 0 and float(bom.get("packaging_cny") or 0) == 0:
        warnings.append("BOM 快照未单独单列人工费/额外包装费，已按纸箱/包材子件成本计入")

    tier_table = [price_for(int(t.get("from", 1))) for t in sorted(tiers, key=lambda x: int(x.get("from", 0)))]
    merged_specs = extract_gz_specs(bom, led=led, driver=None if exclude_driver else driver, optic=optic, connector=connector, finish_color=finish_color, parsed=parsed, overrides=specs)
    dim_txt = str(dimensions or bom.get("dimensions") or "").strip()
    moq_val = max(1, int(moq or 100))
    spec_lines = format_gz_spec_lines(bom, {"components": chosen_comps}, merged_specs, notes=notes, dimensions=dim_txt)
    return {
        "currency": cur, "rate_cny": rate, "qty": cur_q, "moq": moq_val, "dimensions": dim_txt,
        "exclude_driver": bool(exclude_driver), "customer_level": customer_level, "pricing_mode": pricing_mode, "multiplier": mult,
        "bom_base_cost_cny": round(base_cost_cny, 2), "replaced_cost_cny": round(replaced_cny, 2),
        "components_cost_cny": round(comp_cost_cny, 2), "unit_cost_cny": round(unit_cost_cny, 2),
        "unit_cost": round(unit_cost, 2), "discount_pct": cur_p["discount_pct"],
        "list_unit_price": cur_p["list_unit_price"], "net_unit_price": cur_p["net_unit_price"],
        "net_total": cur_p["net_total"], "gross_margin_pct": cur_p["gross_margin_pct"],
        "min_margin_pct": min_margin, "components": chosen_comps, "tier_table": tier_table,
        "specs": merged_specs, "spec_lines": spec_lines, "warnings": warnings, "bom_rows_count": len(rows),
    }


def _extract_regex(text: str) -> dict[str, Any]:
    out: dict[str, Any] = {
        "customer": "", "model_code": "", "model_query": "", "series_name": "", "fixture_type": "",
        "diameter_mm": "", "cutout_mm": "", "dimensions": "", "track_wires": "", "finish_color": "Matt Black",
        "power_w": None, "led_query": "", "cct": "", "cri": "", "beam": "", "voltage": "", "ip": "",
        "driver_query": "", "dimming": "", "optic_query": "", "connector_query": "", "notes": "",
        "qty": 100, "currency": "USD", "level": "P3",
        "exclude_driver": bool(re.search(r"空壳|不含驱动|不配驱动|without driver", text, re.I)),
    }
    if m := MODEL_RE.search(text):
        out["model_code"] = out["model_query"] = m.group(1).upper()
    if ms := SERIES_RE.search(text):
        out["series_name"] = re.sub(r"\s+", " ", ms.group(1).upper())
    for pat, ft in ((r"磁吸|magnetic", "magnetic"), (r"轨道|导轨|track", "track"), (r"筒灯|downlight", "downlight"),
                    (r"吊灯|pendant", "pendant"), (r"明装|surface", "surface"), (r"射灯|spot", "spotlight")):
        if re.search(pat, text, re.I):
            out["fixture_type"] = ft
            break
    if md := re.search(r"(?:直径|外径|Ø|φ|D)\s*(\d{2,3})|\b(\d{2,3})\s*(?:mm|大)(?!\w)", text, re.I):
        out["diameter_mm"] = md.group(1) or md.group(2) or ""
    if mc := re.search(r"开孔\s*(\d{2,3})", text, re.I):
        out["cutout_mm"] = mc.group(1)
    if mw := re.search(r"(四线|4线|三线|3线|两线|2线|二线)", text):
        out["track_wires"] = mw.group(1)
        out["connector_query"] = mw.group(1)
    for cpat, col in ((r"白|white", "White"), (r"银|silver", "Silver"), (r"香槟|champagne", "Champagne"), (r"灰|grey", "Dark Grey"), (r"黑|black", "Matt Black")):
        if re.search(cpat, text, re.I):
            out["finish_color"] = col
            break
    if mp := re.search(r"(\d+(?:\.\d+)?)\s*W\b", text, re.I):
        out["power_w"] = float(mp.group(1))
    if m_cust := re.search(r"(?:给|为)\s*([A-Za-z][A-Za-z0-9 &.\-]{1,40})\s*(?:做|出|报|写|[，,])", text):
        out["customer"] = m_cust.group(1).strip()
    if m_qty := re.search(r"(\d[\d,]*)\s*(?:套|个|只|台|件|pcs|sets?)", text, re.I):
        out["qty"] = max(1, int(m_qty.group(1).replace(",", "")))
    if re.search(r"人民币|RMB|CNY|[￥¥]", text, re.I):
        out["currency"] = "CNY"
    elif re.search(r"欧元|EUR|€", text, re.I):
        out["currency"] = "EUR"
    if ml := re.search(r"\b(P[0-4])\b", text, re.I):
        out["level"] = ml.group(1).upper()
    if mcct := re.search(r"\b(2700|3000|3500|4000|5000|6000)\s*K?\b", text, re.I):
        out["cct"] = mcct.group(1) + "K"
    if mcri := re.search(r"\b(?:CRI|Ra)\s*[≥>=:：]?\s*(\d{2,3}\+?)\b", text, re.I):
        out["cri"] = "CRI" + mcri.group(1)
    if mbeam := re.search(r"\b(\d{1,3})\s*(?:°|º|度)\b", text, re.I):
        out["beam"] = mbeam.group(1) + "°"
        out["optic_query"] = mbeam.group(1) + "°"
    if mvolt := re.search(r"\b(\d{2,3}(?:\s*[-–~]\s*\d{2,3})?\s*V(?:AC|DC)?)\b", text, re.I):
        out["voltage"] = re.sub(r"\s+", "", mvolt.group(1)).upper()
    if mip := re.search(r"\b(IP\s*\d{2})\b", text, re.I):
        out["ip"] = re.sub(r"\s+", "", mip.group(1).upper())
    if re.search(r"dali", text, re.I):
        out["dimming"] = "DALI"
    elif re.search(r"0[-–]10\s*v", text, re.I):
        out["dimming"] = "0-10V"
    elif re.search(r"可控硅|triac", text, re.I):
        out["dimming"] = "TRIAC"
    led_tokens = re.findall(r"(cree|科锐|bridgelux|普瑞|citizen|西铁城|philips|飞利浦|osram|欧司朗|f90|v10a|v10b|v8e|v13c|1820|1816|1306|1507|2590|bxre[\w-]*|clu\d+|cxa\d+|2700k|3000k|3500k|4000k|5000k)", text, re.I)
    if led_tokens:
        out["led_query"] = " ".join(dict.fromkeys(led_tokens))
    drv_tokens = re.findall(r"(tridonic|锐高|eaglerise|伊戈尔|philips|飞利浦驱动|lifud|莱福德|sunricher|晟瑞|euchips|欧切斯|inventronics|英飞特|meanwell|明纬)", text, re.I)
    if drv_tokens:
        out["driver_query"] = " ".join(dict.fromkeys(drv_tokens + ([out["dimming"]] if out["dimming"] else [])))
    return out


async def match_and_calculate_parsed(
    parsed: dict[str, Any], text: str, *, parsed_by: str = "rules+gz_erp",
    ai_summary: str = "", uncertainties: list[str] | None = None, used_llm: bool = False,
) -> dict[str, Any]:
    parsed["led_query"] = _clean_q(parsed.get("led_query") or "")
    parsed["driver_query"] = _clean_q(parsed.get("driver_query") or "")
    if parsed.get("model_code") and not re.match(r"^[A-Z0-9]{1,3}\.\d{4,6}$", str(parsed["model_code"]), re.I):
        if not parsed.get("series_name"):
            parsed["series_name"] = parsed["model_code"]
        parsed["model_code"] = ""
    parsed["model_query"] = parsed.get("model_code") or parsed.get("series_name") or ""

    bom, bom_cands = smart_find_bom(parsed, text)
    match_reason = ""
    if not parsed["model_code"] and len(bom_cands) >= 2 and used_llm:
        c_lines = "\n".join(f"- {c['model']} | {c['name']} | {c.get('series','')} | {c.get('dimensions','')} | BOM ¥{c.get('base_cost_cny',0)}" for c in bom_cands[:8])
        llm2 = await run_task(
            "cmd", "你是照明 BOM 选型专家，从候选中选最符合请求的一款（优先有真实BOM成本的正式款），只输出JSON：{\"best_model\":\"\",\"match_reason\":\"\"}。",
            f"客户描述：{text}\n拆解要素：系列={parsed.get('series_name','')} 直径={parsed.get('diameter_mm','')} 类型={parsed.get('fixture_type','')}\n候选BOM：\n{c_lines}",
        )
        if llm2.get("used_llm") and (m2 := re.search(r"\{[\s\S]*\}", llm2["text"])):
            try:
                j2 = json.loads(m2.group(0))
                bm = str(j2.get("best_model") or "").strip()
                match_reason = str(j2.get("match_reason") or "")[:160]
                if bm and any(c["model"] == bm for c in bom_cands):
                    picked, _ = find_bom(bm)
                    if picked:
                        bom = picked
            except Exception:
                pass

    led_cands = search_components("led", parsed["led_query"], limit=12) if parsed["led_query"] else []
    led = next((x for x in led_cands if not re.search(r"不备货|停用|作废", x.get("item_name", ""))), led_cands[0] if led_cands else None)
    driver, drv_cands = (None, []) if parsed.get("exclude_driver") else smart_search_driver(parsed["driver_query"], parsed.get("power_w"), parsed.get("dimming") or "", led)
    opt_q = _clean_q(parsed.get("optic_query") or parsed.get("beam") or "")
    opt_cands = search_components("optic", opt_q, limit=12)
    optic = opt_cands[0] if (opt_q and opt_cands) else None
    is_track = parsed.get("fixture_type") == "track" or (bom and re.search(r"轨道|导轨|TRACK", f"{bom.get('name','')} {bom.get('category','')}", re.I))
    conn, conn_cands = smart_search_connector(parsed.get("track_wires") or "", parsed.get("finish_color") or "Matt Black", parsed.get("connector_query") or "") if (parsed.get("track_wires") or parsed.get("connector_query") or is_track) else (None, [])
    if is_track and not (parsed.get("track_wires") or parsed.get("connector_query")):
        conn = None

    assumptions: list[str] = []
    if bom and not parsed["model_code"]:
        assumptions.append(f"AI 拆解匹配到广州 BOM 型号「{bom['model']} · {bom['name']}」（左侧可切换同系列或 676 款 BOM）")
    if parsed.get("exclude_driver"):
        assumptions.append("按「不含驱动/空壳」计算")
    elif driver:
        assumptions.append(f"电源匹配「{driver['item_name']}（¥{driver['unit_cost_cny']}）」")
    if led and not parsed.get("cct"):
        assumptions.append(f"色温默认按「{led['item_code']} {led['item_name']}」（可直接在规格栏修改）")
    if not re.search(r"\d+\s*(?:套|pcs|sets)", text or "", re.I) and int(parsed.get("qty") or 100) == 100:
        assumptions.append("未写明数量，默认按 100 套（含 15% 阶梯折扣）试算")

    calc = calculate_gz_quote(
        bom, led=led, driver=driver, optic=optic, connector=conn, exclude_driver=bool(parsed.get("exclude_driver")),
        qty=int(parsed.get("qty") or 100), currency=str(parsed.get("currency") or "USD"), customer_level=str(parsed.get("level") or "P3"),
        finish_color=str(parsed.get("finish_color") or "Matt Black"), dimensions=str(parsed.get("dimensions") or ""),
        notes=str(parsed.get("notes") or ""), parsed=parsed,
    ) if bom else None
    specs = calc["specs"] if calc else extract_gz_specs(None, parsed=parsed, finish_color=str(parsed.get("finish_color") or "Matt Black"))
    bom_brief = None if not bom else {k: bom.get(k) for k in ("model", "name", "stage", "series", "dimensions", "cutout", "image_url", "drawing_url", "notes", "base_cost_cny")} | {"rows": bom.get("rows_json") or []}
    return {
        "parsed": parsed, "parsed_by": parsed_by, "assumptions": assumptions, "uncertainties": list(uncertainties or []),
        "ai_analysis": {"summary": ai_summary or f"已识别：{parsed.get('series_name') or parsed['model_code'] or '通用'} / Ø{parsed.get('diameter_mm') or '—'} / {parsed.get('finish_color') or 'Matt Black'}", "match_reason": match_reason, "parsed_by": parsed_by},
        "bom": bom_brief, "bom_candidates": bom_cands, "led": led, "led_candidates": led_cands,
        "driver": driver, "driver_candidates": drv_cands, "optic": optic, "optic_candidates": opt_cands,
        "connector": conn, "connector_candidates": conn_cands, "specs": specs,
        "dimensions": (calc["dimensions"] if calc else str(parsed.get("dimensions") or "")), "moq": (calc["moq"] if calc else 100),
        "spec_lines": (calc["spec_lines"] if calc else []), "calc": calc,
    }


async def parse_gz_command(text: str) -> dict[str, Any]:
    """Two-stage AI semantic decomposition + multi-attribute Guangzhou ERP BOM/component matching."""
    parsed = _extract_regex(text)
    parsed_by, ai_summary = "rules+gz_erp", ""
    prompt1 = (
        "你是雅大光电(Artdon)照明报价工程师，请把报价请求拆解为严谨 JSON（未提及字段填 null）。\n"
        "字段：model_code(如52.08516), series_name(全大写英文系列如 SPECTRUM / SPECTRUM E / EMMA / BEAMX / ECO), "
        "fixture_type(track|downlight|spotlight|magnetic|pendant|surface|linear), diameter_mm(如55), cutout_mm(如85), dimensions(如Ø55 × 140mm), "
        "track_wires(四线|三线|两线), finish_color(Matt Black|White|Silver|Champagne|Dark Grey), power_w(数字如15), "
        "cct(如3000K), cri(如CRI90), beam(如36°), voltage(如220-240V), dimming(DALI|0-10V|TRIAC), ip(如IP20), "
        "led_query(品牌/型号核心词如 F90 V10A 或 CREE 1820), driver_query(如 伊戈尔 15W), optic_query(光学/透镜), connector_query(如 四线 黑色), "
        "qty(整数), currency(USD|CNY|EUR), level(P0|P1|P2|P3|P4), customer, exclude_driver(bool), ai_summary(一句话中文拆解总结)。\n"
        f"请求：{text}"
    )
    llm_res = await run_task("cmd", "你是照明灯具结构与 BOM 参数拆解 AI，只输出合法 JSON。", prompt1)
    if llm_res.get("used_llm"):
        parsed_by = f"llm:{llm_res.get('provider')}+gz_erp"
        if m := re.search(r"\{[\s\S]*\}", llm_res["text"]):
            try:
                j = json.loads(m.group(0))
                ai_summary = str(j.get("ai_summary") or "")[:160]
                for k in ("model_code", "series_name", "fixture_type", "diameter_mm", "cutout_mm", "dimensions", "track_wires", "cct", "cri", "beam", "voltage", "dimming", "ip", "customer", "led_query", "driver_query", "optic_query", "connector_query"):
                    val = j.get(k)
                    if val is not None and str(val).strip().lower() not in ("", "null", "none"):
                        parsed[k] = str(val).strip()[:60]
                if j.get("finish_color") in ("Matt Black", "White", "Silver", "Champagne", "Dark Grey"):
                    parsed["finish_color"] = j["finish_color"]
                if j.get("power_w") and float(j["power_w"]) > 0:
                    parsed["power_w"] = float(j["power_w"])
                if j.get("qty") and int(float(j["qty"])) > 0:
                    parsed["qty"] = int(float(j["qty"]))
                if j.get("currency") in ("USD", "EUR", "CNY"):
                    parsed["currency"] = j["currency"]
                if j.get("level") in PCT_LEVEL:
                    parsed["level"] = j["level"]
                if isinstance(j.get("exclude_driver"), bool):
                    parsed["exclude_driver"] = j["exclude_driver"]
            except Exception:
                pass
    return await match_and_calculate_parsed(parsed, text, parsed_by=parsed_by, ai_summary=ai_summary, used_llm=bool(llm_res.get("used_llm")))
