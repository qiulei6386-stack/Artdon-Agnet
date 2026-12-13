/* Soulighting AI Workflow Center · js/orch-studio-sourcing.js — 智能选型候选、硬软指标对比与产品数据卡工作台 */
'use strict';
(function(W){
const SAPI=W.__slApi;if(!SAPI)return;
const {B,api}=SAPI;

const SRC={
  taskId:null,data:null,loading:false,compare:false,editId:null,editDraft:null,
  addOpen:false,addDraft:{supplier_name:'',supplier_model:'',product_name:'',cutout_mm:'',power_w:'',purchase_price:'',tax_note:'未税',moq:'',recommendation_reason:''},
  zoomPath:'',blobs:{},rerender:null,onTaskChange:null,
};
const TIER_ZH={exact:'完全匹配',near_match:'近似推荐',alternative:'替代备选',manual:'人工补充'};
const TIER_CLS={exact:'st-done',near_match:'st-waiting_approval',alternative:'st-queued',manual:'st-running'};

function hydrateThumbs(root){
  if(!root||!B.tok)return;
  root.querySelectorAll('img[data-src-img]').forEach(async img=>{
    const p=img.getAttribute('data-src-img');if(!p)return;
    if(SRC.blobs[p]){img.src=SRC.blobs[p];return;}
    try{
      const r=await fetch(`/api/v1/gz-bridge/suppliers/assets/${p}`,{headers:{Authorization:`Bearer ${B.tok}`}});
      if(!r.ok)return;
      const u=URL.createObjectURL(await r.blob());
      SRC.blobs[p]=u;
      if(img.isConnected)img.src=u;
    }catch(_){}
  });
}

async function loadTask(taskId,rerender,onTaskChange){
  if(rerender)SRC.rerender=rerender;
  if(onTaskChange)SRC.onTaskChange=onTaskChange;
  if(!B.tok||!taskId)return;
  SRC.taskId=taskId;SRC.loading=true;if(SRC.rerender)SRC.rerender();
  try{SRC.data=await api(`/sourcing/tasks/${taskId}/candidates`);}
  catch(e){toast(e.message);}
  finally{SRC.loading=false;if(SRC.rerender)SRC.rerender();}
}

function renderCompare(cands){
  const list=cands.filter(c=>c.selected);
  const rows=list.length?list:cands.slice(0,3);
  if(!rows.length)return '<div class="mut">暂无可对比产品</div>';
  const spec=c=>c.specs_json||{};
  const cell=(fn)=>rows.map(c=>`<td>${fn(c)}</td>`).join('');
  return `<div class="or-card"><div class="or-card-hd"><span>产品并排对比矩阵（${rows.length} 款）</span><span class="sp"></span>
    <button class="sm" data-src="toggleCompare">收起对比</button></div>
    <div style="overflow:auto"><table class="or-tbl src-cmp">
      <tr><th>对比维度</th>${rows.map(c=>`<th>${esc(c.supplier_name)} · ${esc(c.supplier_model)}</th>`).join('')}</tr>
      <tr><td>产品图片</td>${cell(c=>{const im=(c.images_json||[])[0];return im?`<img class="src-img sm" data-src-img="${esc(im.version_id)}/${esc(im.asset_kind)}/${esc(im.asset_slot)}">`:'无图';})}</tr>
      <tr><td>匹配分级 / 分数</td>${cell(c=>`<span class="or-st ${TIER_CLS[c.match_tier]||''}">${esc(TIER_ZH[c.match_tier]||c.match_tier)}</span> <b>${c.match_score}</b>分`)}</tr>
      <tr><td>临时检索 ID</td>${cell(c=>`<code>${esc(c.temp_product_id)}</code>`)}</tr>
      <tr><td>开孔尺寸</td>${cell(c=>esc(spec(c).cutout_mm??'—')+' mm')}</tr>
      <tr><td>外形尺寸 / 材质</td>${cell(c=>`${esc(spec(c).dimensions_mm||'—')} · ${esc(spec(c).material||'')}`)}</tr>
      <tr><td>功率 / 光束角 / 色温</td>${cell(c=>`${esc(spec(c).power_w??'—')}W · ${esc(spec(c).beam_angle||'—')} · ${esc(spec(c).cct||'需定档')}`)}</tr>
      <tr><td>防眩与光源支架</td>${cell(c=>`${esc(spec(c).anti_glare||'—')} · ${esc(spec(c).chip_support||'—')}`)}</tr>
      <tr><td>采购单价（人民币/原币）</td>${cell(c=>c.purchase_price!=null?`<b>${c.purchase_price} ${esc(c.price_currency)}</b> (${esc(c.tax_note||'未注明')})`:'<span class="mut">待核价</span>')}</tr>
      <tr><td>MOQ / 交期 / 有效期</td>${cell(c=>`MOQ ${c.moq??'—'} · ${esc(c.lead_time_days||'—')} · ${esc(c.price_valid_until||c.price_valid_status)}`)}</tr>
      <tr><td>差异与注意事项</td>${cell(c=>(c.differences_json||[]).map(d=>`<div>• ${esc(d)}</div>`).join('')||'无明显差异')}</tr>
    </table></div></div>`;
}

function renderCard(c){
  const s=c.specs_json||{},imgs=c.images_json||[],t0=imgs[0],hi=imgs[1]||t0;
  const thumb=t0?`<img class="src-img" data-src-img="${esc(t0.version_id)}/${esc(t0.asset_kind)}/${esc(t0.asset_slot)}" data-src="zoom:${esc(hi.version_id)}/${esc(hi.asset_kind)}/${esc(hi.asset_slot)}" title="点击查看大图">`:'<div class="src-img src-nth">无图</div>';
  const hcs=(c.hard_checks_json||[]).map(h=>`<span class="or-st ${h.status==='pass'?'st-done':h.status==='fail'?'st-failed':'st-queued'}">${h.status==='pass'?'✓':h.status==='fail'?'✕':'?'} ${esc(h.label)}:${esc(h.actual)}</span>`).join(' ');
  const diffs=(c.differences_json||[]).length?`<div class="src-diff">${c.differences_json.map(d=>`• ${esc(d)}`).join('<br>')}</div>`:'';
  const isEdit=SRC.editId===c.id&&SRC.editDraft;
  const editBox=isEdit?`<div class="src-edit">
    <input data-sed="supplier_model" value="${esc(SRC.editDraft.supplier_model)}" placeholder="供应商型号">
    <input data-sed="cutout_mm" value="${esc(SRC.editDraft.cutout_mm)}" placeholder="开孔 mm">
    <input data-sed="power_w" value="${esc(SRC.editDraft.power_w)}" placeholder="功率 W">
    <input data-sed="purchase_price" value="${esc(SRC.editDraft.purchase_price)}" placeholder="采购价">
    <input data-sed="tax_note" value="${esc(SRC.editDraft.tax_note)}" placeholder="税费说明">
    <input data-sed="moq" value="${esc(SRC.editDraft.moq)}" placeholder="MOQ">
    <button class="pri sm" data-src="saveEdit:${c.id}">保存</button>
    <button class="sm" data-src="cancelEdit">取消</button>
  </div>`:'';
  return `<div class="src-card${c.selected?' on':''}">
    <div class="src-top">
      <label class="src-chk"><input type="checkbox" data-src="toggleSel:${c.id}"${c.selected?' checked':''}> 选中</label>
      <span class="or-st ${TIER_CLS[c.match_tier]||''}">${esc(TIER_ZH[c.match_tier]||c.match_tier)} · ${c.match_score}分</span>
      <span class="or-pill">${esc(c.temp_product_id)}</span><span class="sp"></span>
      <button class="sm" data-src="edit:${c.id}">✎</button>
      <button class="warn sm" data-src="del:${c.id}">✕</button>
    </div>
    <div class="src-main">${thumb}<div class="src-info">
      <div style="font-size:13px"><b>${esc(c.supplier_name)}</b> · <b>${esc(c.supplier_model)}</b></div>
      <div class="mut" style="font-size:11.5px;margin:2px 0">${esc(c.product_name)}</div>
      <div style="display:flex;gap:4px;flex-wrap:wrap;margin:4px 0">${hcs}</div>
      <div style="font-size:12px">采购价：${c.purchase_price!=null?`<b style="color:#6ee7b7">${c.purchase_price} ${esc(c.price_currency)}</b> <span class="mut">(${esc(c.tax_note||'未注明')} · ${esc(c.price_valid_status)})</span>`:'<span style="color:#fcd34d">未标注/待核价</span>'} · MOQ ${c.moq??'—'}</div>
      <div class="mut" style="font-size:11px;margin-top:3px">规格：${esc(s.dimensions_mm||'—')} · ${esc(s.power_w??'—')}W · ${esc(s.beam_angle||'—')} · ${esc(s.anti_glare||'')}</div>
      <div class="mut" style="font-size:11px">来源：${esc(c.source_title)} · ${esc(c.source_location)} (${esc(c.data_version)})</div>
    </div></div>
    ${c.recommendation_reason?`<div style="font-size:11.5px;margin-top:6px">推荐理由：${esc(c.recommendation_reason)}</div>`:''}
    ${diffs}${editBox}
  </div>`;
}

function render(ST,rerender,onTaskChange){
  if(rerender)SRC.rerender=rerender;
  if(onTaskChange)SRC.onTaskChange=onTaskChange;
  const tasks=ST.tasks||[];
  const d=SRC.data,tk=(d&&d.task)||{},cands=(d&&d.candidates)||[],cards=(d&&d.data_cards)||[],req=d&&d.requirements||{},crm=(d&&d.crm_candidates)||[];
  const items=(req.items&&req.items[0])||{},selCnt=cands.filter(c=>c.selected).length;
  const selOpts=tasks.map(t=>`<option value="${t.id}"${SRC.taskId===t.id?' selected':''}>#${t.id} ${esc(t.title||t.task_uid)} (${esc(t.status)})</option>`).join('');
  const c0=crm[0];
  const reqBar=d?`<div class="or-card"><div class="or-card-hd">
    <span>选型任务：</span><select id="srcTaskSel" style="width:auto;max-width:340px">${selOpts}</select>
    ${c0?`<span class="or-pill">CRM: ${esc(c0.code)} ${esc(c0.name)} (${esc(c0.level||c0.grade||'—')})</span>`:''}
    <span class="sp"></span>
    <button class="sm" data-src="toggleCompare">${SRC.compare?'隐藏对比':`⚖ 对比产品 (${selCnt||Math.min(3,cands.length)})`}</button>
    <button class="sm" data-src="toggleAdd">＋ 手动补充</button>
    <button class="pri sm" data-src="confirm"${SRC.loading||!selCnt?' disabled':''}>✓ 确认选型并生成数据卡 (${selCnt})</button>
    <button class="sm" data-src="reload">↻</button>
  </div>
  <div class="mut" style="font-size:12px">客户需求：${esc(items.category||'—')} · 开孔 ${esc(items.cutout_mm??'—')}mm · ${esc(items.power_w??'—')}W · ${esc(items.cct||'—')} · ${esc(items.beam_angle||'—')} · ${esc(items.anti_glare||'')} · 数量 ${esc(items.qty??'—')} · 币种 ${esc(req.currency||'—')}</div>
  </div>`:`<div class="or-card mut">请选择包含「Product Matching 选型」的任务，或先在「任务与节点流」发起阶段 3 工作流。</div>`;

  const addBox=SRC.addOpen?`<div class="or-card"><div class="or-card-hd"><span>手动补充候选产品</span><span class="sp"></span><button class="sm" data-src="toggleAdd">关闭</button></div>
    <div class="src-edit">
      <input data-sadd="supplier_name" value="${esc(SRC.addDraft.supplier_name)}" placeholder="供应商名称">
      <input data-sadd="supplier_model" value="${esc(SRC.addDraft.supplier_model)}" placeholder="型号（必填）">
      <input data-sadd="product_name" value="${esc(SRC.addDraft.product_name)}" placeholder="产品名称">
      <input data-sadd="cutout_mm" value="${esc(SRC.addDraft.cutout_mm)}" placeholder="开孔 mm">
      <input data-sadd="power_w" value="${esc(SRC.addDraft.power_w)}" placeholder="功率 W">
      <input data-sadd="purchase_price" value="${esc(SRC.addDraft.purchase_price)}" placeholder="采购价(CNY)">
      <input data-sadd="moq" value="${esc(SRC.addDraft.moq)}" placeholder="MOQ">
      <button class="pri sm" data-src="saveAdd">保存并选中</button>
    </div></div>`:'';

  const cardsHtml=cards.length?`<div class="or-card"><div class="or-card-hd"><span>第 8 阶段结构化产品数据卡（已交接至报价上下文 · ${cards.length} 款）</span><span class="sp"></span>${tk.id?`<button class="pri sm" data-or="openQuote:${tk.id}">💰 进入报价与校验</button>`:''}</div>
    ${cards.map(cd=>`<div style="padding:7px 9px;border:1px solid var(--line);border-radius:8px;margin-bottom:6px;font-size:12px">
      <b>${esc(cd.temp_product_id)}</b> · ${esc(cd.supplier_name)} ${esc(cd.supplier_model)} · ${cd.purchase_price??'待核价'} ${esc(cd.price_currency)} · ${esc(cd.source_title)} (${esc(cd.source_location)})
      <span class="or-st ${cd.quotation_ready?'st-done':'st-waiting_approval'}">${cd.quotation_ready?'可入报价':'需核价'}</span>
      ${(cd.warnings||[]).length?`<div class="mut" style="font-size:11px;margin-top:3px">提示：${esc(cd.warnings.join('；'))}</div>`:''}
    </div>`).join('')}</div>`:'';

  const zoom=SRC.zoomPath?`<div class="src-zoom" data-src="closeZoom"><img data-src-img="${esc(SRC.zoomPath)}" alt="高清预览"></div>`:'';
  return `<div class="or-right" style="flex:1">${reqBar}${addBox}${SRC.compare?renderCompare(cands):''}
    <div class="src-grid">${cands.length?cands.map(renderCard).join(''):'<div class="or-card mut">该任务尚未产生智能选型候选（请先运行至 Product Matching 节点）</div>'}</div>
    ${cardsHtml}${zoom}</div>`;
}

function onInput(t){
  if(t.id==='srcTaskSel'){loadTask(+t.value);return;}
  if(t.dataset&&t.dataset.sed&&SRC.editDraft){SRC.editDraft[t.dataset.sed]=t.value;}
  if(t.dataset&&t.dataset.sadd){SRC.addDraft[t.dataset.sadd]=t.value;}
}

async function onClick(v,el,rerender){
  if(rerender)SRC.rerender=rerender;
  if(v==='reload')return loadTask(SRC.taskId);
  if(v==='toggleCompare'){SRC.compare=!SRC.compare;return SRC.rerender&&SRC.rerender();}
  if(v==='toggleAdd'){SRC.addOpen=!SRC.addOpen;return SRC.rerender&&SRC.rerender();}
  if(v==='closeZoom'){SRC.zoomPath='';return SRC.rerender&&SRC.rerender();}
  if(v.startsWith('zoom:')){SRC.zoomPath=v.slice(5);return SRC.rerender&&SRC.rerender();}
  if(v.startsWith('edit:')){
    const id=+v.slice(5),c=(SRC.data&&SRC.data.candidates||[]).find(x=>x.id===id);if(!c)return;
    const s=c.specs_json||{};
    SRC.editId=id;SRC.editDraft={supplier_model:c.supplier_model||'',cutout_mm:s.cutout_mm??'',power_w:s.power_w??'',purchase_price:c.purchase_price??'',tax_note:c.tax_note||'',moq:c.moq??''};
    return SRC.rerender&&SRC.rerender();
  }
  if(v==='cancelEdit'){SRC.editId=null;SRC.editDraft=null;return SRC.rerender&&SRC.rerender();}

  try{
    if(v.startsWith('toggleSel:')){
      const id=+v.slice(10);await api(`/sourcing/candidates/${id}`,{method:'PATCH',json:{selected:Boolean(el&&el.checked)}});
      await loadTask(SRC.taskId);
    }else if(v.startsWith('saveEdit:')){
      const id=+v.slice(9),c=(SRC.data&&SRC.data.candidates||[]).find(x=>x.id===id)||{},d=SRC.editDraft||{};
      const sp={...(c.specs_json||{}),cutout_mm:d.cutout_mm===''?null:+d.cutout_mm,power_w:d.power_w===''?null:+d.power_w};
      await api(`/sourcing/candidates/${id}`,{method:'PATCH',json:{supplier_model:d.supplier_model,specs_json:sp,purchase_price:d.purchase_price===''?null:+d.purchase_price,tax_note:d.tax_note,moq:d.moq===''?null:+d.moq}});
      SRC.editId=null;SRC.editDraft=null;toast('候选参数已更新并重算评分');await loadTask(SRC.taskId);
    }else if(v==='saveAdd'){
      const d=SRC.addDraft;if(!d.supplier_model.trim())throw new Error('请填写型号');
      await api(`/sourcing/tasks/${SRC.taskId}/candidates`,{method:'POST',json:{supplier_name:d.supplier_name||'人工补充供应商',supplier_model:d.supplier_model,product_name:d.product_name,specs_json:{cutout_mm:d.cutout_mm===''?null:+d.cutout_mm,power_w:d.power_w===''?null:+d.power_w},purchase_price:d.purchase_price===''?null:+d.purchase_price,tax_note:d.tax_note,moq:d.moq===''?null:+d.moq}});
      SRC.addOpen=false;toast('已补充候选并自动勾选');await loadTask(SRC.taskId);
    }else if(v.startsWith('del:')){
      await api(`/sourcing/candidates/${+v.slice(4)}`,{method:'DELETE'});toast('已移除候选');await loadTask(SRC.taskId);
    }else if(v==='confirm'){
      await api(`/sourcing/tasks/${SRC.taskId}/confirm-selection`,{method:'POST',json:{}});
      toast('已确认选型，正在生成结构化产品数据卡');
      setTimeout(()=>{loadTask(SRC.taskId);if(SRC.onTaskChange)SRC.onTaskChange();},1200);
    }
  }catch(e){toast(e.message);}
}

W.__orchSourcing={render,loadTask,onClick,onInput,hydrateThumbs,getTaskId:()=>SRC.taskId};
})(window);
