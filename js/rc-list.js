/* Soulighting AI Workflow Center · js/rc-list.js — 背调列表：未读 / 已读 / 全部与筛选；单条审阅、勾选、当前筛选页全选、带数量的批量入库 */
'use strict';
(function(){
const SAPI=window.__slApi,RC=window.RC;if(!SAPI||!RC)return;
const {api}=SAPI;
const CRM=r=>r.in_crm?tag('f','已入库'):r.lead_status==='dropped'?tag('u','不跟进'):r.lead_status==='opt_out'?tag('u','已退订'):r.pending_verify?tag('i','待核验'):tag('m','待审阅');

function filters(){
  const f=RC.filters,opt=(k,list,all)=>`<select data-rcf="${k}"><option value="">${all}</option>${list.map(([v,t])=>`<option value="${esc(v)}"${String(f[k])===String(v)?' selected':''}>${esc(t)}</option>`).join('')}</select>`;
  return `<div class="ag-card ag-flt"><div class="seg">${[['unread','未读'],['read','已读'],['all','全部']].map(([k,l])=>`<button class="${f.view===k?'on':''}" data-act="rcView" data-v="${k}">${l}</button>`).join('')}</div>
    ${opt('country',RC.data.countries.map(c=>[c,c]),'全部国家')}${opt('min_score',[['85','初筛 ≥85'],['70','初筛 ≥70'],['50','初筛 ≥50']],'全部分数')}
    ${opt('strength',[['strong','证据充分'],['medium','证据一般'],['weak','证据薄弱']],'全部证据充分度')}
    ${opt('state',[['pending_verify','待核验'],['pending_onboard','待入库'],['onboarded','已入库']],'全部状态')}
    <label class="rc-d">完成日期从 <input type="date" data-rcf="date_from" value="${esc(f.date_from)}"></label><label class="rc-d">到 <input type="date" data-rcf="date_to" value="${esc(f.date_to)}"></label></div>`;
}
function bulkBar(items){
  const n=RC.sel.size,all=items.length&&items.every(r=>RC.sel.has(r.lead_id));
  return `<div class="ag-card rc-bulk"><label class="ck"><input type="checkbox" data-rcall${all?' checked':''}> 全选当前筛选结果（${items.length} 条）</label>
    <span class="mut">已选 <b>${n}</b> 家</span><span class="sp"></span>
    ${btn(`入库 CRM（${n} 家）`,'rcBulk','onboard',n>0)}${btn(`保持待审（${n} 家）`,'rcBulk','hold')}${btn(`重新初筛（${n} 家，不查外部）`,'rcBulkRescore')}${n?btn('清空选择','rcClearSel'):''}</div>`;
}
function row(r){
  const c=r.conclusion||{};
  return `<div class="rc-row${r.read?'':' unread'}"><input type="checkbox" data-rcsel="${r.lead_id}"${RC.sel.has(r.lead_id)?' checked':''} aria-label="选择">
    <button class="rc-main" data-act="rcReport" data-v="${r.id}"><span class="rc-nm"><b data-notr>${esc(r.name)}</b>${r.read?'':'<span class="rc-dot">未读</span>'}${r.material_change&&r.version>1?' <span class="tag tg-i">有新结论</span>':''}</span>
      <small>${esc(r.country||'')} · 初筛 ${r.screening_score??'—'} · v${r.version} · 完成 ${RC.at(r.published_at)}</small>
      <span class="rc-find">${RC.t2(RC.REC,r.recommendation)} ${esc(c.reason||'')}</span></button>
    <span class="rc-tags">${RC.t2(RC.STR,r.evidence_strength)}${RC.t2(RC.PDF,r.pdf_status)}${r.read?tag('u','已读'):tag('m','未读')}${CRM(r)}</span></div>`;
}
function result(){
  const L=RC.last;if(!L)return '';
  const ZH={onboarded:'成功入库',already_onboarded:'此前已入库',needs_review:'需要复核',skipped:'跳过',held:'保持待审',failed:'失败'};
  return `<div class="ag-card rc-res"><div class="ag-h"><b>批量结果</b><small class="mut">提交 ${L.submitted} 条 · 去重后 ${L.unique} 家</small><span class="sp"></span><button class="ghost" data-act="rcResX">关闭</button></div>
    <div class="ag-stats">${Object.entries(L.summary).map(([k,v])=>`<span><b>${v}</b>${ZH[k]||k}</span>`).join('')}</div>
    <table class="t"><tr><th>客户</th><th>结果</th><th>原因</th></tr>${L.results.map(x=>`<tr><td data-notr>#${x.lead_id} ${esc(x.name)}</td><td>${esc(ZH[x.result]||x.result)}</td><td>${esc(x.reason)}</td></tr>`).join('')}</table></div>`;
}
RC.views=RC.views||{};
RC.views.list=()=>{
  const items=RC.data.list;
  return [['f',filters()],['res',result()],['bulk',bulkBar(items)],['l',`<div class="ag-card">${items.map(row).join('')||`<div class="note">${RC.filters.view==='unread'?'没有未读的背调报告':'没有符合条件的报告'}</div>`}</div>`]];
};
document.addEventListener('change',e=>{const t=e.target;if(!t.closest||!t.closest('#rcenter'))return;
  if(t.dataset.rcf!==undefined){RC.filters[t.dataset.rcf]=t.value;RC.sel.clear();RC.load(['list']);}
  if(t.dataset.rcsel){const id=+t.dataset.rcsel;t.checked?RC.sel.add(id):RC.sel.delete(id);RC.render();}
  if(t.dataset.rcall!==undefined){RC.data.list.forEach(r=>t.checked?RC.sel.add(r.lead_id):RC.sel.delete(r.lead_id));RC.render();}});
Object.assign(A,{
  rcView(v){RC.filters.view=v;RC.sel.clear();RC.load(['list']);},
  rcClearSel(){RC.sel.clear();RC.render();},
  rcResX(){RC.last=null;RC.render();},
  async rcBulk(decision){
    const items=RC.data.list.filter(r=>RC.sel.has(r.lead_id)).map(r=>({lead_id:r.lead_id,report_id:r.id}));
    if(!items.length)return toast('没有选择任何客户，未执行任何操作');
    if(!confirm(`确认对已选的 ${items.length} 家客户执行「${decision==='onboard'?'入库 CRM':'保持待审'}」？\n（只处理勾选的这 ${items.length} 家；不会发信，也不会建外联任务）`))return;
    try{RC.last=await api('/research/review',{method:'POST',json:{items,decision,batch_key:'b'+Date.now()}});RC.sel.clear();await RC.load(['list']);}
    catch(e){toast('没有成功：'+e.message);}
  },
  rcBulkRescore(){if(!RC.sel.size)return toast('没有选择任何客户');A.rcRescore([...RC.sel].join(','));}
});
})();
