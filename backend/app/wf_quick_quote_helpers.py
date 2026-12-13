"""Quick-Quote helper utilities: Pillow row-thumbnail cropping, Yifei chip/driver matching, and GZ rule loading."""
from __future__ import annotations

from io import BytesIO
import os
from pathlib import Path
import re
from typing import Any

from PIL import Image as PilImage

from .gz_bridge_client import gz_get_quote_rules, gz_search_customers, is_bridge_configured, resolve_bridge_actor
from .gz_quote_store import get_policy_and_fx, recommend_driver, search_components

QUICK_IMG_DIR = Path(os.environ.get("UPLOAD_DIR", "/data/uploads")) / "quick_quote"
QUICK_IMG_DIR.mkdir(parents=True, exist_ok=True)


def crop_row_thumbnail(img_bytes: bytes, bbox: Any, prefix: str) -> dict[str, Any] | None:
    """Crop normalized [ymin, xmin, ymax, xmax] thumbnail from uploaded screenshot."""
    if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
        return None
    try:
        vals = [int(float(v)) for v in bbox]
    except Exception:
        return None
    ymin, xmin, ymax, xmax = vals
    if not (0 <= ymin < ymax <= 1000 and 0 <= xmin < xmax <= 1000):
        return None
    if (ymax - ymin) < 12 or (xmax - xmin) < 12:
        return None
    try:
        with PilImage.open(BytesIO(img_bytes)) as im:
            rgb = im.convert("RGB")
            w, h = rgb.size
            x1, y1 = max(0, int((xmin - 8) * w / 1000)), max(0, int((ymin - 8) * h / 1000))
            x2, y2 = min(w, int((xmax + 8) * w / 1000)), min(h, int((ymax + 8) * h / 1000))
            if x2 - x1 < 12 or y2 - y1 < 12:
                return None
            crop = rgb.crop((x1, y1, x2, y2))
            crop.thumbnail((480, 480))
            fname = f"{prefix}.png"
            out_p = QUICK_IMG_DIR / fname
            crop.save(out_p, format="PNG")
        return {
            "kind": "local_crop",
            "filename": fname,
            "local_path": str(out_p),
            "url": f"/api/v1/quick-quote/img/{fname}",
            "mime": "image/png",
        }
    except Exception:
        return None


def _active_priced(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        r for r in (rows or [])
        if float(r.get("unit_cost_cny") or 0) > 0 and not re.search(r"停用|作废|不要", str(r.get("item_name") or ""))
    ]


def _pick_driver_by_power(rows: list[dict[str, Any]], power_w: float | None) -> dict[str, Any] | None:
    priced = _active_priced(rows)
    if not priced:
        return None
    pw = float(power_w or 15.0)

    def score(r: dict[str, Any]) -> tuple[int, float]:
        txt = f"{r.get('item_name', '')} {r.get('spec', '')}"
        m_rng = re.search(r"(\d+(?:\.\d+)?)\s*[-–~]\s*(\d+(?:\.\d+)?)\s*W", txt, re.I)
        if m_rng:
            lo, hi = float(m_rng.group(1)), float(m_rng.group(2))
            return (0 if lo <= pw <= hi else 1, abs(((lo + hi) / 2.0) - pw))
        m_one = re.search(r"(\d+(?:\.\d+)?)\s*W\b", txt, re.I)
        if m_one:
            w = float(m_one.group(1))
            return (0 if abs(w - pw) <= 5 else 1, abs(w - pw))
        return (2, 50.0)

    return sorted(priced, key=score)[0]


def _pick_led_by_power_and_cct(rows: list[dict[str, Any]], power_w: float | None, cct: str) -> dict[str, Any] | None:
    priced = _active_priced(rows)
    if not priced:
        return None
    pw = float(power_w or 12.0)
    cct_tok = str(cct or "").strip().lower()

    def score(r: dict[str, Any]) -> tuple[int, int, float]:
        txt = f"{r.get('item_name', '')} {r.get('spec', '')}"
        cct_miss = 0 if (not cct_tok or cct_tok in txt.lower()) else 1
        m_rng = re.search(r"(\d+(?:\.\d+)?)\s*[-–~]\s*(\d+(?:\.\d+)?)\s*W", txt, re.I)
        if m_rng:
            lo, hi = float(m_rng.group(1)), float(m_rng.group(2))
            return (cct_miss, 0 if lo <= pw <= hi else 1, abs(((lo + hi) / 2.0) - pw))
        m_one = re.search(r"(\d+(?:\.\d+)?)\s*W\b", txt, re.I)
        if m_one:
            w = float(m_one.group(1))
            return (cct_miss, 0 if abs(w - pw) <= 4 else 1, abs(w - pw))
        return (cct_miss, 2, 50.0)

    return sorted(priced, key=score)[0]


