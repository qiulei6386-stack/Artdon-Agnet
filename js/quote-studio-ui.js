/* Soulighting AI Workflow Center · js/quote-studio-ui.js — 广州同款三栏报价工作台视图与规格渲染 */
'use strict';
(function(){
const COLORS=['Matt Black','White','Sand Black','Silver','Champagne','Dark Grey'];
const GZ_SPEC_FIELDS=[
  ['power','功率 W'],['cct','色温 K'],['cri','显指 CRI'],
  ['beam','光束角 °'],['finish','表面 / 颜色'],['voltage','输入电压'],
  ['dimming','调光方式'],['ip','防护等级 IP'],['cutout','开孔 mm'],
];
const isImgUrl=u=>typeof u==='string'&&(u.startsWith('https://')||u.startsWith('/api/v1/'));
const opts=(list,cur,lbl,val)=>(list||[]).map(x=>{const v=val(x);return `<option value="${esc(v)}"${String(v)===String(cur)?' selected':''}>${esc(lbl(x))}</option>`;}).join('');
const gzStTag=q=>['queued_draft','queued_submit'].includes(q.gz_sync_status)?'<span class="gzq-st wait">⏳推送中</span>'
  :q.gz_sync_status==='failed'?`<span class="gzq-st err" title="${esc(q.gz_sync_error||'')}">⚠️失败</span>`
  :q.gz_status==='approved'?'<span class="gzq-st ok">✅广州已批</span>'
  :q.gz_status==='review'?'<span class="gzq-st rev">🔍广州审中</span>'
  :q.gz_status==='draft'?'<span class="gzq-st dr">📝广州草稿</span>':'<span class="gzq-st">仅本地</span>';

function liveSpecLines(GZQ){
  const r=GZQ.res||{},b=r.bom||{},c=r.calc||{},sp=GZQ.specs||{};
  if(c&&Array.isArray(c.spec_lines)&&c.spec_lines.length&&!GZQ._dirtyLocal)return c.spec_lines;
  const pick=c&&Array.isArray(c.components)?c.components:[],slList=(c&&Array.isArray(c.spec_lines))?c.spec_lines:[];
  const compTxt=(sl,pref)=>{const ex=slList.find(s=>s.startsWith(pref));if(ex)return ex;const it=pick.find(x=>x.slot===sl);return it?pref+(it.item_name||it.item_code):'';};
  const dim=String(GZQ.dimensions||b.dimensions||'').trim(),cut=String(sp.cutout||(b.cutout?`Ø${b.cutout} mm`:'')).trim();
  return [b.name||b.model||'',sp.power?`Power: ${sp.power}`:'',dim?`Size: ${dim}`:'',cut?`Cut out: ${cut}`:'',
    sp.beam?`Beam Angle: ${sp.beam}`:'',compTxt('optic','Optic: '),compTxt('led','LED: '),compTxt('connector','Adapter: '),compTxt('driver','LED Driver: '),
    sp.cct?`CCT: ${sp.cct}`:'',sp.cri?`CRI: ${sp.cri}`:'',sp.voltage?`Voltage: ${sp.voltage}`:'',
    sp.dimming?`Dimming: ${sp.dimming}`:'',sp.ip?`IP: ${sp.ip}`:'',GZQ.notes?`Notes: ${GZQ.notes}`:''
  ].filter(Boolean);
}

function renderStrip(GZQ){
  const dp=(GZQ.status&&GZQ.status.doc_profiles)||{},fx=GZQ.status||{usd_rate:6.5,eur_rate:7.8};
  const rate=GZQ.currency==='CNY'?1:(GZQ.currency==='EUR'?fx.eur_rate:fx.usd_rate);
  const cList=GZQ.custSearch.map(x=>`<button type="button" class="sm${GZQ.gzCustUuid===x.public_id?' pri':''}" data-qz="pickCust" data-v="${esc(x.public_id)}">${esc((x.code?x.code+' · ':'')+x.name)}</button>`).join('');
  return `<div class="qz-strip">
    <div class="qz-sf qz-cust-wrap"><span>广州客户${GZQ.gzCustUuid?` <b style="color:#34d399">✅ ${esc(GZQ.gzCustCode||'已绑')}</b>`:'（搜代码/名称绑定）'}</span>
      <div style="display:flex;gap:4px"><input id="qzCustQ" data-qz-in="customer" value="${esc(GZQ.customer)}" placeholder="EX004 / 公司名联想"><button type="button" class="sm" data-qz="searchCust">搜</button></div>
      ${cList?`<div class="qz-cust-dd" id="qzCustList">${cList}</div>`:'<div id="qzCustList"></div>'}
    </div>
    <label class="qz-sf"><span>客户等级</span><select data-qz-f="level"><option value="P0"${GZQ.level==='P0'?' selected':''}>P0 (1.5×)</option><option value="P1"${GZQ.level==='P1'?' selected':''}>P1 (1.6×)</option><option value="P2"${GZQ.level==='P2'?' selected':''}>P2 (1.7×)</option><option value="P3"${GZQ.level==='P3'?' selected':''}>P3 (1.8×)</option><option value="P4"${GZQ.level==='P4'?' selected':''}>P4 (2.0×)</option></select></label>
    <label class="qz-sf"><span>报价币种</span><select data-qz-f="currency"><option value="USD"${GZQ.currency==='USD'?' selected':''}>USD</option><option value="EUR"${GZQ.currency==='EUR'?' selected':''}>EUR</option><option value="CNY"${GZQ.currency==='CNY'?' selected':''}>CNY</option></select></label>
    <label class="qz-sf"><span>1 ${esc(GZQ.currency)} = CNY</span><input readonly value="${rate}"></label>
    <label class="qz-sf"><span>有效期至</span><input type="date" data-qz-f="validUntil" value="${esc(GZQ.validUntil||'')}"></label>
    <label class="qz-sf"><span>广州抬头</span><select data-qz-f="headerId">${opts(dp.headers||[{id:1,name:'Artdon-Sukie'}],GZQ.headerId,x=>x.name,x=>x.id)}</select></label>
    <label class="qz-sf"><span>付款/贸易条款</span><select data-qz-f="termsId">${opts(dp.terms||[{id:3,name:'30/70-EXWORK'}],GZQ.termsId,x=>x.name,x=>x.id)}</select></label>
    <label class="qz-sf"><span>收款银行</span><select data-qz-f="bankId">${opts(dp.banks||[{id:3,name:'雅大国内外币-农行'}],GZQ.bankId,x=>x.name,x=>x.id)}</select></label>
  </div>`;
}

function renderAiBar(GZQ){
  const img=GZQ.img||{},un=(GZQ.uncertainties||[]).map(u=>`<span>⚠ ${esc(u)}</span>`).join('');
  const stdOpts=(GZQ.stdConfigs||[]).map(s=>`<option value="${esc(s.id)}">${esc(s.name)} (${esc(s.power_range||s.dimming_tag||'')})</option>`).join('');
  const imgMsg=img.busy?'⏳ 识图匹配中…'
    :img.error?`<span style="color:#f87171">⚠ ${esc(img.error)}</span>`
    :img.preview?`✅ 已识图（${esc(img.name||'图片')}）`
    :'📷 拖入 / 选择 / <b>⌘V</b> 粘贴询价图或产品图';
  return `<div class="qz-aibar">
    <div class="qz-cmdbox">
      <div class="qz-cmdrow">
        <textarea id="qzCmd" placeholder="输入型号或产品描述…">${esc(GZQ.cmdText||'')}</textarea>
        <select id="qzStdSel" data-qz-f="stdCfg"><option value="">🧩 标准配置 (${(GZQ.stdConfigs||[]).length})</option>${stdOpts}</select>
        <button type="button" class="pri" data-qz="parseCmd"${GZQ.busy?' disabled':''}>${GZQ.busy?'⏳ 拆解中…':'🤖 AI 拆解'}</button>
      </div>
    </div>
    <div class="qz-imgdrop" data-qz-drop="1">
      <input type="file" id="qzImgIn" accept="image/png,image/jpeg,image/webp,image/gif" hidden>
      <div class="qz-imgrow">
        ${img.preview?`<img class="qz-imgprev" src="${esc(img.preview)}" alt="询价图">`:'<div class="qz-imgico">📷</div>'}
        <div class="qz-imginfo"><div>${imgMsg}</div></div>
        <label class="sm pri qz-lblbtn" for="qzImgIn">${img.busy?'识图中…':'选图'}</label>
        ${img.preview?'<button type="button" class="sm" data-qz="clearImg">清图</button>':''}
      </div>
      ${un?`<div class="qz-unc">${un}</div>`:''}
    </div>
  </div>`;
}

function renderSlot(title,slotKey,list,curCode,searchId,searchAct,ph,blankLabel,disabled){
  const cur=(list||[]).find(x=>x.item_code===curCode);
  return `<div class="qz-slot">
    <label><span>${title}</span>${curKeyTag(cur)}</label>
    <select data-qz-f="${slotKey}"${disabled?' disabled':''}>${blankLabel?`<option value="">${blankLabel}</option>`:''}${opts(list,curCode,x=>`${x.item_code} | ${x.item_name} (¥${x.unit_cost_cny??'待定'})`,x=>x.item_code)}</select>
    <div style="display:flex;gap:4px"><input id="${searchId}" placeholder="${ph}"><button type="button" class="sm" data-qz="${searchAct}">搜</button></div>
    ${cur&&!disabled?`<small class="mut" data-notr>${esc(cur.spec||cur.item_name||'')}</small>`:''}
  </div>`;
}
function curKeyTag(cur){return cur?`<small class="mut" data-notr>${esc(cur.item_code)} · ¥${cur.unit_cost_cny??'—'}</small>`:'<small class="mut">未选</small>';}

function renderCandSwitcher(r,b){
  const list=r.bom_candidates||[];if(list.length<2)return '';
  const hasVis=list.some(x=>isImgUrl(x.image_url)||x.visual_score!=null);
  if(!hasVis)return `<div class="gzq-chips" style="margin-top:6px">${list.slice(0,6).map(x=>`<button type="button" class="sm${x.model===b.model?' pri':''}" data-qz="pickBom" data-v="${esc(x.model)}">${esc(x.model)} · ¥${x.base_cost_cny}</button>`).join('')}</div>`;
  return `<div class="qz-vcands">${list.slice(0,6).map(x=>`<button type="button" class="qz-vcand${x.model===b.model?' on':''}" data-qz="pickBom" data-v="${esc(x.model)}">
    ${isImgUrl(x.image_url)?`<img src="${esc(x.image_url)}" alt="${esc(x.model)}">`:'<div class="vc-no">💡</div>'}
    <div class="qz-vcand-meta"><b data-notr>${esc(x.model)}${x.visual_score!=null?`<span class="qz-vscore">${x.visual_score}%</span>`:''}</b>
      <small class="mut">${esc(x.dimensions||x.name||'')}</small><br><small class="mut">BOM ¥${x.base_cost_cny||0}</small></div>
  </button>`).join('')}</div>`;
}

function renderThirdPartyHits(GZQ){
  const hits=GZQ.thirdPartySearch&&GZQ.thirdPartySearch.length?GZQ.thirdPartySearch:((GZQ.res&&GZQ.res.third_party_hits)||[]);
  if(!hits.length)return '';
  return `<div class="qz-card" style="border-color:rgba(16,185,129,.45);background:rgba(16,185,129,.06)">
    <h4>📚 广州第三方资料库命中 (${hits.length} 款)</h4>
    <div style="display:flex;flex-direction:column;gap:6px">${hits.slice(0,5).map(p=>{
      const pr=p.min_price!=null?`¥${p.min_price} ${p.currency||'CNY'}`:'待核价';
      const spec=[p.power_label,p.cutout?`开孔${p.cutout}`:'',p.outer_size,p.beam_deg].filter(Boolean).join(' · ');
      const vtag=p.visual_score!=null?` <span class="qz-vscore">${p.visual_score}%</span>`:'';
      const thumb=isImgUrl(p.image_url)?`<img class="qz-bom-thumb" src="${esc(p.image_url)}" alt="${esc(p.supplier_model)}" style="width:42px;height:42px">`:'';
      return `<div style="border:1px solid rgba(255,255,255,.12);border-radius:6px;padding:6px 8px;font-size:12px;display:flex;gap:8px;align-items:flex-start">${thumb}
        <div style="min-width:0;flex:1">
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
            <b data-notr>${esc(p.supplier_model)}${vtag}</b><span>${esc(p.supplier_name||'')}</span>
            <b style="color:#34d399">${esc(pr)}</b><span class="sp"></span>
            <button type="button" class="sm${p.supplier_model===GZQ.model?' pri':''}" data-qz="pickThirdParty" data-v="${esc(p.supplier_model)}">${p.supplier_model===GZQ.model?'✓ 当前核价':'✓ 选用核价'}</button>
            <button type="button" class="sm" data-qz="quoteThirdParty" data-v="${esc(p.supplier_model)}">🚀 选型流</button>
          </div>
          <div class="mut" style="font-size:11px;margin-top:2px">${esc(p.product_name||'')}</div>
          ${spec||p.source_loc_label?`<div class="mut" style="font-size:11px;margin-top:2px">${esc(spec)} ${p.source_loc_label?`· ${esc(p.source_loc_label)}`:''}</div>`:''}
        </div>
      </div>`;
    }).join('')}</div>
  </div>`;
}

function renderLeftConfig(GZQ){
  const r=GZQ.res,b=r&&r.bom,mi=r&&r.match_info;
  const mbadge=mi?`<div class="qz-mbadge ${esc(mi.source||'params_match')}"><b>${esc(mi.label||'')}</b><small style="opacity:.9">${esc(mi.detail||'')}</small></div>`:'';
  const tpHtml=renderThirdPartyHits(GZQ);
  const bomCard=b?`<div class="qz-card">
    <h4>${b.is_third_party?`📚 第三方供应商灯体（${esc(b.supplier_name||'广州资料库')}）`:'📦 BOM 灯体来源'} <span class="sp"></span><button type="button" class="sm" data-qz="toggleBom">${GZQ.showBom?'收起明细':'成本明细'}</button></h4>
    <div class="qz-bom-top">${isImgUrl(b.image_url)?`<img class="qz-bom-thumb" src="${esc(b.image_url)}" alt="${esc(b.model)}">`:''}
      <div style="min-width:0;flex:1"><b data-notr>${esc(b.model)}</b> · <span data-notr>${esc(b.name)}</span>
        <div class="mut" style="font-size:11.5px;margin-top:2px">${esc(b.dimensions||'')} ${b.cutout?'开孔 '+esc(b.cutout)+'mm':''} · ${b.is_third_party?'第三方采购基准':'基准 BOM'} ¥${b.base_cost_cny} (${(b.rows||[]).length}项)${b.source_loc_label?` · ${esc(b.source_loc_label)}`:''}</div>
      </div></div>
    ${b.is_third_party?'':renderCandSwitcher(r,b)}
    ${GZQ.showBom&&b.rows?`<table class="t" style="margin-top:6px"><tr><th>子件</th><th>规格</th><th class="r">CNY</th></tr>${b.rows.map(x=>`<tr><td>${esc(x.name)}</td><td><small>${esc(x.spec||x.code||'')}</small></td><td class="n">¥${(+x.subtotal||0).toFixed(2)}</td></tr>`).join('')}</table>`:''}
  </div>`:(tpHtml?'':'<div class="warnbox">请先输入一句话或上传图片，或在下方直接搜广州 595 款 BOM / 第三方型号开始报价：</div>');

  const bomSrch=`<div class="qz-slot"><label>切换广州 BOM 型号（595 款 / 第三方资料库）</label>
    <div style="display:flex;gap:4px"><input id="qzBomQ" placeholder="输型号或系列 如 52.08516 / SPECTRUM"><button type="button" class="sm pri" data-qz="searchBom">搜 BOM</button></div>
    ${GZQ.bomSearch.length?`<div class="gzq-chips">${GZQ.bomSearch.map(x=>`<button type="button" class="sm${x.model===GZQ.model?' pri':''}" data-qz="pickBom" data-v="${esc(x.model)}">${esc(x.model)} · ${esc(x.name)} (¥${x.base_cost_cny})</button>`).join('')}</div>`:''}
  </div>`;

  const leds=GZQ.ledSearch.length?GZQ.ledSearch:((r&&r.led_candidates)||[]);
  const drvs=GZQ.drvSearch.length?GZQ.drvSearch:((r&&r.driver_candidates)||[]);
  const optsL=GZQ.opticSearch.length?GZQ.opticSearch:((r&&r.optic_candidates)||[]);
  const conns=GZQ.connSearch.length?GZQ.connSearch:((r&&r.connector_candidates)||[]);
  const drvLabel=`驱动电源（易飞 A5-2） <label style="display:inline-flex;gap:4px;font-weight:400"><input type="checkbox" data-qz-f="exclDrv"${GZQ.exclDrv?' checked':''} style="width:auto"> 空壳</label>`;

  return `<section class="qz-col"><div class="qz-chd"><span>① 配置栏 · BOM 与选配（现改重算）</span></div><div class="qz-cscroll">
    ${mbadge}
    ${r&&r.ai_analysis?`<div class="note" style="margin:0">🧠 <b>AI 识别（${esc(r.ai_analysis.parsed_by||'')}）：</b>${esc(r.ai_analysis.summary||'')}</div>`:''}
    ${tpHtml}${bomCard}${bomSrch}
    ${b?renderSlot('光源芯片（易飞 A5-1）','ledCode',leds,GZQ.ledCode,'qzLedQ','searchLed','搜芯片如 F90 V10A / CREE 1820','不单配芯片',false)
      +renderSlot(drvLabel,'drvCode',drvs,GZQ.drvCode,'qzDrvQ','searchDrv','搜驱动如 伊戈尔 15W / DALI','不单配驱动',GZQ.exclDrv)
      +renderSlot('光学件 / 透镜反光杯（Optic）','opticCode',optsL,GZQ.opticCode,'qzOptQ','searchOpt','搜光束角或透镜 如 36° / 透镜','沿用 BOM 默认光学',false)
      +renderSlot('轨道接头 / 配件（易飞 A6-4）','connCode',conns,GZQ.connCode,'qzConnQ','searchConn','搜接头如 四线 / 三线 / 黑色','不单配接头',false):''}
  </div></section>`;
}

function renderMidSpecs(GZQ){
  const r=GZQ.res||{},c=r.calc,sp=GZQ.specs||{};
  const specInputs=GZ_SPEC_FIELDS.map(([k,lbl])=>`<label><span>${lbl}</span><input data-qz-spec="${k}"${k==='finish'?' list="qzColorList"':''} value="${esc(sp[k]??'')}" placeholder="${lbl}"></label>`).join('');
  const priceExtra=GZQ.mode==='margin'?`<label><span>目标毛利 %</span><input type="number" min="5" max="85" data-qz-f="margin" value="${GZQ.margin}"></label>`
    :GZQ.mode==='multiplier'?`<label><span>成本倍率 ×</span><input type="number" step="0.05" min="1" max="5" data-qz-f="multiplier" value="${esc(GZQ.multiplier||(c&&c.multiplier)||'1.8')}"></label>`
    :GZQ.mode==='manual'?`<label><span>手工单价 (${esc(GZQ.currency)})</span><input type="number" step="0.01" min="0" data-qz-f="manualPrice" value="${esc(GZQ.manualPrice||(c&&c.list_unit_price)||'')}"></label>`:'';
  const tiers=c&&c.tier_table?`<table class="t"><tr><th>数量档</th><th>折扣</th><th>折后单价</th><th>总价</th><th>毛利率</th></tr>${c.tier_table.map(t=>`<tr class="qz-tier-row${t.qty===c.qty?' on':''}" data-qz="pickQty" data-v="${t.qty}"><td>≥${t.qty}</td><td>${t.discount_pct}%</td><td>${esc(c.currency)} ${t.net_unit_price.toFixed(2)}</td><td>${esc(c.currency)} ${t.net_total.toFixed(2)}</td><td>${t.gross_margin_pct}%</td></tr>`).join('')}</table>`:'';

  return `<section class="qz-col"><div class="qz-chd"><span>② 报价工作区 · 广州标准字段与核价</span><span class="sp"></span>${r.bom?'<button type="button" class="sm" data-qz="resetSpecs">按配置重置规格</button>':''}</div><div class="qz-cscroll">
    <div class="qz-card"><h4>📐 广州报价行核心字段（与广州 ERP 对齐）</h4>
      <div class="qz-sgrid">
        <label><span>厂商型号</span><input readonly value="${esc(GZQ.model||'未匹配')}"></label>
        <label><span>客户料号 Customer Code</span><input data-qz-f="custCode" value="${esc(GZQ.custCode)}" placeholder="选填"></label>
        <label><span>外形尺寸 Size / mm</span><input data-qz-f="dimensions" value="${esc(GZQ.dimensions)}" placeholder="如 Ø55 × 140mm"></label>
        <label><span>最小订购量 MOQ (pcs)</span><input type="number" min="1" data-qz-f="moq" value="${GZQ.moq||100}"></label>
        ${specInputs}
        <label class="full"><span>对客户显示的产品说明 Notes</span><textarea rows="2" data-qz-f="notes" placeholder="写入报价单 Specification 末尾并同步到广州备注">${esc(GZQ.notes)}</textarea></label>
      </div>
      <datalist id="qzColorList">${COLORS.map(v=>`<option value="${v}">`).join('')}</datalist>
    </div>
    ${c?`<div class="qz-card"><h4>💰 实时成本拆解与定价试算</h4>
      <div class="qz-costbar">BOM ¥${c.bom_base_cost_cny} − 替换原件 ¥${c.replaced_cost_cny} + 选配物料 ¥${c.components_cost_cny} = <b>单件 ¥${c.unit_cost_cny}</b>（${esc(c.currency)} ${c.unit_cost.toFixed(2)}）</div>
      <div class="qz-sgrid" style="margin:7px 0">
        <label><span>数量 QTY (pcs)</span><input type="number" min="1" data-qz-f="qty" value="${GZQ.qty}"></label>
        <label><span>定价模式</span><select data-qz-f="mode"><option value="level"${GZQ.mode==='level'?' selected':''}>客户等级+阶梯</option><option value="multiplier"${GZQ.mode==='multiplier'?' selected':''}>自定义成本倍率</option><option value="margin"${GZQ.mode==='margin'?' selected':''}>按目标毛利率</option><option value="manual"${GZQ.mode==='manual'?' selected':''}>手工指定单价</option></select></label>
        ${priceExtra}
        <label><span>行折扣 %（留空按阶梯 -${c.discount_pct}%）</span><input type="number" min="0" max="90" step="0.5" data-qz-f="discountPct" value="${esc(GZQ.discountPct)}" placeholder="自动 ${c.discount_pct}%"></label>
      </div>
      <div class="qz-kpis">
        <div><small>单件总成本</small><b>¥${c.unit_cost_cny.toFixed(2)}</b><small>${esc(c.currency)} ${c.unit_cost.toFixed(2)}</small></div>
        <div><small>牌价 (${c.multiplier}×)</small><b>${esc(c.currency)} ${c.list_unit_price.toFixed(2)}</b><small>折扣 -${c.discount_pct}%</small></div>
        <div class="hi"><small>折后单价 / 总价</small><b>${esc(c.currency)} ${c.net_unit_price.toFixed(2)}</b><small>${esc(c.currency)} ${c.net_total.toLocaleString()}</small></div>
        <div><small>折后毛利率</small><b style="color:${c.gross_margin_pct<c.min_margin_pct?'#f87171':'#34d399'}">${c.gross_margin_pct}%</b><small>警戒线 ${c.min_margin_pct}%</small></div>
      </div>
      ${(c.warnings||[]).length?`<div class="warnbox" style="margin:7px 0 0">${c.warnings.map(esc).join('<br>')}</div>`:''}
    </div>
    <div class="qz-card"><h4>📊 广州阶梯报价表 <small class="mut">点击任意档位直接套用数量</small></h4>${tiers}</div>`:''}
  </div></section>`;
}

function renderRightPreview(GZQ){
  const r=GZQ.res||{},b=r.bom||{},c=r.calc,dp=(GZQ.status&&GZQ.status.doc_profiles)||{};
  const hdr=(dp.headers||[]).find(x=>x.id===+GZQ.headerId)||((dp.headers||[])[0])||{};
  const trm=(dp.terms||[]).find(x=>x.id===+GZQ.termsId)||((dp.terms||[])[0])||{};
  const bnk=(dp.banks||[]).find(x=>x.id===+GZQ.bankId)||((dp.banks||[])[0])||{};
  const lines=liveSpecLines(GZQ).map((v,i)=>`${i+1}. ${v}`).join('\n');
  const cur=GZQ.currency||'USD',sym=cur==='CNY'?'¥':(cur==='EUR'?'€':'$');
  const finish=(GZQ.specs&&GZQ.specs.finish)||GZQ.finish||'Matt Black';
  const dimTxt=[GZQ.dimensions||b.dimensions||'',b.cutout?`Cutout ${b.cutout}mm`:''].filter(Boolean).join(' / ');
  const up=c?c.net_unit_price.toFixed(2):'0.00',tot=c?c.net_total.toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2}):'0.00';
  const qty=c?c.qty:(GZQ.qty||100),moq=GZQ.moq||100;
  const imgTag=isImgUrl(b.image_url)?`<img src="${esc(b.image_url)}" alt="">`:'';

  return `<section class="qz-col"><div class="qz-chd"><span>③ 客户版报价单实时预览（与广州 PDF 同格式）</span></div><div class="qz-cscroll">
    ${r.bom?`<div class="qz-paper">
      <div class="qz-p-top">
        <div><h3>${esc(hdr.company||'Artdon Lighting Limited')}</h3><div style="white-space:pre-line;color:#475569">${esc(hdr.from_text||'Zhongshan City, Guangdong, China')}</div><div style="margin-top:6px"><b>To:</b> ${esc((GZQ.gzCustCode?GZQ.gzCustCode+' · ':'')+(GZQ.customer||'To Be Confirmed'))}</div></div>
        <div><div style="text-align:center;font-size:14px;font-weight:700;margin-bottom:4px">QUOTATION</div>
          <table class="qz-p-terms"><tr><td>Payment / Terms:</td><td>${esc(trm.name||'30/70-EXWORK')}</td></tr><tr><td>Valid Until:</td><td>${esc(GZQ.validUntil||'15 Days')}</td></tr><tr><td>Bank:</td><td>${esc(bnk.name||'—')}</td></tr></table>
        </div>
      </div>
      <table class="qz-qt"><thead><tr><th style="width:9%">Picture</th><th style="width:11%">Size or<br>Drawing</th><th style="width:8%">Customer<br>Code</th><th style="width:10%">Manufacturer<br>Code</th><th style="width:30%">Specification</th><th style="width:8%">Color</th><th style="width:6%">QTY</th><th style="width:6%">Unit<br>Price</th><th style="width:7%">Amount</th><th style="width:5%">MOQ</th></tr></thead>
        <tbody><tr><td>${imgTag}</td><td>${esc(dimTxt)}</td><td>${esc(GZQ.custCode)}</td><td data-notr>${esc(GZQ.model)}</td><td class="spec" id="qzPrevSpec">${esc(lines)}</td><td>${esc(finish)}</td><td>${qty}</td><td>${up}</td><td>${tot}</td><td>${moq}</td></tr>
        <tr><td colspan="5"></td><td><b>Total:</b></td><td><b>${qty}</b></td><td><b>${sym}</b></td><td><b>${tot}</b></td><td></td></tr></tbody>
      </table>
      <div class="qz-p-sum"><div class="qz-p-box"><b>Total Qty:</b> ${qty} pcs<br><b>Total Amount:</b> ${esc(cur)} ${tot}</div><div class="qz-p-box"><b>Status:</b> DRAFT (预览待推广州)<br><b>Gross Margin:</b> ${c?c.gross_margin_pct:0}%</div></div>
    </div>`:'<div class="note">选择或识别型号后，这里实时同步展示 10 列广州官方客户报价单（Picture / Size / Customer Code / Manufacturer Code / Specification / Color / QTY / Unit Price / Amount / MOQ）。</div>'}
  </div><div class="qz-cfoot">
    <button type="button" class="pri" data-qz="saveDraft"${!r.bom||GZQ.busy?' disabled':''}>💾 确认并推广州草稿（可微调）</button>
    <button type="button" class="sm" data-qz="saveSubmit"${!r.bom||GZQ.busy?' disabled':''}>📤 直接提交广州审批</button>
    <span class="sp"></span>
    <button type="button" class="sm" data-qz="clear">清空重算</button>
  </div></section>`;
}

