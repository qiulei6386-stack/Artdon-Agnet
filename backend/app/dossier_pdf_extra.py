"""Extended A4 PDF sections: multi-channel social/decision-makers, free deep intel (registry/PDFs/RDAP), and Google reviews."""
from html import escape
from typing import Any

_NA = '<span class="mut">未查到（待核实）</span>'


def _val(v: Any) -> str:
    s = str(v or "").strip()
    return escape(s) if s else _NA


def _link(u: str, label: str = "") -> str:
    s = (u or "").strip()
    return f'<a href="{escape(s)}">{escape(label or s)}</a>' if s else _NA


def social_intel_section(research: dict[str, Any]) -> str:
    si = research.get("social_intel") or {}
    if not si:
        return '<div class="mut">尚未执行多渠道社媒与决策人补查（点击工作台「补查工商/目录/决策人」即可补充）</div>'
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
    tw_bit = (" / " + _link(profs.get("twitter", ""))) if profs.get("twitter") else ""
    soc_rows = (
        f'<table><tr><th style="width:20%">LinkedIn 企业页</th><td style="width:30%">{_link(profs.get("linkedin", ""))}</td>'
        f'<th style="width:20%">Instagram 主页</th><td style="width:30%">{_link(profs.get("instagram", ""))}</td></tr>'
        f'<tr><th>YouTube 频道</th><td>{_link(yt_ch)}</td><th>Facebook / X</th><td>{_link(profs.get("facebook", ""))}{tw_bit}</td></tr>'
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
            f'<td>{_link(c.get("linkedin", ""), "LinkedIn") if c.get("linkedin") else _val(c.get("phone"))}</td></tr>'
            for c in contacts[:8]
        )
        dm_html = f'<div style="margin:6px 0 3px"><b>关键决策人与核验邮箱（Hunter.io 共 {hn.get("total", len(contacts))} 条{pat}）：</b></div><table><tr><th style="width:16%">姓名</th><th style="width:24%">职务 / 部门</th><th style="width:28%">核验邮箱</th><th style="width:10%">置信度</th><th style="width:22%">LinkedIn / 电话</th></tr>{dm_rows}</table>'
    else:
        note = hn.get("note") or ("Hunter 暂未检索到该域名的实名决策人邮箱" if hn.get("status") == "ok" else "未配置或暂未调用 Hunter 决策人查询")
        dm_html = f'<div class="mut">Hunter 决策人查询：{escape(str(note))}{pat}</div>'
    return soc_rows + vid_html + dm_html


def free_intel_section(research: dict[str, Any]) -> str:
    fi = research.get("free_intel") or {}
    if not fi:
        return '<div class="mut">尚未执行工商注册、PDF 目录配置与域名/招聘深挖</div>'
    reg, dh, pdfc = fi.get("registry") or {}, fi.get("domain_health") or {}, fi.get("pdf_catalog") or {}
    age_txt = f"{dh['age_years']} 年（{dh['registered_at']}）" if dh.get("age_years") is not None else "RDAP 未公开"
    if dh.get("registrar"):
        age_txt += f" · {escape(str(dh['registrar']))}"
    mx_txt = f"✓ {escape(str(dh.get('mail_provider') or '有效'))}" if dh.get("has_mx") else "✗ 未检测到 MX 记录"
    if dh.get("mx_hosts"):
        mx_txt += f" ({escape(str(dh['mx_hosts'][0]))})"
    reg_src = f" · {_link(reg['source_url'], '来源')}" if reg.get("source_url") else ""
    tbl1 = (
        f'<table><tr><th style="width:20%">税号 / 注册号</th><td style="width:30%">{_val(reg.get("reg_id"))}{reg_src}</td>'
        f'<th style="width:20%">法定代表人</th><td style="width:30%">{_val(reg.get("legal_rep"))}</td></tr>'
        f'<tr><th>工商成立 / 状态</th><td>{_val(" · ".join(x for x in (reg.get("founded_date"), reg.get("reg_status")) if x))}</td>'
        f'<th>注册地址</th><td>{_val(reg.get("reg_address"))}</td></tr>'
        f'<tr><th>域名建站年限</th><td>{age_txt}</td><th>企业邮箱 MX</th><td>{mx_txt}</td></tr></table>'
    )
    pdfs = pdfc.get("pdfs") or []
    pdf_links = "、".join(f'{_link(p.get("url", ""), p.get("name", "PDF"))} ({p.get("pages", 0)}页)' for p in pdfs) or "官网未发现可下载 PDF 目录"
    chips = "、".join(escape(x) for x in (pdfc.get("chips") or [])) or "未检出"
    drivers = "、".join(escape(x) for x in (pdfc.get("drivers") or [])) or "未检出"
    specs = "、".join(escape(x) for x in ((pdfc.get("controls") or []) + (pdfc.get("specs") or []))) or "未检出"
    tbl2 = (
        f'<table><tr><th style="width:20%">官网 PDF 目录</th><td colspan="3">{pdf_links}</td></tr>'
        f'<tr><th style="width:20%">识别芯片品牌</th><td style="width:30%">{chips}</td><th style="width:20%">识别驱动电源</th><td style="width:30%">{drivers}</td></tr>'
        f'<tr><th>调光与光学规格</th><td colspan="3">{specs}</td></tr></table>'
    )
    hiring = "".join(f"<li>招聘：{escape(str(x))}</li>" for x in (fi.get("hiring") or []))
    projs = "".join(f"<li>项目/合作：{escape(str(x))}</li>" for x in (fi.get("project_signals") or []))
    sig_html = f'<div style="margin-top:4px"><b>近期招聘与项目信号：</b><ul>{hiring}{projs}</ul></div>' if (hiring or projs) else ""
    return tbl1 + tbl2 + sig_html


def sv_reviews_html(sv: dict[str, Any]) -> str:
    bits = []
    if sv.get("branch_count") and int(sv["branch_count"]) > 1:
        bits.append(f"<b>同城/关联门店：</b>检索到 {int(sv['branch_count'])} 处")
    if sv.get("business_status"):
        st_zh = {"OPERATIONAL": "正常营业中", "CLOSED_TEMPORARILY": "暂停营业", "CLOSED_PERMANENTLY": "已停业"}.get(sv["business_status"], sv["business_status"])
        bits.append(f"<b>营业状态：</b>{escape(str(st_zh))}")
    if sv.get("opening_hours"):
        bits.append(f"<b>营业时间：</b>{escape(' / '.join(sv['opening_hours'][:2]))}")
    revs = sv.get("reviews") or []
    rev_li = "".join(
        f'<li><b>{escape(str(r.get("author", "")))}</b>（{r.get("rating", "-")}★ · {escape(str(r.get("relative_time", "")))}）：{escape(str(r.get("text", "")))}</li>'
        for r in revs[:3]
    )
    head = f'<div class="box" style="margin-top:6px">{" &nbsp;|&nbsp; ".join(bits)}</div>' if bits else ""
    list_h = f'<div><b>Google 客户真实评价：</b><ul>{rev_li}</ul></div>' if rev_li else ""
    return head + list_h
