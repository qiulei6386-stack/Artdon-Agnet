/* Soulighting AI Workflow Center · js/adm-quotes.js — 系统后台：报价与订单（筛选、列表、右侧详情、按角色显示的操作）与客户 */
'use strict';
(function(){
const SAPI=window.__slApi,ADM=window.ADM;if(!SAPI||!ADM)return;
const {B,api}=SAPI;
const QS={draft:['u','草稿'],missing_cost:['i','缺成本'],config_invalid:['x','配置不通过'],pending_approval:['i','待审批'],approved_sent:['m','已批准'],confirmed:['f','已下单']};
const qst=s=>{const v=QS[s]||['u',s];return tag(v[0],v[1]);};
const STEPS=[['draft','草稿'],['pending_approval','待审批'],['approved_sent','已批准 · 发给客户'],['confirmed','客户确认 · 已下单']];
function stepper(q){const at=q.status==='missing_cost'||q.status==='config_invalid'?0:STEPS.findIndex(s=>s[0]===q.status);
  return `<ol class="adm-steps">${STEPS.map((s,i)=>`<li class="${i<at?'done':i===at?'on':''}"><i>${i<at?'✓':i+1}</i>${s[1]}</li>`).join('')}</ol>`;}
function quoteDrawer(q){
  const miss=q.missing_skus_json||[],items=q.cost_items_json||[],rules=q.rules_json||[],ord=B.orders.find(o=>o.quote_id===q.id);
  let acts='';
  if(q.status==='draft')acts=ADM.btn('agent_quote_submit|agent_quote_create','提交审批','admQ','submit:'+q.id,1);
  else if(q.status==='pending_approval')acts=ADM.btn('can_approve_quote','审批通过','admQ','approve:'+q.id,1)+ADM.btn('can_approve_quote','退回','admQ','reject:'+q.id);
  else if(q.status==='approved_sent')acts=ADM.btn('agent_order_prepare|agent_quote_create','客户已确认，登记订单','admQ','confirm:'+q.id,1);
  const fill=miss.length?`<div class="adm-warn"><b>缺少 ${miss.length} 个物料的成本，不能计算价格</b>（成本不会按 0 计算）
      ${ADM.can('can_approve_quote')?`<div class="adm-form">${miss.map(m=>`<label><span data-notr>${esc(m.sku)} · ${esc(m.name)}</span><input type="number" step="0.01" min="0" data-cost="${esc(m.sku)}" data-name="${esc(m.name)}" placeholder="核实后的成本（USD）"></label>`).join('')}</div><div class="adm-acts">${btn('保存成本并重算','admCost',q.id,1)}</div>`:'<small>需要有审批权限的人补录成本。</small>'}</div>`:'';
  return `<div class="adm-dh"><div><h3 data-notr>${esc(q.qid)} <small>v${q.version}</small></h3><span data-notr>${esc(q.customer)}</span></div>${qst(q.status)}<button class="ghost" data-act="admSel" data-v="quotes:${q.id}" aria-label="关闭">✕</button></div>
    ${stepper(q)}${q.reject_reason&&q.status==='draft'?`<div class="adm-warn">上次被退回：${esc(q.reject_reason)}</div>`:''}${fill}
    <div class="adm-price"><div><small>总价</small><b>${ADM.money(q.currency,q.total_price)}</b></div><div><small>单价</small><b>${ADM.money(q.currency,q.unit_price)}</b></div><div><small>利润率</small><b>${Math.round(q.margin*100)}%</b></div></div>
    ${ADM.kv([['配置',`<span data-notr>${esc(q.product)} ${q.power}W · ${esc(q.chip)} · ${esc(q.driver)}${q.acc&&q.acc!=='无'?' · '+esc(q.acc):''}</span>`],['数量',q.qty+' 套'],['交期',q.lead_days+' 天'],['单位成本',q.unit_cost_usd!=null?'USD '+q.unit_cost_usd:'—'],
      ord?['订单',`<b data-notr>${esc(ord.oid)}</b> · ${esc(ord.status)}`]:null,['创建 / 更新',esc(ADM.when(q.created_at))+' / '+esc(ADM.when(q.updated_at))],q.source_command?['原始指令',`<span data-notr>${esc(q.source_command)}</span>`]:null])}
    <div class="adm-acts">${acts}${q.pdf_path?btn('打开报价 PDF','realPdf','q:'+q.id):''}</div>
    ${q.status==='draft'&&ADM.can('agent_quote_create')?`<details class="adm-fold"><summary>调整数量或利润率</summary><div class="adm-form two"><label>数量<input id="aq-qty" type="number" min="1" value="${q.qty}"></label><label>利润率（%）<input id="aq-margin" type="number" min="5" max="80" value="${Math.round(q.margin*100)}"></label></div><div class="adm-acts">${btn('保存并重算','admQPatch',q.id)}</div></details>`:''}
    ${rules.length?`<h5>配置校验</h5><ul class="adm-rules">${rules.map(r=>`<li class="${r.ok?'ok':'no'}">${r.ok?'✓':'✗'} ${esc(r.t)}</li>`).join('')}</ul>`:''}
    ${items.length?`<h5>成本明细（USD / 套）</h5><table class="adm-t sm"><tbody>${items.map(i=>`<tr><td data-notr>${esc(i.code)}</td><td>${esc(i.name)}</td><td class="num">${i.cost==null?'<b class="bad">缺</b>':Number(i.cost).toFixed(2)}</td><td class="mut">${esc(i.src||'')}</td></tr>`).join('')}</tbody></table>`:''}`;
}
function ordersView(){const list=B.orders.filter(o=>ADM.match('quotes',o.oid,o.customer));
  return list.length?`<table class="adm-t"><thead><tr><th>订单号</th><th>客户</th><th class="num">金额</th><th>状态</th><th>ERP 同步</th><th>来自报价</th><th>创建时间</th></tr></thead><tbody>${list.map(o=>{const q=B.quotes.find(x=>x.id===o.quote_id);
    return `<tr><td><b data-notr>${esc(o.oid)}</b></td><td data-notr>${esc(o.customer)}</td><td class="num">${ADM.money(o.currency,o.total_price)}</td><td>${tag('f',esc(o.status))}</td><td>${tag(o.erp_sync_status==='pending_gz'?'i':'f',o.erp_sync_status==='pending_gz'?'等待广州同步':esc(o.erp_sync_status))}</td>
      <td>${q?`<button class="ghost sm" data-act="admQOpen" data-v="${q.id}">${esc(q.qid)}</button>`:'—'}</td><td>${esc(ADM.when(o.created_at))}</td></tr>`;}).join('')}</tbody></table>`:ADM.empty('还没有订单','客户确认已批准的报价后，在报价详情里登记订单');}
ADM.views.quotes=()=>{
  if(!ADM.can('view_quotation|view_order|agent_quote_create|can_approve_quote'))return [['no',ADM.empty('没有查看报价/订单的权限','请联系管理员在「权限表」中为你的账号单独授权')]];
  const tab=ADM.tab.quotes||'quotes',f=ADM.f.quotes||'',cnt=k=>B.quotes.filter(q=>q.status===k).length;
  const list=B.quotes.filter(q=>(!f||q.status===f)&&ADM.match('quotes',q.qid,q.customer,q.product));
  const sel=tab==='quotes'&&B.quotes.find(q=>q.id===ADM.sel.quotes);
  const top=`<div class="adm-bar"><nav class="seg"><button class="${tab==='quotes'?'on':''}" data-act="admTab" data-v="quotes:quotes">报价 ${B.quotes.length}</button><button class="${tab==='orders'?'on':''}" data-act="admTab" data-v="quotes:orders">订单 ${B.orders.length}</button></nav>${ADM.search('quotes','搜索编号、客户、产品')}</div>`;
  const create=tab==='quotes'&&ADM.can('agent_quote_create')?`<div class="adm-card adm-cmd"><label>一句话创建报价</label><div><input id="ra-cmd" placeholder="例如：给 Mestar Lighting 做报价：20W 导轨射灯，CREE 芯片，Tridonic 电源，500 套，美元报价">${btn('解析并创建','realCreateQuote',null,1)}</div></div>`:'';
  if(tab==='orders')return [['top',top],['orders',`<div class="adm-card flush">${ordersView()}</div>`]];
  const table=list.length?`<table class="adm-t click"><thead><tr><th>编号</th><th>客户</th><th>配置</th><th class="num">总价</th><th>状态</th><th>更新</th></tr></thead><tbody>${list.map(q=>`<tr class="${sel&&sel.id===q.id?'on':''}" data-act="admSel" data-v="quotes:${q.id}">
      <td><b data-notr>${esc(q.qid)}</b> <small>v${q.version}</small></td><td data-notr>${esc(q.customer)}</td><td data-notr>${esc(q.product)} ${q.power}W × ${q.qty}</td><td class="num">${ADM.money(q.currency,q.total_price)}</td><td>${qst(q.status)}</td><td>${esc(ADM.when(q.updated_at))}</td></tr>`).join('')}</tbody></table>`
    :ADM.empty(B.quotes.length?'没有符合条件的报价':'还没有报价','用上面的一句话指令创建第一份报价');
  return [['top',top],['create',create],['chips',ADM.chips('quotes',[['','全部',B.quotes.length]].concat(Object.keys(QS).map(k=>[k,QS[k][1],cnt(k)])))],
    ['split',`<div class="adm-split${sel?' has':''}"><div class="adm-card flush adm-list">${table}</div>${sel?`<aside class="adm-drawer">${quoteDrawer(sel)}</aside>`:''}</div>`]];
};
Object.assign(A,{
  admQOpen(id){ADM.tab.quotes='quotes';ADM.f.quotes='';ADM.sel.quotes=+id;ADM.render();},
  admQ(v){const [act,id]=v.split(':');let body={};
    if(act==='reject'){const reason=prompt('退回原因（业务员会看到）：','');if(reason==null)return;body={reason:reason||'请调整后重新提交'};}
    if(act==='confirm'&&!confirm('确认客户已经书面确认这份报价？登记后会生成订单。'))return;
    ADM.run(()=>api(`/quotes/${id}/${act}`,{method:'POST',json:body}),{submit:'已提交审批',approve:'已批准',reject:'已退回给业务员',confirm:'订单已登记'}[act]);},
  admQPatch(id){const qty=+document.getElementById('aq-qty').value,m=+document.getElementById('aq-margin').value;if(!(qty>0)||!(m>=5&&m<=80))return toast('数量要大于 0，利润率在 5%–80% 之间');
    ADM.run(()=>api(`/quotes/${id}`,{method:'PATCH',json:{qty,margin:m/100}}),'已重新计算');},
  admCost(id){const ins=[...document.querySelectorAll('#adm [data-cost]')],bad=ins.find(i=>!(+i.value>0));if(bad){bad.focus();return toast('每个物料都要填核实后的成本，不能留空或填 0');}
    ADM.run(async()=>{for(const i of ins)await api('/erp/materials/manual',{method:'POST',json:{sku:i.dataset.cost,name:i.dataset.name,unit_cost_usd:+i.value}});await api(`/quotes/${id}`,{method:'PATCH',json:{}});},'成本已补录，报价已重算');}
});

/* —— 客户 —— */
const LS={new:['u','新线索'],pending_confirm:['i','待确认'],confirmed:['f','已入库'],dropped:['u','不跟进'],outreach_scheduled:['m','已排程触达'],replied:['f','已回复'],opt_out:['x','已退订'],pending_approval:['i','开发信待批准']};
const lst=s=>{const v=LS[s]||['u',s];return tag(v[0],v[1]);};
function leadDrawer(l){const rs=((B.rsStates||{})[String(l.id)]||{}).report_id,qs=B.quotes.filter(q=>q.lead_id===l.id||q.customer===l.name);
  return `<div class="adm-dh"><div><h3 data-notr>${esc(l.name)}</h3><span data-notr>${esc([l.city,l.country].filter(Boolean).join(' · '))}</span></div>${lst(l.status)}<button class="ghost" data-act="admSel" data-v="crm:${l.id}" aria-label="关闭">✕</button></div>
    ${ADM.kv([['官网',l.domain?`<a href="https://${esc(l.domain)}" target="_blank" rel="noopener" data-notr>${esc(l.domain)}</a>`:'<span class="mut">未查到</span>'],['邮箱',l.email?`<span data-notr>${esc(l.email)}</span>`:'<span class="mut">未查到</span>'],['电话',l.phone?`<span data-notr>${esc(l.phone)}</span>`:'<span class="mut">未查到</span>'],
      ['联系人',l.contact?`<span data-notr>${esc(l.contact)}</span>`:'<span class="mut">未查到</span>'],['来源',esc(l.source)],['背调',l.research_status==='done'?tag('f','已完成')+' '+esc(ADM.when(l.researched_at)):tag('u',esc(l.research_status))],['CRM',l.in_crm?tag('f','已入库'):tag('i','未入库')],['人工接管',l.manual_takeover?'是':'否'],['创建',esc(ADM.when(l.created_at))]])}
    ${l.ai_note?`<h5>备注</h5><p class="adm-note" data-notr>${esc(l.ai_note)}</p>`:''}
    <div class="adm-acts">${btn('在画布中处理','admCanvas',l.id+':crm',1)}${rs?btn('背调报告','rcOpen','report:'+rs):''}${!l.in_crm&&l.status!=='dropped'?ADM.btn('can_onboard_crm','确认入库','admLead','confirm:'+l.id):''}${l.status!=='dropped'?ADM.btn('agent_crm_edit','不跟进','admLead','drop:'+l.id):''}</div>
    ${qs.length?`<h5>相关报价</h5>${qs.slice(0,5).map(q=>`<button class="adm-link" data-act="admQGo" data-v="${q.id}"><b data-notr>${esc(q.qid)}</b>${qst(q.status)}<span>${ADM.money(q.currency,q.total_price)}</span></button>`).join('')}`:''}`;}
ADM.views.crm=()=>{
  if(!ADM.can('view_crm|view_discovery|agent_crm_edit|can_onboard_crm'))return [['no',ADM.empty('没有查看客户的权限','请联系管理员在「权限表」中为你的账号单独授权（如「查看搜索到的客户」）')]];
  const f=ADM.f.crm||'',pass=l=>f===''||(f==='in'?l.in_crm:f==='todo'?l.status==='pending_confirm':f==='drop'?l.status==='dropped':!l.in_crm&&l.status!=='dropped');
  const list=B.leads.filter(l=>pass(l)&&ADM.match('crm',l.name,l.domain,l.email,l.country,l.city)),sel=B.leads.find(l=>l.id===ADM.sel.crm),n=k=>{const o=ADM.f.crm;ADM.f.crm=k;const c=B.leads.filter(pass2(k)).length;ADM.f.crm=o;return c;};
  function pass2(k){return l=>k===''||(k==='in'?l.in_crm:k==='todo'?l.status==='pending_confirm':k==='drop'?l.status==='dropped':!l.in_crm&&l.status!=='dropped');}
  const add=ADM.can('agent_crm_edit')?`<details class="adm-card adm-fold"><summary>＋ 手动新增线索（按域名、邮箱、电话自动去重）</summary><div class="adm-form three"><label>公司名称<input id="rl-name"></label><label>域名<input id="rl-dom" placeholder="acme.example"></label><label>邮箱<input id="rl-mail" type="email"></label></div><div class="adm-acts">${btn('录入并去重','admLeadAdd',null,1)}${btn('去客户搜索 Agent 找客户','agOpen','plans')}</div></details>`:'';
  const table=list.length?`<table class="adm-t click"><thead><tr><th>公司</th><th>国家 / 城市</th><th>联系方式</th><th>来源</th><th>背调</th><th>状态</th></tr></thead><tbody>${list.slice(0,200).map(l=>`<tr class="${sel&&sel.id===l.id?'on':''}" data-act="admSel" data-v="crm:${l.id}"><td><b data-notr>${esc(l.name)}</b></td><td data-notr>${esc([l.country,l.city].filter(Boolean).join(' / '))}</td>
      <td data-notr>${esc(l.domain||l.email||l.phone||'—')}</td><td>${esc(l.source)}</td><td>${l.research_status==='done'?tag('f','已背调'):tag('u','未背调')}</td><td>${l.in_crm?tag('f','已入库'):lst(l.status)}</td></tr>`).join('')}</tbody></table>`:ADM.empty(B.leads.length?'没有符合条件的客户':'还没有客户','到「客户搜索 Agent」找客户，或手动新增线索');
  return [['top',`<div class="adm-bar">${ADM.chips('crm',[['','全部',n('')],['todo','待确认',n('todo')],['open','跟进中',n('open')],['in','已入库',n('in')],['drop','不跟进',n('drop')]])}${ADM.search('crm','搜索公司、域名、国家')}</div>`],['add',add],
    ['split',`<div class="adm-split${sel?' has':''}"><div class="adm-card flush adm-list">${table}</div>${sel?`<aside class="adm-drawer">${leadDrawer(sel)}</aside>`:''}</div>`]];
};
Object.assign(A,{
  admQGo(id){ADM.view='quotes';A.admQOpen(id);},
  admLead(v){const [act,id]=v.split(':');if(act==='drop'&&!confirm('标记为不跟进？之后可以在画布里恢复。'))return;
    ADM.run(()=>api(`/leads/${id}/${act==='confirm'?'confirm-crm':'drop'}`,{method:'POST',json:{}}),act==='confirm'?'已确认入库':'已标记不跟进');},
  admLeadAdd(){const g=id=>document.getElementById(id).value.trim();if(!g('rl-name'))return toast('请填写公司名称');
    ADM.run(()=>api('/leads',{method:'POST',json:{name:g('rl-name'),domain:g('rl-dom'),email:g('rl-mail')}}),r=>r.deduped?'已有相同的客户：没有重复创建':'新线索已进入待确认');}
});
})();
