"""Quotation parsing, deterministic calculation, approval workflow, PDF streaming, and idempotent orders."""
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from .auth import require_any_perm, require_perm, require_user
from .country_scope import allowed_country_variants, assert_lead_allowed, assert_rel_lead_allowed
from .db import pool
from .events import emit_event
from .llm_service import run_task
from .pdf_service import generate_quote_pdf
from .pricing import ACCS, CHIPS, DRIVERS, PRODUCTS, calculate_quote, parse_command

router = APIRouter(prefix="/api/v1", tags=["quotes-orders"])


class ParseReq(BaseModel):
    command: str


class QuoteCreateReq(BaseModel):
    customer: str
    product: str
    power: int
    chip: str
    driver: str
    acc: str = "无"
    qty: int
    currency: str = "USD"
    margin: float = 0.28
    lead_id: int | None = None
    source_command: str = ""
    parsed_by: str = "rules"


class QuotePatchReq(BaseModel):
    product: str | None = None
    power: int | None = None
    chip: str | None = None
    driver: str | None = None
    acc: str | None = None
    qty: int | None = None
    currency: str | None = None
    margin: float | None = None


class RejectReq(BaseModel):
    reason: str = "请调整利润率或配置后重新提交"


def _next_code(cur, prefix: str, table: str, col: str) -> str:
    ymd = datetime.now(timezone.utc).strftime("%Y%m%d")
    cur.execute(f"SELECT COUNT(*) AS cnt FROM {table}")
    n = int(cur.fetchone()["cnt"]) + 1
    return f"{prefix}-{ymd}-{n:04d}"


def _recompute_quote_fields(row: dict) -> dict:
    res = calculate_quote(row["product"], row["power"], row["chip"], row["driver"], row["acc"], row["qty"], row["currency"], float(row["margin"]))
    if not res["rules_ok"]:
        status = "config_invalid"
    elif res["missing_skus"]:
        status = "missing_cost"
    else:
        status = "draft"
    calc = res["calc"] or {}
    return {
        "status": status,
        "rules": res["rules"],
        "items": res["items"],
        "missing_skus": res["missing_skus"],
        "unit_cost_usd": calc.get("unit_cost_usd"),
        "unit_price": calc.get("unit_price"),
        "total_price": calc.get("total_price"),
        "lead_days": calc.get("lead_days", 20),
    }


@router.post("/quotes/parse")
async def parse_quote_cmd(req: ParseReq, user: dict = Depends(require_perm("agent_quote_create"))):
    parsed = parse_command(req.command)
    parsed_by = "rules"
    sys_p = "你是报价指令解析器。只输出一个 JSON 对象，不要其它文字。"
    usr_p = (
        f"解析报价指令为 JSON，字段：customer, product({'|'.join(PRODUCTS)}), power(数字), "
        f"chip({'|'.join(CHIPS)}), driver({'|'.join(DRIVERS)}), acc({'|'.join(ACCS)}), qty(数字), currency(USD|CNY|EUR)。"
        f"缺失填 null。\n指令：{req.command}"
    )
    llm_res = await run_task("cmd", sys_p, usr_p)
    if llm_res["used_llm"]:
        m = re.search(r"\{[\s\S]*\}", llm_res["text"])
        if m:
            try:
                j = json.loads(m.group(0))
                if j.get("customer"):
                    parsed["customer"] = str(j["customer"])[:60]
                for key, valid in [("product", PRODUCTS), ("chip", CHIPS), ("driver", DRIVERS), ("acc", ACCS)]:
                    if j.get(key) in valid:
                        parsed[key] = j[key]
                for nk in ("power", "qty"):
                    if j.get(nk) and int(float(j[nk])) > 0:
                        parsed[nk] = int(float(j[nk]))
                if j.get("currency") in ("USD", "CNY", "EUR"):
                    parsed["currency"] = j["currency"]
                parsed_by = f"llm:{llm_res['provider']}"
            except Exception:
                pass
    return {"parsed": parsed, "parsed_by": parsed_by}


