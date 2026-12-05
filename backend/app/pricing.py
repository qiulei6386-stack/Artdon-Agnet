"""Deterministic product rules, BOM cost expansion, pricing calculation, and regex parser."""
import re
from typing import Any
from .db import pool

PRODUCTS = {
    "导轨射灯": {"code": "TL", "body": (3.10, 0.085), "pw": (10, 50), "install": "导轨安装"},
    "嵌入式筒灯": {"code": "DL", "body": (2.60, 0.070), "pw": (7, 40), "install": "嵌入式安装"},
    "磁吸轨道灯": {"code": "MG", "body": (4.40, 0.095), "pw": (6, 30), "install": "磁吸轨道 DC48V"},
}
CHIPS = {"CREE": 0.085, "Osram": 0.078, "Bridgelux": 0.060, "三安": 0.042}
DRIVERS = {
    "Tridonic": {"c": (4.80, 0.060), "pw": (10, 50), "v48": False},
    "Philips": {"c": (4.40, 0.055), "pw": (10, 60), "v48": False},
    "Lifud": {"c": (2.60, 0.040), "pw": (6, 40), "v48": True},
    "Inventronics": {"c": (3.40, 0.050), "pw": (20, 100), "v48": True},
}
ACCS = {"无": "", "防眩罩": "ACC-AG-01", "蜂窝防眩网": "ACC-HC-02"}


def model_code(product: str, power: int) -> str:
    info = PRODUCTS.get(product)
    return f"{info['code']}-{int(power)}" if info and power > 0 else "—"


def cfg_check(product: str, power: int, chip: str, driver: str, acc: str) -> list[dict[str, Any]]:
    if product not in PRODUCTS or chip not in CHIPS or driver not in DRIVERS or power <= 0:
        return [{"ok": False, "t": "产品、功率、芯片或电源不在可选范围内"}]
    p_info, d_info = PRODUCTS[product], DRIVERS[driver]
    w = int(power)
    rules = [
        {"ok": p_info["pw"][0] <= w <= p_info["pw"][1], "t": f"{product} 功率范围 {p_info['pw'][0]}–{p_info['pw'][1]}W（当前 {w}W）"},
        {"ok": d_info["pw"][0] <= w <= d_info["pw"][1], "t": f"{driver} 电源适配 {d_info['pw'][0]}–{d_info['pw'][1]}W"},
        {
            "ok": product != "磁吸轨道灯" or d_info["v48"],
            "t": f"磁吸轨道灯需 DC48V 电源（{driver}{' 支持' if d_info['v48'] else ' 不支持'}）"
            if product == "磁吸轨道灯"
            else "电源输入方式与安装方式匹配",
        },
        {"ok": chip != "三安" or w <= 30, "t": "三安 COB 单颗上限 30W" if chip == "三安" else f"{chip} 芯片在该功率档可用"},
        {"ok": not (acc == "蜂窝防眩网" and product == "嵌入式筒灯"), "t": f"配件「{acc}」与{product}的适配" if acc and acc != "无" else "未选配件，无需校验"},
    ]
    return rules


def _load_db_materials_and_fx() -> tuple[dict[str, dict], dict[str, float]]:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT sku, name, unit_cost_usd, source FROM erp_materials")
            mats = {r["sku"]: r for r in cur.fetchall()}
            cur.execute("SELECT currency, rate_from_usd FROM erp_fx_rates")
            fx = {r["currency"]: float(r["rate_from_usd"]) for r in cur.fetchall()}
    return mats, fx


