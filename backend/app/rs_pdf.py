"""A4 PDF for research reports (separate template from the old dossier). Rendered from the stored structured version,
so a PDF failure never loses the research and "retry PDF only" costs no searching."""
import asyncio
from html import escape
from pathlib import Path
from typing import Any
from .config import settings as app_settings
from .rs_store import q, set_setting, settings

CSS = """
@page { size: A4; margin: 14mm 13mm 16mm; @bottom-right { content: "第 " counter(page) " / " counter(pages) " 页"; font-size: 8.5px; color: #6c7388; } }
* { box-sizing: border-box; }
body { font-family: "WenQuanYi Zen Hei", "Noto Sans CJK SC", "DejaVu Sans", sans-serif; color: #1b2030; font-size: 10px; line-height: 1.5; }
h1 { font-size: 16px; margin: 0 0 2px; color: #1c2447; overflow-wrap: anywhere; }
h2 { font-size: 12px; color: #1f2b5e; border-left: 3px solid #3b46a8; padding-left: 7px; margin: 12px 0 6px; page-break-after: avoid; }
.sub { color: #4c5570; font-size: 9.5px; }
.first { border: 1.5px solid #2e3866; border-radius: 6px; padding: 10px 12px; page-break-inside: avoid; }
.rec { display: inline-block; padding: 2px 9px; border-radius: 10px; color: #fff; font-weight: 700; }
.r-follow { background: #1e8e5a; } .r-verify { background: #b5761a; } .r-hold { background: #646c82; } .r-mismatch { background: #b0364a; }
.grid { display: flex; gap: 10px; margin-top: 8px; } .grid > div { flex: 1; background: #f5f7fd; border: 1px solid #d2d8ec; border-radius: 4px; padding: 6px 8px; }
.k { color: #59607a; font-size: 9px; } .v { font-weight: 600; }
table { width: 100%; border-collapse: collapse; table-layout: fixed; margin: 4px 0 8px; }
th, td { border: 1px solid #d5dae6; padding: 4px 6px; text-align: left; vertical-align: top; overflow-wrap: anywhere; word-break: break-word; }
th { background: #f0f3fa; font-weight: 600; }
a { color: #2b44b5; text-decoration: underline; overflow-wrap: anywhere; word-break: break-all; }
.e { font-family: "DejaVu Sans Mono", monospace; font-size: 9px; color: #2b44b5; white-space: nowrap; word-break: keep-all; }
.warn { background: #fff4e0; border: 1px solid #e9c97a; border-radius: 4px; padding: 6px 8px; margin: 6px 0; }
.mut { color: #6c7388; } .bad { color: #b0364a; } ul { margin: 3px 0 6px 15px; padding: 0; }
.foot { margin-top: 12px; font-size: 8.5px; color: #6c7388; border-top: 1px solid #dfe3ee; padding-top: 5px; }
"""


def _refs(rep: dict[str, Any], ids: list[int]) -> str:
    code = {e["id"]: e["code"] for e in rep["evidence"]}
    return " ".join(f'<a class="e" href="#{code[i]}">[{code[i]}]</a>' for i in ids if i in code) or '<span class="mut">无证据</span>'


