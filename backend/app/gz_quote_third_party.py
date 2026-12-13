"""Third-party Guangzhou catalog & DINOv2 visual promotion for the 3-column quote workbench."""
from __future__ import annotations

import asyncio
import base64
import io
from typing import Any

from PIL import Image

from .gz_bridge_client import (
    gz_visual_search_suppliers,
    is_bridge_configured,
    resolve_bridge_actor,
)
from .gz_quote_engine import calculate_gz_quote
from .gz_quote_store import find_bom
from .gz_quote_visual import encode_query_image, is_visual_ready
from .gz_third_party_lookup import extract_model_tokens, lookup_gz_catalog_and_bom, normalize_catalog_product


def _tp_image_url(image_id: Any) -> str:
    iid = str(image_id or "").strip()
    return f"/api/v1/gz-quotes/third-party-image/{iid}" if iid else ""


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
    img_url = str(tp.get("image_url") or _tp_image_url(tp.get("matched_image_id") or tp.get("primary_image_id")))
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
        "image_url": img_url,
        "is_third_party": True,
        "supplier_name": sup_name,
        "supplier_code": str(tp.get("supplier_code") or "").strip(),
        "source_loc_label": loc_label,
        "source_doc_title": doc_title,
        "rows_json": [row],
    }


async def visual_search_third_party(
    user_or_owner: dict[str, Any] | str,
    image_bytes: bytes,
    *,
    bbox: list[float] | None = None,
    limit: int = 8,
) -> dict[str, Any]:
    """Match an image against Guangzhou third-party product photos via DINOv2 feature vectors."""
    if not image_bytes or not is_bridge_configured():
        return {"hits": [], "total_indexed": 0}
    actor = resolve_bridge_actor(user_or_owner)
    if bbox is None:
        try:
            with Image.open(io.BytesIO(image_bytes)) as im:
                w, h = im.size
            if w > h * 2.0 and h > 0:
                bbox = [0.0, 0.0, min(1000.0, round(1000.0 * h * 1.25 / w, 1)), 1000.0]
        except Exception:
            pass
    payload: dict[str, Any] = {"limit": max(1, min(12, int(limit)))}
    q_vec = encode_query_image(image_bytes, bbox) if is_visual_ready() else None
    if q_vec is not None:
        payload["vec_b64"] = base64.b64encode(q_vec.astype("<f4").tobytes()).decode("ascii")
    else:
        if len(image_bytes) > 4_000_000:
            return {"hits": [], "total_indexed": 0}
        payload["image_base64"] = base64.b64encode(image_bytes).decode("ascii")
    resp = await asyncio.wait_for(gz_visual_search_suppliers(actor, payload), timeout=12.0)
    data = resp.get("data") if isinstance(resp.get("data"), dict) else resp
    hits: list[dict[str, Any]] = []
    for m in (data.get("matches") or []):
        np = normalize_catalog_product(m)
        img_id = str(m.get("matchedImageId") or m.get("primaryImageId") or "").strip()
        np["visual_score"] = round(max(0.0, min(1.0, float(m.get("visualScore") or 0.0))) * 100.0, 1)
        np["matched_image_id"] = img_id
        np["image_url"] = _tp_image_url(img_id)
        hits.append(np)
    return {"hits": hits, "total_indexed": int(data.get("total_indexed") or len(hits))}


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
    tp["image_url"] = _tp_image_url(tp.get("primary_image_id"))
    return third_party_to_virtual_bom(tp), tp


def _build_tp_query(res: dict[str, Any], extra_text: str) -> str:
    p = res.get("parsed") or {}
    ai_sum = str((res.get("ai_analysis") or {}).get("summary") or "").strip()
    if ai_sum.startswith("已识别：通用"):
        ai_sum = ""
    codes = " ".join(str(c or "").strip() for c in (p.get("model_codes") or []) if str(c or "").strip())
    parts = [codes, p.get("model_code"), p.get("notes"), ai_sum, p.get("series_name"), extra_text]
    raw = " ".join(str(x or "").strip() for x in parts if str(x or "").strip())
    if not extract_model_tokens(raw):
        extra_specs = [
            f"{p.get('cutout_mm')}mm" if p.get("cutout_mm") else "",
            f"{p.get('power_w')}W" if p.get("power_w") else "",
            str(p.get("fixture_type") or ""),
        ]
        raw = " ".join(x for x in [raw] + extra_specs if x).strip()
    return raw


