"""PostgreSQL persistence helpers for Stage 4 workflow quotations."""
from __future__ import annotations

import json
import uuid
from typing import Any

from .db import pool

_NUM_COLS = ("fx_rate", "multiplier", "margin_target_pct", "min_margin_pct", "tax_rate_pct", "packaging_fee", "freight_fee", "other_fee", "subtotal", "grand_total", "total_cost_quote", "avg_margin_pct")


def _norm(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    out = dict(row)
    for k in _NUM_COLS:
        if out.get(k) is not None:
            out[k] = float(out[k])
    return out


def create_quotation(data: dict[str, Any]) -> dict[str, Any]:
    uid = str(data.get("quote_uid") or f"QT-{uuid.uuid4().hex[:10].upper()}")
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            """INSERT INTO wf_quotations (
                   quote_uid, quote_number, version, parent_quote_id, task_id,
                   customer_id, customer_code, customer_name, customer_level,
                   currency, fx_rate, fx_version, pricing_mode, multiplier,
                   margin_target_pct, min_margin_pct, tax_rate_pct,
                   header_id, bank_id, terms_id, payment_terms, delivery_terms, trade_terms, valid_until,
                   packaging_fee, freight_fee, other_fee, subtotal, grand_total, total_cost_quote, avg_margin_pct,
                   lines_json, rules_snapshot_json, validation_json, status, created_by
               ) VALUES (
                   %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                   %s::jsonb,%s::jsonb,%s::jsonb,%s,%s
               ) RETURNING id""",
            (
                uid, str(data.get("quote_number") or ""), int(data.get("version") or 1),
                data.get("parent_quote_id"), data.get("task_id"), data.get("customer_id"),
                str(data.get("customer_code") or "")[:64], str(data.get("customer_name") or "")[:200],
                str(data.get("customer_level") or "P3")[:16], str(data.get("currency") or "USD")[:12],
                float(data.get("fx_rate") or 6.5), int(data.get("fx_version") or 1),
                str(data.get("pricing_mode") or "level"), float(data.get("multiplier") or 1.8),
                float(data.get("margin_target_pct") or 35.0), float(data.get("min_margin_pct") or 30.0),
                float(data.get("tax_rate_pct") or 0.0), int(data.get("header_id") or 1),
                int(data.get("bank_id") or 3), int(data.get("terms_id") or 3),
                str(data.get("payment_terms") or "30% Deposit, 70% Balance before shipment")[:240],
                str(data.get("delivery_terms") or "25-35 Days After Confirmed")[:240],
                str(data.get("trade_terms") or "EXWORK")[:80], str(data.get("valid_until") or "")[:64],
                float(data.get("packaging_fee") or 0), float(data.get("freight_fee") or 0), float(data.get("other_fee") or 0),
                float(data.get("subtotal") or 0), float(data.get("grand_total") or 0),
                float(data.get("total_cost_quote") or 0), float(data.get("avg_margin_pct") or 0),
                json.dumps(data.get("lines_json") or [], ensure_ascii=False),
                json.dumps(data.get("rules_snapshot_json") or {}, ensure_ascii=False),
                json.dumps(data.get("validation_json") or {}, ensure_ascii=False),
                str(data.get("status") or "draft"), str(data.get("created_by") or "admin")[:64],
            ),
        )
        qid = int(cur.fetchone()["id"])
        conn.commit()
    return get_quotation(qid) or {}


def get_quotation(quote_id: int) -> dict[str, Any] | None:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM wf_quotations WHERE id = %s", (quote_id,))
        return _norm(cur.fetchone())


def list_task_quotations(task_id: int) -> list[dict[str, Any]]:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM wf_quotations WHERE task_id = %s ORDER BY version DESC, id DESC", (task_id,))
        return [_norm(r) for r in cur.fetchall() if r]


def update_quotation(quote_id: int, patch: dict[str, Any]) -> dict[str, Any] | None:
    scalars = {
        "customer_level", "currency", "fx_rate", "fx_version", "pricing_mode", "multiplier",
        "margin_target_pct", "min_margin_pct", "tax_rate_pct", "header_id", "bank_id", "terms_id",
        "payment_terms", "delivery_terms", "trade_terms", "valid_until", "packaging_fee",
        "freight_fee", "other_fee", "subtotal", "grand_total", "total_cost_quote", "avg_margin_pct",
        "status", "pdf_path", "excel_path", "approved_by", "approved_at",
        "gz_quote_id", "gz_quote_number", "gz_sync_status", "gz_synced_at", "gz_sync_error",
    }
    jsons = {"lines_json", "rules_snapshot_json", "validation_json", "locked_snapshot_json"}
    sets: list[str] = []
    params: list[Any] = []
    for k, v in patch.items():
        if k in scalars:
            sets.append(f"{k} = %s")
            params.append(v)
        elif k in jsons:
            sets.append(f"{k} = %s::jsonb")
            params.append(json.dumps(v, ensure_ascii=False))
    if not sets:
        return get_quotation(quote_id)
    sets.append("updated_at = NOW()")
    params.append(quote_id)
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(f"UPDATE wf_quotations SET {', '.join(sets)} WHERE id = %s", params)
        conn.commit()
    return get_quotation(quote_id)


def save_quote_files(quote_id: int, pdf_path: str, excel_path: str) -> dict[str, Any] | None:
    return update_quotation(quote_id, {"pdf_path": pdf_path, "excel_path": excel_path})


def log_quote_audit(
    quote_id: int, task_id: int | None, version: int, action: str, actor: str,
    note: str = "", diff: dict[str, Any] | None = None,
) -> None:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            """INSERT INTO wf_quote_audit_logs (quote_id, task_id, version, action, actor, note, diff_json)
               VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb)""",
            (quote_id, task_id, int(version or 1), action[:48], actor[:64], (note or "")[:500], json.dumps(diff or {}, ensure_ascii=False)),
        )
        conn.commit()


def list_quote_audit(quote_id: int, limit: int = 40) -> list[dict[str, Any]]:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT * FROM wf_quote_audit_logs WHERE quote_id = %s ORDER BY id DESC LIMIT %s",
            (quote_id, max(1, min(100, int(limit)))),
        )
        return cur.fetchall()
