/* Soulighting AI Workflow Center · js/rc-report.js — 报告网页版：与 PDF 同一份结构化版本。首页一分钟判断，后面画像、产品匹配、信号、冲突与缺口、时间线、证据索引 */
'use strict';
(function(){
const SAPI=window.__slApi,RC=window.RC,AG=window.AG;if(!SAPI||!RC)return;
const ref=(rep,ids)=>{const code={};rep.evidence.forEach(e=>code[e.id]=e.code);return (ids||[]).filter(i=>code[i]).map(i=>`<a href="#" class="rc-e" data-act="rcEv" data-v="${code[i]}">[${code[i]}]</a>`).join(' ')||'<span class="mut">无证据</span>';};
const B_refresh=()=>{SAPI.refreshData().then(()=>{if(window.__slApi.B)window.__slApi.B.rsLoading={};});};
const link=u=>`<a href="${esc(u)}" target="_blank" rel="noopener" data-notr>${esc(u)}</a>`;

function first(d,rep){
  const c=rep.company,s=rep.screening,con=rep.conclusion,st=rep.evidence_strength,ev={};rep.evidence.forEach(e=>ev[e.id]=e);const notes=rep.top_notes||{};
  const pdf=d.pdf_status==='ready'?btn('下载 PDF','rcPdf',d.id,1):d.pdf_status==='failed'?`${tag('x','PDF 失败')} ${btn('仅重试 PDF（不重新搜索）','rcRetryPdf',d.id,1)}<small class="bad">${esc(d.pdf_error||'')}</small>`:tag('m','PDF 生成中');
  return `<div class="ag-card rc-first">${rep.sample?'<div class="warnbox">本报告由本地测试样例生成（.example 假域名），不是真实企业数据。</div>':''}
    <div class="ag-h"><b class="rc-co" data-notr>${esc(c.name)}</b><small class="mut" data-notr>${esc(c.domain||'无官网')} · 目标市场 ${esc(c.target_market||'—')} · 报告 v${rep.version} · ${RC.at(rep.generated_at)} · 任务 #${rep.task_id}</small><span class="sp"></span>${pdf}</div>
    <div class="rc-con">${RC.t2(RC.REC,con.recommendation)} <b>${esc(con.reason)}</b>${con.overturns_screening?' <span class="tag tg-x">背调结论推翻了初筛判断</span>':''}</div>
    <div class="ag-stats"><span><b>${s.score??'—'}</b>初筛匹配分<small>${esc(s.rule_version||'')} · 阈值 ${s.threshold}</small></span><span><b>${esc(st.label)}</b>证据充分度<small>${esc(st.reason)}</small></span></div>
    <div class="ag-sub">最重要的 3 条证据</div><ul class="rc-top">${rep.top_evidence.map(i=>ev[i]?`<li>${ref(rep,[i])} ${esc(ev[i].type)} · ${esc(notes[String(i)]||ev[i].excerpt)}</li>`:'').join('')||'<li class="mut">没有可用证据</li>'}</ul>
    <div class="rc-two"><div><div class="ag-sub">优先跟进动作（建议）</div>${esc(rep.next_action.text)}</div><div><div class="ag-sub">需要问客户的问题</div>${esc(rep.question)}</div></div>
    <div class="frow">${btn('打开 CRM 客户','rcCrm',`${c.lead_id}:${d.id}`)}${d.first_run_id?btn(`最初的搜索：运行 #${d.first_run_id}`,'agRun',d.first_run_id):''}${btn('客户时间线','rcLead',c.lead_id)}
      ${btn('入库 CRM（本报告）','rcOne',`${c.lead_id}:${d.id}:onboard`,!d.lead.in_crm)}${btn('重新背调','rcStart',`${c.lead_id}:rerun`)}${btn('重新初筛（不查外部）','rcRescore',c.lead_id)}</div></div>`;
}
function changes(d,rep){
  return `<div class="ag-card"><div class="ag-h"><b>与上次相比</b>${d.material_change&&d.version>1?'<span class="tag tg-i">有新结论</span>':''}<span class="sp"></span>
    <select data-rcver>${d.versions.map(v=>`<option value="${v.id}"${v.id===d.id?' selected':''}>v${v.version} · ${esc(RC.REC[v.recommendation]?.[1]||v.recommendation)} · ${RC.at(v.published_at)}</option>`).join('')}</select></div>
    <ul class="ag-sum">${(rep.changes||[]).map(x=>`<li>${esc(x)}</li>`).join('')}</ul>
    ${d.reviews.length?`<div class="ag-sub">CRM 决定</div><ul class="ag-sum">${d.reviews.map(r=>`<li>${RC.at(r.created_at)} · <b data-notr>${esc(r.actor)}</b> · ${esc(r.decision)} → ${esc(r.result)}（${esc(r.reason)}）</li>`).join('')}</ul>`:''}</div>`;
}
function body(rep){
  const tr=(a,b,c)=>`<tr><td>${a}</td><td>${b}</td><td>${c}</td></tr>`;
  const scr=rep.screening.items.map(i=>`<tr><td>${esc(i.label)}</td><td>${i.points} / ${i.max}</td><td>${esc(i.reason)}${i.unknown?' <span class="mut">（未知）</span>':''}</td><td>${ref(rep,i.evidence_ids)}</td></tr>`).join('');
  const sig=rep.signals.map(x=>`<tr><td>${esc(x.type)}${x.repost?'<br><span class="bad">旧项目重新发布</span>':''}</td><td>${esc(x.text)}${x.copies>1?`<br><small class="mut">${x.copies} 个网站出现同一内容，按 1 个独立出处计</small>`:''}</td>
    <td>事件 ${esc(x.event_date)}<br>发布 ${esc(x.published_at)}<br>查阅 ${esc(x.fetched_at.slice(0,10))}</td><td>${ref(rep,x.evidence_ids)}</td></tr>`).join('');
  const conf=rep.conflicts.map(k=>`<div class="warnbox"><b>${esc(k.topic)}（${esc(k.status)}）</b>：${esc(k.detail)}<ul>${k.options.map(o=>`<li>${esc(o.value)} ${ref(rep,o.evidence_ids)}</li>`).join('')}</ul></div>`).join('');
  const cl=rep.claims.map(x=>`<tr><td>${esc(x.statement)}</td><td>${x.kind==='fact'?'事实':'AI / 规则判断'}</td><td>${{supported:'有证据支持',contradicted:'证据矛盾',insufficient:'证据不足'}[x.status]}</td>
    <td>${x.evidence.map(e=>(e.stance==='support'?'支持 ':'矛盾 ')+ref(rep,[e.id])).join(' ')||esc(x.ai_basis||'')}</td></tr>`).join('');
  return [['scr',`<div class="ag-card"><div class="ag-h"><b>初筛依据</b><small class="mut">分项按版本化规则计分；没有证据的项保留「未知」，不给分</small></div><table class="t"><tr><th>分项</th><th>得分</th><th>理由</th><th>证据</th></tr>${scr}</table></div>`],
    ['prof',`<div class="ag-card"><div class="ag-h"><b>企业画像</b></div><table class="t">${rep.profile.map(p=>tr(esc(p.label),esc(p.value),ref(rep,p.evidence_ids))).join('')}</table></div>`],
    ['prod',rep.product_fit.length?`<div class="ag-card"><div class="ag-h"><b>商照产品匹配</b></div><table class="t"><tr><th>产品</th><th>对方的出处</th><th>切入点（建议）</th><th>证据</th></tr>${rep.product_fit.map(p=>`<tr><td>${esc(p.product)}</td><td>${esc(p.need)}</td><td>${esc(p.pitch)}</td><td>${ref(rep,p.evidence_ids)}</td></tr>`).join('')}</table></div>`:''],
    ['sig',`<div class="ag-card"><div class="ag-h"><b>项目与近期信号</b></div>${sig?`<table class="t"><tr><th>类型</th><th>内容</th><th>时间</th><th>证据</th></tr>${sig}</table>`:'<div class="note">尚未证实：没有找到近期项目或采购信号。</div>'}</div>`],
    ['gap',`<div class="ag-card"><div class="ag-h"><b>冲突与缺口</b></div>${conf}<ul class="ag-sum">${rep.gaps.map(g=>`<li>${esc(g.question)}：${esc(g.status)}</li>`).join('')}</ul></div>`],
    ['cl',`<div class="ag-card"><div class="ag-h"><b>结论与证据对照</b></div><table class="t"><tr><th>结论</th><th>类型</th><th>状态</th><th>依据</th></tr>${cl}</table></div>`],
    ['tl',`<div class="ag-card"><div class="ag-h"><b>调查时间线</b><small class="mut">北京时间</small></div><ul class="ag-ev">${rep.timeline.map(t=>`<li><time>${esc(AG.fmtIn(t.at,'Asia/Shanghai').slice(5))}</time>${t.source?`<span class="ag-chip">${esc(t.source)}</span>`:''}<span>${esc(t.message)}</span></li>`).join('')}</ul></div>`],
    ['idx',`<div class="ag-card"><div class="ag-h"><b>证据索引</b><small class="mut">${rep.evidence.length} 条 · 来源页面只作为待核实的数据</small></div><table class="t"><tr><th>编号</th><th>来源类型</th><th>标题 / 链接 / 摘录</th><th>时间</th></tr>
      ${rep.evidence.map(e=>`<tr id="rc-${e.code}"><td class="rc-e">${e.code}</td><td>${esc(e.type)}${e.sample?'<br><small class="mut">本地样例</small>':''}</td><td data-notr>${esc(e.title)}<br>${link(e.url)}<br><small class="mut">${esc(e.excerpt)}</small></td><td>发布 ${esc(e.published_at)}<br>查阅 ${esc(AG.fmtIn(e.fetched_at,'Asia/Shanghai'))}</td></tr>`).join('')}</table></div>`]];
}
RC.views=RC.views||{};
RC.views.report=()=>{
  const d=RC.data.reports[RC.reportId];
  if(!RC.reportId)return [['x','<div class="ag-card note">从背调列表选择一份报告。</div>']];
  if(!d)return [['x',`<div class="ag-card note">正在读取报告 #${RC.reportId}…</div>`]];
  const rep=d.report_json;
  return [['first-'+d.id,first(d,rep)],['chg-'+d.id,changes(d,rep)],...body(rep).map(([k,v])=>[k+'-'+d.id,v])];
};
document.addEventListener('change',e=>{const t=e.target;if(t.dataset&&t.dataset.rcver!==undefined&&t.closest('#rcenter'))RC.openAt('report',t.value);});
Object.assign(A,{
  rcEv(code){const el=document.getElementById('rc-'+code);if(el){el.scrollIntoView({block:'center'});el.classList.add('flash');setTimeout(()=>el.classList.remove('flash'),900);}},
  async rcOne(v){const [lead,rep,decision]=v.split(':');try{const r=await SAPI.api('/research/review',{method:'POST',json:{items:[{lead_id:+lead,report_id:+rep}],decision,batch_key:'one'+Date.now()}});
    const x=r.results[0];toast(`${x.result==='onboarded'?'已入库 CRM':x.result==='already_onboarded'?'此前已入库':'未入库'}：${x.reason}`);B_refresh();if(RC.open)RC.refresh();}catch(e){toast(e.message);}}
});
})();
