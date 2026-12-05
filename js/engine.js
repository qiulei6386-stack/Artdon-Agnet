/* Soulighting AI Workflow Center · js/engine.js — 唯一状态源 S 与模拟引擎（唯一时钟） */
'use strict';
/* ================= 唯一状态源 ================= */
const S={lang:'zh',theme:'dark',scene:'lead',mode:'run',running:true,started:true,speed:1,clock:0,sel:null,logOpen:false,inboxOpen:false,dockOpen:true,tab:'email',modal:'',log:[],ledger:{},lastIn:null,fault:false,seq:{},scenes:{}};
const ST={idle:['idle','待执行'],queued:['idle','排队中'],running:['run','处理中'],wait:['wait','等待回复'],review:['rev','待审批'],done:['done','已完成'],failed:['fail','失败'],stop:['idle','已停止']};
const TYPE={ai:['AI','AI 任务（调用模型）'],rule:['规则','规则校验 / 检索（不调用 AI）'],calc:['计算','规则计算 / 模板合成（不调用 AI）'],api:['API','系统接口查询或写入'],human:['人工','人工确认 / 审批'],mix:['汇总','汇总任务（多来源，不属于某一位客户）']};
const cur=()=>S.scenes[S.scene];
const F=(sc=cur())=>sc.flows[sc.fi];
function C(sc,f,id){const d=sc.defs[id];return {sc,f,id,d,n:d.agg?sc.agg[id]:f.nodes[id],D:f?f.data:null,lay:sc.lay[id]};}
const cx=id=>C(cur(),F(),id);
const pv=(sc,id,k)=>{const x=sc.lay[id].params.find(a=>a.k===k);return x?x.v:'';};
function L(c,type,text,t){S.log.push({t:t==null?S.clock:t,sc:c.sc.id,f:c.d&&c.d.agg?'':(c.f?c.f.id:''),fl:c.d&&c.d.agg?'汇总':(c.f?c.f.label:''),id:c.id,type,text});}
function nextId(k){S.seq[k]=(S.seq[k]||0)+1;return `${k}-DEMO-${1200+S.seq[k]}`;}
/* 幂等账本：所有「发送 / 写入 / 建单」和外部入站事件都带幂等键，同一键只执行一次 */
function effect(c,key,desc,fn){
  if(S.ledger[key]!=null){L(c,'info',`幂等拦截：「${desc}」此前已执行（${key}），本次不重复执行`);return false;}
  S.ledger[key]=S.clock;fn();return true;
}
function inbound(c,key,desc,fn){
  S.lastIn={sc:c.sc.id,f:c.f.id,id:c.id,key,desc};
  if(S.ledger[key]!=null){L(c,'info',`重复事件已忽略：「${desc}」（事件 ${key} 已处理过），未产生任何业务操作`);return false;}
  S.ledger[key]=S.clock;fn();return true;
}
function setSt(c,st,label){c.n.status=st;c.n.label=label||'';if(st==='review'||st==='wait')c.n.progress=1;if(st==='review')attn(c);}
function attn(c){if(c.sc.id!=='quote'&&c.sc===cur()&&c.f===F()&&!S.modal&&(!S.sel||S.sel===c.id))S.sel=c.id;} /* 场景二的人工步骤都在底部指令卡里处理，不自动弹出节点浮层 */
function finish(c){c.n.status='done';c.n.label='';c.n.progress=1;L(c,'done','完成：'+T(c.d.out,c));}
function resetNodes(f,ids){for(const id of ids)Object.assign(f.nodes[id],{status:'idle',label:'',progress:0,err:'',fx:false,phase:'',timer:0});}
function runNode(c,why){
  Object.assign(c.n,{status:'running',label:'',progress:0,fx:false,err:''});
  c.n.tok=(c.n.tok||0)+1;c.n.pending=false;c.n.aiErr=false;
  L(c,'run',(why||'开始')+'：'+T(c.d.task,c));
  const k=c.d.ai&&T(c.d.ai,c);
  if(k&&!c.n.skipAI&&CFG.tasks[k].mode==='real'){if(CFG.prov[CFG.tasks[k].prov].key)startAI(c,k);else L(c,'info','该任务已设为真实调用，但未配置密钥：本次使用演示输出');}
  c.n.skipAI=false;
  if(S.fault&&c.sc===cur()&&(c.d.type==='api'||c.d.type==='ai')){S.fault=false;failNode(c);}
}
function failNode(c){
  const d=c.d,n=c.n;n.status='failed';n.label='';n.pending=false;n.aiErr=false;
  n.err=d.type==='ai'?'模型 API 返回 503（模拟故障），本步骤未产生输出':(n.fx?`${d.api||'接口'}回执超时：操作可能已执行但未收到确认（模拟故障）`:`${d.api||'上游接口'}超时，未返回数据（模拟故障）`);
  L(c,'fail','失败：'+n.err);if(c.sc===cur()&&c.f===F())S.sel=c.id;
}
const depDone=(sc,f,id)=>sc.defs[id].agg||f.nodes[id].status==='done';
const durOf=c=>Math.max(.5,c.d.durOf?c.d.durOf(c):(+c.lay.dur||1));

