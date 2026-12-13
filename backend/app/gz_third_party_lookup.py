"""Shared live Guangzhou Supplier Document Center & ERP BOM lookup helpers (all <= 230 lines)."""
from __future__ import annotations

import asyncio
import re
from typing import Any

from .gz_bridge_client import (
    gz_health,
    gz_search_suppliers,
    is_bridge_configured,
    resolve_bridge_actor,
)
from .gz_quote_store import find_bom

_UNIT_MODEL_RE = re.compile(r"^\d+(?:K|W|MM|LM|PCS|V|VA|MA|HZ|DEG|DALI|RGBW?)$", re.I)
_NOISE_CODE_RE = re.compile(r"^(?:CRI|RA|IP|PF|CCT|USD|EUR|CNY|RMB|LED|COB|SMD|DALI|DIM|RGBW?|AC|DC|EXW|FOB|CIF|MOQ|BOM)\d*$", re.I)
_MODEL_ALNUM_RE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{1,6}[-_.]?\d{3,6}[A-Za-z0-9-]{0,4}(?![A-Za-z0-9])")
_MODEL_DOT_RE = re.compile(r"(?<!\d)\d{2}\.\d{4,6}(?!\d)")
_PRELOOKUP_RE = re.compile(
    r"供应商|资料库|资料中心|第三方|型号|报价|采购价|单价|多少钱|能不能找到|找得到|找不到|"
    r"射灯|筒灯|轨道灯|洗墙|线形|灯具|开孔|瑞象|锐象|瑞耐|明装|嵌入|BOM|bom",
    re.I,
)
_SUP_CACHE: dict[str, Any] = {
    "ts": 0.0,
    "data": {"connected": False, "supplier_docs": 0, "supplier_products": 0, "supplier_variants": 0, "supplier_prices": 0, "param_values": 0},
}


async def cached_supplier_bridge(user: dict[str, Any]) -> dict[str, Any]:
    """Read Guangzhou supplier catalog & doc counts with a 60s TTL cache."""
    import time
    if not is_bridge_configured():
        return dict(_SUP_CACHE["data"])
    now = time.time()
    if now - float(_SUP_CACHE["ts"]) < 60.0 and _SUP_CACHE["data"].get("connected"):
        return dict(_SUP_CACHE["data"])
    try:
        h = await gz_health(resolve_bridge_actor(user))
        hd = h.get("data") or h
        c = hd.get("counts") or {}
        _SUP_CACHE["data"] = {
            "connected": bool(hd.get("ok")),
            "supplier_docs": int(c.get("supplier_docs") or 0),
            "supplier_products": int(c.get("supplier_products") or 0),
            "supplier_variants": int(c.get("supplier_variants") or 0),
            "supplier_prices": int(c.get("supplier_prices") or 0),
            "param_values": int(c.get("param_values") or 0),
        }
        _SUP_CACHE["ts"] = now
    except Exception:
        pass
    return dict(_SUP_CACHE["data"])


def extract_model_tokens(text: str) -> list[str]:
    """Extract luminaire model tokens such as LZ71003, LZ71005, 52.08516, AR-7501."""
    s = str(text or "")
    out: list[str] = []
    seen: set[str] = set()
    for pat in (_MODEL_DOT_RE, _MODEL_ALNUM_RE):
        for m in pat.finditer(s):
            tok = m.group(0).strip()
            if _UNIT_MODEL_RE.match(tok) or _NOISE_CODE_RE.match(tok):
                continue
            key = tok.upper()
            if key not in seen:
                seen.add(key)
                out.append(tok)
                if len(out) >= 6:
                    return out
    return out


def should_prelookup_gz(text: str) -> bool:
    """True when chat text references a model code or lighting/supplier/pricing terms."""
    s = str(text or "").strip()
    return bool(s and (extract_model_tokens(s) or _PRELOOKUP_RE.search(s)))


def _first_float(val: Any) -> float | None:
    if isinstance(val, (int, float)):
        return float(val)
    m = re.search(r"-?\d+(?:\.\d+)?", str(val or ""))
    return float(m.group(0)) if m else None


