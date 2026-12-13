"""Stage 8 Tokyo-retained order handoff package lifecycle & Guangzhou operator one-click import."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import uuid
from typing import Any

from .db import pool
from .gz_bridge_client import gz_order_import_status, gz_order_one_click_import, resolve_bridge_actor
from .wf_followup_store import get_followup, list_followups
from .wf_quote_store import get_quotation


def _build_retained_package(
    quote: dict[str, Any], followup: dict[str, Any] | None, *, po_number: str = "", confirmation_summary: str = "",
) -> dict[str, Any]:
    snap = quote.get("locked_snapshot_json") or {}
    lines = []
    for ln in (quote.get("lines_json") or []):
        if not isinstance(ln, dict):
            continue
        lines.append({
            "line_no": ln.get("line_no"),
            "temp_product_id": ln.get("temp_product_id") or "",
            "supplier_code": ln.get("supplier_code") or "",
            "supplier_name": ln.get("supplier_name") or "",
            "supplier_model": ln.get("supplier_model") or "",
            "model_code": ln.get("model_code") or ln.get("supplier_model") or "",
            "product_name": ln.get("product_name") or "",
            "customer_description": ln.get("customer_description") or "",
            "specs": ln.get("specs") or {},
            "images": ln.get("images") or [],
            "source_doc_id": ln.get("source_doc_id") or "",
            "source_location": ln.get("source_location") or "",
            "qty": int(ln.get("qty") or 1),
            "purchase_price": ln.get("purchase_price"),
            "price_currency": ln.get("price_currency") or "CNY",
            "net_unit_price": ln.get("net_unit_price") or ln.get("unit_price_quote"),
            "line_total": ln.get("line_total"),
        })
    return {
        "quote_uid": quote["quote_uid"],
        "quote_number": quote.get("gz_quote_number") or quote.get("quote_number") or "",
        "quote_version": int(quote.get("version") or 1),
        "gz_quote_id": quote.get("gz_quote_id") or "",
        "currency": quote["currency"],
        "grand_total": float(quote["grand_total"] or 0),
        "pdf_path": quote.get("pdf_path") or "",
        "excel_path": quote.get("excel_path") or "",
        "pdf_sha256": snap.get("pdf_sha256") or "",
        "excel_sha256": snap.get("excel_sha256") or "",
        "followup_uid": (followup or {}).get("followup_uid") or "",
        "followup_reply_type": (followup or {}).get("reply_type") or "",
        "po_number": po_number.strip(),
        "confirmation_summary": confirmation_summary.strip(),
        "lines": lines,
        "retention_policy": "retained_in_tokyo_until_order_confirmed_and_gz_import",
    }


def get_order_handoff(handoff_id: int) -> dict[str, Any] | None:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM wf_order_handoffs WHERE id = %s LIMIT 1", (int(handoff_id),))
        return cur.fetchone()


def get_order_handoff_by_uid(handoff_uid: str) -> dict[str, Any] | None:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM wf_order_handoffs WHERE handoff_uid = %s LIMIT 1", (handoff_uid.strip(),))
        return cur.fetchone()


def list_order_handoffs(status: str = "", quote_id: int | None = None, limit: int = 50) -> list[dict[str, Any]]:
    conds: list[str] = []
    params: list[Any] = []
    if status.strip():
        conds.append("status = %s")
        params.append(status.strip())
    if quote_id is not None:
        conds.append("quote_id = %s")
        params.append(int(quote_id))
    where = ("WHERE " + " AND ".join(conds)) if conds else ""
    params.append(max(1, min(100, int(limit))))
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(f"SELECT * FROM wf_order_handoffs {where} ORDER BY id DESC LIMIT %s", params)
        return cur.fetchall()


def create_or_get_order_handoff(
    quote_id: int, actor: str, *, followup_id: int | None = None, po_number: str = "", confirmation_summary: str = "", task_id: int | None = None,
) -> dict[str, Any]:
    quote = get_quotation(quote_id)
    if not quote:
        raise ValueError("报价单不存在")
    if quote["status"] != "approved":
        raise ValueError("仅已批准报价单才允许准备订单留存资料包")

    existing = list_order_handoffs(quote_id=quote["id"], limit=5)
    active = next((x for x in existing if x["status"] != "cancelled"), None)
    if active:
        return active

    fu = get_followup(followup_id) if followup_id else (list_followups(quote_id=quote["id"], limit=1) or [None])[0]
    pkg = _build_retained_package(quote, fu, po_number=po_number, confirmation_summary=confirmation_summary)
    uid = f"WFOH-{uuid.uuid4().hex[:10].upper()}"
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            """INSERT INTO wf_order_handoffs (
                   handoff_uid, task_id, quote_id, followup_id, gz_quote_id, gz_quote_number,
                   customer_id, customer_code, customer_name, po_number, confirmation_summary,
                   status, package_json, created_by
               ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'retained_jp',%s::jsonb,%s)
               RETURNING id""",
            (
                uid, task_id or quote.get("task_id"), quote["id"], (fu or {}).get("id"),
                str(quote.get("gz_quote_id") or "")[:64],
                str(quote.get("gz_quote_number") or quote.get("quote_number") or "")[:80],
                quote.get("customer_id"), str(quote.get("customer_code") or "")[:64],
                str(quote.get("customer_name") or "")[:200], po_number.strip()[:80],
                confirmation_summary.strip()[:500], json.dumps(pkg, ensure_ascii=False), actor[:64],
            ),
        )
        hid = int(cur.fetchone()["id"])
        conn.commit()
    return get_order_handoff(hid) or {}


def confirm_order_handoff(
    handoff_id: int, actor: str, *, po_number: str = "", confirmation_summary: str = "",
) -> dict[str, Any]:
    row = get_order_handoff(handoff_id)
    if not row:
        raise ValueError("订单资料包不存在")
    if row["status"] == "cancelled":
        raise ValueError("该资料包已取消")
    if row["status"] == "imported_by_gz":
        return row

    po = (po_number or row.get("po_number") or "").strip()
    summ = (confirmation_summary or row.get("confirmation_summary") or "").strip()
    fu = get_followup(row["followup_id"]) if row.get("followup_id") else None
    has_order_fu = bool(fu and fu.get("reply_type") == "order_confirmed")
    if not po and not has_order_fu and len(summ) < 6:
        raise ValueError("正式订单未下达：请提供客户 PO 编号、订单确认回复或至少 6 字的正式确认凭证")

    pkg = dict(row.get("package_json") or {})
    pkg["po_number"] = po
    pkg["confirmation_summary"] = summ
    pkg["confirmed_by"] = actor
    pkg["confirmed_at"] = datetime.now(timezone.utc).isoformat()
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            """UPDATE wf_order_handoffs
               SET po_number=%s, confirmation_summary=%s, status='confirmed_ready_import',
                   confirmed_by=%s, confirmed_at=NOW(), package_json=%s::jsonb, updated_at=NOW()
               WHERE id=%s""",
            (po[:80], summ[:500], actor[:64], json.dumps(pkg, ensure_ascii=False), int(handoff_id)),
        )
        conn.commit()
    return get_order_handoff(handoff_id) or {}


async def execute_gz_one_click_import(
    handoff_id: int, actor: str, *, gz_operator_confirmed: bool = False,
) -> dict[str, Any]:
    row = get_order_handoff(handoff_id)
    if not row:
        raise ValueError("订单资料包不存在")
    if not gz_operator_confirmed:
        raise ValueError("必须由广州操作员确认执行一键导入（gz_operator_confirmed=true）")
    if row["status"] == "retained_jp":
        raise ValueError("订单尚未确认，资料仅留存日本，禁止导入广州命名/建档/BOM系统")
    if row["status"] == "cancelled":
        raise ValueError("订单资料包已取消")

    pkg = row.get("package_json") or {}
    payload = {
        "handoff_uid": row["handoff_uid"],
        "gz_operator_confirmed": True,
        "confirmed_by": row.get("confirmed_by") or actor,
        "customer_id": row.get("customer_id"),
        "customer_code": row.get("customer_code") or "",
        "customer_name": row.get("customer_name") or "",
        "gz_quote_id": row.get("gz_quote_id") or "",
        "quote_number": row.get("gz_quote_number") or "",
        "po_number": row.get("po_number") or "",
        "currency": pkg.get("currency") or "USD",
        "lines": pkg.get("lines") or [],
    }
    b_actor = resolve_bridge_actor(actor)
    res = await gz_order_one_click_import(b_actor, payload)
    data = res.get("data") or {}
    if not data.get("ok"):
        raise RuntimeError(data.get("error") or "广州一键导入未确认成功")

    idem = f"wfoh_import_{row['handoff_uid']}"
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            """UPDATE wf_order_handoffs
               SET status='imported_by_gz', gz_import_result_json=%s::jsonb,
                   imported_by=CASE WHEN imported_by='' THEN %s ELSE imported_by END,
                   imported_at=COALESCE(imported_at, NOW()), updated_at=NOW()
               WHERE id=%s""",
            (json.dumps(data, ensure_ascii=False), actor[:64], int(handoff_id)),
        )
        cur.execute(
            """INSERT INTO wf_gz_sync_outbox
               (idempotency_key, entity_type, task_id, payload_json, status, attempts, gz_ref_id, acked_at)
               VALUES (%s, 'order_handoff_import', %s, %s::jsonb, 'acked', 1, %s, NOW())
               ON CONFLICT (idempotency_key) DO UPDATE SET
                 attempts = wf_gz_sync_outbox.attempts + 1, status='acked', updated_at=NOW()""",
            (idem, row.get("task_id"), json.dumps({"handoff_uid": row["handoff_uid"]}, ensure_ascii=False), str(data.get("crm_task_id") or "")[:120]),
        )
        conn.commit()
    return {"ok": True, "idempotent_replay": bool(data.get("idempotent_replay")), "handoff": get_order_handoff(handoff_id), "gz_result": data}


def ack_gz_pull_import(handoff_uid: str, gz_result: dict[str, Any], imported_by: str) -> dict[str, Any]:
    row = get_order_handoff_by_uid(handoff_uid)
    if not row:
        raise ValueError("订单资料包不存在")
    if row["status"] == "retained_jp":
        raise ValueError("订单尚未人工确认，禁止标记广州已导入")
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            """UPDATE wf_order_handoffs
               SET status='imported_by_gz', gz_import_result_json=%s::jsonb,
                   imported_by=%s, imported_at=COALESCE(imported_at, NOW()), updated_at=NOW()
               WHERE id=%s""",
            (json.dumps(gz_result, ensure_ascii=False), (imported_by or "gz_erp")[:64], row["id"]),
        )
        conn.commit()
    return get_order_handoff(row["id"]) or {}


async def verify_gz_order_import(handoff_id: int, actor: str) -> dict[str, Any]:
    row = get_order_handoff(handoff_id)
    if not row:
        raise ValueError("订单资料包不存在")
    b_actor = resolve_bridge_actor(actor)
    res = await gz_order_import_status(b_actor, row["handoff_uid"])
    return res.get("data") or {}
