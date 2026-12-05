"""WeasyPrint A4 PDF generation for Executive Customer Due-Diligence Dossiers."""
from html import escape
from pathlib import Path
from typing import Any
from weasyprint import HTML
from .config import settings

_CSS = """
@page { size: A4; margin: 14mm 13mm; }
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


def generate_lead_dossier_pdf(lead: dict[str, Any], research: dict[str, Any]) -> str:
    Path(settings.pdf_dir).mkdir(parents=True, exist_ok=True)
    out_path = Path(settings.pdf_dir) / f"dossier_lead_{lead['id']}.pdf"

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
    prod_rows = "".join(
        f"<tr><td><b>{escape(str(p.get('name','')))}</b></td><td>{escape(str(p.get('category','')))}</td>"
        f"<td>{escape(str(p.get('highlights','')))}</td><td>{_link(str(p.get('url','')), '查看页面')}</td></tr>"
        for p in prods
    ) or '<tr><td colspan="4" class="mut">官网未直接列出产品页，请参考全网检索发现</td></tr>'

    cases = research.get("project_cases") or []
    case_rows = "".join(
        f"<tr><td><b>{escape(str(c.get('name','')))}</b></td><td>{escape(str(c.get('sector','')))}</td>"
        f"<td>{escape(str(c.get('details','')))}</td><td>{_link(str(c.get('url','')), '查看案例')}</td></tr>"
        for c in cases
    ) or '<tr><td colspan="4" class="mut">官网未公开单独案例页，请参考全网检索结果或后续跟进核实</td></tr>'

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

    <h2>三、客户官网主营产品清单（共 {len(prods)} 项）</h2>
    <table><tr><th style="width:24%">产品 / 系列名称</th><th style="width:18%">分类</th><th style="width:40%">特点说明</th><th style="width:18%">来源链接</th></tr>{prod_rows}</table>

    <h2>四、客户项目案例与工程经验（共 {len(cases)} 项）</h2>
    <table><tr><th style="width:24%">案例名称</th><th style="width:16%">行业/场景</th><th style="width:42%">项目情况</th><th style="width:18%">来源链接</th></tr>{case_rows}</table>

    <h2>五、全网公开信息检索发现（Gemini Google Search）</h2>
    <ul>{findings_html}</ul>

    <h2>六、Artdon 官网匹配产品与人工核实清单</h2>
    <table><tr><th style="width:22%">Artdon 产品</th><th style="width:16%">分类</th><th style="width:34%">匹配理由</th><th style="width:28%">artdonlighting.com 链接</th></tr>{matched_rows}</table>
    <div><b>需负责人关注 / 待核实点：</b></div><ul>{unknown_html}</ul>

    <h2>七、溯源证据页面与引用来源</h2>
    <div style="font-size:9.5px"><b>抓取官网页面：</b><ul>{ev_html}</ul><b>全网检索来源：</b><ul>{src_html or '<li class="mut">无额外链接</li>'}</ul></div>

    <div class="foot">Artdon Lighting AI Workflow Center · raxlio.com · 本报告所有联系方式与链接均来自官网实时抓取及公开检索核验，人工确认后方可入库 CRM。</div>
    </body></html>"""
    HTML(string=html).write_pdf(str(out_path))
    return str(out_path)