def normalize_catalog_product(p: dict[str, Any]) -> dict[str, Any]:
    """Normalize Guangzhou DocumentsCatalogRead product payload into uniform snake_case."""
    pr = p.get("powerRange")
    p_w: float | None = None
    p_lbl = ""
    if isinstance(pr, list) and pr:
        lo, hi = _first_float(pr[0]), _first_float(pr[-1])
        p_w = lo
        if lo is not None:
            p_lbl = f"{lo:g}W" if hi is None or abs(hi - lo) < 1e-6 else f"{lo:g}-{hi:g}W"
    if p_w is None:
        m = re.search(r"(\d+(?:\.\d+)?)\s*W\b", str(p.get("productName") or ""), re.I)
        if m:
            p_w = float(m.group(1))
            p_lbl = f"{p_w:g}W"
    cut = str(p.get("cutout") or "").strip()
    return {
        "id": str(p.get("id") or ""),
        "supplier_code": str(p.get("supplierCode") or ""),
        "supplier_name": str(p.get("supplierName") or ""),
        "supplier_model": str(p.get("supplierModel") or ""),
        "product_name": str(p.get("productName") or ""),
        "series_name": str(p.get("seriesName") or ""),
        "review_status": str(p.get("reviewStatus") or ""),
        "power_range": pr if isinstance(pr, list) else None,
        "power_w": p_w,
        "power_label": p_lbl,
        "cutout": cut,
        "cutout_mm": _first_float(cut),
        "outer_size": str(p.get("outerSizeLabel") or "").strip(),
        "beam_deg": str(p.get("beamDeg") or "").strip(),
        "cct": str(p.get("cct") or "").strip(),
        "cri": str(p.get("cri") or "").strip(),
        "ip_rating": str(p.get("ipRating") or "").strip(),
        "mount_type": str(p.get("mountType") or "").strip(),
        "min_price": _first_float(p.get("minPrice")),
        "max_price": _first_float(p.get("maxPrice")),
        "currency": str(p.get("currency") or "CNY"),
        "variant_count": int(p.get("variantCount") or 0),
        "source_doc_id": str(p.get("primaryQuoteDocId") or p.get("primarySpecDocId") or ""),
        "source_version_id": str(p.get("primaryQuoteVersionId") or p.get("primarySpecVersionId") or ""),
        "source_doc_title": str(p.get("sourceDocTitle") or ""),
        "source_loc_label": str(p.get("sourceLocLabel") or ""),
        "primary_image_id": p.get("primaryImageId"),
    }


def _merge_search_results(chunks: list[dict[str, Any]], limit: int) -> dict[str, Any]:
    docs_map: dict[str, dict[str, Any]] = {}
    prod_map: dict[str, dict[str, Any]] = {}
    total, relaxed, hidden, trunc = 0, False, False, False
    for res in chunks:
        d = res.get("data") if isinstance(res.get("data"), dict) else res
        if not isinstance(d, dict):
            continue
        total = max(total, int(d.get("total_matched") or 0))
        relaxed = relaxed or bool(d.get("relaxed_fallback"))
        hidden = hidden or bool(d.get("price_hidden"))
        trunc = trunc or bool(d.get("truncated"))
        for doc in d.get("docs") or []:
            k = str(doc.get("version_id") or doc.get("document_id") or len(docs_map))
            docs_map.setdefault(k, doc)
        for p in d.get("catalog_products") or []:
            k = str(p.get("id") or f"{p.get('supplierCode')}:{p.get('supplierModel')}")
            prod_map.setdefault(k, p)
    prods = list(prod_map.values())[:limit]
    return {
        "docs": list(docs_map.values())[:limit],
        "catalog_products": prods,
        "normalized_products": [normalize_catalog_product(p) for p in prods],
        "total_matched": max(total, len(prods)),
        "relaxed_fallback": relaxed,
        "price_hidden": hidden,
        "auto_params": [],
        "truncated": trunc,
    }


