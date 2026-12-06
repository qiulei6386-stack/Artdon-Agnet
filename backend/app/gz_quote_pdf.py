"""Guangzhou ERP official A4 quotation PDF renderer (matches quote-page.php layout)."""
from datetime import datetime, timezone
from html import escape
import json
from pathlib import Path
import re
from typing import Any
from weasyprint import HTML
from .config import settings

DEFAULT_EXTRA_TERMS = (
    "Quotation Terms:\n"
    "1. Prices are based on the quantities indicated in this quotation.\n"
    "2. For orders below USD 5,000, bank charges incurred by both parties shall be borne by the buyer.\n"
    "3. This quotation is valid for 15 days from the date of issue.\n"
    "4. Prices are based on current material and component costs.\n"
    "5. Changes to LED brand, driver brand, beam angle, CCT, finish, or control may affect pricing."
)


def _pick_profile(items: list[dict[str, Any]], pid: int, default_id: int) -> dict[str, Any]:
    for it in items:
        if int(it.get("id") or 0) == int(pid or default_id):
            return it.get("value") or {}
    for it in items:
        if int(it.get("id") or 0) == default_id:
            return it.get("value") or {}
    return (items[0].get("value") or {}) if items else {}


def _pay_lines(total: float, pay_text: str) -> list[tuple[str, float]]:
    nums = [int(x) for x in re.findall(r"(\d{1,3})\s*%", pay_text or "") if 0 < int(x) <= 100]
    if len(nums) >= 2 and nums[0] + nums[1] == 100:
        dep = round(total * nums[0] / 100.0, 2)
        return [(f"{nums[0]}% Deposit", dep), (f"{nums[1]}% Balance", round(total - dep, 2))]
    if nums and nums[0] == 100:
        return [("100% Deposit", round(total, 2))]
    return []


_BRAND_MAP = (
    (re.compile(r"普瑞|BRIDGELUX", re.I), "Bridgelux"), (re.compile(r"科锐|CREE", re.I), "CREE"),
    (re.compile(r"西铁城|西鐵城|CITIZEN", re.I), "Citizen"), (re.compile(r"朗明纳斯|LUMINUS", re.I), "Luminus"),
    (re.compile(r"伊戈尔|EAGLERISE", re.I), "Eaglerise"), (re.compile(r"锐高|TRIDONIC", re.I), "Tridonic"),
    (re.compile(r"莱福德|LEDFRIEND|LIFUD", re.I), "Ledfriend"), (re.compile(r"欧切斯|EUCHIPS", re.I), "Euchips"),
    (re.compile(r"科谷|KGP", re.I), "KGP"), (re.compile(r"飞利浦|PHILIPS", re.I), "Philips"),
    (re.compile(r"欧司朗|OSRAM", re.I), "OSRAM"), (re.compile(r"明纬|MEAN\s*WELL", re.I), "Meanwell"),
    (re.compile(r"晟瑞|SUNRICHER", re.I), "SUNRICHER"), (re.compile(r"雷特|LTECH", re.I), "LTECH"),
)


def _brand_en(raw: str) -> str:
    for pat, label in _BRAND_MAP:
        if pat.search(raw):
            return label
    return ""


