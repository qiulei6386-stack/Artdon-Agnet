/* Soulighting AI Workflow Center · js/orch-studio-quote.js — 三栏报价审核与计算工作台 */
'use strict';
(function(W){
const SAPI=W.__slApi,RV=W.__orchReview;if(!SAPI)return;
const {B,api}=SAPI;

const QT={
  taskId:null,meta:null,quotes:[],q:null,draft:null,audit:[],gzCheck:null,
  loading:false,showChecks:false,revNote:'',rejReason:'',blobs:{},rerender:null,onTaskChange:null,
};

function cloneDraft(q){
  if(!q)return null;
  return {
    customer_level:q.customer_level||'P3',currency:q.currency||'USD',pricing_mode:q.pricing_mode||'level',
    multiplier:q.multiplier??1.8,margin_target_pct:q.margin_target_pct??35,tax_rate_pct:q.tax_rate_pct??0,
    header_id:q.header_id||1,bank_id:q.bank_id||3,terms_id:q.terms_id||3,
    payment_terms:q.payment_terms||'',delivery_terms:q.delivery_terms||'',trade_terms:q.trade_terms||'EXWORK',valid_until:q.valid_until||'',
    packaging_fee:q.packaging_fee??0,freight_fee:q.freight_fee??0,other_fee:q.other_fee??0,
    lines:(q.lines_json||[]).map(l=>({
      line_no:l.line_no,temp_product_id:l.temp_product_id,qty:l.qty,
      purchase_price:l.purchase_price??'',price_currency:l.price_currency||'CNY',
      discount_pct:l.discount_pct??0,manual_unit_price:l.manual_unit_price??'',
      customer_description:l.customer_description||'',tax_note:l.tax_note||'',
    })),
  };
}

function hydrateThumbs(root){
  if(!root||!B.tok)return;
  root.querySelectorAll('img[data-qt-img]').forEach(async img=>{
    const p=img.getAttribute('data-qt-img');if(!p)return;
    if(QT.blobs[p]){img.src=QT.blobs[p];return;}
    try{
      const r=await fetch(`/api/v1/gz-bridge/suppliers/assets/${p}`,{headers:{Authorization:`Bearer ${B.tok}`}});
      if(!r.ok)return;
      const u=URL.createObjectURL(await r.blob());QT.blobs[p]=u;
      if(img.isConnected)img.src=u;
    }catch(_){}
  });
}

async function loadQuoteExtras(qid){
  if(!qid){QT.audit=[];return;}
  try{const r=await api(`/wf-quotes/${qid}/audit`);QT.audit=r.logs||[];}catch(_){QT.audit=[];}
}

async function loadTask(taskId,rerender,onTaskChange,keepQuoteId){
  if(rerender)QT.rerender=rerender;
  if(onTaskChange)QT.onTaskChange=onTaskChange;
  if(!B.tok||!taskId)return;
  QT.taskId=taskId;QT.loading=true;QT.gzCheck=null;if(QT.rerender)QT.rerender();
  try{
    const r=await api(`/wf-quotes/tasks/${taskId}`);
    QT.meta={task:r.task,requirements:r.requirements,crm_candidates:r.crm_candidates};
    QT.quotes=r.quotes||[];
    const picked=(keepQuoteId&&QT.quotes.find(x=>x.id===keepQuoteId))||r.active_quote||QT.quotes[0]||null;
    QT.q=picked;QT.draft=cloneDraft(QT.q);
    await loadQuoteExtras(QT.q&&QT.q.id);
  }catch(e){toast(e.message);}
  finally{QT.loading=false;if(QT.rerender)QT.rerender();}
}

async function downloadFile(kind){
  if(!QT.q||!B.tok)return;
  try{
    const r=await fetch(`/api/v1/wf-quotes/${QT.q.id}/${kind}`,{headers:{Authorization:`Bearer ${B.tok}`}});
    if(!r.ok)throw new Error('文件尚未生成或下载失败');
    const blob=await r.blob();
    const a=document.createElement('a');
    a.href=URL.createObjectURL(blob);
    a.download=`${QT.q.quote_number||QT.q.quote_uid}_v${QT.q.version}.${kind==='pdf'?'pdf':'xlsx'}`;
    document.body.appendChild(a);a.click();a.remove();
    setTimeout(()=>URL.revokeObjectURL(a.href),3000);
  }catch(e){toast(e.message);}
}

function render(ST,rerender,onTaskChange){
  if(rerender)QT.rerender=rerender;
  if(onTaskChange)QT.onTaskChange=onTaskChange;
  const tasks=ST.tasks||[],q=QT.q,d=QT.draft;
  const selOpts=tasks.map(t=>`<option value="${t.id}"${QT.taskId===t.id?' selected':''}>#${t.id} ${esc(t.title||t.task_uid)}</option>`).join('');
  if(!q||!d){
    return `<div class="or-right" style="flex:1"><div class="or-card"><div class="or-card-hd">
      <span>选择报价任务：</span><select id="qtTaskSel" style="width:auto;max-width:340px">${selOpts}</select><span class="sp"></span>
      <button class="sm" data-qt="reload">↻ 刷新</button></div>
      <div class="mut">当前任务尚未执行到「Quotation 自动报价」节点，请先在流程中推进。</div></div></div>`;
  }
  const rules=q.rules_snapshot_json||{},profs=rules.document_profiles||{},val=q.validation_json||{},locked=q.status==='approved';
  const dis=locked?' disabled':'';
  const optProf=(list,cur)=>(list||[]).map(x=>`<option value="${x.legacy_id}"${+cur===+x.legacy_id?' selected':''}>${esc(x.name)}</option>`).join('')||`<option value="${cur}">#${cur}</option>`;

  const linesHtml=(q.lines_json||[]).map((l,i)=>{
    const dl=d.lines[i]||{},im=(l.images||[])[0],lowM=l.purchase_price&&l.net_margin_pct<q.min_margin_pct;
    const thumb=im?`<img class="src-img sm" data-qt-img="${esc(im.version_id)}/${esc(im.asset_kind)}/${esc(im.asset_slot)}">`:'无图';
    return `<tr>
      <td>${l.line_no}</td><td>${thumb}</td>
      <td><b>${esc(l.temp_product_id)}</b><div class="mut" style="font-size:10.5px">源：${esc(l.supplier_name)}</div>
        <textarea class="qt-inp" rows="2" style="width:195px" data-ql="${i}:customer_description"${dis}>${esc(dl.customer_description)}</textarea></td>
      <td><input class="qt-inp" type="number" style="width:60px" data-ql="${i}:qty" value="${dl.qty}"${dis}></td>
      <td><input class="qt-inp" type="number" step="0.01" style="width:68px" data-ql="${i}:purchase_price" value="${dl.purchase_price}" placeholder="待填"${dis}>${esc(l.price_currency)}<div class="mut" style="font-size:10px">${esc(l.price_valid_status)}</div></td>
      <td><input class="qt-inp" type="number" step="0.5" style="width:52px" data-ql="${i}:discount_pct" value="${dl.discount_pct}"${dis}>%</td>
      <td>${l.markup_ratio||0}x</td>
      <td><b>${l.net_unit_price.toFixed(2)}</b><div class="mut" style="font-size:10px">面价 ${l.list_unit_price.toFixed(2)}</div></td>
      <td><b>${l.line_total.toFixed(2)}</b></td>
      <td style="color:${lowM?'#fca5a5':'#6ee7b7'}"><b>${l.net_margin_pct}%</b></td>
    </tr>`;
  }).join('');

  const leftHtml=RV?RV.renderLeftColumn(QT.meta,q,QT.quotes):'';
  const rightHtml=RV?RV.renderRightColumn(q,val,QT.audit,QT.gzCheck,QT.loading,QT.showChecks,QT.revNote,QT.rejReason):'';
  const centerHtml=`<div class="qt-col">
    <div class="or-card"><div class="or-card-hd">
      <select id="qtTaskSel" style="width:auto;max-width:210px">${selOpts}</select>
      <span class="or-pill">${esc(q.quote_number||q.quote_uid)} (v${q.version})</span>
      <span class="sp"></span>
      ${locked?'':`<button class="pri sm" data-qt="save"${QT.loading?' disabled':''}>💾 保存重算</button>`}
      <button class="sm" data-qt="genFiles"${QT.loading?' disabled':''}>⚙ 生成附件</button>
      <button class="sm" data-qt="dlPdf"${q.pdf_ready?'':' disabled'}>📄 PDF</button>
      <button class="sm" data-qt="dlExcel"${q.excel_ready?'':' disabled'}>📊 Excel</button>
      <button class="sm" data-qt="reload">↻</button>
    </div>
    <div class="qt-grid">
      <label>客户等级<select data-qf="customer_level"${dis}>${['P0','P1','P2','P3','P4','P5'].map(p=>`<option value="${p}"${d.customer_level===p?' selected':''}>${p}</option>`).join('')}</select></label>
      <label>币种 (FX ${q.fx_rate})<select data-qf="currency"${dis}>${['USD','EUR','CNY'].map(c=>`<option value="${c}"${d.currency===c?' selected':''}>${c}</option>`).join('')}</select></label>
      <label>定价模式<select data-qf="pricing_mode"${dis}><option value="level"${d.pricing_mode==='level'?' selected':''}>等级倍率</option><option value="margin"${d.pricing_mode==='margin'?' selected':''}>目标毛利</option></select></label>
      <label>目标毛利 (%)<input type="number" step="1" data-qf="margin_target_pct" value="${d.margin_target_pct}"${dis}></label>
      <label>包装 / 运费<div style="display:flex;gap:4px"><input type="number" data-qf="packaging_fee" value="${d.packaging_fee}"${dis}><input type="number" data-qf="freight_fee" value="${d.freight_fee}"${dis}></div></label>
      <label>抬头 / 银行<div style="display:flex;gap:4px"><select data-qf="header_id"${dis}>${optProf(profs.header,d.header_id)}</select><select data-qf="bank_id"${dis}>${optProf(profs.bank,d.bank_id)}</select></div></label>
      <label>贸易条款<input data-qf="trade_terms" value="${esc(d.trade_terms)}"${dis}></label>
      <label>有效期<input data-qf="valid_until" value="${esc(d.valid_until)}"${dis}></label>
    </div>
    <div style="display:flex;gap:14px;flex-wrap:wrap;margin-top:8px;font-size:12px">
      <span>小计：<b>${q.currency} ${q.subtotal.toFixed(2)}</b></span>
      <span>总计：<b style="color:#7dd3fc">${q.currency} ${q.grand_total.toFixed(2)}</b></span>
      <span>成本：<b>${q.currency} ${q.total_cost_quote.toFixed(2)}</b></span>
      <span>毛利率：<b style="color:${q.avg_margin_pct<q.min_margin_pct?'#fca5a5':'#6ee7b7'}">${q.avg_margin_pct}%</b></span>
    </div></div>
    <div class="or-card"><div class="or-card-hd"><span>报价明细（采购价与利润仅内部可见，PDF/Excel 严格脱敏）</span></div>
      <div style="overflow:auto"><table class="or-tbl"><tr><th>#</th><th>图</th><th>对客户描述</th><th>数量</th><th>采购价</th><th>折扣</th><th>倍率</th><th>单价</th><th>小计</th><th>净利</th></tr>
        ${linesHtml}</table></div></div></div>`;

  return `<div class="qt-3col">${leftHtml}${centerHtml}${rightHtml}</div>`;
}

function onInput(t){
  if(t.id==='qtTaskSel'){loadTask(+t.value);return;}
  if(t.id==='qtRevNote'){QT.revNote=t.value;return;}
  if(t.id==='qtRejReason'){QT.rejReason=t.value;return;}
  if(t.dataset&&t.dataset.qf&&QT.draft){QT.draft[t.dataset.qf]=t.value;}
  if(t.dataset&&t.dataset.ql&&QT.draft){const [idx,k]=t.dataset.ql.split(':');if(QT.draft.lines[+idx])QT.draft.lines[+idx][k]=t.value;}
}

async function onClick(v,rerender){
  if(rerender)QT.rerender=rerender;
  if(v==='reload')return loadTask(QT.taskId,null,null,QT.q&&QT.q.id);
  if(v==='toggleChecks'){QT.showChecks=!QT.showChecks;return QT.rerender&&QT.rerender();}
  if(v==='dlPdf')return downloadFile('pdf');
  if(v==='dlExcel')return downloadFile('excel');
  if(v.startsWith('selVer:')){
    const qid=+v.slice(7),picked=QT.quotes.find(x=>x.id===qid);
    if(picked){QT.q=picked;QT.draft=cloneDraft(picked);QT.gzCheck=null;await loadQuoteExtras(qid);QT.rerender&&QT.rerender();}
    return;
  }
  if(!QT.q||!QT.draft)return;
  QT.loading=true;if(QT.rerender)QT.rerender();
  try{
    if(v==='save'){
      const d=QT.draft,body={
        customer_level:d.customer_level,currency:d.currency,pricing_mode:d.pricing_mode,
        margin_target_pct:+d.margin_target_pct||35,tax_rate_pct:+d.tax_rate_pct||0,
        header_id:+d.header_id||1,bank_id:+d.bank_id||3,trade_terms:d.trade_terms,valid_until:d.valid_until,
        packaging_fee:+d.packaging_fee||0,freight_fee:+d.freight_fee||0,other_fee:+d.other_fee||0,
        lines:d.lines.map(l=>({line_no:l.line_no,qty:Math.max(1,+l.qty||1),purchase_price:l.purchase_price===''?null:+l.purchase_price,discount_pct:+l.discount_pct||0,customer_description:l.customer_description})),
      };
      QT.q=await api(`/wf-quotes/${QT.q.id}`,{method:'PATCH',json:body});
      await api(`/wf-quotes/${QT.q.id}/generate-files`,{method:'POST'});
      await loadTask(QT.taskId,null,null,QT.q.id);toast('报价已重算校验并更新附件');
    }else if(v==='genFiles'){
      await api(`/wf-quotes/${QT.q.id}/generate-files`,{method:'POST'});
      await loadTask(QT.taskId,null,null,QT.q.id);toast('已生成 PDF 与 Excel');
    }else if(v==='submit'){
      await api(`/wf-quotes/${QT.q.id}/submit`,{method:'POST',json:{note:QT.revNote}});
      await loadTask(QT.taskId,null,null,QT.q.id);toast('已提交待审');
    }else if(v==='reject'){
      await api(`/wf-quotes/${QT.q.id}/reject`,{method:'POST',json:{reason:QT.rejReason||'需核对修改'}});
      await loadTask(QT.taskId,null,null,QT.q.id);toast('已退回修改');
    }else if(v==='approve'){
      const r=await api(`/wf-quotes/${QT.q.id}/approve`,{method:'POST',json:{note:QT.revNote,target_action:'submit'}});
      await loadTask(QT.taskId,null,null,QT.q.id);
      if(QT.onTaskChange)QT.onTaskChange();
      toast((r.sync_result&&r.sync_result.ok)?`已批准并回传广州 (${r.quote.gz_quote_number})`:'已批准锁定（广州回传待重试）');
    }else if(v==='newVer'){
      const nq=await api(`/wf-quotes/${QT.q.id}/new-version`,{method:'POST',json:{reason:QT.revNote}});
      await loadTask(QT.taskId,null,null,nq.id);toast(`已创建新版本 v${nq.version}`);
    }else if(v==='syncGz'){
      const r=await api(`/wf-quotes/${QT.q.id}/sync-gz`,{method:'POST',json:{target_action:'submit'}});
      await loadTask(QT.taskId,null,null,QT.q.id);toast(r.ok?`广州回传成功 (${r.gz_quote_number})`:`回传失败: ${r.error||''}`);
    }else if(v==='checkGz'){
      QT.gzCheck=await api(`/wf-quotes/${QT.q.id}/gz-status`);
      toast(QT.gzCheck.exists?'已确认广州实库记录存在':'广州实库未查到该报价');
    }
  }catch(e){toast(e.message);}
  finally{QT.loading=false;if(QT.rerender)QT.rerender();}
}

W.__orchQuote={render,loadTask,onClick,onInput,hydrateThumbs,getTaskId:()=>QT.taskId};
})(window);
