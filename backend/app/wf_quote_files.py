"""Customer-safe PDF (WeasyPrint) & Excel (OpenPyXL + PIL) quotation generators for Stage 4."""
from __future__ import annotations

import base64
from datetime import datetime, timezone
from html import escape
from io import BytesIO
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.drawing.image import Image as XlImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from PIL import Image as PilImage
from weasyprint import HTML

from .config import settings
from .gz_bridge_client import gz_fetch_supplier_asset


def _pick_profile(items: list[dict[str, Any]], pid: int, default_id: int) -> dict[str, Any]:
    for it in items:
        if int(it.get("legacy_id") or it.get("id") or 0) == int(pid or default_id):
            return it.get("value") or {}
    for it in items:
        if int(it.get("legacy_id") or it.get("id") or 0) == default_id:
            return it.get("value") or {}
    return (items[0].get("value") or {}) if items else {}


async def fetch_quote_images(actor: str, lines: list[dict[str, Any]]) -> dict[int, tuple[bytes, str]]:
    """Fetch first verified Guangzhou COS thumbnail for each quotation line."""
    out: dict[int, tuple[bytes, str]] = {}
    for idx, ln in enumerate(lines, start=1):
        imgs = ln.get("images") or []
        if not imgs:
            continue
        im = imgs[0]
        local_p = str(im.get("local_path") or "").strip()
        if local_p and Path(local_p).is_file():
            try:
                out[idx] = (Path(local_p).read_bytes(), str(im.get("mime") or "image/png"))
                continue
            except Exception:
                pass
        vid, kind, slot = str(im.get("version_id") or ""), str(im.get("asset_kind") or ""), str(im.get("asset_slot") or "")
        if not (vid and kind and slot):
            continue
        try:
            res = await gz_fetch_supplier_asset(actor, vid, kind, slot)
            raw = res.get("content") or b""
            ct = res.get("content_type") or "image/jpeg"
            if raw:
                out[idx] = (raw, ct)
        except Exception:
            continue
    return out


def _img_data_uri(img_entry: tuple[bytes, str] | None) -> str:
    if not img_entry:
        return ""
    raw, ct = img_entry
    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:{ct};base64,{b64}"


def _currency_sym(cur: str) -> str:
    c = (cur or "USD").upper()
    return "¥" if c in ("CNY", "RMB") else ("€" if c == "EUR" else "$")


