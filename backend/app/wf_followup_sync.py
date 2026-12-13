"""Stage 7 synchronization, Guangzhou 4-table writeback, manager gates & revision/re-sourcing linkage."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any

from .db import pool
from .gz_bridge_client import gz_mail_inbox, gz_sync_followup, gz_verify_followup, resolve_bridge_actor
from .wf_followup_agent import REPLY_TYPES
from .wf_followup_store import find_followup_by_ref, get_followup, update_followup
from .wf_quote_calc import calculate_wf_quotation, validate_wf_quotation_deterministic
from .wf_quote_store import get_quotation, log_quote_audit, update_quotation
from .wf_quote_sync import create_quote_revision


def _record_followup_outbox(row: dict[str, Any], payload: dict[str, Any], status: str, *, gz_ref: str = "", error: str = "") -> None:
    idem = f"wffu_sync_{row['followup_uid']}"
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            """INSERT INTO wf_gz_sync_outbox
               (idempotency_key, entity_type, task_id, payload_json, status, attempts, last_error, gz_ref_id, acked_at, next_retry_at)
               VALUES (%s, 'followup_record', %s, %s::jsonb, %s, 1, %s, %s,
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


async def sync_followup_to_gz(followup_id: int, actor: str, *, create_task: bool = True) -> dict[str, Any]:
    row = get_followup(followup_id)
    if not row:
        raise ValueError("跟进记录不存在")
    b_actor = resolve_bridge_actor(actor)
    ana = row.get("analysis_json") or {}
    meta = REPLY_TYPES.get(row["reply_type"], REPLY_TYPES["general_inquiry"])
    quote = get_quotation(row["quote_id"]) if row.get("quote_id") else None
    next_at = row.get("next_followup_at")
    next_iso = next_at.astimezone(timezone.utc).isoformat() if hasattr(next_at, "astimezone") else str(next_at or "")

    detail_lines = [
        f"意图分类：{meta['label']} ({row['reply_type']}) · 阶段：{row['quote_stage']}",
        f"客户发件：{row.get('from_email') or '—'} | 主题：{row.get('reply_subject') or '—'}",
        f"触发动作：{row.get('triggered_action') or 'none'} | 状态：{row.get('status')}",
    ]
    if row.get("reply_body"):
        detail_lines.append("回复摘要：" + str(row["reply_body"])[:500])
    payload = {
        "followup_uid": row["followup_uid"],
        "reply_type": row["reply_type"],
        "quote_stage": row["quote_stage"],
        "summary": f"[{meta['label']}] {row.get('summary') or row.get('reply_subject') or '客户回复'}",
        "detail": "\n".join(detail_lines),
        "customer_id": row.get("customer_id"),
        "customer_code": row.get("customer_code") or "",
        "customer_name": row.get("customer_name") or "",
        "gz_quote_id": row.get("gz_quote_id") or "",
        "quote_number": row.get("gz_quote_number") or "",
        "quote_revision": int((quote or {}).get("version") or 1),
        "next_action": row.get("followup_plan") or f"{meta['label']}跟进",
        "next_followup_at": next_iso,
        "reason": str(ana.get("reason") or ""),
        "priority": str(ana.get("priority") or meta["priority"]),
        "task_title": f"{meta['label']}跟进",
        "create_task": create_task,
        "triggered_action": row.get("triggered_action") or "none",
        "source_message_ref": row.get("source_message_ref") or "",
        "from_email": row.get("from_email") or "",
    }
    try:
        res = await gz_sync_followup(b_actor, payload)
        data = res.get("data") or {}
        cf_id = data.get("customer_followup_id")
        qf_id = data.get("quote_followup_id")
        tk_id = str(data.get("crm_task_id") or "")
        ref = f"cf:{cf_id or ''}/qf:{qf_id or ''}/tk:{tk_id}"
        _record_followup_outbox(row, payload, "acked", gz_ref=ref)
        upd = update_followup(followup_id, {
            "gz_sync_status": "acked",
            "gz_customer_followup_id": cf_id,
            "gz_quote_followup_id": qf_id,
            "gz_crm_task_id": tk_id,
            "gz_synced_at": datetime.now(timezone.utc),
            "gz_sync_error": "",
        })
        return {"ok": True, "data": data, "followup": upd}
    except Exception as exc:
        err = str(exc)[:300]
        _record_followup_outbox(row, payload, "failed", error=err)
        upd = update_followup(followup_id, {"gz_sync_status": "failed", "gz_sync_error": err})
        return {"ok": False, "error": err, "followup": upd}


async def execute_followup_action(
    followup_id: int, actor: str, action: str, *,
    override_discount_pct: float | None = None, new_qty: int | None = None, note: str = "", auto_start: bool = True,
) -> dict[str, Any]:
    row = get_followup(followup_id)
    if not row:
        raise ValueError("跟进记录不存在")

    if action == "approve_followup":
        upd = update_followup(followup_id, {
            "status": "approved",
            "approved_by": actor[:64],
            "approved_at": datetime.now(timezone.utc),
        }) or row
        sres = await sync_followup_to_gz(followup_id, actor)
        return {"ok": True, "followup": sres.get("followup") or upd, "gz_sync": sres.get("data")}

    if action == "generate_revision_quote":
        qid = row.get("quote_id")
        if not qid:
            raise ValueError("当前跟进记录未关联报价单，无法创建修订版")
        orig = get_quotation(int(qid))
        if not orig:
            raise ValueError("原报价单不存在")

        peval = row.get("pricing_eval_json") or {}
        ana = row.get("analysis_json") or {}
        req_disc = override_discount_pct if override_discount_pct is not None else peval.get("requested_discount_pct")
        eff_disc = max(0.0, min(90.0, float(req_disc or 0.0)))
        approved = bool((row.get("approved_by") or "").strip())

        b_actor = resolve_bridge_actor(actor)
        rules = orig.get("rules_snapshot_json") or {}
        target_qty = int(new_qty) if new_qty and int(new_qty) > 0 else (int(ana["new_qty"]) if ana.get("new_qty") else None)

        rev_lines = []
        for ln in (orig.get("lines_json") or []):
            if not isinstance(ln, dict):
                continue
            item = dict(ln)
            if target_qty:
                item["qty"] = target_qty
            if override_discount_pct is not None or eff_disc > 0:
                base_disc = float(item.get("discount_pct") or 0.0)
                item["discount_pct"] = round(min(90.0, base_disc + eff_disc), 2) if eff_disc > 0 else 0.0
                item["manual_unit_price"] = None
            rev_lines.append(item)

        opts = {
            "currency": orig["currency"],
            "customer_level": orig["customer_level"],
            "pricing_mode": orig["pricing_mode"],
            "multiplier": orig["multiplier"],
            "margin_target_pct": orig["margin_target_pct"],
            "tax_rate_pct": orig["tax_rate_pct"],
            "packaging_fee": orig["packaging_fee"],
            "freight_fee": orig["freight_fee"],
            "other_fee": orig["other_fee"],
        }
        calc = calculate_wf_quotation(rev_lines, rules, opts)
        min_margin = float(calc.get("min_margin_pct") or orig.get("min_margin_pct") or 30.0)
        exceeds_margin = float(calc.get("avg_margin_pct") or 0) < min_margin
        if (peval.get("needs_human_approval") or eff_disc > 15.0 or exceeds_margin) and not approved:
            raise ValueError("超出授权折扣或最低毛利率底线，必须先经主管审批通过才可生成修订报价")

        child = await create_quote_revision(orig["id"], actor, b_actor, reason=note or f"响应客户跟进 {row['followup_uid']} 创建修订版")
        merged = {**child, "lines_json": calc["lines"], "subtotal": calc["subtotal"], "grand_total": calc["grand_total"],
                  "total_cost_quote": calc["total_cost_quote"], "avg_margin_pct": calc["avg_margin_pct"]}
        val = validate_wf_quotation_deterministic(merged, rules)
        child_upd = update_quotation(child["id"], {
            "lines_json": calc["lines"], "subtotal": calc["subtotal"], "grand_total": calc["grand_total"],
            "total_cost_quote": calc["total_cost_quote"], "avg_margin_pct": calc["avg_margin_pct"], "validation_json": val,
        }) or merged
        log_quote_audit(child["id"], child.get("task_id"), child["version"], "edited", actor, f"按客户跟进重算总价 {calc['currency']} {calc['grand_total']}")
        upd = update_followup(followup_id, {"child_quote_id": child["id"], "status": "actioned"}) or row
        sres = await sync_followup_to_gz(followup_id, actor)
        return {"ok": True, "child_quote": child_upd, "followup": sres.get("followup") or upd}

    if action == "trigger_resourcing":
        from .orch_engine import create_task
        ana = row.get("analysis_json") or {}
        brief = str(ana.get("spec_change_summary") or row.get("reply_body") or row.get("summary") or "").strip()[:1200]
        new_task = create_task(
            f"[换型重选] {row.get('customer_name') or row['followup_uid']}",
            f"客户反馈变更产品需求（原报价 {row.get('gz_quote_number') or '—'}）：\n{brief}",
            flow_key="sourcing_quote_mail_flow",
            trigger_type="email_event",
            customer_name=row.get("customer_name") or row.get("customer_code") or "",
            actor=actor,
            start=auto_start,
        )
        upd = update_followup(followup_id, {"child_task_id": new_task["id"], "status": "actioned"}) or row
        sres = await sync_followup_to_gz(followup_id, actor)
        return {"ok": True, "child_task": new_task, "followup": sres.get("followup") or upd}

    raise ValueError(f"不支持的跟进动作：{action}")


async def pull_gz_inbox_replies(actor: str, *, account_id: str = "legacy-1", q: str = "", limit: int = 20) -> dict[str, Any]:
    b_actor = resolve_bridge_actor(actor)
    res = await gz_mail_inbox(b_actor, account_id=account_id, q=q, limit=limit)
    data = res.get("data") or {}
    items = []
    for it in (data.get("items") or []):
        ref = str(it.get("reference_hash") or "")
        dup = find_followup_by_ref(ref) if ref else None
        items.append({**it, "already_analyzed": bool(dup), "followup_id": dup["id"] if dup else None, "reply_type": dup["reply_type"] if dup else ""})
    return {"ok": True, "accounts": data.get("accounts") or [], "items": items}


async def verify_gz_followup_records(gz_quote_id: str, actor: str) -> dict[str, Any]:
    b_actor = resolve_bridge_actor(actor)
    res = await gz_verify_followup(b_actor, gz_quote_id)
    return res.get("data") or {}


async def retry_failed_followup_outbox() -> int:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT idempotency_key FROM wf_gz_sync_outbox
               WHERE entity_type = 'followup_record' AND status = 'failed'
                 AND attempts < 5 AND (next_retry_at IS NULL OR next_retry_at <= NOW())
               ORDER BY id ASC LIMIT 5"""
        )
        rows = cur.fetchall()
    ok_cnt = 0
    for r in rows:
        uid = str(r["idempotency_key"]).replace("wffu_sync_", "")
        with pool.connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT id, created_by FROM wf_followups WHERE followup_uid = %s LIMIT 1", (uid,))
            frow = cur.fetchone()
        if frow:
            res = await sync_followup_to_gz(int(frow["id"]), str(frow.get("created_by") or "admin"))
            if res.get("ok"):
                ok_cnt += 1
    return ok_cnt
