/* Soulighting AI Workflow Center · js/api.js — 真实后端工作台桥接（仅 HTTPS/HTTP 启用，file:// 下保持静默） */
'use strict';
(function(){
if(!/^https?:$/.test(location.protocol))return;
const API='/api/v1';
const B={tok:localStorage.getItem('sl_jwt')||'',user:'',me:null,mfa:null,workflows:[],wfCatalog:null,users:null,audits:null,gzUserSync:null,tab:'status',busy:{},t0:{},enrLive:{},draft:{},ui:{},img:{},imgVer:0,dhist:{},dhistLoading:{},rs:{},rsLoading:{},runDet:{},runDetLoad:{},health:null,sync:null,settings:null,quotes:[],orders:[],leads:[],docs:[],inbox:null,provs:[],tasks:[],usage:[],campaigns:[],runs:[],catalog:[],ws:null,events:[]};
async function api(path,opt={}){
  const h=Object.assign({},opt.headers||{});
  if(B.tok)h.Authorization='Bearer '+B.tok;
  if(opt.json!==undefined){h['Content-Type']='application/json';opt.body=JSON.stringify(opt.json);}
  const r=await fetch(API+path,Object.assign({},opt,{headers:h}));
  if(r.status===401&&B.tok&&!/^\/auth\/(login|register|2fa)/.test(path)){B.tok='';B.me=null;localStorage.removeItem('sl_jwt');if(window.ADM&&ADM.onLogout)ADM.onLogout();}
  const j=await r.json().catch(()=>({}));
  if(!r.ok)throw new Error(j.detail||('HTTP '+r.status));
  return j;
}
let wsTimer=null;
const rr=()=>{if(S.modal==='real')renderReal();if(window.ADM&&ADM.open)ADM.render();}; /* 只有系统后台弹窗开着时才重画它；节点工作区由主渲染循环自动更新 */
function connectWS(){
  if(B.ws||!B.tok)return;
  try{const proto=location.protocol==='https:'?'wss:':'ws:';
    const ws=new WebSocket(proto+'//'+location.host+'/ws/events');B.ws=ws;
    ws.onmessage=ev=>{try{const d=JSON.parse(ev.data);B.events.unshift(d);B.events=B.events.slice(0,20);
      if(typeof S!=='undefined'&&S.log){S.log.push({t:S.anim||S.clock||0,sc:d.scene||'lead',f:'',fl:'实时系统',id:d.entity_type==='discovery'?'src':d.entity_type==='research'?'enr':'crm',type:d.event_type==='fail'?'fail':d.event_type==='done'?'done':d.event_type==='rev'?'rev':'run',text:d.message});if(S.log.length>200)S.log.shift();}
      if(d.entity_type==='research'&&/^\d+$/.test(String(d.entity_id||''))){
        const lid=String(d.entity_id);B.enrLive=B.enrLive||{};
        if(d.event_type==='run'){
          const p=d.payload||{},prev=B.enrLive[lid]||{};
          B.enrLive[lid]=Object.assign({},prev,{lead_id:+lid,name:p.name||prev.name||'',step:p.step||prev.step||1,total_steps:p.total_steps||6,stage_short:p.stage_short||prev.stage_short||'背调中',stage:p.stage||d.message||prev.stage||'',pct:typeof p.pct==='number'?p.pct:(prev.pct||10),started_at:p.started_at||prev.started_at||d.created_at,updated_at:p.updated_at||d.created_at});
        }else if(d.event_type==='done'||d.event_type==='fail'){delete B.enrLive[lid];}
        if(window.__slApi&&window.__slApi.syncCanvasFromReal)window.__slApi.syncCanvasFromReal();
      }
      if(window.__slApi&&window.__slApi.onEvent)window.__slApi.onEvent(d);
      rr();clearTimeout(wsTimer);wsTimer=setTimeout(()=>refreshData().then(rr),400);
    }catch(_){}};
    ws.onclose=()=>{B.ws=null;if(B.tok)setTimeout(connectWS,5000);};
  }catch(_){}
}
async function refreshData(){
  const hP=fetch(API+'/health').then(r=>r.json()).catch(()=>({ok:false}));
  if(!B.tok){B.health=await hP;return injectBtn();}
  B.dhistLoading={};B.rsLoading={};B.runDetLoad={};
  try{
    const wfP=api('/workflows').catch(()=>null);
    wfP.then(l=>{if(l){B.workflows=l;if(window.WF&&window.WF.applyServerWorkflows)window.WF.applyServerWorkflows();}});
    const [h,me]=await Promise.all([hP,api('/auth/me').catch(()=>null)]);
    B.health=h;if(!me||!B.tok)return injectBtn();
    B.me=me;B.user=me.sub||me.username||'';connectWS();
    const p=me.perms||{},has=(...ks)=>me.role==='super_admin'||ks.some(k=>!!p[k]);
    const opt=(ok,path,fb)=>ok?api(path).catch(()=>fb):Promise.resolve(fb);
    const canDisc=has('view_discovery','can_run_discovery','agent_discovery_plan');
    const canLead=has('view_crm','view_discovery','agent_crm_edit','can_onboard_crm');
    const canRes=has('view_research','can_run_research');
    const canQt=has('view_quotation','agent_quote_create','agent_quote_submit','can_approve_quote');
    const canOrd=has('view_order','agent_order_prepare','agent_order_handoff','view_quotation');
    const canDoc=has('view_docs_wf','agent_doc_upload','agent_doc_approve');
    const canSys=has('view_system','can_manage_llm');
    const canCat=has('view_sourcing','view_quotation','view_discovery','view_system','can_manage_llm');
    const [sync,quotes,orders,leads,docs,inbox,provs,tasks,usage,campaigns,runs,catalog,settings,wfs,wfCat,rsStates,enrAct]=await Promise.all([
      opt(canSys||canQt,'/erp/sync-status',null),opt(canQt,'/quotes',[]),opt(canOrd,'/orders',[]),opt(canLead,'/leads',[]),opt(canDoc,'/docs',[]),
      api('/inbox').catch(()=>({leads_pending:[],quotes_pending:[],docs_pending:[],replies_pending:[]})),
      opt(canSys,'/llm/providers',[]),opt(canSys,'/llm/tasks',[]),opt(canSys,'/llm/usage',[]),
      opt(canDisc,'/discovery/campaigns',[]),opt(canDisc,'/discovery/runs',[]),opt(canCat,'/catalog/products',[]),
      opt(canDisc,'/discovery/settings',null),wfP,api('/workflows/catalog').catch(()=>null),
      opt(canRes,'/research/lead-states',{}),opt(canRes,'/research/active',{active:{}})
    ]);
    Object.assign(B,{sync,quotes,orders,leads,docs,inbox,provs,tasks,usage,campaigns,runs,catalog,settings,workflows:wfs||B.workflows||[],wfCatalog:wfCat,rsStates,enrLive:(enrAct&&enrAct.active)||{}});
    if(window.__slApi&&window.__slApi.syncCanvasFromReal)window.__slApi.syncCanvasFromReal();
    if(window.WF&&window.WF.applyServerWorkflows)window.WF.applyServerWorkflows();
  }catch(_){}
  injectBtn();
}
function injectBtn(){
  const c=$('#conn');if(!c)return;const h=B.health;
  c.textContent=B.tok?('已连接 · '+(B.user||'admin')):(h&&h.ok?'未登录':'后端未连接');c.className='conn'+(B.tok?' on':'');
  const me=B.me,p=(me&&me.perms)||{},has=(...ks)=>!me||me.role==='super_admin'||ks.some(k=>!!p[k]);
  const show=(id,ok)=>{const el=document.getElementById(id);if(el)el.hidden=!ok;};
  show('bSearch',has('view_discovery','can_run_discovery','agent_discovery_plan'));
  show('bQuote',has('view_quotation','agent_quote_create','agent_quote_submit','can_approve_quote'));
  show('bTimeline',has('view_discovery','view_crm','agent_crm_edit','can_onboard_crm'));
  show('bReview',has('view_crm','view_discovery','can_onboard_crm','view_research'));
  show('bOrch',has('view_orchestrator','agent_orch_run','agent_orch_approve','agent_orch_config'));
  show('dock',has('view_quotation','agent_quote_create'));
}
function tabBtns(){
  if(window.__slApi&&window.__slApi.customTabs)return window.__slApi.customTabs();
  return [['status','状态与登录'],['quote','报价与订单'],['crm','客户与待办'],['doc','技术资料'],['llm','服务端模型']].map(([k,l])=>
    `<button class="${B.tab===k?'on':''}" data-act="realTab" data-v="${k}">${l}</button>`).join('');
}
function viewStatus(){
  const h=B.health||{};
  const hLine=`API: ${h.ok?'正常':'未连接'} · DB: ${h.db||'—'} · Redis: ${h.redis||'—'}`;
  const s=B.sync||{};
  const loginBox=window.__slApi&&window.__slApi.renderAuthBox?window.__slApi.renderAuthBox()
    :(B.tok?`<div class="warnbox">已登录：<b>${esc(B.user||'admin')}</b> &nbsp;<button data-act="realLogout">退出</button></div>`:`<div class="grid2"><label class="fl">账号<input id="ra-u" value="admin"></label><label class="fl">密码<input id="ra-p" type="password"></label></div><div style="margin-top:8px">${btn('登录工作台','realLogin',null,1)}</div>`);
  const evHtml=B.events.length?B.events.slice(0,8).map(e=>`<tr><td>${esc(e.scene)}</td><td>${esc(e.message)}</td></tr>`).join(''):'<tr><td colspan="2" class="mut">暂无实时推送事件</td></tr>';
  return `${loginBox}<h5>系统健康与广州同步状态</h5><div class="note">${esc(hLine)}<br>ERP 物料数：${s.total??'—'}（缺成本：${s.missing_cost??'—'}） · 汇率基准日：${esc(s.fx_as_of||'—')} · 官网产品库：${B.catalog.length} 款</div>
    <h5>实时 WebSocket 事件</h5><table class="t">${evHtml}</table>`;
}
function viewQuote(){
  if(!B.tok)return '<div class="warnbox">请先在「状态与登录」登录。</div>';
  const rows=B.quotes.slice(0,12).map(q=>{
    let op='';
    if(q.status==='missing_cost')op=btn('补录 ACC-HC-02','realFillCost',q.id,1);
    else if(q.status==='draft')op=btn('提交审批','realQAct','submit:'+q.id,1);
    else if(q.status==='pending_approval')op=btn('通过','realQAct','approve:'+q.id,1)+btn('退回','realQAct','reject:'+q.id);
    else if(q.status==='approved_sent')op=btn('确认下单','realQAct','confirm:'+q.id,1);
    const pdf=q.pdf_path?`<button data-act="realPdf" data-v="q:${q.id}">PDF</button>`:'';
    return `<tr><td><b>${esc(q.qid)}</b> v${q.version}</td><td>${esc(q.customer)}</td><td>${esc(q.product)} ${q.power}W×${q.qty}</td><td>${q.total_price!=null?esc(q.currency+' '+q.total_price):'—'}</td><td>${tag(q.status==='confirmed'||q.status==='approved_sent'?'f':q.status==='missing_cost'||q.status==='pending_approval'?'i':'u',esc(q.status))}</td><td>${op}${pdf}</td></tr>`;
  }).join('');
  const ords=B.orders.slice(0,6).map(o=>`<tr><td><b>${esc(o.oid)}</b></td><td>${esc(o.customer)}</td><td>${esc(o.currency+' '+o.total_price)}</td><td>${esc(o.status)}</td></tr>`).join('');
  return `<h5>真实指令报价</h5><div style="display:flex;gap:8px;margin-bottom:8px"><input id="ra-cmd" value="给 Mestar Lighting 做报价：20W 导轨射灯，CREE 芯片，Tridonic 电源，500 套，美元报价。">${btn('解析并创建报价','realCreateQuote',null,1)}</div>
    <table class="t"><tr><th>编号</th><th>客户</th><th>配置</th><th>总价</th><th>状态</th><th>操作</th></tr>${rows||'<tr><td colspan="6" class="mut">暂无真实报价</td></tr>'}</table>
    <h5>真实订单（幂等防重）</h5><table class="t"><tr><th>订单号</th><th>客户</th><th>金额</th><th>状态</th></tr>${ords||'<tr><td colspan="4" class="mut">暂无订单</td></tr>'}</table>`;
}
function viewCRM(){
  if(!B.tok)return '<div class="warnbox">请先在「状态与登录」登录。</div>';
  const crmList=B.leads.filter(l=>l.in_crm),pendList=B.leads.filter(l=>!l.in_crm&&l.status!=='dropped');
  const gzTag=l=>l.gz_sync_status==='synced'?tag('f',`广州 ${l.gz_customer_code}${l.gz_owner_name?' ('+l.gz_owner_name+')':''}`):l.gz_sync_status==='linked_existing'?tag('m',`广州已有 ${l.gz_customer_code}`):l.gz_sync_status==='failed'?`${tag('x','同步失败')} ${btn('重试','realSyncGz',l.id)}`:tag('i','同步广州中');
  const crmRows=crmList.map(l=>`<tr><td><b>${esc(l.name)}</b></td><td>${esc(l.domain||l.email||l.phone)}</td><td>${gzTag(l)}</td><td>${btn('查看背调','discViewResearch',l.id)} ${btn('开发信','discPreview',l.id,1)}</td></tr>`).join('');
  const pendRows=pendList.map(l=>`<tr><td><b>${esc(l.name)}</b></td><td>${esc(l.domain||l.email||l.phone)}</td><td>${esc(l.research_status||'pending')}</td><td>${btn('审阅并入库','discReview',l.id,1)}</td></tr>`).join('');
  return `<h5>新增线索（域名/邮箱/电话自动去重）</h5><div class="grid3"><input id="rl-name" placeholder="公司名称"><input id="rl-dom" placeholder="域名如 acme.example"><input id="rl-mail" placeholder="邮箱"></div>
    <div style="margin:6px 0">${btn('录入并去重校验','realAddLead',null,1)}</div>
    <h5>已入库正式 CRM 客户（${crmList.length} 家 · 自动同步广州 CRM · 归属审核入库账号）</h5>
    <table class="t"><tr><th>公司</th><th>标识</th><th>广州 CRM 状态</th><th>操作</th></tr>${crmRows||'<tr><td colspan="4" class="mut">暂无已入库客户</td></tr>'}</table>
    <h5>待审阅入库线索（${pendList.length} 家）</h5>
    <table class="t"><tr><th>公司</th><th>标识</th><th>背调状态</th><th>操作</th></tr>${pendRows||'<tr><td colspan="4" class="mut">暂无待审阅线索</td></tr>'}</table>`;
}
function viewDoc(){
  if(!B.tok)return '<div class="warnbox">请先在「状态与登录」登录。</div>';
  const rows=B.docs.slice(0,10).map(d=>`<tr><td>#${d.id} <b>${esc(d.model_code)}</b> v${d.version}</td><td>${esc(d.filename)}</td><td>渲染:${esc(d.render_status)} / CAD:${esc(d.cad_status)}</td><td>${esc(d.approval_status)}</td><td>${d.ds_status==='ready'&&d.approval_status==='pending'?btn('审批通过','realDocOk',d.id,1):''}${d.pdf_path?`<button data-act="realPdf" data-v="d:${d.id}">Data Sheet PDF</button>`:''}</td></tr>`).join('');
  return `<h5>上传真实 STEP / CAD 文件</h5><div style="display:flex;gap:8px;align-items:center;margin-bottom:8px"><input id="rd-model" value="TL-20" style="max-width:110px"><input id="rd-file" type="file" accept=".step,.stp,.igs,.iges,.stl">${btn('上传并入队','realUploadDoc',null,1)}</div>
    <table class="t"><tr><th>型号</th><th>文件</th><th>分支状态</th><th>审批</th><th>操作</th></tr>${rows||'<tr><td colspan="5" class="mut">暂无技术资料任务</td></tr>'}</table>`;
}
function viewLLM(){
  if(!B.tok)return '<div class="warnbox">请先在「状态与登录」登录。</div>';
  const rows=B.provs.map(p=>`<tr><td><b>${esc(p.display_name)}</b></td><td>${p.has_key?tag('f','服务端已配置'):tag('u','未配置')}</td><td><input id="rk-${p.provider}" type="password" placeholder="输入新密钥以更新"></td><td>${btn('保存','realSaveKey',p.provider,1)} ${btn('测试','realTestKey',p.provider)}</td></tr>`).join('');
  const trows=B.tasks.map(t=>`<tr><td><b>${esc(t.task_name)}</b></td><td>${tag(t.mode==='real'?'f':'u',t.mode==='real'?'真实调用':'演示')}</td><td>${esc(t.provider)}</td><td>${btn(t.mode==='real'?'切回演示':'启用真实','realTaskMode',`${t.task_key}:${t.mode==='real'?'demo':'real'}:${t.provider}`,t.mode!=='real')}</td></tr>`).join('');
  const urows=B.usage.slice(0,8).map(u=>`<tr><td>${esc(u.task_key)}</td><td>${esc(u.provider)}/${esc(u.model)}</td><td>${u.latency_ms} ms</td><td>${u.ok?tag('f','成功'):tag('x',esc(u.error))}</td></tr>`).join('');
  return `<div class="warnbox">密钥仅保存在东京服务器 PostgreSQL 中，浏览器不会保存或回显。</div>
    <table class="t"><tr><th>提供方</th><th>状态</th><th>更新 API Key</th><th>操作</th></tr>${rows}</table>
    <h5>服务端任务路由</h5><table class="t"><tr><th>任务</th><th>当前模式</th><th>默认提供方</th><th>切换</th></tr>${trows}</table>
    <h5>最近调用审计</h5><table class="t"><tr><th>任务</th><th>模型</th><th>耗时</th><th>结果</th></tr>${urows||'<tr><td colspan="4" class="mut">暂无调用记录</td></tr>'}</table>`;
}
const VIEWS={status:viewStatus,quote:viewQuote,crm:viewCRM,doc:viewDoc,llm:viewLLM};
function renderReal(){
  const fn=VIEWS[B.tab]||viewStatus;
  const body=`<div class="tabs">${tabBtns()}</div>`+fn();
  showModal('real','系统后台 · raxlio.com',body,btn('刷新数据','realRefresh'),true);
  const h=$('#modal header .demo');if(h){h.className='tag tg-f';h.textContent='真实后端';}
}
async function openPdf(kind,id){
  const r=await fetch(`${API}/${kind==='q'?'quotes':'docs'}/${id}/pdf`,{headers:{Authorization:'Bearer '+B.tok}});
  if(!r.ok)return toast('PDF 下载失败');
  const url=URL.createObjectURL(await r.blob());window.open(url,'_blank');
}
window.__slApi={API,B,VIEWS,api,refreshData,renderReal,rr,injectBtn,openPdf};
Object.assign(A,{
  async realOpen(){await refreshData();renderReal();},
  realTab(v){B.tab=v;renderReal();},
  async realRefresh(){await refreshData();rr();toast('已刷新数据');},
  async realLogin(){if(window.__slApi&&window.__slApi.doLogin)return window.__slApi.doLogin();try{const res=await api('/auth/login',{method:'POST',json:{username:$('#ra-u').value.trim(),password:$('#ra-p').value}});
    B.tok=res.token;localStorage.setItem('sl_jwt',B.tok);await refreshData();closeModal();toast('登录成功');}catch(e){toast(e.message);}},
  realLogout(){B.tok='';B.user='';B.me=null;B.mfa=null;B.workflows=[];B.users=null;B.tab='status';localStorage.removeItem('sl_jwt');injectBtn();if(window.WF)WF.resetBar();renderReal();},
  async realCreateQuote(){try{const cmd=$('#ra-cmd').value.trim();const pr=await api('/quotes/parse',{method:'POST',json:{command:cmd}});const p=pr.parsed;
    if(!p.customer||!p.product||!p.power||!p.chip||!p.driver||!p.qty||!p.currency)return toast('指令缺少必要字段');
    await api('/quotes',{method:'POST',json:Object.assign({margin:0.28,source_command:cmd,parsed_by:pr.parsed_by},p)});await refreshData();rr();toast('已创建真实报价');}catch(e){toast(e.message);}},
  async realFillCost(id){const val=prompt('请输入物料 ACC-HC-02 核实成本（USD）：','0.85');if(!val||!(+val>0))return;
    try{await api('/erp/materials/manual',{method:'POST',json:{sku:'ACC-HC-02',name:'蜂窝防眩网',unit_cost_usd:+val}});
      await api(`/quotes/${id}`,{method:'PATCH',json:{}});await refreshData();rr();toast('成本已补录并重算报价');}catch(e){toast(e.message);}},
  async realQAct(v){const [act,id]=v.split(':');try{
    if(act==='reject'){const reason=prompt('退回原因：','利润率偏低')||'请调整';await api(`/quotes/${id}/reject`,{method:'POST',json:{reason}});}
    else await api(`/quotes/${id}/${act}`,{method:'POST',json:{}});
    await refreshData();rr();toast('操作成功');}catch(e){toast(e.message);}},
  async realAddLead(){try{const r=await api('/leads',{method:'POST',json:{name:$('#rl-name').value.trim()||'Test Co.',domain:$('#rl-dom').value.trim(),email:$('#rl-mail').value.trim()}});
    await refreshData();rr();toast(r.deduped?'命中去重规则：已关联既有客户':'新线索已入待确认队列');}catch(e){toast(e.message);}},
  async realUploadDoc(){const f=$('#rd-file').files[0];if(!f)return toast('请选择 .step/.stp/.igs/.stl 文件');
    const fd=new FormData();fd.append('file',f);fd.append('model_code',$('#rd-model').value.trim()||'TL-20');
    try{await api('/docs/upload',{method:'POST',body:fd});await refreshData();rr();toast('模型已上传并加入队列');}catch(e){toast(e.message);}},
  async realDocOk(id){try{await api(`/docs/${id}/approve`,{method:'POST'});await refreshData();rr();toast('资料已审批并生成 Data Sheet PDF');}catch(e){toast(e.message);}},
  async realSaveKey(p){const k=$(`#rk-${p}`)?$(`#rk-${p}`).value.trim():'',m=$(`#rm-${p}`)?$(`#rm-${p}`).value.trim():'';if(!k&&!m)return toast('请先输入默认模型或新密钥');
    const json={};if(k)json.api_key=k;if(m)json.default_model=m;
    try{await api(`/llm/providers/${p}`,{method:'PUT',json});await refreshData();rr();toast('模型与密钥设置已保存至服务器');}catch(e){toast(e.message);}},
  async realTestKey(p){try{const r=await api(`/llm/providers/${p}/test`,{method:'POST'});await refreshData();rr();toast(`连接成功（${r.count} 个模型）`);}catch(e){toast(e.message);}},
  async realTaskMode(v){const [k,m,p]=v.split(':');try{await api(`/llm/tasks/${k}`,{method:'PUT',json:{mode:m,provider:p}});await refreshData();rr();toast('任务路由已更新');}catch(e){toast(e.message);}},
  realPdf(v){const [k,id]=v.split(':');openPdf(k,id);}
});
injectBtn();
})();
