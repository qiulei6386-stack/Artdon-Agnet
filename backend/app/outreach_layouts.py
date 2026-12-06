"""Structurally distinct multi-layout HTML renderer (guaranteed images + spec table in every layout)."""
from html import escape
from typing import Any
from .outreach_templates import DEFAULT_DESIGNS, resolve_style

ARTDON_LOGO = "https://artdonlighting.com/assets/img/logo-artdon.png"
DEFAULT_HERO = "https://artdonlighting.com/uploads/website/banners/2026/06/20260621_144122_c7181453785b64ea.webp"
SPEC_ORDER = ("Power", "CCT", "CRI", "Beam Angle", "Lumen", "Dimming", "IP Rating", "Size")


def _theme(d: dict[str, Any], style: str) -> dict[str, str]:
    base = DEFAULT_DESIGNS.get(style, DEFAULT_DESIGNS["split_catalog"])
    mode = str(d.get("surface_mode") or base["surface_mode"])
    dark = mode == "dark"
    return {
        "mode": mode, "dark": "1" if dark else "",
        "font_head": "Georgia,'Times New Roman',serif" if d.get("font_family") == "serif" else "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif",
        "font_body": "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif",
        "primary": str(d.get("primary") or base["primary"]),
        "accent": str(d.get("accent") or base["accent"]),
        "hdr_bg": str(d.get("header_bg") or base["header_bg"]),
        "page_bg": str(d.get("page_bg") or base["page_bg"]),
        "shell_bg": "#0b1120" if dark else ("#fffdf9" if mode == "warm" else "#ffffff"),
        "card_bg": str(d.get("card_bg") or ("#111827" if dark else "#ffffff")),
        "sub_bg": "#1e293b" if dark else ("#f7f3eb" if mode == "warm" else "#f8fafc"),
        "fg": "#f1f5f9" if dark else "#0f172a",
        "mut": "#94a3b8" if dark else "#475569",
        "line": "#1f2937" if dark else ("#e7dfd3" if mode == "warm" else "#e2e8f0"),
    }


def _spec_lookup(specs: dict[str, Any], col: str) -> str:
    for sk, sv in (specs or {}).items():
        if sv and (sk.lower() == col.lower() or col.lower() in sk.lower()):
            return str(sv)
    return "Optional"


def _spec_matrix_html(products: list[dict[str, Any]], cols: list[str], t: dict[str, str]) -> str:
    if not products:
        return ""
    ths = "".join(f'<th style="padding:9px 7px;font-size:11px;color:#fff;text-align:left;letter-spacing:0.04em">{escape(c)}</th>' for c in cols[:5])
    trs = []
    for idx, p in enumerate(products[:4]):
        bg = t["card_bg"] if idx % 2 == 0 else t["sub_bg"]
        img = p.get("image_url") or p.get("scene_image_url") or DEFAULT_HERO
        tds = "".join(
            f'<td style="padding:8px 7px;font-size:12px;color:{t["fg"]};border-bottom:1px solid {t["line"]}">'
            f'{escape(_spec_lookup(p.get("specs_json") or {}, c))}</td>'
            for c in cols[:5]
        )
        trs.append(
            f'<tr style="background:{bg}"><td style="padding:8px;border-bottom:1px solid {t["line"]}">'
            f'<a href="{escape(p["url"])}" target="_blank" style="text-decoration:none;color:{t["accent"]};font-weight:700;font-size:12.5px">'
            f'<img src="{escape(img)}" alt="" style="width:40px;height:40px;object-fit:contain;vertical-align:middle;margin-right:8px;border-radius:4px;background:#fff;border:1px solid {t["line"]}">'
            f'{escape(p["name"])}</a></td>{tds}</tr>'
        )
    return (
        f'<table width="100%" cellpadding="0" cellspacing="0" border="0" style="border:1px solid {t["line"]};border-radius:8px;overflow:hidden;margin:6px 0 18px">'
        f'<tr style="background:{t["hdr_bg"]}"><th style="padding:9px 8px;font-size:11px;color:#fff;text-align:left">Product Model</th>{ths}</tr>'
        + "".join(trs) + "</table>"
    )


