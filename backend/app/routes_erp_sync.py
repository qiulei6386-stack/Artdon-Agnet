"""Guangzhou ERP read-only sync endpoints and manual cost supplement routes."""
from datetime import date
import json
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from .auth import require_sync_token, require_user, require_perm, require_any_perm
from .db import pool
from .events import emit_event
from .gz_crm_index import gz_crm_index_stats, sync_gz_customers_snapshot
from .routes_erp_research import enrich_outbox_lead

router = APIRouter(prefix="/api/v1", tags=["erp-sync"])


class MaterialSyncItem(BaseModel):
    sku: str
    name: str
    unit_cost_usd: float | None = None
    stock_qty: int = 0
    lead_days: int = 20
    source: str = "gz_erp_sync"


class MaterialsSyncReq(BaseModel):
    items: list[MaterialSyncItem]


class FxSyncReq(BaseModel):
    rates: dict[str, float]
    as_of: str | None = None
    base: str = "EUR"
    source: str = "gz_reference_rates"


class CustomerIndexItem(BaseModel):
    gz_id: int = 0
    public_id: str = ""
    code: str = ""
    name: str = ""
    name_en: str = ""
    country_code: str = ""
    grade: str = ""
    domain: str = ""
    status: str = ""
    owner_name: str = ""
    email: str = ""
    phone: str = ""
    country: str = ""
    emails: list[str] = []
    phones: list[str] = []
    source: str = "gz_erp_customer"


class CustomersSyncReq(BaseModel):
    customers: list[CustomerIndexItem]
    prune: bool = True
    active_ids: list[int] | None = None


class ManualCostReq(BaseModel):
    sku: str
    name: str = ""
    unit_cost_usd: float


class GzCrmAckReq(BaseModel):
    status: str
    gz_customer_code: str = ""
    gz_customer_uuid: str = ""
    gz_owner_name: str = ""
    error: str = ""


