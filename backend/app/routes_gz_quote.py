"""FastAPI user routes for Guangzhou ERP quotation calculation, official format PDF, push, and approval gate."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
from typing import Any
from urllib.parse import quote
from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel
from .auth import require_perm, require_user, require_any_perm
from .country_scope import allowed_country_variants, assert_lead_allowed, assert_rel_lead_allowed
from .db import pool
from .events import emit_event
from .gz_bridge_client import gz_fetch_supplier_product_image, resolve_bridge_actor
from .gz_quote_engine import calculate_gz_quote, parse_gz_command
from .gz_quote_img import parse_gz_quote_image
from .gz_quote_pdf import render_gz_quote_pdf
from .gz_quote_store import (
    find_bom, get_component, get_doc_profiles, get_gz_customer, get_policy_and_fx,
    search_components, search_gz_customers,
)
from .gz_quote_third_party import enrich_parse_with_third_party, resolve_bom_or_third_party
from .gz_quote_visual import THUMB_DIR, is_visual_ready, safe_thumb_name
from .gz_third_party_lookup import cached_supplier_bridge, lookup_gz_catalog_and_bom

router = APIRouter(prefix="/api/v1", tags=["gz-quote"])


class ParseReq(BaseModel):
    command: str


class CalcReq(BaseModel):
    model: str
    led_code: str = ""
    driver_code: str = ""
    optic_code: str = ""
    connector_code: str = ""
    exclude_driver: bool = False
    qty: int = 100
    currency: str = "USD"
    customer_level: str = "P3"
    pricing_mode: str = "level"
    multiplier: float | None = None
    margin_pct: float | None = None
    manual_price: float | None = None
    finish_color: str = "Matt Black"
    dimensions: str = ""
    moq: int = 100
    discount_pct: float | None = None
    specs: dict[str, str] | None = None
    notes: str = ""


class SaveQuoteReq(CalcReq):
    customer: str = ""
    gz_customer_uuid: str = ""
    lead_id: int | None = None
    header_id: int = 1
    terms_id: int = 3
    bank_id: int = 3
    customer_code: str = ""
    valid_until: str = ""
    source_command: str = ""
    auto_push_gz: bool = True
    submit_gz_review: bool = False


def _terms_defaults(terms_id: int, profiles: dict[str, Any]) -> tuple[str, str, str, str]:
    pay, trade, deliv = "30% Deposit before production, 70% payment before shipment", "EXWORK", "25-35 Days After Confirmed"
    for it in profiles.get("terms") or []:
        if int(it.get("id") or 0) == int(terms_id or 3):
            raw = (it.get("value") or {}).get("terms_json") or "[]"
            rows = json.loads(raw) if isinstance(raw, str) else raw
            for pair in rows or []:
                k, v = str(pair[0] or "").lower(), str(pair[1] or "").strip()
                if v and v != "/":
                    if "payment" in k:
                        pay = v
                    elif "price terms" in k:
                        trade = v
                    elif "delivery" in k:
                        deliv = v
            break
    valid = (datetime.now(timezone.utc) + timedelta(days=15)).strftime("%Y-%m-%d")
    return pay, trade, deliv, valid


@router.get("/gz-quotes/status")
async def gz_quote_status(user: dict = Depends(require_any_perm("view_quotation", "agent_quote_create", "agent_quote_submit", "can_approve_quote"))):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS boms FROM gz_bom_models")
            boms = int(cur.fetchone()["boms"])
            cur.execute("SELECT COUNT(*) AS comps, COUNT(*) FILTER (WHERE unit_cost_cny > 0) AS priced FROM gz_quote_components")
            c = cur.fetchone()
            cur.execute("SELECT COUNT(*) AS std FROM gz_quote_std_configs")
            std = int(cur.fetchone()["std"])
            cur.execute("SELECT COUNT(*) AS custs FROM gz_erp_customers")
            custs = int(cur.fetchone()["custs"])
            cur.execute("SELECT COUNT(*) AS vis FROM gz_bom_visual")
            vis = int(cur.fetchone()["vis"])
    return {
        **get_policy_and_fx(), "doc_profiles": get_doc_profiles(),
        "bom_count": boms, "component_count": int(c["comps"]),
        "priced_components": int(c["priced"]), "std_config_count": std, "customer_count": custs,
        "visual_count": vis, "visual_ready": is_visual_ready(),
        "supplier_bridge": await cached_supplier_bridge(user),
    }


@router.get("/gz-quotes/bom-thumb/{model:path}")
def gz_bom_thumb(model: str):
    fp = THUMB_DIR / safe_thumb_name(model)
    if not fp.is_file():
        raise HTTPException(status_code=404, detail="缩略图不存在")
    return Response(content=fp.read_bytes(), media_type="image/jpeg",
                    headers={"Cache-Control": "public, max-age=604800"})


@router.get("/gz-quotes/third-party-image/{image_id}")
async def gz_third_party_image(image_id: str):
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,64}", image_id):
        raise HTTPException(status_code=400, detail="无效图片ID")
    actor = resolve_bridge_actor(None)
    res = await gz_fetch_supplier_product_image(actor, image_id, kind="thumb")
    return Response(content=res["content"], media_type=res.get("content_type") or "image/jpeg",
                    headers={"Cache-Control": "public, max-age=3600"})


@router.get("/gz-quotes/search")
async def gz_quote_search(kind: str = "bom", q: str = "", limit: int = 12, user: dict = Depends(require_any_perm("view_quotation", "agent_quote_create", "agent_quote_submit", "can_approve_quote"))):
    if kind == "customer":
        return {"items": search_gz_customers(q, limit=min(25, limit))}
    if kind == "bom":
        _, cands = find_bom(q or ".")
        tp_hits: list[dict[str, Any]] = []
        if q.strip() and q.strip() != ".":
            tp_hits = (await lookup_gz_catalog_and_bom(user, q.strip(), limit=min(10, limit))).get("third_party_products") or []
        return {"items": cands[:min(25, limit)], "third_party_hits": tp_hits}
    slot = kind if kind in ("led", "driver", "optic", "connector") else ""
    return {"items": search_components(slot, q, limit=min(25, limit))}


@router.get("/gz-quotes/std-configs")
def gz_quote_std_configs(_user: dict = Depends(require_any_perm("view_quotation", "agent_quote_create", "agent_quote_submit", "can_approve_quote"))):
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT id, name, power_range, installation, dimming_tag, series, components_json, specs_json
               FROM gz_quote_std_configs ORDER BY name ASC LIMIT 80"""
        )
        rows = cur.fetchall()
    return {"items": rows}


