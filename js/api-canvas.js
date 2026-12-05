/* Soulighting AI Workflow Center · js/api-canvas.js — 直接在主画布 Agent 节点浮层提供一键入库与写信 */
'use strict';
(function(){
const SAPI=window.__slApi;if(!SAPI)return;
const {B,refreshData}=SAPI;
const BRIDGE_NODES=new Set(['src','crm','out']);
let lastKey='';

function ensureBridgeEl(){
  const pop=$('#pop');if(!pop)return null;
  let el=$('#pRealBridge');
  if(!el){
    el=document.createElement('div');
    el.id='pRealBridge';
    el.className='fm';
    el.dataset.notr='1';
    const ed=$('#pEdit');
    if(ed)pop.insertBefore(el,ed);else pop.appendChild(el);
  }
  return el;
}

function renderCanvasBridge(){
  const el=ensureBridgeEl();if(!el)return;
  const show=S.scene==='lead'&&S.sel&&BRIDGE_NODES.has(S.sel);
  if(!show){el.hidden=true;lastKey='';return;}
  el.hidden=false;

  const leadSig=B.leads.slice(0,4).map(l=>`${l.id}:${l.status}:${l.touch_count||0}`).join(',');
  const key=`${S.sel}|${!!B.tok}|${B.leads.length}|${leadSig}|${B.catalog.length}`;
  if(lastKey===key&&el.innerHTML)return;
  lastKey=key;

  if(!B.tok){
    el.innerHTML=`<span class="sec">真实 Agent 操作</span><div class="acts">${btn('登录真实后端（管理真实客户）','realOpen',null,1)}</div>`;
    return;
  }

  const pend=B.leads.filter(l=>l.status==='pending_confirm');
  const rows=B.leads.slice(0,4).map(l=>{
    const p=l.profile_json||{};
    const g=(p.fit_grade&&p.fit_grade.v)||'';
    const act=l.status==='pending_confirm'
      ?btn('一键入库 + AI 写信','discOnboardDraft',l.id,1)
      :(l.touch_count>0?btn('预览开发信','discPreview',l.id,1):btn('AI 写信','discDraft',l.id,1));
    return `<div style="display:flex;justify-content:space-between;align-items:center;gap:6px;padding:3px 0;border-bottom:1px solid var(--line)">
      <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${g?`[${esc(g)}] `:''}<b>${esc(l.name)}</b></span>${act}</div>`;
  }).join('');

  el.innerHTML=`<span class="sec">真实客户快捷处理（官网产品 ${B.catalog.length} 款）</span>
    <div class="acts" style="margin:4px 0">
      ${pend.length?btn(`全部一键入库 (${pend.length})`,'discBulkOk',null,1):''}
      ${btn('打开找客户面板','realOpen')}
    </div>
    ${rows||'<div class="note">暂无真实客户，点击「打开找客户面板」开始搜客</div>'}`;
}

if(typeof renderPop==='function'){
  const origRenderPop=renderPop;
  renderPop=function(){
    origRenderPop.apply(this,arguments);
    renderCanvasBridge();
  };
}
if(B.tok)refreshData();
})();
