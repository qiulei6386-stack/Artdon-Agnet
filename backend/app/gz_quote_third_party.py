"""Third-party Guangzhou catalog promotion & virtual BOM bridge for the 3-column quote workbench."""
from __future__ import annotations

from typing import Any

from .gz_quote_engine import calculate_gz_quote
from .gz_quote_store import find_bom
from .gz_third_party_lookup import extract_model_tokens, lookup_gz_catalog_and_bom


def third_party_to_virtual_bom(tp: dict[str, Any]) -> dict[str, Any]:
    """Convert a normalized Guangzhou third-party catalog product into a BOM-compatible dict."""
    model = str(tp.get("supplier_model") or "").strip()
    name = str(tp.get("product_name") or model).strip()
    cut_val = tp.get("cutout_mm")
    cut_str = f"{cut_val:g}" if isinstance(cut_val, (int, float)) else str(tp.get("cutout") or "").strip()
    price = float(tp.get("min_price") or 0.0)
    sup_name = str(tp.get("supplier_name") or "广州资料库").strip()
    doc_title = str(tp.get("source_doc_title") or "").strip()
    loc_label = str(tp.get("source_loc_label") or "").strip()
    spec_src = f"{doc_title} {loc_label}".strip() or "广州第三方供应商资料库"
    row = {
        "id": str(tp.get("id") or model),
        "code": model,
        "name": f"第三方整灯采购价（{sup_name}）",
        "spec": spec_src,
        "subtotal": price,
        "slot": "extra",
    }
    return {
        "model": model,
        "name": name,
        "dimensions": str(tp.get("outer_size") or "").strip(),
        "cutout": cut_str,
        "base_cost_cny": round(price, 4),
        "image_url": "",
        "is_third_party": True,
        "supplier_name": sup_name,
        "supplier_code": str(tp.get("supplier_code") or "").strip(),
        "source_loc_label": loc_label,
        "source_doc_title": doc_title,
        "rows_json": [row],
    }


async def resolve_bom_or_third_party(model: str, user: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Find an own ERP BOM first, or fall back to an exact Guangzhou third-party catalog model."""
    bom, _ = find_bom(model)
    if bom:
        return bom, None
    m_clean = str(model or "").strip()
    if not m_clean:
        return None, None
    res = await lookup_gz_catalog_and_bom(user, m_clean, limit=6)
    hits = res.get("third_party_products") or []
    target_u = m_clean.upper()
    tp = next((h for h in hits if str(h.get("supplier_model") or "").upper() == target_u), None)
    if not tp and len(extract_model_tokens(m_clean)) == 1 and hits:
        tp = hits[0]
    if not tp:
        return None, None
    return third_party_to_virtual_bom(tp), tp


def _build_tp_query(res: dict[str, Any], extra_text: str) -> str:
    p = res.get("parsed") or {}
    ai_sum = (res.get("ai_analysis") or {}).get("summary") or ""
    parts = [p.get("model_code"), p.get("notes"), ai_sum, p.get("series_name"), extra_text]
    raw = " ".join(str(x or "").strip() for x in parts if str(x or "").strip())
    if not extract_model_tokens(raw):
        extra_specs = [
            f"{p.get('cutout_mm')}mm" if p.get("cutout_mm") else "",
            f"{p.get('power_w')}W" if p.get("power_w") else "",
            str(p.get("fixture_type") or ""),
        ]
        raw = " ".join(x for x in [raw] + extra_specs if x).strip()
    return raw


async def enrich_parse_with_third_party(res: dict[str, Any], user: dict[str, Any], extra_text: str = "") -> dict[str, Any]:
    """Attach Guangzhou third-party hits and promote exact third-party model matches over weak BOM guesses."""
    q_txt = _build_tp_query(res, extra_text)
    tp_hits: list[dict[str, Any]] = []
    if q_txt:
        tp_hits = (await lookup_gz_catalog_and_bom(user, q_txt, limit=8)).get("third_party_products") or []
    res["third_party_hits"] = tp_hits

    models_in_q = {m.upper() for m in extract_model_tokens(q_txt)}
    exact_tp = next((tp for tp in tp_hits if str(tp.get("supplier_model") or "").upper() in models_in_q), None)
    bom_src = str((res.get("match_info") or {}).get("source") or "")
    chosen = exact_tp or (tp_hits[0] if (tp_hits and not res.get("bom")) else None)
    if not chosen or bom_src == "model_exact":
        return res

    p = res.get("parsed") or {}
    vbom = third_party_to_virtual_bom(chosen)
    specs = dict(res.get("specs") or {})
    if chosen.get("power_label"):
        specs["power"] = chosen["power_label"]
    if vbom.get("cutout"):
        specs["cutout"] = f"Ø{vbom['cutout']} mm"
    for sk, tk in (("beam", "beam_deg"), ("cct", "cct"), ("cri", "cri"), ("ip", "ip_rating")):
        if chosen.get(tk):
            specs[sk] = chosen[tk]

    led = res.get("led") if p.get("led_query") else None
    drv = res.get("driver") if p.get("driver_query") and not p.get("exclude_driver") else None
    opt = res.get("optic") if p.get("optic_query") else None
    conn = res.get("connector") if p.get("connector_query") else None
    calc = calculate_gz_quote(
        vbom,
        led=led,
        driver=drv,
        optic=opt,
        connector=conn,
        exclude_driver=bool(p.get("exclude_driver")),
        qty=int(p.get("qty") or 100),
        currency=str(p.get("currency") or "USD"),
        customer_level=str(p.get("level") or "P3"),
        finish_color=str(specs.get("finish") or "Matt Black"),
        specs=specs,
        dimensions=vbom["dimensions"] or str(res.get("dimensions") or ""),
        moq=int(res.get("moq") or 100),
        notes=str(p.get("notes") or ""),
    )
    price_txt = f"¥{chosen['min_price']:g} {chosen.get('currency') or 'CNY'}" if chosen.get("min_price") is not None else "待核价"
    src_txt = f"{chosen.get('source_doc_title') or ''} {chosen.get('source_loc_label') or ''}".strip()
    res.update({
        "bom": {**vbom, "rows": vbom["rows_json"]},
        "calc": calc,
        "specs": calc["specs"],
        "dimensions": calc["dimensions"],
        "led": led,
        "driver": drv,
        "optic": opt,
        "connector": conn,
        "match_info": {
            "source": "third_party_exact",
            "label": f"广州第三方资料库精确命中（{chosen.get('supplier_name') or '供应商'} · {chosen.get('supplier_model')}）",
            "detail": f"采购价 {price_txt} · 来源：{src_txt or '结构化目录'}",
        },
    })
    return res
