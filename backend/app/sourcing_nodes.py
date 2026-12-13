"""Stage 2 & Stage 3 Orchestrator node handlers (search, matching, product data)."""
from __future__ import annotations

import time
from typing import Any

from .gz_bridge_client import (
    build_supplier_query_from_req,
    gz_search_customers,
    is_bridge_configured,
    resolve_bridge_actor,
)
from .gz_third_party_lookup import smart_search_suppliers
from .sourcing_matcher import run_matching_pipeline
from .sourcing_store import list_task_candidates, save_candidate_data_cards


async def run_product_search(task: dict[str, Any], _node: dict[str, Any], ctx: dict[str, Any], _snap: dict[str, Any]) -> dict[str, Any]:
    if not is_bridge_configured():
        return {
            "output": {"stage_status": "bridge_not_configured", "message": "广州安全桥接未配置，无法执行跨服检索"},
            "model_res": {"provider": "gz-bridge", "model": "novlight-v1", "latency_ms": 0, "tokens_in": 0, "tokens_out": 0, "thoughts_tokens": 0, "cost_usd": 0.0},
        }
    t0 = time.monotonic()
    actor = resolve_bridge_actor(task.get("created_by") or "")
    req_json = ctx.get("requirements") or ctx.get("requirement") or {}
    cust_q = str(req_json.get("customer_name") or ctx.get("customer_name") or task.get("customer_name") or "").strip()

    crm_matches: list[dict[str, Any]] = []
    if cust_q:
        crm_res = await gz_search_customers(actor, q=cust_q, limit=5)
        crm_matches = (crm_res.get("data") or {}).get("items") or []
    ctx["gz_crm_candidates"] = crm_matches

    sq = build_supplier_query_from_req(req_json, task.get("input_text") or "")
    sdata = await smart_search_suppliers(actor, q=sq.get("q") or "", params=sq.get("params") or {}, limit=int(sq.get("limit") or 8))
    docs = sdata.get("docs") or []
    cat_prods = sdata.get("catalog_products") or []
    norm_prods = sdata.get("normalized_products") or []
    ctx["gz_supplier_search"] = {
        "query": sq,
        "total_matched": int(sdata.get("total_matched") or 0),
        "relaxed_fallback": bool(sdata.get("relaxed_fallback")),
        "catalog_products": cat_prods,
        "normalized_products": norm_prods,
        "docs": [
            {
                "document_id": d.get("document_id"),
                "version_id": d.get("version_id"),
                "title": d.get("title"),
                "supplier_code": d.get("supplier_code"),
                "supplier_name": d.get("supplier_name"),
                "match_label": d.get("match_label"),
                "param_hits_count": len(d.get("param_values") or []),
                "preview_assets": (d.get("preview_assets") or [])[:4],
            }
            for d in docs
        ],
    }
    ms = int((time.monotonic() - t0) * 1000)
    return {
        "output": {
            "crm_matches": [{"id": c.get("id"), "code": c.get("code"), "name": c.get("name"), "level": c.get("level"), "owner_name": c.get("owner_name")} for c in crm_matches],
            "supplier_query": sq,
            "total_matched": int(sdata.get("total_matched") or 0),
            "catalog_count": len(norm_prods),
            "relaxed_fallback": bool(sdata.get("relaxed_fallback")),
            "price_hidden": bool(sdata.get("price_hidden")),
            "top_products": norm_prods[:8],
            "top_docs": ctx["gz_supplier_search"]["docs"],
        },
        "model_res": {"provider": "gz-bridge", "model": "novlight-v1", "latency_ms": ms, "tokens_in": 0, "tokens_out": 0, "thoughts_tokens": 0, "cost_usd": 0.0},
    }


async def run_product_matching(task: dict[str, Any], node: dict[str, Any], ctx: dict[str, Any], snap: dict[str, Any]) -> dict[str, Any]:
    return await run_matching_pipeline(task, node, ctx, snap)


async def run_product_data(task: dict[str, Any], _node: dict[str, Any], ctx: dict[str, Any], _snap: dict[str, Any]) -> dict[str, Any]:
    """Assemble structured Section 11 Product Data Cards for confirmed candidates."""
    all_cands = list_task_candidates(task["id"])
    chosen = [c for c in all_cands if c.get("selected")]
    if not chosen and all_cands:
        chosen = [all_cands[0]]

    cards: list[dict[str, Any]] = []
    cards_by_id: dict[int, dict[str, Any]] = {}
    for c in chosen:
        imgs = [
            {**im, "proxy_url": f"/api/v1/gz-bridge/suppliers/assets/{im['version_id']}/{im['asset_kind']}/{im['asset_slot']}"}
            for im in (c.get("images_json") or []) if im.get("version_id") and im.get("asset_slot")
        ]
        warnings: list[str] = []
        if c.get("purchase_price") is None:
            warnings.append("缺失有效采购价格，需报价前核价")
        if c.get("price_valid_status") == "expired":
            warnings.append("报价有效期已过，不可直接作为自动报价依据")
        elif c.get("price_valid_status") == "unverified":
            warnings.append("原文档未标注报价截止日期，报价前请复核")
        if not imgs:
            warnings.append("未提取到对应产品图片")

        card = {
            "candidate_id": c["id"],
            "temp_product_id": c["temp_product_id"],
            "supplier_code": c["supplier_code"],
            "supplier_name": c["supplier_name"],
            "supplier_model": c["supplier_model"],
            "product_name": c["product_name"],
            "specs": c["specs_json"],
            "images": imgs,
            "purchase_price": c["purchase_price"],
            "price_currency": c["price_currency"],
            "tax_note": c["tax_note"],
            "moq": c["moq"],
            "lead_time_days": c["lead_time_days"],
            "price_valid_until": c["price_valid_until"],
            "price_valid_status": c["price_valid_status"],
            "source_doc_id": c["source_doc_id"],
            "source_version_id": c["source_version_id"],
            "source_title": c["source_title"],
            "source_location": c["source_location"],
            "data_version": c["data_version"],
            "review_status": "ready_for_quotation" if c.get("purchase_price") and c.get("price_valid_status") != "expired" else "needs_price_check",
            "differences": c["differences_json"],
            "warnings": warnings,
            "quotation_ready": bool(c.get("purchase_price") and c.get("price_valid_status") != "expired"),
        }
        cards.append(card)
        cards_by_id[c["id"]] = card

    if cards_by_id:
        save_candidate_data_cards(task["id"], cards_by_id)
    ctx["product_data_cards"] = cards
    return {
        "output": {
            "cards_count": len(cards),
            "quotation_ready_count": sum(1 for cd in cards if cd["quotation_ready"]),
            "cards": cards,
        },
        "model_res": {"provider": "gz-bridge", "model": "product-data-v1", "latency_ms": 5, "tokens_in": 0, "tokens_out": 0, "thoughts_tokens": 0, "cost_usd": 0.0},
    }


SOURCING_HANDLERS = {
    "product_search": run_product_search,
    "product_matching": run_product_matching,
    "product_data": run_product_data,
}
