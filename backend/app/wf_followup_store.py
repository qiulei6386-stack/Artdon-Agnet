"""PostgreSQL persistence helpers for Stage 7 customer reply analysis & follow-up sync."""
from __future__ import annotations

import json
import uuid
from typing import Any

from .db import pool


def _norm(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    out = dict(row)
    if out.get("confidence") is not None:
        out["confidence"] = float(out["confidence"])
    return out


def create_followup(data: dict[str, Any]) -> dict[str, Any]:
    uid = str(data.get("followup_uid") or f"WFFU-{uuid.uuid4().hex[:10].upper()}")
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            """INSERT INTO wf_followups (
                   followup_uid, task_id, quote_id, email_id, gz_quote_id, gz_quote_number,
                   customer_id, customer_code, customer_name, source_channel, source_message_ref,
                   account_id, from_email, reply_subject, reply_body, received_at,
                   reply_type, quote_stage, confidence, summary, analysis_json, pricing_eval_json,
                   followup_plan, next_followup_at, triggered_action, status, created_by
               ) VALUES (
                   %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s,%s,%s,%s,%s
               ) RETURNING id""",
            (
                uid,
                data.get("task_id"),
                data.get("quote_id"),
                data.get("email_id"),
                str(data.get("gz_quote_id") or "")[:64],
                str(data.get("gz_quote_number") or "")[:80],
                data.get("customer_id"),
                str(data.get("customer_code") or "")[:64],
                str(data.get("customer_name") or "")[:200],
                str(data.get("source_channel") or "gz_inbox")[:32],
                str(data.get("source_message_ref") or "")[:120],
                str(data.get("account_id") or "")[:64],
                str(data.get("from_email") or "")[:240],
                str(data.get("reply_subject") or "")[:400],
                str(data.get("reply_body") or "")[:12000],
                data.get("received_at"),
                str(data.get("reply_type") or "general_inquiry")[:48],
                str(data.get("quote_stage") or "talking")[:16],
                float(data.get("confidence") or 0.85),
                str(data.get("summary") or "")[:400],
                json.dumps(data.get("analysis_json") or {}, ensure_ascii=False),
                json.dumps(data.get("pricing_eval_json") or {}, ensure_ascii=False),
                str(data.get("followup_plan") or "")[:600],
                data.get("next_followup_at"),
                str(data.get("triggered_action") or "none")[:48],
                str(data.get("status") or "analyzed")[:24],
                str(data.get("created_by") or "")[:64],
            ),
        )
        fid = int(cur.fetchone()["id"])
        conn.commit()
    return get_followup(fid) or {}


def get_followup(followup_id: int) -> dict[str, Any] | None:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM wf_followups WHERE id = %s LIMIT 1", (int(followup_id),))
        return _norm(cur.fetchone())


def find_followup_by_ref(source_message_ref: str) -> dict[str, Any] | None:
    ref = str(source_message_ref or "").strip()
    if not ref:
        return None
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM wf_followups WHERE source_message_ref = %s ORDER BY id DESC LIMIT 1", (ref,))
        return _norm(cur.fetchone())


def list_followups(
    quote_id: int | None = None, reply_type: str = "", status: str = "", limit: int = 50
) -> list[dict[str, Any]]:
    conds: list[str] = []
    params: list[Any] = []
    if quote_id is not None:
        conds.append("quote_id = %s")
        params.append(int(quote_id))
    if reply_type.strip():
        conds.append("reply_type = %s")
        params.append(reply_type.strip())
    if status.strip():
        conds.append("status = %s")
        params.append(status.strip())
    where = ("WHERE " + " AND ".join(conds)) if conds else ""
    params.append(max(1, min(100, int(limit))))
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(f"SELECT * FROM wf_followups {where} ORDER BY id DESC LIMIT %s", params)
        return [_norm(r) or {} for r in cur.fetchall()]


def update_followup(followup_id: int, patch: dict[str, Any]) -> dict[str, Any] | None:
    scalars = {
        "task_id", "quote_id", "email_id", "gz_quote_id", "gz_quote_number",
        "reply_type", "quote_stage", "confidence", "summary", "followup_plan",
        "next_followup_at", "triggered_action", "child_quote_id", "child_task_id",
        "status", "approved_by", "approved_at", "gz_sync_status",
        "gz_customer_followup_id", "gz_quote_followup_id", "gz_crm_task_id",
        "gz_synced_at", "gz_sync_error",
    }
    jsons = {"analysis_json", "pricing_eval_json"}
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
        return get_followup(followup_id)
    sets.append("updated_at = NOW()")
    params.append(int(followup_id))
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(f"UPDATE wf_followups SET {', '.join(sets)} WHERE id = %s", params)
        conn.commit()
    return get_followup(followup_id)
