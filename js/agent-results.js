/* Soulighting AI Workflow Center · js/agent-results.js — 视图 4：某一次运行的搜索结果。按公司汇总，每条来源可展开；事实 / 推断 / 待核实分开标注；人工确认、合并、标记不相关 */
'use strict';
(function(){
const SAPI=window.__slApi,AG=window.AG;if(!SAPI||!AG)return;
const {api}=SAPI;
const link=(u,t)=>u?`<a href="${esc(/^https?:/.test(u)?u:'https://'+u)}" target="_blank" rel="noopener" data-notr>${esc(t||u)}</a>`:'<span class="mut">—</span>';
const LEAD_ST={pending_confirm:'待人工确认入库',confirmed:'已入库 CRM',in_crm:'已入库 CRM',dropped:'已标记不跟进',new:'新线索'};
const F='<span class="ag-lbl f">事实</span>',I='<span class="ag-lbl i">推断</span>',P='<span class="ag-lbl p">待核实</span>';

function header(run){
  const cfg=run.config,s=run.stats||{};
  const crs=run.channel_runs.map(c=>`<tr><td>${AG.CH_ZH[c.channel]}${c.attempt>1?` <small class="mut">第 ${c.attempt} 次</small>`:''}<br><small class="mut">${esc(((AG.data.meta||{}).methods||{})[c.channel+':'+c.method]?.label||c.method)}</small></td>
    <td>${AG.st(c.status)}${c.error?`<br><small class="bad">${esc(c.error)}</small>`:''}</td><td>${c.hit_count}</td>
    <td><small>用户输入：</small><span data-notr>${esc(c.user_terms||'—')}</span><br><small>发给服务：</small><span data-notr>${c.sent_queries.length?c.sent_queries.map(esc).join('；'):'<span class="mut">未发出</span>'}</span>
      <br><small>服务实际搜索：</small><span data-notr>${c.returned_queries==null?'<span class="mut">未返回</span>':c.returned_queries.length?[...new Set(c.returned_queries)].map(esc).join('；'):'<span class="mut">空</span>'}</span></td></tr>`).join('');
  const failed=(s.failed_channels||[]).length;
  return `<div class="ag-card"><div class="ag-h"><b>运行 #${run.run_id}</b>${AG.st(run.status)}<span class="ag-chip">${AG.TRIG_ZH[run.trigger]||esc(run.trigger)}</span>${run.sample?`<span class="tag tg-u">本地样例：${esc(run.sample)}（非真实搜索）</span>`:''}
      <span class="sp"></span>${run.plan_id?`<button class="sm" data-act="agPlanOpen" data-v="${run.plan_id}">计划：<span data-notr>${esc(run.plan_name||'#'+run.plan_id)}</span></button>`:''}${failed&&!['queued','running'].includes(run.status)?btn(`仅重试失败渠道（${failed}）`,'agRetry',run.run_id,1):''}</div>
    <div class="ag-meta">开始 ${AG.when(run.started)} · 结束 ${run.finished?AG.when(run.finished):'<span class="mut">进行中</span>'} · 耗时 ${AG.dur(run.duration_s)}${run.note?` · ${esc(run.note)}`:''}</div>
    ${run.legacy?`<div class="note">${esc(run.legacy_note)}</div>`:`<div class="ag-stats"><span><b>${Object.values(s.channel_hits||{}).reduce((a,b)=>a+b,0)}</b>来源命中<small>按来源记录数</small></span><span><b>${s.candidates??0}</b>候选公司<small>去重后的企业数</small></span>
      <span><b>${s.new??0}</b>新增<small>本次新建客户</small></span><span><b>${s.existing??0}</b>已有客户<small>另计，不算新增</small></span><span><b>${s.pending_review??0}</b>待人工确认</span><span><b>${s.unverified??0}</b>未核验</span><span><b>${s.skipped??0}</b>跳过</span></div>
      <details class="fold"><summary>本次冻结的配置与各渠道查询词</summary><ul class="ag-sum">${(run.summary||[]).map(x=>`<li>${esc(x)}</li>`).join('')}</ul>
        <table class="t"><tr><th>渠道</th><th>状态</th><th>命中</th><th>查询词</th></tr>${crs}</table>
        ${Object.keys(s.unverified_reasons||{}).length?`<div class="note">未核验原因：${Object.entries(s.unverified_reasons).map(([k,v])=>`${esc(k)}（${v}）`).join('；')}</div>`:''}
        ${Object.keys(s.skipped_reasons||{}).length?`<div class="note">跳过原因：${Object.entries(s.skipped_reasons).map(([k,v])=>`${esc(k)}（${v}）`).join('；')}</div>`:''}</details>`}</div>`;
}
function source(s,run){
  const loc=s.located_json||{},ev=s.link_evidence||[],rev=(s.review_json||{}).candidates||[],ex=(s.review_json||{}).extra||{};
  const acts=[];
  if(['pending_review','unverified'].includes(s.outcome)){if(s.verify_status==='verified')acts.push(btn('确认为新客户','agHitAct',`${s.id}:confirm_new`,1));rev.forEach(c=>acts.push(btn(`合并到 #${c.id} ${esc(c.name)}（${esc(c.why)}）`,'agHitAct',`${s.id}:link:${c.id}`)));}
  if(s.outcome!=='irrelevant')acts.push(btn('标记不相关','agHitAct',`${s.id}:irrelevant`));else acts.push(btn('重新打开','agHitAct',`${s.id}:reopen`));
  return `<div class="ag-src${AG.hitId===s.id?' hl':''}" id="ag-hit-${s.id}"><div class="ag-srch"><span class="ag-chip">${AG.CH_ZH[s.channel]}</span><span class="ag-chip">${esc(AG.KIND_ZH[s.source_kind]||s.source_kind)}</span>
      ${tag(AG.OUT_CLS[s.outcome]||'u',AG.OUT_ZH[s.outcome]||s.outcome)}<b data-notr>${esc(s.title||s.claimed_name||'')}</b></div>
    <dl class="kvg"><dt>来源页面</dt><dd>${F} ${link(s.url)}${s.platform_id?` <small class="mut">ID ${esc(s.platform_id)}</small>`:''}</dd>
      <dt>发现方式</dt><dd>${esc(((AG.data.meta||{}).methods||{})[s.channel+':'+s.method]?.label||s.method)} · 服务 ${esc(s.provider||'—')}</dd>
      <dt>查询词</dt><dd data-notr>${esc(s.query_sent||'—')}</dd>
      <dt>官网核验</dt><dd>${s.verify_status==='verified'?F:P} ${esc(s.verify_reason)}${s.verified_url?' · '+link(s.verified_url):''}</dd>
      ${ev.length?`<dt>身份证据</dt><dd>${ev.map(e=>`${/仅检索摘要/.test(e.by)?P:I} ${esc(e.by)}：${link(e.url,e.detail||e.url)}`).join('<br>')}</dd>`:''}
      ${(loc.evidence||[]).length?`<dt>核验所在地</dt><dd>${loc.country?I+' '+esc(loc.country):P+' 证据冲突：'+esc((loc.conflict||[]).join(' / '))}（${loc.evidence.map(e=>`${esc(e.by)}`).join('；')}）</dd>`:''}
      ${ex.channel_country_self_declared?`<dt>频道自填国家</dt><dd>${P} ${esc(ex.channel_country_self_declared)}（频道自己填写，不作为所在地证据）</dd>`:''}
      <dt>判断</dt><dd>${esc(s.outcome_reason||'—')}</dd></dl><div class="frow">${acts.join('')}</div></div>`;
}
function company(g,run){
  const cfg=run.config||{},m=cfg.market||{},loc=g.located||{},crm=g.lead_id?(LEAD_ST[g.lead_status]||g.lead_status||'—'):'未建客户';
  const todo=[];if(!loc.country&&g.lead_id)todo.push('所在国家未能从官网证实');if(g.sources.some(s=>s.outcome==='pending_review'))todo.push('有来源待人工确认');if(g.sources.every(s=>s.verify_status!=='verified'))todo.push('官网未核验');
  const crmBtns=g.lead_id?(g.lead_status==='pending_confirm'?btn('确认入库 CRM','agCrmOk',g.lead_id,1)+btn('不跟进','agCrmDrop',g.lead_id):'')+btn('打开客户','agLead',`${g.lead_id}:${run.run_id}:`)+btn('发现历史','agHist',g.lead_id):'';
  const hist=g.lead_id&&AG.data.history[g.lead_id];
  return `<div class="ag-co o-${g.outcome}"><div class="ag-coh">${tag(AG.OUT_CLS[g.outcome]||'u',AG.OUT_ZH[g.outcome]||g.outcome)}<b data-notr>${esc(g.name||'（无名称）')}</b>${g.lead_id?`<small class="mut">客户 #${g.lead_id}</small>`:''}
      <span class="sp"></span><small>${g.sources.length} 条来源证据</small></div>
    <dl class="kvg"><dt>目标市场</dt><dd>${esc(m.country||run.country||'')} ${esc(m.city||'')}</dd><dt>核验所在地</dt><dd>${loc.country?I+' '+esc(loc.country):P+' 未证实'}</dd>
      <dt>官网</dt><dd>${g.website?F+' '+link(g.website):P+' 未核验'}</dd><dt>来源类型</dt><dd>${[...new Set(g.sources.map(s=>AG.KIND_ZH[s.source_kind]||s.source_kind))].join('、')}</dd>
      <dt>匹配理由</dt><dd>${(()=>{const ai=(g.sources.map(s=>(s.review_json||{}).ai).find(Boolean));return ai?(ai.used?`<span class="ag-lbl i">AI 推断</span> ${esc(ai.fit_reason||'')}${ai.customer_type?` · 类型：${esc(ai.customer_type)}`:''}`:`${P} ${esc(ai.note)}${ai.fit_reason?'：'+esc(ai.fit_reason):''}`):(g.sources.map(s=>s.outcome_reason).filter(Boolean)[0]?esc(g.sources.map(s=>s.outcome_reason).filter(Boolean)[0]):'<span class="mut">—</span>');})()}</dd>
      <dt>首次 / 最近发现</dt><dd>${g.first_seen?`${esc(g.first_seen.local)} / ${esc(g.last_seen.local)} · 共 ${g.run_count} 次运行`:'本次'}</dd><dt>CRM 状态</dt><dd>${esc(crm)}</dd>
      ${todo.length?`<dt>待确认项</dt><dd>${todo.map(t=>P+' '+esc(t)).join('<br>')}</dd>`:''}</dl>
    <div class="frow">${crmBtns}</div>${hist?AG.historyView(hist,run.run_id):''}
    <details class="fold"${g.sources.some(s=>s.id===AG.hitId)||g.outcome!=='unverified'?' open':''}><summary>来源命中（${g.sources.length}）</summary>${g.sources.map(s=>source(s,run)).join('')}</details></div>`;
}
AG.historyView=(h,curRun)=>`<div class="ag-hist"><b>发现历史</b> <small class="mut">首次 ${h.first_seen?esc(h.first_seen.local):'—'} · 最近 ${h.last_seen?esc(h.last_seen.local):'—'} · ${h.runs.length} 次运行</small>
  <ul>${h.sources.map(s=>`<li><a href="#" data-act="agRunHit" data-v="${s.run_id}:${s.id}">运行 #${s.run_id}</a>${s.run_id===curRun?' <small class="mut">（当前）</small>':''} · ${esc(s.at.local)} · ${AG.CH_ZH[s.channel]} · ${esc(AG.KIND_ZH[s.source_kind]||s.source_kind)} · ${link(s.url,s.title||s.url)} · ${esc(AG.OUT_ZH[s.outcome]||s.outcome)}</li>`).join('')}
  ${h.legacy_runs.map(r=>`<li><a href="#" data-act="agRun" data-v="${r.run_id}">运行 #${r.run_id}</a> · ${r.started?esc(r.started.local):''} · ${esc(r.note)}</li>`).join('')}</ul></div>`;

AG.views=AG.views||{};
AG.views.run=()=>{
  if(!AG.runId){const tl=AG.data.timeline.filter(t=>t.kind==='run').slice(0,8);
    return [['pick',`<div class="ag-card"><div class="note">先选择一次运行：从「时间线」或计划里点开，或点下面任意一条。</div>${tl.map(t=>`<button class="ag-tl" data-act="agRun" data-v="${t.run_id}">运行 #${t.run_id} · ${esc(t.plan_name||'临时搜索')} · ${AG.st(t.status)}</button>`).join('')}</div>`]];}
  const run=AG.data.runs[AG.runId];if(!run)return [['l','<div class="ag-card note">正在读取运行 #'+AG.runId+'…</div>']];
  const view=AG.resView||'results',hideEx=typeof getHideExisting==='function'&&getHideExisting();
  const tabs=`<div class="ag-card ag-subtabs">${['results','process'].map(k=>`<button class="${view===k?'on':''}" data-act="agResView" data-v="${k}">${k==='results'?'结果（按公司）':'运行过程'}</button>`).join('')}
    <span class="sp"></span><label class="ag-hide-ex" style="font-size:12px;display:inline-flex;align-items:center;gap:4px;cursor:pointer;margin-right:6px"><input type="checkbox" data-aghideex${hideEx?' checked':''}> 隐藏已有客户</label><select data-agres><option value="all">全部结果</option>${['new','existing','pending_review','unverified','skipped','irrelevant'].map(k=>`<option value="${k}"${AG.resFilter===k?' selected':''}>${AG.OUT_ZH[k]}</option>`).join('')}</select></div>`;
  const cos=run.companies.filter(g=>{
    if(hideEx&&AG.resFilter!=='existing'&&g.outcome==='existing')return false;
    return AG.resFilter==='all'||g.outcome===AG.resFilter||g.sources.some(s=>s.outcome===AG.resFilter);
  });
  const body=view==='process'?AG.processView(run):run.legacy?`<div class="ag-card">${run.companies.map(g=>`<div class="ag-co"><b data-notr>${esc(g.name)}</b> <small>${esc(g.domain)} · 旧状态 ${esc(g.legacy_status)}</small>${g.lead_id?' '+btn('打开客户','agLead',`${g.lead_id}:${run.run_id}:`):''}<div class="note">来源证据：历史未记录</div></div>`).join('')||'<div class="note">没有保存结果名单</div>'}</div>`
    :`<div class="ag-card">${cos.map(g=>company(g,run)).join('')||`<div class="note">${['queued','running'].includes(run.status)?'正在搜索，结果会逐步出现…':'这次运行没有符合条件的结果'}</div>`}</div>`;
  return [['h',header(run)],['t',tabs],['b'+view,body]];
};
document.addEventListener('change',e=>{const t=e.target;if(t.dataset&&t.dataset.agres!==undefined&&t.closest('#agent')){AG.resFilter=t.value;AG.render();}if(t.dataset&&t.dataset.aghideex!==undefined&&t.closest('#agent')){if(typeof setHideExisting==='function')setHideExisting(t.checked);AG.render();}});
async function act(fn,ok){try{await fn();toast(ok);await AG.refresh();}catch(e){toast('没有成功：'+e.message);}}
Object.assign(A,{
  agResView(v){AG.resView=v;AG.render();},
  agPlanOpen(id){AG.openAt('plans',id);},
  agRunHit(v){const [r,h]=v.split(':');AG.openAt('run',r,h);AG.resView='results';},
  agHitAct(v){const [id,action,lead]=v.split(':');act(()=>api(`/discovery/hits/${id}/action`,{method:'POST',json:{action,lead_id:lead?+lead:null}}),
    {confirm_new:'已确认为新客户（待人工入库）',link:'已合并到该客户，只增加来源记录',irrelevant:'已标记不相关',reopen:'已重新打开'}[action]);},
  agCrmOk(id){act(()=>api(`/leads/${id}/confirm-crm`,{method:'POST'}),'已确认入库 CRM（沿用原有入库流程）');},
  agCrmDrop(id){if(!confirm('确认把这位客户标记为不跟进？'))return;act(()=>api(`/leads/${id}/drop`,{method:'POST'}),'已标记不跟进');},
  async agHist(id){if(AG.data.history[id]){delete AG.data.history[id];AG.render();return;}try{AG.data.history[id]=await api(`/leads/${id}/discovery-history`);AG.render();}catch(e){toast(e.message);}}
});
})();