@router.post("/gz-quotes/parse")
async def gz_quote_parse(req: ParseReq, user: dict = Depends(require_perm("agent_quote_create"))):
    res = await parse_gz_command(req.command)
    return await enrich_parse_with_third_party(res, user, extra_text=req.command)


@router.post("/gz-quotes/parse-image")
async def gz_quote_parse_image(
    file: UploadFile = File(...),
    note: str = Form(""),
    user: dict = Depends(require_perm("agent_quote_create")),
):
    data = await file.read()
    res = await parse_gz_quote_image(data, file.content_type or "image/png", extra_text=note)
    return await enrich_parse_with_third_party(res, user, extra_text=note, image_bytes=data)


@router.post("/gz-quotes/calculate")
async def gz_quote_calculate(req: CalcReq, user: dict = Depends(require_perm("agent_quote_create"))):
    bom, _ = await resolve_bom_or_third_party(req.model, user)
    if not bom:
        raise HTTPException(status_code=404, detail=f"未在广州 ERP BOM 库或第三方资料库找到型号：{req.model}")
    led = get_component(req.led_code) if req.led_code else None
    drv = get_component(req.driver_code) if (req.driver_code and not req.exclude_driver) else None
    opt = get_component(req.optic_code) if req.optic_code else None
    conn_comp = get_component(req.connector_code) if req.connector_code else None
    return calculate_gz_quote(
        bom, led=led, driver=drv, optic=opt, connector=conn_comp, exclude_driver=req.exclude_driver,
        qty=req.qty, currency=req.currency, customer_level=req.customer_level, pricing_mode=req.pricing_mode,
        multiplier=req.multiplier, margin_pct=req.margin_pct, manual_price=req.manual_price,
        finish_color=req.finish_color, specs=req.specs, dimensions=req.dimensions,
        moq=req.moq, discount_pct=req.discount_pct, notes=req.notes,
    )


