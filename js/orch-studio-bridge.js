/* Soulighting AI Workflow Center · js/orch-studio-bridge.js — 广州 ERP 安全联通监控、CRM 与供应商资料实时联调 */
'use strict';
(function(W){
const SAPI=W.__slApi;if(!SAPI)return;
const {B,api}=SAPI;

const BR={
  loading:false,health:null,rules:null,
  crmQ:'',crmItems:[],crmDet:null,
  supQ:'75mm 射灯',supCut:'',supPow:'',supBeam:'',supRes:null,
  blobs:{},rerender:null,
};

function fmtTime(s){return esc(String(s||'').replace('T',' ').slice(0,19));}

function hydrateThumbs(root){
  if(!root||!B.tok)return;
  root.querySelectorAll('img[data-br-img]').forEach(async img=>{
    const p=img.getAttribute('data-br-img');if(!p)return;
    if(BR.blobs[p]){img.src=BR.blobs[p];return;}
    try{
      const r=await fetch(`/api/v1/gz-bridge/suppliers/assets/${p}`,{headers:{Authorization:`Bearer ${B.tok}`}});
      if(!r.ok)return;
      const u=URL.createObjectURL(await r.blob());
      BR.blobs[p]=u;
      if(img.isConnected)img.src=u;
    }catch(_){}
  });
}

async function loadOverview(rerender){
  if(rerender)BR.rerender=rerender;
  if(!B.tok||BR.loading)return;
  BR.loading=true;if(BR.rerender)BR.rerender();
  try{
    const [h,ru]=await Promise.all([
      api('/gz-bridge/health'),
      api('/gz-bridge/quote/rules').catch(()=>null),
    ]);
    BR.health=h;BR.rules=ru;
    if(!BR.crmItems.length){
      const c=await api('/gz-bridge/crm/customers?limit=12').catch(()=>({items:[]}));
      BR.crmItems=c.items||[];
    }
    if(!BR.supRes){
      BR.supRes=await api('/gz-bridge/suppliers/search',{method:'POST',json:{q:BR.supQ||'75mm 射灯',limit:6}}).catch(()=>null);
    }
  }catch(e){toast(e.message);}
  finally{BR.loading=false;if(BR.rerender)BR.rerender();}
}

async function searchCrm(){
  BR.loading=true;if(BR.rerender)BR.rerender();
  try{
    const r=await api(`/gz-bridge/crm/customers?q=${encodeURIComponent(BR.crmQ.trim())}&limit=15`);
    BR.crmItems=r.items||[];
  }catch(e){toast(e.message);}
  finally{BR.loading=false;if(BR.rerender)BR.rerender();}
}

async function openCrmDetail(id){
  BR.loading=true;if(BR.rerender)BR.rerender();
  try{BR.crmDet=await api(`/gz-bridge/crm/customers/${encodeURIComponent(id)}`);}
  catch(e){toast(e.message);}
  finally{BR.loading=false;if(BR.rerender)BR.rerender();}
}

async function searchSup(){
  const params={};
  const addRange=(code,val,pad)=>{const n=parseFloat(val);if(Number.isFinite(n)&&n>0)params[code]=[Math.max(0.5,+(n-pad).toFixed(1)),+(n+pad).toFixed(1)];};
  addRange('cutout_mm',BR.supCut,5);
  addRange('power_w',BR.supPow,3);
  addRange('beam_deg',BR.supBeam,6);
  BR.loading=true;if(BR.rerender)BR.rerender();
  try{
    BR.supRes=await api('/gz-bridge/suppliers/search',{method:'POST',json:{q:BR.supQ.trim(),params,limit:8}});
  }catch(e){toast(e.message);}
  finally{BR.loading=false;if(BR.rerender)BR.rerender();}
}

function render(rerender){
  if(rerender)BR.rerender=rerender;
  const h=BR.health||{},rem=h.remote||{},cnt=rem.counts||{},caps=rem.capabilities||{};
  const fx=(BR.rules&&BR.rules.exchange_rates)||{},tpl=((BR.rules&&BR.rules.price_templates)||[])[0]||{};
  const logs=(h.audit&&h.audit.logs)||[],st24=(h.audit&&h.audit.stats_24h)||{};
  const ok=Boolean(h.configured&&rem.ok);

  const crmRows=(BR.crmItems||[]).map(c=>`<tr class="br-row${BR.crmDet&&BR.crmDet.customer&&BR.crmDet.customer.id===c.id?' on':''}" data-br="crmDet:${c.id}">
    <td><b>${esc(c.code)}</b></td><td>${esc(c.name)}</td><td>${esc(c.country_code||'—')}</td>
    <td><span class="or-st st-done">${esc(c.level||c.grade||'—')}</span></td><td>${esc(c.owner_name||'—')}</td>
  </tr>`).join('')||'<tr><td colspan="5" class="mut">暂无匹配客户</td></tr>';

  const det=BR.crmDet&&BR.crmDet.customer;
  const detHtml=det?`<div class="note" style="margin-top:8px;font-size:12px">
    <b>${esc(det.code)} · ${esc(det.name)}</b>（${esc(det.level||'—')} / 币种 ${esc(det.currency)} / 跟进 ${esc(det.owner_name||'—')}）<br>
    <span class="mut">联系人 ${(BR.crmDet.contacts||[]).length} 个 · 历史报价 ${(BR.crmDet.recent_quotes||[]).length} 份 · 佣金规则 ${(BR.crmDet.commission_rules||[]).length} 条 · 跟进 ${(BR.crmDet.recent_followups||[]).length} 条</span>
  </div>`:'';

  const supProds=(BR.supRes&&BR.supRes.catalog_products)||[];
  const supProdHtml=supProds.length?`<div style="margin-bottom:8px;display:flex;flex-direction:column;gap:6px">${supProds.map(p=>{
    const pow=Array.isArray(p.powerRange)&&p.powerRange.length?`${p.powerRange[0]}${p.powerRange[1]&&p.powerRange[1]!==p.powerRange[0]?'-'+p.powerRange[1]:''}W`:'';
    const pr=p.minPrice!=null?`¥${p.minPrice} ${p.currency||'CNY'}`:(BR.supRes&&BR.supRes.price_hidden?'权限受限':'待核价');
    return `<div class="br-doc" style="border-color:rgba(16,185,129,.45);background:rgba(16,185,129,.06)">
      <div style="min-width:0;flex:1">
        <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
          <b data-notr>${esc(p.supplierModel||'—')}</b>
          <span class="or-st st-done">${esc(p.supplierName||p.supplierCode||'供应商')}</span>
          <span class="or-st st-running">${esc(pr)}</span>
          ${p.sourceLocLabel?`<small class="mut">${esc(p.sourceLocLabel)}</small>`:''}
        </div>
        <div style="font-size:12px;margin:3px 0">${esc(p.productName||p.seriesName||'')}</div>
        <div style="display:flex;gap:4px;flex-wrap:wrap;align-items:center">
          ${pow?`<span class="or-pill">功率:${esc(pow)}</span>`:''}
          ${p.cutout?`<span class="or-pill">开孔:${esc(p.cutout)}</span>`:''}
          ${p.outerSizeLabel?`<span class="or-pill">尺寸:${esc(p.outerSizeLabel)}</span>`:''}
          ${p.beamDeg?`<span class="or-pill">角度:${esc(p.beamDeg)}</span>`:''}
          <span class="sp"></span>
          <button type="button" class="sm pri" data-br="quoteProd:${esc(p.supplierModel||p.productName)}">🚀 AI选型报价</button>
        </div>
      </div>
    </div>`;
  }).join('')}</div>`:'';

  const supDocs=(BR.supRes&&BR.supRes.docs)||[];
  const supHtml=supProdHtml+(supDocs.map(d=>{
    const cov=(d.preview_assets||[]).find(a=>a.asset_kind==='cover_thumb')||(d.preview_assets||[])[0];
    const thumb=cov?`<img class="br-thumb" data-br-img="${esc(d.version_id)}/${esc(cov.asset_kind)}/${esc(cov.asset_slot)}" alt="">`:'<div class="br-thumb br-nth">无图</div>';
    const pvs=(d.param_values||[]).slice(0,4).map(p=>`<span class="or-pill">${esc(p.name)}:${p.num_min??p.text}${esc(p.unit||'')}</span>`).join(' ');
    const sn=(d.chunk_excerpts||[])[0];
    return `<div class="br-doc">${thumb}<div style="min-width:0;flex:1">
      <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap"><b>${esc(d.title)}</b><span class="or-st st-done">${esc(d.supplier_name||d.supplier_code)}</span>
      ${d.match_label?`<span class="or-st st-running">${esc(d.match_label)}</span>`:''}</div>
      <div style="display:flex;gap:4px;flex-wrap:wrap;margin:4px 0">${pvs||'<span class="mut" style="font-size:11px">无结构化参数标签</span>'}</div>
      ${sn?`<div class="mut" style="font-size:11px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(sn.excerpt)}</div>`:''}
    </div></div>`;
  }).join('')||(supProdHtml?'':'<div class="mut" style="padding:12px">点击「搜索资料」检索广州已解析供应商文档与图片</div>'));

  return `<div class="or-right" style="flex:1">
    <div class="or-kpis">
      <div class="or-kpi"><small>广州 HTTPS 联通</small><b style="color:${ok?'#6ee7b7':'#fca5a5'}">${ok?'已联通':(h.configured?'异常':'未配置')}</b></div>
      <div class="or-kpi"><small>延迟 / 24h成功率</small><b>${rem.latency_ms||0}ms · ${st24.total?Math.round((st24.ok_cnt||0)*100/st24.total):100}%</b></div>
      <div class="or-kpi"><small>ERP 身份 / 采购价权限</small><b>${esc(rem.actor||h.actor||'—')} · ${caps.price_view?'允许':'受限'}</b></div>
      <div class="or-kpi"><small>广州 CRM 客户</small><b>${cnt.customers??'—'}</b></div>
      <div class="or-kpi"><small>第三方灯具 / 资料 / 采购价</small><b>${cnt.supplier_products??'—'} 款 / ${cnt.supplier_docs??'—'} 份 / ${cnt.supplier_prices??'—'} 价</b></div>
      <div class="or-kpi"><small>预览图 / 参数 / COS</small><b>${cnt.preview_assets??'—'} · ${cnt.param_values??'—'} · ${rem.cos_configured?'OK':'—'}</b></div>
      <div class="or-kpi"><small>广州基准汇率 (v${fx.version||1})</small><b>$ ${fx.usd_rate||'—'} / € ${fx.eur_rate||'—'}</b></div>
    </div>
    ${h.remote_error?`<div class="note" style="color:#fca5a5">连接警告：${esc(h.remote_error)}</div>`:''}
    <div class="br-grid">
      <div class="or-card">
        <div class="or-card-hd"><span>广州 CRM 客户实时查询</span><span class="sp"></span>
          <input id="brCrmQ" value="${esc(BR.crmQ)}" placeholder="客户名/编码/域名/邮箱" style="width:170px">
          <button class="pri sm" data-br="crmSearch"${BR.loading?' disabled':''}>查询</button>
        </div>
        <div style="max-height:240px;overflow:auto"><table class="or-tbl"><tr><th>编码</th><th>客户名称</th><th>国家</th><th>等级</th><th>归属</th></tr>${crmRows}</table></div>
        ${detHtml}
      </div>
      <div class="or-card">
        <div class="or-card-hd"><span>广州供应商资料与参数检索</span><span class="sp"></span>
          <button class="sm" data-br="reload"${BR.loading?' disabled':''}>↻ 同步状态</button>
        </div>
        <div class="br-filters">
          <input id="brSupQ" value="${esc(BR.supQ)}" placeholder="型号/关键词（如 LZ71003 / 锐象 / 75mm 射灯）">
          <input id="brSupCut" value="${esc(BR.supCut)}" placeholder="开孔 mm" style="width:76px">
          <input id="brSupPow" value="${esc(BR.supPow)}" placeholder="功率 W" style="width:70px">
          <input id="brSupBeam" value="${esc(BR.supBeam)}" placeholder="角度 °" style="width:70px">
          <button class="pri sm" data-br="supSearch"${BR.loading?' disabled':''}>搜索资料</button>
        </div>
        ${BR.supRes&&BR.supRes.relaxed_fallback?'<div class="mut" style="font-size:11px;margin:4px 0">精确参数范围暂无全匹配，已自动放宽展示关键词命中结果</div>':''}
        <div class="br-docs">${supHtml}</div>
      </div>
    </div>
    <div class="br-grid">
      <div class="or-card"><div class="or-card-hd"><span>广州授权报价规则快照（只读）</span></div>
        <div style="font-size:12px;line-height:1.6">
          默认策略：<b>${esc(tpl.name||'—')}</b>（最低毛利 ${esc(tpl.minMarginPct||'—')}% · 凑整 ${esc(tpl.rounding||'—')}）<br>
          等级系数：<span class="mut">${esc(JSON.stringify(tpl.levels||{}))}</span><br>
          有效阶梯数：${(tpl.tiers||[]).length} 档 · 活跃佣金规则：${((BR.rules&&BR.rules.commission_rules)||[]).length} 条 · 采购价条目：${BR.rules?BR.rules.active_supplier_prices_count:0}
        </div>
      </div>
      <div class="or-card"><div class="or-card-hd"><span>跨服 HMAC 调用审计（最近 10 条）</span></div>
        <div style="max-height:160px;overflow:auto"><table class="or-tbl"><tr><th>接口</th><th>身份</th><th>状态</th><th>耗时</th><th>时间</th></tr>
          ${logs.slice(0,10).map(l=>`<tr><td>${esc(l.method)} ${esc(l.endpoint)}</td><td>${esc(l.actor)}</td><td><span class="or-st ${l.ok?'st-done':'st-failed'}">${l.status_code}</span></td><td>${l.latency_ms}ms</td><td>${fmtTime(l.created_at)}</td></tr>`).join('')||'<tr><td colspan="5" class="mut">暂无日志</td></tr>'}
        </table></div>
      </div>
    </div>
  </div>`;
}

function onInput(t){
  if(t.id==='brCrmQ')BR.crmQ=t.value;
  else if(t.id==='brSupQ')BR.supQ=t.value;
  else if(t.id==='brSupCut')BR.supCut=t.value;
  else if(t.id==='brSupPow')BR.supPow=t.value;
  else if(t.id==='brSupBeam')BR.supBeam=t.value;
}

function onClick(v,rerender){
  if(rerender)BR.rerender=rerender;
  if(v==='reload')return loadOverview(rerender);
  if(v==='crmSearch')return searchCrm();
  if(v==='supSearch')return searchSup();
  if(v.startsWith('crmDet:'))return openCrmDetail(v.slice(7));
  if(v.startsWith('quoteProd:')){const m=v.slice(10);if(window.ORCH&&window.ORCH.openSourcingFor)return window.ORCH.openSourcingFor(`找第三方灯具 ${m} 并准备报价`);}
}

W.__orchBridge={render,loadOverview,onInput,onClick,hydrateThumbs,hasData:()=>Boolean(BR.health)};
})(window);