function renderHistoryTab(GZQ){
  const ext=GZQ.extDraft?`<div class="note" style="margin-bottom:8px"><b>✉️ 已准备外发 ${esc(GZQ.extDraft.gz_quote_number)}</b>（已通过广州审批）· <a href="${(window.__slApi&&window.__slApi.API||'/api/v1').replace(/\/api\/v1$/,'')}${GZQ.extDraft.pdf_url}" target="_blank">打开正式 PDF</a><br><small>主题：${esc(GZQ.extDraft.email_subject)}</small> <button type="button" class="sm" data-act="gzqCopyExt">复制邮件正文</button> <button type="button" class="sm" data-act="gzqCloseExt">关闭</button></div>`:'';
  if(!GZQ.quotes||!GZQ.quotes.length)return `<div class="qz-histwrap">${ext}<div class="note">暂无已保存的广州格式报价单</div></div>`;
  return `<div class="qz-histwrap">${ext}<table class="t"><tr><th>单号（广州/工作流）</th><th>客户</th><th>型号 × 数量</th><th>折后单价 / 合计</th><th>毛利率</th><th>广州状态</th><th>操作</th></tr>${GZQ.quotes.map(q=>{
    let act='';
    if(!q.gz_quote_id||q.gz_sync_status==='failed'||q.gz_sync_status==='local')act=`<button type="button" class="sm" data-act="gzqPush" data-v="${q.id}">推广州草稿</button>`;
    else if(q.gz_status==='draft')act=`<button type="button" class="sm" data-act="gzqSubmitGz" data-v="${q.id}">提交广州审</button>`;
    else if(q.gz_status==='approved')act=`<button type="button" class="sm pri" data-act="gzqSendExt" data-v="${q.id}">${q.external_sent_at?'再次外发':'✉️外发'}</button>`;
    return `<tr><td><b>${esc(q.gz_quote_number||q.qid)}</b>${q.gz_quote_number?`<br><small class="mut">${esc(q.qid)}</small>`:''}</td>
      <td>${esc(q.customer)}${q.gz_customer_code?`<br><small class="mut">${esc(q.gz_customer_code)}</small>`:''}</td>
      <td data-notr>${esc(q.model)} × ${q.qty}</td>
      <td>${esc(q.currency)} ${(+q.net_unit_price||0).toFixed(2)}<br><small>计 ${(+q.net_total||0).toFixed(2)}</small></td>
      <td>${q.gross_margin_pct}%</td>
      <td>${gzStTag(q)}${q.gz_sync_error&&q.gz_sync_status==='failed'?`<br><small style="color:#dc2626">${esc(q.gz_sync_error.slice(0,40))}</small>`:''}</td>
      <td style="white-space:nowrap">${act} <button type="button" class="sm" data-act="gzqPdf" data-v="${q.id}">广州PDF</button></td></tr>`;
  }).join('')}</table></div>`;
}

