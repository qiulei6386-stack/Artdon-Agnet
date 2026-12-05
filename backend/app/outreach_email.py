"""Rich HTML B2B outreach email builder grounded in real artdonlighting.com photos, specs, and cases."""
from datetime import datetime, timedelta, timezone
from html import escape
import json
import re
from typing import Any
from .catalog_sync import pick_matching_products, pick_matching_projects
from .db import pool
from .events import emit_event
from .llm_service import run_task

ARTDON_LOGO = "https://artdonlighting.com/assets/img/logo-artdon.png"
DEFAULT_HERO = "https://artdonlighting.com/uploads/website/banners/2026/06/20260621_144122_c7181453785b64ea.webp"
SPEC_ORDER = ("Power", "CCT", "CRI", "Beam Angle", "Lumen", "Dimming", "IP Rating", "Adjustability", "Size")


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


def _spec_rows_html(specs: dict[str, str]) -> str:
    if not specs:
        return '<tr><td style="padding:3px 0;font-size:12px;color:#596177">Full photometric &amp; technical specs available on product page.</td></tr>'
    ordered = [(k, specs[k]) for k in SPEC_ORDER if specs.get(k)]
    for k, v in specs.items():
        if k not in SPEC_ORDER and v and k.lower() not in ("product type", "applications", "design"):
            ordered.append((k, v))
    rows = []
    for k, v in ordered[:6]:
        rows.append(
            f'<tr><td style="padding:3px 8px 3px 0;font-size:12px;color:#667085;white-space:nowrap;width:96px;border-bottom:1px solid #eef1f6">{escape(k)}</td>'
            f'<td style="padding:3px 0;font-size:12px;color:#111827;font-weight:500;border-bottom:1px solid #eef1f6">{escape(str(v))}</td></tr>'
        )
    return "".join(rows)


def _product_card_html(p: dict[str, Any], note: str) -> str:
    img = p.get("image_url") or p.get("scene_image_url") or DEFAULT_HERO
    cat_label = str(p.get("category") or "lighting").replace("-", " ").upper()
    pdf_btn = (
        f' &nbsp;&nbsp;<a href="{escape(p["catalogue_pdf_url"])}" target="_blank" '
        f'style="display:inline-block;padding:6px 12px;border:1px solid #cbd5e1;border-radius:5px;color:#1e293b;font-size:12px;font-weight:600;text-decoration:none">Catalogue PDF</a>'
        if p.get("catalogue_pdf_url") else ""
    )
    return (
        '<table width="100%" cellpadding="0" cellspacing="0" border="0" '
        'style="margin-bottom:14px;border:1px solid #e2e8f0;border-radius:10px;background:#ffffff;overflow:hidden"><tr>'
        f'<td width="190" valign="top" style="padding:14px;background:#f8fafc;border-right:1px solid #eef2f6;text-align:center">'
        f'<a href="{escape(p["url"])}" target="_blank"><img src="{escape(img)}" alt="{escape(p["name"])}" '
        f'style="width:162px;height:162px;object-fit:contain;display:block;margin:0 auto;border-radius:6px"></a></td>'
        '<td valign="top" style="padding:14px 16px">'
        f'<div style="font-size:10.5px;letter-spacing:0.08em;color:#4f46e5;font-weight:700;margin-bottom:3px">{escape(cat_label)}</div>'
        f'<div style="font-size:16px;font-weight:700;color:#0f172a;margin-bottom:5px">{escape(p["name"])}</div>'
        f'<div style="font-size:12.5px;color:#475569;line-height:1.5;margin-bottom:8px">{escape(note or p.get("headline") or p.get("summary") or "")}</div>'
        f'<table width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-bottom:10px">{_spec_rows_html(p.get("specs_json") or {})}</table>'
        f'<div><a href="{escape(p["url"])}" target="_blank" style="display:inline-block;padding:6px 13px;background:#1e293b;border-radius:5px;color:#ffffff;font-size:12px;font-weight:600;text-decoration:none">View Specs &amp; IES →</a>{pdf_btn}</div>'
        '</td></tr></table>'
    )


def _cases_html(cases: list[dict[str, Any]]) -> str:
    if not cases:
        return ""
    cells = []
    for c in cases[:2]:
        img = c.get("image_url") or DEFAULT_HERO
        cells.append(
            '<td width="50%" valign="top" style="padding:6px">'
            '<div style="border:1px solid #e2e8f0;border-radius:8px;overflow:hidden;background:#ffffff">'
            f'<a href="{escape(c["url"])}" target="_blank"><img src="{escape(img)}" alt="{escape(c["title"])}" '
            f'style="width:100%;height:152px;object-fit:cover;display:block"></a>'
            '<div style="padding:10px 12px">'
            f'<div style="font-size:13.5px;font-weight:700;color:#0f172a;margin-bottom:4px">{escape(c["title"])}</div>'
            f'<div style="font-size:12px;color:#475569;line-height:1.45;margin-bottom:6px">{escape((c.get("summary") or "")[:115])}...</div>'
            f'<a href="{escape(c["url"])}" target="_blank" style="font-size:12px;font-weight:600;color:#3b46a8;text-decoration:none">View Case Study →</a>'
            '</div></div></td>'
        )
    if len(cells) == 1:
        cells.append('<td width="50%"></td>')
    return '<table width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:6px -6px 14px"><tr>' + "".join(cells) + "</tr></table>"


