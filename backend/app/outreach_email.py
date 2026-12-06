"""Rich HTML B2B outreach email builder with weekly AI themes, tables, case galleries, and PNG cards."""
from datetime import datetime, timedelta, timezone
from html import escape
import json
import re
from typing import Any
from .catalog_sync import pick_matching_products, pick_matching_projects
from .db import pool
from .events import emit_event
from .llm_service import run_task
from .outreach_sender import pick_mailbox
from .outreach_templates import get_or_create_weekly_template
from .outreach_visual import generate_outreach_card_png

ARTDON_LOGO = "https://artdonlighting.com/assets/img/logo-artdon.png"
DEFAULT_HERO = "https://artdonlighting.com/uploads/website/banners/2026/06/20260621_144122_c7181453785b64ea.webp"
SPEC_ORDER = ("Power", "CCT", "CRI", "Beam Angle", "Lumen", "Dimming", "IP Rating", "Size")


def compute_slots(tz_offset: int, hm: str, gap_days: int, count: int) -> list[datetime]:
    hh, mm = (int(x) for x in hm.split(":"))
    tz = timezone(timedelta(hours=tz_offset))
    now_local = datetime.now(tz)
    cand = now_local.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if cand <= now_local:
        cand += timedelta(days=1)
    out: list[datetime] = []
    for _ in range(count):
        while cand.weekday() >= 5:
            cand += timedelta(days=1)
        out.append(cand.astimezone(timezone.utc))
        cand += timedelta(days=max(1, gap_days))
    return out


def _extract_json_obj(text: str) -> dict[str, Any] | None:
    m = re.search(r"\{[\s\S]*\}", text or "")
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _spec_lookup(specs: dict[str, Any], col: str) -> str:
    for sk, sv in (specs or {}).items():
        if sv and (sk.lower() == col.lower() or col.lower() in sk.lower()):
            return str(sv)
    return "Optional"


def _spec_matrix_html(products: list[dict[str, Any]], cols: list[str], accent: str, hdr_bg: str) -> str:
    if not products:
        return ""
    ths = "".join(f'<th style="padding:8px 6px;font-size:11px;color:#fff;text-align:left">{escape(c)}</th>' for c in cols[:5])
    trs = []
    for idx, p in enumerate(products[:3]):
        bg = "#ffffff" if idx % 2 == 0 else "#f8fafc"
        img = p.get("image_url") or p.get("scene_image_url") or DEFAULT_HERO
        tds = "".join(f'<td style="padding:8px 6px;font-size:12px;color:#334155;border-bottom:1px solid #e2e8f0">{escape(_spec_lookup(p.get("specs_json") or {}, c))}</td>' for c in cols[:5])
        trs.append(
            f'<tr style="background:{bg}">'
            f'<td style="padding:8px;border-bottom:1px solid #e2e8f0">'
            f'<a href="{escape(p["url"])}" target="_blank" style="text-decoration:none;color:{escape(accent)};font-weight:700;font-size:12.5px">'
            f'<img src="{escape(img)}" alt="" style="width:42px;height:42px;object-fit:contain;vertical-align:middle;margin-right:8px;border-radius:4px;border:1px solid #e2e8f0">{escape(p["name"])}</a></td>'
            f'{tds}</tr>'
        )
    return (
        '<table width="100%" cellpadding="0" cellspacing="0" border="0" style="border:1px solid #cbd5e1;border-radius:8px;overflow:hidden;margin:10px 0 16px">'
        f'<tr style="background:{escape(hdr_bg)}"><th style="padding:8px;font-size:11px;color:#fff;text-align:left">Product Model</th>{ths}</tr>'
        + "".join(trs) + "</table>"
    )