def _filter_catalog_fallback(prods: list[dict[str, Any]], q: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    cuts = params.get("cutout_mm") if isinstance(params.get("cutout_mm"), list) else None
    pows = params.get("power_w") if isinstance(params.get("power_w"), list) else None
    if not cuts and (m := re.search(r"(?:开孔|cutout|[φø])\s*(\d+(?:\.\d+)?)\s*(?:mm)?", q, re.I)):
        v = float(m.group(1))
        cuts = [max(1.0, v - 6.0), v + 6.0]
    if not pows and (m := re.search(r"(\d+(?:\.\d+)?)\s*W\b", q, re.I)):
        v = float(m.group(1))
        pows = [max(0.5, v - 4.0), v + 4.0]
    kw_clean = re.sub(r"\d+(?:\.\d+)?\s*(?:mm|W|K|°)\b|[A-Za-z0-9_.-]+", " ", q, flags=re.I)
    kws = [w for w in re.split(r"[\s,，、/+]+", kw_clean.strip()) if len(w) >= 2]
    scored: list[tuple[int, dict[str, Any]]] = []
    for p in prods:
        np = normalize_catalog_product(p)
        blob = " ".join(str(p.get(k) or "") for k in ("supplierName", "supplierModel", "productName", "seriesName", "cutout", "beamDeg"))
        if cuts and np["cutout_mm"] is not None and not (cuts[0] <= np["cutout_mm"] <= cuts[1]):
            continue
        if pows and np["power_w"] is not None and not (pows[0] <= np["power_w"] <= pows[1]):
            continue
        hits = sum(1 for kw in kws if kw.lower() in blob.lower())
        if kws and hits == 0 and not (cuts or pows):
            continue
        scored.append((hits * 10 + (2 if np["min_price"] else 0), p))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [x[1] for x in scored]


async def smart_search_suppliers(
    actor: str, *, q: str = "", params: dict[str, Any] | None = None,
    doc_type: str = "", supplier: str = "all", category: str = "all", limit: int = 8,
) -> dict[str, Any]:
    """Query Guangzhou supplier docs + structured catalog_products with model-token & fallback matching."""
    q_s = str(q or "").strip()
    prm = params or {}
    models = extract_model_tokens(q_s)
    if models:
        resps = await asyncio.gather(*(
            gz_search_suppliers(actor, {"q": m, "doc_type": doc_type, "supplier": supplier, "category": category, "limit": limit})
            for m in models[:4]
        ))
        return _merge_search_results(list(resps), limit)

    raw = await gz_search_suppliers(actor, {"q": q_s, "params": prm, "doc_type": doc_type, "supplier": supplier, "category": category, "limit": limit})
    d = raw.get("data") if isinstance(raw.get("data"), dict) else raw
    if not (d.get("catalog_products") or []) and (len(q_s) > 2 or prm):
        broad = await gz_search_suppliers(actor, {"q": "", "doc_type": doc_type, "supplier": supplier, "category": category, "limit": 20})
        bd = broad.get("data") if isinstance(broad.get("data"), dict) else broad
        matched = _filter_catalog_fallback(bd.get("catalog_products") or [], q_s, prm)[:limit]
        if matched:
            d = dict(d)
            d["catalog_products"] = matched
            if not (d.get("docs") or []):
                d["docs"] = bd.get("docs") or []
            d["relaxed_fallback"] = True
    return _merge_search_results([d], limit)


def catalog_products_to_candidates(
    catalog_products: list[dict[str, Any]], req_item: dict[str, Any], docs_by_ver: dict[str, dict[str, Any]],
    score_fn: Any, resolve_img_fn: Any,
) -> list[dict[str, Any]]:
    """Build deterministic Orchestrator candidates directly from Guangzhou catalog_products."""
    out: list[dict[str, Any]] = []
    q_mods = {m.upper() for m in (req_item.get("_query_models") or [])}
    for idx, p in enumerate(catalog_products, start=1):
        np = normalize_catalog_product(p)
        vid = np["source_version_id"]
        dm = docs_by_ver.get(vid) or {
            "version_id": vid, "document_id": np["source_doc_id"],
            "title": np["source_doc_title"] or np["product_name"],
            "supplier_code": np["supplier_code"], "supplier_name": np["supplier_name"],
            "file_format": "excel", "version_no": 1,
        }
        loc = np["source_loc_label"]
        if (rm := re.search(r"[A-Za-z]+(\d+)$", loc)) and "Row" not in loc:
            loc = f"{loc} (Row {rm.group(1)})"
        cand = {
            "source_version_id": vid, "supplier_code": np["supplier_code"], "supplier_model": np["supplier_model"],
            "product_name": np["product_name"] or np["source_doc_title"], "source_location": loc,
            "purchase_price": np["min_price"], "price_currency": np["currency"],
            "specs": {
                "category": req_item.get("category") or "射灯", "cutout_mm": np["cutout_mm"],
                "dimensions_mm": np["outer_size"], "power_w": np["power_w"], "cct": np["cct"],
                "beam_angle": np["beam_deg"], "mounting": np["mount_type"],
                "config_summary": f"尺寸 {np['outer_size']} · 开孔 {np['cutout']} · 光束角 {np['beam_deg']}",
            },
        }
        imgs = resolve_img_fn(cand, dm) if vid in docs_by_ver else []
        cand["images_json"] = imgs
        scored = score_fn(req_item, cand, dm)
        if np["supplier_model"].upper() in q_mods:
            scored["match_score"] = round(min(99.0, float(scored["match_score"]) + 28.0), 2)
            if scored["match_tier"] != "exact" and not any(h["status"] == "fail" for h in scored["hard_checks_json"]):
                scored["match_tier"] = "exact"
        out.append({
            "temp_product_id": scored["temp_product_id"], "supplier_code": dm.get("supplier_code") or "",
            "supplier_name": dm.get("supplier_name") or np["supplier_name"],
            "supplier_model": np["supplier_model"] or f"MODEL-{idx}",
            "product_name": cand["product_name"], "source_doc_id": dm.get("document_id") or np["source_doc_id"],
            "source_version_id": vid, "source_title": dm.get("title") or np["source_doc_title"],
            "source_location": loc, "data_version": f"v{dm.get('version_no') or 1}",
            "match_tier": scored["match_tier"], "match_score": scored["match_score"],
            "hard_checks_json": scored["hard_checks_json"], "differences_json": scored["differences_json"],
            "recommendation_reason": f"广州供应商索引精确命中（{np['source_loc_label'] or '结构化目录'}）",
            "specs_json": cand["specs"], "images_json": imgs, "purchase_price": scored["purchase_price"],
            "price_currency": np["currency"], "tax_note": "", "moq": None, "lead_time_days": "",
            "price_valid_until": scored["price_valid_until"], "price_valid_status": scored["price_valid_status"],
            "review_status": "candidate", "selected": False,
        })
    return out


async def lookup_gz_catalog_and_bom(user_or_owner: dict[str, Any] | str, query: str, limit: int = 6) -> dict[str, Any]:
    """Query both Guangzhou third-party supplier catalog and Artdon own ERP BOMs in parallel."""
    q_s = str(query or "").strip()
    models = extract_model_tokens(q_s)
    boms: list[dict[str, Any]] = []
    seen_boms: set[str] = set()
    for term in (models + [q_s] if q_s else models):
        _, cands = find_bom(term)
        for b in cands or []:
            m = str(b.get("model") or "")
            if m and m not in seen_boms:
                seen_boms.add(m)
                boms.append({"model": m, "name": b.get("name"), "dimensions": b.get("dimensions"), "cutout": b.get("cutout"), "base_cost_cny": b.get("base_cost_cny")})
                if len(boms) >= 5:
                    break
    sup: dict[str, Any] = {"normalized_products": [], "docs": [], "error": ""}
    if is_bridge_configured():
        try:
            actor = resolve_bridge_actor(user_or_owner)
            sup = await asyncio.wait_for(smart_search_suppliers(actor, q=q_s, limit=limit), timeout=8.0)
        except Exception as exc:
            sup["error"] = str(exc)[:160]
    return {"query": q_s, "models_extracted": models, "third_party_products": sup.get("normalized_products") or [], "docs": (sup.get("docs") or [])[:4], "boms": boms, "error": sup.get("error") or ""}


def format_gz_lookup_for_chat(res: dict[str, Any]) -> str:
    """Render grounded system context for GPT Agent from live Guangzhou catalog + BOM lookup."""
    prods, docs, boms = res.get("third_party_products") or [], res.get("docs") or [], res.get("boms") or []
    lines = [f"[Guangzhou ERP Live Lookup for query='{res.get('query', '')}' — Authoritative Real Data]"]
    if res.get("error"):
        lines.append(f"- Bridge lookup warning: {res['error']}")
    lines.append(f"Third-Party Supplier Catalog Hits ({len(prods)}):")
    for p in prods:
        price = f"¥{p['min_price']:g} {p['currency']}" if p.get("min_price") is not None else "待核价/受限"
        lines.append(
            f"  * 型号={p['supplier_model']} | 供应商={p['supplier_name']}({p['supplier_code']}) | "
            f"名称={p['product_name']} | 功率={p['power_label'] or '—'} | 开孔={p['cutout'] or '—'} | "
            f"尺寸={p['outer_size'] or '—'} | 角度={p['beam_deg'] or '—'} | 采购价={price} | 来源={p['source_doc_title']} {p['source_loc_label']} | 状态={p['review_status']}"
        )
    if not prods and docs:
        lines.append(f"Supplier Docs Matched ({len(docs)}):")
        for d in docs[:3]:
            lines.append(f"  * {d.get('title')} ({d.get('supplier_name')})")
    if boms:
        lines.append(f"Artdon Own ERP BOMs ({len(boms)}):")
        for b in boms[:3]:
            lines.append(f"  * {b['model']} | {b.get('name')} | 尺寸={b.get('dimensions')} | 基准BOM成本=¥{b.get('base_cost_cny')}")
    if not prods and not docs and not boms:
        lines.append("  * 0 hits found in Guangzhou third-party catalog and own BOMs.")
    lines.append("Instructions: Answer ONLY using these verified Guangzhou records for prices/models/specs; tell the user clearly when a model IS found in Guangzhou third-party supplier center (and cite its supplier, specs, RMB purchase price, and source cell).")
    return "\n".join(lines)