function renderShell(GZQ){
  const st=GZQ.status,sb=(st&&st.supplier_bridge)||{};
  const supTxt=sb.supplier_products?` · 第三方灯具 ${sb.supplier_products} 款(${sb.supplier_docs||0}资料)`:(sb.supplier_docs?` · 供应商资料 ${sb.supplier_docs} 份`:'');
  const statTxt=st&&st.bom_count?`🟢 ${st.bom_count} 自有BOM${supTxt}${st.visual_count?` · 图库 ${st.visual_count} 款`:''} · ${st.priced_components}/${st.component_count} 物料 · ${st.customer_count||0} 客户（USD=${st.usd_rate} / EUR=${st.eur_rate}）`:'⏳ 广州库连接中…';
  return `<div class="qz-hd"><h2>💰 智能报价工作台（广州 ERP 同款）</h2>
    <div class="qz-tabs">
      <button type="button" class="${GZQ.tab==='work'?'on':''}" data-qz="tab:work">📝 报价工作台</button>
      <button type="button" class="${GZQ.tab==='hist'?'on':''}" data-qz="tab:hist">📋 已保存报价单 (${(GZQ.quotes||[]).length})</button>
    </div>
    <span class="qz-stat">${statTxt}</span><span class="sp"></span>
    <button type="button" class="sm" data-qz="openSupBridge">📚 第三方资料库</button>
    <button type="button" class="sm" data-qz="refresh">↻ 刷新广州库</button>
    <button type="button" class="ghost" data-qz="close" aria-label="关闭">✕</button>
  </div>
  ${GZQ.tab==='hist'?renderHistoryTab(GZQ):`${renderStrip(GZQ)}${renderAiBar(GZQ)}<div class="qz-body"><div class="qz-grid3">${renderLeftConfig(GZQ)}${renderMidSpecs(GZQ)}${renderRightPreview(GZQ)}</div></div>`}`;
}

window.__qzUI={COLORS,GZ_SPEC_FIELDS,liveSpecLines,renderShell,gzStTag};
})();
