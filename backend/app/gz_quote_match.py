"""Multi-attribute semantic matching for Guangzhou ERP BOMs, LEDs, drivers, and track connectors."""
from __future__ import annotations

import json
import re
from typing import Any
from .db import pool
from .gz_quote_store import ALIASES, find_bom
from .gz_quote_visual import visual_search_boms
from .llm_service import run_task

TYPE_KW = {
    "track": (re.compile(r"轨道|导轨|track", re.I), re.compile(r"磁吸|magnetic", re.I)),
    "magnetic": (re.compile(r"磁吸|magnetic", re.I), None),
    "downlight": (re.compile(r"筒灯|downlight|嵌", re.I), None),
    "spotlight": (re.compile(r"射灯|spot", re.I), None),
    "pendant": (re.compile(r"吊灯|pendant", re.I), None),
    "surface": (re.compile(r"明装|吸顶|surface|ceiling", re.I), None),
    "linear": (re.compile(r"线条|linear", re.I), None),
}


def _norm_num(v: Any) -> str:
    m = re.search(r"\d{2,3}", str(v or ""))
    return m.group(0) if m else ""


def smart_find_bom(parsed: dict[str, Any], raw_text: str) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Score all synced Guangzhou BOMs by model code, series, fixture type, size/cutout, and priced completeness."""
    code_q = str(parsed.get("model_code") or parsed.get("model_query") or "").strip()
    if code_q and re.match(r"^[A-Z0-9]{1,3}\.\d{4,6}$", code_q, re.I):
        exact, cands = find_bom(code_q)
        if exact:
            return exact, cands

    series = str(parsed.get("series_name") or "").strip().upper()
    ftype = str(parsed.get("fixture_type") or "").strip().lower()
    trim = str(parsed.get("trim_type") or "").strip()
    diam = _norm_num(parsed.get("diameter_mm"))
    cutout = _norm_num(parsed.get("cutout_mm"))

    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT model, name, stage, category, series, dimensions, cutout, image_url, notes, base_cost_cny
                   FROM gz_bom_models ORDER BY (base_cost_cny > 0) DESC, model ASC"""
            )
            rows = cur.fetchall()

    scored: list[tuple[float, dict[str, Any]]] = []
    for r in rows:
        score = 0.0
        mod = str(r.get("model") or "")
        txt = f"{mod} {r.get('name','')} {r.get('category','')} {r.get('series','')} {r.get('dimensions','')} {r.get('notes','')}".upper()
        if code_q and mod.lower() == code_q.lower():
            score += 120
        elif code_q and code_q.upper() in txt:
            score += 40

        if series:
            if series in txt:
                score += 45
                if series == "SPECTRUM":
                    if "SPECTRUM E " in txt or "SPECTRUM E·" in txt:
                        score -= 6
                    elif "SPECTRUM TRACK" in txt or "SPECTRUM " in str(r.get("series") or "").upper():
                        score += 10
            else:
                toks = [t for t in re.split(r"[\s\-]+", series) if len(t) >= 2]
                hits = sum(1 for t in toks if t in txt)
                if hits:
                    score += 22 * hits / max(len(toks), 1)

        if ftype in TYPE_KW:
            pos_re, neg_re = TYPE_KW[ftype]
            if pos_re.search(txt):
                score += 25
            if neg_re and neg_re.search(txt):
                score -= 12

        if trim == "无边":
            score += 18 if re.search(r"无边|TRIMLESS", txt) else (-12 if "有边" in txt else 0)
        elif trim == "有边":
            score += 18 if "有边" in txt else (-12 if re.search(r"无边|TRIMLESS", txt) else 0)

        for sz, is_cut in ((diam, False), (cutout, True)):
            if not sz:
                continue
            dim_txt = f"{r.get('dimensions','')} {r.get('cutout','')} {r.get('notes','')}"
            if re.search(rf"(?:直径|外径|开孔|Ø|φ|D)\s*0*{sz}\b", dim_txt, re.I):
                score += 24
            if is_cut and str(r.get("cutout") or "").strip() == sz:
                score += 20
            if re.match(rf"^\d{{2}}\.0*{sz}\d{{1,3}}$", mod):
                score += 18

        if float(r.get("base_cost_cny") or 0) > 0:
            score += 15
        if score >= 20:
            scored.append((score, r))

    if not scored:
        return find_bom(code_q or raw_text[:24])

    scored.sort(key=lambda x: (x[0], float(x[1].get("base_cost_cny") or 0) > 0, -len(str(x[1].get("model") or ""))), reverse=True)
    cands = [x[1] for x in scored[:10]]
    best, _ = find_bom(cands[0]["model"])
    return best, cands


