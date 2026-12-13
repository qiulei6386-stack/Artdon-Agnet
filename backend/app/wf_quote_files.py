"""Unified Guangzhou-identical quotation helpers and A4 portrait PDF renderer (customer-safe)."""
from __future__ import annotations

import base64
from datetime import datetime, timezone
from html import escape
import json
from pathlib import Path
import re
from typing import Any

from weasyprint import HTML

from .config import settings
from .gz_bridge_client import gz_fetch_supplier_asset

DEFAULT_EXTRA_TERMS = (
    "Quotation Terms:\n"
    "1. Prices are based on the quantities indicated in this quotation.\n"
    "2. For orders below USD 5,000, bank charges incurred by both parties shall be borne by the buyer.\n"
    "3. This quotation is valid for 15 days from the date of issue.\n"
    "4. Prices are based on current material and component costs.\n"
    "5. Changes to LED brand, driver brand, beam angle, CCT, finish, or control may affect pricing."
)


def pick_profile(items: list[dict[str, Any]], pid: int, default_id: int) -> dict[str, Any]:
    for it in items:
        if int(it.get("legacy_id") or it.get("id") or 0) == int(pid or default_id):
            return it.get("value") or {}
    for it in items:
        if int(it.get("legacy_id") or it.get("id") or 0) == default_id:
            return it.get("value") or {}
    return (items[0].get("value") or {}) if items else {}


def currency_sym(cur: str) -> str:
    c = (cur or "USD").upper()
    return "¥" if c in ("CNY", "RMB") else ("€" if c == "EUR" else "$")


def pay_lines(total: float, pay_text: str) -> list[tuple[str, float]]:
    nums = [int(x) for x in re.findall(r"(\d{1,3})\s*%", pay_text or "") if 0 < int(x) <= 100]
    if len(nums) >= 2 and nums[0] + nums[1] == 100:
        dep = round(total * nums[0] / 100.0, 2)
        return [(f"{nums[0]}% Deposit", dep), (f"{nums[1]}% Balance", round(total - dep, 2))]
    if nums and nums[0] == 100:
        return [("100% Deposit", round(total, 2))]
    return []


def build_terms_rows(quote: dict[str, Any], profiles: dict[str, Any], qno: str, qdate: str) -> list[tuple[str, str]]:
    trm = pick_profile(profiles.get("terms") or profiles.get("term") or [], int(quote.get("terms_id") or 3), 3)
    raw_trm = json.loads(trm.get("terms_json") or "[]") if isinstance(trm.get("terms_json"), str) else (trm.get("terms_json") or [])
    if not raw_trm:
        raw_trm = [
            ["PI Number:", qno],
            ["Payment:", quote.get("payment_terms") or "30% Deposit before production"],
            ["", "70% payment before shipment"],
            ["Price Terms:", quote.get("trade_terms") or "EXWORK"],
            ["Quoted Date:", qdate],
            ["Delivery Date:", quote.get("delivery_terms") or "25-35 Days After Confirmed"],
            ["Quoted Valid", quote.get("valid_until") or "Within 15 days"],
        ]
    out: list[tuple[str, str]] = []
    for pair in raw_trm[:7]:
        k, v = str(pair[0] or ""), str(pair[1] or "")
        kl = k.lower()
        if v == "QTNO":
            v = qno
        elif v == "DATE":
            v = qdate
        elif kl.startswith("payment") and quote.get("payment_terms"):
            v = str(quote["payment_terms"])
        elif kl.startswith("price") and quote.get("trade_terms"):
            v = str(quote["trade_terms"])
        elif kl.startswith("delivery") and quote.get("delivery_terms"):
            v = str(quote["delivery_terms"])
        elif "valid" in kl and quote.get("valid_until"):
            v = str(quote["valid_until"])
        out.append((k, v))
    return out


def line_size_text(ln: dict[str, Any]) -> str:
    sp = ln.get("specs") if isinstance(ln.get("specs"), dict) else {}
    dim = str(sp.get("dimensions_mm") or sp.get("dimensions") or "").strip()
    cut = sp.get("cutout_mm")
    parts = [p for p in [dim, f"Cutout {cut}mm" if cut not in (None, "", "null") else ""] if p]
    return " / ".join(parts)


def line_color_text(ln: dict[str, Any]) -> str:
    sp = ln.get("specs") if isinstance(ln.get("specs"), dict) else {}
    return str(ln.get("finish_color") or sp.get("finish_color") or sp.get("finish") or "Matt Black").strip()


