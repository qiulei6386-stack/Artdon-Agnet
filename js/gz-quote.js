/* Soulighting AI Workflow Center · js/gz-quote.js — 广州 ERP 真实报价 Agent（BOM + 易飞物料 + 官方汇率/阶梯/毛利试算 + PDF） */
'use strict';
(function(){
const SAPI=window.__slApi;if(!SAPI)return;
const {B,api}=SAPI;
const sm=(t,a,v,p)=>`<button class="sm${p?' pri':''}" data-act="${a}"${v!=null?` data-v="${v}"`:''}>${t}</button>`;
const GZQ=window.GZ_QUOTE={
  status:null,quotes:[],res:null,customer:'',qty:100,currency:'USD',level:'P3',mode:'level',margin:35,
  model:'',ledCode:'',drvCode:'',exclDrv:false,showBom:false,busy:false,at:0,
  bomSearch:[],ledSearch:[],drvSearch:[]
};

function syncQuoteNodes(){
  const sc=S&&S.scenes&&S.scenes.quote;if(!sc||!sc.flows||!sc.flows[0]||!B.tok||!GZQ.status||!GZQ.status.bom_count)return;
  const f=sc.flows[0],N=f.nodes,r=GZQ.res,last=GZQ.quotes&&GZQ.quotes[0];
  if(GZQ.busy){Object.assign(N.cmd,{status:'running',label:'解析广州 BOM 中',progress:.6});return;}
  if(r&&r.bom&&r.calc){
    Object.assign(N.cmd,{status:'done',label:r.bom.model,progress:1});
    Object.assign(N.cfg,{status:'done',label:(r.led?'芯片已配':'待选芯片')+(GZQ.exclDrv?'·空壳':r.driver?'·电源已配':''),progress:1});
    Object.assign(N.cost,{status:'done',label:`成本 ¥${r.calc.unit_cost_cny}`,progress:1});
    Object.assign(N.quo,{status:'review',label:`${r.calc.currency} ${r.calc.net_unit_price}`,progress:1});
    Object.assign(N.appr,{status:last&&last.status==='approved'?'done':'review',label:last&&last.status==='approved'?'已批准':'待保存/审批',progress:1});
  }else if(N.cmd){
    Object.assign(N.cmd,{status:'review',label:`已同步 ${GZQ.status.bom_count} BOM`,progress:1});
  }
}

async function loadMeta(force){
  if(!B.tok||(!force&&Date.now()-GZQ.at<6000))return;GZQ.at=Date.now();
  try{
    [GZQ.status,GZQ.quotes]=await Promise.all([api('/gz-quotes/status'),api('/gz-quotes')]);
    syncQuoteNodes();renderDockReal();
  }catch(_){}
}
setTimeout(()=>loadMeta(true),1200);

function statusBanner(){
  const st=GZQ.status;
  if(!st||!st.bom_count)return '<div class="note">广州 ERP 报价库正在同步或尚未连接，请稍后刷新。</div>';
  return `<div class="gzq-bar"><span>🟢 <b>广州 ERP 真实报价引擎已连接</b> · ${st.bom_count} 款 BOM · ${st.priced_components}/${st.component_count} 易飞物料（1 USD = ¥${st.usd_rate} · 1 EUR = ¥${st.eur_rate}）</span>
    ${sm('试算：52.08516 + CREE 1820','gzqSampleCmd',null,1)}</div>`;
}

async function recalc(){
  if(!GZQ.model)return;
  GZQ.busy=true;syncQuoteNodes();renderDockReal();
  try{
    const calc=await api('/gz-quotes/calculate',{method:'POST',json:{
      model:GZQ.model,led_code:GZQ.ledCode,driver_code:GZQ.drvCode,exclude_driver:GZQ.exclDrv,
      qty:+GZQ.qty||100,currency:GZQ.currency,customer_level:GZQ.level,pricing_mode:GZQ.mode,margin_pct:+GZQ.margin||35
    }});
    if(GZQ.res)GZQ.res.calc=calc;
  }catch(e){toast(e.message);}finally{GZQ.busy=false;syncQuoteNodes();renderDockReal();}
}

function selOpts(list,curCode,labelFn){
  return list.map(x=>`<option value="${esc(x.item_code||x.model)}"${(x.item_code||x.model)===curCode?' selected':''}>${esc(labelFn(x))}</option>`).join('');
}

function calcCardHtml(){
  const r=GZQ.res;if(!r)return '';
  const b=r.bom,c=r.calc;
  if(!b)return `<div class="warnbox">未在广州 676 款 BOM 库中精确找到该型号，请在下方输入型号关键字搜索（如 <code>52.08516</code> / <code>57.09518</code>）：
    <div class="frow" style="margin-top:6px"><input id="gzqBomQ" placeholder="搜型号或名称"><button class="sm pri" data-act="gzqSearchBom">查型号</button></div>
    ${GZQ.bomSearch.length?`<div class="gzq-chips">${GZQ.bomSearch.map(x=>`<button class="sm" data-act="gzqPickBom" data-v="${esc(x.model)}">${esc(x.model)} · ${esc(x.name)} (¥${x.base_cost_cny})</button>`).join('')}</div>`:''}</div>`;
  const leds=GZQ.ledSearch.length?GZQ.ledSearch:(r.led_candidates||[]);
  const drvs=GZQ.drvSearch.length?GZQ.drvSearch:(r.driver_candidates||[]);
  const curLed=leds.find(x=>x.item_code===GZQ.ledCode)||r.led;
  const curDrv=drvs.find(x=>x.item_code===GZQ.drvCode)||r.driver;
  const bomTbl=GZQ.showBom&&b.rows?`<table class="t" style="margin-top:6px"><tr><th>BOM子件</th><th>规格</th><th class="r">小计CNY</th></tr>${b.rows.map(x=>`<tr><td>${esc(x.name)}</td><td><small>${esc(x.spec||x.code||'')}</small></td><td class="n">¥${(+x.subtotal||0).toFixed(2)}</td></tr>`).join('')}</table>`:'';
  const tiers=c&&c.tier_table?`<table class="t" style="margin-top:6px"><tr><th>数量档</th><th>折扣</th><th>折后单价</th><th>总价</th><th>毛利率</th></tr>${c.tier_table.map(t=>`<tr${t.qty===c.qty?' style="font-weight:700;background:rgba(56,189,248,.12)"':''}><td>≥${t.qty}</td><td>${t.discount_pct}%</td><td>${esc(c.currency)} ${t.net_unit_price.toFixed(2)}</td><td>${esc(c.currency)} ${t.net_total.toFixed(2)}</td><td>${t.gross_margin_pct}%</td></tr>`).join('')}</table>`:'';
  return `<div class="gzq-box">
    <div class="gzq-hd"><div><b data-notr>${esc(b.model)}</b> · <span data-notr>${esc(b.name)}</span><small class="mut">${esc(b.dimensions||'')} ${b.cutout?'开孔 '+esc(b.cutout):''} · 基准 BOM ¥${b.base_cost_cny}（${(b.rows||[]).length} 项）</small></div>
      <div class="frow">${sm(GZQ.showBom?'收起 BOM':'查看 BOM 明细','gzqToggleBom')}${sm('换型号','gzqToggleSearchBom')}</div></div>
    ${GZQ.bomSearch.length?`<div class="frow" style="margin:6px 0"><input id="gzqBomQ" placeholder="搜广州 BOM 型号如 52.08516"><button class="sm" data-act="gzqSearchBom">搜索</button></div><div class="gzq-chips">${GZQ.bomSearch.map(x=>`<button class="sm" data-act="gzqPickBom" data-v="${esc(x.model)}">${esc(x.model)} · ¥${x.base_cost_cny}</button>`).join('')}</div>`:''}
    ${bomTbl}
    ${(r.assumptions||[]).length?`<div class="note" style="margin:6px 0">🤖 <b>智能补全说明：</b>${r.assumptions.map(esc).join('；')}</div>`:''}
    <div class="gzq-grid">
      <div class="gzq-item"><label>光源芯片（易飞 A5-1）</label>
        <select data-gzq="led">${leds.length?selOpts(leds,GZQ.ledCode,x=>`${x.item_code} | ${x.item_name} (¥${x.unit_cost_cny??'—'})`):'<option value="">未选芯片</option>'}</select>
        <div class="frow" style="margin-top:4px"><input id="gzqLedQ" placeholder="搜芯片如 CREE 1820 4000K" style="padding:2px 6px;font-size:12px"><button class="sm" data-act="gzqSearchLed">搜芯片</button></div>
        ${curLed?`<small class="mut" data-notr>${esc(curLed.spec||'')}</small>`:''}</div>
      <div class="gzq-item"><label>驱动电源（易飞 A5-2） <label style="display:inline-flex;gap:4px;margin-left:8px;font-weight:400"><input type="checkbox"${GZQ.exclDrv?' checked':''} data-gzq="exclDrv" style="width:auto"> 空壳不含驱动</label></label>
        <select data-gzq="drv"${GZQ.exclDrv?' disabled':''}>${drvs.length?selOpts(drvs,GZQ.drvCode,x=>`${x.item_code} | ${x.item_name} (¥${x.unit_cost_cny??'—'})`):'<option value="">无匹配驱动</option>'}</select>
        <div class="frow" style="margin-top:4px"><input id="gzqDrvQ" placeholder="搜驱动如 锐高 / 伊戈尔 / DALI" style="padding:2px 6px;font-size:12px"><button class="sm" data-act="gzqSearchDrv">搜驱动</button></div>
        ${curDrv&&!GZQ.exclDrv?`<small class="mut" data-notr>${esc(curDrv.spec||'')}</small>`:''}</div>
    </div>
    <div class="gzq-params">
      <label class="fl">客户<input data-gzq="customer" value="${esc(GZQ.customer)}" placeholder="客户名称"></label>
      <label class="fl">数量(PCS)<input data-gzq="qty" type="number" min="1" value="${GZQ.qty}"></label>
      <label class="fl">币种<select data-gzq="currency"><option value="USD"${GZQ.currency==='USD'?' selected':''}>USD</option><option value="EUR"${GZQ.currency==='EUR'?' selected':''}>EUR</option><option value="CNY"${GZQ.currency==='CNY'?' selected':''}>CNY</option></select></label>
      <label class="fl">客户等级<select data-gzq="level"><option value="P0"${GZQ.level==='P0'?' selected':''}>P0 (1.5×)</option><option value="P1"${GZQ.level==='P1'?' selected':''}>P1 (1.6×)</option><option value="P2"${GZQ.level==='P2'?' selected':''}>P2 (1.7×)</option><option value="P3"${GZQ.level==='P3'?' selected':''}>P3 (1.8×)</option><option value="P4"${GZQ.level==='P4'?' selected':''}>P4 (2.0×)</option></select></label>
      <label class="fl">计价方式<select data-gzq="mode"><option value="level"${GZQ.mode==='level'?' selected':''}>等级倍率+阶梯</option><option value="margin"${GZQ.mode==='margin'?' selected':''}>按目标毛利率</option></select></label>
      ${GZQ.mode==='margin'?`<label class="fl">目标毛利%<input data-gzq="margin" type="number" min="10" max="80" value="${GZQ.margin}"></label>`:''}
    </div>
    ${c?`<div class="gzq-res">
      <div><small>单件总成本</small><b>¥${c.unit_cost_cny.toFixed(2)}</b><small>${esc(c.currency)} ${c.unit_cost.toFixed(2)} (汇率 ${c.rate_cny})</small></div>
      <div><small>牌价 (${c.multiplier}×)</small><b>${esc(c.currency)} ${c.list_unit_price.toFixed(2)}</b><small>数量折扣 -${c.discount_pct}%</small></div>
      <div class="hi"><small>折后单价 / 合计</small><b>${esc(c.currency)} ${c.net_unit_price.toFixed(2)}</b><small>总计 ${esc(c.currency)} ${c.net_total.toLocaleString()}</small></div>
      <div><small>折后毛利率</small><b style="color:${c.gross_margin_pct<c.min_margin_pct?'#f87171':'#34d399'}">${c.gross_margin_pct}%</b><small>警戒线 ${c.min_margin_pct}%</small></div>
    </div>
    ${(c.warnings||[]).length?`<div class="warnbox" style="margin:6px 0">${c.warnings.map(esc).join('<br>')}</div>`:''}
    ${tiers}
    <div class="frow" style="margin-top:8px">${btn('💾 保存正式报价单并生成 PDF','gzqSave',null,1)}${sm('清空重算','gzqClear')}</div>`:''}
  </div>`;
}

function historyHtml(){
  if(!GZQ.quotes||!GZQ.quotes.length)return '<div class="note">暂无已保存的广州真实报价单</div>';
  return `<table class="t"><tr><th>单号</th><th>客户/型号</th><th>单价 / 总价</th><th>毛利</th><th>状态/PDF</th></tr>${GZQ.quotes.slice(0,8).map(q=>`<tr>
    <td><b>${esc(q.qid)}</b></td><td>${esc(q.customer)}<br><small>${esc(q.model)} × ${q.qty}</small></td>
    <td>${esc(q.currency)} ${(+q.net_unit_price||0).toFixed(2)}<br><small>合计 ${(+q.net_total||0).toFixed(2)}</small></td>
    <td>${q.gross_margin_pct}%</td>
    <td style="white-space:nowrap">${q.status==='approved'?tag('f','已批'):`<button class="sm" data-act="gzqApprove" data-v="${q.id}">审批</button>`} <button class="sm pri" data-act="gzqPdf" data-v="${q.id}">PDF</button></td>
  </tr>`).join('')}</table>`;
}

function renderDockReal(){
  const dk=$('#dkBody');if(!dk)return;
  let host=$('#dkGzReal');
  if(!host){host=document.createElement('div');host.id='dkGzReal';dk.appendChild(host);}
  if(!B.tok||!GZQ.status||!GZQ.status.bom_count){host.innerHTML='';return;}
  setHTML(host,statusBanner()+(GZQ.res?calcCardHtml():`<div class="ps"><h4>最近保存的广州真实报价单（${GZQ.quotes.length}）</h4>${historyHtml()}</div>`));
}

SAPI.gzQuotePanel=function(id){
  if(!B.tok)return null;
  loadMeta();
  const body=statusBanner()+(GZQ.res?calcCardHtml():'<div class="note">输入一句话即可按广州 ERP 真实 BOM + 易飞物料成本算价：例如「52.08516 这个产品，加上 CREE 1820 芯片 做一份报价」</div>')
    +`<div class="frow" style="margin:6px 0"><input id="gzqPanelCmd" value="${esc(($('#cmd')&&$('#cmd').value)||'')}" placeholder="输入产品型号 + 芯片/驱动/数量要求"><button class="sm pri" data-act="gzqPanelRun">立即报价</button></div>`;
  const hist=`<div class="ps"><h4>已保存广州 ERP 报价单（${GZQ.quotes.length}）</h4>${historyHtml()}</div>`;
  return [['gzq-main',body],['gzq-hist',hist]];
};

const origPanel=SAPI.panel;
SAPI.panel=function(id,c,w){
  if(B.tok&&GZQ.status&&GZQ.status.bom_count&&['cmd','cfg','cost','quo','appr'].includes(id)&&S.scene==='quote')return SAPI.gzQuotePanel(id);
  return origPanel?origPanel(id,c,w):null;
};

async function runParse(text){
  const cmd=(text||'').trim();if(!cmd)return toast('请先输入报价要求');
  GZQ.busy=true;GZQ.bomSearch=[];GZQ.ledSearch=[];GZQ.drvSearch=[];syncQuoteNodes();renderDockReal();
  try{
    const res=await api('/gz-quotes/parse',{method:'POST',json:{command:cmd}});
    GZQ.res=res;
    const fLead=S.scenes.lead&&S.scenes.lead.flows[S.scenes.lead.fi]&&S.scenes.lead.flows[S.scenes.lead.fi].realLead;
    GZQ.customer=res.parsed.customer||(fLead&&fLead.id?fLead.name:'')||GZQ.customer||'';
    GZQ.qty=res.parsed.qty||100;GZQ.currency=res.parsed.currency||'USD';GZQ.level=res.parsed.level||'P3';
    GZQ.exclDrv=!!res.parsed.exclude_driver;GZQ.model=(res.bom&&res.bom.model)||'';
    GZQ.ledCode=(res.led&&res.led.item_code)||'';GZQ.drvCode=(res.driver&&res.driver.item_code)||'';
    if(S.scenes.quote&&S.scenes.quote.flows[0])S.scenes.quote.flows[0].data.submitted=false;
    if(S.scene!=='quote'){S.scene='quote';S.sel=null;build();}
    S.dockOpen=true;toast(res.bom?`已按广州 ERP 真实 BOM ${res.bom.model} 算出报价`:'未匹配到精确型号，请搜索选择广州 BOM');
  }catch(e){toast(e.message);}finally{GZQ.busy=false;syncQuoteNodes();renderDockReal();}
}

const origSendCmd=A.sendCmd;
A.sendCmd=function(){
  if(B.tok&&GZQ.status&&GZQ.status.bom_count){return runParse($('#cmd').value);}
  return origSendCmd();
};

document.addEventListener('change',e=>{
  const k=e.target.dataset&&e.target.dataset.gzq;if(!k)return;
  const v=e.target.type==='checkbox'?e.target.checked:e.target.value;
  if(k==='led'){GZQ.ledCode=v;recalc();}
  else if(k==='drv'){GZQ.drvCode=v;recalc();}
  else if(k==='exclDrv'){GZQ.exclDrv=!!v;recalc();}
  else if(k==='customer'){GZQ.customer=v;}
  else if(k==='qty'){GZQ.qty=+v||100;recalc();}
  else if(k==='currency'){GZQ.currency=v;recalc();}
  else if(k==='level'){GZQ.level=v;recalc();}
  else if(k==='mode'){GZQ.mode=v;recalc();}
  else if(k==='margin'){GZQ.margin=+v||35;recalc();}
});

Object.assign(A,{
  gzqSampleCmd(){const txt='52.08516这个产品，加上CREE 1820芯片 做一份报价';if($('#cmd'))$('#cmd').value=txt;runParse(txt);},
  gzqPanelRun(){runParse(($('#gzqPanelCmd')||{}).value||'');},
  gzqToggleBom(){GZQ.showBom=!GZQ.showBom;renderDockReal();},
  async gzqToggleSearchBom(){const r=await api('/gz-quotes/search?kind=bom&q='+encodeURIComponent(GZQ.model||'52'));GZQ.bomSearch=r.items||[];renderDockReal();},
  async gzqSearchBom(){const r=await api('/gz-quotes/search?kind=bom&q='+encodeURIComponent(($('#gzqBomQ')||{}).value||''));GZQ.bomSearch=r.items||[];renderDockReal();},
  async gzqPickBom(m){GZQ.model=m;GZQ.bomSearch=[];const r=await api('/gz-quotes/parse',{method:'POST',json:{command:m}});if(GZQ.res){GZQ.res.bom=r.bom;}await recalc();},
  async gzqSearchLed(){const r=await api('/gz-quotes/search?kind=led&q='+encodeURIComponent(($('#gzqLedQ')||{}).value||''));GZQ.ledSearch=r.items||[];if(GZQ.ledSearch[0])GZQ.ledCode=GZQ.ledSearch[0].item_code;await recalc();},
  async gzqSearchDrv(){const r=await api('/gz-quotes/search?kind=driver&q='+encodeURIComponent(($('#gzqDrvQ')||{}).value||''));GZQ.drvSearch=r.items||[];if(GZQ.drvSearch[0]){GZQ.drvCode=GZQ.drvSearch[0].item_code;GZQ.exclDrv=false;}await recalc();},
  gzqClear(){GZQ.res=null;syncQuoteNodes();renderDockReal();},
  async gzqSave(){
    if(!GZQ.model)return;
    try{
      const r=await api('/gz-quotes',{method:'POST',json:{
        customer:GZQ.customer||'待定客户',model:GZQ.model,led_code:GZQ.ledCode,driver_code:GZQ.drvCode,
        exclude_driver:GZQ.exclDrv,qty:+GZQ.qty||100,currency:GZQ.currency,customer_level:GZQ.level,
        pricing_mode:GZQ.mode,margin_pct:+GZQ.margin||35,source_command:($('#cmd')&&$('#cmd').value)||''
      }});
      await loadMeta(true);toast('已保存正式报价单：'+r.qid);
    }catch(e){toast(e.message);}
  },
  async gzqApprove(id){try{await api(`/gz-quotes/${id}/approve`,{method:'POST'});await loadMeta(true);toast('报价单已审批');}catch(e){toast(e.message);}},
  async gzqPdf(id){
    try{const r=await fetch(`${SAPI.API}/gz-quotes/${id}/pdf`,{headers:{Authorization:'Bearer '+B.tok}});
      if(!r.ok)throw new Error('PDF 打开失败');const url=URL.createObjectURL(await r.blob());window.open(url,'_blank');}
    catch(e){toast(e.message);}
  }
});
})();