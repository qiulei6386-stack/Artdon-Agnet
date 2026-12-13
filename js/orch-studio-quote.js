/* Soulighting AI Workflow Center · js/orch-studio-quote.js — 自动报价工作台、规则计算、12项校验与 PDF/Excel 导出 */
'use strict';
(function(W){
const SAPI=W.__slApi;if(!SAPI)return;
const {B,api}=SAPI;

const QT={taskId:null,quotes:[],q:null,draft:null,loading:false,showChecks:false,blobs:{},rerender:null};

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

async function loadTask(taskId,rerender){
  if(rerender)QT.rerender=rerender;
  if(!B.tok||!taskId)return;
  QT.taskId=taskId;QT.loading=true;if(QT.rerender)QT.rerender();
  try{
    const r=await api(`/wf-quotes/tasks/${taskId}`);
    QT.quotes=r.quotes||[];QT.q=r.active_quote||null;QT.draft=cloneDraft(QT.q);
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

function render(ST,rerender){
  if(rerender)QT.rerender=rerender;
  const tasks=ST.tasks||[],q=QT.q,d=QT.draft;
  const selOpts=tasks.map(t=>`<option value="${t.id}"${QT.taskId===t.id?' selected':''}>#${t.id} ${esc(t.title||t.task_uid)}</option>`).join('');
  if(!q||!d){
    return `<div class="or-right" style="flex:1"><div class="or-card"><div class="or-card-hd">
      <span>选择报价任务：</span><select id="qtTaskSel" style="width:auto;max-width:340px">${selOpts}</select><span class="sp"></span>
      <button class="sm" data-qt="reload">↻ 刷新</button></div>
      <div class="mut">当前任务尚未执行到「Quotation 自动报价」节点，请先在流程中推进。</div></div></div>`;
  }
  const rules=q.rules_snapshot_json||{},profs=rules.document_profiles||{},val=q.validation_json||{};
  const blk=val.blocking_issues||[],wrn=val.warnings||[],chks=val.checks||[];
  const optProf=(list,cur)=>(list||[]).map(x=>`<option value="${x.legacy_id}"${+cur===+x.legacy_id?' selected':''}>${esc(x.name)}</option>`).join('')||`<option value="${cur}">#${cur}</option>`;
  const valBanner=`<div class="or-card">
    <div class="or-card-hd"><span>Validation 报价审计（12 项规则 + AI 防泄露）</span>
      <span class="or-st ${val.passed?'st-done':'st-failed'}">${val.passed?'✓ 校验通过，可进入审核':'✕ 存在阻断项，禁止外发'}</span>
      <span class="sp"></span><button class="sm" data-qt="toggleChecks">${QT.showChecks?'收起清单':'查看 12 项明细'}</button>
    </div>
    ${blk.length?`<div class="qt-err">${blk.map(x=>`<div>✕ ${esc(x)}</div>`).join('')}</div>`:''}
    ${wrn.length?`<div class="qt-warn">${wrn.map(x=>`<div>⚠ ${esc(x)}</div>`).join('')}</div>`:''}
    ${!blk.length&&!wrn.length?'<div class="qt-ok">✓ 全部参数、采购价有效期、最低毛利率与金额计算校验无异常</div>':''}
    ${val.ai_review&&val.ai_review.summary?`<div class="mut" style="font-size:11.5px;margin-top:6px">AI 审计摘要：${esc(val.ai_review.summary)}</div>`:''}
    ${QT.showChecks?`<table class="or-tbl" style="margin-top:8px"><tr><th>校验项</th><th>结果</th><th>说明</th></tr>
      ${chks.map(c=>`<tr><td>${esc(c.label)}</td><td><span class="or-st ${c.status==='pass'?'st-done':c.status==='fail'?'st-failed':'st-waiting_approval'}">${esc(c.status)}</span></td><td>${esc(c.message)}</td></tr>`).join('')}
    </table>`:''}
  </div>`;

  const linesHtml=(q.lines_json||[]).map((l,i)=>{
    const dl=d.lines[i]||{},im=(l.images||[])[0];
    const thumb=im?`<img class="src-img sm" data-qt-img="${esc(im.version_id)}/${esc(im.asset_kind)}/${esc(im.asset_slot)}">`:'无图';
    const lowM=l.purchase_price&&l.net_margin_pct<q.min_margin_pct;
    return `<tr>
      <td>${l.line_no}</td><td>${thumb}</td>
      <td><b>${esc(l.temp_product_id)}</b><div class="mut" style="font-size:10.5px">内部源：${esc(l.supplier_name)}</div>
        <textarea class="qt-inp" rows="2" style="width:230px" data-ql="${i}:customer_description">${esc(dl.customer_description)}</textarea></td>
      <td><input class="qt-inp" type="number" style="width:66px" data-ql="${i}:qty" value="${dl.qty}"></td>
      <td><input class="qt-inp" type="number" step="0.01" style="width:76px" data-ql="${i}:purchase_price" value="${dl.purchase_price}" placeholder="待填">${esc(l.price_currency)}<div class="mut" style="font-size:10.5px">${esc(l.price_valid_status)}</div></td>
      <td><input class="qt-inp" type="number" step="0.5" style="width:58px" data-ql="${i}:discount_pct" value="${dl.discount_pct}">%</td>
      <td>${l.markup_ratio||0}x</td>
      <td><b>${l.net_unit_price.toFixed(2)}</b><div class="mut" style="font-size:10.5px">面价 ${l.list_unit_price.toFixed(2)}</div></td>
      <td><b>${l.line_total.toFixed(2)}</b></td>
      <td style="color:${lowM?'#fca5a5':'#6ee7b7'}"><b>${l.net_margin_pct}%</b><div class="mut" style="font-size:10.5px">毛利 ${l.gross_margin_pct}%</div></td>
    </tr>`;
  }).join('');

  return `<div class="or-right" style="flex:1">
    <div class="or-card"><div class="or-card-hd">
      <span>报价单：</span><select id="qtTaskSel" style="width:auto;max-width:260px">${selOpts}</select>
      <span class="or-pill">${esc(q.quote_number||q.quote_uid)} (v${q.version})</span>
      <span class="or-st ${q.status==='approved'?'st-done':q.status==='pending_review'?'st-waiting_approval':'st-queued'}">${esc(q.status)}</span>
      <span class="sp"></span>
      <button class="pri sm" data-qt="save"${QT.loading?' disabled':''}>💾 保存重算与校验</button>
      <button class="sm" data-qt="genFiles"${QT.loading?' disabled':''}>⚙ 生成 PDF/Excel</button>
      <button class="sm" data-qt="dlPdf"${q.pdf_ready?'':' disabled'}>📄 PDF</button>
      <button class="sm" data-qt="dlExcel"${q.excel_ready?'':' disabled'}>📊 Excel</button>
      <button class="sm" data-qt="reload">↻</button>
    </div>
    <div class="qt-grid">
      <label>客户（${esc(q.customer_code)}）<input value="${esc(q.customer_name)}" readonly></label>
      <label>客户等级<select data-qf="customer_level">${['P0','P1','P2','P3','P4','P5'].map(p=>`<option value="${p}"${d.customer_level===p?' selected':''}>${p}</option>`).join('')}</select></label>
      <label>报价币种 (FX ${q.fx_rate})<select data-qf="currency">${['USD','EUR','CNY'].map(c=>`<option value="${c}"${d.currency===c?' selected':''}>${c}</option>`).join('')}</select></label>
      <label>定价模式<select data-qf="pricing_mode"><option value="level"${d.pricing_mode==='level'?' selected':''}>客户等级倍率</option><option value="margin"${d.pricing_mode==='margin'?' selected':''}>目标毛利率</option></select></label>
      <label>目标毛利 (%)<input type="number" step="1" data-qf="margin_target_pct" value="${d.margin_target_pct}"></label>
      <label>税率加点 (%)<input type="number" step="0.5" data-qf="tax_rate_pct" value="${d.tax_rate_pct}"></label>
      <label>包装费<input type="number" step="1" data-qf="packaging_fee" value="${d.packaging_fee}"></label>
      <label>运费<input type="number" step="1" data-qf="freight_fee" value="${d.freight_fee}"></label>
      <label>公司抬头<select data-qf="header_id">${optProf(profs.header,d.header_id)}</select></label>
      <label>收款银行<select data-qf="bank_id">${optProf(profs.bank,d.bank_id)}</select></label>
      <label>贸易条款<input data-qf="trade_terms" value="${esc(d.trade_terms)}"></label>
      <label>报价有效期<input data-qf="valid_until" value="${esc(d.valid_until)}"></label>
    </div>
    <div style="display:flex;gap:16px;flex-wrap:wrap;margin-top:8px;font-size:12.5px">
      <span>小计：<b>${q.currency} ${q.subtotal.toFixed(2)}</b></span>
      <span>总计（含费）：<b style="color:#7dd3fc">${q.currency} ${q.grand_total.toFixed(2)}</b></span>
      <span>内部总成本：<b>${q.currency} ${q.total_cost_quote.toFixed(2)}</b></span>
      <span>平均毛利率：<b style="color:${q.avg_margin_pct<q.min_margin_pct?'#fca5a5':'#6ee7b7'}">${q.avg_margin_pct}%</b>（底线 ${q.min_margin_pct}%）</span>
    </div></div>
    ${valBanner}
    <div class="or-card"><div class="or-card-hd"><span>报价明细（采购价与利润仅内部可见，PDF/Excel 对客户完全隔离）</span></div>
      <div style="overflow:auto"><table class="or-tbl"><tr><th>#</th><th>图</th><th>对客户描述（可改）</th><th>数量</th><th>内部采购价(CNY)</th><th>折扣</th><th>加价倍率</th><th>销售单价</th><th>行总价</th><th>净/毛利率</th></tr>
        ${linesHtml}</table></div></div></div>`;
}

function onInput(t){
  if(t.id==='qtTaskSel'){loadTask(+t.value);return;}
  if(t.dataset&&t.dataset.qf&&QT.draft){QT.draft[t.dataset.qf]=t.value;}
  if(t.dataset&&t.dataset.ql&&QT.draft){const [idx,k]=t.dataset.ql.split(':');if(QT.draft.lines[+idx])QT.draft.lines[+idx][k]=t.value;}
}

async function onClick(v,rerender){
  if(rerender)QT.rerender=rerender;
  if(v==='reload')return loadTask(QT.taskId);
  if(v==='toggleChecks'){QT.showChecks=!QT.showChecks;return QT.rerender&&QT.rerender();}
  if(v==='dlPdf')return downloadFile('pdf');
  if(v==='dlExcel')return downloadFile('excel');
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
      QT.draft=cloneDraft(QT.q);
      await api(`/wf-quotes/${QT.q.id}/generate-files`,{method:'POST'});
      await loadTask(QT.taskId);
      toast('报价已重算校验并刷新 PDF/Excel');
    }else if(v==='genFiles'){
      await api(`/wf-quotes/${QT.q.id}/generate-files`,{method:'POST'});
      await loadTask(QT.taskId);toast('已重新生成 PDF 与 Excel 报价单');
    }
  }catch(e){toast(e.message);}
  finally{QT.loading=false;if(QT.rerender)QT.rerender();}
}

W.__orchQuote={render,loadTask,onClick,onInput,hydrateThumbs,getTaskId:()=>QT.taskId};
})(window);
