"""Stage 6 Delivery Agent: human-gated email dispatch, ambiguous status check & Guangzhou CRM/Quote writeback."""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from typing import Any

from .db import pool
from .gz_bridge_client import gz_mail_record_sync, gz_mail_send, gz_mail_status, resolve_bridge_actor
from .wf_email_agent import compute_customer_work_hour_utc, run_email_safety_check
from .wf_email_store import get_email_task, list_due_email_tasks, update_email_task
from .wf_quote_store import get_quotation


def _parse_iso_utc(raw: str) -> datetime | None:
    s = str(raw or "").strip()
    if not s:
        return None
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _record_mail_outbox(row: dict[str, Any], payload: dict[str, Any], status: str, *, gz_ref: str = "", error: str = "") -> None:
    idem = f"wfmail_sync_{row['email_uid']}"
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            """INSERT INTO wf_gz_sync_outbox
               (idempotency_key, entity_type, task_id, payload_json, status, attempts, last_error, gz_ref_id, acked_at, next_retry_at)
               VALUES (%s, 'mail_record', %s, %s::jsonb, %s, 1, %s, %s,
                       CASE WHEN %s = 'acked' THEN NOW() ELSE NULL END,
                       CASE WHEN %s = 'failed' THEN NOW() + INTERVAL '2 minutes' ELSE NULL END)
               ON CONFLICT (idempotency_key) DO UPDATE SET
                 payload_json = EXCLUDED.payload_json,
                 status = EXCLUDED.status,
                 attempts = wf_gz_sync_outbox.attempts + 1,
                 last_error = EXCLUDED.last_error,
                 gz_ref_id = CASE WHEN EXCLUDED.gz_ref_id <> '' THEN EXCLUDED.gz_ref_id ELSE wf_gz_sync_outbox.gz_ref_id END,
                 acked_at = CASE WHEN EXCLUDED.status = 'acked' THEN NOW() ELSE wf_gz_sync_outbox.acked_at END,
                 next_retry_at = EXCLUDED.next_retry_at,
                 updated_at = NOW()""",
            (idem, row.get("task_id"), json.dumps(payload, ensure_ascii=False), status, error[:300], gz_ref[:120], status, status),
        )
        conn.commit()


def _mark_delivery_node_done(task_id: int | None, actor: str, summary: dict[str, Any]) -> None:
    if not task_id:
        return
    try:
        with pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                """UPDATE wf_task_nodes
                   SET status = 'done', approved_by = CASE WHEN approved_by = '' THEN %s ELSE approved_by END,
                       approved_at = COALESCE(approved_at, NOW()),
                       output_json = %s::jsonb, updated_at = NOW()
                   WHERE task_id = %s AND agent_key = 'delivery' AND status <> 'done'""",
                (actor[:60], json.dumps(summary, ensure_ascii=False), int(task_id)),
            )
            cur.execute(
                "SELECT COUNT(*) FILTER (WHERE status <> 'done') AS rem FROM wf_task_nodes WHERE task_id = %s",
                (int(task_id),),
            )
            rem = int((cur.fetchone() or {}).get("rem") or 0)
            if rem == 0:
                cur.execute("UPDATE wf_tasks SET status = 'done', finished_at = NOW(), updated_at = NOW() WHERE id = %s", (int(task_id),))
            conn.commit()
    except Exception:
        pass


