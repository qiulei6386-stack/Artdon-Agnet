"""PostgreSQL persistence helpers for Stage 6 quotation emails and delivery queue."""
from __future__ import annotations

import json
import uuid
from typing import Any

from .db import pool


def create_email_task(data: dict[str, Any]) -> dict[str, Any]:
    uid = str(data.get("email_uid") or f"WFM-{uuid.uuid4().hex[:10].upper()}")
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            """INSERT INTO wf_email_tasks (
                   email_uid, task_id, quote_id, gz_quote_id, gz_quote_number,
                   customer_id, customer_code, customer_name, language,
                   account_id, sender_email, sender_name, to_email, cc_emails, bcc_emails,
                   subject, greeting, body_text, body_html, signature, followup_suggestion,
                   attachments_json, safety_check_json, delivery_mode, customer_timezone, scheduled_at,
                   status, created_by
               ) VALUES (
                   %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                   %s::jsonb,%s::jsonb,%s,%s,%s,%s,%s
               ) RETURNING id""",
            (
                uid,
                data.get("task_id"),
                data.get("quote_id"),
                str(data.get("gz_quote_id") or "")[:64],
                str(data.get("gz_quote_number") or "")[:80],
                data.get("customer_id"),
                str(data.get("customer_code") or "")[:64],
                str(data.get("customer_name") or "")[:200],
                str(data.get("language") or "en")[:16],
                str(data.get("account_id") or "legacy-1")[:64],
                str(data.get("sender_email") or "")[:200],
                str(data.get("sender_name") or "")[:120],
                str(data.get("to_email") or "")[:500],
                str(data.get("cc_emails") or "")[:500],
                str(data.get("bcc_emails") or "")[:500],
                str(data.get("subject") or "")[:500],
                str(data.get("greeting") or "")[:200],
                str(data.get("body_text") or ""),
                str(data.get("body_html") or ""),
                str(data.get("signature") or "")[:500],
                str(data.get("followup_suggestion") or "")[:800],
                json.dumps(data.get("attachments_json") or [], ensure_ascii=False),
                json.dumps(data.get("safety_check_json") or {}, ensure_ascii=False),
                str(data.get("delivery_mode") or "immediate")[:24],
                str(data.get("customer_timezone") or "UTC")[:64],
                data.get("scheduled_at"),
                str(data.get("status") or "draft")[:24],
                str(data.get("created_by") or "")[:64],
            ),
        )
        eid = int(cur.fetchone()["id"])
        conn.commit()
    return get_email_task(eid) or {}


def get_email_task(email_id: int) -> dict[str, Any] | None:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM wf_email_tasks WHERE id = %s LIMIT 1", (int(email_id),))
        return cur.fetchone()


def list_email_tasks(
    task_id: int | None = None, quote_id: int | None = None, status: str = "", limit: int = 50
) -> list[dict[str, Any]]:
    conds: list[str] = []
    params: list[Any] = []
    if task_id is not None:
        conds.append("task_id = %s")
        params.append(int(task_id))
    if quote_id is not None:
        conds.append("quote_id = %s")
        params.append(int(quote_id))
    if status.strip():
        conds.append("status = %s")
        params.append(status.strip())
    where = ("WHERE " + " AND ".join(conds)) if conds else ""
    params.append(max(1, min(100, int(limit))))
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            f"""SELECT id, email_uid, task_id, quote_id, gz_quote_id, gz_quote_number,
                       customer_id, customer_code, customer_name, language, account_id,
                       sender_email, to_email, cc_emails, subject, delivery_mode,
                       customer_timezone, scheduled_at, status, approved_by, approved_at,
                       gz_intent_id, provider_message_id, sent_copy_state, sent_at,
                       attempt_count, last_error, gz_sync_status, gz_customer_followup_id,
                       gz_quote_followup_id, gz_synced_at, gz_sync_error,
                       attachments_json, safety_check_json, followup_suggestion,
                       created_by, created_at, updated_at
                FROM wf_email_tasks {where}
                ORDER BY id DESC LIMIT %s""",
            params,
        )
        return cur.fetchall()


def update_email_task(email_id: int, patch: dict[str, Any]) -> dict[str, Any] | None:
    scalars = {
        "gz_quote_id", "gz_quote_number", "language", "account_id", "sender_email",
        "sender_name", "to_email", "cc_emails", "bcc_emails", "subject", "greeting",
        "body_text", "body_html", "signature", "followup_suggestion", "delivery_mode",
        "customer_timezone", "scheduled_at", "status", "approved_by", "approved_at",
        "gz_intent_id", "provider_message_id", "provider_receipt", "sent_copy_state",
        "sent_at", "attempt_count", "last_error", "gz_sync_status",
        "gz_customer_followup_id", "gz_quote_followup_id", "gz_synced_at", "gz_sync_error",
    }
    jsons = {"attachments_json", "safety_check_json"}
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
        return get_email_task(email_id)
    sets.append("updated_at = NOW()")
    params.append(int(email_id))
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(f"UPDATE wf_email_tasks SET {', '.join(sets)} WHERE id = %s", params)
        conn.commit()
    return get_email_task(email_id)


def list_due_email_tasks(limit: int = 10) -> list[dict[str, Any]]:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT * FROM wf_email_tasks
               WHERE status = 'queued' AND approved_by <> ''
                 AND scheduled_at IS NOT NULL AND scheduled_at <= NOW()
                 AND attempt_count < max_attempts
               ORDER BY scheduled_at ASC, id ASC LIMIT %s""",
            (max(1, min(30, int(limit))),),
        )
        return cur.fetchall()


def list_approved_quotes_brief(limit: int = 30) -> list[dict[str, Any]]:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT id, quote_uid, quote_number, version, task_id, customer_id, customer_code,
                      customer_name, currency, grand_total, gz_quote_id, gz_quote_number, gz_sync_status
               FROM wf_quotations
               WHERE status = 'approved'
               ORDER BY id DESC LIMIT %s""",
            (max(1, min(100, int(limit))),),
        )
        return [
            {**dict(r), "grand_total": float(r["grand_total"] or 0)}
            for r in cur.fetchall()
        ]