def render_wf_quote_pdf(quote: dict[str, Any], profiles: dict[str, Any], img_map: dict[int, tuple[bytes, str]]) -> str:
    """Render official customer-safe A4 quotation PDF (strictly omits internal cost & supplier)."""
    out_dir = Path(settings.pdf_dir) / "wf_quotes"
    out_dir.mkdir(parents=True, exist_ok=True)
    fname = f"{quote['quote_uid']}_v{quote.get('version', 1)}.pdf"
    out_path = out_dir / fname

    hdr = _pick_profile(profiles.get("header") or [], int(quote.get("header_id") or 1), 1)
    bnk = _pick_profile(profiles.get("bank") or [], int(quote.get("bank_id") or 3), 3)
    company = hdr.get("company") or "Artdon Lighting Limited"
    from_text = hdr.get("from_text") or "No.15 Zhihe 3rd Street, Yumin, Dongsheng Town, Zhongshan City, Guangdong, China"
    stamp = (hdr.get("stamp") or "Artdon Lighting Limited\n中 山 雅 大 光 电 有 限 公 司") if hdr.get("show_stamp", 1) else ""
    qno = str(quote.get("quote_number") or quote["quote_uid"])
    qdate = str(quote.get("created_at") or "")[:10] or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    cur = str(quote.get("currency") or "USD").upper()
    sym = _currency_sym(cur)
    draft_wm = '<div class="wm">DRAFT · INTERNAL REVIEW</div>' if quote.get("status") != "approved" else ""

    rows_html = []
    for idx, ln in enumerate(quote.get("lines_json") or [], start=1):
        uri = _img_data_uri(img_map.get(idx))
        pic = f'<img src="{uri}" style="max-width:68px;max-height:68px;object-fit:contain">' if uri else '<span style="color:#94a3b8;font-size:10px">No Image</span>'
        rows_html.append(
            f"<tr><td class='c'>{idx}</td><td class='c'>{pic}</td>"
            f"<td><b>{escape(str(ln.get('temp_product_id') or ''))}</b><br><span>{escape(str(ln.get('customer_description') or ''))}</span></td>"
            f"<td class='r'>{int(ln.get('qty') or 0)}</td>"
            f"<td class='r'>{sym}{float(ln.get('net_unit_price') or 0):.2f}</td>"
            f"<td class='r'><b>{sym}{float(ln.get('line_total') or 0):,.2f}</b></td></tr>"
        )

    fees_html = ""
    for lbl, fk in (("Packaging Fee", "packaging_fee"), ("Freight Fee", "freight_fee"), ("Other Charges", "other_fee")):
        fv = float(quote.get(fk) or 0)
        if fv > 0:
            fees_html += f"<tr><td colspan='5' class='r'>{lbl}</td><td class='r'>{sym}{fv:,.2f}</td></tr>"

    bank_txt = escape(str(bnk.get("text") or "Beneficiary: Artdon Lighting Limited")).replace("\n", "<br>")
    html = f"""<!doctype html><html><head><meta charset="utf-8"><style>
    @page{{size:A4;margin:14mm}}
    body{{font-family:'WenQuanYi Zen Hei','PingFang SC',sans-serif;font-size:11px;color:#0f172a;line-height:1.45}}
    .wm{{position:fixed;top:42%;left:14%;font-size:40px;color:rgba(148,163,184,.2);transform:rotate(-24deg);font-weight:700;pointer-events:none}}
    .hd{{display:flex;justify-content:space-between;border-bottom:2px solid #0f172a;padding-bottom:8px;margin-bottom:10px}}
    .hd h1{{margin:0;font-size:18px}} .meta{{display:flex;justify-content:space-between;margin-bottom:10px;gap:12px}}
    .box{{border:1px solid #cbd5e1;padding:8px;border-radius:4px;flex:1}}
    table{{width:100%;border-collapse:collapse;margin-top:8px}}
    th,td{{border:1px solid #cbd5e1;padding:6px;vertical-align:middle}}
    th{{background:#f1f5f9;font-weight:700;text-align:left}} .c{{text-align:center}} .r{{text-align:right}}
    .tot{{background:#f8fafc;font-size:12px}}
    .foot{{margin-top:12px;display:flex;justify-content:space-between;gap:14px}}
    </style></head><body>{draft_wm}
    <div class="hd"><div><h1>{escape(company)}</h1><div>{escape(from_text)}</div></div>
      <div class="r"><b style="font-size:16px">QUOTATION</b><br>No: {escape(qno)} (v{quote.get('version',1)})<br>Date: {escape(qdate)}</div></div>
    <div class="meta">
      <div class="box"><b>Customer:</b> {escape(str(quote.get('customer_name') or ''))}<br>
        <b>Customer Code:</b> {escape(str(quote.get('customer_code') or ''))}<br><b>Currency:</b> {cur}</div>
      <div class="box"><b>Trade Terms:</b> {escape(str(quote.get('trade_terms') or 'EXWORK'))}<br>
        <b>Payment:</b> {escape(str(quote.get('payment_terms') or ''))}<br>
        <b>Delivery:</b> {escape(str(quote.get('delivery_terms') or ''))} | <b>Valid:</b> {escape(str(quote.get('valid_until') or '15 days'))}</div>
    </div>
    <table><thead><tr><th style="width:28px">#</th><th style="width:76px">Photo</th><th>Product &amp; Specifications</th>
      <th class="r" style="width:52px">Qty</th><th class="r" style="width:76px">Unit ({cur})</th><th class="r" style="width:86px">Total ({cur})</th></tr></thead>
      <tbody>{''.join(rows_html)}{fees_html}
        <tr class="tot"><td colspan="5" class="r"><b>GRAND TOTAL ({cur})</b></td><td class="r"><b>{sym}{float(quote.get('grand_total') or 0):,.2f}</b></td></tr>
      </tbody></table>
    <div class="foot"><div class="box"><b>Bank Details</b><br>{bank_txt}</div>
      <div class="box" style="max-width:210px"><b>Authorized Signature</b><br><br>{escape(stamp).replace(chr(10),'<br>')}</div></div>
    </body></html>"""
    HTML(string=html).write_pdf(str(out_path))
    return str(out_path)