@router.post("/sync/erp/materials")
async def sync_materials(req: MaterialsSyncReq, _tok: str = Depends(require_sync_token)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            for item in req.items:
                cur.execute(
                    """INSERT INTO erp_materials (sku, name, unit_cost_usd, stock_qty, lead_days, source, updated_at)
                       VALUES (%s, %s, %s, %s, %s, %s, NOW())
                       ON CONFLICT (sku) DO UPDATE SET
                         name = EXCLUDED.name,
                         unit_cost_usd = EXCLUDED.unit_cost_usd,
                         stock_qty = EXCLUDED.stock_qty,
                         lead_days = EXCLUDED.lead_days,
                         source = EXCLUDED.source,
                         updated_at = NOW()""",
                    (item.sku, item.name, item.unit_cost_usd, item.stock_qty, item.lead_days, item.source),
                )
        conn.commit()
    await emit_event("sync", "erp_materials", "batch", "info", f"已同步 {len(req.items)} 条广州物料成本与库存")
    return {"ok": True, "upserted": len(req.items)}


@router.post("/sync/erp/fx-rates")
async def sync_fx_rates(req: FxSyncReq, _tok: str = Depends(require_sync_token)):
    rates = req.rates or {}
    if req.base.upper() == "EUR":
        usd_per_eur = float(rates.get("USD") or 0)
        if usd_per_eur <= 0:
            raise HTTPException(status_code=400, detail="Missing USD rate in EUR-base payload")
        usd_rates = {code: round(float(val) / usd_per_eur, 6) for code, val in rates.items() if float(val) > 0}
        usd_rates["USD"] = 1.0
    else:
        usd_rates = {code: round(float(val), 6) for code, val in rates.items() if float(val) > 0}

    as_of_val = req.as_of or date.today().isoformat()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            for code in ("USD", "CNY", "EUR"):
                if code in usd_rates:
                    cur.execute(
                        """INSERT INTO erp_fx_rates (currency, rate_from_usd, as_of, source, updated_at)
                           VALUES (%s, %s, %s::date, %s, NOW())
                           ON CONFLICT (currency) DO UPDATE SET
                             rate_from_usd = EXCLUDED.rate_from_usd,
                             as_of = EXCLUDED.as_of,
                             source = EXCLUDED.source,
                             updated_at = NOW()""",
                        (code, usd_rates[code], as_of_val, req.source),
                    )
        conn.commit()
    await emit_event("sync", "erp_fx_rates", as_of_val, "info", f"已同步参考汇率（基准日 {as_of_val}）")
    return {"ok": True, "as_of": as_of_val, "rates_usd_base": {k: usd_rates.get(k) for k in ("USD", "CNY", "EUR") if k in usd_rates}}


@router.post("/erp/customers-index")
@router.post("/sync/erp/customers-index")
async def sync_customers_index(req: CustomersSyncReq, _tok: str = Depends(require_sync_token)):
    res = sync_gz_customers_snapshot([c.model_dump() for c in req.customers], prune=req.prune, active_ids=req.active_ids)
    if req.prune and res.get("synced"):
        await emit_event("sync", "erp_customers", "batch", "info",
                         f"已同步广州 CRM {res['synced']} 家客户索引（匹配已有 {res['matched_leads']} 家）")
    return res


@router.get("/erp/materials")
def list_materials(user: dict = Depends(require_any_perm("view_quotation", "agent_quote_create", "agent_quote_submit", "can_approve_quote"))):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT sku, name, unit_cost_usd, stock_qty, lead_days, source, updated_at FROM erp_materials ORDER BY sku")
            return cur.fetchall()


@router.post("/erp/materials/manual")
async def manual_cost(req: ManualCostReq, user: dict = Depends(require_perm("can_approve_quote"))):
    if req.unit_cost_usd <= 0:
        raise HTTPException(status_code=400, detail="成本必须大于 0")
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO erp_materials (sku, name, unit_cost_usd, source, updated_at)
                   VALUES (%s, %s, %s, '人工补录', NOW())
                   ON CONFLICT (sku) DO UPDATE SET
                     unit_cost_usd = EXCLUDED.unit_cost_usd,
                     source = '人工补录',
                     updated_at = NOW()
                   RETURNING sku, name, unit_cost_usd, source""",
                (req.sku.strip(), req.name.strip() or req.sku.strip(), req.unit_cost_usd),
            )
            row = cur.fetchone()
        conn.commit()
    await emit_event("erp", "material", req.sku, "info", f"人工补录物料 {req.sku} 成本：${req.unit_cost_usd:.2f}")
    return row


@router.get("/erp/fx-rates")
def list_fx_rates(user: dict = Depends(require_any_perm("view_quotation", "agent_quote_create", "agent_quote_submit", "can_approve_quote"))):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT currency, rate_from_usd, as_of, source, updated_at FROM erp_fx_rates ORDER BY currency")
            return cur.fetchall()


@router.get("/erp/sync-status")
def sync_status(user: dict = Depends(require_any_perm("view_system", "can_manage_llm", "view_quotation"))):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS total, COUNT(*) FILTER (WHERE unit_cost_usd IS NULL) AS missing_cost, MAX(updated_at) AS last_mat_sync FROM erp_materials")
            mat = cur.fetchone()
            cur.execute("SELECT MAX(as_of) AS fx_as_of, MAX(updated_at) AS last_fx_sync FROM erp_fx_rates")
            fx = cur.fetchone()
    return {**(mat or {}), **(fx or {}), "gz_crm_index": gz_crm_index_stats()}


@router.get("/erp/crm-outbox")
def get_crm_outbox(_tok: str = Depends(require_sync_token)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT l.id, l.name, l.country, l.city, l.domain, l.email, l.phone, l.contact, l.source, l.ai_note,
                          l.review_note, l.customer_level, l.profile_json, l.research_json,
                          l.gz_owner_name, l.gz_customer_uuid, l.gz_customer_code,
                          l.confirmed_by, l.confirmed_by_name, l.confirmed_by_gz_uid,
                          COALESCE(u.email, '') AS confirmed_by_email,
                          l.research_status, l.dossier_pdf_path, l.researched_at
                   FROM crm_leads l
                   LEFT JOIN users u ON lower(u.username) = lower(l.confirmed_by)
                   WHERE l.in_crm = TRUE AND l.gz_sync_status = 'pending' AND l.status <> 'dropped'
                   ORDER BY l.id ASC LIMIT 20"""
            )
            return {"leads": [enrich_outbox_lead(r) for r in cur.fetchall()]}


@router.post("/erp/crm-outbox/{lead_id}/ack")
async def ack_crm_outbox(lead_id: int, req: GzCrmAckReq, _tok: str = Depends(require_sync_token)):
    st = req.status if req.status in ("synced", "linked_existing", "failed") else "failed"
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE crm_leads
                   SET gz_sync_status = %s, gz_customer_code = %s, gz_customer_uuid = %s,
                       gz_owner_name = COALESCE(NULLIF(%s, ''), gz_owner_name), gz_sync_error = %s, updated_at = NOW()
                   WHERE id = %s RETURNING id, name, gz_sync_status, gz_customer_code, gz_owner_name""",
                (st, req.gz_customer_code[:40], req.gz_customer_uuid[:60], req.gz_owner_name.strip()[:60], req.error[:220], lead_id),
            )
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Lead not found")
        conn.commit()
    if st == "synced":
        msg = f"已写入广州真实 CRM：{row['name']} → {row['gz_customer_code']}（归属 {row['gz_owner_name']}）"
        ev_type = "done"
    elif st == "linked_existing":
        msg = f"广州 CRM 已存在该客户（自动去重关联）：{row['name']} → {row['gz_customer_code']}"
        ev_type = "done"
    else:
        msg = f"同步广州 CRM 失败（{row['name']}）：{req.error[:140]}"
        ev_type = "fail"
    await emit_event("lead", "lead", lead_id, ev_type, msg)
    return row