def render_outreach_html(
    lead: dict[str, Any], subject: str, intros: list[str], closing: str,
    products: list[dict[str, Any]], projects: list[dict[str, Any]], prod_notes: dict[str, str] | None = None
) -> str:
    hero_proj = projects[0] if projects else None
    hero_img = (hero_proj and hero_proj.get("image_url")) or (products[0].get("scene_image_url") if products else "") or DEFAULT_HERO
    hero_caption = f"Global Reference Showcase · {hero_proj['title']}" if hero_proj else "Architectural & Commercial LED Lighting Systems"
    case_cards = projects[1:3] if len(projects) >= 3 else projects[:2]

    intro_html = "".join(f'<p style="margin:0 0 11px;font-size:14px;line-height:1.65;color:#1e293b">{escape(p)}</p>' for p in intros if p.strip())
    prod_html = "".join(_product_card_html(p, (prod_notes or {}).get(p["name"], "")) for p in products)
    greeting = f"Dear {escape(lead.get('contact') or (lead['name'] + ' Team'))},"

    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(subject)}</title></head>
<body style="margin:0;padding:0;background:#eef2f7;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif">
<table width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#eef2f7;padding:22px 10px"><tr><td align="center">
<table width="640" cellpadding="0" cellspacing="0" border="0" style="max-width:640px;width:100%;background:#ffffff;border-radius:12px;overflow:hidden;border:1px solid #dbe2ec">
  <tr><td style="background:#111827;padding:16px 24px">
    <table width="100%" cellpadding="0" cellspacing="0" border="0"><tr>
      <td><a href="https://artdonlighting.com" target="_blank"><img src="{ARTDON_LOGO}" alt="Artdon Lighting" style="height:28px;display:block"></a></td>
      <td align="right" style="color:#94a3b8;font-size:11px;letter-spacing:0.08em">ARCHITECTURAL LIGHTING FACTORY</td>
    </tr></table>
  </td></tr>
  <tr><td style="position:relative;background:#0f172a">
    <img src="{escape(hero_img)}" alt="{escape(hero_caption)}" style="width:100%;max-height:280px;object-fit:cover;display:block">
    <div style="background:#1e293b;padding:8px 24px;color:#e2e8f0;font-size:11.5px;letter-spacing:0.04em">{escape(hero_caption)}</div>
  </td></tr>
  <tr><td style="padding:24px 26px 10px">
    <p style="margin:0 0 12px;font-size:15px;font-weight:700;color:#0f172a">{greeting}</p>
    {intro_html}
  </td></tr>
  <tr><td style="padding:4px 26px 8px">
    <div style="font-size:11.5px;font-weight:700;letter-spacing:0.08em;color:#3b46a8;margin-bottom:10px">RECOMMENDED ARTDON SOLUTIONS &amp; KEY PARAMETERS</div>
    {prod_html}
  </td></tr>
  <tr><td style="padding:6px 26px 8px">
    <div style="font-size:11.5px;font-weight:700;letter-spacing:0.08em;color:#3b46a8;margin-bottom:4px">GLOBAL ARCHITECTURAL PROJECT REFERENCES</div>
    {_cases_html(case_cards)}
  </td></tr>
  <tr><td style="padding:6px 26px 24px">
    <p style="margin:0 0 16px;font-size:14px;line-height:1.65;color:#1e293b">{escape(closing)}</p>
    <div style="text-align:center;margin:16px 0">
      <a href="https://artdonlighting.com/contact.php" target="_blank" style="display:inline-block;padding:11px 24px;background:#3b46a8;border-radius:7px;color:#ffffff;font-size:14px;font-weight:600;text-decoration:none">Request IES Files, Spec Sheets &amp; Samples</a>
    </div>
    <table width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;margin-top:14px">
      <tr>
        <td align="center" style="padding:10px;font-size:11.5px;color:#334155"><b>OEM / ODM Manufacturing</b><br>Custom CCT &amp; Optics</td>
        <td align="center" style="padding:10px;font-size:11.5px;color:#334155;border-left:1px solid #e2e8f0;border-right:1px solid #e2e8f0"><b>Engineering Ready</b><br>IES / Photometric / CAD</td>
        <td align="center" style="padding:10px;font-size:11.5px;color:#334155"><b>Quality Verified</b><br>Strict Aging &amp; Testing</td>
      </tr>
    </table>
    <div style="margin-top:18px;padding-top:14px;border-top:1px solid #e2e8f0;font-size:12.5px;color:#475569;line-height:1.6">
      Best regards,<br><b style="color:#0f172a">Artdon Lighting Sales Team</b><br>
      E: sales@artdonlighting.com &nbsp;|&nbsp; W: <a href="https://artdonlighting.com" target="_blank" style="color:#3b46a8">artdonlighting.com</a>
    </div>
  </td></tr>