def _product_card_html(p: dict[str, Any], note: str, accent: str) -> str:
    img = p.get("image_url") or p.get("scene_image_url") or DEFAULT_HERO
    cat_label = str(p.get("category") or "lighting").replace("-", " ").upper()
    specs = p.get("specs_json") or {}
    rows = "".join(
        f'<tr><td style="padding:3px 8px 3px 0;font-size:12px;color:#64748b;width:90px;border-bottom:1px solid #eef1f6">{escape(k)}</td>'
        f'<td style="padding:3px 0;font-size:12px;color:#0f172a;font-weight:500;border-bottom:1px solid #eef1f6">{escape(str(specs[k]))}</td></tr>'
        for k in SPEC_ORDER if specs.get(k)
    )[:1200]
    pdf_btn = f' &nbsp;<a href="{escape(p["catalogue_pdf_url"])}" target="_blank" style="display:inline-block;padding:5px 11px;border:1px solid #cbd5e1;border-radius:5px;color:#1e293b;font-size:11.5px;font-weight:600;text-decoration:none">Catalogue PDF</a>' if p.get("catalogue_pdf_url") else ""
    return (
        '<table width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-bottom:12px;border:1px solid #e2e8f0;border-radius:10px;background:#ffffff"><tr>'
        f'<td width="168" valign="top" style="padding:12px;background:#f8fafc;border-right:1px solid #eef2f6;text-align:center">'
        f'<a href="{escape(p["url"])}" target="_blank"><img src="{escape(img)}" alt="{escape(p["name"])}" style="width:144px;height:144px;object-fit:contain;display:block;margin:0 auto;border-radius:6px"></a></td>'
        f'<td valign="top" style="padding:12px 14px"><div style="font-size:10px;letter-spacing:0.08em;color:{escape(accent)};font-weight:700;margin-bottom:2px">{escape(cat_label)}</div>'
        f'<div style="font-size:15px;font-weight:700;color:#0f172a;margin-bottom:4px">{escape(p["name"])}</div>'
        f'<div style="font-size:12px;color:#475569;line-height:1.45;margin-bottom:6px">{escape(note or p.get("headline") or p.get("summary") or "")}</div>'
        f'<table width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-bottom:8px">{rows}</table>'
        f'<div><a href="{escape(p["url"])}" target="_blank" style="display:inline-block;padding:5px 12px;background:#1e293b;border-radius:5px;color:#fff;font-size:11.5px;font-weight:600;text-decoration:none">View Specs &amp; IES →</a>{pdf_btn}</div></td></tr></table>'
    )


def _cases_html(cases: list[dict[str, Any]], accent: str) -> str:
    if not cases:
        return ""
    cells = []
    for c in cases[:2]:
        img = c.get("image_url") or DEFAULT_HERO
        cells.append(
            '<td width="50%" valign="top" style="padding:5px"><div style="border:1px solid #e2e8f0;border-radius:8px;overflow:hidden;background:#ffffff">'
            f'<a href="{escape(c["url"])}" target="_blank"><img src="{escape(img)}" alt="{escape(c["title"])}" style="width:100%;height:146px;object-fit:cover;display:block"></a>'
            f'<div style="padding:9px 11px"><div style="font-size:13px;font-weight:700;color:#0f172a;margin-bottom:3px">{escape(c["title"])}</div>'
            f'<div style="font-size:11.5px;color:#475569;line-height:1.4;margin-bottom:5px">{escape((c.get("summary") or "")[:105])}</div>'
            f'<a href="{escape(c["url"])}" target="_blank" style="font-size:11.5px;font-weight:600;color:{escape(accent)};text-decoration:none">View Case Study →</a></div></div></td>'
        )
    if len(cells) == 1:
        cells.append('<td width="50%"></td>')
    return '<table width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:4px -5px 12px"><tr>' + "".join(cells) + "</tr></table>"