def html_of(rep: dict[str, Any]) -> str:
    c, s, con, st = rep["company"], rep["screening"], rep["conclusion"], rep["evidence_strength"]
    ev = {e["id"]: e for e in rep["evidence"]}
    notes = rep.get("top_notes") or {}
    top = "".join(f'<li>{_refs(rep, [i])} {escape(ev[i]["type"])} · {escape(notes.get(str(i)) or ev[i]["excerpt"][:150])}</li>' for i in rep["top_evidence"] if i in ev)
    items = "".join(f"<tr><td>{escape(i['label'])}</td><td>{i['points']} / {i['max']}</td><td>{escape(i['reason'])}{' <span class=mut>（未知）</span>' if i['unknown'] else ''}</td><td>{_refs(rep, i['evidence_ids'])}</td></tr>" for i in s["items"])
    prof = "".join(f"<tr><td>{escape(p['label'])}</td><td>{escape(p['value'])}</td><td>{_refs(rep, p['evidence_ids'])}</td></tr>" for p in rep["profile"])
    prod = "".join(f"<tr><td>{escape(p['product'])}</td><td>{escape(p['need'])}</td><td>{escape(p['pitch'])}（建议）</td><td>{_refs(rep, p['evidence_ids'])}</td></tr>" for p in rep["product_fit"])
    copies = lambda x: f"<br><span class=mut>{x['copies']} 个网站出现同一内容，按 1 个独立出处计</span>" if x["copies"] > 1 else ""
    sig = "".join(f"<tr><td>{escape(x['type'])}{'<br><span class=bad>旧项目重新发布</span>' if x['repost'] else ''}</td><td>{escape(x['text'])}{copies(x)}</td>"
                  f"<td>事件 {escape(x['event_date'])}<br>发布 {escape(x['published_at'])}<br>查阅 {escape(x['fetched_at'][:10])}</td><td>{_refs(rep, x['evidence_ids'])}</td></tr>" for x in rep["signals"])
    conf = "".join(f"<div class='warn'><b>{escape(k['topic'])}（{escape(k['status'])}）</b>：{escape(k['detail'])}<ul>"
                   + "".join(f"<li>{escape(o['value'])} {_refs(rep, o['evidence_ids'])}</li>" for o in k["options"]) + "</ul></div>" for k in rep["conflicts"])
    claims = "".join(f"<tr><td>{escape(x['statement'])}</td><td>{'事实' if x['kind'] == 'fact' else 'AI / 规则判断'}</td><td>{ {'supported': '有证据支持', 'contradicted': '证据矛盾', 'insufficient': '证据不足'}[x['status']]}</td>"
                     f"<td>{' '.join(('支持 ' if e['stance'] == 'support' else '矛盾 ') + _refs(rep, [e['id']]) for e in x['evidence']) or escape(x.get('ai_basis', ''))}</td></tr>" for x in rep["claims"])
    gaps = "".join(f"<li>{escape(g['question'])}：{escape(g['status'])}</li>" for g in rep["gaps"])
    tl = "".join(f"<tr><td>{escape(t['at'][:16].replace('T', ' '))}</td><td>{escape(t['source'] or '—')}</td><td>{escape(t['message'])}</td></tr>" for t in rep["timeline"])
    idx = "".join(f"<tr id='{e['code']}'><td class='e'>{e['code']}</td><td>{escape(e['type'])}{'<br><span class=mut>本地样例</span>' if e['sample'] else ''}</td>"
                  f"<td>{escape(e['title'][:80])}<br><a href='{escape(e['url'])}'>{escape(e['url'])}</a><br><span class='mut'>{escape(e['excerpt'][:160])}</span></td>"
                  f"<td>发布 {escape(e['published_at'])}<br>查阅 {escape(e['fetched_at'][:16].replace('T', ' '))}</td></tr>" for e in rep["evidence"])
    sample = "<div class='warn'>本报告由本地测试样例生成（.example 假域名），不是真实企业数据。</div>" if rep.get("sample") else ""
    return f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><style>{CSS}</style></head><body>
    <div class="first"><h1>{escape(c['name'])}</h1><div class="sub">{escape(c['domain'] or '无官网')} · 目标市场 {escape(c['target_market'] or '—')} · 报告 v{rep['version']} · 生成 {escape(rep['generated_at'][:16].replace('T', ' '))} UTC · 任务 #{rep['task_id']}</div>
      {sample}<div style="margin-top:8px"><span class="rec r-{con['recommendation']}">{escape(con['label'])}</span> {escape(con['reason'])}{'<br><b class=bad>背调结论推翻了初筛判断</b>' if con['overturns_screening'] else ''}</div>
      <div class="grid"><div><div class="k">初筛匹配分（{escape(s['rule_version'] or '—')}）</div><div class="v">{s['score'] if s['score'] is not None else '未评分'} / 100 · 阈值 {s['threshold']}</div></div>
        <div><div class="k">证据充分度</div><div class="v">{escape(st['label'])}</div><div class="k">{escape(st['reason'])}</div></div></div>
      <h2>最重要的 3 条证据</h2><ul>{top or '<li class=mut>没有可用证据</li>'}</ul>
      <div class="grid"><div><div class="k">优先跟进动作（建议）</div><div class="v">{escape(rep['next_action']['text'])}</div></div><div><div class="k">需要问客户的问题</div><div class="v">{escape(rep['question'])}</div></div></div></div>
    <h2>初筛依据</h2><table><tr><th style="width:18%">分项</th><th style="width:10%">得分</th><th>理由</th><th style="width:16%">证据</th></tr>{items}</table>
    <h2>企业画像</h2><table><tr><th style="width:18%">项目</th><th>内容</th><th style="width:16%">证据</th></tr>{prof}</table>
    {f'<h2>商照产品匹配</h2><table><tr><th style="width:12%">产品</th><th>对方的出处</th><th style="width:30%">切入点</th><th style="width:14%">证据</th></tr>{prod}</table>' if prod else ''}
    {f'<h2>项目与近期信号</h2><table><tr><th style="width:14%">类型</th><th>内容</th><th style="width:20%">时间</th><th style="width:12%">证据</th></tr>{sig}</table>' if sig else '<h2>项目与近期信号</h2><p class="mut">尚未证实：没有找到近期项目或采购信号。</p>'}
    <h2>冲突与缺口</h2>{conf}<ul>{gaps}</ul>
    <h2>结论与证据对照</h2><table><tr><th style="width:26%">结论</th><th style="width:13%">类型</th><th style="width:13%">状态</th><th>依据</th></tr>{claims}</table>
    <h2>调查时间线</h2><table><tr><th style="width:17%">时间（UTC）</th><th style="width:12%">来源</th><th>事件</th></tr>{tl}</table>
    <h2>证据索引</h2><table><tr><th style="width:7%">编号</th><th style="width:16%">来源类型</th><th>标题 / 链接 / 摘录</th><th style="width:20%">时间</th></tr>{idx}</table>
    <div class="foot">Artdon Lighting · 企业深度背调 · 规则 {escape(rep['rule_version'])} · 来源页面只作为待核实的数据；采购意向、预算、营收与联系人未经来源证实一律不写。</div>
    </body></html>"""


async def render_report_pdf(report_id: int) -> str:
    row = q("SELECT * FROM research_reports WHERE id=%s", (report_id,), one=True)
    rep = row["report_json"]
    out = Path(app_settings.pdf_dir) / f"research_lead_{row['lead_id']}_v{row['version']}.pdf"
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        from .disc_samples import samples_enabled
        if samples_enabled() and settings().get("dev_fail_pdf_next"):  # 仅本地验收：模拟一次 PDF 生成失败
            set_setting("dev_fail_pdf_next", False)
            raise RuntimeError("模拟的 PDF 生成失败（本地验收开关）")
        from weasyprint import HTML
        await asyncio.to_thread(lambda: HTML(string=html_of(rep)).write_pdf(str(out)))
        q("UPDATE research_reports SET pdf_status='ready', pdf_path=%s, pdf_error='' WHERE id=%s", (str(out), report_id))
        status, msg = "ready", f"PDF 已就绪：v{row['version']}"
    except Exception as exc:
        q("UPDATE research_reports SET pdf_status='failed', pdf_error=%s WHERE id=%s", (str(exc)[:300], report_id))
        status, msg = "failed", f"PDF 生成失败：{str(exc)[:160]}（结构化报告已保存，可只重试 PDF）"
    from .rs_engine import task_event
    await task_event(row["task_id"], row["lead_id"], "pdf_ready" if status == "ready" else "pdf_failed", msg, payload={"report_id": report_id})
    return status
