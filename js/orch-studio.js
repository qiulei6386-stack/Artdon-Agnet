/* Soulighting AI Workflow Center · js/orch-studio.js — 多 Agent 调度、实时监控与统一模型中心控制器 */
'use strict';
(function(){
const SAPI=window.__slApi,UI=window.__orchUI,BR=window.__orchBridge,SR=window.__orchSourcing,QTW=window.__orchQuote,EM=window.__orchEmail,FU=window.__orchFollowup,OD=window.__orchOrder,QQW=window.__orchQuick,VIZ=window.__orchViz;
if(!SAPI||!UI)return;
const {B,api}=SAPI;

const ST={
  open:false,tab:'tasks',busy:false,q:'',bucket:'all',agentFilter:'',buckets:{},flowKey:'sourcing_quote_followup_flow',custDraft:'',inputDraft:'',
  agents:[],policies:[],providers:[],flows:{},stats:{},tasks:[],taskDet:null,nodeStep:null,
  selAgent:'orchestrator',agentDraft:null,isNewAgent:false,promptVers:[],testRes:null,poll:null,
};
let modal=null;

function ensureModal(){
  if(modal)return modal;
  modal=document.createElement('div');modal.id='orchModal';modal.hidden=true;
  modal.innerHTML='<div id="orchBox" role="dialog" aria-label="Agent 调度与统一模型中心"></div>';
  document.body.appendChild(modal);
  modal.addEventListener('click',e=>{if(e.target===modal)close();else onClick(e);});
  modal.addEventListener('input',onInput);
  modal.addEventListener('change',onChange);
  modal.addEventListener('dragover',e=>{if(ST.open&&ST.tab==='quick'&&e.dataTransfer&&[...e.dataTransfer.types].includes('Files')){e.preventDefault();const z=modal.querySelector('.qq-shots');if(z)z.classList.add('over');}});
  modal.addEventListener('dragleave',e=>{const z=modal.querySelector('.qq-shots');if(z&&!modal.contains(e.relatedTarget))z.classList.remove('over');});
  modal.addEventListener('drop',e=>{if(!ST.open||ST.tab!=='quick'||!QQW)return;e.preventDefault();const z=modal.querySelector('.qq-shots');if(z)z.classList.remove('over');QQW.onDrop(e,render);});
  return modal;
}

async function loadAll(silent){
  if(!B.tok)return;
  try{
    const qs=new URLSearchParams({bucket:ST.bucket||'all',limit:'50'});
    if(ST.q)qs.set('q',ST.q);
    if(ST.agentFilter)qs.set('agent_key',ST.agentFilter);
    const [ov,tk]=await Promise.all([api('/orch/overview'),api(`/orch/tasks-center?${qs}`)]);
    ST.agents=ov.agents||[];ST.policies=ov.policies||[];ST.providers=ov.providers||[];
    ST.flows=ov.flows||{};ST.stats=ov.stats||{};ST.tasks=tk.tasks||[];ST.buckets=tk.buckets||{};
    if(!ST.agentDraft&&!ST.isNewAgent){
      const cur=ST.agents.find(a=>a.agent_key===ST.selAgent)||ST.agents[0];
      if(cur){ST.selAgent=cur.agent_key;ST.agentDraft={...cur,prompt_note:''};}
    }
    const curId=(ST.taskDet&&ST.taskDet.id)||(ST.tasks[0]&&ST.tasks[0].id);
    if(curId)ST.taskDet=await api(`/orch/tasks/${curId}`).catch(()=>ST.taskDet);
    if(ST.selAgent&&ST.tab==='agents')loadPrompts(ST.selAgent);
    if(ST.tab==='monitor'&&VIZ)VIZ.load(render,{force:true});
  }catch(e){if(!silent)toast(e.message);}
  render();syncPoll();
}

async function loadPrompts(key){
  try{const r=await api(`/orch/agents/${encodeURIComponent(key)}/prompts`);ST.promptVers=r.versions||[];if(ST.open&&ST.tab==='agents')render();}
  catch(_){}
}

function syncPoll(){
  const live=ST.open&&(ST.tasks.some(t=>t.status==='running'||t.status==='queued')||(ST.taskDet&&['running','queued'].includes(ST.taskDet.status)));
  const needPoll=live&&(!VIZ||!document.hidden);
  if(needPoll&&!ST.poll)ST.poll=setInterval(()=>{if(ST.open&&B.tok)loadAll(true);},3500);
  else if(!needPoll&&ST.poll){clearInterval(ST.poll);ST.poll=null;}
}

function open(tab){
  ensureModal();ST.open=true;if(tab)ST.tab=tab;
  modal.hidden=false;render();
  if(B.tok){
    loadAll(false);
    if(VIZ)VIZ.connectStream(()=>loadAll(true),()=>render());
  }else toast('请先登录工作台');
}
function close(){if(modal)modal.hidden=true;ST.open=false;syncPoll();if(VIZ)VIZ.disconnectStream();}

function render(){
  if(!modal||!ST.open)return;
  const box=$('#orchBox');if(!box)return;
  const rd=(ST.stats&&ST.stats.redis)||{};
  const isLight=document.documentElement.dataset.theme==='light';
  const tabs=[
    ['quick','⚡ 快速报价'],['monitor','📡 实时监控与费用'],['tasks',`🧩 任务中心 (${ST.buckets.all??ST.tasks.length})`],
    ['sourcing','🎯 智能选型与对比'],['quote','💰 报价与校验'],['email','📧 邮件与发送'],
    ['followup','💬 回复与跟进'],['order','📦 订单留存与导入'],['agents',`🤖 Agent 与提示词 (${ST.agents.length})`],['bridge','🌉 广州联通'],
  ];
  box.innerHTML=`
    <div class="or-hd">
      <h2>🤖 多 Agent 调度中心</h2>
      <div class="or-tabs">${tabs.map(([k,t])=>`<button class="${ST.tab===k?'on':''}" data-or="tab:${k}">${t}</button>`).join('')}</div>
      <span class="or-pill${rd.ok?'':' bad'}">${rd.ok?'Redis 已连通':'Redis 异常'}</span>
      <span class="sp"></span>
      <button class="sm" data-or="toggleTheme" title="切换深色/浅色主题">${isLight?'🌙 深色':'☀️ 浅色'}</button>
      <button class="sm" data-or="refresh">↻ 刷新</button>
      <button class="ghost" data-or="close" aria-label="关闭">✕</button>
    </div>
    <div class="or-body">${ST.tab==='quick'&&QQW?QQW.render(ST,render):ST.tab==='monitor'&&VIZ?VIZ.render(ST,render):ST.tab==='tasks'?UI.renderTasksTab(ST):ST.tab==='sourcing'&&SR?SR.render(ST,render,()=>loadAll(true)):ST.tab==='quote'&&QTW?QTW.render(ST,render,()=>loadAll(true)):ST.tab==='email'&&EM?EM.render(ST,render):ST.tab==='followup'&&FU?FU.render(ST,render):ST.tab==='order'&&OD?OD.render(ST,render):ST.tab==='agents'?UI.renderAgentsTab(ST):ST.tab==='bridge'&&BR?BR.render(render):''}</div>`;
  if(ST.tab==='bridge'&&BR)BR.hydrateThumbs(box);
  if(ST.tab==='sourcing'&&SR)SR.hydrateThumbs(box);
  if(ST.tab==='quote'&&QTW)QTW.hydrateThumbs(box);
}

function onInput(e){
  const t=e.target;if(!t)return;
  if(t.id==='orCust')ST.custDraft=t.value;
  else if(t.id==='orInput')ST.inputDraft=t.value;
  else if(t.id==='orQ'){ST.q=t.value;clearTimeout(t._tm);t._tm=setTimeout(()=>loadAll(true),300);}
  else if(BR&&t.id&&t.id.startsWith('br'))BR.onInput(t);
  else if(SR&&((t.id&&t.id.startsWith('src'))||(t.dataset&&(t.dataset.sed||t.dataset.sadd))))SR.onInput(t);
  else if(QTW&&((t.id&&t.id.startsWith('qt'))||(t.dataset&&(t.dataset.qf||t.dataset.ql))))QTW.onInput(t);
  else if(EM&&((t.id&&t.id.startsWith('em'))||(t.dataset&&t.dataset.emf)))EM.onInput(t);
  else if(FU&&(t.dataset&&(t.dataset.fuf||t.dataset.fua)))FU.onInput(t);
  else if(OD&&(t.dataset&&(t.dataset.odp||t.dataset.odc)))OD.onInput(t);
  else if(QQW&&((t.id==='qqFileInp')||(t.dataset&&(t.dataset.qqf||t.dataset.qqm||t.dataset.qqh||t.dataset.qql||t.dataset.qqcb||t.dataset.qqe))))QQW.onInput(t);
  else if(t.dataset&&t.dataset.ag&&ST.agentDraft){ST.agentDraft[t.dataset.ag]=t.type==='checkbox'?t.checked:t.value;}
}

function onChange(e){
  const t=e.target;if(!t)return;
  if(t.id==='orFlow')ST.flowKey=t.value;
  else if(t.id==='orAgFilt'){ST.agentFilter=t.value;loadAll(true);}
  else if(VIZ&&t.dataset&&t.dataset.vzf)VIZ.onFilter(t,render);
  else if(t.id==='srcTaskSel'&&SR)SR.onInput(t);
  else if(t.id==='qtTaskSel'&&QTW)QTW.onInput(t);
  else if(EM&&((t.id&&t.id.startsWith('em'))||(t.dataset&&t.dataset.emf))){EM.onChange(t);if(t.dataset&&t.dataset.emf==='delivery_mode')render();}
  else if(FU&&(t.dataset&&(t.dataset.fuf||t.dataset.fua)))FU.onChange(t);
  else if(OD&&(t.dataset&&(t.dataset.odp||t.dataset.odc)))OD.onChange(t);
  else if(QQW&&((t.id==='qqFileInp')||(t.dataset&&(t.dataset.qqf||t.dataset.qqm||t.dataset.qqh||t.dataset.qql||t.dataset.qqcb||t.dataset.qqe))))QQW.onChange(t,render);
  else if(t.dataset&&t.dataset.qf&&QTW)QTW.onInput(t);
  else if(t.dataset&&t.dataset.src&&t.dataset.src.startsWith('toggleSel:')&&SR){SR.onClick(t.dataset.src,t,render);}
  else if(t.dataset&&t.dataset.ag&&ST.agentDraft){
    const k=t.dataset.ag;
    ST.agentDraft[k]=t.type==='checkbox'?t.checked:t.value;
    if(k==='primary_provider'){ST.agentDraft.primary_model='';render();}
    else if(k==='fallback_provider'){ST.agentDraft.fallback_model='';render();}
  }
}

async function switchTask(tid){
  ST.tab='tasks';ST.nodeStep=null;
  if(tid)ST.taskDet=await api(`/orch/tasks/${tid}`).catch(()=>ST.taskDet);
  render();
}

async function onClick(e){
  const vz=e.target.closest('[data-vz]');
  if(vz&&VIZ){e.preventDefault();VIZ.onClick(vz.dataset.vz,ST,render,switchTask);return;}
  const qq=e.target.closest('[data-qq]');if(qq&&QQW){QQW.onClick(qq.dataset.qq,render);return;}
  const od=e.target.closest('[data-od]');if(od&&OD){OD.onClick(od.dataset.od,render);return;}
  const fu=e.target.closest('[data-fu]');if(fu&&FU){FU.onClick(fu.dataset.fu,render);return;}
  const em=e.target.closest('[data-em]');if(em&&EM){EM.onClick(em.dataset.em,render);return;}
  const qt=e.target.closest('[data-qt]');if(qt&&QTW){QTW.onClick(qt.dataset.qt,render);return;}
  const sr=e.target.closest('[data-src]');if(sr&&SR){if(!sr.dataset.src.startsWith('toggleSel:'))SR.onClick(sr.dataset.src,sr,render);return;}
  const br=e.target.closest('[data-br]');if(br&&BR){BR.onClick(br.dataset.br,render);return;}
  const b=e.target.closest('[data-or]');if(!b)return;
  const v=b.dataset.or;
  if(v==='close')return close();
  if(v==='toggleTheme'){const nxt=document.documentElement.dataset.theme==='light'?'dark':'light';document.documentElement.dataset.theme=nxt;try{localStorage.setItem('sl_theme',nxt);}catch(_){}return render();}
  if(v==='refresh'){await loadAll(false);if(ST.tab==='quick'&&QQW)QQW.load(ST,render,{force:true});if(ST.tab==='monitor'&&VIZ)VIZ.load(render,{force:true});if(ST.tab==='bridge'&&BR)BR.loadOverview(render);if(ST.tab==='sourcing'&&SR)SR.loadTask(SR.getTaskId()||(ST.taskDet&&ST.taskDet.id),render,()=>loadAll(true));if(ST.tab==='quote'&&QTW)QTW.loadTask(QTW.getTaskId()||(ST.taskDet&&ST.taskDet.id),render,()=>loadAll(true));if(ST.tab==='email'&&EM)EM.load(ST,render,{force:true});if(ST.tab==='followup'&&FU)FU.load(ST,render,{force:true});if(ST.tab==='order'&&OD)OD.load(ST,render,{force:true});return toast('已刷新调度中心');}
  if(v.startsWith('bucket:')){ST.bucket=v.slice(7);return loadAll(true);}
  if(v.startsWith('goto-email:')){ST.tab='email';if(EM)EM.openForQuote(+v.slice(11),ST,render);render();return;}
  if(v.startsWith('openSourcing:')){ST.tab='sourcing';if(SR)SR.loadTask(+v.slice(13),render,()=>loadAll(true));render();return;}
  if(v.startsWith('openQuote:')){ST.tab='quote';if(QTW)QTW.loadTask(+v.slice(10),render,()=>loadAll(true));render();return;}
  if(v.startsWith('tab:')){ST.tab=v.slice(4);if(ST.tab==='quick'&&QQW)QQW.load(ST,render,{force:false});if(ST.tab==='monitor'&&VIZ)VIZ.load(render,{force:false});if(ST.tab==='agents'&&ST.selAgent)loadPrompts(ST.selAgent);if(ST.tab==='bridge'&&BR&&!BR.hasData())BR.loadOverview(render);if(ST.tab==='sourcing'&&SR){const tid=SR.getTaskId()||(ST.taskDet&&ST.taskDet.id)||(ST.tasks[0]&&ST.tasks[0].id);if(tid)SR.loadTask(tid,render,()=>loadAll(true));}if(ST.tab==='quote'&&QTW){const tid=QTW.getTaskId()||(ST.taskDet&&ST.taskDet.id)||(ST.tasks[0]&&ST.tasks[0].id);if(tid)QTW.loadTask(tid,render,()=>loadAll(true));}if(ST.tab==='email'&&EM)EM.load(ST,render,{force:false});if(ST.tab==='followup'&&FU)FU.load(ST,render,{force:false});if(ST.tab==='order'&&OD)OD.load(ST,render,{force:false});render();return;}
  if(v.startsWith('selNode:')){ST.nodeStep=+v.slice(8);render();return;}
  if(v.startsWith('selAgent:')){ST.isNewAgent=false;ST.selAgent=v.slice(9);const cur=ST.agents.find(a=>a.agent_key===ST.selAgent);ST.agentDraft=cur?{...cur,prompt_note:''}:null;loadPrompts(ST.selAgent);render();return;}
  if(v==='newAgent'){ST.isNewAgent=true;ST.agentDraft={agent_key:'',name:'',role_desc:'',enabled:true,modality:'text',complexity:'medium',primary_provider:'openai',primary_model:'',fallback_provider:'gemini',fallback_model:'',system_prompt:'',prompt_note:'新建 Agent',timeout_s:45,max_retries:1,max_tokens:2048,daily_budget_usd:5,priority:50,api_scopes_str:'workflow:read',trigger_modes_str:'manual, api',require_human_approval:false};render();return;}

  ST.busy=true;render();
  try{
    if(v.startsWith('selTask:')){ST.taskDet=await api(`/orch/tasks/${+v.slice(8)}`);ST.nodeStep=null;}
    else if(v==='createTask'){if(!ST.inputDraft.trim())throw new Error('请先输入客户需求或指令');ST.taskDet=await api('/orch/tasks',{method:'POST',json:{input_text:ST.inputDraft,customer_name:ST.custDraft,flow_key:ST.flowKey}});ST.nodeStep=null;toast('任务已入队并开始调度');await loadAll(true);}
    else if(v.startsWith('pauseTask:')){ST.taskDet=await api(`/orch/tasks/${+v.slice(10)}/pause`,{method:'POST'});toast('任务已暂停');await loadAll(true);}
    else if(v.startsWith('resumeTask:')){ST.taskDet=await api(`/orch/tasks/${+v.slice(11)}/resume`,{method:'POST'});toast('任务已恢复执行');await loadAll(true);}
    else if(v.startsWith('cancelTask:')){ST.taskDet=await api(`/orch/tasks/${+v.slice(11)}/cancel`,{method:'POST'});toast('任务已取消');await loadAll(true);}
    else if(v.startsWith('approveNode:')){const[,tid,st]=v.split(':');ST.taskDet=await api(`/orch/tasks/${tid}/nodes/${st}/approve`,{method:'POST',json:{}});toast(`节点 #${st} 已审核通过`);await loadAll(true);}
    else if(v.startsWith('retryNode:')){const[,tid,st]=v.split(':');ST.taskDet=await api(`/orch/tasks/${tid}/nodes/${st}/retry`,{method:'POST'});toast(`已从节点 #${st} 重试执行`);await loadAll(true);}
    else if(v==='saveAgent'){
      const d={...ST.agentDraft};if(!d||!d.agent_key.trim())throw new Error('请填写 Agent Key');
      if(typeof d.api_scopes_str==='string')d.api_scopes_json=d.api_scopes_str.split(',').map(s=>s.trim()).filter(Boolean);
      if(typeof d.trigger_modes_str==='string')d.trigger_modes_json=d.trigger_modes_str.split(',').map(s=>s.trim()).filter(Boolean);
      await api(ST.isNewAgent?'/orch/agents':`/orch/agents/${encodeURIComponent(d.agent_key)}`,{method:ST.isNewAgent?'POST':'PUT',json:d});
      ST.isNewAgent=false;ST.selAgent=d.agent_key;ST.agentDraft=null;toast('Agent 配置与提示词版本已保存');await loadAll(false);
    }
    else if(v.startsWith('rollbackPrompt:')){
      const[,ak,ver]=v.split(':');
      await api(`/orch/agents/${encodeURIComponent(ak)}/prompts/${ver}/rollback`,{method:'POST'});
      ST.agentDraft=null;toast(`已安全回滚至 v${ver}（生成新版本，历史任务不受影响）`);await loadAll(false);
    }
    else if(v==='runModelTest'){const ag=($('#orTestAg')&&$('#orTestAg').value)||'orchestrator';ST.testRes=await api('/orch/model-test',{method:'POST',json:{agent_key:ag}});await loadAll(true);}
    else if(v.startsWith('savePol:')){const pk=v.slice(8),tr=modal.querySelector(`tr[data-pol="${pk}"]`),body={};tr.querySelectorAll('[data-pf]').forEach(inp=>{body[inp.dataset.pf]=+inp.value;});await api(`/orch/policies/${encodeURIComponent(pk)}`,{method:'PUT',json:body});toast(`策略 ${pk} 已保存`);await loadAll(true);}
  }catch(err){toast(err.message);}
  finally{ST.busy=false;render();syncPoll();}
}

document.addEventListener('keydown',e=>{if(e.key==='Escape'&&ST.open&&!S.modal)close();});
document.addEventListener('paste',e=>{if(ST.open&&ST.tab==='quick'&&QQW)QQW.onPaste(e,render);});
function openQuickWithFiles(files,note){open('quick');if(QQW)QQW.ingestFiles(files,note,render);}
async function openSourcingFor(promptText,customerName){
  open('tasks');
  ST.flowKey='sourcing_match_flow';ST.inputDraft=String(promptText||'').trim();ST.custDraft=String(customerName||'').trim();
  ST.busy=true;render();
  try{
    ST.taskDet=await api('/orch/tasks',{method:'POST',json:{input_text:ST.inputDraft,customer_name:ST.custDraft,flow_key:ST.flowKey}});
    ST.nodeStep=null;toast('已创建第三方智能选型报价任务');await loadAll(true);
  }catch(err){toast(err.message);}finally{ST.busy=false;render();syncPoll();}
}
window.ORCH={open,close,openQuickWithFiles,openSourcingFor};
Object.assign(A,{orchOpen:tab=>open(tab)});
})();