def smart_search_driver(
    driver_query: str, power_w: float | None, dimming: str, led_row: dict[str, Any] | None, limit: int = 12
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Rank active Guangzhou Yifei drivers by brand, target wattage, dimming match, and high PF."""
    q_txt = f"{driver_query} {dimming}".strip()
    target_w = float(power_w) if power_w else None
    if target_w is None and led_row:
        m_pw = re.search(r"(\d+(?:\.\d+)?)\s*(?:[-–~]\s*(\d+(?:\.\d+)?))?\s*W\b", f"{led_row.get('item_name','')} {led_row.get('spec','')}", re.I)
        target_w = float(m_pw.group(2) or m_pw.group(1)) if m_pw else 20.0
    target_w = target_w or 20.0

    brand_kws: list[str] = []
    for k, alias in ALIASES.items():
        if k in q_txt.lower() and k in ("tridonic", "锐高", "eaglerise", "伊戈尔", "philips", "飞利浦", "lifud", "莱福德", "sunricher", "晟瑞", "euchips", "欧切斯", "inventronics", "英飞特", "meanwell", "明纬"):
            brand_kws.extend([k, alias])
    dim_low = (dimming or "").lower()

    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT item_code, slot, item_name, spec, std_material, latest_purchase, unit_cost_cny
                   FROM gz_quote_components
                   WHERE slot='driver' AND unit_cost_cny IS NOT NULL AND unit_cost_cny > 0
                   ORDER BY item_code ASC"""
            )
            rows = cur.fetchall()

    scored: list[tuple[float, dict[str, Any]]] = []
    for r in rows:
        txt = f"{r['item_code']} {r['item_name']} {r['spec']}"
        low = txt.lower()
        sc = 0.0
        if re.search(r"停用|不要|作废", txt):
            sc -= 60
        if brand_kws and any(b.lower() in low for b in brand_kws):
            sc += 40
        elif not brand_kws and ("伊戈尔" in txt or "eaglerise" in low):
            sc += 2
        wm = re.search(r"(\d+(?:\.\d+)?)\s*(?:[-–~]\s*(\d+(?:\.\d+)?))?\s*W\b", txt, re.I)
        if wm:
            w_lo, w_hi = float(wm.group(1)), float(wm.group(2) or wm.group(1))
            if w_lo - 0.5 <= target_w <= w_hi + 0.5:
                sc += 32
            else:
                sc += max(0.0, 20.0 - min(abs(target_w - w_lo), abs(target_w - w_hi)) * 2.0)
        is_dim_drv = bool(re.search(r"dali|0[-–]10|triac|可控硅|调光", low))
        if dim_low:
            sc += 25 if dim_low.replace("-", "") in low.replace("-", "") else -15
        elif is_dim_drv:
            sc -= 25
        if re.search(r"高P|PF值\s*0\.9|PF=0\.9", txt, re.I):
            sc += 8
        if re.search(r"磁吸|低压48V", txt) and "48v" not in q_txt.lower() and "磁吸" not in q_txt:
            sc -= 15
        if "内置" in txt and "内置" in q_txt:
            sc += 10
        scored.append((sc, r))

    scored.sort(key=lambda x: (-x[0], float(x[1]["unit_cost_cny"] or 999)))
    cands = [x[1] for x in scored[:limit]]
    return (cands[0] if cands else None), cands