def match_chip_and_driver(
    power_w: float | None, cob_compat: str, led_q: str, drv_q: str, cct: str, dimming: str,
) -> dict[str, Any]:
    """Match active priced LED chip and driver from synced Yifei components."""
    led_row: dict[str, Any] | None = None
    brand_q = re.sub(r"(?:\b\d{4}k\b|cob|芯片|灯珠|led)", " ", led_q or "", flags=re.I)
    brand_q = re.sub(r"\s+", " ", brand_q).strip()
    seen_q: list[str] = []
    for q in [brand_q, (led_q or "").strip()]:
        if q and q not in seen_q:
            seen_q.append(q)
    for q in seen_q:
        led_row = _pick_led_by_power_and_cct(search_components("led", q, limit=50), power_w, cct)
        if led_row:
            break
    if not led_row and cob_compat:
        c0 = cob_compat.split("/")[0].strip()
        if c0:
            led_row = _pick_led_by_power_and_cct(search_components("led", c0, limit=25), power_w, cct)

    drv_row: dict[str, Any] | None = None
    dq = f"{drv_q} {dimming}".strip()
    if dq:
        drv_row = _pick_driver_by_power(search_components("driver", dq, limit=20), power_w)
    if not drv_row and drv_q.strip():
        drv_row = _pick_driver_by_power(search_components("driver", drv_q.strip(), limit=20), power_w)
    if not drv_row:
        fake_led = dict(led_row or {})
        if power_w:
            fake_led["spec"] = f"{power_w}W {fake_led.get('spec', '')}"
        drv_row, _ = recommend_driver(fake_led, dimming)

    return {
        "chip_code": str((led_row or {}).get("item_code") or ""),
        "chip_name": str((led_row or {}).get("item_name") or ""),
        "chip_rmb": round(float((led_row or {}).get("unit_cost_cny") or 0), 2),
        "driver_code": str((drv_row or {}).get("item_code") or ""),
        "driver_name": str((drv_row or {}).get("item_name") or ""),
        "driver_rmb": round(float((drv_row or {}).get("unit_cost_cny") or 0), 2),
    }


def recalc_line_costs(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Sum kit + chip + driver + misc RMB into line purchase_price and sync specs."""
    out = []
    for ln in lines:
        item = dict(ln)
        cb = dict(item.get("cost_breakdown") or {})
        kit = round(max(0.0, float(cb.get("kit_rmb") or 0)), 2)
        chip = round(max(0.0, float(cb.get("chip_rmb") or 0)), 2)
        drv = round(max(0.0, float(cb.get("driver_rmb") or 0)), 2)
        misc = round(max(0.0, float(cb.get("misc_rmb") or 0)), 2)
        total = round(kit + chip + drv + misc, 2)
        cb.update({"kit_rmb": kit, "chip_rmb": chip, "driver_rmb": drv, "misc_rmb": misc})
        item["cost_breakdown"] = cb
        if total > 0:
            item["purchase_price"] = total
            item["price_currency"] = "CNY"
            item["price_valid_status"] = "valid"
        sp = dict(item.get("specs") or {})
        if cb.get("chip_name"):
            sp["chip"] = cb["chip_name"]
        if cb.get("driver_name"):
            sp["driver"] = cb["driver_name"]
        item["specs"] = sp
        out.append(item)
    return out


async def load_rules_and_customer(
    actor: str, *, customer_id: int | None, customer_code: str, customer_name: str, parsed_cust: str,
) -> tuple[dict[str, Any], dict[str, Any], str]:
    """Resolve Guangzhou CRM customer summary and quote rules."""
    cust: dict[str, Any] = {"id": customer_id, "code": customer_code, "name": customer_name or parsed_cust, "level": "P3", "currency": "USD"}
    b_actor = resolve_bridge_actor(actor) if is_bridge_configured() else "qiulei"
    q_key = (customer_code or customer_name or parsed_cust or "").strip()
    if is_bridge_configured() and q_key and not customer_id:
        try:
            cres = await gz_search_customers(b_actor, q=q_key, limit=3)
            hit = ((cres.get("data") or {}).get("items") or (cres.get("data") or {}).get("customers") or [])[:1]
            if hit:
                c0 = hit[0]
                cust.update({"id": c0.get("id"), "code": c0.get("code") or customer_code, "name": c0.get("name") or cust["name"],
                             "level": c0.get("level") or c0.get("grade") or "P3", "currency": c0.get("currency") or "USD"})
        except Exception:
            pass
    rules: dict[str, Any] = {}
    if is_bridge_configured():
        try:
            rres = await gz_get_quote_rules(b_actor, customer_id=str(cust.get("id") or ""))
            rules = rres.get("data") or {}
        except Exception:
            rules = {}
    if not rules:
        pf = get_policy_and_fx()
        rules = {"exchange_rates": {"USD": pf["usd_rate"], "EUR": pf["eur_rate"], "version": pf["fx_version"]},
                 "price_templates": [pf["policy"]]}
    return cust, rules, b_actor
