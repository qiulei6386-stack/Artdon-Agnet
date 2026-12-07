"""WeasyPrint A4 PDF generation for Executive Customer Due-Diligence Dossiers."""
from html import escape
from pathlib import Path
from typing import Any
from weasyprint import HTML
from .config import settings

_CSS = """
@page { size: A4; margin: 14mm 13mm; }
* { box-sizing: border-box; }
body { font-family: "WenQuanYi Zen Hei", "DejaVu Sans", sans-serif; color: #1b2030; font-size: 10.5px; line-height: 1.5; }
.hdr { display: flex; justify-content: space-between; align-items: flex-start; border-bottom: 2px solid #2e3866; padding-bottom: 9px; margin-bottom: 12px; }
.hdr h1 { margin: 0 0 3px; font-size: 16px; color: #1c2447; }
.hdr .sub { color: #4c5570; font-size: 10px; }
.hdr .meta { text-align: right; color: #4c5570; font-size: 9.5px; }
.pill { display: inline-block; padding: 2px 8px; border-radius: 10px; font-weight: 700; font-size: 10px; color: #fff; }
.g-A { background: #1e8e5a; } .g-B { background: #b5761a; } .g-C { background: #646c82; }
h2 { font-size: 12px; color: #1f2b5e; border-left: 3px solid #3b46a8; padding-left: 7px; margin: 13px 0 6px; }
.box { background: #f5f7fd; border: 1px solid #d2d8ec; border-radius: 4px; padding: 8px 10px; margin-bottom: 8px; }
table { width: 100%; border-collapse: collapse; margin: 5px 0 10px; table-layout: fixed; }
th, td { border: 1px solid #d5dae6; padding: 5px 7px; text-align: left; vertical-align: top; word-wrap: break-word; }
th { background: #f0f3fa; color: #2d3654; font-weight: 600; }
a { color: #2b44b5; text-decoration: underline; }
ul { margin: 4px 0 8px 16px; padding: 0; }
li { margin-bottom: 3px; }
.mut { color: #6c7388; font-style: italic; }
.cards { margin: 4px -4px 8px; font-size: 0; }
.card { display: inline-block; vertical-align: top; width: 31.3%; margin: 0 0.8% 8px; border: 1px solid #d5dae6; border-radius: 4px; overflow: hidden; font-size: 9.5px; page-break-inside: avoid; }
.card img { display: block; width: 100%; height: 112px; object-fit: cover; background: #eef0f5; }
.card .cap { padding: 4px 6px 5px; }
.card .cap b { display: block; font-size: 10px; color: #1c2447; }
.card .cap span { color: #4c5570; }
.cards.small .card { width: 23.2%; margin: 0 0.7% 7px; }
.cards.fit .card img { object-fit: contain; background: #fff; }
.cards.small .card img { height: 84px; }
.cards.sv .card { width: 48%; margin: 0 1% 8px; }
.cards.sv .card img { height: 145px; object-fit: cover; }
.plain { margin: 2px 0 8px 16px; padding: 0; }
.plain li { margin-bottom: 2px; }
.foot { margin-top: 14px; font-size: 9px; color: #6c7388; border-top: 1px solid #dfe3ee; padding-top: 6px; }
"""

_NA = '<span class="mut">未查到（待核实）</span>'


def _val(v: Any) -> str:
    s = str(v or "").strip()
    return escape(s) if s else _NA


def _link(u: str, label: str = "") -> str:
    s = (u or "").strip()
    if not s:
        return _NA
    return f'<a href="{escape(s)}">{escape(label or s)}</a>'


def _photo_section(items: list[dict[str, Any]], sub_keys: tuple[str, str], empty: str, fit: bool = False) -> str:
    """Photo cards for the items that have a real picture, then a short text list for the rest."""
    with_img = [x for x in items if x.get("image")]
    rest = [x for x in items if not x.get("image")]
    sub = lambda x: " · ".join(escape(str(x.get(k) or "")) for k in sub_keys if x.get(k))
    cards = "".join(
        f'<div class="card"><img src="{escape(str(x["image"]))}"><div class="cap"><b>{escape(str(x.get("name", "")))}</b><span>{sub(x)}</span></div></div>'
        for x in with_img
    )
    lines = "".join(f"<li><b>{escape(str(x.get('name', '')))}</b>{' — ' + sub(x) if sub(x) else ''}</li>" for x in rest)
    html = (f'<div class="cards{" fit" if fit else ""}">{cards}</div>' if cards else "") + (f'<ul class="plain">{lines}</ul>' if lines else "")
    return html or f'<div class="mut">{empty}</div>'