def format_line_spec_gz(ln: dict[str, Any]) -> str:
    """Build Guangzhou numbered 1..N specification lines strictly stripped of supplier names or RMB cost."""
    sp = ln.get("specs") if isinstance(ln.get("specs"), dict) else {}
    sup = str(ln.get("supplier_name") or "").strip()
    pname = str(ln.get("product_name") or sp.get("product_name") or "LED Commercial Luminaire").strip()
    if sup and len(sup) >= 2:
        pname = pname.replace(sup, "").strip(" -|/") or "LED Commercial Luminaire"
    raw: list[str] = [pname]
    pw = sp.get("power_w") or sp.get("power")
    if pw not in (None, ""):
        p_s = str(pw).strip()
        raw.append(f"Power: {p_s if p_s.upper().endswith('W') else p_s + 'W'}")
    dim = str(sp.get("dimensions_mm") or sp.get("dimensions") or "").strip()
    if dim:
        raw.append(f"Size: {dim}")
    if sp.get("cutout_mm") not in (None, ""):
        raw.append(f"Cutout: {sp['cutout_mm']}mm")
    if sp.get("beam_angle"):
        raw.append(f"Beam Angle: {sp['beam_angle']}")
    if sp.get("optic") or sp.get("reflector_options") or sp.get("anti_glare"):
        raw.append(f"Optics: {' / '.join(str(x) for x in [sp.get('optic'), sp.get('reflector_options'), sp.get('anti_glare')] if x)}")
    if sp.get("chip") or sp.get("led"):
        raw.append(f"LED: {sp.get('chip') or sp.get('led')}")
    if sp.get("driver"):
        raw.append(f"LED Driver: {sp['driver']}")
    if sp.get("cct"):
        raw.append(f"CCT: {sp['cct']}")
    if sp.get("cri"):
        raw.append(f"CRI: {sp['cri']}")
    if sp.get("ip_rating") or sp.get("ip"):
        raw.append(f"IP: {sp.get('ip_rating') or sp.get('ip')}")
    note = str(sp.get("status_note") or ln.get("notes") or "").strip()
    if note and not re.search(r"¥|RMB|CNY|成本|利润", note, re.I):
        raw.append(f"Note: {note[:80]}")
    if len(raw) == 1 and ln.get("customer_description"):
        desc = str(ln["customer_description"])
        if sup and len(sup) >= 2:
            desc = desc.replace(sup, "").strip()
        raw = [p.strip() for p in desc.split("|") if p.strip()][:8] or raw
    return "\n".join(f"{i}. {line}" for i, line in enumerate(raw, start=1))


async def fetch_quote_images(actor: str, lines: list[dict[str, Any]]) -> dict[int, tuple[bytes, str]]:
    """Fetch local cropped PNG or verified Guangzhou COS thumbnail for each quotation line."""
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
            raw, ct = res.get("content") or b"", res.get("content_type") or "image/jpeg"
            if raw:
                out[idx] = (raw, ct)
        except Exception:
            continue
    return out