/* ================= 模拟引擎（唯一时钟） ================= */
function stepFlow(sc,f,dt){
  if(f.takeover)return; /* 人工接管：该流程的自动任务全部暂停 */
  for(const id of sc.order){const d=sc.defs[id];if(d.kind==='res'||d.agg)continue;
    const n=f.nodes[id],c={sc,f,id,d,n,D:f.data,lay:sc.lay[id]};
    if(n.status==='idle'){if(!n.gate&&d.deps.every(x=>depDone(sc,f,x))){if(d.enter)d.enter(c);else runNode(c);}}
    else if(n.status==='running'){
      n.progress+=dt/durOf(c);if(n.pending&&n.progress>.9)n.progress=.9; /* 等待真实模型返回 */
      if(d.fx&&!n.fx&&n.progress>=d.fxAt){n.fx=true;d.fx(c);}
      if(n.progress>=1){n.progress=1;if((d.fin?d.fin(c):'done')==='done')finish(c);}
    }
    else if(d.tick&&(n.status==='wait'||n.status==='queued'))d.tick(c,dt);
  }
}
function stepAgg(sc,dt){
  const n=sc.agg.src;if(!n)return;const c=C(sc,null,'src'),on=n.tasks.filter(t=>t.on);
  if(!on.length){n.status='idle';n.label='已全部停用';n.progress=0;return;}
  if(n.status!=='running'){n.status='running';n.label='';}
  if(!n.tasks[n.idx].on){n.idx=n.tasks.findIndex(t=>t.on);n.progress=0;}
  n.progress+=dt/durOf(c);
  if(n.progress<1)return;
  const t=n.tasks[n.idx];t.runs++;const add=t.y[(t.runs-1)%t.y.length];t.found+=add;
  L(c,'done',`完成：${srcTask(sc,t)} · 新增线索 ${add} 条（示例）`);
  if(t.k==='wa'&&t.runs===1)L(c,'info','去重：WhatsApp 新消息来自 +49 40 5550 0117，按电话号码关联到已有客户 Aurora Lighting，未新建客户');
  if(t.k==='site'&&t.runs===1)L(c,'info','去重：官网询盘邮箱域名 vietlumen.example 已存在，合并到 Viet Lumen Co.，未新建客户');
  let i=n.idx;do{i=(i+1)%n.tasks.length;}while(!n.tasks[i].on);n.idx=i;n.progress=0;
  L(c,'run','开始：'+srcTask(sc,n.tasks[i]));
}
const srcTask=(sc,t)=>t.k==='web'?`搜索${pv(sc,'src','market')}照明经销商`:t.task;
function tick(dt){S.clock+=dt;for(const k in S.scenes){const sc=S.scenes[k];stepAgg(sc,dt);for(const f of sc.flows)stepFlow(sc,f,dt);}}