def _streetview_section(research: dict[str, Any]) -> str:
    sv = research.get("streetview") or {}
    photos = sv.get("photos") or []
    addr = sv.get("formatted_address") or ""
    links = [x for x in (
        f'<a href="{escape(sv["maps_url"])}">打开 Google Maps</a>' if sv.get("maps_url") else "",
        f'<a href="{escape(sv["streetview_url"])}">打开 Google 街景 360°</a>' if sv.get("streetview_url") else "",
    ) if x]
    meta = []
    if sv.get("place_name"):
        meta.append(f'<b>Google 认证名称：</b>{escape(str(sv["place_name"]))}')
    if addr:
        meta.append(f'<b>核验地址：</b>{escape(str(addr))}')
    if sv.get("rating") is not None:
        cnt = int(sv.get("user_rating_count") or 0)
        meta.append(f'<b>Google 评分：</b>{sv["rating"]} ★（{cnt} 条评价）')
    if sv.get("pano_date"):
        meta.append(f'<b>街景拍摄：</b>{escape(str(sv["pano_date"]))}')
    if links:
        meta.append(" &nbsp;|&nbsp; ".join(links))
    cards = "".join(
        f'<div class="card"><img src="{escape(str(p.get("file", "")))}"><div class="cap"><b>{escape(str(p.get("label", "")))}</b>'
        f'<span>{escape(str(p.get("date") or sv.get("formatted_address") or "")[:48])}</span></div></div>'
        for p in photos if p.get("file")
    )
    info = f'<div class="box">{"<br>".join(meta)}</div>' if meta else ""
    if cards:
        return f'{info}<div class="cards sv">{cards}</div>'
    reason = escape(str(sv.get("error") or ("未配置 Google Maps API Key" if sv.get("status") == "no_key" else "暂无街景覆盖或未定位到门头")))
    return f'{info}<div class="mut">{reason}</div>'


def _social_intel_section(research: dict[str, Any]) -> str:
    """Multi-channel social profiles (LinkedIn/IG/YouTube) + Apollo company profile + Hunter decision-maker emails."""
    si = research.get("social_intel") or {}
    if not si:
        return '<div class="mut">尚未执行多渠道社媒与决策人补查（点击工作台「补查社媒/决策人」即可补充）</div>'
    profs, ap, hn, yt = si.get("profiles") or {}, si.get("apollo") or {}, si.get("hunter") or {}, si.get("youtube") or {}
    ap_meta = []
    if ap.get("industry"):
        ap_meta.append(f"行业：{escape(str(ap['industry']))}")
    if ap.get("employees"):
        ap_meta.append(f"估算员工：约 {ap['employees']} 人")
    if ap.get("founded_year"):
        ap_meta.append(f"成立：{escape(str(ap['founded_year']))}")
    ap_str = " · ".join(ap_meta) if ap_meta else ("Apollo 未命中该域名" if ap.get("status") != "ok" else "已核验")
    ap_desc = f'<br><span style="color:#4c5570">{escape(str(ap["description"]))}</span>' if ap.get("description") else ""
    yt_ch = profs.get("youtube") or ((yt.get("channels") or [{}])[0].get("url", "") if yt.get("channels") else "")
    soc_rows = (
        f'<table><tr><th style="width:20%">LinkedIn 企业页</th><td style="width:30%">{_link(profs.get("linkedin",""))}</td>'
        f'<th style="width:20%">Instagram 主页</th><td style="width:30%">{_link(profs.get("instagram",""))}</td></tr>'
        f'<tr><th>YouTube 频道</th><td>{_link(yt_ch)}</td><th>Facebook / X</th><td>{_link(profs.get("facebook",""))}{(" / " + _link(profs.get("twitter",""))) if profs.get("twitter") else ""}</td></tr>'
        f'<tr><th>Apollo 企业画像</th><td colspan="3">{ap_str}{ap_desc}</td></tr></table>'
    )
    vids = yt.get("videos") or []
    vid_li = "".join(f'<li>{_link(v.get("url", ""), v.get("title", ""))} <span class="mut">({escape(str(v.get("published_at", "")))})</span></li>' for v in vids[:3])
    vid_html = f'<div><b>YouTube 关联视频：</b><ul>{vid_li}</ul></div>' if vids else ""

    contacts = hn.get("contacts") or []
    pat = f' · 邮箱命名规律：<code>{escape(str(hn["pattern"]))}</code>' if hn.get("pattern") else ""
    if contacts:
        dm_rows = "".join(
            f'<tr><td><b>{escape(str(c.get("name") or "未署名"))}</b></td><td>{escape(str(c.get("position") or c.get("department") or "商务"))}</td>'
            f'<td>{escape(str(c.get("email") or ""))}</td><td>{c.get("confidence", 0)}%</td>'
            f'<td>{_link(c.get("linkedin",""), "LinkedIn") if c.get("linkedin") else _val(c.get("phone"))}</td></tr>'
            for c in contacts[:8]
        )
        dm_html = f'<div style="margin:6px 0 3px"><b>关键决策人与核验邮箱（Hunter.io 共 {hn.get("total", len(contacts))} 条{pat}）：</b></div><table><tr><th style="width:16%">姓名</th><th style="width:24%">职务 / 部门</th><th style="width:28%">核验邮箱</th><th style="width:10%">置信度</th><th style="width:22%">LinkedIn / 电话</th></tr>{dm_rows}</table>'
    else:
        note = hn.get("note") or ("Hunter 暂未检索到该域名的公开联系人邮箱" if hn.get("status") == "ok" else "未配置或暂未调用 Hunter 决策人查询")
        dm_html = f'<div class="mut">Hunter 决策人查询：{escape(str(note))}{pat}</div>'
    return soc_rows + vid_html + dm_html