def approve_email_task(
    email_id: int, actor: str, *, delivery_mode: str = "immediate", scheduled_at: str = "", customer_timezone: str = ""
) -> dict[str, Any]:
    row = get_email_task(email_id)
    if not row:
        raise ValueError("邮件任务不存在")
    if row["status"] in ("sent", "sending", "unknown", "cancelled"):
        raise ValueError(f"当前状态（{row['status']}）不可再次审核")
    quote = get_quotation(row["quote_id"]) if row.get("quote_id") else None
    safety = run_email_safety_check(row, quote)
    if not safety["passed"]:
        update_email_task(email_id, {"safety_check_json": safety})
        raise ValueError("安全校验未通过：" + "；".join(safety["blocking_issues"]))

    mode = delivery_mode if delivery_mode in ("immediate", "scheduled", "local_work_hours") else "immediate"
    tz = (customer_timezone or row.get("customer_timezone") or "UTC").strip()
    sched_dt: datetime | None = None
    if mode == "local_work_hours":
        sched_dt = compute_customer_work_hour_utc(tz)
    elif mode == "scheduled":
        sched_dt = _parse_iso_utc(scheduled_at or str(row.get("scheduled_at") or ""))
        if not sched_dt:
            raise ValueError("定时发送必须提供有效的 scheduled_at 时间")

    return update_email_task(email_id, {
        "status": "approved",
        "approved_by": actor[:64],
        "approved_at": datetime.now(timezone.utc),
        "delivery_mode": mode,
        "customer_timezone": tz,
        "scheduled_at": sched_dt,
        "safety_check_json": safety,
    }) or row


async def sync_email_record_to_gz(email_id: int, actor: str) -> dict[str, Any]:
    row = get_email_task(email_id)
    if not row:
        raise ValueError("邮件任务不存在")
    b_actor = resolve_bridge_actor(actor)
    payload = {
        "email_task_id": f"wfmail_{row['email_uid']}",
        "customer_id": row.get("customer_id"),
        "customer_code": row.get("customer_code") or "",
        "customer_name": row.get("customer_name") or "",
        "gz_quote_id": row.get("gz_quote_id") or "",
        "quote_number": row.get("gz_quote_number") or "",
        "account_id": row.get("account_id") or "legacy-1",
        "sender_email": row.get("sender_email") or "",
        "to": row.get("to_email") or "",
        "cc": row.get("cc_emails") or "",
        "subject": row.get("subject") or "",
        "body_preview": (row.get("body_text") or "")[:900],
        "attachment_names": [a.get("name") for a in (row.get("attachments_json") or []) if isinstance(a, dict)],
        "gz_intent_id": row.get("gz_intent_id") or "",
        "message_id": row.get("provider_message_id") or "",
        "provider_receipt": row.get("provider_receipt") or "",
        "sent_copy_state": row.get("sent_copy_state") or "",
        "followup_suggestion": row.get("followup_suggestion") or "",
        "state": row.get("status") or "sent",
    }
    try:
        res = await gz_mail_record_sync(b_actor, payload)
        data = res.get("data") or {}
        cf_id = data.get("customer_followup_id")
        qf_id = data.get("quote_followup_id")
        ref = f"cf:{cf_id or ''}/qf:{qf_id or ''}"
        _record_mail_outbox(row, payload, "acked", gz_ref=ref)
        upd = update_email_task(email_id, {
            "gz_sync_status": "acked",
            "gz_customer_followup_id": cf_id,
            "gz_quote_followup_id": qf_id,
            "gz_synced_at": datetime.now(timezone.utc),
            "gz_sync_error": "",
        })
        return {"ok": True, "data": data, "email": upd}
    except Exception as exc:
        err = str(exc)[:300]
        _record_mail_outbox(row, payload, "failed", error=err)
        upd = update_email_task(email_id, {"gz_sync_status": "failed", "gz_sync_error": err})
        return {"ok": False, "error": err, "email": upd}


