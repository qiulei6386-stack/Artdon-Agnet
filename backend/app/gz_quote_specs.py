"""Guangzhou ERP specification extraction, 9-field normalization, and display ordering."""
from __future__ import annotations

import re
from typing import Any

GZ_SPEC_KEYS = ("power", "cct", "cri", "beam", "finish", "voltage", "dimming", "ip", "cutout")

_BRAND_MAP = (
    (re.compile(r"普瑞|BRIDGELUX", re.I), "Bridgelux"), (re.compile(r"科锐|CREE", re.I), "CREE"),
    (re.compile(r"西铁城|西鐵城|CITIZEN", re.I), "Citizen"), (re.compile(r"朗明纳斯|LUMINUS", re.I), "Luminus"),
    (re.compile(r"伊戈尔|EAGLERISE", re.I), "Eaglerise"), (re.compile(r"锐高|TRIDONIC", re.I), "Tridonic"),
    (re.compile(r"莱福德|LEDFRIEND|LIFUD", re.I), "Ledfriend"), (re.compile(r"欧切斯|EUCHIPS", re.I), "Euchips"),
    (re.compile(r"科谷|KGP", re.I), "KGP"), (re.compile(r"飞利浦|PHILIPS", re.I), "Philips"),
    (re.compile(r"欧司朗|OSRAM", re.I), "OSRAM"), (re.compile(r"明纬|MEAN\s*WELL", re.I), "Meanwell"),
    (re.compile(r"晟瑞|SUNRICHER", re.I), "SUNRICHER"), (re.compile(r"雷特|LTECH", re.I), "LTECH"),
)

_DIM_RULES = (
    (re.compile(r"DALI[\s-]*DT8", re.I), "DALI DT8"), (re.compile(r"DALI[\s-]*DT6", re.I), "DALI DT6"),
    (re.compile(r"\bDALI\b", re.I), "DALI"), (re.compile(r"0\s*[-–~]\s*10\s*V", re.I), "0-10V"),
    (re.compile(r"1\s*[-–~]\s*10\s*V", re.I), "1-10V"), (re.compile(r"TRIAC|可控硅", re.I), "TRIAC"),
    (re.compile(r"Casambi", re.I), "Casambi"), (re.compile(r"Zigbee", re.I), "Zigbee"),
    (re.compile(r"\bPWM\b", re.I), "PWM"), (re.compile(r"非调光"), "非调光"),
)


def _brand_en(raw: str) -> str:
    for pat, label in _BRAND_MAP:
        if pat.search(raw):
            return label
    return ""


def _row_slot(row: dict[str, Any]) -> str:
    slot = str(row.get("slot") or "").strip()
    if slot in ("led", "connector", "driver", "optic", "extra"):
        return slot
    code = str(row.get("code") or "").strip().upper()
    name = str(row.get("name") or "").strip()
    cat = str(row.get("category") or "").strip()
    if code.startswith(("LED-", "LED_")) or re.match(r"^(?:光源|芯片|LED)$", cat, re.I):
        return "led"
    if code.startswith(("PSU-", "PSU_")) or cat in ("电源", "驱动") or re.search(r"恒流驱动|驱动电源|LED\s*DRIVER", name, re.I):
        return "driver"
    if code.startswith(("OPT-", "OPT_")) or cat in ("光学件", "光学") or re.search(r"反射杯|防护透镜|光学透镜", name):
        return "optic"
    return "extra"