@router.post("/gz-quotes")
async def save_gz_quote(req: SaveQuoteReq, user: dict = Depends(require_perm("agent_quote_create"))):
    if req.lead_id is not None: assert_lead_allowed(user, req.lead_id)
    bom, _ = await resolve_bom_or_third_party(req.model, user)
    if not bom:
        raise HTTPException(status_code=404, detail=f"未找到型号：{req.model}")
    led = get_component(req.led_code) if req.led_code else None
    drv = get_component(req.driver_code) if (req.driver_code and not req.exclude_driver) else None
    opt = get_component(req.optic_code) if req.optic_code else None
    conn_comp = get_component(req.connector_code) if req.connector_code else None
    bd = calculate_gz_quote(
        bom, led=led, driver=drv, optic=opt, connector=conn_comp, exclude_driver=req.exclude_driver,
        qty=req.qty, currency=req.currency, customer_level=req.customer_level, pricing_mode=req.pricing_mode,
        multiplier=req.multiplier, margin_pct=req.margin_pct, manual_price=req.manual_price,
        finish_color=req.finish_color, specs=req.specs, dimensions=req.dimensions,
        moq=req.moq, discount_pct=req.discount_pct, notes=req.notes,
    )
    cust_row = get_gz_customer(req.gz_customer_uuid) or ((search_gz_customers(req.customer, 1) or [None])[0] if req.customer.strip() else None)
    gz_uuid = (cust_row or {}).get("public_id") or req.gz_customer_uuid.strip()
    gz_code = (cust_row or {}).get("code") or ""
    cust_name = (req.customer.strip() or (cust_row or {}).get("name") or "待定客户")[:160]
    cust_addr = (cust_row or {}).get("address") or ""

    profiles = get_doc_profiles()
    pay, trade, deliv, valid = _terms_defaults(req.terms_id, profiles)
    valid_until = (req.valid_until or "").strip()[:32] or valid
    sync_st = "queued_submit" if req.submit_gz_review else ("queued_draft" if req.auto_push_gz else "local")
    ymd = datetime.now(timezone.utc).strftime("%Y%m%d")

    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COALESCE(MAX(id),0)+1 AS nxt FROM gz_quotes")
            qid = f"Q-GZ-{ymd}-{int(cur.fetchone()['nxt']):04d}"
            cur.execute(
                """INSERT INTO gz_quotes (qid, owner, lead_id, customer, gz_customer_uuid, gz_customer_code, customer_address,
                       header_id, terms_id, bank_id, finish_color, customer_code, notes, payment_terms, trade_terms, delivery_terms, valid_until,
                       gz_sync_status, model, led_code, driver_code, optic_code, qty, currency, customer_level, pricing_mode,
                       unit_cost_cny, unit_price, net_unit_price, net_total, gross_margin_pct, source_command, breakdown_json)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb) RETURNING *""",
                (qid, str(user["sub"]), req.lead_id, cust_name, gz_uuid, gz_code, cust_addr,
                 req.header_id, req.terms_id, req.bank_id, req.finish_color[:60], req.customer_code[:80], req.notes[:600],
                 pay, trade, deliv, valid_until, sync_st, bom["model"], req.led_code, "" if req.exclude_driver else req.driver_code,
                 req.optic_code, bd["qty"], bd["currency"], bd["customer_level"], bd["pricing_mode"],
                 bd["unit_cost_cny"], bd["list_unit_price"], bd["net_unit_price"], bd["net_total"],
                 bd["gross_margin_pct"], req.source_command, json.dumps(bd, ensure_ascii=False)),
            )
            row = cur.fetchone()
        conn.commit()
    pdf_path = render_gz_quote_pdf(row, bom, bd, profiles)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE gz_quotes SET pdf_path=%s WHERE id=%s", (pdf_path, row["id"]))
        conn.commit()
    await emit_event("quote", "gz_quote", row["id"], "done", f"广州格式报价 {qid}：{bom['model']} × {bd['qty']}（{sync_st}）")
    return {"id": row["id"], "qid": row["qid"], "gz_sync_status": sync_st, "pdf_path": pdf_path}


@router.get("/gz-quotes")
def list_gz_quotes(user: dict = Depends(require_any_perm("view_quotation", "agent_quote_create", "agent_quote_submit", "can_approve_quote"))):
    cv = allowed_country_variants(user)
    cols = "g.id, g.qid, g.owner, g.customer, g.gz_customer_uuid, g.gz_customer_code, g.header_id, g.terms_id, g.bank_id, g.finish_color, g.model, g.led_code, g.driver_code, g.qty, g.currency, g.customer_level, g.unit_cost_cny, g.net_unit_price, g.net_total, g.gross_margin_pct, g.status, g.gz_sync_status, g.gz_quote_id, g.gz_quote_number, g.gz_status, g.gz_version, g.gz_revision, g.gz_owner_name, g.gz_sync_error, g.external_sent_at, g.created_at"
    with pool.connection() as conn, conn.cursor() as cur:
        if cv: cur.execute(f"SELECT {cols} FROM gz_quotes g LEFT JOIN crm_leads l ON l.id = g.lead_id WHERE (g.lead_id IS NOT NULL AND LOWER(TRIM(l.country)) = ANY(%s)) OR (g.lead_id IS NULL AND lower(g.owner) = lower(%s)) ORDER BY g.id DESC LIMIT 30", (cv, str(user.get("sub") or "")))
        else: cur.execute(f"SELECT {cols} FROM gz_quotes g ORDER BY g.id DESC LIMIT 30")
        rows = cur.fetchall()
    return [{**r, "external_sent_at": r["external_sent_at"].isoformat() if r.get("external_sent_at") else None,
             "created_at": r["created_at"].isoformat() if r.get("created_at") else None} for r in rows]