def _card_horizontal(p: dict[str, Any], note: str, t: dict[str, str]) -> str:
    img = p.get("image_url") or p.get("scene_image_url") or DEFAULT_HERO
    cat = str(p.get("category") or "lighting").replace("-", " ").upper()
    specs = p.get("specs_json") or {}
    rows = "".join(
        f'<tr><td style="padding:3px 8px 3px 0;font-size:11.5px;color:{t["mut"]};width:86px;border-bottom:1px solid {t["line"]}">{escape(k)}</td>'
        f'<td style="padding:3px 0;font-size:11.5px;color:{t["fg"]};font-weight:500;border-bottom:1px solid {t["line"]}">{escape(str(specs[k]))}</td></tr>'
        for k in SPEC_ORDER if specs.get(k)
    )[:1100]
    return (
        f'<table width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-bottom:12px;border:1px solid {t["line"]};border-radius:10px;background:{t["card_bg"]}"><tr>'
        f'<td width="156" valign="top" style="padding:12px;background:#ffffff;border-right:1px solid {t["line"]};text-align:center">'
        f'<a href="{escape(p["url"])}" target="_blank"><img src="{escape(img)}" alt="{escape(p["name"])}" style="width:132px;height:132px;object-fit:contain;display:block;margin:0 auto"></a></td>'
        f'<td valign="top" style="padding:12px 14px"><div style="font-size:10px;letter-spacing:0.08em;color:{t["accent"]};font-weight:700;margin-bottom:2px">{escape(cat)}</div>'
        f'<div style="font-size:15px;font-weight:700;font-family:{t["font_head"]};color:{t["fg"]};margin-bottom:4px">{escape(p["name"])}</div>'
        f'<div style="font-size:12px;color:{t["mut"]};line-height:1.45;margin-bottom:6px">{escape(note or p.get("headline") or "")}</div>'
        f'<table width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-bottom:8px">{rows}</table>'
        f'<a href="{escape(p["url"])}" target="_blank" style="display:inline-block;padding:5px 12px;background:{t["accent"]};border-radius:5px;color:#fff;font-size:11.5px;font-weight:600;text-decoration:none">View Specs &amp; IES →</a></td></tr></table>'
    )


def _products_html(products: list[dict[str, Any]], notes: dict[str, str], card_layout: str, t: dict[str, str]) -> str:
    if not products:
        return ""
    if card_layout == "horizontal_cards":
        return "".join(_card_horizontal(p, notes.get(p["name"], ""), t) for p in products[:4])
    items = list(products[:4])
    head = _card_horizontal(items[0], notes.get(items[0]["name"], ""), t) if card_layout == "spotlight_plus_grid" else ""
    grid_items = items[1:] if card_layout == "spotlight_plus_grid" else items
    rows_html = []
    for i in range(0, len(grid_items), 2):
        pair = grid_items[i : i + 2]
        tds = []
        for p in pair:
            img = p.get("image_url") or p.get("scene_image_url") or DEFAULT_HERO
            specs = p.get("specs_json") or {}
            brief_sp = " · ".join(f"{k}: {specs[k]}" for k in ("Power", "CCT", "CRI") if specs.get(k))
            sp_div = f'<div style="font-size:11px;color:{t["fg"]};background:{t["sub_bg"]};padding:4px 7px;border-radius:4px;margin-bottom:6px">{escape(brief_sp)}</div>' if brief_sp else ""
            tds.append(
                f'<td width="50%" valign="top" style="padding:5px"><div style="border:1px solid {t["line"]};border-radius:9px;overflow:hidden;background:{t["card_bg"]}">'
                f'<a href="{escape(p["url"])}" target="_blank" style="display:block;background:#ffffff;padding:10px;text-align:center">'
                f'<img src="{escape(img)}" alt="{escape(p["name"])}" style="width:100%;height:136px;object-fit:contain;display:block;margin:0 auto"></a>'
                f'<div style="padding:10px 12px"><div style="font-size:10px;color:{t["accent"]};font-weight:700;letter-spacing:0.06em">{escape(str(p.get("category") or "").upper())}</div>'
                f'<div style="font-size:14px;font-weight:700;font-family:{t["font_head"]};color:{t["fg"]};margin:2px 0 4px">{escape(p["name"])}</div>'
                f'<div style="font-size:11.5px;color:{t["mut"]};line-height:1.4;margin-bottom:6px">{escape(notes.get(p["name"]) or p.get("headline") or "")}</div>'
                f'{sp_div}'
                f'<a href="{escape(p["url"])}" target="_blank" style="font-size:11.5px;font-weight:600;color:{t["accent"]};text-decoration:none">Specs &amp; IES →</a></div></div></td>'
            )
        if len(tds) == 1:
            tds.append('<td width="50%"></td>')
        rows_html.append("<tr>" + "".join(tds) + "</tr>")
    return head + (f'<table width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:0 -5px 14px">{"".join(rows_html)}</table>' if rows_html else "")


