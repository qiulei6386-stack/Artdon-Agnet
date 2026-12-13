"""PostgreSQL persistence helpers for Stage 3 sourcing candidates & Product Data Cards."""
from __future__ import annotations

import json
import uuid
from typing import Any

from .db import pool


def _json_cols(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    if out.get("match_score") is not None:
        out["match_score"] = float(out["match_score"])
    if out.get("purchase_price") is not None:
        out["purchase_price"] = float(out["purchase_price"])
    return out


def list_task_candidates(task_id: int) -> list[dict[str, Any]]:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT * FROM wf_sourcing_candidates
               WHERE task_id = %s
               ORDER BY selected DESC, match_score DESC, sort_order ASC, id ASC""",
            (task_id,),
        )
        return [_json_cols(r) for r in cur.fetchall()]


def get_candidate(cand_id: int) -> dict[str, Any] | None:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM wf_sourcing_candidates WHERE id = %s", (cand_id,))
        row = cur.fetchone()
    return _json_cols(row) if row else None


def replace_task_candidates(task_id: int, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Replace AI-generated candidates for a task while preserving manual additions."""
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM wf_sourcing_candidates WHERE task_id = %s AND match_tier <> 'manual'", (task_id,))
        for idx, it in enumerate(items, start=1):
            cur.execute(
                """INSERT INTO wf_sourcing_candidates (
                       task_id, temp_product_id, supplier_code, supplier_name, supplier_model, product_name,
                       source_doc_id, source_version_id, source_title, source_location, data_version,
                       match_tier, match_score, hard_checks_json, differences_json, recommendation_reason,
                       specs_json, images_json, purchase_price, price_currency, tax_note, moq, lead_time_days,
                       price_valid_until, price_valid_status, review_status, selected, sort_order
                   ) VALUES (
                       %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s,
                       %s::jsonb,%s::jsonb,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s
                   )""",
                (
                    task_id,
                    str(it.get("temp_product_id") or f"TMP-{uuid.uuid4().hex[:8].upper()}")[:64],
                    str(it.get("supplier_code") or "")[:64],
                    str(it.get("supplier_name") or "")[:120],
                    str(it.get("supplier_model") or "")[:120],
                    str(it.get("product_name") or "")[:240],
                    str(it.get("source_doc_id") or "")[:64],
                    str(it.get("source_version_id") or "")[:64],
                    str(it.get("source_title") or "")[:240],
                    str(it.get("source_location") or "")[:180],
                    str(it.get("data_version") or "v1")[:32],
                    str(it.get("match_tier") or "near_match"),
                    float(it.get("match_score") or 0),
                    json.dumps(it.get("hard_checks_json") or [], ensure_ascii=False),
                    json.dumps(it.get("differences_json") or [], ensure_ascii=False),
                    str(it.get("recommendation_reason") or "")[:600],
                    json.dumps(it.get("specs_json") or {}, ensure_ascii=False),
                    json.dumps(it.get("images_json") or [], ensure_ascii=False),
                    it.get("purchase_price"),
                    str(it.get("price_currency") or "CNY")[:12],
                    str(it.get("tax_note") or "")[:120],
                    it.get("moq"),
                    str(it.get("lead_time_days") or "")[:60],
                    str(it.get("price_valid_until") or "")[:32],
                    str(it.get("price_valid_status") or "unverified")[:32],
                    str(it.get("review_status") or "candidate")[:32],
                    bool(it.get("selected", False)),
                    int(it.get("sort_order") or idx),
                ),
            )
        conn.commit()
    return list_task_candidates(task_id)


def add_manual_candidate(task_id: int, data: dict[str, Any]) -> dict[str, Any]:
    temp_id = str(data.get("temp_product_id") or f"TMP-MAN-{uuid.uuid4().hex[:6].upper()}")[:64]
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            """INSERT INTO wf_sourcing_candidates (
                   task_id, temp_product_id, supplier_code, supplier_name, supplier_model, product_name,
                   source_title, source_location, match_tier, match_score,
                   hard_checks_json, differences_json, recommendation_reason,
                   specs_json, images_json, purchase_price, price_currency, tax_note, moq, lead_time_days,
                   price_valid_until, price_valid_status, review_status, selected, sort_order
               ) VALUES (
                   %s,%s,%s,%s,%s,%s,%s,%s,'manual',%s,%s::jsonb,%s::jsonb,%s,
                   %s::jsonb,%s::jsonb,%s,%s,%s,%s,%s,%s,%s,'manual_added',%s,999
               ) RETURNING id""",
            (
                task_id, temp_id,
                str(data.get("supplier_code") or "MANUAL")[:64],
                str(data.get("supplier_name") or "人工补充供应商")[:120],
                str(data.get("supplier_model") or "")[:120],
                str(data.get("product_name") or "")[:240],
                str(data.get("source_title") or "人工录入候选")[:240],
                str(data.get("source_location") or "人工添加")[:180],
                float(data.get("match_score") or 75),
                json.dumps(data.get("hard_checks_json") or [], ensure_ascii=False),
                json.dumps(data.get("differences_json") or [], ensure_ascii=False),
                str(data.get("recommendation_reason") or "人工补充候选产品")[:600],
                json.dumps(data.get("specs_json") or {}, ensure_ascii=False),
                json.dumps(data.get("images_json") or [], ensure_ascii=False),
                data.get("purchase_price"),
                str(data.get("price_currency") or "CNY")[:12],
                str(data.get("tax_note") or "")[:120],
                data.get("moq"),
                str(data.get("lead_time_days") or "")[:60],
                str(data.get("price_valid_until") or "")[:32],
                str(data.get("price_valid_status") or "unverified")[:32],
                bool(data.get("selected", True)),
            ),
        )
        cid = int(cur.fetchone()["id"])
        conn.commit()
    return get_candidate(cid) or {}


def update_candidate(cand_id: int, patch: dict[str, Any]) -> dict[str, Any] | None:
    allowed_scalar = {
        "supplier_code", "supplier_name", "supplier_model", "product_name", "source_location",
        "match_tier", "match_score", "recommendation_reason", "purchase_price", "price_currency",
        "tax_note", "moq", "lead_time_days", "price_valid_until", "price_valid_status",
        "review_status", "selected",
    }
    allowed_json = {"hard_checks_json", "differences_json", "specs_json", "images_json", "data_card_json"}
    sets: list[str] = []
    params: list[Any] = []
    for k, v in patch.items():
        if k in allowed_scalar:
            sets.append(f"{k} = %s")
            params.append(v)
        elif k in allowed_json:
            sets.append(f"{k} = %s::jsonb")
            params.append(json.dumps(v, ensure_ascii=False))
    if not sets:
        return get_candidate(cand_id)
    sets.append("updated_at = NOW()")
    params.append(cand_id)
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(f"UPDATE wf_sourcing_candidates SET {', '.join(sets)} WHERE id = %s", params)
        conn.commit()
    return get_candidate(cand_id)


def delete_candidate(cand_id: int) -> bool:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM wf_sourcing_candidates WHERE id = %s RETURNING id", (cand_id,))
        ok = cur.fetchone() is not None
        conn.commit()
    return ok


def save_candidate_data_cards(task_id: int, cards_by_id: dict[int, dict[str, Any]]) -> None:
    with pool.connection() as conn, conn.cursor() as cur:
        for cid, card in cards_by_id.items():
            cur.execute(
                "UPDATE wf_sourcing_candidates SET data_card_json=%s::jsonb, review_status='data_ready', updated_at=NOW() WHERE id=%s AND task_id=%s",
                (json.dumps(card, ensure_ascii=False), cid, task_id),
            )
        conn.commit()