def _spec_lines_en(bom: dict[str, Any], bd: dict[str, Any], row: dict[str, Any]) -> str:
    lines = [str(bom.get("name") or bom.get("model") or "")]
    if bom.get("dimensions"):
        lines.append(f"Size: {bom['dimensions']}")
    if bom.get("cutout"):
        lines.append(f"Cut out: Ø{bom['cutout']} mm")
    for c in (bd.get("components") or []):
        slot = str(c.get("slot") or "")
        raw = f"{c.get('item_name') or ''} {c.get('spec') or ''}"
        brand = _brand_en(raw)
        if slot == "led":
            parts = [p for p in (brand, "F90" if re.search(r"\bF90\b", raw, re.I) else "",
                                (re.search(r"\b(V\d+[A-Z]?|C\d+|BX[A-Z]{2}-[A-Z0-9-]+|CX[AB]\d{4}|CLU\d+[A-Z0-9-]*)\b", raw, re.I) or [None])[0]) if p]
            if m2 := re.search(r"\b(BX[A-Z]{2}-[A-Z0-9-]+)\b", raw, re.I):
                if m2.group(1) not in " ".join(parts):
                    parts.append(m2.group(1))
            lines.append("LED: " + (" ".join(parts) or str(c.get("item_name") or "")))
            if mc := re.search(r"\b(\d{4,5}\s*K)\b", raw, re.I):
                lines.append("CCT: " + mc.group(1).replace(" ", "").upper())
            if mcri := re.search(r"\b(?:CRI|Ra)\s*[≥>=:：]?\s*(\d{2,3})\b", raw, re.I):
                lines.append("CRI: " + mcri.group(1))
        elif slot == "driver":
            mod = re.search(r"\b([A-Z]{1,6}[._-][A-Z0-9._-]*\d[A-Z0-9._-]*(?:\s+[A-Z][A-Z0-9]{0,5}){0,2})", raw)
            head = " ".join(filter(None, [brand, mod.group(1).strip("-") if mod else ""])) or str(c.get("item_name") or "")
            extras = [head]
            if mv := re.search(r"(?:输入(?:电压)?|Input)\s*[:=]?\s*(\d+(?:\s*[-~]\s*\d+)?\s*V(?:AC|DC)?)", raw, re.I):
                extras.append("Input: " + mv.group(1).replace(" ", ""))
            if mp := re.search(r"(\d+(?:\.\d+)?\s*W)\b", raw, re.I):
                extras.append("Power: " + mp.group(1).replace(" ", "").upper())
            lines.append("LED Driver: " + ", ".join(extras))
        elif slot == "connector":
            wire = "4-wire" if re.search(r"四线|4\s*wire", raw, re.I) else ("3-wire" if re.search(r"三线|3\s*wire", raw, re.I) else ("2-wire" if re.search(r"两线|二线|2\s*wire", raw, re.I) else ""))
            mod = re.search(r"\b(PRO-\d+|[A-Z]{2,}-\d[\w-]*)", raw, re.I)
            lines.append("Adapter: " + " · ".join(filter(None, [mod.group(1) if mod else "", wire or str(c.get("item_name") or "")])))
        else:
            lines.append(f"{c.get('label') or 'Accessories'}: {c.get('item_name') or ''}")
    if row.get("notes"):
        lines.append(f"Notes: {row['notes']}")
    return "\n".join(f"{i + 1}. {v}" for i, v in enumerate(lines) if v)


