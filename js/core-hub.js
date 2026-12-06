/* Soulighting AI Workflow Center · js/core-hub.js — 画布中心大圆 AGENT 中枢：实时映射干活中 AGENT + 能量光束 + 联动右侧属性 */
'use strict';
(function(){
const st=typeof stage!=='undefined'?stage:document.getElementById('stage');
if(!st)return;

const NS='http://www.w3.org/2000/svg',C_ARC=2*Math.PI*126;
const ST_LBL={run:'干活中',rev:'待审批',fail:'执行异常',wait:'等待响应',done:'已完成',idle:'全员待命'};
const TASK_NODE={letter:'out',outreach:'out',enr:'enr',ppt:'ppt',reply:'rep',cmd:'cmd'};
let mode='open',pos={dx:0,dy:0},pinId='',cycleIdx=0,lastCycle=Date.now(),drag=null;
try{mode=localStorage.getItem('sl_hub_mode')||'open';}catch(_){}
try{const p=JSON.parse(localStorage.getItem('sl_hub_pos')||'null');if(p&&Number.isFinite(p.dx)&&Number.isFinite(p.dy))pos=p;}catch(_){}

const beamSvg=document.createElementNS(NS,'svg');
beamSvg.id='coreBeams';beamSvg.setAttribute('aria-hidden','true');
beamSvg.innerHTML='<path class="hub-beam-glow"/><path class="hub-beam-line"/><circle class="hub-beam-node" r="4.5"/>';
const hubEl=document.createElement('div');
hubEl.id='coreHub';hubEl.className='ui';
st.append(beamSvg,hubEl);

const bGlow=beamSvg.querySelector('.hub-beam-glow'),bLine=beamSvg.querySelector('.hub-beam-line'),bDot=beamSvg.querySelector('.hub-beam-node');
function showBeam(on){beamSvg.style.display=on?'':'none';if(!on){beamSvg._k='';bGlow.removeAttribute('d');bLine.removeAttribute('d');}}
showBeam(false);
const saveMode=()=>{try{localStorage.setItem('sl_hub_mode',mode);}catch(_){}};
const savePos=()=>{try{localStorage.setItem('sl_hub_pos',JSON.stringify(pos));}catch(_){}};

function modelOf(id,d,td){
  const inf=(td&&td.models&&td.models.in_flight)||[];
  const hit=inf.find(x=>(id==='gpt'&&String(x.task||'').startsWith('ga:'))||TASK_NODE[x.task]===id);
  if(hit)return hit.model||hit.provider||'AI';
  const mi=window.AGENT_RECS&&d?window.AGENT_RECS.modelInfo(id,d):null;
  if(mi&&mi.label&&mi.label!=='规则')return mi.label;
  return '';
}

function collectAgents(){
  const sc=typeof cur==='function'?cur():null,f=typeof F==='function'?F():null;
  if(!sc||!f)return [];
  const td=window.SBAR&&SBAR.getData?SBAR.getData():null,map=new Map();
  const put=it=>{const prev=map.get(it.key);if(!prev||it.prio<prev.prio)map.set(it.key,it);};

  if(td&&td.agents){
    const ag=td.agents,inf=(td.models&&td.models.in_flight)||[];
    (ag.gpt_agent||[]).forEach(t=>{
      const m=inf.find(x=>String(x.task||'').startsWith('ga:'));
      put({key:'lead:gpt',nodeId:'gpt',scene:'lead',cls:'run',prio:1,actionType:'gpt',
        name:'GPT 通用 Agent',task:t.goal||'执行通用任务',model:(m&&m.model)||'gpt-6.2-sol',progress:55});
    });
    (ag.research||[]).forEach(t=>put({key:'lead:enr',nodeId:'enr',scene:'lead',cls:'run',prio:1,
      name:'深度背调',task:'正在背调 · '+(t.name||'目标客户'),model:'gemini-3.8-flash',progress:50}));
    (ag.discovery||[]).forEach(t=>put({key:'lead:src',nodeId:'src',scene:'lead',cls:'run',prio:1,
      name:'客户搜寻',task:'正在搜寻 · '+(t.target||t.keywords||'海外客户'),model:'Google Maps / Web',progress:45}));
    inf.forEach(m=>{
      const nid=String(m.task||'').startsWith('ga:')?'gpt':(TASK_NODE[m.task]||'gpt');
      const lay=(S.scenes&&S.scenes.lead&&S.scenes.lead.lay[nid])||{};
      put({key:'lead:'+nid,nodeId:nid,scene:'lead',cls:'run',prio:1,actionType:nid==='gpt'?'gpt':'',
        name:lay.name||'AI 任务',task:`正在调用 ${m.model||m.provider}`,model:m.model||m.provider,progress:60,elapsed:(m.elapsed_ms/1000).toFixed(1)+'s'});
    });
  }

  for(const id of sc.order){
    const d=sc.defs[id];if(!d||d.kind==='res')continue;
    const w=typeof vw==='function'?vw(sc,f,id):null;if(!w)continue;
    const prio=w.cls==='run'?1:w.cls==='fail'?2:w.cls==='rev'?3:w.cls==='wait'?4:9;
    if(prio>4)continue;
    const pc=Math.round((w.n.progress||0)*100);
    put({key:`${sc.id}:${id}`,nodeId:id,scene:sc.id,cls:w.cls,prio,actionType:id==='gpt'?'gpt':'',
      name:(sc.lay[id]&&sc.lay[id].name)||d.name,task:typeof taskLine==='function'?taskLine(w):w.txt,
      model:modelOf(id,d,td),progress:w.cls==='run'?Math.max(12,pc):w.cls==='done'?100:40});
  }

  const list=[...map.values()].sort((a,b)=>a.prio-b.prio);
  if(list.length)return list;

  if(typeof S!=='undefined'&&S.sel&&sc.defs[S.sel]&&sc.defs[S.sel].kind!=='res'){
    const id=S.sel,d=sc.defs[id],w=vw(sc,f,id),pc=Math.round((w.n.progress||0)*100);
    return [{key:`${sc.id}:${id}`,nodeId:id,scene:sc.id,cls:w.cls,prio:8,actionType:id==='gpt'?'gpt':'',
      name:(sc.lay[id]&&sc.lay[id].name)||d.name,task:typeof taskLine==='function'?taskLine(w):w.txt,
      model:modelOf(id,d,td),progress:w.cls==='done'?100:pc}];
  }

  const gz=td&&td.guangzhou,provs=(td&&td.models&&td.models.providers)||[];
  const pri=provs.find(p=>p.provider==='openai'&&p.has_key)||provs.find(p=>p.has_key);
  const cnt=sc.order.filter(id=>sc.defs[id]&&sc.defs[id].kind!=='res').length;
  const sub=gz?`广州 ${gz.online_count}/${gz.bridge_total} 桥接在线 · ${gz.rtt&&gz.rtt.ok?Math.round(gz.rtt.rtt_ms)+'ms':'链路待测'}`:'点击中枢查看详情，或打开「中枢环绕」布局';
  return [{key:'standby',nodeId:'gpt',scene:sc.id,cls:'idle',prio:9,actionType:'gpt',
    name:'AI 指挥中枢',task:`${cnt} 个 Agent 待命中 · ${sub}`,model:(pri&&pri.default_model)||'gpt-6.2-sol',progress:0}];
}

function buildOrbDOM(){
  hubEl.innerHTML=`<div class="hub-orb">
    <svg class="hub-ring-svg" viewBox="0 0 268 268" aria-hidden="true">
      <circle class="hub-ring-outer" cx="134" cy="134" r="130"/>
      <circle class="hub-ring-track" cx="134" cy="134" r="126"/>
      <circle class="hub-ring-arc" cx="134" cy="134" r="126" stroke-dasharray="${C_ARC.toFixed(1)}" stroke-dashoffset="${C_ARC.toFixed(1)}"/>
    </svg>
    <div class="hub-tools">
      <button class="hub-tbtn" data-hub="orbit" title="中枢环绕排布并居中">◎</button>
      <button class="hub-tbtn" data-hub="mini" title="收起为悬浮球">−</button>
    </div>
    <span class="hub-st"><i></i><span></span></span>
    <div class="hub-bot"></div>
    <div class="hub-name"></div>
    <div class="hub-task"></div>
    <div class="hub-meta"></div>
    <div class="hub-hint">点击展开右侧详细属性 · 拖拽移动</div>
  </div><div class="hub-bar"></div>`;
}

function placeHub(){
  const W=st.clientWidth,H=st.clientHeight;if(!W||!H)return;
  const hw=hubEl.offsetWidth||252,hh=hubEl.offsetHeight||252;
  if(mode==='mini'){
    hubEl.style.left=Math.round((W-50)/2)+'px';
    hubEl.style.top=Math.max(12,H-92)+'px';
    return;
  }
  const cx=Math.round((W-hw)/2)+pos.dx,cy=Math.round((H-hh)/2)-12+pos.dy;
  hubEl.style.left=Math.max(8,Math.min(W-hw-8,cx))+'px';
  hubEl.style.top=Math.max(54,Math.min(H-hh-8,cy))+'px';
}

let curItem=null,lastRenderAt=0;
function renderHub(force){
  const tb=document.getElementById('tHub');if(tb)tb.classList.toggle('on',mode!=='off');
  if(mode==='off'){hubEl.hidden=true;showBeam(false);return;}
  hubEl.hidden=false;

  const items=collectAgents();
  if(!items.length)return;
  if(Date.now()-lastCycle>7000){cycleIdx++;lastCycle=Date.now();}
  let active=items.find(x=>x.key===pinId);
  if(!active){pinId='';active=items[cycleIdx%items.length]||items[0];}
  curItem=active;

  const hCls='ui st-'+active.cls+(mode==='mini'?' is-mini':'');
  if(hubEl.className!==hCls)hubEl.className=hCls;
  const bCls='st-'+active.cls;
  if(beamSvg.getAttribute('class')!==bCls)beamSvg.setAttribute('class',bCls);

  if(mode==='mini'){
    showBeam(false);
    const runC=items.filter(x=>x.cls==='run').length;
    const mk=`mini:${runC}:${active.cls}:${items[0].key}`;
    if(hubEl._mk!==mk||force){
      hubEl._mk=mk;hubEl._ok=null;
      hubEl.innerHTML=`<button class="hub-mini" data-hub="open" title="展开中心大圆中枢 (${esc(active.name)})"><b>${runC>0?runC:'AI'}</b><small>${runC>0?'干活中':'中枢'}</small></button>`;
    }
    placeHub();return;
  }

  if(!hubEl.querySelector('.hub-orb')){hubEl._mk=null;buildOrbDOM();}
  const arc=hubEl.querySelector('.hub-ring-arc'),stTx=hubEl.querySelector('.hub-st span'),
        bot=hubEl.querySelector('.hub-bot'),nm=hubEl.querySelector('.hub-name'),
        tk=hubEl.querySelector('.hub-task'),mt=hubEl.querySelector('.hub-meta'),bar=hubEl.querySelector('.hub-bar');

  const botK=`${active.scene}:${active.nodeId}`;
  if(bot._k!==botK&&typeof robotSVG==='function'){bot._k=botK;bot.innerHTML=robotSVG(active.scene,active.nodeId||'gpt','hub');}

  const stStr=`${ST_LBL[active.cls]||active.cls}${active.progress>0&&active.cls==='run'?' · '+active.progress+'%':''}`;
  const metaParts=[];if(active.model)metaParts.push(active.model);if(active.elapsed)metaParts.push(active.elapsed);
  const metaStr=metaParts.join(' · ')||'Workflow Engine';
  const off=(C_ARC*(1-Math.max(0,Math.min(100,active.progress||0))/100)).toFixed(1);

  if(stTx._t!==stStr){stTx._t=stStr;stTx.textContent=stStr;}
  if(nm._t!==active.name){nm._t=active.name;nm.textContent=active.name;}
  if(tk._t!==active.task){tk._t=active.task;tk.textContent=active.task;}
  if(mt._t!==metaStr){mt._t=metaStr;mt.textContent=metaStr;}
  if(arc._o!==off){arc._o=off;arc.setAttribute('stroke-dashoffset',off);}

  const barH=items.length>1?items.slice(0,5).map(it=>`<button class="hub-chip st-${it.cls}${it.key===active.key?' on':''}" data-hub="pin:${esc(it.key)}"><i></i>${esc(it.name)}</button>`).join('')
    +(active.actionType==='gpt'?'<button class="hub-chip" data-hub="ga">工作台 ↗</button>':''):(active.actionType==='gpt'?'<button class="hub-chip" data-hub="ga">打开 GPT 工作台 ↗</button>':'');
  if(bar._h!==barH){bar._h=barH;bar.innerHTML=barH;}
  if(!drag)placeHub();
}

function updateBeam(){
  if(mode!=='open'||!curItem){showBeam(false);return;}
  const orb=hubEl.querySelector('.hub-orb'),sc=typeof cur==='function'?cur():null;
  const nodeEl=curItem.scene===(sc&&sc.id)?st.querySelector(`#nodes .node[data-id="${curItem.nodeId}"]`):null;
  if(!orb||!nodeEl){showBeam(false);return;}
  const sr=st.getBoundingClientRect(),or=orb.getBoundingClientRect(),nr=nodeEl.getBoundingClientRect();
  if(!sr.width||!or.width||!nr.width)return;
  showBeam(true);
  const ox=or.left-sr.left+or.width/2,oy=or.top-sr.top+or.height/2,nx=nr.left-sr.left+nr.width/2,ny=nr.top-sr.top+nr.height/2;
  const ang=Math.atan2(ny-oy,nx-ox),R=or.width/2+7;
  const x1=Math.round(nx),y1=Math.round(ny),x2=Math.round(ox+Math.cos(ang)*R),y2=Math.round(oy+Math.sin(ang)*R);
  const mx=Math.round((x1+x2)/2),my=Math.round((y1+y2)/2-Math.min(48,Math.abs(x2-x1)*0.12));
  const k=`${x1},${y1},${x2},${y2}`;
  if(beamSvg._k===k)return;
  beamSvg._k=k;
  const d=`M${x1},${y1} Q${mx},${my} ${x2},${y2}`;
  bGlow.setAttribute('d',d);bLine.setAttribute('d',d);bDot.setAttribute('cx',x1);bDot.setAttribute('cy',y1);
}

function openDetails(it){
  if(!it)return;
  if(it.scene&&typeof S!=='undefined'&&S.scene!==it.scene){S.scene=it.scene;S.sel=null;if(typeof build==='function')build();}
  if(it.nodeId&&typeof cur==='function'&&cur().defs[it.nodeId]){
    S.sel=it.nodeId;
  }else if(it.actionType==='gpt'&&window.A&&A.gaOpen){A.gaOpen();}
}

hubEl.addEventListener('pointerdown',e=>{
  if(e.button!==0||e.target.closest('button'))return;
  const orb=e.target.closest('.hub-orb');if(!orb)return;
  e.stopPropagation();
  drag={x:e.clientX,y:e.clientY,dx0:pos.dx,dy0:pos.dy,moved:false};
  orb.classList.add('drag');
  try{orb.setPointerCapture(e.pointerId);}catch(_){}
});
hubEl.addEventListener('pointermove',e=>{
  if(!drag)return;
  const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
  if(!drag.moved&&Math.hypot(dx,dy)>5)drag.moved=true;
  if(drag.moved){pos.dx=Math.round(drag.dx0+dx);pos.dy=Math.round(drag.dy0+dy);placeHub();updateBeam();}
});
function endDrag(e){
  if(!drag)return;
  const orb=hubEl.querySelector('.hub-orb');if(orb)orb.classList.remove('drag');
  const moved=drag.moved;drag=null;
  if(moved)savePos();else if(!e.target.closest('button'))openDetails(curItem);
}
hubEl.addEventListener('pointerup',endDrag);
hubEl.addEventListener('pointercancel',endDrag);
hubEl.addEventListener('dblclick',e=>{if(e.target.closest('.hub-orb')&&!e.target.closest('button')){pos={dx:0,dy:0};savePos();placeHub();}});

hubEl.addEventListener('click',e=>{
  const b=e.target.closest('[data-hub]');if(!b)return;
  const v=b.dataset.hub;
  if(v==='mini'){mode='mini';saveMode();renderHub(true);}
  else if(v==='open'){mode='open';saveMode();renderHub(true);}
  else if(v==='ga'){if(window.A&&A.gaOpen)A.gaOpen();}
  else if(v==='orbit'){mode='open';pos={dx:0,dy:0};saveMode();savePos();renderHub(true);if(window.A&&A.lyApply)A.lyApply('c');}
  else if(v.startsWith('pin:')){pinId=v.slice(4);renderHub(true);const it=collectAgents().find(x=>x.key===pinId);if(it)openDetails(it);}
});

if(window.A){
  A.hubToggle=()=>{mode=mode==='open'?'off':'open';saveMode();renderHub(true);if(typeof toast==='function')toast(mode==='open'?'已开启中心大圆中枢':'已隐藏中心大圆中枢');};
}
window.CORE_HUB={refresh:()=>renderHub(true),openOrbit:()=>{mode='open';pos={dx:0,dy:0};saveMode();savePos();renderHub(true);if(window.A&&A.lyApply)A.lyApply('c');}};

function frame(){
  const now=performance.now();
  if(now-lastRenderAt>160){lastRenderAt=now;renderHub(false);}
  updateBeam();
  requestAnimationFrame(frame);
}
window.addEventListener('resize',()=>{placeHub();updateBeam();});
setTimeout(()=>{renderHub(true);requestAnimationFrame(frame);},250);
})();
