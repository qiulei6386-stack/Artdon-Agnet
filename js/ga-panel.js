/* Soulighting AI Workflow Center · js/ga-panel.js — 画布节点「GPT 通用 Agent」：派单（目标 + 文件 + 来源）、任务进度与产物、各节点的「交给 GPT」与回传记录 */
'use strict';
(function(){
const SAPI=window.__slApi,GA=window.GA;if(!SAPI||!GA)return;
const {B,api}=SAPI;
const HAND={src:'客户搜寻',enr:'深度背调',crm:'审阅入库',out:'营销触达',quo:'报价草稿',ds:'Data Sheet 合成',lib:'产品资料库'};
GA.HAND=HAND;
const P=GA.panel={tasks:null,hand:{},att:[],src:null,at:0,busy:false};
async function load(force){
  if(!B.tok||(!force&&Date.now()-P.at<3000))return;P.at=Date.now();
  try{P.tasks=await api('/agent/tasks?source_kind=canvas');
    const ids=P.tasks.filter(t=>['queued','running'].includes(t.status)||!GA.tasks[t.id]).slice(0,6).map(t=>t.id);await Promise.all(ids.map(id=>GA.loadTask(id)));
    const hs=await api('/agent/handoffs');P.hand={};hs.forEach(h=>{const n=(h.target_json||{}).node||'';(P.hand[n]=P.hand[n]||[]).push(h);});
    sync();}catch(e){P.err=e.message;}
}
/* 画布节点状态：有任务运行 → 处理中；最近一单部分完成 / 失败 → 等待处理；否则就绪 */
function sync(){const sc=S.scenes&&S.scenes.lead,n=sc&&sc.agg&&sc.agg.gpt;if(!n||!P.tasks)return;
  const run=P.tasks.filter(t=>['queued','running'].includes(t.status)).length,last=P.tasks[0];
  Object.assign(n,run?{status:'running',label:`运行中 ${run} 单`,progress:.5}:last&&['partial','needs_input'].includes(last.status)?{status:'wait',label:last.status==='partial'?'部分完成':'等你补资料',progress:1}
    :last&&last.status==='failed'?{status:'failed',label:'最近一单失败',progress:1}:{status:'done',label:P.tasks.length?`已交付 ${P.tasks.filter(t=>t.status==='succeeded').length} 单`:'就绪',progress:1});}
setInterval(()=>{if(B.tok&&(S.sel==='gpt'||(P.tasks||[]).some(t=>['queued','running'].includes(t.status))))load();},1500);
setTimeout(()=>load(true),1500);

function srcBox(){const s=P.src;
  return s?`<div class="ga-srcb">来源：<b>${esc(s.label)}</b>${s.lead_name?` · <span data-notr>${esc(s.lead_name)}</span>`:''}${(s.refs||[]).length?` · 带上记录 ${s.refs.map(r=>esc(r.label)).join('、')}`:''}<span class="sp"></span><button class="ghost sm" data-act="gpSrcClear">✕</button></div>`
    :'<div class="mut ga-srcb">来源：画布直接派单（也可以在其他节点的标题栏点「交给 GPT」带上记录）</div>';}
function taskRow(t){const d=GA.tasks[t.id],r=d&&d.task.result_json||{};
  return `<div class="ga-pt"><div class="ag-h">${GA.tst(t.status)}<b>#${t.id}</b><span class="mut" data-notr>${esc(t.goal.slice(0,60))}</span><span class="sp"></span>${btn('详情','gaTask',t.id)}</div>
    ${d&&['queued','running'].includes(t.status)?`<div class="ga-steps">${d.steps.map(s=>`<span class="ga-step s-${s.status}">${esc(GA.TOOLS[s.tool]||s.tool)}</span>`).join('')}</div>`:''}
    ${(r.deliverables||[]).length?GA.deliverables(d.task,r.deliverables):''}${t.summary?`<small class="mut">${esc(t.summary)}</small>`:''}</div>`;}
SAPI.gaPanel=function(){
  load();
  const live=(P.tasks||[]).filter(t=>['queued','running'].includes(t.status));
  const top=live.length?`<div class="hero h-run"><div class="ht">GPT Agent 正在执行 ${live.length} 单</div><div class="hd">后台运行：关掉工作区或刷新页面都不影响；完成后产物会出现在下方</div><div class="hbar"><i></i></div></div>`
    :`<div class="hero h-idle"><div class="ht">GPT 通用 Agent</div><div class="hd">把图片、规格书、方案或表格交给它：去背、查官网核对、写英文方案、起草沟通，结果带版本和来源。发送与审批仍走原有流程。</div><div class="acts">${btn('打开 GPT Agent','gaOpen','chat',1)}${btn('能力矩阵','gaOpen','caps')}</div></div>`;
  const form=`<div class="ps"><h4>派单</h4><textarea id="gpGoal" rows="3" placeholder="例如：去掉图片背景，查品牌官网核对型号，把卖点写成英文方案，附一段 WhatsApp 草稿"></textarea>
    <input id="gpCons" placeholder="限制（可选）：例如 不改价格；英文；不超过 150 词">
    <div class="acts"><button class="sm" data-act="gpPick">📎 选择文件</button><button class="sm" data-act="gpSamples">载入本地测试素材</button><span class="sp"></span><button class="sm pri" data-act="gpSend">派给 GPT Agent</button></div>
    <input type="file" id="gpFile" multiple hidden accept=".pdf,.docx,.txt,.csv,.xlsx,.jpg,.jpeg,.png,.webp"></div>`;
  const att=P.att.length?`<div class="ga-att">${P.att.map((f,i)=>`<span class="ga-fc">${f.mime.startsWith('image/')?GA.img(f.id):'📄'}<small data-notr>${esc(f.name)}</small><button class="ghost sm" data-act="gpUnatt" data-v="${i}">✕</button></span>`).join('')}</div>`:'';
  const list=`<div class="ps"><h4>画布派出的任务</h4>${P.tasks==null?'<div class="note">读取中…</div>':P.tasks.length?P.tasks.slice(0,8).map(taskRow).join(''):'<div class="note">还没有任务</div>'}</div>`;
  return [['gp-hero',top],['gp-src',srcBox()],['gp-form',form],['gp-att',att],['gp-list',list],['gp-err',P.err?`<div class="bad">${esc(P.err)}</div>`:'']];
};
/* 其他节点工作区末尾：GPT 回传到这个节点的产物（只是交接文件，不会发送或写 CRM） */
GA.handBox=id=>{const l=P.hand[id];if(!l||!l.length)return null;
  return ['ga-hand-'+id,`<div class="ps"><h4>GPT Agent 回传（${l.length}）</h4>${l.slice(0,5).map(h=>`<div class="ga-pt"><div class="ag-h"><b>任务 #${h.task_id}</b><span class="mut" data-notr>${esc(h.goal.slice(0,50))}</span><span class="sp"></span>${btn('查看','gaTask',h.task_id)}</div>
    <div class="ga-fs">${h.file_ids.map(fid=>`<button class="ghost sm" data-act="gaDl" data-v="${fid}">${esc((GA.files[fid]||{}).name||'文件 #'+fid)}</button>`).join('')}</div></div>`).join('')}</div>`];};
const orig=SAPI.panel;
SAPI.panel=function(id,c,w){
  if(id==='gpt')return SAPI.gaPanel();
  const r=orig?orig(id,c,w):null;const hb=GA.handBox(id);return r&&hb?r.concat([hb]):r;
};
document.addEventListener('change',e=>{if(e.target.id==='gpFile'){addFiles([...e.target.files]);e.target.value='';}});
async function addFiles(list){for(const f of list){try{P.att.push(await GA.upload(f));}catch(e){toast(e.message);}}}
Object.assign(A,{
  gaHand(id){const sc=S.scenes.lead,f=sc&&sc.flows[sc.fi],l=f&&f.realLead;
    const refs=l&&l.id&&['enr','crm','out','quo'].includes(id)?[{type:'lead',id:l.id,label:'客户 '+l.name}]:[];
    const rs=l&&((B.rsStates||{})[String(l.id)]||{}).report_id;if(rs&&id==='enr')refs.push({type:'research_report',id:rs,label:'背调报告 #'+rs});
    P.src={node:id,label:HAND[id]||id,lead_id:l&&l.id,lead_name:l&&l.name,refs};
    if(S.scene!=='lead'){S.scene='lead';build();}S.sel='gpt';toast('已带上「'+P.src.label+'」的记录，写好目标后派单');},
  gpSrcClear(){P.src=null;},
  gpPick(){document.getElementById('gpFile').click();},
  gpUnatt(i){P.att.splice(+i,1);},
  async gpSamples(){try{(await api('/agent/dev/samples',{method:'POST'})).forEach(f=>{GA.files[f.id]=f;if(/photo|spec/.test(f.name))P.att.push(f);});toast('已附上灯具照片和规格书（本地测试素材）');}catch(e){toast(e.message);}},
  async gpSend(){const g=document.getElementById('gpGoal'),goal=g.value.trim();if(!goal)return toast('请写明目标');if(P.busy)return;P.busy=true;
    const s=P.src||{node:'gpt',label:'画布'},cons=document.getElementById('gpCons').value.trim();
    try{const r=await api('/agent/tasks',{method:'POST',json:{goal,input_file_ids:P.att.map(f=>f.id),record_refs:s.refs||[],
        source:{kind:'canvas',node:s.node,label:s.label,lead_id:s.lead_id||null,lead_name:s.lead_name||''},constraints:cons?{note:cons}:{}}});
      toast(r.duplicate?`同样的任务已存在：#${r.task_id}`:`已派单：任务 #${r.task_id}`);g.value='';P.att=[];P.src=null;await load(true);}
    catch(e){toast(e.message);}finally{P.busy=false;}}
});
})();
