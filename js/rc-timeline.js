/* Soulighting AI Workflow Center · js/rc-timeline.js — 时间线：「背调任务」视角与「单个客户」视角（搜客 → 跨渠道命中 → 初筛 → 背调 → 报告 → CRM 决定） */
'use strict';
(function(){
const SAPI=window.__slApi,RC=window.RC,AG=window.AG;if(!SAPI||!RC)return;
const KIND={screened:'初筛评分',queued:'排队',started:'开始',collected:'已有证据',source_hit:'命中',source_skip:'跳过',source_failed:'失败',questions:'待核实问题',
  report_published:'报告发布',pdf_ready:'PDF 就绪',pdf_failed:'PDF 失败',finished:'结束',task_failed:'任务失败',retry:'重试',resumed:'恢复',review:'审阅 / 入库',
  discovery:'搜客命中',lead_created:'客户创建'};
const when=iso=>esc(AG.fmtIn(iso,'Asia/Shanghai'));
function ev(e){
  const links=[];
  if(e.report_id||(e.payload_json||{}).report_id)links.push(`<a href="#" data-act="rcReport" data-v="${e.report_id||e.payload_json.report_id}">打开报告</a>`);
  if(e.run_id)links.push(`<a href="#" data-act="agRunHit" data-v="${e.run_id}:${e.hit_id||''}">搜客运行 #${e.run_id}</a>`);
  if(e.task_id&&RC.tab==='lead')links.push(`<span class="mut">任务 #${e.task_id}</span>`);
  if((e.evidence_ids||[]).length)links.push(`<small class="mut">证据 ${e.evidence_ids.length} 条</small>`);
  const bad=['source_failed','task_failed','pdf_failed'].includes(e.kind);
  return `<li class="${bad?'bad':''}"><time>${when(e.created_at||e.at).slice(5)}</time><span class="ag-chip">${esc(KIND[e.kind]||e.kind)}</span>${e.source?`<span class="ag-chip">${esc(e.source)}</span>`:''}
    <span>${esc(e.message)} <small class="mut">· ${esc(e.actor==='system'?'系统':e.actor)}</small> ${links.join(' ')}</span></li>`;
}
function filters(){
  const f=RC.tl,opt=(k,list,all)=>`<select data-rctl="${k}"><option value="">${all}</option>${list.map(([v,t])=>`<option value="${esc(v)}"${f[k]===v?' selected':''}>${esc(t)}</option>`).join('')}</select>`;
  return `<div class="ag-card ag-flt"><label class="rc-d">从 <input type="date" data-rctl="date_from" value="${esc(f.date_from)}"></label>
    ${opt('market',RC.data.countries.map(c=>[c,c]),'全部市场')}${opt('status',Object.entries(RC.TASK).map(([k,v])=>[k,v[1]]),'全部状态')}
    ${opt('source',[['官网','官网'],['展会目录','展会目录'],['YouTube','YouTube']],'全部来源')}<small class="mut">时间为北京时间；执行者为系统或具体账号</small></div>`;
}
RC.views=RC.views||{};
RC.views.tasks=()=>{
  const tasks=RC.data.tasks;
  const html=tasks.map(t=>`<div class="ag-co"><div class="ag-coh">${RC.t2(RC.TASK,t.status)}<b>任务 #${t.id} · <span data-notr>${esc(t.lead_name)}</span></b><small class="mut">${esc(t.country||'')} · ${esc({auto_threshold:'自动（达到阈值）',manual:'手动',rerun:'重新背调'}[t.trigger]||t.trigger)} · 查询 ${t.queries_used} 次 · 第 ${t.attempt} 次执行</small>
      <span class="sp"></span>${['failed','partial'].includes(t.status)?btn('重试','rcRetryTask',t.id):''}${btn('客户时间线','rcLead',t.lead_id)}</div>
    <div class="ag-meta">建立 ${when(t.created_at)} · 实际开始 ${t.started_at?when(t.started_at):'—'} · 结束 ${t.finished_at?when(t.finished_at):'—'}${t.stop_reason?' · 停止原因：'+esc(t.stop_reason):''}</div>
    ${(t.missing_json||[]).length?`<div class="note">缺少：${t.missing_json.map(m=>`${esc(m.source)}（${esc(m.reason)}）`).join('；')}</div>`:''}${t.error?`<div class="bad">${esc(t.error)}</div>`:''}
    <details class="fold"${t.status==='running'?' open':''}><summary>过程（${t.events.length} 条）</summary><ul class="ag-ev">${t.events.map(ev).join('')}</ul></details></div>`).join('');
  return [['f',filters()],['l',`<div class="ag-card">${html||'<div class="note">没有符合条件的背调任务</div>'}</div>`]];
};
RC.views.lead=()=>{
  const d=RC.data.lead[RC.leadId];
  if(!RC.leadId)return [['x','<div class="ag-card note">从报告或任务里打开某个客户的时间线。</div>']];
  if(!d)return [['x','<div class="ag-card note">正在读取…</div>']];
  return [['h',`<div class="ag-card"><div class="ag-h"><b data-notr>${esc(d.lead?d.lead.name:'')}</b><small class="mut">客户 #${RC.leadId} · 搜客、跨渠道命中、每次初筛与背调、报告和 CRM 决定按时间串起来</small>
      <span class="sp"></span>${btn('打开 CRM 客户','rcCrm',`${RC.leadId}:0`)}${btn('手动发起背调','rcStart',`${RC.leadId}:manual`)}</div><ul class="ag-ev">${d.items.map(ev).join('')}</ul></div>`]];
};
document.addEventListener('change',e=>{const t=e.target;if(t.dataset&&t.dataset.rctl!==undefined&&t.closest('#rcenter')){RC.tl[t.dataset.rctl]=t.value;RC.load(['tasks']);}});
})();
