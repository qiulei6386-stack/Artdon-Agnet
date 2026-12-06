/* Soulighting AI Workflow Center · js/gz-quote.js — AI 模型智能拆解 + 广州 ERP BOM/易飞核价 + 官方格式推送 */
'use strict';
(function(){
const SAPI=window.__slApi;if(!SAPI)return;
const {B,api}=SAPI;
const sm=(t,a,v,p)=>`<button class="sm${p?' pri':''}" data-act="${a}"${v!=null?` data-v="${v}"`:''}>${t}</button>`;
const COLORS=['Matt Black','White','Sand Black','Silver','Champagne','Dark Grey'];
const GZQ=window.GZ_QUOTE={
  status:null,quotes:[],res:null,customer:'',gzCustUuid:'',gzCustCode:'',leadId:null,
  headerId:1,termsId:3,bankId:3,finish:'Matt Black',custCode:'',notes:'',
  qty:100,currency:'USD',level:'P3',mode:'level',margin:35,model:'',ledCode:'',drvCode:'',connCode:'',exclDrv:false,
  showBom:false,busy:false,at:0,extDraft:null,bomSearch:[],ledSearch:[],drvSearch:[],connSearch:[],custSearch:[]
};

function syncQuoteNodes(){
  const sc=S&&S.scenes&&S.scenes.quote;if(!sc||!sc.flows||!sc.flows[0]||!B.tok||!GZQ.status||!GZQ.status.bom_count)return;
  const f=sc.flows[0],N=f.nodes,r=GZQ.res,last=GZQ.quotes&&GZQ.quotes[0];
  if(GZQ.busy){Object.assign(N.cmd,{status:'running',label:'AI 拆解产品与 BOM 中',progress:.6});return;}
  if(r&&r.bom&&r.calc){
    Object.assign(N.cmd,{status:'done',label:r.bom.model,progress:1});
    Object.assign(N.cfg,{status:'done',label:(r.led?'芯片已配':'待选芯片')+(GZQ.exclDrv?'·空壳':r.driver?'·电源':'')+(GZQ.connCode?'·接头':''),progress:1});
    Object.assign(N.cost,{status:'done',label:`成本 ¥${r.calc.unit_cost_cny}`,progress:1});
    Object.assign(N.quo,{status:'review',label:`${r.calc.currency} ${r.calc.net_unit_price}`,progress:1});
    const stLbl=last&&last.gz_status==='approved'?'✅广州已批':last&&last.gz_status==='review'?'🔍广州审中':last&&last.gz_quote_number?last.gz_quote_number:'待推广州';
    Object.assign(N.appr,{status:last&&last.gz_status==='approved'?'done':'review',label:stLbl,progress:1});
  }else if(N.cmd){
    Object.assign(N.cmd,{status:'review',label:`已同步 ${GZQ.status.bom_count} BOM`,progress:1});
  }
}

async function loadMeta(force){
  if(!B.tok||(!force&&Date.now()-GZQ.at<5000))return;GZQ.at=Date.now();
  try{
    [GZQ.status,GZQ.quotes]=await Promise.all([api('/gz-quotes/status'),api('/gz-quotes')]);
    const dp=(GZQ.status&&GZQ.status.doc_profiles)||{};
    if(dp.headers&&dp.headers[0]&&!dp.headers.some(x=>x.id===GZQ.headerId))GZQ.headerId=dp.headers[0].id;
    if(dp.terms&&dp.terms[0]&&!dp.terms.some(x=>x.id===GZQ.termsId))GZQ.termsId=dp.terms[0].id;
    if(dp.banks&&dp.banks[0]&&!dp.banks.some(x=>x.id===GZQ.bankId))GZQ.bankId=dp.banks[0].id;
    if($('#cmd'))$('#cmd').placeholder='输入产品描述或型号，如：SPECTRUM 55大 四线轨道灯 配F90 V10A芯片 伊戈尔电源 15W 黑色';
    syncQuoteNodes();if(typeof renderDock==='function')renderDock();renderDockReal();
  }catch(_){}
}
setTimeout(()=>loadMeta(true),1200);
setInterval(()=>{if(B.tok&&GZQ.quotes&&GZQ.quotes.some(q=>['queued_draft','queued_submit'].includes(q.gz_sync_status)||['draft','review'].includes(q.gz_status)))loadMeta(true);},8000);

function statusBanner(){
  const st=GZQ.status;
  if(!st||!st.bom_count)return '<div class="note">广州 ERP 报价库正在同步或尚未连接，请稍后刷新。</div>';
  return `<div class="gzq-bar"><span>🟢 <b>AI 拆解 + 广州 ERP 实时核价</b> · ${st.bom_count} BOM · ${st.priced_components}/${st.component_count} 物料 · ${st.customer_count||0} 客户（USD=${st.usd_rate} / EUR=${st.eur_rate}）</span>
    ${sm('示例：SPECTRUM 55 四线轨道灯','gzqSampleAi',null,1)}</div>`;
}

async function recalc(){
  if(!GZQ.model)return;
  GZQ.busy=true;syncQuoteNodes();renderDockReal();
  try{
    const calc=await api('/gz-quotes/calculate',{method:'POST',json:{
      model:GZQ.model,led_code:GZQ.ledCode,driver_code:GZQ.drvCode,connector_code:GZQ.connCode,exclude_driver:GZQ.exclDrv,
      qty:+GZQ.qty||100,currency:GZQ.currency,customer_level:GZQ.level,pricing_mode:GZQ.mode,margin_pct:+GZQ.margin||35
    }});
    if(GZQ.res)GZQ.res.calc=calc;
  }catch(e){toast(e.message);}finally{GZQ.busy=false;syncQuoteNodes();renderDockReal();}
}

function selOpts(list,curVal,labelFn,valFn){
  return (list||[]).map(x=>{const v=valFn(x);return `<option value="${esc(v)}"${String(v)===String(curVal)?' selected':''}>${esc(labelFn(x))}</option>`;}).join('');
}

function calcCardHtml(){
  const r=GZQ.res;if(!r)return '';
  const b=r.bom,c=r.calc,dp=(GZQ.status&&GZQ.status.doc_profiles)||{};
  if(!b)return `<div class="warnbox">AI 未在广州 BOM 库中匹配到该产品，请在下方输入型号或系列关键字（如 <code>SPECTRUM</code> / <code>52.08516</code>）：
    <div class="frow" style="margin-top:6px"><input id="gzqBomQ" placeholder="搜型号、系列或尺寸"><button class="sm pri" data-act="gzqSearchBom">查型号</button></div>
    ${GZQ.bomSearch.length?`<div class="gzq-chips">${GZQ.bomSearch.map(x=>`<button class="sm" data-act="gzqPickBom" data-v="${esc(x.model)}">${esc(x.model)} · ${esc(x.name)} (¥${x.base_cost_cny})</button>`).join('')}</div>`:''}</div>`;
  const leds=GZQ.ledSearch.length?GZQ.ledSearch:(r.led_candidates||[]);
  const drvs=GZQ.drvSearch.length?GZQ.drvSearch:(r.driver_candidates||[]);
  const conns=GZQ.connSearch.length?GZQ.connSearch:(r.connector_candidates||[]);
  const curLed=leds.find(x=>x.item_code===GZQ.ledCode)||r.led;
  const curDrv=drvs.find(x=>x.item_code===GZQ.drvCode)||r.driver;
  const curConn=conns.find(x=>x.item_code===GZQ.connCode)||r.connector;
  const bomTbl=GZQ.showBom&&b.rows?`<table class="t" style="margin-top:6px"><tr><th>BOM子件</th><th>规格</th><th class="r">小计CNY</th></tr>${b.rows.map(x=>`<tr><td>${esc(x.name)}</td><td><small>${esc(x.spec||x.code||'')}</small></td><td class="n">¥${(+x.subtotal||0).toFixed(2)}</td></tr>`).join('')}</table>`:'';
  const tiers=c&&c.tier_table?`<table class="t" style="margin-top:6px"><tr><th>数量档</th><th>折扣</th><th>折后单价</th><th>总价</th><th>毛利率</th></tr>${c.tier_table.map(t=>`<tr${t.qty===c.qty?' style="font-weight:700;background:rgba(56,189,248,.12)"':''}><td>≥${t.qty}</td><td>${t.discount_pct}%</td><td>${esc(c.currency)} ${t.net_unit_price.toFixed(2)}</td><td>${esc(c.currency)} ${t.net_total.toFixed(2)}</td><td>${t.gross_margin_pct}%</td></tr>`).join('')}</table>`:'';
  const candPills=(r.bom_candidates&&r.bom_candidates.length>1)?`<div class="gzq-chips"><small class="mut" style="align-self:center">候选BOM切换：</small>${r.bom_candidates.slice(0,5).map(x=>`<button class="sm${x.model===b.model?' pri':''}" data-act="gzqPickBom" data-v="${esc(x.model)}" title="${esc(x.name)}">${esc(x.model)} · ${esc(x.dimensions||'¥'+x.base_cost_cny)} (¥${x.base_cost_cny})</button>`).join('')}</div>`:'';
  const showConn=conns.length||/TRACK|导轨|轨道/i.test(b.name||'');
  return `<div class="gzq-box">
    ${r.ai_analysis?`<div class="note" style="margin:0 0 6px">🧠 <b>AI 拆解结论（${esc(r.ai_analysis.parsed_by||r.parsed_by||'')}）：</b>${esc(r.ai_analysis.summary||'')}${r.ai_analysis.match_reason?' · '+esc(r.ai_analysis.match_reason):''}</div>`:''}
    <div class="gzq-hd"><div><b data-notr>${esc(b.model)}</b> · <span data-notr>${esc(b.name)}</span><small class="mut">${esc(b.dimensions||'')} ${b.cutout?'开孔 '+esc(b.cutout):''} · 基准 BOM ¥${b.base_cost_cny}（${(b.rows||[]).length} 项）</small></div>
      <div class="frow">${sm(GZQ.showBom?'收起 BOM':'BOM 明细','gzqToggleBom')}${sm('搜其他型号','gzqToggleSearchBom')}</div></div>
    ${candPills}
    ${GZQ.bomSearch.length?`<div class="frow" style="margin:6px 0"><input id="gzqBomQ" placeholder="搜广州 BOM 型号/系列"><button class="sm" data-act="gzqSearchBom">搜索</button></div><div class="gzq-chips">${GZQ.bomSearch.map(x=>`<button class="sm" data-act="gzqPickBom" data-v="${esc(x.model)}">${esc(x.model)} · ¥${x.base_cost_cny}</button>`).join('')}</div>`:''}
    ${bomTbl}
    ${(r.assumptions||[]).length?`<div class="note" style="margin:6px 0">🤖 <b>选配说明：</b>${r.assumptions.map(esc).join('；')}</div>`:''}
    <div class="gzq-grid">
      <div class="gzq-item"><label>光源芯片（易飞 A5-1）</label>
        <select data-gzq="led">${leds.length?selOpts(leds,GZQ.ledCode,x=>`${x.item_code} | ${x.item_name} (¥${x.unit_cost_cny??'—'})`,x=>x.item_code):'<option value="">未选芯片</option>'}</select>
        <div class="frow" style="margin-top:4px"><input id="gzqLedQ" placeholder="搜芯片如 F90 V10A / CREE 1820" style="padding:2px 6px;font-size:12px"><button class="sm" data-act="gzqSearchLed">搜芯片</button></div>
        ${curLed?`<small class="mut" data-notr>${esc(curLed.spec||'')}</small>`:''}</div>
      <div class="gzq-item"><label>驱动电源（易飞 A5-2） <label style="display:inline-flex;gap:4px;margin-left:8px;font-weight:400"><input type="checkbox"${GZQ.exclDrv?' checked':''} data-gzq="exclDrv" style="width:auto"> 空壳不含驱动</label></label>
        <select data-gzq="drv"${GZQ.exclDrv?' disabled':''}>${drvs.length?selOpts(drvs,GZQ.drvCode,x=>`${x.item_code} | ${x.item_name} (¥${x.unit_cost_cny??'—'})`,x=>x.item_code):'<option value="">无匹配驱动</option>'}</select>
        <div class="frow" style="margin-top:4px"><input id="gzqDrvQ" placeholder="搜驱动如 伊戈尔 15W / DALI" style="padding:2px 6px;font-size:12px"><button class="sm" data-act="gzqSearchDrv">搜驱动</button></div>
        ${curDrv&&!GZQ.exclDrv?`<small class="mut" data-notr>${esc(curDrv.spec||'')}</small>`:''}</div>
      ${showConn?`<div class="gzq-item" style="grid-column:1/-1"><label>轨道接头/配件（易飞 A6-4）</label>
        <select data-gzq="conn"><option value="">不单配接头</option>${selOpts(conns,GZQ.connCode,x=>`${x.item_code} | ${x.item_name} (¥${x.unit_cost_cny??'—'})`,x=>x.item_code)}</select>
        <div class="frow" style="margin-top:4px"><input id="gzqConnQ" placeholder="搜接头如 四线 / 三线 / 黑色" style="padding:2px 6px;font-size:12px"><button class="sm" data-act="gzqSearchConn">搜接头</button></div>
        ${curConn&&GZQ.connCode?`<small class="mut" data-notr>${esc(curConn.spec||'')}</small>`:''}</div>`:''}
    </div>
    <div class="gzq-params">
      <label class="fl" style="grid-column:span 2">广州客户（推送草稿需绑定）
        <div class="frow"><input id="gzqCustQ" data-gzq="customer" value="${esc(GZQ.customer)}" placeholder="输入客户代码或名称自动联想（如 EX004 / CHANGI）"><button class="sm" data-act="gzqSearchCust">搜广州客户</button></div>
        ${GZQ.gzCustUuid?`<small style="color:#16a34a">✅ 已绑广州客户：${esc((GZQ.gzCustCode?GZQ.gzCustCode+' · ':'')+GZQ.customer)}</small>`:'<small class="mut">输入客户编号或名称后自动联想，点选即可绑定；或直接输入客户号如 EX004</small>'}
        <div id="gzqCustList" class="gzq-chips">${GZQ.custSearch.map(x=>`<button class="sm${GZQ.gzCustUuid===x.public_id?' pri':''}" data-act="gzqPickCust" data-v="${esc(x.public_id)}">${esc((x.code?x.code+' · ':'')+x.name)}</button>`).join('')}</div>
      </label>
      <label class="fl">数量(PCS)<input data-gzq="qty" type="number" min="1" value="${GZQ.qty}"></label>
      <label class="fl">币种<select data-gzq="currency"><option value="USD"${GZQ.currency==='USD'?' selected':''}>USD</option><option value="EUR"${GZQ.currency==='EUR'?' selected':''}>EUR</option><option value="CNY"${GZQ.currency==='CNY'?' selected':''}>CNY</option></select></label>
      <label class="fl">客户等级<select data-gzq="level"><option value="P0"${GZQ.level==='P0'?' selected':''}>P0 (1.5×)</option><option value="P1"${GZQ.level==='P1'?' selected':''}>P1 (1.6×)</option><option value="P2"${GZQ.level==='P2'?' selected':''}>P2 (1.7×)</option><option value="P3"${GZQ.level==='P3'?' selected':''}>P3 (1.8×)</option><option value="P4"${GZQ.level==='P4'?' selected':''}>P4 (2.0×)</option></select></label>
      <label class="fl">计价方式<select data-gzq="mode"><option value="level"${GZQ.mode==='level'?' selected':''}>等级倍率+阶梯</option><option value="margin"${GZQ.mode==='margin'?' selected':''}>按目标毛利率</option></select></label>
      ${GZQ.mode==='margin'?`<label class="fl">目标毛利%<input data-gzq="margin" type="number" min="10" max="80" value="${GZQ.margin}"></label>`:''}
      <label class="fl">广州抬头<select data-gzq="headerId">${selOpts(dp.headers||[{id:1,name:'Artdon-Sukie'}],GZQ.headerId,x=>x.name,x=>x.id)}</select></label>
      <label class="fl">贸易/付款条款<select data-gzq="termsId">${selOpts(dp.terms||[{id:3,name:'30/70-EXWORK'}],GZQ.termsId,x=>x.name,x=>x.id)}</select></label>
      <label class="fl">收款银行<select data-gzq="bankId">${selOpts(dp.banks||[{id:3,name:'雅大国内外币-农行'}],GZQ.bankId,x=>x.name,x=>x.id)}</select></label>
      <label class="fl">表面颜色<select data-gzq="finish">${COLORS.map(v=>`<option value="${v}"${GZQ.finish===v?' selected':''}>${v}</option>`).join('')}</select></label>
      <label class="fl">客户料号<input data-gzq="custCode" value="${esc(GZQ.custCode)}" placeholder="选填"></label>
      <label class="fl">报价备注<input data-gzq="notes" value="${esc(GZQ.notes)}" placeholder="选填"></label>
    </div>
    ${c?`<div class="gzq-res">
      <div><small>单件总成本</small><b>¥${c.unit_cost_cny.toFixed(2)}</b><small>${esc(c.currency)} ${c.unit_cost.toFixed(2)} (汇率 ${c.rate_cny})</small></div>
      <div><small>牌价 (${c.multiplier}×)</small><b>${esc(c.currency)} ${c.list_unit_price.toFixed(2)}</b><small>数量折扣 -${c.discount_pct}%</small></div>
      <div class="hi"><small>折后单价 / 合计</small><b>${esc(c.currency)} ${c.net_unit_price.toFixed(2)}</b><small>总计 ${esc(c.currency)} ${c.net_total.toLocaleString()}</small></div>
      <div><small>折后毛利率</small><b style="color:${c.gross_margin_pct<c.min_margin_pct?'#f87171':'#34d399'}">${c.gross_margin_pct}%</b><small>警戒线 ${c.min_margin_pct}%</small></div>
    </div>
    ${(c.warnings||[]).length?`<div class="warnbox" style="margin:6px 0">${c.warnings.map(esc).join('<br>')}</div>`:''}
    ${tiers}
    <div class="frow" style="margin-top:8px">${btn('💾 确认并推广州草稿（可微调）','gzqSaveDraft',null,1)}${sm('📤 直接提交广州审批','gzqSaveSubmit')}${sm('清空重算','gzqClear')}</div>`:''}
  </div>`;
}

function gzBadge(q){
  if(['queued_draft','queued_submit'].includes(q.gz_sync_status))return '<span class="gzq-st wait">⏳推送中</span>';
  if(q.gz_sync_status==='failed')return `<span class="gzq-st err" title="${esc(q.gz_sync_error||'')}">⚠️失败</span>`;
  if(q.gz_status==='approved')return '<span class="gzq-st ok">✅广州已批</span>';
  if(q.gz_status==='review')return '<span class="gzq-st rev">🔍广州审中</span>';
  if(q.gz_status==='draft')return '<span class="gzq-st dr">📝广州草稿</span>';
  return '<span class="gzq-st">仅本地</span>';
}

function historyHtml(){
  const ext=GZQ.extDraft?`<div class="note" style="margin-bottom:6px"><b>✉️ 已准备外发 ${esc(GZQ.extDraft.gz_quote_number)}</b>（已通过广州审批）· <a href="${SAPI.API.replace(/\/api\/v1$/,'')}${GZQ.extDraft.pdf_url}" target="_blank">打开正式 PDF</a><br><small>主题：${esc(GZQ.extDraft.email_subject)}</small> <button class="sm" data-act="gzqCopyExt">复制邮件正文</button> <button class="sm" data-act="gzqCloseExt">关闭</button></div>`:'';
  if(!GZQ.quotes||!GZQ.quotes.length)return ext+'<div class="note">暂无已保存的广州格式报价单</div>';
  return ext+`<table class="t"><tr><th>单号（广州/工作流）</th><th>客户/型号</th><th>单价/合计</th><th>广州状态</th><th>操作</th></tr>${GZQ.quotes.slice(0,10).map(q=>{
    let act='';
    if(!q.gz_quote_id||q.gz_sync_status==='failed'||q.gz_sync_status==='local')act=sm('推广州草稿','gzqPush',q.id);
    else if(q.gz_status==='draft')act=sm('提交广州审','gzqSubmitGz',q.id);
    else if(q.gz_status==='approved')act=sm(q.external_sent_at?'再次外发':'✉️外发','gzqSendExt',q.id,1);
    return `<tr><td><b>${esc(q.gz_quote_number||q.qid)}</b>${q.gz_quote_number?`<br><small class="mut">${esc(q.qid)}</small>`:''}</td>
      <td>${esc(q.customer)}<br><small>${esc(q.model)} × ${q.qty}</small></td>
      <td>${esc(q.currency)} ${(+q.net_unit_price||0).toFixed(2)}<br><small>计 ${(+q.net_total||0).toFixed(2)} (${q.gross_margin_pct}%)</small></td>
      <td>${gzBadge(q)}${q.gz_sync_error&&q.gz_sync_status==='failed'?`<br><small style="color:#dc2626">${esc(q.gz_sync_error.slice(0,38))}</small>`:''}</td>
      <td style="white-space:nowrap">${act} ${sm('广州PDF','gzqPdf',q.id)}</td></tr>`;
  }).join('')}</table>`;
}

function renderDockReal(){
  const dk=$('#dkBody');if(!dk)return;
  let host=$('#dkGzReal');
  if(!host){host=document.createElement('div');host.id='dkGzReal';dk.appendChild(host);}
  if(!B.tok||!GZQ.status||!GZQ.status.bom_count){host.innerHTML='';return;}
  setHTML(host,statusBanner()+(GZQ.res?calcCardHtml():`<div class="ps"><h4>最近广州格式报价单（${GZQ.quotes.length}）</h4>${historyHtml()}</div>`));
}

SAPI.gzQuotePanel=function(){
  if(!B.tok)return null;loadMeta();
  const body=statusBanner()+(GZQ.res?calcCardHtml():'<div class="note">支持直接描述产品特征（系列/尺寸/轨道或筒灯/芯片/驱动/颜色），AI 自动拆解匹配广州 BOM 与易飞实价。</div>')
    +`<div class="frow" style="margin:6px 0"><input id="gzqPanelCmd" value="${esc(($('#cmd')&&$('#cmd').value)||'')}" placeholder="如：SPECTRUM 55大 四线轨道灯 配F90 V10A芯片 伊戈尔电源 15W 黑色"><button class="sm pri" data-act="gzqPanelRun">AI 报价</button></div>`;
  return [['gzq-main',body],['gzq-hist',`<div class="ps"><h4>已保存广州格式报价单（${GZQ.quotes.length}）</h4>${historyHtml()}</div>`]];
};

const origPanel=SAPI.panel;
SAPI.panel=function(id,c,w){
  if(B.tok&&GZQ.status&&GZQ.status.bom_count&&['cmd','cfg','cost','quo','appr'].includes(id)&&S.scene==='quote')return SAPI.gzQuotePanel(id);
  return origPanel?origPanel(id,c,w):null;
};

async function runParse(text){
  const cmd=(text||'').trim();if(!cmd)return toast('请先输入报价要求');
  GZQ.busy=true;GZQ.bomSearch=[];GZQ.ledSearch=[];GZQ.drvSearch=[];GZQ.connSearch=[];GZQ.custSearch=[];syncQuoteNodes();renderDockReal();
  try{
    const res=await api('/gz-quotes/parse',{method:'POST',json:{command:cmd}});
    GZQ.res=res;
    const fLead=S.scenes.lead&&S.scenes.lead.flows[S.scenes.lead.fi]&&S.scenes.lead.flows[S.scenes.lead.fi].realLead;
    GZQ.customer=res.parsed.customer||(fLead&&fLead.id?fLead.name:'')||GZQ.customer||'';
    GZQ.leadId=(fLead&&fLead.id)||null;GZQ.gzCustUuid=(fLead&&fLead.gz_customer_uuid)||'';GZQ.gzCustCode=(fLead&&fLead.gz_customer_code)||'';
    if(!GZQ.gzCustUuid&&GZQ.customer){try{const cs=await api('/gz-quotes/search?kind=customer&q='+encodeURIComponent(GZQ.customer));if(cs.items&&cs.items.length===1){GZQ.gzCustUuid=cs.items[0].public_id;GZQ.gzCustCode=cs.items[0].code;GZQ.customer=cs.items[0].name;}}catch(_){}}
    GZQ.qty=res.parsed.qty||100;GZQ.currency=res.parsed.currency||'USD';GZQ.level=res.parsed.level||'P3';
    if(res.parsed&&res.parsed.finish_color)GZQ.finish=res.parsed.finish_color;
    GZQ.exclDrv=!!res.parsed.exclude_driver;GZQ.model=(res.bom&&res.bom.model)||'';
    GZQ.ledCode=(res.led&&res.led.item_code)||'';GZQ.drvCode=(res.driver&&res.driver.item_code)||'';GZQ.connCode=(res.connector&&res.connector.item_code)||'';
    if(S.scenes.quote&&S.scenes.quote.flows[0])S.scenes.quote.flows[0].data.submitted=false;
    if(S.scene!=='quote'){S.scene='quote';S.sel=null;build();}
    S.dockOpen=true;if(typeof renderDock==='function')renderDock();
    toast(res.bom?`AI 已匹配广州 BOM ${res.bom.model} 并算出报价`:'未匹配到 BOM，请在下方搜关键字选择');
  }catch(e){toast(e.message);}finally{GZQ.busy=false;syncQuoteNodes();renderDockReal();}
}

const origSendCmd=A.sendCmd;
A.sendCmd=function(){if(B.tok&&GZQ.status&&GZQ.status.bom_count)return runParse($('#cmd').value);return origSendCmd();};

let _custT=0;
document.addEventListener('input',e=>{
  if(!e.target||e.target.id!=='gzqCustQ')return;
  GZQ.customer=e.target.value;GZQ.gzCustUuid='';GZQ.gzCustCode='';
  clearTimeout(_custT);const q=GZQ.customer.trim();
  if(!q){GZQ.custSearch=[];if($('#gzqCustList'))setHTML($('#gzqCustList'),'');return;}
  _custT=setTimeout(async()=>{try{const r=await api('/gz-quotes/search?kind=customer&q='+encodeURIComponent(q));GZQ.custSearch=r.items||[];const box=$('#gzqCustList');if(box)setHTML(box,GZQ.custSearch.map(x=>`<button class="sm" data-act="gzqPickCust" data-v="${esc(x.public_id)}">${esc((x.code?x.code+' · ':'')+x.name)}</button>`).join(''));}catch(_){}},280);
});

document.addEventListener('change',e=>{
  const k=e.target.dataset&&e.target.dataset.gzq;if(!k)return;
  const v=e.target.type==='checkbox'?e.target.checked:e.target.value;
  if(k==='led'){GZQ.ledCode=v;recalc();}
  else if(k==='drv'){GZQ.drvCode=v;recalc();}
  else if(k==='conn'){GZQ.connCode=v;recalc();}
  else if(k==='exclDrv'){GZQ.exclDrv=!!v;recalc();}
  else if(k==='customer'){GZQ.customer=v;GZQ.gzCustUuid='';GZQ.gzCustCode='';}
  else if(k==='qty'){GZQ.qty=+v||100;recalc();}
  else if(k==='currency'){GZQ.currency=v;recalc();}
  else if(k==='level'){GZQ.level=v;recalc();}
  else if(k==='mode'){GZQ.mode=v;recalc();}
  else if(k==='margin'){GZQ.margin=+v||35;recalc();}
  else if(k==='headerId')GZQ.headerId=+v||1;
  else if(k==='termsId')GZQ.termsId=+v||3;
  else if(k==='bankId')GZQ.bankId=+v||3;
  else if(k==='finish')GZQ.finish=v;
  else if(k==='custCode')GZQ.custCode=v;
  else if(k==='notes')GZQ.notes=v;
});

async function saveGz(submitReview){
  if(!GZQ.model)return;
  try{
    const r=await api('/gz-quotes',{method:'POST',json:{
      customer:GZQ.customer||'待定客户',gz_customer_uuid:GZQ.gzCustUuid,lead_id:GZQ.leadId,
      header_id:+GZQ.headerId||1,terms_id:+GZQ.termsId||3,bank_id:+GZQ.bankId||3,
      finish_color:GZQ.finish,customer_code:GZQ.custCode,notes:GZQ.notes,
      model:GZQ.model,led_code:GZQ.ledCode,driver_code:GZQ.drvCode,connector_code:GZQ.connCode,exclude_driver:GZQ.exclDrv,
      qty:+GZQ.qty||100,currency:GZQ.currency,customer_level:GZQ.level,pricing_mode:GZQ.mode,
      margin_pct:+GZQ.margin||35,source_command:($('#cmd')&&$('#cmd').value)||'',
      auto_push_gz:true,submit_gz_review:!!submitReview
    }});
    await loadMeta(true);toast(`已生成广州格式报价 ${r.qid}，正在同步广州 ERP`);
  }catch(e){toast(e.message);}
}

Object.assign(A,{
  gzqSampleAi(){const txt='SPECTRUM 55大 四线轨道灯 配F90 V10A芯片 伊戈尔电源 15W 黑色';if($('#cmd'))$('#cmd').value=txt;runParse(txt);},
  gzqSampleCmd(){const txt='52.08516这个产品，加上CREE 1820芯片 做一份报价';if($('#cmd'))$('#cmd').value=txt;runParse(txt);},
  gzqPanelRun(){runParse(($('#gzqPanelCmd')||{}).value||'');},
  gzqToggleBom(){GZQ.showBom=!GZQ.showBom;renderDockReal();},
  async gzqToggleSearchBom(){const r=await api('/gz-quotes/search?kind=bom&q='+encodeURIComponent(GZQ.model||'SPECTRUM'));GZQ.bomSearch=r.items||[];renderDockReal();},
  async gzqSearchBom(){const r=await api('/gz-quotes/search?kind=bom&q='+encodeURIComponent(($('#gzqBomQ')||{}).value||''));GZQ.bomSearch=r.items||[];renderDockReal();},
  async gzqPickBom(m){GZQ.model=m;GZQ.bomSearch=[];const r=await api('/gz-quotes/parse',{method:'POST',json:{command:m}});if(GZQ.res)GZQ.res.bom=r.bom;await recalc();},
  async gzqSearchLed(){const r=await api('/gz-quotes/search?kind=led&q='+encodeURIComponent(($('#gzqLedQ')||{}).value||''));GZQ.ledSearch=r.items||[];if(GZQ.ledSearch[0])GZQ.ledCode=GZQ.ledSearch[0].item_code;await recalc();},
  async gzqSearchDrv(){const r=await api('/gz-quotes/search?kind=driver&q='+encodeURIComponent(($('#gzqDrvQ')||{}).value||''));GZQ.drvSearch=r.items||[];if(GZQ.drvSearch[0]){GZQ.drvCode=GZQ.drvSearch[0].item_code;GZQ.exclDrv=false;}await recalc();},
  async gzqSearchConn(){const r=await api('/gz-quotes/search?kind=connector&q='+encodeURIComponent(($('#gzqConnQ')||{}).value||''));GZQ.connSearch=r.items||[];if(GZQ.connSearch[0])GZQ.connCode=GZQ.connSearch[0].item_code;await recalc();},
  async gzqSearchCust(){const r=await api('/gz-quotes/search?kind=customer&q='+encodeURIComponent(($('#gzqCustQ')||{}).value||GZQ.customer||''));GZQ.custSearch=r.items||[];renderDockReal();},
  gzqPickCust(uuid){const c=(GZQ.custSearch||[]).find(x=>x.public_id===uuid);if(!c)return;GZQ.gzCustUuid=c.public_id;GZQ.gzCustCode=c.code||'';GZQ.customer=c.name||c.name_en;GZQ.custSearch=[];renderDockReal();},
  gzqClear(){GZQ.res=null;syncQuoteNodes();renderDockReal();},
  gzqSaveDraft(){return saveGz(false);},
  gzqSaveSubmit(){return saveGz(true);},
  async gzqPush(id){try{await api(`/gz-quotes/${id}/push-gz`,{method:'POST'});await loadMeta(true);toast('已加入推往广州草稿队列');}catch(e){toast(e.message);}},
  async gzqSubmitGz(id){try{await api(`/gz-quotes/${id}/submit-gz`,{method:'POST'});await loadMeta(true);toast('已发起广州审批');}catch(e){toast(e.message);}},
  async gzqSendExt(id){try{GZQ.extDraft=await api(`/gz-quotes/${id}/send-external`,{method:'POST'});await loadMeta(true);toast('已解锁正式外发：'+GZQ.extDraft.gz_quote_number);}catch(e){toast(e.message);}},
  gzqCopyExt(){if(GZQ.extDraft&&navigator.clipboard){navigator.clipboard.writeText(GZQ.extDraft.email_subject+'\n\n'+GZQ.extDraft.email_body);toast('已复制外发邮件内容');}},
  gzqCloseExt(){GZQ.extDraft=null;renderDockReal();},
  async gzqPdf(id){try{const r=await fetch(`${SAPI.API}/gz-quotes/${id}/pdf`,{headers:{Authorization:'Bearer '+B.tok}});if(!r.ok)throw new Error('PDF 打开失败');window.open(URL.createObjectURL(await r.blob()),'_blank');}catch(e){toast(e.message);}}
});
})();