def parse_accessory_specs(slot: str, comp: dict[str, Any] | None) -> dict[str, str]:
    if not comp:
        return {}
    raw = " ".join(filter(None, [str(comp.get("item_name") or comp.get("name") or ""), str(comp.get("spec") or "")])).strip()
    if not raw:
        return {}
    found: dict[str, str] = {}
    if slot in ("led", "driver"):
        if mp := re.search(r"\b(\d+(?:\.\d+)?(?:\s*[-–~/]\s*\d+(?:\.\d+)?)?\s*W)\b", raw, re.I):
            found["power"] = re.sub(r"\s+", "", mp.group(1)).upper()
    if slot == "led":
        if mc := re.search(r"\b(\d{4,5}(?:\s*[-–~/]\s*\d{4,5})?\s*K)\b", raw, re.I):
            found["cct"] = re.sub(r"\s+", "", mc.group(1)).upper()
        if mr := re.search(r"(?:CRI|Ra)\s*[≥>=:：]?\s*(\d{2}(?:\.\d+)?\+?)", raw, re.I):
            found["cri"] = "CRI" + mr.group(1)
    if slot == "driver":
        if mv := re.search(r"\b(?:(?:AC|DC)\s*)?(\d{2,3}(?:\s*[-–~]\s*\d{2,3})?\s*V(?:AC|DC)?)\b", raw, re.I):
            found["voltage"] = re.sub(r"\s+", "", mv.group(0)).upper()
        for pat, lbl in _DIM_RULES:
            if pat.search(raw):
                found["dimming"] = lbl
                break
    if slot == "optic":
        if mb := re.search(r"\b(\d{1,3}(?:\s*[-–~/×x*]\s*\d{1,3})?)\s*(?:°|º|度)", raw, re.I):
            found["beam"] = re.sub(r"\s+", "", mb.group(1)).replace("×", "*").replace("x", "*") + "°"
    return found


def extract_gz_specs(
    bom: dict[str, Any] | None, *, led: dict[str, Any] | None = None, driver: dict[str, Any] | None = None,
    optic: dict[str, Any] | None = None, connector: dict[str, Any] | None = None, finish_color: str = "Matt Black",
    parsed: dict[str, Any] | None = None, overrides: dict[str, Any] | None = None,
) -> dict[str, str]:
    out = {k: "" for k in GZ_SPEC_KEYS}
    for r in ((bom or {}).get("rows_json") or (bom or {}).get("rows") or []):
        sl = _row_slot(r)
        if sl in ("led", "driver", "optic"):
            for k, v in parse_accessory_specs(sl, {"name": r.get("name"), "spec": r.get("spec")}).items():
                if not out[k] and v:
                    out[k] = v
        if not out["finish"] and r.get("surface"):
            out["finish"] = str(r["surface"]).strip()
    cut_raw = str((bom or {}).get("cutout") or "").strip()
    if cut_raw:
        out["cutout"] = cut_raw if ("Ø" in cut_raw or "mm" in cut_raw.lower()) else f"Ø{cut_raw} mm"
    for sl, comp in (("optic", optic), ("led", led), ("driver", driver), ("connector", connector)):
        for k, v in parse_accessory_specs(sl, comp).items():
            if v:
                out[k] = v
    if parsed:
        pw = parsed.get("power_w")
        if pw:
            out["power"] = f"{int(pw) if float(pw).is_integer() else pw}W"
        for src, dst in (("cct", "cct"), ("cri", "cri"), ("beam", "beam"), ("voltage", "voltage"), ("dimming", "dimming"), ("ip", "ip")):
            if str(parsed.get(src) or "").strip():
                out[dst] = str(parsed[src]).strip()
        if str(parsed.get("cutout_mm") or "").strip():
            cm = str(parsed["cutout_mm"]).strip()
            out["cutout"] = cm if ("Ø" in cm or "mm" in cm.lower()) else f"Ø{cm} mm"
        if str(parsed.get("finish_color") or "").strip():
            out["finish"] = str(parsed["finish_color"]).strip()
    if str(finish_color or "").strip():
        out["finish"] = str(finish_color).strip()
    if overrides:
        for k in GZ_SPEC_KEYS:
            if k in overrides and overrides[k] is not None:
                out[k] = str(overrides[k]).strip()
    return out