def _cases_html(cases: list[dict[str, Any]], t: dict[str, str]) -> str:
    if not cases:
        return ""
    cells = []
    for c in cases[:2]:
        img = c.get("image_url") or DEFAULT_HERO
        cells.append(
            f'<td width="50%" valign="top" style="padding:5px"><div style="border:1px solid {t["line"]};border-radius:8px;overflow:hidden;background:{t["card_bg"]}">'
            f'<a href="{escape(c["url"])}" target="_blank"><img src="{escape(img)}" alt="{escape(c["title"])}" style="width:100%;height:140px;object-fit:cover;display:block"></a>'
            f'<div style="padding:9px 11px"><div style="font-size:13px;font-weight:700;color:{t["fg"]};margin-bottom:3px">{escape(c["title"])}</div>'
            f'<div style="font-size:11.5px;color:{t["mut"]};line-height:1.4;margin-bottom:5px">{escape((c.get("summary") or "")[:95])}</div>'
            f'<a href="{escape(c["url"])}" target="_blank" style="font-size:11.5px;font-weight:600;color:{t["accent"]};text-decoration:none">View Case →</a></div></div></td>'
        )
    if len(cells) == 1:
        cells.append('<td width="50%"></td>')
    return '<table width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:2px -5px 14px"><tr>' + "".join(cells) + "</tr></table>"


def _header_html(hdr_style: str, badge: str, headline: str, tagline: str, hero_img: str, t: dict[str, str]) -> str:
    if hdr_style == "centered_crest":
        return (
            f'<tr><td style="background:{t["hdr_bg"]};padding:22px 26px;text-align:center;border-bottom:3px solid {t["accent"]}">'
            f'<a href="https://artdonlighting.com" target="_blank"><img src="{ARTDON_LOGO}" alt="Artdon Lighting" style="height:28px;display:inline-block;margin-bottom:8px"></a>'
            f'<div style="color:{t["accent"]};font-size:10.5px;letter-spacing:0.14em;font-weight:700;margin-bottom:4px">{escape(badge)}</div>'
            f'<div style="color:#fff;font-size:20px;font-family:{t["font_head"]};font-weight:700;line-height:1.25">{escape(headline)}</div>'
            f'<div style="color:#cbd5e1;font-size:12px;margin-top:4px">{escape(tagline)}</div></td></tr>'
        )
    if hdr_style == "split_hero":
        return (
            f'<tr><td style="background:{t["hdr_bg"]};padding:0;border-bottom:2px solid {t["accent"]}">'
            '<table width="100%" cellpadding="0" cellspacing="0" border="0"><tr>'
            f'<td width="56%" valign="middle" style="padding:20px 22px">'
            f'<img src="{ARTDON_LOGO}" alt="Artdon Lighting" style="height:22px;display:block;margin-bottom:10px">'
            f'<div style="color:{t["accent"]};font-size:10px;letter-spacing:0.12em;font-weight:700">{escape(badge)}</div>'
            f'<div style="color:#fff;font-size:18px;font-family:{t["font_head"]};font-weight:700;line-height:1.25;margin:5px 0">{escape(headline)}</div>'
            f'<div style="color:#cbd5e1;font-size:11.5px;line-height:1.4">{escape(tagline)}</div></td>'
            f'<td width="44%" valign="top"><img src="{escape(hero_img)}" alt="" style="width:100%;height:185px;object-fit:cover;display:block"></td></tr></table></td></tr>'
        )
    bar = (
        f'<tr><td style="background:{t["hdr_bg"]};padding:14px 24px"><table width="100%" cellpadding="0" cellspacing="0" border="0"><tr>'
        f'<td><a href="https://artdonlighting.com" target="_blank"><img src="{ARTDON_LOGO}" alt="Artdon" style="height:25px;display:block"></a></td>'
        f'<td align="right" style="color:#e2e8f0;font-size:10.5px;letter-spacing:0.08em;font-weight:700">{escape(badge)}</td></tr></table></td></tr>'
    )
    if hdr_style == "accent_ribbon":
        return bar + f'<tr><td style="background:{t["accent"]};padding:10px 24px;color:#fff;font-family:{t["font_head"]};font-size:15px;font-weight:700">{escape(headline)} · <span style="font-weight:400;font-size:12px">{escape(tagline)}</span></td></tr>'
    return bar + f'<tr><td><img src="{escape(hero_img)}" alt="" style="width:100%;max-height:220px;object-fit:cover;display:block"><div style="background:{t["primary"]};padding:7px 24px;color:#e2e8f0;font-size:11px">{escape(tagline)}</div></td></tr>'