def render_wf_quote_excel(quote: dict[str, Any], profiles: dict[str, Any], img_map: dict[int, tuple[bytes, str]]) -> str:
    """Render customer-safe XLSX quotation workbook with embedded thumbnails and Excel formulas."""
    out_dir = Path(settings.pdf_dir) / "wf_quotes"
    out_dir.mkdir(parents=True, exist_ok=True)
    fname = f"{quote['quote_uid']}_v{quote.get('version', 1)}.xlsx"
    out_path = out_dir / fname

    hdr = _pick_profile(profiles.get("header") or [], int(quote.get("header_id") or 1), 1)
    bnk = _pick_profile(profiles.get("bank") or [], int(quote.get("bank_id") or 3), 3)
    cur = str(quote.get("currency") or "USD").upper()
    qno = str(quote.get("quote_number") or quote["quote_uid"])

    wb = Workbook()
    ws = wb.active
    ws.title = "Quotation"
    ws.column_dimensions["A"].width = 6
    ws.column_dimensions["B"].width = 15
    ws.column_dimensions["C"].width = 18
    ws.column_dimensions["D"].width = 48
    ws.column_dimensions["E"].width = 11
    ws.column_dimensions["F"].width = 14
    ws.column_dimensions["G"].width = 16

    ws["A1"] = hdr.get("company") or "Artdon Lighting Limited"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = f"QUOTATION NO: {qno} (v{quote.get('version', 1)})  |  Customer: {quote.get('customer_name') or ''} ({quote.get('customer_code') or ''})"
    ws["A3"] = f"Terms: {quote.get('trade_terms')} | Payment: {quote.get('payment_terms')} | Delivery: {quote.get('delivery_terms')} | Valid: {quote.get('valid_until')}"

    headers = ["#", "Photo", "Ref ID", "Product Specifications", "Qty", f"Unit Price ({cur})", f"Amount ({cur})"]
    thin = Border(*(Side(style="thin", color="CBD5E1"),) * 4)
    hdr_fill = PatternFill("solid", fgColor="1E293B")
    hdr_font = Font(bold=True, color="FFFFFF")
    ws.append([])
    for ci, h in enumerate(headers, start=1):
        cell = ws.cell(row=5, column=ci, value=h)
        cell.fill = hdr_fill
        cell.font = hdr_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = thin

    start_row = 6
    lines = quote.get("lines_json") or []
    for idx, ln in enumerate(lines, start=1):
        r = start_row + idx - 1
        ws.row_dimensions[r].height = 68
        vals = [idx, "", str(ln.get("temp_product_id") or ""), str(ln.get("customer_description") or ""),
                int(ln.get("qty") or 0), float(ln.get("net_unit_price") or 0), f"=E{r}*F{r}"]
        for ci, val in enumerate(vals, start=1):
            c = ws.cell(row=r, column=ci, value=val)
            c.border = thin
            c.alignment = Alignment(wrap_text=True, vertical="center", horizontal="right" if ci >= 5 else ("center" if ci <= 3 else "left"))
            if ci in (6, 7):
                c.number_format = "#,##0.00"
        if idx in img_map:
            try:
                pil = PilImage.open(BytesIO(img_map[idx][0])).convert("RGB")
                pil.thumbnail((84, 84))
                buf = BytesIO()
                pil.save(buf, format="PNG")
                buf.seek(0)
                ximg = XlImage(buf)
                ximg.anchor = f"B{r}"
                ws.add_image(ximg)
            except Exception:
                pass

    end_row = start_row + max(len(lines) - 1, 0)
    cur_r = end_row + 1
    for lbl, fk in (("Packaging Fee", "packaging_fee"), ("Freight Fee", "freight_fee"), ("Other Charges", "other_fee")):
        fv = float(quote.get(fk) or 0)
        if fv > 0:
            ws.cell(row=cur_r, column=6, value=lbl).alignment = Alignment(horizontal="right")
            fc = ws.cell(row=cur_r, column=7, value=fv)
            fc.number_format = "#,##0.00"
            cur_r += 1

    gt_cell = ws.cell(row=cur_r, column=6, value=f"TOTAL ({cur})")
    gt_cell.font = Font(bold=True)
    gt_cell.alignment = Alignment(horizontal="right")
    sum_expr = f"=SUM(G{start_row}:G{cur_r - 1})" if cur_r > start_row else "=0"
    sc = ws.cell(row=cur_r, column=7, value=sum_expr)
    sc.font = Font(bold=True)
    sc.number_format = "#,##0.00"

    ws.cell(row=cur_r + 2, column=1, value="Bank Details: " + str(bnk.get("text") or "").replace("\n", " | "))
    wb.save(str(out_path))
    return str(out_path)
