"""Unified Guangzhou-identical XLSX quotation renderer (matches Guangzhou quote-excel-3.php layout)."""
from __future__ import annotations

from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
import re
from typing import Any

from openpyxl import Workbook
from openpyxl.drawing.image import Image as XlImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from PIL import Image as PilImage

from .config import settings
from .wf_quote_files import (
    DEFAULT_EXTRA_TERMS,
    build_terms_rows,
    currency_sym,
    format_line_spec_gz,
    line_color_text,
    line_size_text,
    pay_lines,
    pick_profile,
)

_COL_WIDTHS = {"A": 11, "B": 12, "C": 9, "D": 10, "E": 32, "F": 8, "G": 7, "H": 8, "I": 11, "J": 7}
_THIN = Border(*(Side(style="thin", color="000000"),) * 4)
_TOP_RULE = Border(top=Side(style="thin", color="000000"))
_GRAY = PatternFill("solid", fgColor="F2F2F2")


def _box_border(ws: Any, min_row: int, max_row: int, min_col: int, max_col: int, border: Border) -> None:
    for r in range(min_row, max_row + 1):
        for c in range(min_col, max_col + 1):
            ws.cell(row=r, column=c).border = border


def render_wf_quote_excel(quote: dict[str, Any], profiles: dict[str, Any], img_map: dict[int, tuple[bytes, str]]) -> str:
    """Render official 10-column Guangzhou-format XLSX quotation with formulas and embedded thumbnails."""
    out_dir = Path(settings.pdf_dir) / "wf_quotes"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{quote['quote_uid']}_v{quote.get('version', 1)}.xlsx"

    hdr = pick_profile(profiles.get("header") or profiles.get("headers") or [], int(quote.get("header_id") or 1), 1)
    bnk = pick_profile(profiles.get("bank") or profiles.get("banks") or [], int(quote.get("bank_id") or 3), 3)
    company = str(hdr.get("company") or "Artdon Lighting Limited")
    from_text = re.sub(r"\Afrom:\s*", "", str(hdr.get("from_text") or "No.15 Zhihe 3rd street, Yumin, Dongsheng town, Zhongshan City, Guangdong, China"), flags=re.I)
    stamp = str((hdr.get("stamp") or "Artdon Lighting Limited\n中 山 雅 大 光 电 有 限 公 司") if hdr.get("show_stamp", 1) else "")
    qno = str(quote.get("gz_quote_number") or quote.get("quote_number") or quote["quote_uid"])
    qdate = str(quote.get("created_at") or "")[:10] or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    cur = str(quote.get("currency") or "USD").upper()
    sym = currency_sym(cur)

    wb = Workbook()
    ws = wb.active
    ws.title = "Quotation"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.orientation = ws.ORIENTATION_PORTRAIT
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    for col, w in _COL_WIDTHS.items():
        ws.column_dimensions[col].width = w

    # Row 1: Company Name (A1:E1) & Blue Stamp (F1:J1); Row 2: QUOTATION title (F2:J2)
    ws.merge_cells("A1:E1")
    ws["A1"] = company
    ws["A1"].font = Font(size=15)
    ws["A1"].alignment = Alignment(horizontal="left", vertical="center")
    ws.merge_cells("F1:J1")
    ws["F1"] = stamp
    ws["F1"].font = Font(bold=True, size=8.5, color="0000A0")
    ws["F1"].alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[1].height = 24
    ws.merge_cells("F2:J2")
    ws["F2"] = "QUOTATION"
    ws["F2"].font = Font(bold=True, size=15)
    ws["F2"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[2].height = 24

    # Rows 3-11: From (A3:E7), To (A9:E11), Terms Grid (F3:H9 | I3:J9)
    ws.merge_cells("A3:E7")
    ws["A3"] = f"From:\n{from_text}"
    ws["A3"].font = Font(size=8.5)
    ws["A3"].alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
    to_txt = "\n".join(filter(None, [str(quote.get("customer_code") or ""), str(quote.get("customer_name") or "To Be Confirmed")]))
    ws.merge_cells("A9:E11")
    ws["A9"] = f"To:\n{to_txt}"
    ws["A9"].font = Font(size=8.5)
    ws["A9"].alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)

    terms = build_terms_rows(quote, profiles, qno, qdate)
    for idx, (tk, tv) in enumerate(terms[:7], start=3):
        ws.merge_cells(f"F{idx}:H{idx}")
        ws.merge_cells(f"I{idx}:J{idx}")
        ws[f"F{idx}"] = tk
        ws[f"I{idx}"] = tv
        ws[f"F{idx}"].font = Font(bold=True, size=8)
        ws[f"I{idx}"].font = Font(size=8)
        ws[f"F{idx}"].alignment = Alignment(horizontal="right", vertical="center", wrap_text=True)
        ws[f"I{idx}"].alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        _box_border(ws, idx, idx, 6, 8, _THIN)
        _box_border(ws, idx, idx, 9, 10, _THIN)
        ws.row_dimensions[idx].height = 16
    for rr in (10, 11, 12):
        ws.row_dimensions[rr].height = 16 if rr < 12 else 20

    # Row 13: Exact 10-column Guangzhou header
    headers = [
        "Picture", "Size or Drawing(mm)", "Customer Code", "Manufacturer Code",
        "Specification", "Color", "QTY (pcs)", f"Unit Price ({cur})", f"Amount ({cur})", "MOQ (pcs)",
    ]
    ws.row_dimensions[13].height = 28
    for ci, htxt in enumerate(headers, start=1):
        c = ws.cell(row=13, column=ci, value=htxt)
        c.font = Font(bold=True, size=8.5)
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = _THIN

    # Item rows starting at row 14
    start_row = 14
    lines = quote.get("lines_json") or []
    r = start_row
    for idx, ln in enumerate(lines, start=1):
        spec_txt = format_line_spec_gz(ln)
        qty_i = int(ln.get("qty") or 0)
        up_i = float(ln.get("net_unit_price") or 0)
        vals = [
            "", line_size_text(ln), str(ln.get("customer_item_code") or quote.get("customer_code") or ""),
            str(ln.get("supplier_model") or ln.get("temp_product_id") or f"ITEM-{idx}"),
            spec_txt, line_color_text(ln), qty_i, up_i, f"=ROUND(G{r}*H{r},2)", int(ln.get("moq") or 100),
        ]
        ws.row_dimensions[r].height = max(64, min(132, 14 * (spec_txt.count("\n") + 2)))
        for ci, val in enumerate(vals, start=1):
            c = ws.cell(row=r, column=ci, value=val)
            c.border = _THIN
            c.font = Font(size=8)
            c.alignment = Alignment(wrap_text=True, vertical="center", horizontal="left" if ci == 5 else ("right" if ci in (8, 9) else "center"))
            if ci in (8, 9):
                c.number_format = "#,##0.00"
        if idx in img_map:
            try:
                pil = PilImage.open(BytesIO(img_map[idx][0])).convert("RGB")
                pil.thumbnail((68, 68))
                buf = BytesIO()
                pil.save(buf, format="PNG")
                buf.seek(0)
                ximg = XlImage(buf)
                ximg.anchor = f"A{r}"
                ws.add_image(ximg)
            except Exception:
                pass
        r += 1
    end_item_row = max(start_row, r - 1)

    # Optional fee rows & Total row
    fees = [(lbl, float(quote.get(fk) or 0)) for lbl, fk in (("Packaging Fee", "packaging_fee"), ("Freight Fee", "freight_fee"), ("Other Charges", "other_fee")) if float(quote.get(fk) or 0) > 0]
    sum_expr = f"=SUM(I{start_row}:I{end_item_row})" if lines else "=0"
    if fees:
        sub_r = r
        ws.cell(row=r, column=6, value="Subtotal:").font = Font(bold=True, size=8.5)
        ws.cell(row=r, column=8, value=sym).alignment = Alignment(horizontal="center")
        ws.cell(row=r, column=9, value=sum_expr).number_format = "#,##0.00"
        _box_border(ws, r, r, 1, 10, _THIN)
        r += 1
        for lbl, fv in fees:
            ws.cell(row=r, column=6, value=f"{lbl}:").font = Font(bold=True, size=8.5)
            ws.cell(row=r, column=8, value=sym).alignment = Alignment(horizontal="center")
            ws.cell(row=r, column=9, value=fv).number_format = "#,##0.00"
            _box_border(ws, r, r, 1, 10, _THIN)
            r += 1
        tot_formula = f"=SUM(I{sub_r}:I{r - 1})"
    else:
        tot_formula = sum_expr

    ws.cell(row=r, column=6, value="Total:").font = Font(bold=True, size=8.5)
    ws.cell(row=r, column=6).alignment = Alignment(horizontal="center", vertical="center")
    ws.cell(row=r, column=7, value=f"=SUM(G{start_row}:G{end_item_row})" if lines else 0).font = Font(bold=True, size=8.5)
    ws.cell(row=r, column=7).alignment = Alignment(horizontal="center", vertical="center")
    ws.cell(row=r, column=8, value=sym).font = Font(bold=True, size=8.5)
    ws.cell(row=r, column=8).alignment = Alignment(horizontal="center", vertical="center")
    tc = ws.cell(row=r, column=9, value=tot_formula)
    tc.font = Font(bold=True, size=8.5)
    tc.number_format = "#,##0.00"
    _box_border(ws, r, r, 1, 10, _THIN)
    ws.row_dimensions[r].height = 18
    r += 2

    # 2-column Summary block (A:E | F:J)
    total_qty = sum(int(ln.get("qty") or 0) for ln in lines)
    grand = float(quote.get("grand_total") or 0)
    pay_txt = "".join(f"\n{lbl}: {cur} {amt:,.2f}" for lbl, amt in pay_lines(grand, str(quote.get("payment_terms") or "")))
    st_lbl = "APPROVED" if str(quote.get("status") or "") == "approved" else f"DRAFT ({quote.get('status') or 'draft'})"
    ws.merge_cells(f"A{r}:E{r}")
    ws.merge_cells(f"F{r}:J{r}")
    ws[f"A{r}"] = f"Total Qty: {total_qty} PCS{pay_txt}\nTotal Amount: {cur} {grand:,.2f}\nCurrency: {cur}"
    ws[f"F{r}"] = f"Quote Number: {qno}\nStatus: {st_lbl}\nDate: {qdate}"
    for col in ("A", "F"):
        ws[f"{col}{r}"].font = Font(bold=True, size=8.5)
        ws[f"{col}{r}"].alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    _box_border(ws, r, r, 1, 5, _THIN)
    _box_border(ws, r, r, 6, 10, _THIN)
    ws.row_dimensions[r].height = 64
    r += 2

    # 3-column Signature block (Prepared By | Approved By | Customer Signature)
    for m_rng, lbl in ((f"A{r}:C{r}", "Prepared By"), (f"D{r}:G{r}", "Approved By"), (f"H{r}:J{r}", "Customer Signature")):
        ws.merge_cells(m_rng)
        ws.merge_cells(m_rng.replace(str(r), str(r + 1)))
        ws[m_rng.split(":")[0].replace(str(r), str(r + 1))] = lbl
        ws[m_rng.split(":")[0].replace(str(r), str(r + 1))].alignment = Alignment(horizontal="center", vertical="center")
    _box_border(ws, r, r, 1, 10, _TOP_RULE)
    ws.row_dimensions[r].height = 14
    ws.row_dimensions[r + 1].height = 20
    r += 3

    # Gray Bank block & Quotation Terms block
    bank_txt = str(bnk.get("text") or "Beneficiary: Artdon Lighting Limited").strip()
    extra_terms = str(bnk.get("extra_terms") or DEFAULT_EXTRA_TERMS).strip()
    ws.merge_cells(f"A{r}:J{r}")
    ws[f"A{r}"] = bank_txt
    ws[f"A{r}"].font = Font(size=8)
    ws[f"A{r}"].alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    for c in range(1, 11):
        ws.cell(row=r, column=c).fill = _GRAY
    ws.row_dimensions[r].height = 58
    r += 2
    ws.merge_cells(f"A{r}:J{r}")
    ws[f"A{r}"] = extra_terms
    ws[f"A{r}"].font = Font(size=7.5)
    ws[f"A{r}"].alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ws.row_dimensions[r].height = 82

    wb.save(str(out_path))
    return str(out_path)
