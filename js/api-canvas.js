/* Soulighting AI Workflow Center · js/api-canvas.js — 将真实 PostgreSQL 客户与草稿状态直接同步到主画布 */
'use strict';
(function(){
const SAPI=window.__slApi;if(!SAPI)return;
const {B,refreshData}=SAPI;
let initialDone=false,bgPoll=null;

function mapLeadToFlow(sc,l){
  const p=l.profile_json||{};
  const grade=(p.fit_grade&&p.fit_grade.v)||'';
  const label=grade?`${l.name} (${grade}级)`:l.name;
  const f={
    id:'lead_'+l.id,
    label,
    realLead:l,
    takeover:!!l.manual_takeover,
    nodes:{},
    data:{
      c:{name:l.name,country:l.country||'—',tz:l.tz_offset??7,src:l.source,unk:[],ids:[],msg:{ch:'email'}},
      prof:p,
      p:{customer:l.name,product:'导轨射灯',power:20,chip:'CREE',driver:'Tridonic',acc:'无',qty:500,currency:'USD'},
      ext:{},miss:[],thread:[],margin:.28,manual:{},ver:1,auto:true,
      plan:{lang:'英语',time:'09:30',gap:3,max:3},touches:[],letter:'',aiNote:l.ai_note||''
    }
  };
  for(const nid of sc.order){
    const d=sc.defs[nid];
    if(d.kind==='res'||d.agg)continue;
    f.nodes[nid]={status:'idle',label:'',progress:0,attempt:1,err:'',fx:false,gate:!!d.gate,phase:'',timer:0};
  }
  const rst=l.research_status||'pending';
  if(rst==='done'){
    f.nodes.enr.status='done';f.nodes.enr.label='背调完成·PDF';f.nodes.enr.progress=1;
  }else if(rst==='running'){
    f.nodes.enr.status='running';f.nodes.enr.label='深度背调中…';f.nodes.enr.progress=0.55;
  }else if(rst==='failed'){
    f.nodes.enr.status='fail';f.nodes.enr.label='背调失败';f.nodes.enr.progress=1;
  }else{
    f.nodes.enr.status='review';f.nodes.enr.label='待深度背调';f.nodes.enr.progress=0.2;
  }
  if(l.status==='dropped'){
    f.nodes.crm.status='stop';f.nodes.crm.label='不跟进';
  }else if(l.in_crm){
    f.nodes.crm.status='done';f.nodes.crm.progress=1;
    if(l.draft_status==='scheduled'){
      f.nodes.out.status='wait';f.nodes.out.label='已排程';f.nodes.out.progress=1;
    }else if((l.touch_count||0)>0){
      f.nodes.out.status='review';f.nodes.out.label='开发信待审批';f.nodes.out.progress=1;
    }
  }else if(rst==='done'){
    f.nodes.crm.status='review';f.nodes.crm.label='待看PDF入库';f.nodes.crm.progress=1;
  }else{
    f.nodes.crm.status='idle';f.nodes.crm.label='待完成背调';f.nodes.crm.progress=0;
  }
  return f;
}

SAPI.syncCanvasFromReal=function(){
  const sc=S.scenes.lead;if(!sc)return;
  const prevFlow=sc.flows[sc.fi];
  const prevId=prevFlow&&prevFlow.realLead?prevFlow.realLead.id:null;

  if(!B.leads.length){
    sc.flows=[mapLeadToFlow(sc,{id:0,name:'暂无真实客户（点击找客户）',country:'—',status:'pending_confirm',in_crm:false,touch_count:0})];
    sc.fi=0;
  }else{
    sc.flows=B.leads.map(l=>mapLeadToFlow(sc,l));
    let idx=prevId!=null?sc.flows.findIndex(f=>f.realLead&&f.realLead.id===prevId):-1;
    if(idx<0){
      idx=sc.flows.findIndex(f=>f.realLead&&f.realLead.draft_status==='pending_approval');
      if(idx<0)idx=0;
    }
    sc.fi=idx;
  }
  const runningDisc=B.runs.some(r=>r.status==='running');
  const enabledCamp=B.campaigns.some(c=>c.enabled);
  Object.assign(sc.agg.src,runningDisc
    ?{status:'running',label:'联网搜客中',progress:0.6}
    :enabledCamp
      ?{status:'wait',label:'每日巡航中',progress:1}
      :{status:'done',label:'已同步',progress:1});

  if(!initialDone){
    initialDone=true;
    const curLead=sc.flows[sc.fi]&&sc.flows[sc.fi].realLead;
    if(curLead&&(curLead.touch_count||0)>0&&!S.sel)S.sel='out';
    else if(curLead&&!S.sel)S.sel='crm';
  }
  if(typeof build==='function'&&S.scene==='lead'&&(typeof els==='undefined'||!els.n||!els.n.src))build();
  const hasActive=runningDisc||B.leads.some(l=>l.research_status==='running');
  if(hasActive&&!bgPoll){
    bgPoll=setInterval(()=>{if(!B.tok){clearInterval(bgPoll);bgPoll=null;return;}refreshData();},3000);
  }else if(!hasActive&&bgPoll){clearInterval(bgPoll);bgPoll=null;}
};

if(B.tok){
  refreshData().then(()=>{if(!B.tok&&A.realOpen)A.realOpen();});
}else{
  setTimeout(()=>{if(!B.tok&&A.realOpen)A.realOpen();},250);
}
})();