def render_outreach_html(
    lead: dict[str, Any], subject: str, intros: list[str], closing: str,
    products: list[dict[str, Any]], projects: list[dict[str, Any]],
    prod_notes: dict[str, str] | None = None, template: dict[str, Any] | None = None,
    sender: dict[str, Any] | None = None, card_src: str = "",
) -> str:
    tpl = template or {}
    style = str(tpl.get("layout_style") or "spec_table")
    d = tpl.get("design_json") or {}
    primary = str(d.get("primary") or "#0f172a")
    accent = str(d.get("accent") or "#2563eb")
    hdr_bg = str(d.get("header_bg") or "#111827")
    page_bg = str(d.get("page_bg") or "#eef2f7")
    badge = str(d.get("badge_text") or "ARCHITECTURAL LIGHTING FACTORY")
    cta = str(d.get("cta_text") or "Request IES Files, Spec Sheets & Samples")
    cols = list(d.get("table_columns") or ["Power", "CCT", "CRI", "Beam Angle", "Dimming"])

    hero_proj = projects[0] if projects else None
    hero_img = (hero_proj and hero_proj.get("image_url")) or (products[0].get("scene_image_url") if products else "") or DEFAULT_HERO
    hero_caption = f"Architectural Showcase · {hero_proj['title']}" if hero_proj else str(d.get("tagline") or "Commercial & Architectural LED Systems")
    intro_html = "".join(f'<p style="margin:0 0 10px;font-size:14px;line-height:1.65;color:#1e293b">{escape(p)}</p>' for p in intros if p.strip())
    greeting = f"Dear {escape(lead.get('contact') or (lead['name'] + ' Team'))},"

    banner = ""
    if style in ("case_gallery", "spec_table"):
        banner = (
            f'<tr><td style="background:#0f172a"><img src="{escape(hero_img)}" alt="{escape(hero_caption)}" style="width:100%;max-height:240px;object-fit:cover;display:block">'
            f'<div style="background:{escape(primary)};padding:7px 24px;color:#e2e8f0;font-size:11px">{escape(hero_caption)}</div></td></tr>'
        )

    if style == "visual_card" and card_src:
        middle = (
            f'<div style="font-size:11px;font-weight:700;letter-spacing:0.08em;color:{escape(accent)};margin-bottom:8px">WEEKLY SPECIFICATION CARD (PNG)</div>'
            f'<a href="{escape(products[0]["url"] if products else "https://artdonlighting.com")}" target="_blank" style="display:block;margin-bottom:14px">'
            f'<img src="{escape(card_src)}" alt="Artdon Lighting Spec Card" style="width:100%;height:auto;border:1px solid #cbd5e1;border-radius:8px;display:block"></a>'
            + _cases_html(projects[:2], accent)
        )
    elif style == "spec_table":
        middle = (
            f'<div style="font-size:11px;font-weight:700;letter-spacing:0.08em;color:{escape(accent)};margin-bottom:6px">SPECIFICATION COMPARISON TABLE</div>'
            + _spec_matrix_html(products, cols, accent, hdr_bg)
            + f'<div style="font-size:11px;font-weight:700;letter-spacing:0.08em;color:{escape(accent)};margin:8px 0 4px">ARCHITECTURAL CASE REFERENCES</div>'
            + _cases_html(projects[1:3] if len(projects) >= 3 else projects[:2], accent)
        )
    elif style == "exec_brief":
        middle = (
            f'<div style="font-size:11px;font-weight:700;letter-spacing:0.08em;color:{escape(accent)};margin-bottom:6px">SUMMARY SPECIFICATION TABLE</div>'
            + _spec_matrix_html(products[:2], cols[:4], accent, hdr_bg)
            + _cases_html(projects[:1], accent)
        )
    else:  # case_gallery
        prod_cards = "".join(_product_card_html(p, (prod_notes or {}).get(p["name"], ""), accent) for p in products)
        middle = (
            f'<div style="font-size:11px;font-weight:700;letter-spacing:0.08em;color:{escape(accent)};margin-bottom:4px">PROJECT INSTALLATIONS</div>'
            + _cases_html(projects[1:3] if len(projects) >= 3 else projects[:2], accent)
            + f'<div style="font-size:11px;font-weight:700;letter-spacing:0.08em;color:{escape(accent)};margin:10px 0 8px">MATCHED ARTDON FIXTURES</div>'
            + prod_cards
        )

    sname = (sender or {}).get("display_name") or (sender or {}).get("gz_owner_name") or "Artdon Lighting Sales Team"
    smail = (sender or {}).get("email") or "sukie@artdon.cn"
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(subject)}</title></head>
<body style="margin:0;padding:0;background:{escape(page_bg)};font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif">
<table width="100%" cellpadding="0" cellspacing="0" border="0" style="background:{escape(page_bg)};padding:20px 10px"><tr><td align="center">
<table width="640" cellpadding="0" cellspacing="0" border="0" style="max-width:640px;width:100%;background:#ffffff;border-radius:12px;overflow:hidden;border:1px solid #dbe2ec">
  <tr><td style="background:{escape(hdr_bg)};padding:15px 24px">
    <table width="100%" cellpadding="0" cellspacing="0" border="0"><tr>
      <td><a href="https://artdonlighting.com" target="_blank"><img src="{ARTDON_LOGO}" alt="Artdon Lighting" style="height:26px;display:block"></a></td>
      <td align="right" style="color:#cbd5e1;font-size:10.5px;letter-spacing:0.08em">{escape(badge)}</td>
    </tr></table>
  </td></tr>
  {banner}
  <tr><td style="padding:22px 26px 6px"><p style="margin:0 0 11px;font-size:15px;font-weight:700;color:#0f172a">{greeting}</p>{intro_html}</td></tr>
  <tr><td style="padding:4px 26px 8px">{middle}</td></tr>
  <tr><td style="padding:6px 26px 22px">
    <p style="margin:0 0 14px;font-size:14px;line-height:1.6;color:#1e293b">{escape(closing)}</p>
    <div style="text-align:center;margin:14px 0"><a href="https://artdonlighting.com/contact.php" target="_blank" style="display:inline-block;padding:10px 22px;background:{escape(accent)};border-radius:6px;color:#fff;font-size:13.5px;font-weight:600;text-decoration:none">{escape(cta)}</a></div>
    <div style="margin-top:16px;padding-top:12px;border-top:1px solid #e2e8f0;font-size:12.5px;color:#475569;line-height:1.55">
      Best regards,<br><b style="color:#0f172a">{escape(str(sname))}</b> · Artdon Lighting<br>
      E: {escape(str(smail))} &nbsp;|&nbsp; W: <a href="https://artdonlighting.com" target="_blank" style="color:{escape(accent)}">artdonlighting.com</a>
    </div>
  </td></tr>