def _merge_hits(text_hits: list[dict[str, Any]], vis_hits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    vis_by_key = {str(h.get("id") or h.get("supplier_model")): h for h in vis_hits}
    merged: list[dict[str, Any]] = []
    seen: set[str] = set()
    for h in text_hits:
        k = str(h.get("id") or h.get("supplier_model"))
        v = vis_by_key.get(k)
        item = dict(h)
        if v and v.get("visual_score") is not None:
            item["visual_score"] = v["visual_score"]
        item["image_url"] = str((v or {}).get("image_url") or _tp_image_url(h.get("primary_image_id")))
        seen.add(k)
        merged.append(item)
    for h in vis_hits:
        k = str(h.get("id") or h.get("supplier_model"))
        if k not in seen:
            seen.add(k)
            merged.append(dict(h))
    return merged[:8]


async def enrich_parse_with_third_party(
    res: dict[str, Any], user: dict[str, Any], extra_text: str = "", image_bytes: bytes | None = None,
) -> dict[str, Any]:
    """Attach Guangzhou text & visual third-party hits and promote exact or higher-similarity matches."""
    q_txt = _build_tp_query(res, extra_text)
    text_hits: list[dict[str, Any]] = []
    if q_txt:
        text_hits = (await lookup_gz_catalog_and_bom(user, q_txt, limit=8)).get("third_party_products") or []

    vis_hits, total_vis = [], 0
    if image_bytes:
        try:
            vis_res = await visual_search_third_party(user, image_bytes, bbox=res.get("photo_bbox"), limit=8)
            vis_hits = vis_res.get("hits") or []
            total_vis = int(vis_res.get("total_indexed") or 0)
        except Exception:
            vis_hits = []

    merged = _merge_hits(text_hits, vis_hits)
    res["third_party_hits"] = merged

    q_tokens = [m.upper() for m in extract_model_tokens(q_txt)]
    by_mod = {str(tp.get("supplier_model") or "").upper(): tp for tp in merged}
    exact_tp = next((by_mod[m] for m in q_tokens if m in by_mod), None)
    bom_src = str((res.get("match_info") or {}).get("source") or "")
    own_vis = float((((res.get("bom_candidates") or [{}])[0]).get("visual_score") if res.get("bom_candidates") else 0.0) or 0.0)
    best_vis = vis_hits[0] if vis_hits else None

    if bom_src == "model_exact":
        return res

    chosen: dict[str, Any] | None = None
    match_kind = "third_party_exact"
    if exact_tp:
        chosen = exact_tp
    elif best_vis and float(best_vis.get("visual_score") or 0.0) >= 55.0 and (not res.get("bom") or float(best_vis["visual_score"]) > own_vis):
        chosen = best_vis
        match_kind = "third_party_visual"
    elif merged and not res.get("bom"):
        chosen = merged[0]

    if not chosen:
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
    if match_kind == "third_party_visual":
        lbl = f"广州第三方图库视觉命中 ({chosen['visual_score']}% · {chosen.get('supplier_name') or '供应商'} {chosen.get('supplier_model')})"
        det = f"采购价 {price_txt} · 第三方图库 {total_vis} 张比对（自有图库最高 {own_vis}%）· {src_txt}"
    else:
        lbl = f"广州第三方资料库精确命中（{chosen.get('supplier_name') or '供应商'} · {chosen.get('supplier_model')}）"
        det = f"采购价 {price_txt} · 来源：{src_txt or '结构化目录'}"

    res.update({
        "bom": {**vbom, "rows": vbom["rows_json"]},
        "calc": calc,
        "specs": calc["specs"],
        "dimensions": calc["dimensions"],
        "led": led,
        "driver": drv,
        "optic": opt,
        "connector": conn,
        "match_info": {"source": match_kind, "label": lbl, "detail": det},
    })
    return res
