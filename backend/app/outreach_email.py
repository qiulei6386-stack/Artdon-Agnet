"""Rich HTML B2B outreach email builder with weekly/custom AI themes, product selection, tables, and PNG cards."""
from datetime import datetime, timedelta, timezone
import json
import re
from typing import Any
from .catalog_sync import pick_matching_products, pick_matching_projects
from .db import pool
from .events import emit_event
from .llm_service import run_task
from .outreach_layouts import render_outreach_html
from .outreach_sender import pick_mailbox
from .outreach_templates import get_or_create_weekly_template
from .outreach_visual import generate_outreach_card_png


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


def _pick_products(lead: dict[str, Any], product_slugs: list[str] | None) -> list[dict[str, Any]]:
    slugs = [str(s).strip() for s in (product_slugs or []) if str(s).strip()][:4]
    if slugs:
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """SELECT slug, category, name, headline, summary, image_url, scene_image_url, catalogue_pdf_url, specs_json, url
                       FROM product_catalog WHERE slug = ANY(%s)""",
                    (slugs,),
                )
                rows = {r["slug"]: r for r in cur.fetchall()}
        picked = [rows[s] for s in slugs if s in rows]
        if picked:
            return picked
    return pick_matching_products(lead, limit=3)


async def create_outreach_draft(
    lead: dict, subject: str, body: str, send_hour_local: str, gap_days: int, max_touches: int,
    mailbox_id: int | None = None, layout_style: str = "", product_slugs: list[str] | None = None,
    custom_brief: str = "", force_new_layout: bool = False,
) -> dict[str, Any]:
    products = _pick_products(lead, product_slugs)
    projects = pick_matching_projects(lead, limit=3)
    brief = (custom_brief or "").strip()
    regen_tpl = bool(force_new_layout or (layout_style == "ai_custom" and brief))
    template = await get_or_create_weekly_template(
        force_new=regen_tpl, style_override=layout_style, custom_brief=brief, product_names=[p["name"] for p in products]
    )
    eff_style = str(template.get("layout_style") or "split_catalog")
    sender = pick_mailbox(mailbox_id)

    generated_by = "manual"
    prod_notes: dict[str, str] = {}
    kpi_highlights: list[dict[str, str]] | None = None
    intros: list[str] = []
    closing = "Would you like us to share full PDF catalogues, IES photometric files, or sample units for your next project?"

    if not subject or not body:
        prod_ctx = "\n".join(f"- {p['name']} ({p['category']}): {p.get('headline','')} | Specs: {json.dumps(p.get('specs_json') or {}, ensure_ascii=False)}" for p in products)
        proj_ctx = "\n".join(f"- {c['title']} ({c['sector']})" for c in projects)
        brief_ctx = f"User Campaign Instruction (MUST reflect in messaging & highlights):\n{brief[:600]}\n" if brief else ""
        sys_p = "You are a senior B2B export manager at Artdon Lighting (artdonlighting.com). Never invent specs, prices, MOQs, or certifications."
        usr_p = (
            f"Target Client: {lead['name']} | {lead['country']} | {lead['domain']}\n"
            f"Layout Style: {eff_style} ({template.get('name', '')})\n{brief_ctx}"
            f"Due-Diligence Summary: {(lead.get('ai_note') or '')[:450]}\n"
            f"Featured Artdon Products:\n{prod_ctx}\nProject Cases:\n{proj_ctx}\n\n"
            'Return ONLY valid JSON: {"subject":"concise B2B subject","intro_paragraphs":["p1 referencing their business & campaign angle (35-55 words)","p2 highlighting why these Artdon fixtures fit (30-45 words)"],"product_notes":{"<exact product name>":"1 short tailored selling point (<22 words)"},"kpi_highlights":[{"value":"97+","label":"CRI Optics"},{"value":"5 Yrs","label":"Warranty"},{"value":"IES/PDF","label":"Ready"}],"closing":"1 sentence CTA"}'
        )
        llm_res = await run_task("letter", sys_p, usr_p)
        obj = _extract_json_obj(llm_res["text"]) if llm_res.get("used_llm") else None
        if obj and obj.get("intro_paragraphs"):
            subject = subject or str(obj.get("subject") or f"Architectural Lighting Solutions for {lead['name']}")
            intros = [str(x).strip() for x in (obj.get("intro_paragraphs") or []) if str(x).strip()][:3]
            if isinstance(obj.get("product_notes"), dict):
                prod_notes = {str(k): str(v) for k, v in obj["product_notes"].items()}
            if isinstance(obj.get("kpi_highlights"), list) and len(obj["kpi_highlights"]) >= 2:
                kpi_highlights = [{"value": str(x.get("value") or "")[:16], "label": str(x.get("label") or "")[:24]} for x in obj["kpi_highlights"][:3] if isinstance(x, dict)]
            closing = str(obj.get("closing") or closing)
            generated_by = f"llm:{llm_res['provider']}+{eff_style}"
        else:
            subject = subject or f"Architectural & Commercial Lighting Partnership — {lead['name']}"
            intros = [
                f"We noticed {lead['name']}'s strong presence in {lead.get('country') or 'your market'}'s architectural and commercial lighting sector.",
                f"At Artdon Lighting, we recommend {', '.join(p['name'] for p in products[:3])} with precision optics for retail, hospitality, and commercial projects.",
            ]
            generated_by = f"template+{eff_style}"
        spec_summary = "\n".join(f"- {p['name']}: {', '.join(f'{k} {v}' for k, v in list((p.get('specs_json') or {}).items())[:4])} ({p['url']})" for p in products)
        case_summary = "\n".join(f"- {c['title']}: {c['url']}" for c in projects[:2])
        body = f"Dear {lead.get('contact') or 'Team'},\n\n" + "\n\n".join(intros) + f"\n\nRecommended Products:\n{spec_summary}\n\nGlobal Case Studies:\n{case_summary}\n\n{closing}\n\nBest regards,\n{(sender or {}).get('display_name') or 'Artdon Lighting Sales Team'}"
    else:
        intros = [p.strip() for p in re.split(r"\n\s*\n", body.strip()) if p.strip()][:4]

    want_png = eff_style in ("visual_poster", "ai_custom") or any(w in brief.lower() for w in ("png", "海报", "卡片", "图文件", "poster"))
    card_path = await generate_outreach_card_png(lead, products, projects, template) if want_png else ""
    card_src = "__ARTDON_CARD_CID__" if card_path else ""
    html_body = render_outreach_html(lead, subject, intros, closing, products, projects, prod_notes, template, sender, card_src, kpi_highlights)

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
    return {
        "generated_by": generated_by, "template": template, "sender": sender,
        "selected_products": products, "matched_products": products, "matched_projects": projects,
        "card_image_path": card_path, "touches": rows,
    }
