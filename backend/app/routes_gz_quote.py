"""FastAPI routes for Guangzhou ERP quote catalog sync, live calculation, persistence, and PDF export."""
from datetime import datetime, timezone
from html import escape
import json
from pathlib import Path
from typing import Any
from urllib.parse import quote
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from weasyprint import HTML
from .auth import require_sync_token, require_user
from .config import settings
from .db import pool
from .events import emit_event
from .gz_quote_engine import calculate_gz_quote, parse_gz_command
from .gz_quote_store import find_bom, get_component, get_policy_and_fx, search_components

router = APIRouter(prefix="/api/v1", tags=["gz-quote"])


class CatalogSyncReq(BaseModel):
    fx: dict[str, Any] | None = None
    policy: dict[str, Any] | None = None
    std_configs: list[dict[str, Any]] = []
    boms: list[dict[str, Any]] = []
    components: list[dict[str, Any]] = []


class ParseReq(BaseModel):
    command: str


class CalcReq(BaseModel):
    model: str
    led_code: str = ""
    driver_code: str = ""
    optic_code: str = ""
    exclude_driver: bool = False
    qty: int = 100
    currency: str = "USD"
    customer_level: str = "P3"
    pricing_mode: str = "level"
    multiplier: float | None = None
    margin_pct: float | None = None
    manual_price: float | None = None


class SaveQuoteReq(CalcReq):
    customer: str = ""
    lead_id: int | None = None
    source_command: str = ""