def _comp_line(c: dict[str, Any]) -> tuple[str, str]:
    slot, raw = str(c.get("slot") or ""), f"{c.get('item_name') or ''} {c.get('spec') or ''}"
    brand = _brand_en(raw)
    if slot == "led":
        m_mod = re.search(r"\b(V\d+[A-Z]?|C\d+|BX[A-Z]{2}-[A-Z0-9-]+|CX[AB]\d{4}|CLU\d+[A-Z0-9-]*)\b", raw, re.I)
        parts = [p for p in (brand, "F90" if re.search(r"\bF90\b", raw, re.I) else "", m_mod.group(0) if m_mod else "") if p]
        if (m2 := re.search(r"\b(BX[A-Z]{2}-[A-Z0-9-]+)\b", raw, re.I)) and m2.group(1) not in " ".join(parts):
            parts.append(m2.group(1))
        return "led", "LED: " + (" ".join(parts) or str(c.get("item_name") or ""))
    if slot == "driver":
        mod = re.search(r"\b([A-Z]{1,6}[._-][A-Z0-9._-]*\d[A-Z0-9._-]*(?:\s+[A-Z][A-Z0-9]{0,5}){0,2})", raw)
        extras = [" ".join(filter(None, [brand, mod.group(1).strip("-") if mod else ""])) or str(c.get("item_name") or "")]
        if mv := re.search(r"(?:输入(?:电压)?|Input)\s*[:=]?\s*(\d+(?:\s*[-~]\s*\d+)?\s*V(?:AC|DC)?)", raw, re.I):
            extras.append("Input: " + mv.group(1).replace(" ", ""))
        if mp := re.search(r"(\d+(?:\.\d+)?\s*W)\b", raw, re.I):
            extras.append("Power: " + mp.group(1).replace(" ", "").upper())
        return "driver", "LED Driver: " + ", ".join(extras)
    if slot == "connector":
        wire = "4-wire" if re.search(r"四线|4\s*wire", raw, re.I) else ("3-wire" if re.search(r"三线|3\s*wire", raw, re.I) else ("2-wire" if re.search(r"两线|二线|2\s*wire", raw, re.I) else ""))
        mod = re.search(r"\b(PRO-\d+|[A-Z]{2,}-\d[\w-]*)", raw, re.I)
        return "connector", "Adapter: " + " · ".join(filter(None, [mod.group(1) if mod else "", wire or str(c.get("item_name") or "")]))
    if slot == "optic":
        return "optic", f"Optic: {c.get('item_name') or c.get('item_code') or ''}"
    return "extra", f"Accessories: {c.get('item_name') or ''}"


def format_gz_spec_lines(
    bom: dict[str, Any], bd: dict[str, Any], specs: dict[str, Any] | None = None, notes: str = "", dimensions: str = "",
) -> list[str]:
    sp = {k: str((specs or {}).get(k) or "").strip() for k in GZ_SPEC_KEYS}
    comp_map: dict[str, str] = {}
    for c in (bd.get("components") or []):
        sl, line = _comp_line(c)
        if sl not in comp_map and line:
            comp_map[sl] = line
    dim_val = str(dimensions or bom.get("dimensions") or "").strip()
    cut_val = sp["cutout"] or (f"Ø{bom['cutout']} mm" if bom.get("cutout") else "")
    ordered = [
        str(bom.get("name") or bom.get("model") or ""),
        f"Power: {sp['power']}" if sp["power"] else "",
        f"Size: {dim_val}" if dim_val else "",
        f"Cut out: {cut_val}" if cut_val else "",
        f"Beam Angle: {sp['beam']}" if sp["beam"] else "",
        comp_map.get("optic", ""),
        comp_map.get("led", ""),
        comp_map.get("connector", ""),
        comp_map.get("driver", ""),
        comp_map.get("extra", ""),
        f"CCT: {sp['cct']}" if sp["cct"] else "",
        f"CRI: {sp['cri']}" if sp["cri"] else "",
        f"Voltage: {sp['voltage']}" if sp["voltage"] else "",
        f"Dimming: {sp['dimming']}" if sp["dimming"] else "",
        f"IP: {sp['ip']}" if sp["ip"] else "",
        f"Notes: {notes.strip()}" if notes and notes.strip() else "",
    ]
    out: list[str] = []
    for ln in ordered:
        if ln and ln not in out:
            out.append(ln)
    return out