async def resolve_bom_waterfall(
    parsed: dict[str, Any], raw_text: str, *,
    image_bytes: bytes | None = None, has_product_photo: bool = False,
    photo_bbox: list[float] | None = None, used_llm: bool = False,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]], dict[str, Any]]:
    """3-tier cascading BOM matcher: 1. model exact -> 2. DINOv2 visual search -> 3. parametric match."""
    code = str(parsed.get("model_code") or "").strip()
    if code and re.match(r"^[A-Z0-9]{1,3}\.\d{4,6}$", code, re.I):
        exact, cands = find_bom(code)
        if exact and str(exact.get("model") or "").lower() == code.lower():
            return exact, cands, {"source": "model_exact", "label": "🎯 型号直中", "detail": f"精确命中型号 {exact['model']}"}

    if image_bytes and has_product_photo:
        vbom, vcands, meta = visual_search_boms(image_bytes, parsed, bbox=photo_bbox, limit=10)
        if vbom:
            sim = meta.get("top_sim", 0)
            return vbom, vcands, {
                "source": "visual_dinov2",
                "label": f"🖼️ 报价图库比对命中 ({sim}%)",
                "detail": f"广州 DINOv2 图库 {meta.get('pool_size', 0)}/{meta.get('total_indexed', 0)} 款视觉比对 · {meta.get('hard_filter', '')}",
                "top_sim": sim,
            }

    bom, bom_cands = smart_find_bom(parsed, raw_text)
    match_reason = ""
    if not code and len(bom_cands) >= 2 and used_llm:
        c_lines = "\n".join(f"- {c['model']} | {c['name']} | {c.get('series','')} | {c.get('dimensions','')} | BOM ¥{c.get('base_cost_cny',0)}" for c in bom_cands[:8])
        llm2 = await run_task(
            "cmd", '你是照明 BOM 选型专家，从候选中选最符合请求的一款（优先有真实BOM成本的正式款），只输出JSON：{"best_model":"","match_reason":""}。',
            f"客户描述：{raw_text}\n拆解要素：系列={parsed.get('series_name','')} 直径={parsed.get('diameter_mm','')} 类型={parsed.get('fixture_type','')}\n候选BOM：\n{c_lines}",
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
    return bom, bom_cands, {"source": "params_match", "label": "📐 参数匹配命中", "detail": match_reason or "按系列 / 安装方式 / 尺寸参数匹配"}


def smart_search_connector(
    track_wires: str, finish_color: str, query: str = "", limit: int = 12
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Rank Guangzhou Yifei track adapters/connectors (A6-4) by wire count and color."""
    w_txt = str(track_wires or query or "")
    want_4 = bool(re.search(r"四线|4线", w_txt))
    want_3 = bool(re.search(r"三线|3线", w_txt))
    want_2 = bool(re.search(r"两线|2线", w_txt))
    want_blk = bool(re.search(r"black|黑", finish_color or "", re.I))
    want_wht = bool(re.search(r"white|白", finish_color or "", re.I))

    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT item_code, slot, item_name, spec, std_material, latest_purchase, unit_cost_cny
                   FROM gz_quote_components
                   WHERE slot='connector' AND unit_cost_cny IS NOT NULL AND unit_cost_cny > 0
                   ORDER BY item_code ASC"""
            )
            rows = cur.fetchall()

    scored: list[tuple[float, dict[str, Any]]] = []
    for r in rows:
        txt = f"{r['item_name']} {r['spec']}"
        cost = float(r.get("unit_cost_cny") or 0)
        sc = 0.0
        if "线扣" in txt or cost < 1.0:
            sc -= 60
        if re.search(r"轨道接头|迷你接头|导轨接头|轨道头", txt):
            sc += 30
        if want_4:
            sc += 35 if re.search(r"四线|4线|UA4", txt) else -12
        elif want_3:
            sc += 35 if re.search(r"三线|3线", txt) else -12
        elif want_2:
            sc += 35 if re.search(r"两线|2线|二线", txt) else -12
        if want_blk:
            sc += 18 if "黑" in txt else (-8 if "白" in txt else 0)
        elif want_wht:
            sc += 18 if "白" in txt else (-8 if "黑" in txt else 0)
        if "迷你接头" in txt:
            sc += 10
        scored.append((sc, r))

    scored.sort(key=lambda x: (-x[0], float(x[1]["unit_cost_cny"] or 999)))
    cands = [x[1] for x in scored[:limit]]
    return (cands[0] if cands else None), cands


async def resolve_bom_waterfall(
    parsed: dict[str, Any], raw_text: str, *,
    image_bytes: bytes | None = None, has_product_photo: bool = False,
    photo_bbox: list[float] | None = None, used_llm: bool = False,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]], dict[str, Any]]:
    """3-tier cascading BOM matcher: 1. model exact -> 2. DINOv2 visual search -> 3. parametric match."""
    code = str(parsed.get("model_code") or "").strip()
    if code and re.match(r"^[A-Z0-9]{1,3}\.\d{4,6}$", code, re.I):
        exact, cands = find_bom(code)
        if exact and str(exact.get("model") or "").lower() == code.lower():
            return exact, cands, {"source": "model_exact", "label": "🎯 型号直中", "detail": f"精确命中型号 {exact['model']}"}

    if image_bytes and has_product_photo:
        vbom, vcands, meta = visual_search_boms(image_bytes, parsed, bbox=photo_bbox, limit=10)
        if vbom:
            sim = meta.get("top_sim", 0)
            return vbom, vcands, {
                "source": "visual_dinov2",
                "label": f"🖼️ 报价图库比对命中 ({sim}%)",
                "detail": f"广州 DINOv2 图库 {meta.get('pool_size', 0)}/{meta.get('total_indexed', 0)} 款视觉比对 · {meta.get('hard_filter', '')}",
                "top_sim": sim,
            }

    bom, bom_cands = smart_find_bom(parsed, raw_text)
    match_reason = ""
    if not code and len(bom_cands) >= 2 and used_llm:
        c_lines = "\n".join(f"- {c['model']} | {c['name']} | {c.get('series','')} | {c.get('dimensions','')} | BOM ¥{c.get('base_cost_cny',0)}" for c in bom_cands[:8])
        llm2 = await run_task(
            "cmd", '你是照明 BOM 选型专家，从候选中选最符合请求的一款（优先有真实BOM成本的正式款），只输出JSON：{"best_model":"","match_reason":""}。',
            f"客户描述：{raw_text}\n拆解要素：系列={parsed.get('series_name','')} 直径={parsed.get('diameter_mm','')} 类型={parsed.get('fixture_type','')}\n候选BOM：\n{c_lines}",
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
    return bom, bom_cands, {"source": "params_match", "label": "📐 参数匹配命中", "detail": match_reason or "按系列 / 安装方式 / 尺寸参数匹配"}
