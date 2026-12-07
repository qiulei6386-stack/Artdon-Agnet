/* Soulighting AI Workflow Center · js/agent-core.js — 客户搜索 Agent 工作区：状态、数据加载、地址栏定位、局部刷新（保留编辑中的配置、筛选与滚动位置） */
'use strict';
(function(){
const SAPI=window.__slApi;if(!SAPI)return;
const {B,api}=SAPI;
/* 唯一状态：tab=plans|channels|timeline|run；数据按需加载，编辑草稿与筛选只在这里，刷新数据不会覆盖 */
const AG=window.AG={open:false,tab:'plans',runId:null,planId:null,hitId:null,draft:null,draftVer:0,confirm:null,filters:{range:'14',ahead:'2',country:'',channel:'',plan:'',trigger:'',status:''},
  data:{meta:null,plans:[],presets:[],channels:[],timeline:[],runs:{},history:{}},back:null,busy:{},loadedAt:0,resFilter:'all'};
const CH_ZH={web:'网页',linkedin:'LinkedIn',instagram:'Instagram',youtube:'YouTube'};
const ST_ZH={queued:'排队中',running:'运行中',done:'完成',partial:'部分成功',failed:'失败',missed:'错过执行',planned:'预计',interrupted:'中断',
  ok:'成功',zero:'成功 · 零结果',quota:'配额不足',unauthorized:'授权不足',not_configured:'未配置',not_connected:'未接入'};
const ST_CLS={queued:'i',running:'m',done:'f',partial:'i',failed:'x',missed:'u',planned:'u',interrupted:'i',ok:'f',zero:'u',quota:'x',unauthorized:'x',not_configured:'u',not_connected:'u'};
const TRIG_ZH={manual:'手动',schedule:'定时',retry:'重试',import:'人工导入',legacy:'历史未记录','历史未记录':'历史未记录'};
const OUT_ZH={new:'新增待确认',existing:'已有客户',pending_review:'待人工确认',unverified:'未核验',skipped:'跳过',irrelevant:'不相关',pending:'处理中'};
const OUT_CLS={new:'f',existing:'m',pending_review:'i',unverified:'u',skipped:'u',irrelevant:'u',pending:'m'};
const KIND_ZH={company_site:'公司官网',trade_show:'展会名录',association:'行业协会',directory:'经销商名录',linkedin_company:'LinkedIn 企业页',instagram_profile:'Instagram 商业主页',youtube_channel:'YouTube 频道',youtube_video:'YouTube 视频'};
const st=(s)=>tag(ST_CLS[s]||'u',ST_ZH[s]||s);
const fmtIn=(iso,tz)=>{if(!iso)return '—';try{return new Intl.DateTimeFormat('sv-SE',{timeZone:tz||'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'}).format(new Date(iso));}catch(_){return iso;}};
const when=w=>w?`<span data-notr>${esc(w.local)}</span> <small class="mut">当地（${esc(w.local_tz)}）· 北京 ${esc(w.bjt)}</small>`:'<span class="mut">—</span>';
const dur=s=>s==null?'—':s<60?`${Math.round(s)} 秒`:`${Math.floor(s/60)} 分 ${Math.round(s%60)} 秒`;
const NR='<span class="mut">历史未记录</span>';
Object.assign(AG,{CH_ZH,ST_ZH,TRIG_ZH,OUT_ZH,OUT_CLS,KIND_ZH,st,when,dur,fmtIn,NR});

/* —— 数据 —— */
async function load(what){
  const d=AG.data;
  try{
    if(what.includes('meta')&&!d.meta)d.meta=await api('/discovery/meta');
    const jobs=[];
    if(what.includes('plans'))jobs.push(api('/discovery/campaigns').then(x=>d.plans=x),api('/discovery/presets').then(x=>d.presets=x));
    if(what.includes('channels'))jobs.push(api('/discovery/channels').then(x=>d.channels=x));
    if(what.includes('timeline')){const f=AG.filters,from=new Date(Date.now()-(+f.range)*864e5).toISOString(),to=new Date(Date.now()+(+f.ahead)*864e5).toISOString();
      const qs=new URLSearchParams({date_from:from,date_to:to,country:f.country,channel:f.channel,plan_id:f.plan,trigger:f.trigger,status:f.status});
      jobs.push(api('/discovery/timeline?'+qs).then(x=>d.timeline=x));}
    if(what.includes('run')&&AG.runId)jobs.push(api('/discovery/runs/'+AG.runId).then(x=>d.runs[AG.runId]=x));
    await Promise.all(jobs);AG.err='';
  }catch(e){AG.err=e.message;}
  AG.loadedAt=Date.now();render();
}
AG.load=load;
const need=()=>AG.tab==='plans'?['meta','plans']:AG.tab==='channels'?['meta','channels','plans']:AG.tab==='timeline'?['meta','timeline','plans']:['meta','run','plans'];
AG.refresh=()=>load(need());

/* —— 地址栏：#agent/run/12 刷新后回到同一次运行 —— */
function toHash(){if(!AG.open){if(location.hash.startsWith('#agent'))history.replaceState(null,'',location.pathname+location.search);return;}
  const h='#agent/'+AG.tab+(AG.tab==='run'&&AG.runId?'/'+AG.runId:AG.tab==='plans'&&AG.planId?'/'+AG.planId:'');if(location.hash!==h)history.replaceState(null,'',h);}
function fromHash(){const m=location.hash.match(/^#agent\/(\w+)(?:\/(\d+))?/);if(!m)return false;
  AG.open=true;AG.tab=['plans','channels','timeline','run'].includes(m[1])?m[1]:'plans';if(m[1]==='run')AG.runId=+m[2]||null;if(m[1]==='plans')AG.planId=+m[2]||null;return true;}

/* —— 外壳 —— */
let root=null;
function shell(){
  if(root)return root;
  root=document.createElement('div');root.id='agent';root.hidden=true;
  root.innerHTML=`<div class="ag-top"><b>客户搜索 Agent</b><span class="tag tg-f">实时系统</span><nav class="seg ag-tabs"></nav><span class="sp"></span><span class="ag-err bad"></span><button class="ghost" data-act="agRefresh" title="刷新">↻</button><button class="ghost" data-act="agClose" aria-label="关闭">✕</button></div><div class="ag-body"></div>`;
  document.body.append(root);return root;
}
/* 分块写入：只有内容变化的块会被替换；每个块保留自己的滚动位置 */
function blocks(el,secs){
  const keys=secs.map(s=>s[0]).join('|');
  if(el._k!==keys){el._k=keys;el.innerHTML=secs.map(s=>`<div class="ag-b" data-k="${esc(s[0])}"></div>`).join('');el._c=[...el.children];}
  secs.forEach((s,i)=>setHTML(el._c[i],s[1]));
}
AG.blocks=blocks;
function render(){
  const r=shell();r.hidden=!AG.open;toHash();if(!AG.open)return;
  const tabs=[['plans','搜索计划'],['channels','渠道'],['timeline','时间线'],['run',AG.runId?`搜索结果 · 运行 #${AG.runId}`:'搜索结果']];
  setHTML(r.querySelector('.ag-tabs'),tabs.map(([k,l])=>`<button class="${AG.tab===k?'on':''}" data-act="agTab" data-v="${k}">${l}</button>`).join(''));
  setText(r.querySelector('.ag-err'),AG.err?('读取失败：'+AG.err):'');
  const V=AG.views||{},fn=V[AG.tab];
  blocks(r.querySelector('.ag-body'),fn?fn():[['x','<div class="note">加载中…</div>']]);
}
AG.render=render;

/* —— 自动刷新：工作区打开且有运行中的任务时每 3 秒；收到实时事件时立即（防抖） —— */
let poll=null,evT=null;
function tick(){if(!AG.open||!B.tok)return;const run=AG.data.runs[AG.runId];
  const live=(AG.tab==='run'&&run&&['queued','running'].includes(run.status))||(AG.tab==='timeline'&&AG.data.timeline.some(t=>['queued','running'].includes(t.status)));
  if(live)AG.refresh();}
SAPI.onEvent=ev=>{if(!AG.open||!ev||ev.entity_type!=='discovery')return;clearTimeout(evT);evT=setTimeout(AG.refresh,300);};

/* —— 打开与跳转（画布、客户详情都从这里进来，直接定位到某个计划或某次运行） —— */
AG.openAt=(tab,id,hit)=>{AG.open=true;if(window.RC&&RC.open){RC.open=false;RC.render();}AG.tab=tab;if(tab==='run'){AG.runId=+id;AG.hitId=hit?+hit:null;}if(tab==='plans')AG.planId=id?+id:null;
  if(S.modal)closeModal();render();if(!poll)poll=setInterval(tick,3000);return AG.refresh().then(()=>{if(tab==='plans'&&AG.planId&&A.agPlanFocus)A.agPlanFocus();});};
Object.assign(A,{
  agOpen(v){const [t,id,hit]=String(v||'plans').split(':');if(id==='new'){AG.openAt('plans').then(()=>A.agNew());return;}AG.openAt(t||'plans',id,hit);},
  agClose(){AG.open=false;render();},
  agTab(v){AG.tab=v;if(v!=='plans')AG.confirm=null;render();AG.refresh();},
  agRefresh(){AG.refresh();toast('已刷新');},
  agRun(id){AG.openAt('run',id);},
  /* 从结果打开客户：记住来自哪次运行，客户详情里可以一键回到这里 */
  agLead(v){const [lead,run,hit]=String(v).split(':');AG.back={runId:+run,hitId:+hit||null,scroll:(root&&root.querySelector('.ag-body').scrollTop)||0};AG.open=false;render();
    const sc=S.scenes.lead;if(S.scene!=='lead'){S.scene='lead';build();}const i=sc.flows.findIndex(f=>f.realLead&&f.realLead.id===+lead);
    if(i>=0){sc.fi=i;S.sel='crm';}else toast('该客户不在当前列表（可能已标记不跟进），请在左侧筛选');},
  agBack(){const b=AG.back;if(!b)return;AG.openAt('run',b.runId,b.hitId);requestAnimationFrame(()=>{const el=root&&root.querySelector('.ag-body');if(el)el.scrollTop=b.scroll;});}
});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&AG.open&&!S.modal){AG.open=false;render();}},true);
/* 登录后才可用；地址栏带 #agent 时直接打开对应视图 */
window.addEventListener('hashchange',()=>{if(B.tok&&fromHash()){render();AG.refresh();if(!poll)poll=setInterval(tick,3000);}});
function boot(){if(!B.tok){setTimeout(boot,800);return;}if(fromHash()){render();AG.refresh();if(!poll)poll=setInterval(tick,3000);}}
setTimeout(boot,300);
})();
