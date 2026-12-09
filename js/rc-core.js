/* Soulighting AI Workflow Center · js/rc-core.js — 背调中心：状态、数据、地址栏定位（#rc/…）、未读数量入口、实时刷新 */
'use strict';
(function(){
const SAPI=window.__slApi,AG=window.AG;if(!SAPI||!AG)return;
const {B,api}=SAPI;
const RC=window.RC={open:false,tab:'list',reportId:null,leadId:null,taskId:null,sel:new Set(),last:null,unread:0,
  filters:{view:'unread',country:'',min_score:'',strength:'',state:'',date_from:'',date_to:''},tl:{date_from:'',market:'',status:'',source:''},
  data:{list:[],countries:[],reports:{},tasks:[],lead:{},settings:null}};
const REC={follow:['f','建议跟进'],verify:['i','先核验主体'],hold:['u','暂缓'],mismatch:['x','初筛可能误判']};
const STR={strong:['f','证据充分'],medium:['i','证据一般'],weak:['x','证据薄弱']};
const PDF={ready:['f','PDF 就绪'],pending:['m','PDF 生成中'],failed:['x','PDF 失败']};
const TASK={queued:['m','排队中'],running:['m','运行中'],done:['f','完成'],partial:['i','部分完成'],failed:['x','失败']};
const t2=(m,k)=>{const v=m[k]||['u',k||'—'];return tag(v[0],v[1]);};
const at=iso=>iso?AG.fmtIn(iso,'Asia/Shanghai')+' 北京':'—';
Object.assign(RC,{REC,STR,PDF,TASK,t2,at});

async function load(what){
  const d=RC.data;
  try{
    const jobs=[];
    if(what.includes('list')){const qs=new URLSearchParams(Object.entries(RC.filters).filter(([,v])=>v!==''));jobs.push(api('/research/reports?'+qs).then(x=>{d.list=x.items;d.countries=x.countries;RC.unread=x.unread;}));}
    if(what.includes('report')&&RC.reportId)jobs.push(api(`/research/reports/${RC.reportId}`).then(x=>{d.reports[RC.reportId]=x;}));
    if(what.includes('tasks')){const qs=new URLSearchParams(Object.entries(RC.tl).filter(([,v])=>v!==''));jobs.push(api('/research/timeline/tasks?'+qs).then(x=>d.tasks=x));}
    if(what.includes('lead')&&RC.leadId)jobs.push(api(`/research/timeline/lead/${RC.leadId}`).then(x=>d.lead[RC.leadId]=x));
    if(!d.settings)jobs.push(api('/research/settings').then(x=>d.settings=x));
    await Promise.all(jobs);RC.err='';
  }catch(e){RC.err=e.message;}
  if(what.includes('report'))RC.count();
  render();
}
RC.load=load;
const need=()=>RC.tab==='list'?['list']:RC.tab==='report'?['report']:RC.tab==='tasks'?['tasks']:['lead'];
RC.refresh=()=>load(need());
/* 未读数量：顶栏按钮与画布入口共用 */
RC.count=async()=>{try{RC.unread=(await api('/research/unread-count')).unread;}catch(_){}paintBadge();};
function paintBadge(){
  let b=document.getElementById('bRc');
  if(!b){b=document.createElement('button');b.id='bRc';b.dataset.act='rcOpen';b.dataset.v='list';const w=document.getElementById('tmWork'),ib=document.getElementById('bInbox');if(w)w.appendChild(b);else ib.parentNode.insertBefore(b,ib);}
  b.hidden=!B.tok;setText(b,'🧾 未读背调 '+RC.unread);b.classList.toggle('has',RC.unread>0);
}
function toHash(){if(!RC.open){if(location.hash.startsWith('#rc'))history.replaceState(null,'',location.pathname+location.search);return;}
  const id=RC.tab==='report'?RC.reportId:RC.tab==='lead'?RC.leadId:null;const h='#rc/'+RC.tab+(id?'/'+id:'');if(location.hash!==h)history.replaceState(null,'',h);}
function fromHash(){const m=location.hash.match(/^#rc\/(\w+)(?:\/(\d+))?/);if(!m)return false;RC.open=true;RC.tab=['list','report','tasks','lead'].includes(m[1])?m[1]:'list';
  if(m[1]==='report')RC.reportId=+m[2]||null;if(m[1]==='lead')RC.leadId=+m[2]||null;return true;}
let root=null;
function shell(){if(root)return root;root=document.createElement('div');root.id='rcenter';root.hidden=true;
  root.innerHTML=`<div class="ag-top"><b>企业深度背调</b><span class="tag tg-f">实时系统</span><nav class="seg rc-tabs"></nav><span class="sp"></span><span class="ag-err bad"></span><button class="ghost" data-act="rcRefresh" title="刷新">↻</button><button class="ghost" data-act="rcClose" aria-label="关闭">✕</button></div><div class="ag-body"></div>`;
  document.body.append(root);return root;}
function render(){
  paintBadge();const r=shell();r.hidden=!RC.open;toHash();if(!RC.open)return;
  if(AG.open){AG.open=false;AG.render();}
  const rep=RC.data.reports[RC.reportId],lt=RC.data.lead[RC.leadId];
  const tabs=[['list',`背调列表（未读 ${RC.unread}）`],['report',rep?`报告 · ${esc(rep.lead.name)} v${rep.version}`:'报告'],['tasks','背调任务时间线'],['lead',lt&&lt.lead?`客户时间线 · ${esc(lt.lead.name)}`:'客户时间线']];
  setHTML(r.querySelector('.rc-tabs'),tabs.map(([k,l])=>`<button class="${RC.tab===k?'on':''}" data-act="rcTab" data-v="${k}" data-notr>${l}</button>`).join(''));
  setText(r.querySelector('.ag-err'),RC.err?'读取失败：'+RC.err:'');
  const fn=(RC.views||{})[RC.tab];AG.blocks(r.querySelector('.ag-body'),fn?fn():[['x','<div class="note">加载中…</div>']]);
}
RC.render=render;
let poll=null,evT=null;
const prev=SAPI.onEvent;
SAPI.onEvent=ev=>{if(prev)prev(ev);if(!ev||ev.entity_type!=='research')return;clearTimeout(evT);evT=setTimeout(()=>{RC.count();if(RC.open)RC.refresh();},400);};
RC.openAt=(tab,id)=>{RC.open=true;RC.tab=tab;if(tab==='report')RC.reportId=+id;if(tab==='lead')RC.leadId=+id;if(S.modal)closeModal();render();
  if(!poll)poll=setInterval(()=>{if(RC.open&&(RC.tab==='tasks'||RC.data.list.some(x=>x.pdf_status==='pending')))RC.refresh();},4000);return RC.refresh();};
async function openPdf(id){
  const w=window.open('','_blank');if(w)w.document.write('<p style="font:14px sans-serif;padding:20px">正在读取背调 PDF…</p>');
  try{const r=await fetch(`${SAPI.API}/research/reports/${id}/pdf`,{headers:{Authorization:'Bearer '+B.tok},cache:'no-store'});
    if(!r.ok){const j=await r.json().catch(()=>({}));if(w)w.close();return toast(j.detail||'PDF 获取失败');}
    const url=URL.createObjectURL(await r.blob());if(w)w.location.href=url;else{const a=document.createElement('a');a.href=url;a.download=`research_${id}.pdf`;a.click();}}
  catch(e){if(w)w.close();toast(e.message);}
}
Object.assign(A,{
  rcOpen(v){const [t,id]=String(v||'list').split(':');RC.openAt(t||'list',id);},
  rcClose(){RC.open=false;render();},
  rcTab(v){RC.tab=v;render();RC.refresh();},
  rcRefresh(){RC.refresh();toast('已刷新');},
  rcReport(id){RC.openAt('report',id);},
  rcLead(id){RC.openAt('lead',id);},
  rcBack(){const b=RC.back;RC.back=null;if(b&&b.reportId)RC.openAt('report',b.reportId);},
  rcPdf(id){openPdf(id);},
  async rcRetryPdf(id){try{const r=await api(`/research/reports/${id}/retry-pdf`,{method:'POST'});toast(r.pdf_status==='ready'?'PDF 已重新生成（没有重新搜索）':'PDF 仍未生成成功');RC.refresh();}catch(e){toast(e.message);}},
  async rcStart(v){const [lead,mode]=String(v).split(':');try{const r=await api('/research/tasks',{method:'POST',json:{lead_id:+lead,mode:mode||'manual'}});
    if(B.rsStates)B.rsStates[String(lead)]={...(B.rsStates[String(lead)]||{}),task_status:'running'};
    if(SAPI.syncCanvasFromReal)SAPI.syncCanvasFromReal();
    if(SAPI.refreshData)SAPI.refreshData();
    toast(`背调任务 #${r.task_id} 已排队，可关掉网页，后台继续运行`);RC.refresh();}catch(e){toast(e.message);}},
  async rcRetryTask(id){try{await api(`/research/tasks/${id}/retry`,{method:'POST'});toast('已重试：从未完成的步骤继续');RC.refresh();}catch(e){toast(e.message);}},
  async rcRescore(ids){const list=String(ids).split(',').map(Number).filter(Boolean);try{const r=await api('/research/screen',{method:'POST',json:{lead_ids:list}});
    toast(r.map(x=>`#${x.lead_id} ${x.score??x.error} 分${x.task_id?'（已自动建立背调）':''}`).join('；'));RC.refresh();}catch(e){toast(e.message);}},
  /* 打开 CRM 中的客户（画布审阅入库节点），并记住从哪份报告过来 */
  rcCrm(v){const [lead,rep]=String(v).split(':');RC.back={reportId:+rep};RC.open=false;render();
    const sc=S.scenes.lead;if(S.scene!=='lead'){S.scene='lead';build();}const i=sc.flows.findIndex(f=>f.realLead&&f.realLead.id===+lead);if(i>=0){sc.fi=i;S.sel='crm';}else toast('该客户不在当前列表');}
});
window.addEventListener('hashchange',()=>{if(B.tok&&fromHash()){render();RC.refresh();}});
function boot(){if(!B.tok){setTimeout(boot,800);return;}RC.count();if(fromHash()){render();RC.refresh();}}
setTimeout(boot,400);
})();