def build_dossier_html(lead: dict[str, Any], research: dict[str, Any]) -> str:

    grade = str(research.get("fit_grade") or "B")
    if grade not in ("A", "B", "C"):
        grade = "B"
    score = research.get("fit_score", 70)
    cp = research.get("company_profile") or {}
    cv = research.get("contacts_verified") or {}
    opp = research.get("artdon_opportunity") or {}
    ext = research.get("external_intel") or {}

    socials = cv.get("socials") or []
    social_html = "<br>".join(f"{escape(s.get('platform',''))}: {_link(s.get('url',''))}" for s in socials) if socials else _NA
    emails_html = ", ".join(escape(x) for x in (cv.get("emails") or [])) or _NA
    phones_html = ", ".join(escape(x) for x in (cv.get("phones") or [])) or _NA
    wa_html = ", ".join(escape(x) for x in (cv.get("whatsapp") or [])) or _NA

    prods = research.get("website_products") or []
    cases = research.get("project_cases") or []
    si_html = _social_intel_section(research)
    sv_html = _streetview_section(research)
    case_html = _photo_section(cases, ("sector", "details"), "官网未公开项目案例，需后续跟进核实")
    prod_html = _photo_section(prods, ("category", "highlights"), "官网未直接列出产品", fit=True)
    gallery = research.get("gallery") or []
    kind_lbl = {"project": "案例页", "product": "产品页", "home": "首页"}
    gallery_html = "".join(
        f'<div class="card"><img src="{escape(str(g.get("file", "")))}"><div class="cap"><span>{kind_lbl.get(g.get("kind"), "官网")}'
        f'{" · " + escape(str(g.get("caption"))[:40]) if g.get("caption") else ""}</span></div></div>'
        for g in gallery if g.get("file")
    )

    findings = ext.get("key_findings") or []
    findings_html = "".join(f"<li>{escape(str(x))}</li>" for x in findings) or '<li class="mut">暂无额外公开情报</li>'

    matched = opp.get("matched_artdon_products") or []
    matched_rows = "".join(
        f"<tr><td><b>{escape(str(m.get('name','')))}</b></td><td>{escape(str(m.get('category','')))}</td>"
        f"<td>{escape(str(m.get('reason','')))}</td><td>{_link(str(m.get('url','')))}</td></tr>"
        for m in matched
    ) or '<tr><td colspan="4" class="mut">待补充产品匹配</td></tr>'

    unknowns = opp.get("risks_and_unknowns") or []
    unknown_html = "".join(f"<li>{escape(str(u))}</li>" for u in unknowns) or "<li>采购负责人姓名与年采购量待开发信沟通确认</li>"

    ev_urls = research.get("evidence_urls") or []
    ev_html = "".join(f"<li>{_link(str(u))}</li>" for u in ev_urls[:10])
    web_src = ext.get("web_sources") or []
    src_html = "".join(f"<li>{escape(str(s.get('title','')))} — {_link(str(s.get('url','')))}</li>" for s in web_src[:8])

    status_lbl = "已确认入库 CRM" if lead.get("in_crm") else "待人工审阅入库"
    ts = str(research.get("researched_at") or "")[:19].replace("T", " ")

    html = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><style>{_CSS}</style></head><body>
    <div class="hdr">
      <div>
        <h1>ARTDON LIGHTING · 客户深度背调报告</h1>
        <div class="sub">目标客户：<b>{escape(str(lead.get('name','')))}</b> &nbsp;|&nbsp; {_link(str(cv.get('website') or lead.get('domain') or ''))}</div>
      </div>
      <div class="meta">
        <div><span class="pill g-{grade}">{grade} 级 · 匹配度 {score}/100</span></div>
        <div style="margin-top:4px">状态：<b>{status_lbl}</b> &nbsp;|&nbsp; 编号 #{lead['id']}</div>
        <div>生成时间 (UTC)：{escape(ts)}</div>
      </div>
    </div>

    <h2>一、背调核心结论与开发策略</h2>
    <div class="box">
      <div><b>综合结论：</b>{escape(str(research.get('executive_summary') or ''))}</div>
      <div style="margin-top:4px"><b>评级依据：</b>{escape(str(research.get('fit_reason') or ''))}</div>
      <div style="margin-top:4px"><b>Artdon 切入建议：</b>{escape(str(opp.get('pitch_angle') or ''))}</div>
    </div>

    <h2>二、公司基础档案与核验联系方式（零编造核验）</h2>
    <table>
      <tr><th style="width:18%">客户类型</th><td style="width:32%">{_val(cp.get('business_type'))}</td><th style="width:18%">国家 / 城市</th><td style="width:32%">{_val(lead.get('country'))} {escape(str(lead.get('city') or ''))}</td></tr>
      <tr><th>成立时间/沿革</th><td>{_val(cp.get('founded_year'))}</td><th>规模与展厅</th><td>{_val(cp.get('scale_and_showrooms'))}</td></tr>
      <tr><th>核验办公地址</th><td colspan="3">{_val(cp.get('headquarters_address'))}</td></tr>
      <tr><th>经销品牌/定位</th><td>{_val(cp.get('brands_carried'))}</td><th>公开决策人</th><td>{_val(cp.get('decision_makers'))}</td></tr>
      <tr><th>核验邮箱</th><td>{emails_html}</td><th>核验电话</th><td>{phones_html}</td></tr>
      <tr><th>WhatsApp</th><td>{wa_html}</td><th>社交媒体账号</th><td>{social_html}</td></tr>
    </table>

    <h2>三、多渠道社媒与关键决策人核验（Apollo / Hunter / LinkedIn / Instagram / YouTube）</h2>
    {si_html}

    <h2>四、Google 街景与展厅实景核验</h2>
    {sv_html}

    <h2>五、客户项目案例实拍（共 {len(cases)} 项，图片取自客户官网）</h2>
    {case_html}

    <h2>六、客户产品实拍（共 {len(prods)} 项，图片取自客户官网）</h2>
    {prod_html}
    {f'<h2>官网其余实拍图（{len(gallery)} 张）</h2><div class="cards small">{gallery_html}</div>' if gallery_html else ''}

    <h2>七、全网公开信息检索发现（Gemini Google Search）</h2>
    <ul>{findings_html}</ul>

    <h2>八、Artdon 官网匹配产品与人工核实清单</h2>
    <table><tr><th style="width:22%">Artdon 产品</th><th style="width:16%">分类</th><th style="width:34%">匹配理由</th><th style="width:28%">artdonlighting.com 链接</th></tr>{matched_rows}</table>
    <div><b>需负责人关注 / 待核实点：</b></div><ul>{unknown_html}</ul>

    <h2>九、溯源证据页面与引用来源</h2>
    <div style="font-size:9.5px"><b>抓取官网页面：</b><ul>{ev_html}</ul><b>全网检索来源：</b><ul>{src_html or '<li class="mut">无额外链接</li>'}</ul></div>

    <div class="foot">Artdon Lighting AI Workflow Center · raxlio.com · 本报告所有联系方式与链接均来自官网实时抓取、Google Maps、Apollo、Hunter 及公开社媒检索核验，人工确认后方可入库 CRM。</div>
    </body></html>"""
    return html


def lead_image_dir(lead_id: Any) -> Path:
    return Path(settings.pdf_dir) / "dossier_img" / f"lead_{lead_id}"


def generate_lead_dossier_pdf(lead: dict[str, Any], research: dict[str, Any]) -> str:
    Path(settings.pdf_dir).mkdir(parents=True, exist_ok=True)
    out_path = Path(settings.pdf_dir) / f"dossier_lead_{lead['id']}.pdf"
    img_dir = lead_image_dir(lead["id"])
    img_dir.mkdir(parents=True, exist_ok=True)
    # 图片在背调时已下载到本地目录，这里按相对路径嵌入，不再访问客户网站
    HTML(string=build_dossier_html(lead, research), base_url=str(img_dir) + "/").write_pdf(str(out_path))
    return str(out_path)
