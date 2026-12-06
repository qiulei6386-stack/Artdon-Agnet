/* Soulighting AI Workflow Center · js/agent-timeline.js — 视图 3：时间线。总览（未来计划 = 预计，已执行 = 实录）与单次运行的逐步过程 */
'use strict';
(function(){
const SAPI=window.__slApi,AG=window.AG;if(!SAPI||!AG)return;
const {api}=SAPI;
const chips=it=>(it.channels||[]).map(k=>{const ch=k.split(':')[0],s=(it.channel_status||{})[k];return `<span class="ag-chip">${AG.CH_ZH[ch]||ch}${s?' '+AG.st(s):''}</span>`;}).join('');
const dayOf=it=>((it.scheduled||it.started||{}).local||'').slice(0,10);

function filters(){
  const f=AG.filters,d=AG.data,countries=[...new Set(d.plans.map(p=>p.config.market&&p.config.market.country).filter(Boolean))];
  const opt=(k,list,all)=>`<select data-agflt="${k}"><option value="">${all}</option>${list.map(([v,t])=>`<option value="${esc(v)}"${String(f[k])===String(v)?' selected':''}>${esc(t)}</option>`).join('')}</select>`;
  return `<div class="ag-card ag-flt">${opt('range',[['3','过去 3 天'],['7','过去 7 天'],['14','过去 14 天'],['30','过去 30 天'],['90','过去 90 天']],'过去 14 天').replace('<option value="">过去 14 天</option>','')}
    ${opt('ahead',[['0','不看未来'],['1','未来 1 天'],['2','未来 2 天'],['7','未来 7 天'],['14','未来 14 天']],'').replace('<option value=""></option>','')}
    ${opt('country',countries.map(c=>[c,c]),'全部国家')}${opt('channel',[['web','网页'],['linkedin','LinkedIn'],['youtube','YouTube']],'全部渠道')}
    ${opt('plan',d.plans.map(p=>[p.id,p.name]),'全部计划')}${opt('trigger',[['manual','手动'],['schedule','定时'],['retry','重试'],['import','人工导入']],'全部触发方式')}
    ${opt('status',[['planned','预计'],['running','运行中'],['done','完成'],['partial','部分成功'],['failed','失败'],['missed','错过执行']],'全部状态')}
    <small class="mut">未来的计划显示为「预计」，已发生的是实录；时间同时显示计划当地时间与北京时间</small></div>`;
}
function row(it){
  const planned=it.kind==='planned';
  const head=planned?`<span class="tag tg-u">预计</span>`:AG.st(it.status);
  const times=planned?`<div>计划时间：${AG.when(it.scheduled)}</div>`
    :`<div>计划时间：${it.scheduled?AG.when(it.scheduled):'<span class="mut">手动发起，无计划时间</span>'}</div><div>实际开始：${AG.when(it.started)} · 结束：${it.finished?AG.when(it.finished):'<span class="mut">进行中</span>'} · 耗时 ${AG.dur(it.duration_s)}</div>`;
  const nums=planned?`<small class="mut">${esc(it.rule_text||'')}</small>`
    :it.legacy?`<span>来源 ${it.hits} · 核验官网 ${it.candidates} · 新增 ${it.new}</span> <small class="mut">（旧记录：渠道与逐步事件为「历史未记录」）</small>`
    :`<span>来源命中 ${it.hits??0} · 候选公司 ${it.candidates??0} · 新增 ${it.new??0} · 已有客户 ${it.existing??0}</span>`;
  const act=planned?'':` data-act="agRun" data-v="${it.run_id}"`;
  return `<button class="ag-tl${planned?' plan':''}"${act}><div class="ag-tlh">${head}<b>${planned?'':`运行 #${it.run_id} · `}<span data-notr>${esc(it.plan_name||'临时搜索')}</span></b>
    <span class="ag-chip">${AG.TRIG_ZH[it.trigger]||esc(it.trigger)}</span>${it.sample?'<span class="tag tg-u">本地样例</span>':''}<span class="sp"></span><small data-notr>${esc(it.country)} ${esc(it.city||'')}</small></div>
    ${times}<div>${chips(it)} ${nums}</div>${it.error||it.note?`<div class="${it.status==='failed'||it.status==='partial'?'bad':'mut'}">${esc([it.note,it.error].filter(Boolean).join(' · '))}</div>`:''}</button>`;
}
AG.views=AG.views||{};
AG.views.timeline=()=>{
  const items=AG.data.timeline;let html='',day='';
  for(const it of items){const d=dayOf(it);if(d!==day){day=d;html+=`<div class="ag-day">${esc(d)}</div>`;}html+=row(it);}
  return [['f',filters()],['l',`<div class="ag-card">${html||'<div class="note">这个范围内没有计划或运行记录</div>'}</div>`]];
};

/* —— 单次运行的过程：每条事件 = 时间 · 渠道 · 动作 · 结果，可点到候选、证据、客户或失败原因 —— */
const KIND={trigger:'触发',channel_start:'发出查询',channel_result:'查询结果',channel_error:'渠道失败',verify:'官网核验',lead_new:'新增待确认',match:'匹配结果',
  summary:'汇总',retry:'重试',resume:'恢复',missed:'错过执行',run_failed:'运行失败',manual:'人工操作'};
AG.processView=run=>{
  if(run.legacy)return `<div class="ag-card"><div class="note">${esc(run.legacy_note)}</div><ul class="ag-ev"><li><time>${AG.when(run.started)}</time><span>开始（已保存）</span></li>
    ${run.finished?`<li><time>${AG.when(run.finished)}</time><span>结束（已保存）：来源 ${run.hits} · 核验官网 ${run.candidates} · 新增 ${run.new}${run.error?' · '+esc(run.error):''}</span></li>`:''}</ul></div>`;
  const evs=run.events.map(e=>{
    const link=e.hit_id?` <a href="#" data-act="agHit" data-v="${e.hit_id}">看这条来源</a>`:'';
    const lead=e.lead_id?` <a href="#" data-act="agLead" data-v="${e.lead_id}:${run.run_id}:${e.hit_id||''}">打开客户 #${e.lead_id}</a>`:'';
    const err=e.kind==='channel_error'||e.kind==='run_failed';
    return `<li class="${err?'bad':''}"><time data-notr>${esc(e.at.local.slice(11))}</time><span class="ag-chip">${esc(KIND[e.kind]||e.kind)}</span>${e.channel?`<span class="ag-chip">${AG.CH_ZH[e.channel]}</span>`:''}<span>${esc(e.message)}${link}${lead}</span></li>`;}).join('');
  const live=['queued','running'].includes(run.status)?'<li class="mut"><time>…</time><span>运行中，新的事件会自动出现</span></li>':'';
  return `<div class="ag-card"><div class="ag-h"><b>运行过程</b><small class="mut">实录 · 时间为计划当地时间（${esc(run.config.market.timezone)}）</small></div><ul class="ag-ev">${evs}${live}</ul></div>`;
};
document.addEventListener('change',e=>{const t=e.target;if(!t.dataset||!t.dataset.agflt||!t.closest('#agent'))return;AG.filters[t.dataset.agflt]=t.value;AG.load(['timeline']);});
Object.assign(A,{
  agHit(id){AG.hitId=+id;AG.resView='results';AG.render();requestAnimationFrame(()=>{const el=document.getElementById('ag-hit-'+id);if(el){el.closest('details')&&(el.closest('details').open=true);el.scrollIntoView({block:'center'});el.classList.add('flash');}});},
  async agRetry(id){try{const r=await api(`/discovery/runs/${id}/retry`,{method:'POST'});toast(`只重试失败的渠道（${r.retried_channel_runs.length} 个），其他渠道的结果保留`);AG.refresh();}catch(e){toast(e.message);}}
});
})();