</table>
</td></tr></table></body></html>"""


async def create_outreach_draft(lead: dict, subject: str, body: str, send_hour_local: str, gap_days: int, max_touches: int) -> dict[str, Any]:
    products = pick_matching_products(lead, limit=3)
    projects = pick_matching_projects(lead, limit=3)
    generated_by = "manual"
    prod_notes: dict[str, str] = {}
    intros: list[str] = []
    closing = "Would you like us to share the full PDF catalogues, IES photometric files, or arrange sample units for your upcoming projects?"

    if not subject or not body:
        prod_ctx = "\n".join(f"- {p['name']} ({p['category']}): {p.get('headline','')} | Specs: {json.dumps(p.get('specs_json') or {}, ensure_ascii=False)}" for p in products)
        proj_ctx = "\n".join(f"- {c['title']} ({c['sector']})" for c in projects)
        sys_p = "You are a senior B2B export manager at Artdon Lighting (artdonlighting.com). Never invent specs, prices, MOQs, or certifications."
        usr_p = (
            f"Target Client: {lead['name']} | {lead['country']} | {lead['domain']}\n"
            f"Due-Diligence Summary: {(lead.get('ai_note') or '')[:500]}\n"
            f"Artdon Products:\n{prod_ctx}\nProject Cases:\n{proj_ctx}\n\n"
            'Return ONLY valid JSON: {"subject":"concise B2B subject","intro_paragraphs":["p1 referencing their business/projects (40-60 words)","p2 why Artdon fits (30-45 words)"],"product_notes":{"<exact product name>":"1 short tailored sentence (<20 words)"},"closing":"1 sentence CTA asking about catalogues/samples"}'
        )
        llm_res = await run_task("letter", sys_p, usr_p)
        obj = _extract_json_obj(llm_res["text"]) if llm_res["used_llm"] else None
        if obj and obj.get("intro_paragraphs"):
            subject = subject or str(obj.get("subject") or f"Architectural Lighting Solutions for {lead['name']}")
            intros = [str(x).strip() for x in (obj.get("intro_paragraphs") or []) if str(x).strip()][:3]
            pn = obj.get("product_notes")
            if isinstance(pn, dict):
                prod_notes = {str(k): str(v) for k, v in pn.items()}
            closing = str(obj.get("closing") or closing)
            generated_by = f"llm:{llm_res['provider']}+rich-html"
        else:
            subject = subject or f"Architectural & Commercial Lighting Partnership — {lead['name']}"
            intros = [
                f"We noticed {lead['name']}'s strong presence in {lead.get('country') or 'your market'}'s architectural and commercial lighting sector.",
                "At Artdon Lighting, we manufacture precision track systems, low-glare downlights, and magnetic tracks for retail, hospitality, and commercial projects.",
            ]
            generated_by = "template+rich-html"
        spec_summary = "\n".join(f"- {p['name']}: {', '.join(f'{k} {v}' for k, v in list((p.get('specs_json') or {}).items())[:4])} ({p['url']})" for p in products)
        case_summary = "\n".join(f"- {c['title']}: {c['url']}" for c in projects[:2])
        body = f"Dear {lead.get('contact') or 'Team'},\n\n" + "\n\n".join(intros) + f"\n\nRecommended Products:\n{spec_summary}\n\nGlobal Case Studies:\n{case_summary}\n\n{closing}\n\nBest regards,\nArtdon Lighting Sales Team"
    else:
        intros = [p.strip() for p in re.split(r"\n\s*\n", body.strip()) if p.strip()][:4]

    html_body = render_outreach_html(lead, subject, intros, closing, products, projects, prod_notes)
    slots = compute_slots(int(lead["tz_offset"]), send_hour_local, gap_days, max(1, min(4, max_touches)))
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM outreach_touches WHERE lead_id = %s AND status IN ('draft', 'pending_approval', 'scheduled')", (lead["id"],))
            rows = []
            for idx, dt_utc in enumerate(slots, 1):
                cur.execute(
                    """INSERT INTO outreach_touches (lead_id, seq, touch_name, subject, body, html_body, scheduled_utc, status)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,'pending_approval') RETURNING *""",
                    (lead["id"], idx, "开发信" if idx == 1 else f"跟进 {idx - 1}", subject, body, html_body, dt_utc),
                )
                rows.append(cur.fetchone())
        conn.commit()
    await emit_event("lead", "lead", lead["id"], "rev", f"已生成 {lead['name']} 图文开发信（含 {len(products)} 款产品参数图 + {len(projects)} 个案例）")
    return {"generated_by": generated_by, "matched_products": products, "matched_projects": projects, "touches": rows}
