"""Guangzhou ERP sync, quotation outbox push, ack, and approval status polling endpoints."""
import base64
import json
from typing import Any
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from .auth import require_sync_token
from .db import pool
from .events import emit_event
from .gz_quote_pdf import render_gz_quote_pdf
from .gz_quote_store import find_bom, get_doc_profiles
from .gz_quote_visual import FEATURE_DIM, THUMB_DIR, safe_thumb_name

router = APIRouter(prefix="/api/v1", tags=["gz-quote-sync"])


class CatalogSyncReq(BaseModel):
    fx: dict[str, Any] | None = None
    policy: dict[str, Any] | None = None
    std_configs: list[dict[str, Any]] = []
    boms: list[dict[str, Any]] = []
    components: list[dict[str, Any]] = []
    doc_profiles: dict[str, Any] | None = None
    customers: list[dict[str, Any]] = []


class GzQuoteAckReq(BaseModel):
    ok: bool = False
    status: str = "failed"
    gz_quote_id: str = ""
    gz_quote_number: str = ""
    gz_status: str = ""
    gz_version: int = 0
    gz_revision: int = 1
    gz_owner_name: str = ""
    error: str = ""
    record: dict[str, Any] = {}
    calculation: dict[str, Any] = {}


class GzStatusSyncReq(BaseModel):
    records: list[dict[str, Any]] = []


class VisualSyncReq(BaseModel):
    items: list[dict[str, Any]] = []


def rerender_gz_pdf(row: dict[str, Any]) -> str:
    bom, _ = find_bom(row.get("model") or "")
    bom = bom or {"model": row.get("model") or "", "name": row.get("model") or ""}
    bd = row.get("breakdown_json") if isinstance(row.get("breakdown_json"), dict) else {}
    return render_gz_quote_pdf(row, bom, bd, get_doc_profiles())