</table></td></tr></table></body></html>"""


async def create_outreach_draft(
    lead: dict, subject: str, body: str, send_hour_local: str, gap_days: int, max_touches: int,
    mailbox_id: int | None = None, layout_style: str = "",
) -> dict[str, Any]:
    products = pick_matching_products(lead, limit=3)
    projects = pick_matching_projects(lead, limit=3)
    template = await get_or_create_weekly_template(force_new=False, style_override=layout_style)
    eff_style = str(template.get("layout_style") or "spec_table")
    sender = pick_mailbox(mailbox_id)

    generated_by = "manual"
    prod_notes: dict[str, str] = {}
    intros: list[str] = []
    closing = "Would you like us to share full PDF catalogues, IES photometric files, or sample units for your next project?"

    if not subject or not body:
        prod_ctx = "\n".join(f"- {p['name']} ({p['category']}): {p.get('headline','')} | Specs: {json.dumps(p.get('specs_json') or {}, ensure_ascii=False)}" for p in products)
        proj_ctx = "\n".join(f"- {c['title']} ({c['sector']})" for c in projects)
        sys_p = "You are a senior B2B export manager at Artdon Lighting (artdonlighting.com). Never invent specs, prices, MOQs, or certifications."
        usr_p = (
            f"Target Client: {lead['name']} | {lead['country']} | {lead['domain']}\n"
            f"Layout Style: {eff_style} ({template.get('name', '')})\n"
            f"Due-Diligence Summary: {(lead.get('ai_note') or '')[:500]}\n"
            f"Artdon Products:\n{prod_ctx}\nProject Cases:\n{proj_ctx}\n\n"
            'Return ONLY valid JSON: {"subject":"concise B2B subject","intro_paragraphs":["p1 referencing their business (35-55 words)","p2 why Artdon fits (30-45 words)"],"product_notes":{"<exact product name>":"1 short tailored sentence (<20 words)"},"closing":"1 sentence CTA"}'
        )
        llm_res = await run_task("letter", sys_p, usr_p)
        obj = _extract_json_obj(llm_res["text"]) if llm_res.get("used_llm") else None
        if obj and obj.get("intro_paragraphs"):
            subject = subject or str(obj.get("subject") or f"Architectural Lighting Solutions for {lead['name']}")
            intros = [str(x).strip() for x in (obj.get("intro_paragraphs") or []) if str(x).strip()][:3]
            pn = obj.get("product_notes")
            if isinstance(pn, dict):
                prod_notes = {str(k): str(v) for k, v in pn.items()}
            closing = str(obj.get("closing") or closing)
            generated_by = f"llm:{llm_res['provider']}+{eff_style}"
        else:
            subject = subject or f"Architectural & Commercial Lighting Partnership — {lead['name']}"
            intros = [
                f"We noticed {lead['name']}'s strong presence in {lead.get('country') or 'your market'}'s architectural and commercial lighting sector.",
                "At Artdon Lighting, we manufacture precision track systems, low-glare downlights, and magnetic tracks for retail, hospitality, and commercial projects.",
            ]
            generated_by = f"template+{eff_style}"
        spec_summary = "\n".join(f"- {p['name']}: {', '.join(f'{k} {v}' for k, v in list((p.get('specs_json') or {}).items())[:4])} ({p['url']})" for p in products)
        case_summary = "\n".join(f"- {c['title']}: {c['url']}" for c in projects[:2])
        body = f"Dear {lead.get('contact') or 'Team'},\n\n" + "\n\n".join(intros) + f"\n\nRecommended Products:\n{spec_summary}\n\nGlobal Case Studies:\n{case_summary}\n\n{closing}\n\nBest regards,\n{(sender or {}).get('display_name') or 'Artdon Lighting Sales Team'}"
    else:
        intros = [p.strip() for p in re.split(r"\n\s*\n", body.strip()) if p.strip()][:4]

    card_path = await generate_outreach_card_png(lead, products, projects, template) if eff_style in ("visual_card", "spec_table") else ""
    card_src = "__ARTDON_CARD_CID__" if card_path else ""
    html_body = render_outreach_html(lead, subject, intros, closing, products, projects, prod_notes, template, sender, card_src)

    slots = compute_slots(int(lead["tz_offset"]), send_hour_local, gap_days, max(1, min(4, max_touches)))
    mb_id = sender["id"] if sender else None
    mb_email = sender["email"] if sender else ""
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM outreach_touches WHERE lead_id = %s AND status IN ('draft', 'pending_approval', 'scheduled')", (lead["id"],))
            rows = []
            for idx, dt_utc in enumerate(slots, 1):
                cur.execute(
                    """INSERT INTO outreach_touches
                       (lead_id, seq, touch_name, subject, body, html_body, scheduled_utc, status,
                        mailbox_id, sender_email, template_id, layout_style, card_image_path)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,'pending_approval',%s,%s,%s,%s,%s) RETURNING *""",
                    (lead["id"], idx, "开发信" if idx == 1 else f"跟进 {idx - 1}", subject, body, html_body, dt_utc,
                     mb_id, mb_email, template["id"], eff_style, card_path),
                )
                rows.append(cur.fetchone())
        conn.commit()
    await emit_event("lead", "lead", lead["id"], "rev", f"已生成 {lead['name']} 图文开发信（版式：{template['name']} / 发件箱：{mb_email or '待配置'}）")
    return {"generated_by": generated_by, "template": template, "sender": sender, "matched_products": products, "matched_projects": projects, "touches": rows}