def render_outreach_html(
    lead: dict[str, Any], subject: str, intros: list[str], closing: str,
    products: list[dict[str, Any]], projects: list[dict[str, Any]],
    prod_notes: dict[str, str] | None = None, template: dict[str, Any] | None = None,
    sender: dict[str, Any] | None = None, card_src: str = "", kpi_highlights: list[dict[str, str]] | None = None,
) -> str:
    tpl = template or {}
    style = resolve_style(str(tpl.get("layout_style") or "")) or "split_catalog"
    d = tpl.get("design_json") or {}
    base = DEFAULT_DESIGNS[style]
    t = _theme(d, style)
    cols = list(d.get("table_columns") or base["table_columns"])
    kpis = (kpi_highlights or d.get("kpi_highlights") or base["kpi_highlights"])[:3]
    st_titles = d.get("section_titles") or base["section_titles"]
    hero_img = (projects[0].get("image_url") if projects else "") or (products[0].get("scene_image_url") if products else "") or DEFAULT_HERO

    sec_lbl = lambda txt: f'<div style="font-size:11px;font-weight:700;letter-spacing:0.1em;color:{t["accent"]};margin:14px 0 7px">{escape(txt)}</div>'
    kpi_html = '<table width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:10px 0 14px"><tr>' + "".join(
        f'<td width="33%" style="padding:8px;background:{t["sub_bg"]};border:1px solid {t["line"]};text-align:center">'
        f'<div style="font-size:16px;font-weight:700;color:{t["accent"]};font-family:{t["font_head"]}">{escape(str(k.get("value") or ""))}</div>'
        f'<div style="font-size:10.5px;color:{t["mut"]};margin-top:2px">{escape(str(k.get("label") or ""))}</div></td>'
        for k in kpis
    ) + "</tr></table>"

    poster = (
        sec_lbl("VISUAL SPECIFICATION POSTER (PNG)")
        + f'<a href="{escape(products[0]["url"] if products else "https://artdonlighting.com")}" target="_blank" style="display:block;margin-bottom:14px">'
        + f'<img src="{escape(card_src)}" alt="Artdon Spec Poster" style="width:100%;height:auto;border:1px solid {t["line"]};border-radius:8px;display:block"></a>'
    ) if card_src else ""

    prods_blk = sec_lbl(st_titles.get("products", "FEATURED PRODUCTS")) + _products_html(products, prod_notes or {}, str(d.get("card_layout") or base["card_layout"]), t)
    table_blk = sec_lbl(st_titles.get("table", "SPECIFICATION COMPARISON MATRIX")) + _spec_matrix_html(products, cols, t)
    cases_blk = (sec_lbl(st_titles.get("cases", "ARCHITECTURAL PROJECT REFERENCES")) + _cases_html(projects, t)) if projects else ""

    middle = kpi_html + poster + (table_blk + prods_blk if style == "split_catalog" else prods_blk + table_blk) + cases_blk
    intro_html = "".join(f'<p style="margin:0 0 10px;font-size:14px;line-height:1.65;color:{t["fg"]}">{escape(p)}</p>' for p in intros if p.strip())
    greeting = f"Dear {escape(lead.get('contact') or (lead['name'] + ' Team'))},"
    sname = (sender or {}).get("display_name") or (sender or {}).get("gz_owner_name") or "Artdon Lighting Sales Team"
    smail = (sender or {}).get("email") or "sukie@artdon.cn"

    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(subject)}</title></head>
<body style="margin:0;padding:0;background:{t['page_bg']};font-family:{t['font_body']}">
<table width="100%" cellpadding="0" cellspacing="0" border="0" style="background:{t['page_bg']};padding:20px 10px"><tr><td align="center">
<table width="640" cellpadding="0" cellspacing="0" border="0" style="max-width:640px;width:100%;background:{t['shell_bg']};border-radius:12px;overflow:hidden;border:1px solid {t['line']}">
  {_header_html(str(d.get("header_style") or base["header_style"]), str(d.get("badge_text") or base["badge_text"]), str(d.get("card_headline") or base["card_headline"]), str(d.get("tagline") or base["tagline"]), hero_img, t)}
  <tr><td style="padding:20px 26px 4px"><p style="margin:0 0 10px;font-size:15px;font-weight:700;color:{t['fg']}">{greeting}</p>{intro_html}</td></tr>
  <tr><td style="padding:0 26px 8px">{middle}</td></tr>
  <tr><td style="padding:6px 26px 22px">
    <p style="margin:0 0 14px;font-size:14px;line-height:1.6;color:{t['fg']}">{escape(closing)}</p>
    <div style="text-align:center;margin:14px 0"><a href="https://artdonlighting.com/contact.php" target="_blank" style="display:inline-block;padding:11px 24px;background:{t['accent']};border-radius:6px;color:#fff;font-size:13.5px;font-weight:700;text-decoration:none">{escape(str(d.get("cta_text") or base["cta_text"]))}</a></div>
    <div style="margin-top:16px;padding-top:12px;border-top:1px solid {t['line']};font-size:12.5px;color:{t['mut']};line-height:1.55">
      Best regards,<br><b style="color:{t['fg']}">{escape(str(sname))}</b> · Artdon Lighting<br>
      E: {escape(str(smail))} &nbsp;|&nbsp; W: <a href="https://artdonlighting.com" target="_blank" style="color:{t['accent']}">artdonlighting.com</a>
    </div>
  </td></tr>
</table></td></tr></table></body></html>"""