@router.post("/erp/quote-catalog-sync")
async def sync_gz_quote_catalog(req: CatalogSyncReq, _tok: str = Depends(require_sync_token)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            if req.fx or req.policy or req.doc_profiles:
                fx = req.fx or {}
                cur.execute(
                    """INSERT INTO gz_quote_policy (id, usd_rate, eur_rate, fx_version, fx_updated_at, policy_json, profiles_json, synced_at)
                       VALUES (1, %s, %s, %s, %s, %s::jsonb, %s::jsonb, NOW())
                       ON CONFLICT (id) DO UPDATE SET
                         usd_rate=COALESCE(EXCLUDED.usd_rate, gz_quote_policy.usd_rate),
                         eur_rate=COALESCE(EXCLUDED.eur_rate, gz_quote_policy.eur_rate),
                         fx_version=EXCLUDED.fx_version, fx_updated_at=EXCLUDED.fx_updated_at,
                         policy_json=CASE WHEN EXCLUDED.policy_json='{}'::jsonb THEN gz_quote_policy.policy_json ELSE EXCLUDED.policy_json END,
                         profiles_json=CASE WHEN EXCLUDED.profiles_json='{}'::jsonb THEN gz_quote_policy.profiles_json ELSE EXCLUDED.profiles_json END,
                         synced_at=NOW()""",
                    (float(fx.get("usd_rate") or 6.5), float(fx.get("eur_rate") or 7.8), int(fx.get("version") or 1),
                     str(fx.get("updated_at") or ""), json.dumps(req.policy or {}, ensure_ascii=False),
                     json.dumps(req.doc_profiles or {}, ensure_ascii=False)),
                )
            for s in req.std_configs:
                cur.execute(
                    """INSERT INTO gz_quote_std_configs (id, name, power_range, installation, dimming_tag, series, components_json, specs_json, synced_at)
                       VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,NOW())
                       ON CONFLICT (id) DO UPDATE SET name=EXCLUDED.name, power_range=EXCLUDED.power_range,
                         installation=EXCLUDED.installation, dimming_tag=EXCLUDED.dimming_tag, series=EXCLUDED.series,
                         components_json=EXCLUDED.components_json, specs_json=EXCLUDED.specs_json, synced_at=NOW()""",
                    (s["id"], s.get("name", ""), s.get("power_range", ""), s.get("installation", ""), s.get("dimming_tag", ""),
                     s.get("series", ""), json.dumps(s.get("components") or [], ensure_ascii=False), json.dumps(s.get("specs") or {}, ensure_ascii=False)),
                )
            for b in req.boms:
                cur.execute(
                    """INSERT INTO gz_bom_models (model, sheet_uid, name, stage, category, series, dimensions, cutout, image_url, drawing_url, notes, labor_cny, packaging_cny, base_cost_cny, rows_json, source_updated_at, synced_at)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,NOW())
                       ON CONFLICT (model) DO UPDATE SET sheet_uid=EXCLUDED.sheet_uid, name=EXCLUDED.name, stage=EXCLUDED.stage,
                         category=EXCLUDED.category, series=EXCLUDED.series, dimensions=EXCLUDED.dimensions, cutout=EXCLUDED.cutout,
                         image_url=EXCLUDED.image_url, drawing_url=EXCLUDED.drawing_url, notes=EXCLUDED.notes,
                         labor_cny=EXCLUDED.labor_cny, packaging_cny=EXCLUDED.packaging_cny, base_cost_cny=EXCLUDED.base_cost_cny,
                         rows_json=EXCLUDED.rows_json, source_updated_at=EXCLUDED.source_updated_at, synced_at=NOW()""",
                    (b["model"], b.get("sheet_uid", ""), b.get("name", ""), b.get("stage", ""), b.get("category", ""),
                     b.get("series", ""), b.get("dimensions", ""), b.get("cutout", ""), b.get("image_url", ""), b.get("drawing_url", ""),
                     b.get("notes", ""), float(b.get("labor_cny") or 0), float(b.get("packaging_cny") or 0),
                     float(b.get("base_cost_cny") or 0), json.dumps(b.get("rows") or [], ensure_ascii=False), b.get("updated_at", "")),
                )
            for c in req.components:
                cur.execute(
                    """INSERT INTO gz_quote_components (item_code, slot, item_name, spec, std_material, latest_purchase, unit_cost_cny, source_synced_at, synced_at)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,NOW())
                       ON CONFLICT (item_code) DO UPDATE SET slot=EXCLUDED.slot, item_name=EXCLUDED.item_name, spec=EXCLUDED.spec,
                         std_material=EXCLUDED.std_material, latest_purchase=EXCLUDED.latest_purchase, unit_cost_cny=EXCLUDED.unit_cost_cny,
                         source_synced_at=EXCLUDED.source_synced_at, synced_at=NOW()""",
                    (c["item_code"], c.get("slot", "extra"), c.get("item_name", ""), c.get("spec", ""),
                     c.get("std_material"), c.get("latest_purchase"), c.get("unit_cost_cny"), c.get("synced_at", "")),
                )
            for cu in req.customers:
                cur.execute(
                    """INSERT INTO gz_erp_customers (public_id, code, name, name_en, country_code, address, owner_user_id, synced_at)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,NOW())
                       ON CONFLICT (public_id) DO UPDATE SET code=EXCLUDED.code, name=EXCLUDED.name, name_en=EXCLUDED.name_en,
                         country_code=EXCLUDED.country_code, address=EXCLUDED.address, owner_user_id=EXCLUDED.owner_user_id, synced_at=NOW()""",
                    (cu["public_id"], cu.get("code", ""), cu.get("name", ""), cu.get("name_en", ""),
                     cu.get("country_code", ""), cu.get("address", ""), int(cu.get("owner_user_id") or 0)),
                )
        conn.commit()
    return {"ok": True, "boms": len(req.boms), "components": len(req.components), "customers": len(req.customers)}


@router.post("/erp/quote-visual-sync")
async def sync_gz_quote_visual(req: VisualSyncReq, _tok: str = Depends(require_sync_token)):
    THUMB_DIR.mkdir(parents=True, exist_ok=True)
    saved = 0
    with pool.connection() as conn:
        with conn.cursor() as cur:
            for it in req.items[:100]:
                model = str(it.get("model") or "").strip()
                if not model:
                    continue
                try:
                    vec = base64.b64decode(str(it.get("vec_b64") or ""), validate=True)
                except Exception:
                    continue
                if len(vec) != FEATURE_DIM * 4:
                    continue
                img_url = str(it.get("image_url") or "").strip()
                thumb_b64 = str(it.get("thumb_b64") or "").strip()
                if thumb_b64:
                    try:
                        raw_thumb = base64.b64decode(thumb_b64, validate=True)
                        if 64 <= len(raw_thumb) <= 300_000:
                            (THUMB_DIR / safe_thumb_name(model)).write_bytes(raw_thumb)
                            if not img_url or not img_url.startswith("https://"):
                                img_url = f"/api/v1/gz-quotes/bom-thumb/{model}"
                    except Exception:
                        pass
                cur.execute(
                    """INSERT INTO gz_bom_visual (model, image_sha, image_url, vec, updated_at)
                       VALUES (%s, %s, %s, %s, NOW())
                       ON CONFLICT (model) DO UPDATE SET image_sha=EXCLUDED.image_sha,
                         image_url=COALESCE(NULLIF(EXCLUDED.image_url,''), gz_bom_visual.image_url),
                         vec=EXCLUDED.vec, updated_at=NOW()""",
                    (model, str(it.get("image_sha") or "")[:64], img_url[:300], vec),
                )
                if img_url:
                    cur.execute(
                        "UPDATE gz_bom_models SET image_url=%s WHERE model=%s AND (image_url='' OR image_url LIKE '/new_erp_media/%%')",
                        (img_url[:300], model),
                    )
                saved += 1
        conn.commit()
    return {"ok": True, "saved": saved}


@router.get("/erp/gz-quote-outbox")
def get_gz_quote_outbox(_tok: str = Depends(require_sync_token)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM gz_quotes WHERE gz_sync_status IN ('queued_draft','queued_submit') ORDER BY id ASC LIMIT 20")
            pending = cur.fetchall()
            cur.execute("SELECT gz_quote_id FROM gz_quotes WHERE gz_quote_id <> '' AND gz_status IN ('draft','review') ORDER BY updated_at DESC LIMIT 50")
            poll_ids = [r["gz_quote_id"] for r in cur.fetchall()]
    for r in pending:
        for k in ("created_at", "updated_at", "gz_synced_at", "external_sent_at"):
            if r.get(k):
                r[k] = r[k].isoformat()
    return {"pending": pending, "poll_ids": poll_ids}


@router.post("/erp/gz-quote-outbox/{quote_id}/ack")
async def ack_gz_quote_outbox(quote_id: int, req: GzQuoteAckReq, _tok: str = Depends(require_sync_token)):
    st = req.status if req.status in ("synced", "failed") else "failed"
    snap = {"lines": req.record.get("lines") or [], "calculation": req.calculation or {}}
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE gz_quotes SET gz_sync_status=%s, gz_quote_id=COALESCE(NULLIF(%s,''), gz_quote_id),
                       gz_quote_number=COALESCE(NULLIF(%s,''), gz_quote_number),
                       gz_status=COALESCE(NULLIF(%s,''), gz_status), gz_version=GREATEST(gz_version,%s),
                       gz_revision=GREATEST(gz_revision,%s), gz_owner_name=COALESCE(NULLIF(%s,''), gz_owner_name),
                       gz_sync_error=%s, gz_snapshot_json=%s::jsonb, gz_synced_at=NOW(),
                       status=CASE WHEN %s='approved' THEN 'approved' ELSE status END, updated_at=NOW()
                   WHERE id=%s RETURNING *""",
                (st, req.gz_quote_id[:60], req.gz_quote_number[:64], req.gz_status[:24], req.gz_version, req.gz_revision,
                 req.gz_owner_name[:80], req.error[:220], json.dumps(snap, ensure_ascii=False), req.gz_status[:24], quote_id),
            )
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Quote not found")
        conn.commit()
    if st == "synced":
        pdf_path = rerender_gz_pdf(row)
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE gz_quotes SET pdf_path=%s WHERE id=%s", (pdf_path, quote_id))
            conn.commit()
    ev_msg = f"已推入广州报价草稿 {row['gz_quote_number']}（{row['gz_status']}）" if st == "synced" else f"推送广州失败：{req.error[:140]}"
    await emit_event("quote", "gz_quote", quote_id, "done" if st == "synced" else "fail", ev_msg)
    return {"ok": True, "gz_sync_status": st, "gz_quote_number": row.get("gz_quote_number")}


@router.post("/erp/gz-quote-status-sync")
async def sync_gz_quote_status(req: GzStatusSyncReq, _tok: str = Depends(require_sync_token)):
    updated = 0
    for rec in req.records[:50]:
        gid = str(rec.get("gz_quote_id") or "")
        if not gid:
            continue
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM gz_quotes WHERE gz_quote_id=%s LIMIT 1", (gid,))
                row = cur.fetchone()
                if not row:
                    continue
                new_st = str(rec.get("gz_status") or row.get("gz_status") or "")
                new_ver = int(rec.get("gz_version") or row.get("gz_version") or 0)
                if new_st == row.get("gz_status") and new_ver == int(row.get("gz_version") or 0):
                    continue
                lines = rec.get("lines") or []
                new_tot = float(rec.get("total") or row.get("net_total") or 0)
                new_qty = int(float(lines[0]["qty"])) if len(lines) == 1 and lines[0].get("qty") else row["qty"]
                new_up = float(lines[0]["unitPrice"]) if len(lines) == 1 and lines[0].get("unitPrice") is not None else row["net_unit_price"]
                snap = {"lines": lines, "total": new_tot}
                cur.execute(
                    """UPDATE gz_quotes SET gz_status=%s, gz_version=%s, gz_revision=%s, gz_quote_number=%s,
                           qty=%s, net_unit_price=%s, net_total=%s, gz_snapshot_json=%s::jsonb,
                           status=CASE WHEN %s='approved' THEN 'approved' ELSE status END, updated_at=NOW()
                       WHERE id=%s RETURNING *""",
                    (new_st, new_ver, int(rec.get("gz_revision") or 1), str(rec.get("gz_quote_number") or row["gz_quote_number"]),
                     new_qty, new_up, new_tot, json.dumps(snap, ensure_ascii=False), new_st, row["id"]),
                )
                row2 = cur.fetchone()
            conn.commit()
        pdf_path = rerender_gz_pdf(row2)
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE gz_quotes SET pdf_path=%s WHERE id=%s", (pdf_path, row["id"]))
            conn.commit()
        updated += 1
        await emit_event("quote", "gz_quote", row["id"], "done", f"广州报价单 {row2['gz_quote_number']} 状态更新为「{new_st}」（v{new_ver}）")
    return {"ok": True, "updated": updated}