def render_wf_quote_pdf(quote: dict[str, Any], profiles: dict[str, Any], img_map: dict[int, tuple[bytes, str]]) -> str:
    """Render Guangzhou ERP official-format A4 portrait quotation PDF (10-column unified layout)."""
    out_dir = Path(settings.pdf_dir) / "wf_quotes"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{quote['quote_uid']}_v{quote.get('version', 1)}.pdf"

    hdr = pick_profile(profiles.get("header") or profiles.get("headers") or [], int(quote.get("header_id") or 1), 1)
    bnk = pick_profile(profiles.get("bank") or profiles.get("banks") or [], int(quote.get("bank_id") or 3), 3)
    company = hdr.get("company") or "Artdon Lighting Limited"
    from_text = re.sub(r"\Afrom:\s*", "", str(hdr.get("from_text") or "No.15 Zhihe 3rd street, Yumin, Dongsheng town, Zhongshan City, Guangdong, China"), flags=re.I)
    stamp = (hdr.get("stamp") or "Artdon Lighting Limited\n中 山 雅 大 光 电 有 限 公 司") if hdr.get("show_stamp", 1) else ""
    qno = str(quote.get("gz_quote_number") or quote.get("quote_number") or quote["quote_uid"])
    qdate = str(quote.get("created_at") or "")[:10] or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    cur = str(quote.get("currency") or "USD").upper()
    sym = currency_sym(cur)
    terms_html = "".join(f"<tr><td>{escape(k)}</td><td>{escape(v)}</td></tr>" for k, v in build_terms_rows(quote, profiles, qno, qdate))

    lines = quote.get("lines_json") or []
    rows_html, total_qty, line_sum = [], 0, 0.0
    for idx, ln in enumerate(lines, start=1):
        qty_i = int(ln.get("qty") or 0)
        up_i = float(ln.get("net_unit_price") or 0)
        amt_i = float(ln.get("line_total") or round(qty_i * up_i, 2))
        total_qty += qty_i
        line_sum += amt_i
        pic = ""
        if idx in img_map:
            raw_b, ct = img_map[idx]
            pic = f'<img class="prod-img" src="data:{ct};base64,{base64.b64encode(raw_b).decode("ascii")}">'
        ccode = str(ln.get("customer_item_code") or quote.get("customer_code") or "")
        mcode = str(ln.get("supplier_model") or ln.get("temp_product_id") or f"ITEM-{idx}")
        moq_v = int(ln.get("moq") or 100)
        rows_html.append(
            f"<tr><td>{pic}</td><td>{escape(line_size_text(ln))}</td><td>{escape(ccode)}</td><td>{escape(mcode)}</td>"
            f"<td class='spec'>{escape(format_line_spec_gz(ln))}</td><td>{escape(line_color_text(ln))}</td>"
            f"<td>{qty_i}</td><td class='num'>{up_i:.2f}</td><td class='num'>{amt_i:,.2f}</td><td>{moq_v}</td></tr>"
        )
    for lbl, fk in (("Packaging Fee", "packaging_fee"), ("Freight Fee", "freight_fee"), ("Other Charges", "other_fee")):
        fv = float(quote.get(fk) or 0)
        if fv > 0:
            rows_html.append(f"<tr><td colspan='8' style='text-align:right'><b>{lbl}:</b></td><td class='num'>{fv:,.2f}</td><td></td></tr>")

    grand = float(quote.get("grand_total") or line_sum)
    approved = str(quote.get("status") or "") == "approved"
    to_lines = "\n".join(filter(None, [str(quote.get("customer_code") or ""), str(quote.get("customer_name") or "To Be Confirmed")]))
    pay_summary = "".join(f"<br><b>{escape(lbl)}:</b> {escape(cur)} {amt:,.2f}" for lbl, amt in pay_lines(grand, str(quote.get("payment_terms") or "")))
    bank_txt = str(bnk.get("text") or "Beneficiary: Artdon Lighting Limited").strip()
    extra_terms = str(bnk.get("extra_terms") or DEFAULT_EXTRA_TERMS).strip()
    status_label = "APPROVED" if approved else f"DRAFT ({quote.get('status') or 'draft'})"
    wm = "" if approved else '<div class="wm">DRAFT</div><div class="draft-note">草稿预审版本 · 已按广州标准版式生成；正式外发须先完成审核锁定</div>'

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
        <div class="from"><h1>{escape(company)}</h1><div class="block">From:\n{escape(from_text)}</div><div class="to"><b>To:</b>\n{escape(to_lines)}</div></div>
        <div><div class="brandstamp">{escape(stamp)}</div><div class="qt-title">QUOTATION</div><table class="terms">{terms_html}</table></div>
      </div>
      <table class="qt"><colgroup><col style="width:10%"><col style="width:10%"><col style="width:8%"><col style="width:10%"><col style="width:26.5%"><col style="width:7%"><col style="width:6%"><col style="width:6.5%"><col style="width:10%"><col style="width:6%"></colgroup>
        <thead><tr><th>Picture</th><th>Size or<br>Drawing(mm)</th><th>Customer<br>Code</th><th>Manufacturer<br>Code</th><th>Specification</th><th>Color</th><th>QTY<br>(pcs)</th><th>Unit Price<br>({escape(cur)})</th><th>Amount<br>({escape(cur)})</th><th>MOQ<br>(pcs)</th></tr></thead>
        <tbody>{''.join(rows_html)}<tr><td colspan="5"></td><td><b>Total:</b></td><td><b>{total_qty}</b></td><td><b>{escape(sym)}</b></td><td class="num"><b>{grand:,.2f}</b></td><td></td></tr></tbody>
      </table>
      <div class="fs">
        <div class="box"><b>Total Qty:</b> {total_qty} PCS{pay_summary}<br><b>Total Amount:</b> {escape(cur)} {grand:,.2f}<br><b>Currency:</b> {escape(cur)}</div>
        <div class="box"><b>Quote Number:</b> {escape(qno)}<br><b>Status:</b> {escape(status_label)}<br><b>Date:</b> {escape(qdate)}</div>
      </div>
      <div class="sign"><div>Prepared By</div><div>Approved By</div><div>Customer Signature</div></div>
      {f'<div class="bank">{escape(bank_txt)}</div>' if bank_txt else ''}
      {f'<div class="bterms">{escape(extra_terms)}</div>' if extra_terms else ''}
    </body></html>"""
    HTML(string=html).write_pdf(str(out_path))
    return str(out_path)


from .wf_quote_excel import render_wf_quote_excel  # noqa: E402, F401