@router.post("/quotes")
async def create_quote(req: QuoteCreateReq, user: dict = Depends(require_perm("agent_quote_create"))):
    if req.lead_id is not None:
        assert_lead_allowed(user, req.lead_id)
    comp = _recompute_quote_fields(req.model_dump())
    with pool.connection() as conn:
        with conn.cursor() as cur:
            qid = _next_code(cur, "Q", "quotes", "qid")
            cur.execute(
                """INSERT INTO quotes (qid, lead_id, customer, product, power, chip, driver, acc, qty, currency, margin,
                   status, rules_json, cost_items_json, missing_skus_json, unit_cost_usd, unit_price, total_price, lead_days,
                   source_command, parsed_by)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s,%s,%s,%s,%s,%s)
                   RETURNING *""",
                (
                    qid, req.lead_id, req.customer, req.product, req.power, req.chip, req.driver, req.acc, req.qty, req.currency,
                    req.margin, comp["status"], json.dumps(comp["rules"], ensure_ascii=False),
                    json.dumps(comp["items"], ensure_ascii=False), json.dumps(comp["missing_skus"], ensure_ascii=False),
                    comp["unit_cost_usd"], comp["unit_price"], comp["total_price"], comp["lead_days"],
                    req.source_command, req.parsed_by,
                ),
            )
            row = cur.fetchone()
            if comp["status"] == "draft":
                pdf_path = generate_quote_pdf(row)
                cur.execute("UPDATE quotes SET pdf_path = %s WHERE id = %s RETURNING *", (pdf_path, row["id"]))
                row = cur.fetchone()
        conn.commit()
    await emit_event("quote", "quote", row["id"], "info" if row["status"] == "draft" else "rev", f"报价 {row['qid']} 状态：{row['status']}")
    return row


@router.get("/quotes")
def list_quotes(user: dict = Depends(require_any_perm("view_quotation", "agent_quote_create", "agent_quote_submit", "can_approve_quote"))):
    cv = allowed_country_variants(user)
    with pool.connection() as conn, conn.cursor() as cur:
        if cv:
            cur.execute("SELECT q.* FROM quotes q JOIN crm_leads l ON l.id = q.lead_id WHERE LOWER(TRIM(l.country)) = ANY(%s) ORDER BY q.id DESC LIMIT 100", (cv,))
        else:
            cur.execute("SELECT * FROM quotes ORDER BY id DESC LIMIT 100")
        return cur.fetchall()


@router.get("/quotes/{quote_id}")
def get_quote(quote_id: int, user: dict = Depends(require_any_perm("view_quotation", "agent_quote_create", "agent_quote_submit", "can_approve_quote"))):
    assert_rel_lead_allowed(user, "quotes", quote_id)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM quotes WHERE id = %s", (quote_id,))
            row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Quote not found")
    return row


@router.patch("/quotes/{quote_id}")
async def patch_quote(quote_id: int, req: QuotePatchReq, user: dict = Depends(require_perm("agent_quote_create"))):
    assert_rel_lead_allowed(user, "quotes", quote_id)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM quotes WHERE id = %s", (quote_id,))
            cur_row = cur.fetchone()
            if not cur_row:
                raise HTTPException(status_code=404, detail="Quote not found")
            merged = dict(cur_row)
            for k, v in req.model_dump(exclude_none=True).items():
                merged[k] = v
            comp = _recompute_quote_fields(merged)
            new_ver = int(cur_row["version"]) + 1
            cur.execute(
                """UPDATE quotes SET product=%s, power=%s, chip=%s, driver=%s, acc=%s, qty=%s, currency=%s, margin=%s,
                   version=%s, status=%s, rules_json=%s::jsonb, cost_items_json=%s::jsonb, missing_skus_json=%s::jsonb,
                   unit_cost_usd=%s, unit_price=%s, total_price=%s, lead_days=%s, updated_at=NOW()
                   WHERE id=%s RETURNING *""",
                (
                    merged["product"], merged["power"], merged["chip"], merged["driver"], merged["acc"], merged["qty"],
                    merged["currency"], merged["margin"], new_ver, comp["status"],
                    json.dumps(comp["rules"], ensure_ascii=False), json.dumps(comp["items"], ensure_ascii=False),
                    json.dumps(comp["missing_skus"], ensure_ascii=False), comp["unit_cost_usd"], comp["unit_price"],
                    comp["total_price"], comp["lead_days"], quote_id,
                ),
            )
            row = cur.fetchone()
            if comp["status"] == "draft":
                pdf_path = generate_quote_pdf(row)
                cur.execute("UPDATE quotes SET pdf_path = %s WHERE id = %s RETURNING *", (pdf_path, quote_id))
                row = cur.fetchone()
        conn.commit()
    await emit_event("quote", "quote", quote_id, "info", f"报价 {row['qid']} 更新为 v{row['version']} ({row['status']})")
    return row


@router.post("/quotes/{quote_id}/submit")
async def submit_quote(quote_id: int, user: dict = Depends(require_perm("agent_quote_submit"))):
    assert_rel_lead_allowed(user, "quotes", quote_id)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM quotes WHERE id = %s", (quote_id,))
            row = cur.fetchone()
            if not row or row["status"] != "draft":
                raise HTTPException(status_code=400, detail="仅草稿状态的报价可提交审批")
            cur.execute("UPDATE quotes SET status = 'pending_approval', updated_at = NOW() WHERE id = %s RETURNING *", (quote_id,))
            row = cur.fetchone()
        conn.commit()
    await emit_event("quote", "quote", quote_id, "rev", f"报价 {row['qid']} v{row['version']} 已提交审批")
    return row