def render_gz_quote_pdf(row: dict[str, Any], bom: dict[str, Any], bd: dict[str, Any], profiles: dict[str, Any]) -> str:
    """Render Guangzhou ERP official-format A4 portrait quotation PDF with approval gate watermark."""
    pdf_dir = Path(settings.pdf_dir) / "gz_quotes"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    quote_no = row.get("gz_quote_number") or row["qid"]
    out = pdf_dir / f"{row['qid']}.pdf"

    hdr = _pick_profile(profiles.get("headers") or [], int(row.get("header_id") or 1), 1)
    bnk = _pick_profile(profiles.get("banks") or [], int(row.get("bank_id") or 3), 3)
    trm = _pick_profile(profiles.get("terms") or [], int(row.get("terms_id") or 3), 3)

    company = hdr.get("company") or "Artdon Lighting Limited"
    from_text = hdr.get("from_text") or "No.15 Zhihe 3rd street, Yumin, Dongsheng town, Zhongshan City, Guangdong, China"
    stamp = (hdr.get("stamp") or "Artdon Lighting Limited\n中 山 雅 大 光 电 有 限 公 司") if hdr.get("show_stamp", 1) else ""
    qdate = (row.get("created_at") or datetime.now(timezone.utc)).strftime("%Y-%m-%d") if hasattr(row.get("created_at"), "strftime") else str(row.get("created_at") or "")[:10] or datetime.now(timezone.utc).strftime("%Y-%m-%d")

    trm_rows = json.loads(trm.get("terms_json") or "[]") if isinstance(trm.get("terms_json"), str) else []
    if not trm_rows:
        trm_rows = [
            ["PI Number:", quote_no],
            ["Payment:", row.get("payment_terms") or "30% Deposit before production"],
            ["", "70% payment before shipment"],
            ["Price Terms:", row.get("trade_terms") or "EXWORK"],
            ["Quoted Date:", qdate],
            ["Delivery Date:", row.get("delivery_terms") or "25-35 Days After Confirmed"],
            ["Quoted Valid", row.get("valid_until") or "Within 15 days"],
        ]
    terms_html = ""
    for pair in trm_rows:
        k, v = str(pair[0] or ""), str(pair[1] or "")
        if v == "QTNO":
            v = quote_no
        elif v == "DATE":
            v = qdate
        elif k.lower().startswith("payment") and row.get("payment_terms"):
            v = str(row["payment_terms"])
        elif k.lower().startswith("price") and row.get("trade_terms"):
            v = str(row["trade_terms"])
        elif k.lower().startswith("delivery") and row.get("delivery_terms"):
            v = str(row["delivery_terms"])
        terms_html += f"<tr><td>{escape(k)}</td><td>{escape(v)}</td></tr>"

    snap = row.get("gz_snapshot_json") or {}
    snap_lines = snap.get("lines") if isinstance(snap, dict) else None
    cur = str(bd.get("currency") or row.get("currency") or "USD")
    sym = "¥" if cur.upper() in ("CNY", "RMB") else ("€" if cur.upper() == "EUR" else "$")
    img_url = str(bom.get("image_url") or "")
    img_tag = f'<img class="prod-img" src="{escape(img_url)}">' if img_url.startswith("https://") else ""
    size_txt = " / ".join(filter(None, [str(bom.get("dimensions") or ""), f"Cutout {bom['cutout']}mm" if bom.get("cutout") else ""]))
    finish = str(row.get("finish_color") or "Matt Black")
    cust_code = str(row.get("customer_code") or "")

    rows_html = ""
    total_qty = 0
    total_amt = 0.0
    if isinstance(snap_lines, list) and snap_lines:
        for i, ln in enumerate(snap_lines):
            q_i = int(float(ln.get("qty") or 0))
            up_i = float(ln.get("unitPrice") or 0)
            amt_i = round(q_i * up_i, 2)
            total_qty += q_i
            total_amt += amt_i
            rows_html += (
                f"<tr><td>{img_tag if i == 0 else ''}</td><td>{escape(size_txt if i == 0 else '')}</td>"
                f"<td>{escape(cust_code if i == 0 else '')}</td><td>{escape(str(ln.get('model') or ''))}</td>"
                f"<td class='spec'><b>{escape(str(ln.get('name') or ''))}</b>\n{escape(str(ln.get('specification') or ''))}</td>"
                f"<td>{escape(finish if i == 0 else '')}</td><td>{q_i}</td>"
                f"<td class='num'>{up_i:.2f}</td><td class='num'>{amt_i:,.2f}</td><td>100</td></tr>"
            )
    else:
        spec_txt = _spec_lines_en(bom, bd, row)
        total_qty = int(bd.get("qty") or row.get("qty") or 100)
        up = float(bd.get("net_unit_price") or row.get("net_unit_price") or 0)
        total_amt = float(bd.get("net_total") or round(up * total_qty, 2))
        rows_html = (
            f"<tr><td>{img_tag}</td><td>{escape(size_txt)}</td><td>{escape(cust_code)}</td>"
            f"<td>{escape(str(bom.get('model') or ''))}</td><td class='spec'>{escape(spec_txt)}</td>"
            f"<td>{escape(finish)}</td><td>{total_qty}</td>"
            f"<td class='num'>{up:.2f}</td><td class='num'>{total_amt:,.2f}</td><td>100</td></tr>"
        )

    approved = str(row.get("gz_status") or "") == "approved"
    to_lines = "\n".join(filter(None, [row.get("gz_customer_code"), row.get("customer") or "To Be Confirmed", row.get("customer_address")]))
    pay_summary = "".join(f"<br><b>{escape(lbl)}:</b> {escape(cur)} {amt:,.2f}" for lbl, amt in _pay_lines(total_amt, str(row.get("payment_terms") or "")))
    bank_txt = str(bnk.get("text") or "").strip()
    extra_terms = str(bnk.get("extra_terms") or DEFAULT_EXTRA_TERMS).strip()
    status_label = "APPROVED" if approved else f"DRAFT ({row.get('gz_status') or '待广州审批'})"
    wm = "" if approved else '<div class="wm">DRAFT</div><div class="draft-note">草稿预审版本 · 已按广州格式生成；正式外发须先在广州 ERP 审批通过</div>'

    html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><style>
      @page{{size:A4 portrait;margin:14mm 14mm 12mm}}*{{box-sizing:border-box}}
      body{{margin:0;color:#000;font-family:'WenQuanYi Zen Hei',Arial,sans-serif;font-size:8.5pt;position:relative}}
      .wm{{position:fixed;left:18mm;right:18mm;top:115mm;text-align:center;font-size:56pt;font-weight:700;letter-spacing:8px;color:rgba(220,38,38,.09);transform:rotate(-24deg);z-index:0}}
      .draft-note{{border:1px solid #f59e0b;background:#fffbeb;color:#92400e;padding:2mm 3mm;margin-bottom:4mm;font-size:8pt;position:relative;z-index:2}}
      .paper-top{{display:grid;grid-template-columns:96mm 72mm;gap:12mm;position:relative;z-index:1}}
      .from h1{{font-size:15pt;margin:0 0 4mm;font-weight:400}}.block,.to{{font-size:8.8pt;line-height:1.28;white-space:pre-line}}.to{{margin-top:5mm}}
      .brandstamp{{text-align:center;color:#0000a0;font-weight:700;font-size:8.4pt;white-space:pre-line}}
      .qt-title{{text-align:center;font-size:15pt;font-weight:700;margin:2mm 0 4mm}}
      .terms{{width:72mm;border-collapse:collapse;font-size:8pt}}.terms td{{border:1.2px solid #000;padding:1mm 2mm}}.terms td:first-child{{font-weight:700;text-align:right;width:30mm}}
      .qt{{width:100%;border-collapse:collapse;table-layout:fixed;margin-top:8mm;font-size:7pt;line-height:1.2;position:relative;z-index:1}}
      .qt th,.qt td{{border:1.2px solid #000;padding:1mm;text-align:center;vertical-align:middle;word-break:break-word}}.qt th{{height:9mm}}
      .qt .spec{{text-align:left;white-space:pre-line;padding:1.2mm}}.qt .num{{white-space:nowrap}}.prod-img{{width:14mm;height:14mm;object-fit:contain;display:block;margin:0 auto}}
      .fs{{display:grid;grid-template-columns:1fr 1fr;gap:10mm;margin-top:6mm;position:relative;z-index:1}}.fs .box{{border:1.2px solid #000;padding:2.2mm;font-size:8.4pt;line-height:1.38}}
      .sign{{display:grid;grid-template-columns:1fr 1fr 1fr;gap:10mm;text-align:center;font-size:8.6pt;margin-top:12mm;position:relative;z-index:1}}
      .sign div{{border-top:1.2px solid #000;padding-top:2.5mm}}
      .bank{{background:#f2f2f2;padding:2.2mm;font-size:7.6pt;line-height:1.25;margin-top:6mm;white-space:pre-line}}
      .bterms{{padding:2mm;font-size:7.4pt;line-height:1.28;margin-top:3mm;white-space:pre-line}}
    </style></head><body>{wm}
      <div class="paper-top">
        <div class="from"><h1>{escape(company)}</h1><div class="block">{escape(from_text)}</div><div class="to"><b>To:</b>\n{escape(to_lines)}</div></div>
        <div><div class="brandstamp">{escape(stamp)}</div><div class="qt-title">QUOTATION</div><table class="terms">{terms_html}</table></div>
      </div>
      <table class="qt"><colgroup><col style="width:10%"><col style="width:10%"><col style="width:8%"><col style="width:10%"><col style="width:26.5%"><col style="width:7%"><col style="width:6%"><col style="width:6.5%"><col style="width:10%"><col style="width:6%"></colgroup>
        <thead><tr><th>Picture</th><th>Size or<br>Drawing(mm)</th><th>Customer<br>Code</th><th>Manufacturer<br>Code</th><th>Specification</th><th>Color</th><th>QTY<br>(pcs)</th><th>Unit Price<br>({escape(cur)})</th><th>Amount<br>({escape(cur)})</th><th>MOQ<br>(pcs)</th></tr></thead>
        <tbody>{rows_html}<tr><td colspan="5"></td><td><b>Total:</b></td><td><b>{total_qty}</b></td><td><b>{escape(sym)}</b></td><td class="num"><b>{total_amt:,.2f}</b></td><td></td></tr></tbody>
      </table>
      <div class="fs">
        <div class="box"><b>Total Qty:</b> {total_qty} pcs{pay_summary}<br><b>Total Amount:</b> {escape(cur)} {total_amt:,.2f}<br><b>Currency:</b> {escape(cur)}</div>
        <div class="box"><b>Quote Number:</b> {escape(quote_no)}<br><b>Status:</b> {escape(status_label)}<br><b>Date:</b> {escape(qdate)}</div>
      </div>
      <div class="sign"><div>Prepared By</div><div>Approved By</div><div>Customer Signature</div></div>
      {f'<div class="bank">{escape(bank_txt)}</div>' if bank_txt else ''}
      {f'<div class="bterms">{escape(extra_terms)}</div>' if extra_terms else ''}
    </body></html>"""
    HTML(string=html).write_pdf(str(out))
    return str(out)
