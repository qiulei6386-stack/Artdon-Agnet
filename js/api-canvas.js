/* Soulighting AI Workflow Center · js/api-canvas.js — 把后端里的真实客户状态同步到画布；后端在干活的那一步显示为「处理中」，机器人与连线随之动起来 */
'use strict';
(function(){
const SAPI=window.__slApi;if(!SAPI)return;
const {B,refreshData}=SAPI;
let initialDone=false,bgPoll=null;
const BLANK={name:'暂无客户',country:'—',status:'none',in_crm:false,touch_count:0,id:0};
/* 正在执行的请求：key 形如 'out:12'（节点:客户）或 'src'。值是给用户看的状态文字 */
SAPI.setBusy=(key,label)=>{if(label)B.busy[key]=label;else delete B.busy[key];SAPI.syncCanvasFromReal();if(SAPI.injectBtn)SAPI.injectBtn();const c=$('#conn');if(c)c.classList.toggle('busy',Object.keys(B.busy).length>0);};
/* 处理中的节点没有真实进度可读：用「越走越慢、永远到不了头」的曲线表示仍在进行；tau 是预计耗时（秒） */
function running(n,key,label,tau,live){
  if(!B.t0[key])B.t0[key]=live&&live.started_at?(Date.parse(live.started_at)||Date.now()):Date.now();
  const realPct=live&&typeof live.pct==='number'?Math.max(0.05,Math.min(0.97,live.pct/100)):null;
  Object.assign(n,{status:'running',label,t0:B.t0[key],tau,realPct,liveStage:(live&&live.stage)||'',progress:realPct!=null?Math.max(n.progress||0,realPct):(n.progress||0)});
}
function mapLeadToFlow(sc,l){
  const rj=l.research_json||{},grade=rj.fit_grade||((l.profile_json||{}).fit_grade||{}).v||'';
  const f={id:'lead_'+l.id,label:l.name,realLead:l,grade,takeover:!!l.manual_takeover,nodes:{},
    data:{c:{name:l.name,country:l.country||'—',tz:l.tz_offset??7,src:l.source,unk:[],ids:[],msg:{ch:'email'}},prof:l.profile_json||{},
      p:{customer:l.name,product:'导轨射灯',power:20,chip:'CREE',driver:'Tridonic',acc:'无',qty:500,currency:'USD'},
      ext:{},miss:[],thread:[],margin:.28,manual:{},ver:1,auto:true,plan:{lang:'英语',time:'09:30',gap:3,max:3},touches:[],letter:'',aiNote:l.ai_note||''}};
  for(const nid of sc.order){const d=sc.defs[nid];if(d.kind==='res'||d.agg)continue;
    f.nodes[nid]={status:'idle',label:'',progress:0,attempt:1,err:'',fx:false,gate:!!d.gate,phase:'',timer:0};}
  const N=f.nodes,set=(id,status,label,progress)=>Object.assign(N[id],{status,label,progress:progress==null?1:progress});
  if(!l.id){set('enr','idle','等待客户',0);return f;}
  const ns=(B.rsStates||{})[String(l.id)]||{};  /* 新版企业深度背调优先；旧版背调字段作为历史兼容 */
  const rst=ns.task_status==='running'||ns.task_status==='queued'?'running':ns.report_id?'done':(l.research_status||'pending'),kE='enr:'+l.id,kC='crm:'+l.id,kO='out:'+l.id;
  /* 第 2 步 深度背调 */
  const liveE=(B.enrLive||{})[String(l.id)]||null;
  if(rst==='running'||B.busy[kE]||liveE)running(N.enr,kE,(liveE&&liveE.stage_short)||'深度背调中',35,liveE);
  else if(rst==='done'){N.enr.realPct=null;N.enr.liveStage='';set('enr','done','背调完成');}
  else if(rst==='failed'){N.enr.realPct=null;N.enr.liveStage='';set('enr','failed','');N.enr.err='深度背调失败，可重试';}
  else{N.enr.realPct=null;N.enr.liveStage='';set('enr','review','待开始');}
  /* 第 3 步 审阅入库 */
  if(l.status==='dropped')set('crm','stop','不跟进');
  else if(B.busy[kC])running(N.crm,kC,B.busy[kC],2);
  else if(l.in_crm)set('crm','done','已入库');
  else if(rst==='done')set('crm','review','待你决定');
  else set('crm','idle','等背调完成',0);
  /* 第 4 步 营销触达 */
  if(B.busy[kO])running(N.out,kO,B.busy[kO],6);
  else if(l.in_crm&&l.status!=='dropped'){
    if(l.draft_status==='scheduled')set('out','wait','已排程');
    else if((l.touch_count||0)>0)set('out','review','待你审批');
    else set('out','review','待写信');
  }
  for(const k of [kE,kC,kO])if(N[k.split(':')[0]].status!=='running')delete B.t0[k];
  return f;
}
SAPI.syncCanvasFromReal=function(){
  const sc=S.scenes.lead;if(!sc||!B.tok)return;
  const prev=sc.flows[sc.fi],prevId=prev&&prev.realLead?prev.realLead.id:null;
  const savedId=!initialDone&&typeof loadUiView==='function'?loadUiView().leadId:null;
  sc.flows=(B.leads.length?B.leads:[BLANK]).map(l=>mapLeadToFlow(sc,l));
  let idx=prevId?sc.flows.findIndex(f=>f.realLead.id===prevId):-1;
  if(idx<0&&savedId)idx=sc.flows.findIndex(f=>f.realLead.id===savedId);
  if(idx<0)idx=Math.max(0,sc.flows.findIndex(f=>needsMe(sc,f)));
  sc.fi=idx;
  const run=B.runs.find(r=>r.status==='running'),src=sc.agg.src;
  if(run||B.busy.src)running(src,'src',B.busy.src||'联网搜客中',10);
  else{delete B.t0.src;Object.assign(src,B.campaigns.some(c=>c.enabled)?{status:'wait',label:'每日巡航中',progress:1}:{status:'done',label:'已就绪',progress:1});}
  if(!initialDone){initialDone=true;
    const uv=typeof loadUiView==='function'?loadUiView():{};
    if(!('sel' in uv)&&S.sel===null&&S.scene==='lead'){const fr=B.leads.length?frontier(sc,sc.flows[sc.fi]):null;S.sel=fr?fr.id:'src';}}
  if(S.scene==='lead'&&!els.n.src)build();
  /* 后端有任务在跑时每 3 秒刷新一次，跑完自动停 */
  const rsActive=Object.values(B.rsStates||{}).some(s=>s&&(s.task_status==='running'||s.task_status==='queued'));
  const active=!!run||rsActive||Object.keys(B.enrLive||{}).length>0||B.leads.some(l=>l.research_status==='running'||(l.in_crm&&l.gz_sync_status==='pending'));
  if(active&&!bgPoll)bgPoll=setInterval(()=>{if(!B.tok){clearInterval(bgPoll);bgPoll=null;return;}refreshData();},3000);
  else if(!active&&bgPoll){clearInterval(bgPoll);bgPoll=null;}
};
/* 点击画布节点时，若当前客户不在运行中而其他客户正在该节点执行，则自动切换到首个运行中的客户 */
window.__focusRunningOnNode=function(id){
  const sc=S.scenes.lead;if(!sc||S.scene!=='lead'||!sc.defs[id]||sc.defs[id].agg||sc.defs[id].kind==='res')return;
  const curF=sc.flows[sc.fi];
  if(curF&&curF.nodes[id]&&curF.nodes[id].status==='running')return;
  const idx=sc.flows.findIndex(fl=>fl.nodes[id]&&fl.nodes[id].status==='running');
  if(idx>=0)sc.fi=idx;
};
/* 每一帧：推进「处理中」节点的进度条（有后端阶段进度时以其为准并小幅平滑推进） */
SAPI.tickLive=function(){
  if(!B.tok)return;const sc=S.scenes.lead,now=Date.now();
  const step=n=>{if(!n||n.status!=='running'||!n.t0)return;
    const est=1-Math.exp(-(now-n.t0)/1000/(n.tau||14));
    n.progress=n.realPct!=null?Math.max(n.realPct,Math.min(0.97,n.realPct+Math.min(0.08,est*0.12))):Math.min(.95,est);};
  step(sc.agg.src);for(const fl of sc.flows)for(const k in fl.nodes)step(fl.nodes[k]);
};
if(B.tok)refreshData().then(()=>{if(!B.tok)A.realOpen();});
else setTimeout(()=>{if(!B.tok)A.realOpen();},250);
})();