async def reconcile_email_status(email_id: int, actor: str) -> dict[str, Any]:
    row = get_email_task(email_id)
    if not row:
        raise ValueError("邮件任务不存在")
    intent_id = str(row.get("gz_intent_id") or "").strip()
    if not intent_id:
        return {"ok": True, "reconciled": False, "detail": "尚未提交至广州发件接口", "email": row}
    b_actor = resolve_bridge_actor(actor)
    res = await gz_mail_status(b_actor, intent_id)
    st = (res.get("data") or {}).get("status") or {}
    state = str(st.get("state") or row["status"])
    patch: dict[str, Any] = {
        "sent_copy_state": str(st.get("sentCopyState") or row.get("sent_copy_state") or ""),
        "provider_message_id": str(st.get("messageId") or row.get("provider_message_id") or ""),
        "provider_receipt": str(st.get("receipt") or row.get("provider_receipt") or ""),
    }
    if state in ("sent", "failed", "unknown", "sending", "queued", "cancelled"):
        patch["status"] = "failed" if state == "blocked" else state
    if state == "sent" and not row.get("sent_at"):
        patch["sent_at"] = datetime.now(timezone.utc)
    upd = update_email_task(email_id, patch) or row
    if state == "sent" and upd.get("gz_sync_status") != "acked":
        sync_res = await sync_email_record_to_gz(email_id, actor)
        upd = sync_res.get("email") or upd
    return {"ok": True, "reconciled": True, "gz_status": st, "email": upd}


async def dispatch_email_task(email_id: int, actor: str, *, schedule_only: bool = False) -> dict[str, Any]:
    row = get_email_task(email_id)
    if not row:
        raise ValueError("邮件任务不存在")
    if not (row.get("approved_by") or "").strip():
        raise ValueError("邮件尚未人工审核批准，禁止发送")
    if row["status"] == "cancelled":
        raise ValueError("邮件任务已取消")
    if row["status"] == "sent":
        if row.get("gz_sync_status") != "acked":
            await sync_email_record_to_gz(email_id, actor)
        return {"ok": True, "already_sent": True, "email": get_email_task(email_id)}
    if row["status"] in ("sending", "unknown") or (row.get("gz_intent_id") and row["status"] != "sent"):
        rec = await reconcile_email_status(email_id, actor)
        return {"ok": rec.get("email", {}).get("status") == "sent", "reconciled": True, "email": rec.get("email"), "gz_status": rec.get("gz_status")}

    quote = get_quotation(row["quote_id"]) if row.get("quote_id") else None
    safety = run_email_safety_check(row, quote)
    if not safety["passed"]:
        update_email_task(email_id, {"safety_check_json": safety})
        raise ValueError("发送前安全校验拦截：" + "；".join(safety["blocking_issues"]))

    sched = row.get("scheduled_at")
    if schedule_only or (row.get("delivery_mode") in ("scheduled", "local_work_hours") and sched and sched > datetime.now(timezone.utc)):
        upd = update_email_task(email_id, {"status": "queued", "safety_check_json": safety})
        return {"ok": True, "queued": True, "email": upd}

    att_payload: list[dict[str, Any]] = []
    for att in (row.get("attachments_json") or []):
        p = Path(str(att.get("path") or ""))
        raw = p.read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        att_payload.append({"name": att.get("name") or p.name, "sha256": sha, "data_base64": base64.b64encode(raw).decode("ascii")})

    b_actor = resolve_bridge_actor(actor)
    req_task_id = f"wfmail_{row['email_uid']}"
    update_email_task(email_id, {"status": "sending", "attempt_count": int(row.get("attempt_count") or 0) + 1, "last_error": ""})
    send_payload = {
        "email_task_id": req_task_id,
        "account_id": row.get("account_id") or "legacy-1",
        "to": row.get("to_email") or "",
        "cc": row.get("cc_emails") or "",
        "bcc": row.get("bcc_emails") or "",
        "subject": row.get("subject") or "",
        "body_text": row.get("body_text") or "",
        "body_html": row.get("body_html") or "",
        "attachments": att_payload,
        "attachment_names": [a["name"] for a in att_payload],
        "gz_quote_id": row.get("gz_quote_id") or "",
        "quote_number": row.get("gz_quote_number") or "",
        "customer_id": row.get("customer_id"),
        "customer_code": row.get("customer_code") or "",
        "customer_name": row.get("customer_name") or "",
        "followup_suggestion": row.get("followup_suggestion") or "",
    }
    try:
        resp = await gz_mail_send(b_actor, send_payload)
    except Exception as exc:
        err = f"广州发件通信结果不明，请先查询真实状态再处理（切勿盲目重发）：{str(exc)[:220]}"
        upd = update_email_task(email_id, {"status": "unknown", "last_error": err})
        return {"ok": False, "ambiguous": True, "error": err, "email": upd}

    data = resp.get("data") or {}
    state = str(data.get("state") or ("sent" if data.get("ok") else "failed"))
    patch: dict[str, Any] = {
        "status": state if state in ("sent", "failed", "unknown", "sending", "queued") else "failed",
        "gz_intent_id": str(data.get("gz_intent_id") or ""),
        "provider_message_id": str(data.get("message_id") or ""),
        "provider_receipt": str(data.get("provider_receipt") or ""),
        "sent_copy_state": str(data.get("sent_copy_state") or ""),
        "sender_email": str(data.get("sender_email") or row.get("sender_email") or ""),
        "last_error": "" if data.get("ok") else str(data.get("detail") or "发送未完成"),
    }
    if state == "sent":
        patch["sent_at"] = datetime.now(timezone.utc)
        links = data.get("links") or {}
        cf_id, qf_id = links.get("customer_followup_id"), links.get("quote_followup_id")
        if cf_id or qf_id:
            patch.update({"gz_sync_status": "acked", "gz_customer_followup_id": cf_id, "gz_quote_followup_id": qf_id, "gz_synced_at": datetime.now(timezone.utc), "gz_sync_error": ""})
            _record_mail_outbox(row, {"email_task_id": req_task_id, "gz_intent_id": patch["gz_intent_id"]}, "acked", gz_ref=f"cf:{cf_id or ''}/qf:{qf_id or ''}")
    upd = update_email_task(email_id, patch) or row
    if state == "sent" and upd.get("gz_sync_status") != "acked":
        await sync_email_record_to_gz(email_id, actor)
        upd = get_email_task(email_id) or upd
    if state == "sent":
        _mark_delivery_node_done(upd.get("task_id"), actor, {"email_id": email_id, "gz_intent_id": upd.get("gz_intent_id"), "status": "sent"})
    return {"ok": state == "sent", "idempotent_replay": bool(data.get("idempotent_replay")), "email": upd, "gz_data": data}


