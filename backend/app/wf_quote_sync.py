"""Stage 5 Quote Review State Machine, Immutable Version Snapshots & Reliable Guangzhou Outbox Sync."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from typing import Any

from .db import pool
from .gz_bridge_client import gz_get_quote_sync_status, gz_reserve_quote_number, gz_sync_quote
from .wf_quote_calc import validate_wf_quotation_deterministic
from .wf_quote_files import fetch_quote_images, render_wf_quote_excel, render_wf_quote_pdf
from .wf_quote_store import (
    create_quotation,
    get_quotation,
    list_task_quotations,
    log_quote_audit,
    save_quote_files,
    update_quotation,
)


def _sha256_file(path: str) -> str:
    p = Path(path or "")
    if not p.is_file():
        return ""
    return hashlib.sha256(p.read_bytes()).hexdigest()


def submit_quote(quote_id: int, actor: str, note: str = "") -> dict[str, Any]:
    q = get_quotation(quote_id)
    if not q:
        raise ValueError("报价单不存在")
    if q["status"] == "approved":
        raise ValueError("已批准报价不可重复送审，请新建修订版")
    val = validate_wf_quotation_deterministic(q, q.get("rules_snapshot_json") or {})
    if not val["passed"]:
        raise ValueError("校验未通过：" + "；".join(val["blocking_issues"]))
    upd = update_quotation(quote_id, {"status": "pending_review", "validation_json": val})
    log_quote_audit(quote_id, q.get("task_id"), q["version"], "submitted", actor, note or "提交人工审核")
    return upd or q


def reject_quote(quote_id: int, actor: str, reason: str = "") -> dict[str, Any]:
    q = get_quotation(quote_id)
    if not q:
        raise ValueError("报价单不存在")
    if q["status"] == "approved":
        raise ValueError("已批准不可变快照不可退回，请基于此版新建修订版")
    upd = update_quotation(quote_id, {"status": "rejected"})
    log_quote_audit(quote_id, q.get("task_id"), q["version"], "rejected", actor, reason or "退回修改")
    return upd or q


def enqueue_quote_outbox(quote: dict[str, Any], actor: str, *, target_action: str = "submit") -> dict[str, Any]:
    idem = f"wfq_sync_{quote['quote_uid']}_v{quote['version']}"
    snap = quote.get("locked_snapshot_json") or {}
    payload = {
        "idempotency_key": idem,
        "quote_id": quote["id"],
        "quote_uid": quote["quote_uid"],
        "quote_number": quote["quote_number"],
        "version": quote["version"],
        "customer_id": quote.get("customer_id"),
        "customer_code": quote.get("customer_code") or "",
        "customer_name": quote.get("customer_name") or "",
        "currency": quote["currency"],
        "fx_rate": quote["fx_rate"],
        "fx_version": quote.get("fx_version") or 1,
        "pricing_mode": quote.get("pricing_mode") or "level",
        "multiplier": quote.get("multiplier") or 1.8,
        "header_id": quote.get("header_id") or 1,
        "bank_id": quote.get("bank_id") or 3,
        "terms_id": quote.get("terms_id") or 3,
        "payment_terms": quote.get("payment_terms") or "",
        "trade_terms": quote.get("trade_terms") or "EXWORK",
        "delivery_terms": quote.get("delivery_terms") or "",
        "valid_until": quote.get("valid_until") or "",
        "packaging_fee": quote.get("packaging_fee") or 0,
        "freight_fee": quote.get("freight_fee") or 0,
        "other_fee": quote.get("other_fee") or 0,
        "lines": quote.get("lines_json") or [],
        "target_action": target_action,
        "snapshot": {
            "quote_uid": quote["quote_uid"],
            "approved_by": quote.get("approved_by") or actor,
            "approved_at": str(quote.get("approved_at") or ""),
            "pdf_sha256": snap.get("pdf_sha256") or "",
            "excel_sha256": snap.get("excel_sha256") or "",
            "avg_margin_pct": quote.get("avg_margin_pct") or 0,
            "total_cost_quote": quote.get("total_cost_quote") or 0,
            "subtotal": quote.get("subtotal") or 0,
            "grand_total": quote.get("grand_total") or 0,
        },
    }
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            """INSERT INTO wf_gz_sync_outbox (idempotency_key, entity_type, task_id, payload_json, status)
               VALUES (%s, 'quotation', %s, %s::jsonb, 'pending')
               ON CONFLICT (idempotency_key) DO UPDATE SET payload_json = EXCLUDED.payload_json, updated_at = NOW()
               RETURNING *""",
            (idem, quote.get("task_id"), json.dumps(payload, ensure_ascii=False)),
        )
        row = cur.fetchone()
        conn.commit()
    return dict(row)


async def dispatch_outbox_item(outbox_id: int, gz_actor: str, *, audit_actor: str = "") -> dict[str, Any]:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM wf_gz_sync_outbox WHERE id = %s", (outbox_id,))
        ob = cur.fetchone()
    if not ob:
        raise ValueError("Outbox 任务不存在")
    if ob["status"] == "acked" and ob.get("gz_ref_id"):
        return {
            "ok": True, "already_acked": True, "outbox_id": outbox_id,
            "gz_quote_id": ob["gz_ref_id"], "status": "acked",
        }

    payload = dict(ob.get("payload_json") or {})
    qid = int(payload.get("quote_id") or 0)
    attempts = int(ob.get("attempts") or 0) + 1
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("UPDATE wf_gz_sync_outbox SET status='syncing', attempts=%s, updated_at=NOW() WHERE id=%s", (attempts, outbox_id))
        conn.commit()

    try:
        res = await gz_sync_quote(gz_actor, payload)
        data = res.get("data") or {}
        if not data.get("ok") or not data.get("gz_quote_id"):
            raise RuntimeError(f"广州未返回有效确认凭证: {data}")
        gz_qid = str(data["gz_quote_id"])
        gz_num = str(data.get("gz_quote_number") or payload.get("quote_number") or "")
        with pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                """UPDATE wf_gz_sync_outbox
                   SET status='acked', gz_ref_id=%s, last_error='', acked_at=NOW(), updated_at=NOW()
                   WHERE id=%s""",
                (gz_qid, outbox_id),
            )
            conn.commit()
        if qid:
            q_row = update_quotation(qid, {
                "gz_quote_id": gz_qid,
                "gz_quote_number": gz_num,
                "gz_sync_status": "acked",
                "gz_synced_at": datetime.now(timezone.utc),
                "gz_sync_error": "",
            })
            if q_row:
                log_quote_audit(qid, q_row.get("task_id"), q_row["version"], "sync_acked", audit_actor or gz_actor,
                                f"广州正式入库 {gz_num} ({gz_qid})", {"idempotent_replay": bool(data.get("idempotent_replay"))})
        return {"ok": True, "outbox_id": outbox_id, "status": "acked", **data}
    except Exception as exc:
        err = str(exc)[:300]
        backoff = datetime.now(timezone.utc) + timedelta(seconds=min(300, 15 * (2 ** min(attempts, 4))))
        with pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE wf_gz_sync_outbox SET status='failed', last_error=%s, next_retry_at=%s, updated_at=NOW() WHERE id=%s",
                (err, backoff, outbox_id),
            )
            conn.commit()
        if qid:
            q_row = update_quotation(qid, {"gz_sync_status": "failed", "gz_sync_error": err})
            if q_row:
                log_quote_audit(qid, q_row.get("task_id"), q_row["version"], "sync_failed", audit_actor or gz_actor, err)
        return {"ok": False, "outbox_id": outbox_id, "status": "failed", "error": err}


async def approve_and_sync_quote(
    quote_id: int, username: str, gz_actor: str, *, note: str = "", target_action: str = "submit",
) -> dict[str, Any]:
    q = get_quotation(quote_id)
    if not q:
        raise ValueError("报价单不存在")
    if q["status"] == "approved":
        ob = enqueue_quote_outbox(q, username, target_action=target_action)
        sync_res = await dispatch_outbox_item(ob["id"], gz_actor, audit_actor=username)
        return {"quote": get_quotation(quote_id) or q, "sync_result": sync_res, "outbox_id": ob["id"]}

    rules = q.get("rules_snapshot_json") or {}
    val = validate_wf_quotation_deterministic(q, rules)
    if not val["passed"]:
        raise ValueError("校验存在阻断项，禁止批准：" + "；".join(val["blocking_issues"]))

    now_utc = datetime.now(timezone.utc)
    update_quotation(quote_id, {"status": "approved", "approved_by": username, "approved_at": now_utc, "validation_json": val})
    q_appr = get_quotation(quote_id) or q

    img_map = await fetch_quote_images(gz_actor, q_appr.get("lines_json") or [])
    profiles = rules.get("document_profiles") or {}
    pdf_path = render_wf_quote_pdf(q_appr, profiles, img_map)
    xls_path = render_wf_quote_excel(q_appr, profiles, img_map)
    save_quote_files(quote_id, pdf_path, xls_path)

    locked = {
        "quote_uid": q_appr["quote_uid"], "quote_number": q_appr["quote_number"], "version": q_appr["version"],
        "customer_id": q_appr.get("customer_id"), "customer_code": q_appr["customer_code"], "customer_name": q_appr["customer_name"],
        "currency": q_appr["currency"], "fx_rate": q_appr["fx_rate"], "subtotal": q_appr["subtotal"], "grand_total": q_appr["grand_total"],
        "total_cost_quote": q_appr["total_cost_quote"], "avg_margin_pct": q_appr["avg_margin_pct"],
        "lines": q_appr["lines_json"], "rules_snapshot": rules, "validation": val,
        "pdf_sha256": _sha256_file(pdf_path), "excel_sha256": _sha256_file(xls_path),
        "approved_by": username, "approved_at": now_utc.isoformat(),
    }
    q_locked = update_quotation(quote_id, {"locked_snapshot_json": locked, "gz_sync_status": "pending"}) or q_appr
    log_quote_audit(quote_id, q_locked.get("task_id"), q_locked["version"], "approved", username, note or "审核通过并锁定不可变快照")

    ob = enqueue_quote_outbox(q_locked, username, target_action=target_action)
    sync_res = await dispatch_outbox_item(ob["id"], gz_actor, audit_actor=username)
    return {"quote": get_quotation(quote_id) or q_locked, "sync_result": sync_res, "outbox_id": ob["id"]}


async def create_quote_revision(quote_id: int, username: str, gz_actor: str, *, reason: str = "") -> dict[str, Any]:
    q = get_quotation(quote_id)
    if not q:
        raise ValueError("报价单不存在")
    same_task = list_task_quotations(int(q["task_id"])) if q.get("task_id") else [q]
    next_ver = max(int(x.get("version") or 1) for x in same_task) + 1
    qnum_res = (await gz_reserve_quote_number(gz_actor, q.get("customer_code") or "TEMP", prefix="AT")).get("data") or {}
    new_num = str(qnum_res.get("quote_number") or f"{q['quote_number']}-R{next_ver}")

    new_q = create_quotation({
        "quote_number": new_num, "version": next_ver, "parent_quote_id": quote_id, "task_id": q.get("task_id"),
        "customer_id": q.get("customer_id"), "customer_code": q["customer_code"], "customer_name": q["customer_name"],
        "customer_level": q["customer_level"], "currency": q["currency"], "fx_rate": q["fx_rate"], "fx_version": q.get("fx_version") or 1,
        "pricing_mode": q["pricing_mode"], "multiplier": q["multiplier"], "margin_target_pct": q["margin_target_pct"],
        "min_margin_pct": q["min_margin_pct"], "tax_rate_pct": q["tax_rate_pct"],
        "header_id": q["header_id"], "bank_id": q["bank_id"], "terms_id": q["terms_id"],
        "payment_terms": q["payment_terms"], "delivery_terms": q["delivery_terms"], "trade_terms": q["trade_terms"],
        "valid_until": q["valid_until"], "packaging_fee": q["packaging_fee"], "freight_fee": q["freight_fee"], "other_fee": q["other_fee"],
        "subtotal": q["subtotal"], "grand_total": q["grand_total"], "total_cost_quote": q["total_cost_quote"],
        "avg_margin_pct": q["avg_margin_pct"], "lines_json": q["lines_json"],
        "rules_snapshot_json": q["rules_snapshot_json"], "validation_json": q["validation_json"],
        "status": "draft", "created_by": username,
    })
    log_quote_audit(new_q["id"], new_q.get("task_id"), next_ver, "new_version", username, reason or f"基于 v{q['version']} 创建修订版")
    log_quote_audit(quote_id, q.get("task_id"), q["version"], "revised_child", username, f"派生新版本 v{next_ver} (#{new_q['id']})")
    return new_q


def list_outbox_items(task_id: int | None = None, limit: int = 40) -> list[dict[str, Any]]:
    with pool.connection() as conn, conn.cursor() as cur:
        if task_id is not None:
            cur.execute("SELECT * FROM wf_gz_sync_outbox WHERE task_id = %s ORDER BY id DESC LIMIT %s", (task_id, limit))
        else:
            cur.execute("SELECT * FROM wf_gz_sync_outbox ORDER BY id DESC LIMIT %s", (limit,))
        return [dict(r) for r in cur.fetchall()]


async def verify_gz_quote_record(quote_id: int, gz_actor: str) -> dict[str, Any]:
    q = get_quotation(quote_id)
    if not q:
        raise ValueError("报价单不存在")
    key = (q.get("gz_quote_id") or q.get("gz_quote_number") or q.get("quote_number") or "").strip()
    if not key:
        return {"exists": False, "detail": "尚未生成可查验的广州报价号"}
    res = await gz_get_quote_sync_status(gz_actor, key)
    return res.get("data") or {}
