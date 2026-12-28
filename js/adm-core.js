/* Soulighting AI Workflow Center · js/adm-core.js — 系统后台（整页）：外壳、左侧导航、地址栏（#adm/…）、权限判断、总览与待办 */
'use strict';
(function(){
const SAPI=window.__slApi,AG=window.AG;if(!SAPI||!AG)return;
const {B,api,refreshData}=SAPI;
const ADM=window.ADM={open:false,view:'overview',sel:{},f:{},q:{},tab:{},views:{},users:null,audit:null,roles:null,err:''};
const NAV=[['overview','总览','◎'],['funnel','转化漏斗','▽'],['todo','待办','☑'],['quotes','报价与订单','¥'],['crm','客户','◈'],['docs','技术资料','▤'],['users','账号与权限','♟'],['system','系统与模型','⚙'],['me','我的账号','☺']];
const ROLE={super_admin:['x','超级管理员'],member:['m','普通账号']};
ADM.roleTag=r=>r==='super_admin'?tag('x','超级管理员'):tag('m','普通账号');
/* 逐账号直接授权：仅 super_admin 拥有全权，其他账号完全按 permissions_json 勾选结果判断 */
ADM.can=p=>{const me=B.me;if(!me)return false;if(me.role==='super_admin')return true;const mp=me.perms||{};if(p==='write')return Object.keys(mp).some(k=>!k.startsWith('view_')&&!!mp[k]);return String(p||'').split('|').some(k=>!!mp[k]);};
const NAV_PERM={funnel:'view_crm|view_discovery',quotes:'view_quotation|view_order|agent_quote_create|can_approve_quote',crm:'view_crm|view_discovery|agent_crm_edit|can_onboard_crm',docs:'view_docs_wf|agent_doc_upload|agent_doc_approve',system:'view_system|can_manage_llm'};
/* 按钮按权限显示：没有权限时给出灰色说明，而不是点了才报错 */
ADM.btn=(perm,label,act,v,pri)=>ADM.can(perm)?btn(label,act,v,pri):`<button disabled title="需要更高权限">${label} · 无权限</button>`;
ADM.when=iso=>{if(!iso)return '—';const d=new Date(iso);return isNaN(d)?'—':`${d.getFullYear()}-${p2(d.getMonth()+1)}-${p2(d.getDate())} ${p2(d.getHours())}:${p2(d.getMinutes())}`;};
ADM.money=(c,v)=>v==null?'—':`${esc(c||'')} ${Number(v).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2})}`;
ADM.chips=(view,items)=>`<div class="adm-chips">${items.map(([k,l,n])=>`<button class="${(ADM.f[view]||'')===k?'on':''}" data-act="admFilter" data-v="${view}:${k}">${l}${n!=null?`<i>${n}</i>`:''}</button>`).join('')}</div>`;
ADM.empty=(t,d)=>`<div class="adm-empty"><b>${t}</b>${d?`<span>${d}</span>`:''}</div>`;
ADM.kv=rows=>`<dl class="adm-kv">${rows.filter(Boolean).map(([k,v])=>`<dt>${k}</dt><dd>${v}</dd>`).join('')}</dl>`;
ADM.match=(view,...fields)=>{const s=(ADM.q[view]||'').trim().toLowerCase();return !s||fields.some(x=>String(x==null?'':x).toLowerCase().includes(s));};
ADM.search=(view,ph)=>`<input type="search" class="adm-search" data-adm-q="${view}" placeholder="${ph}">`;
ADM.run=async(fn,ok)=>{try{const r=await fn();await refreshData();if(ADM.reload)await ADM.reload();ADM.render();if(ok)toast(typeof ok==='function'?ok(r):ok);return r;}catch(e){toast('没有成功：'+e.message);}};

/* 待办：把线索、报价、资料、回复、注册申请汇成一张表；每条都标明谁能处理 */
ADM.todos=()=>{const ib=B.inbox||{},out=[];
  (ib.quotes_pending||[]).forEach(q=>out.push(q.status==='pending_approval'?{k:'quote',perm:'can_approve_quote',t:`报价 ${q.qid} v${q.version} 等待审批`,s:q.customer,go:'quotes:'+q.id,acts:[['通过','admQ','approve:'+q.id,1],['退回','admQ','reject:'+q.id]]}
    :q.status==='missing_cost'?{k:'quote',perm:'can_approve_quote',t:`报价 ${q.qid} 缺少物料成本`,s:q.customer,go:'quotes:'+q.id,acts:[['去补录成本','admGo','quotes:'+q.id,1]]}
    :{k:'quote',perm:'write',t:`报价 ${q.qid} 配置校验没通过`,s:q.customer,go:'quotes:'+q.id,acts:[['查看','admGo','quotes:'+q.id,1]]}));
  (ib.leads_pending||[]).forEach(l=>out.push({k:'lead',perm:'can_onboard_crm',t:`线索「${l.name}」等待确认入库`,s:l.source,go:'crm:'+l.id,acts:[['确认入库','admLead','confirm:'+l.id,1],['查看','admGo','crm:'+l.id]]}));
  (ib.docs_pending||[]).forEach(d=>out.push({k:'doc',perm:'agent_doc_approve|can_approve_quote',t:`Data Sheet ${d.model_code} v${d.version} 等待审批`,s:'技术资料',go:'docs:'+d.id,acts:[['审批通过','admDocOk',d.id,1],['查看','admGo','docs:'+d.id]]}));
  (ib.replies_pending||[]).forEach(m=>{const l=B.leads.find(x=>x.id===m.lead_id);out.push({k:'reply',perm:'can_send_outreach',t:`给「${l?l.name:'客户 #'+m.lead_id}」的回复等待批准`,s:m.channel,go:'crm:'+m.lead_id,acts:[['在画布中处理','admCanvas',m.lead_id+':rep',1]]});});
  if(ADM.can('can_manage_users'))(ADM.users||[]).filter(u=>u.status==='pending_approval').forEach(u=>out.push({k:'user',perm:'can_manage_users',t:`注册申请：${u.display_name||u.username}`,s:u.email||'@'+u.username,go:'users',acts:[['去审批','admGo','users',1]]}));
  return out;};
const TK={quote:['i','报价'],lead:['m','客户'],doc:['f','资料'],reply:['m','回复'],user:['x','账号']};
function todoRow(t){const mine=ADM.can(t.perm);
  return `<div class="adm-todo${mine?'':' off'}"><span>${tag(TK[t.k][0],TK[t.k][1])}</span><div><b data-notr>${esc(t.t)}</b><small data-notr>${esc(t.s||'')}</small></div>
    <div class="adm-acts">${mine?t.acts.map(a=>btn(a[0],a[1],a[2],a[3])).join(''):`<small class="mut">你的角色不能处理这一项</small>${btn('查看','admGo',t.go)}`}</div></div>`;}
ADM.views.todo=()=>{const all=ADM.todos(),f=ADM.f.todo||'',list=all.filter(t=>f===''?true:f==='mine'?ADM.can(t.perm):t.k===f);
  const n=k=>all.filter(t=>t.k===k).length;
  return [['bar',ADM.chips('todo',[['','全部',all.length],['mine','我能处理的',all.filter(t=>ADM.can(t.perm)).length],['quote','报价',n('quote')],['lead','客户',n('lead')],['doc','资料',n('doc')],['reply','回复',n('reply')]].concat(ADM.can('can_manage_users')?[['user','账号',n('user')]]:[]))],
    ['list',list.length?`<div class="adm-card flush">${list.map(todoRow).join('')}</div>`:ADM.empty('没有待办','需要人确认或审批的事项会出现在这里')]];};

const QS=['draft','pending_approval','approved_sent','confirmed'],QL={draft:'草稿',missing_cost:'缺成本',config_invalid:'配置不通过',pending_approval:'待审批',approved_sent:'已批准',confirmed:'已下单'};
ADM.views.overview=()=>{
  const me=B.me||{},h=B.health||{},s=B.sync||{},td=ADM.todos(),mine=td.filter(t=>ADM.can(t.perm));
  const cnt=k=>B.quotes.filter(q=>q.status===k).length,tot=B.quotes.length||1;
  const sums={};B.orders.forEach(o=>sums[o.currency]=(sums[o.currency]||0)+Number(o.total_price||0));
  const kpi=(n,l,sub,go,cls)=>`<button class="adm-kpi ${cls||''}" data-act="admGo" data-v="${go}"><b>${n}</b><span>${l}</span><small>${sub}</small></button>`;
  const dot=(ok,l)=>`<span class="adm-dot ${ok?'ok':'bad'}">${l}</span>`;
  return [['hello',`<div class="adm-hello"><div><h2>你好，<span data-notr>${esc(me.display_name||me.sub||'')}</span></h2><p>${ADM.roleTag(me.role)}${me.totp_verified?tag('f','Google 2FA 已绑定'):me.require_2fa?tag('x','需要绑定 2FA'):tag('u','未开启 2FA')}${me.gz_dept?' · '+esc(me.gz_dept):''}</p></div></div>`],
    ['kpi',`<div class="adm-kpis">${kpi(mine.length,'我能处理的待办',`全部待办 ${td.length} 项`,'todo',mine.length?'hot':'')}${ADM.can(NAV_PERM.quotes)?kpi(B.quotes.length,'报价',`待审批 ${cnt('pending_approval')} · 缺成本 ${cnt('missing_cost')}`,'quotes'):''}
      ${ADM.can(NAV_PERM.quotes)?kpi(B.orders.length,'订单',Object.keys(sums).map(c=>ADM.money(c,sums[c])).join(' · ')||'还没有订单','quotes:orders'):''}${ADM.can(NAV_PERM.crm)?kpi(B.leads.length,'客户',`已入库 ${B.leads.filter(l=>l.in_crm).length} · 待确认 ${((B.inbox||{}).leads_pending||[]).length}`,'crm'):''}
      ${ADM.can(NAV_PERM.docs)?kpi(B.docs.length,'技术资料',`待审批 ${((B.inbox||{}).docs_pending||[]).length}`,'docs'):''}</div>`],
    ['pipe',`<div class="adm-card"><h4>报价进度</h4><div class="adm-pipe">${QS.map(k=>`<div style="flex:${Math.max(cnt(k),.35)}" class="p-${k}"><b>${cnt(k)}</b><span>${QL[k]}</span></div>`).join('')}</div>
      <small class="mut">另有：缺成本 ${cnt('missing_cost')} · 配置不通过 ${cnt('config_invalid')} · 共 ${B.quotes.length} 份</small></div>`],
    ['two',`<div class="adm-two"><div class="adm-card"><h4>待我处理<span class="sp"></span>${btn('全部待办','admGo','todo')}</h4>${mine.length?mine.slice(0,5).map(todoRow).join(''):ADM.empty('现在没有需要你处理的事')}</div>
      <div class="adm-card"><h4>系统状态</h4><div class="adm-dots">${dot(h.ok,'API')}${dot(h.db==='ok','数据库')}${dot(h.redis==='ok','Redis')}${dot(!!B.ws,'实时推送')}</div>
        ${ADM.kv([['ERP 物料',`${s.total??'—'} 个${s.missing_cost?` · <b class="bad">缺成本 ${s.missing_cost}</b>`:''}`],['汇率基准日',esc(s.fx_as_of||'—')],['官网产品库',B.catalog.length+' 款']])}
        <h4 style="margin-top:12px">最近动态</h4>${B.events.length?`<ul class="adm-evs">${B.events.slice(0,6).map(e=>`<li data-notr>${esc(e.message)}</li>`).join('')}</ul>`:'<small class="mut">打开页面之后发生的事件会显示在这里</small>'}</div></div>`]];};

function toHash(){if(!ADM.open){if(location.hash.startsWith('#adm'))history.replaceState(null,'',location.pathname+location.search);return;}
  const h='#adm/'+ADM.view+(ADM.sel[ADM.view]?'/'+ADM.sel[ADM.view]:'');if(location.hash!==h)history.replaceState(null,'',h);}
function fromHash(){const m=location.hash.match(/^#adm\/(\w+)(?:\/(\w+))?/);if(!m)return false;ADM.view=NAV.some(n=>n[0]===m[1])?m[1]:'overview';if(m[2])ADM.sel[ADM.view]=isNaN(+m[2])?m[2]:+m[2];return true;}
let root=null;
function shell(){if(root)return root;root=document.createElement('div');root.id='adm';root.hidden=true;
  root.innerHTML=`<div class="adm-scrim" data-act="admNavToggle"></div><aside class="adm-nav"><div class="adm-brand"><b>系统后台</b><span class="tag tg-f">实时系统</span></div><nav></nav><span class="sp"></span><div class="adm-user"></div></aside>
    <section class="adm-main"><header class="adm-head"><button class="ghost adm-burger" data-act="admNavToggle" aria-label="导航">☰</button><h3></h3><span class="sp"></span><span class="adm-err bad"></span><button class="ghost" data-act="admRefresh" title="刷新数据">↻ 刷新</button><button class="ghost" data-act="admClose" aria-label="关闭">✕</button></header><div class="adm-body"></div></section>`;
  document.body.append(root);
  root.addEventListener('input',e=>{const k=e.target.dataset.admQ;if(k){ADM.q[k]=e.target.value;ADM.render();}});
  return root;}
ADM.render=()=>{
  const r=shell();if(ADM.open&&!B.tok){ADM.open=false;if(ADM.showAuth)ADM.showAuth();}
  r.hidden=!ADM.open;toHash();if(!ADM.open)return;
  if(AG.open){AG.open=false;AG.render();}if(window.RC&&RC.open){RC.open=false;RC.render();}if(window.GA&&GA.open){GA.open=false;GA.render();}
  const me=B.me||{},td=ADM.todos().filter(t=>ADM.can(t.perm)).length,pend=(ADM.users||[]).filter(u=>u.status==='pending_approval').length;
  const badge={todo:td,users:ADM.can('can_manage_users')?pend:0};
  setHTML(r.querySelector('.adm-nav nav'),NAV.filter(([k])=>!NAV_PERM[k]||ADM.can(NAV_PERM[k])).map(([k,l,ic])=>`<button class="${ADM.view===k?'on':''}" data-act="admGo" data-v="${k}"><i>${ic}</i><span>${l}</span>${badge[k]?`<em>${badge[k]}</em>`:''}</button>`).join(''));
  setHTML(r.querySelector('.adm-user'),`<button data-act="admGo" data-v="me"><b data-notr>${esc(me.display_name||me.sub||'')}</b>${ADM.roleTag(me.role)}</button><button class="ghost sm" data-act="admLogout">退出</button>`);
  setText(r.querySelector('.adm-head h3'),(NAV.find(n=>n[0]===ADM.view)||NAV[0])[1]);setText(r.querySelector('.adm-err'),ADM.err||'');
  const fn=ADM.views[ADM.view]||ADM.views.overview,body=r.querySelector('.adm-body');
  if(body._v!==ADM.view){body._v=ADM.view;body._k=null;body.scrollTop=0;body.classList.remove('in');void body.offsetWidth;body.classList.add('in');}
  AG.blocks(body,fn());
};
/* 管理员数据（账号、操作记录）与权限表：进入后台时读取一次，之后随操作刷新 */
ADM.reload=async()=>{try{if(!B.me)await refreshData();ADM.roles=await api('/auth/roles');const tasks=[];if(ADM.auditUI)tasks.push(ADM.auditUI.loadMy());if(ADM.can('can_manage_users')){tasks.push(Promise.all([api('/users'),api('/auth/audit-logs'),api('/erp/users/status').catch(()=>null)]).then(([u,a,g])=>{ADM.users=u;ADM.audit=a;ADM.gz=g;}));if(ADM.auditUI)tasks.push(ADM.auditUI.load());}if(tasks.length)await Promise.all(tasks);ADM.err='';}catch(e){ADM.err=e.message;}};
ADM.openAt=async(view,id)=>{if(!B.tok){if(ADM.showAuth)ADM.showAuth();return;}
  ADM.open=true;if(view)ADM.view=view;if(id!=null)ADM.sel[ADM.view]=id;if(S.modal)closeModal();S.sel=null;ADM.render();await ADM.reload();ADM.render();};
[AG,window.RC,window.GA,window.PPT].forEach(M=>{if(!M||!M.openAt)return;const o=M.openAt;M.openAt=(...a)=>{if(ADM.open){ADM.open=false;ADM.render();}return o(...a);};});
Object.assign(A,{
  async realOpen(){if(!B.tok){if(ADM.showAuth)ADM.showAuth();return;}ADM.openAt(ADM.view);refreshData().then(()=>ADM.render());},
  admGo(v){shell().classList.remove('navopen');const [view,id]=String(v).split(':');ADM.q[view]='';if(view==='quotes'&&id==='orders'){ADM.tab.quotes='orders';ADM.openAt('quotes');return;}ADM.openAt(view,id==null?undefined:(isNaN(+id)?id:+id));},
  admClose(){ADM.open=false;ADM.render();},
  admNavToggle(){shell().classList.toggle('navopen');},
  async admRefresh(){await refreshData();await ADM.reload();ADM.render();toast('已刷新');},
  admFilter(v){const [view,k]=v.split(':');ADM.f[view]=k||'';ADM.render();},
  admTab(v){const [view,k]=v.split(':');ADM.tab[view]=k;ADM.sel[view]=null;if(view==='users'&&ADM.pm){ADM.pm.uUid=null;ADM.pm.uDraft=null;ADM.pm.uCountries=null;}ADM.render();},
  admSel(v){const [view,id]=v.split(':');ADM.sel[view]=ADM.sel[view]==id?null:(isNaN(+id)?id:+id);ADM.render();
    if(ADM.sel[view]&&innerWidth<=980){const d=shell().querySelector('.adm-drawer');if(d)d.scrollIntoView({block:'start',behavior:'smooth'});}}, /* 窄屏：详情在列表上方，选中后滚到详情 */
  admCanvas(v){const [id,node]=String(v).split(':');ADM.open=false;ADM.render();if(S.scene!=='lead'){S.scene='lead';build();}const sc=S.scenes.lead,i=sc.flows.findIndex(f=>f.realLead&&f.realLead.id===+id);if(i<0)return toast('这位客户不在画布当前列表里');sc.fi=i;S.sel=node||'crm';}
});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&ADM.open&&!S.modal&&!/INPUT|TEXTAREA|SELECT/.test(e.target.tagName)){ADM.open=false;ADM.render();}});
window.addEventListener('hashchange',()=>{if(fromHash())ADM.openAt(ADM.view);});
setTimeout(function boot(){if(fromHash()){if(B.tok)ADM.openAt(ADM.view);else if(ADM.showAuth)ADM.showAuth();}},700);
})();