def _queue_gz_state(quote_id: int, target_status: str) -> dict[str, Any]:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, qid, customer, gz_customer_uuid, gz_customer_code, customer_address, gz_status FROM gz_quotes WHERE id=%s", (quote_id,))
            cur_r = cur.fetchone()
            if not cur_r:
                raise HTTPException(status_code=404, detail="报价单不存在")
            if target_status == "queued_submit" and cur_r.get("gz_status") == "approved":
                raise HTTPException(status_code=409, detail="该报价单已由广州审批通过")
            gz_uuid, gz_code, c_name, c_addr = cur_r.get("gz_customer_uuid") or "", cur_r.get("gz_customer_code") or "", cur_r.get("customer") or "", cur_r.get("customer_address") or ""
            if not gz_uuid and c_name.strip():
                hit = (search_gz_customers(c_name.strip(), 1) or [None])[0]
                if hit:
                    gz_uuid, gz_code = hit.get("public_id") or "", hit.get("code") or ""
                    c_name, c_addr = (hit.get("name") or c_name)[:160], hit.get("address") or c_addr
            cur.execute(
                """UPDATE gz_quotes SET gz_sync_status=%s, gz_sync_error='', gz_customer_uuid=%s, gz_customer_code=%s,
                       customer=%s, customer_address=%s, updated_at=NOW()
                   WHERE id=%s RETURNING id, qid, gz_sync_status, gz_customer_code, customer""",
                (target_status, gz_uuid, gz_code, c_name, c_addr, quote_id),
            )
            row = cur.fetchone()
        conn.commit()
    return row


@router.post("/gz-quotes/{quote_id}/push-gz")
def queue_push_gz(quote_id: int, user: dict = Depends(require_perm("agent_quote_submit"))):
    assert_rel_lead_allowed(user, "gz_quotes", quote_id, owner_fallback=True)
    return _queue_gz_state(quote_id, "queued_draft")


@router.post("/gz-quotes/{quote_id}/submit-gz")
def queue_submit_gz(quote_id: int, user: dict = Depends(require_perm("can_approve_quote"))):
    assert_rel_lead_allowed(user, "gz_quotes", quote_id, owner_fallback=True)
    return _queue_gz_state(quote_id, "queued_submit")


@router.post("/gz-quotes/{quote_id}/approve")
def approve_gz_quote(quote_id: int, _user: dict = Depends(require_perm("can_approve_quote"))):
    raise HTTPException(status_code=409, detail="报价单须经广州 ERP 审批，请点击「提交广州审批」")


@router.post("/gz-quotes/{quote_id}/send-external")
async def send_external_gz_quote(quote_id: int, user: dict = Depends(require_perm("agent_quote_send_ext"))):
    assert_rel_lead_allowed(user, "gz_quotes", quote_id, owner_fallback=True)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM gz_quotes WHERE id=%s", (quote_id,))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="报价单不存在")
            if row.get("gz_status") != "approved":
                raise HTTPException(status_code=409, detail="须先经广州 ERP 审批通过后，才可从工作流外发给客户")
            cur.execute("UPDATE gz_quotes SET external_sent_at=NOW(), updated_at=NOW() WHERE id=%s", (quote_id,))
        conn.commit()
    qno = row.get("gz_quote_number") or row["qid"]
    await emit_event("quote", "gz_quote", quote_id, "done", f"正式报价单 {qno} 已确认外发：{row['customer']}")
    return {
        "ok": True, "qid": row["qid"], "gz_quote_number": qno,
        "pdf_url": f"/api/v1/gz-quotes/{quote_id}/pdf",
        "email_subject": f"Quotation {qno} - {row['model']} - Artdon Lighting",
        "email_body": f"Dear {row['customer']},\n\nPlease find attached our formal quotation {qno} ({row['currency']} {float(row['net_total'] or 0):,.2f}).\n\nBest regards,\nArtdon Lighting Limited",
    }


@router.get("/gz-quotes/{quote_id}/pdf")
def download_gz_quote_pdf(quote_id: int, user: dict = Depends(require_any_perm("view_quotation", "agent_quote_create", "agent_quote_submit", "can_approve_quote"))):
    assert_rel_lead_allowed(user, "gz_quotes", quote_id, owner_fallback=True)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT qid, gz_quote_number, pdf_path FROM gz_quotes WHERE id=%s", (quote_id,))
            row = cur.fetchone()
    if not row or not row.get("pdf_path") or not Path(row["pdf_path"]).is_file():
        raise HTTPException(status_code=404, detail="PDF 不存在")
    fname = (row.get("gz_quote_number") or row["qid"]) + ".pdf"
    return Response(content=Path(row["pdf_path"]).read_bytes(), media_type="application/pdf",
                    headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(fname)}"})