def calculate_quote(
    product: str,
    power: int,
    chip: str,
    driver: str,
    acc: str,
    qty: int,
    currency: str,
    margin: float,
) -> dict[str, Any]:
    rules = cfg_check(product, power, chip, driver, acc)
    rules_ok = all(r["ok"] for r in rules)
    if product not in PRODUCTS or chip not in CHIPS or driver not in DRIVERS or power <= 0 or qty <= 0:
        return {"rules": rules, "rules_ok": False, "items": [], "missing_skus": [], "calc": None}

    p_info, d_info = PRODUCTS[product], DRIVERS[driver]
    w = int(power)
    mats, fx_map = _load_db_materials_and_fx()

    chip_sku = f"LED-{'SANAN' if chip == '三安' else chip.upper()}-COB"
    drv_sku = f"DRV-{driver[:3].upper()}-{w}"
    lb_sku = f"LB-{p_info['code']}-{w}"

    raw_items = [
        (lb_sku, "灯体结构件", round(p_info["body"][0] + p_info["body"][1] * w, 4), "规则基准"),
        (chip_sku, f"{chip} 芯片", round(CHIPS[chip] * w, 4), "规则基准"),
        (drv_sku, f"{driver} 电源", round(d_info["c"][0] + d_info["c"][1] * w, 4), "规则基准"),
    ]
    acc_sku = ACCS.get(acc or "无", "")
    if acc_sku:
        raw_items.append((acc_sku, acc, None, "易飞 ERP 物料成本"))
    raw_items.append(("PK-STD-01", "包装辅料", 0.65, "标准包材"))
    raw_items.append(("LAB-ASM-01", "组装测试工时", 1.20, "工时标准"))

    items: list[dict[str, Any]] = []
    missing_skus: list[dict[str, str]] = []
    for sku, name, fallback_cost, fallback_src in raw_items:
        db_row = mats.get(sku)
        if db_row:
            cost_val = float(db_row["unit_cost_usd"]) if db_row["unit_cost_usd"] is not None else None
            src = db_row["source"]
        else:
            cost_val = fallback_cost
            src = fallback_src
        if cost_val is None:
            missing_skus.append({"sku": sku, "name": name})
        items.append({"code": sku, "name": name, "cost": cost_val, "src": src})

    if missing_skus or currency not in fx_map:
        return {"rules": rules, "rules_ok": rules_ok, "items": items, "missing_skus": missing_skus, "calc": None}

    q = int(qty)
    raw_sum = sum(float(i["cost"]) for i in items)
    tier = 1.08 if q < 100 else 1.0 if q < 500 else 0.96 if q < 1000 else 0.93
    unit_cost_usd = round(raw_sum * tier, 4)
    fx_rate = fx_map[currency]
    safe_margin = max(0.05, min(0.80, float(margin)))
    unit_price = round((unit_cost_usd / (1.0 - safe_margin)) * fx_rate, 2)
    total_price = round(unit_price * q, 2)
    lead_days = 20 if q < 500 else 25 if q < 2000 else 35
    return {
        "rules": rules,
        "rules_ok": rules_ok,
        "items": items,
        "missing_skus": [],
        "calc": {
            "sum_usd": round(raw_sum, 4),
            "tier": tier,
            "unit_cost_usd": unit_cost_usd,
            "margin": safe_margin,
            "fx_rate": fx_rate,
            "unit_price": unit_price,
            "total_price": total_price,
            "lead_days": lead_days,
        },
    }


def parse_command(text: str) -> dict[str, Any]:
    out: dict[str, Any] = {"customer": "", "product": "", "power": None, "chip": "", "driver": "", "acc": "无", "qty": None, "currency": ""}
    m = re.search(r"(?:给|为)\s*(?:示例)?(?:客户)?\s*([A-Za-z][A-Za-z0-9 &.\-]*[A-Za-z0-9.])\s*(?=做|出|报|发|写|准备|生成|[，,：:]|$)", text)
    if not m:
        m = re.search(r"(?:for|cho)\s+(?:khách hàng\s+)?(?:mẫu\s+)?([A-Z][A-Za-z0-9 &.\-]*[A-Za-z0-9.])\s*[:：,]", text)
    if m:
        out["customer"] = m.group(1).strip()
    m = re.search(r"(\d[\d,]*)\s*(?:套|个|只|台|件|pcs|sets?|bộ)", text, re.I)
    if m:
        out["qty"] = int(m.group(1).replace(",", ""))
    if re.search(r"美元|美金|USD|\$", text, re.I):
        out["currency"] = "USD"
    elif re.search(r"人民币|RMB|CNY|[￥¥]", text, re.I):
        out["currency"] = "CNY"
    elif re.search(r"欧元|EUR|€", text, re.I):
        out["currency"] = "EUR"
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:W\b|瓦)", text, re.I)
    if m:
        out["power"] = int(float(m.group(1)))
    if re.search(r"磁吸|magnetic", text, re.I):
        out["product"] = "磁吸轨道灯"
    elif re.search(r"导轨|轨道射灯|track", text, re.I):
        out["product"] = "导轨射灯"
    elif re.search(r"筒灯|downlight", text, re.I):
        out["product"] = "嵌入式筒灯"
    for chip_name, pat in [("CREE", r"cree|科锐"), ("Osram", r"osram|欧司朗"), ("Bridgelux", r"bridgelux|普瑞"), ("三安", r"三安|sanan")]:
        if re.search(pat, text, re.I):
            out["chip"] = chip_name
            break
    for drv_name, pat in [("Tridonic", r"tridonic|锐高"), ("Philips", r"philips|飞利浦"), ("Inventronics", r"inventronics|英飞特"), ("Lifud", r"lifud|莱福德")]:
        if re.search(pat, text, re.I):
            out["driver"] = drv_name
            break
    if "蜂窝" in text:
        out["acc"] = "蜂窝防眩网"
    elif "防眩罩" in text:
        out["acc"] = "防眩罩"
    return out