@router.post("/quotes/{quote_id}/approve")
async def approve_quote(quote_id: int, user: dict = Depends(require_perm("can_approve_quote"))):
    assert_rel_lead_allowed(user, "quotes", quote_id)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM quotes WHERE id = %s", (quote_id,))
            row = cur.fetchone()
            if not row or row["status"] != "pending_approval":
                raise HTTPException(status_code=400, detail="当前状态不可审批")
            cur.execute("UPDATE quotes SET status = 'approved_sent', updated_at = NOW() WHERE id = %s RETURNING *", (quote_id,))
            row = cur.fetchone()
            pdf_path = generate_quote_pdf(row)
            cur.execute("UPDATE quotes SET pdf_path = %s WHERE id = %s RETURNING *", (pdf_path, quote_id))
            row = cur.fetchone()
        conn.commit()
    await emit_event("quote", "quote", quote_id, "done", f"报价 {row['qid']} v{row['version']} 审批通过，等待客户确认")
    return row


@router.post("/quotes/{quote_id}/reject")
async def reject_quote(quote_id: int, req: RejectReq, user: dict = Depends(require_perm("can_approve_quote"))):
    assert_rel_lead_allowed(user, "quotes", quote_id)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE quotes SET status = 'draft', reject_reason = %s, updated_at = NOW()
                   WHERE id = %s AND status = 'pending_approval' RETURNING *""",
                (req.reason, quote_id),
            )
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=400, detail="仅待审批报价可退回")
        conn.commit()
    await emit_event("quote", "quote", quote_id, "rev", f"报价 {row['qid']} 被退回：{req.reason}")
    return row


@router.get("/quotes/{quote_id}/pdf")
def download_quote_pdf(quote_id: int, user: dict = Depends(require_any_perm("view_quotation", "agent_quote_create", "agent_quote_submit", "can_approve_quote"))):
    assert_rel_lead_allowed(user, "quotes", quote_id)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM quotes WHERE id = %s", (quote_id,))
            row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Quote not found")
    path = Path(row["pdf_path"]) if row["pdf_path"] else Path(generate_quote_pdf(row))
    if not path.exists():
        path = Path(generate_quote_pdf(row))
    return FileResponse(path, media_type="application/pdf", filename=f"{row['qid']}_v{row['version']}.pdf")


@router.post("/quotes/{quote_id}/confirm")
async def confirm_quote_order(quote_id: int, user: dict = Depends(require_any_perm("agent_order_prepare", "agent_order_handoff"))):
    assert_rel_lead_allowed(user, "quotes", quote_id)
    idem_key = f"order:quote:{quote_id}"
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT result_json FROM idempotency_keys WHERE idem_key = %s", (idem_key,))
            existing = cur.fetchone()
            if existing:
                return {"deduped": True, "order": existing["result_json"]}
            cur.execute("SELECT * FROM quotes WHERE id = %s", (quote_id,))
            q = cur.fetchone()
            if not q or q["status"] not in ("approved_sent", "confirmed"):
                raise HTTPException(status_code=400, detail="仅已审批报价可确认下单")
            oid = _next_code(cur, "SO", "orders", "oid")
            cur.execute(
                """INSERT INTO orders (oid, quote_id, lead_id, customer, currency, total_price)
                   VALUES (%s, %s, %s, %s, %s, %s) RETURNING *""",
                (oid, q["id"], q["lead_id"], q["customer"], q["currency"], q["total_price"]),
            )
            order = cur.fetchone()
            cur.execute("UPDATE quotes SET status = 'confirmed', updated_at = NOW() WHERE id = %s", (quote_id,))
            order_json = {
                "id": order["id"],
                "oid": order["oid"],
                "quote_id": order["quote_id"],
                "customer": order["customer"],
                "currency": order["currency"],
                "total_price": float(order["total_price"]),
                "status": order["status"],
                "erp_sync_status": order["erp_sync_status"],
            }
            cur.execute(
                "INSERT INTO idempotency_keys (idem_key, result_json) VALUES (%s, %s::jsonb)",
                (idem_key, json.dumps(order_json, ensure_ascii=False)),
            )
        conn.commit()
    await emit_event("quote", "order", order["id"], "done", f"已创建订单 {order['oid']}（幂等锁保护）")
    return {"deduped": False, "order": order_json}


@router.get("/orders")
def list_orders(user: dict = Depends(require_any_perm("view_order", "agent_order_prepare", "agent_order_handoff", "view_quotation"))):
    cv = allowed_country_variants(user)
    with pool.connection() as conn, conn.cursor() as cur:
        if cv:
            cur.execute("SELECT o.* FROM orders o JOIN crm_leads l ON l.id = o.lead_id WHERE LOWER(TRIM(l.country)) = ANY(%s) ORDER BY o.id DESC LIMIT 100", (cv,))
        else:
            cur.execute("SELECT * FROM orders ORDER BY id DESC LIMIT 100")
        return cur.fetchall()