def cancel_email_task(email_id: int, actor: str) -> dict[str, Any]:
    row = get_email_task(email_id)
    if not row:
        raise ValueError("邮件任务不存在")
    if row["status"] in ("sent", "sending", "unknown"):
        raise ValueError(f"当前状态（{row['status']}）不可取消，请先核对发件状态")
    return update_email_task(email_id, {"status": "cancelled", "last_error": f"由 {actor} 取消"}) or row


async def dispatch_due_wf_emails() -> int:
    sent = 0
    for row in list_due_email_tasks(10):
        res = await dispatch_email_task(int(row["id"]), str(row.get("approved_by") or "admin"))
        if res.get("ok"):
            sent += 1
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT idempotency_key, payload_json FROM wf_gz_sync_outbox
               WHERE entity_type = 'mail_record' AND status = 'failed'
                 AND attempts < 5 AND (next_retry_at IS NULL OR next_retry_at <= NOW())
               ORDER BY id ASC LIMIT 5"""
        )
        retries = cur.fetchall()
    for item in retries:
        uid = str(item["idempotency_key"]).replace("wfmail_sync_", "")
        with pool.connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT id, approved_by FROM wf_email_tasks WHERE email_uid = %s LIMIT 1", (uid,))
            erow = cur.fetchone()
        if erow:
            await sync_email_record_to_gz(int(erow["id"]), str(erow.get("approved_by") or "admin"))
    return sent