@router.post("/erp/quote-catalog-sync")
async def sync_gz_quote_catalog(req: CatalogSyncReq, _tok: str = Depends(require_sync_token)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            if req.fx or req.policy:
                fx = req.fx or {}
                cur.execute(
                    """INSERT INTO gz_quote_policy (id, usd_rate, eur_rate, fx_version, fx_updated_at, policy_json, synced_at)
                       VALUES (1, %s, %s, %s, %s, %s::jsonb, NOW())
                       ON CONFLICT (id) DO UPDATE SET
                         usd_rate=COALESCE(EXCLUDED.usd_rate, gz_quote_policy.usd_rate),
                         eur_rate=COALESCE(EXCLUDED.eur_rate, gz_quote_policy.eur_rate),
                         fx_version=EXCLUDED.fx_version, fx_updated_at=EXCLUDED.fx_updated_at,
                         policy_json=CASE WHEN EXCLUDED.policy_json='{}'::jsonb THEN gz_quote_policy.policy_json ELSE EXCLUDED.policy_json END,
                         synced_at=NOW()""",
                    (float(fx.get("usd_rate") or 6.5), float(fx.get("eur_rate") or 7.8), int(fx.get("version") or 1),
                     str(fx.get("updated_at") or ""), json.dumps(req.policy or {}, ensure_ascii=False)),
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
        conn.commit()
    return {"ok": True, "boms": len(req.boms), "components": len(req.components), "std_configs": len(req.std_configs)}


@router.get("/gz-quotes/status")
def gz_quote_status(_user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS boms FROM gz_bom_models")
            boms = int(cur.fetchone()["boms"])
            cur.execute("SELECT COUNT(*) AS comps, COUNT(*) FILTER (WHERE unit_cost_cny > 0) AS priced FROM gz_quote_components")
            c = cur.fetchone()
            cur.execute("SELECT COUNT(*) AS std FROM gz_quote_std_configs")
            std = int(cur.fetchone()["std"])
    return {**get_policy_and_fx(), "bom_count": boms, "component_count": int(c["comps"]), "priced_components": int(c["priced"]), "std_config_count": std}


@router.get("/gz-quotes/search")
def gz_quote_search(kind: str = "bom", q: str = "", limit: int = 12, _user: dict = Depends(require_user)):
    if kind == "bom":
        _, cands = find_bom(q or ".")
        return {"items": cands[:min(25, limit)]}
    slot = kind if kind in ("led", "driver", "optic", "connector") else ""
    return {"items": search_components(slot, q, limit=min(25, limit))}


@router.post("/gz-quotes/parse")
async def gz_quote_parse(req: ParseReq, _user: dict = Depends(require_user)):
    return await parse_gz_command(req.command)


@router.post("/gz-quotes/calculate")
def gz_quote_calculate(req: CalcReq, _user: dict = Depends(require_user)):
    bom, _ = find_bom(req.model)
    if not bom:
        raise HTTPException(status_code=404, detail=f"未在广州 ERP BOM 库找到型号：{req.model}")
    led = get_component(req.led_code) if req.led_code else None
    drv = get_component(req.driver_code) if (req.driver_code and not req.exclude_driver) else None
    opt = get_component(req.optic_code) if req.optic_code else None
    return calculate_gz_quote(
        bom, led=led, driver=drv, optic=opt, exclude_driver=req.exclude_driver,
        qty=req.qty, currency=req.currency, customer_level=req.customer_level,
        pricing_mode=req.pricing_mode, multiplier=req.multiplier, margin_pct=req.margin_pct, manual_price=req.manual_price,
    )


def _render_gz_pdf(row: dict[str, Any], bom: dict[str, Any], bd: dict[str, Any]) -> str:
    pdf_dir = Path(settings.pdf_dir) / "gz_quotes"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    out = pdf_dir / f"{row['qid']}.pdf"
    comps_html = "".join(
        f"<tr><td>{escape(c['label'])}</td><td>{escape(c['item_code'])}</td><td>{escape(c['item_name'])}<br><small>{escape(c.get('spec',''))}</small></td><td class='r'>¥{c['unit_cost_cny']:.2f}</td></tr>"
        for c in (bd.get("components") or [])
    )
    tiers_html = "".join(
        f"<tr><td>≥ {t['qty']}</td><td>{t['discount_pct']}%</td><td>{escape(bd['currency'])} {t['net_unit_price']:.2f}</td><td>{escape(bd['currency'])} {t['net_total']:,.2f}</td><td>{t['gross_margin_pct']}%</td></tr>"
        for t in (bd.get("tier_table") or [])
    )
    html = f"""<!doctype html><html><head><meta charset="utf-8"><style>
      @page{{size:A4;margin:16mm 14mm}} body{{font-family:'WenQuanYi Zen Hei',sans-serif;color:#0f172a;font-size:12px}}
      h1{{margin:0 0 4px;font-size:20px}} .mut{{color:#64748b}} .box{{border:1px solid #cbd5e1;border-radius:6px;padding:10px;margin:10px 0}}
      table{{width:100%;border-collapse:collapse;margin-top:6px}} th,td{{border:1px solid #cbd5e1;padding:6px 8px;text-align:left;vertical-align:top}}
      th{{background:#f1f5f9;font-size:11px}} .r{{text-align:right}} .big{{font-size:18px;font-weight:700;color:#1d4ed8}}
    </style></head><body>
      <h1>ARTDON LIGHTING · QUOTATION ({escape(row['qid'])})</h1>
      <div class="mut">客户：{escape(row['customer'] or '待定客户')} · 客户等级：{escape(row['customer_level'])} · 币种：{escape(bd['currency'])} (1 {escape(bd['currency'])} = {bd['rate_cny']} CNY)</div>
      <div class="box"><b>产品型号：{escape(bom['model'])} · {escape(bom['name'])}</b><br>尺寸：{escape(bom.get('dimensions') or '—')} &nbsp; 开孔：{escape(bom.get('cutout') or '—')} &nbsp; 数量：{bd['qty']} PCS
        <div class="big" style="margin-top:6px">折后单价：{escape(bd['currency'])} {bd['net_unit_price']:.2f} &nbsp;|&nbsp; 合计：{escape(bd['currency'])} {bd['net_total']:,.2f}</div>
        <div class="mut">BOM 基准 ¥{bd['bom_base_cost_cny']:.2f} − 替换 ¥{bd['replaced_cost_cny']:.2f} + 选配 ¥{bd['components_cost_cny']:.2f} = 单件成本 ¥{bd['unit_cost_cny']:.2f} ({escape(bd['currency'])} {bd['unit_cost']:.2f}) · 毛利率 {bd['gross_margin_pct']}%</div>
      </div>
      <h3>选配主件明细（广州易飞物料）</h3><table><tr><th>位置</th><th>料号</th><th>品名与规格</th><th class="r">单价</th></tr>{comps_html or '<tr><td colspan="4">按标准整灯 BOM</td></tr>'}</table>
      <h3>阶梯数量参考报价（广州 ERP 策略）</h3><table><tr><th>起订量</th><th>折扣</th><th>折后单价</th><th>总金额</th><th>毛利率</th></tr>{tiers_html}</table>
    </body></html>"""
    HTML(string=html).write_pdf(str(out))
    return str(out)


@router.post("/gz-quotes")
async def save_gz_quote(req: SaveQuoteReq, user: dict = Depends(require_user)):
    bom, _ = find_bom(req.model)
    if not bom:
        raise HTTPException(status_code=404, detail=f"未找到型号：{req.model}")
    led = get_component(req.led_code) if req.led_code else None
    drv = get_component(req.driver_code) if (req.driver_code and not req.exclude_driver) else None
    opt = get_component(req.optic_code) if req.optic_code else None
    bd = calculate_gz_quote(
        bom, led=led, driver=drv, optic=opt, exclude_driver=req.exclude_driver,
        qty=req.qty, currency=req.currency, customer_level=req.customer_level,
        pricing_mode=req.pricing_mode, multiplier=req.multiplier, margin_pct=req.margin_pct, manual_price=req.manual_price,
    )
    ymd = datetime.now(timezone.utc).strftime("%Y%m%d")
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COALESCE(MAX(id),0)+1 AS nxt FROM gz_quotes")
            qid = f"Q-GZ-{ymd}-{int(cur.fetchone()['nxt']):04d}"
            cur.execute(
                """INSERT INTO gz_quotes (qid, owner, lead_id, customer, model, led_code, driver_code, optic_code, qty, currency,
                       customer_level, pricing_mode, unit_cost_cny, unit_price, net_unit_price, net_total, gross_margin_pct, source_command, breakdown_json)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb) RETURNING *""",
                (qid, str(user["sub"]), req.lead_id, req.customer.strip() or "待定客户", bom["model"],
                 req.led_code, "" if req.exclude_driver else req.driver_code, req.optic_code,
                 bd["qty"], bd["currency"], bd["customer_level"], bd["pricing_mode"],
                 bd["unit_cost_cny"], bd["list_unit_price"], bd["net_unit_price"], bd["net_total"],
                 bd["gross_margin_pct"], req.source_command, json.dumps(bd, ensure_ascii=False)),
            )
            row = cur.fetchone()
        conn.commit()
    pdf_path = _render_gz_pdf(row, bom, bd)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE gz_quotes SET pdf_path=%s WHERE id=%s", (pdf_path, row["id"]))
        conn.commit()
    row["pdf_path"] = pdf_path
    await emit_event("quote", "gz_quote", row["id"], "done", f"广州真实报价单 {qid}：{bom['model']} × {bd['qty']} = {bd['currency']} {bd['net_total']:,.2f}")
    return {**row, "created_at": row["created_at"].isoformat(), "updated_at": row["updated_at"].isoformat()}


@router.get("/gz-quotes")
def list_gz_quotes(_user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, qid, owner, customer, model, led_code, driver_code, qty, currency, customer_level, unit_cost_cny, net_unit_price, net_total, gross_margin_pct, status, created_at FROM gz_quotes ORDER BY id DESC LIMIT 30")
            rows = cur.fetchall()
    return [{**r, "created_at": r["created_at"].isoformat() if r.get("created_at") else None} for r in rows]


@router.post("/gz-quotes/{quote_id}/approve")
def approve_gz_quote(quote_id: int, _user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE gz_quotes SET status='approved', updated_at=NOW() WHERE id=%s RETURNING id, qid, status", (quote_id,))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="报价单不存在")
        conn.commit()
    return row


@router.get("/gz-quotes/{quote_id}/pdf")
def download_gz_quote_pdf(quote_id: int, _user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT qid, pdf_path FROM gz_quotes WHERE id=%s", (quote_id,))
            row = cur.fetchone()
    if not row or not row.get("pdf_path") or not Path(row["pdf_path"]).is_file():
        raise HTTPException(status_code=404, detail="PDF 不存在")
    return Response(content=Path(row["pdf_path"]).read_bytes(), media_type="application/pdf",
                    headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(row['qid'] + '.pdf')}"})
