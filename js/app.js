/* Soulighting AI Workflow Center · js/app.js — DOM 事件监听、画布拖拽 / 缩放交互与主循环启动 */
'use strict';
/* ================= 交互 ================= */
let tt;function toast(t){const el=$('#toast');el.textContent=t;el.classList.add('on');clearTimeout(tt);tt=setTimeout(()=>el.classList.remove('on'),3000);}
document.addEventListener('click',e=>{
  const b=e.target.closest('[data-act]');if(!b||b.disabled)return;
  if(b.tagName==='A')e.preventDefault(); /* 带操作的链接不改地址栏 */
  const f=A[b.dataset.act];if(f)f(b.dataset.v);
});
$('#modal').addEventListener('click',e=>{if(e.target.id==='modal')closeModal();});
document.addEventListener('keydown',e=>{if(e.key==='Escape'){if(S.modal)closeModal();else if(S.inboxOpen)S.inboxOpen=false;else S.sel=null;}
  if(e.key==='Enter'&&!e.shiftKey&&e.target.id==='cmd'){e.preventDefault();A.sendCmd();}});
document.addEventListener('input',e=>{
  const t=e.target;
  if(t.id==='custQ'){S.custQ=t.value;return;}
  if(t.dataset.p)onParam(t.dataset.p,t.value);
  else if(t.dataset.ed){const l=cur().lay[S.sel];if(!l)return;const k=t.dataset.ed;
    if(k==='name')l.name=t.value||cur().defs[S.sel].name;else if(k==='dur')l.dur=Math.max(1,Math.min(60,+t.value||1));else l.params[+k.slice(1)].v=t.value;}
});
document.addEventListener('change',e=>{
  const t=e.target;
  if(t.dataset.plan){const c=cx('out');if(c.n.status!=='review')return;const el=$('#letter');if(el)c.D.letter=el.value;c.D.plan[t.dataset.plan]=t.value;mkTouches(c.D);WORK.out();}
  else if(t.dataset.cfg){const path=t.dataset.cfg.split('.');let o=CFG;for(const k of path.slice(0,-1))o=o[k];o[path[path.length-1]]=t.type==='checkbox'?t.checked:t.value.trim();
    if(path[0]==='tasks'&&path[2]==='prov')CFG.tasks[path[1]].model='';saveCfg();
    if(S.modal==='cfg'&&(t.tagName==='SELECT'||t.type==='checkbox'))WORK.cfg();}
  else if(t.dataset.m){const f=S.scenes.quote.flows[0];if(f.nodes.quo.status==='review'){f.data.margin=Math.max(5,Math.min(60,+t.value||28))/100;L(C(S.scenes.quote,f,'quo'),'info',`草稿修改：目标利润率改为 ${Math.round(f.data.margin*100)}%`);}}
});
let ptr=null;
stage.addEventListener('pointerdown',e=>{
  if(e.button!==0||e.target.closest('.ui, button'))return;
  const rz=e.target.closest('.n-rz'),ne=e.target.closest('.node'),sc=cur();
  if(rz&&ne){
    const nid=ne.dataset.id,lay=sc.lay[nid];
    ptr={resize:true,x:e.clientX,y:e.clientY,moved:false,id:nid,node:lay,def:sc.defs[nid],os:lay.s||1,el:ne};
    try{stage.setPointerCapture(e.pointerId);}catch(_){}
    return;
  }
  ptr={x:e.clientX,y:e.clientY,moved:false,id:ne?ne.dataset.id:null,node:ne?sc.lay[ne.dataset.id]:null,el:ne,ox:0,oy:0};
  if(ptr.node){ptr.ox=ptr.node.x;ptr.oy=ptr.node.y;}else{ptr.ox=sc.view.x;ptr.oy=sc.view.y;}
  try{stage.setPointerCapture(e.pointerId);}catch(_){}
});
stage.addEventListener('pointermove',e=>{
  if(!ptr)return;const dx=e.clientX-ptr.x,dy=e.clientY-ptr.y,sc=cur();
  if(!ptr.moved&&Math.hypot(dx,dy)<4)return;
  if(!ptr.moved){ptr.moved=true;if(ptr.resize)ptr.el.classList.add('resizing-node');else if(ptr.el)ptr.el.classList.add('drag');else stage.classList.add('pan');}
  if(ptr.resize){
    const wx=dx/sc.view.k,wy=dy/sc.view.k,sx=(ptr.def.w*ptr.os+wx)/ptr.def.w,sy=(ptr.def.h*ptr.os+wy)/ptr.def.h;
    const ns=Math.max(.75,Math.min(1.85,Math.round(((sx+sy)/2)*100)/100));
    ptr.node.s=ns;ptr.node.w=Math.round(ptr.def.w*ns);ptr.node.h=Math.round(ptr.def.h*ns);
    return;
  }
  if(ptr.node){ptr.node.x=Math.round(ptr.ox+dx/sc.view.k);ptr.node.y=Math.round(ptr.oy+dy/sc.view.k);}
  else{sc.view.x=ptr.ox+dx;sc.view.y=ptr.oy+dy;sc.touched=true;}
});
function ptrEnd(){
  if(!ptr)return;const p=ptr;ptr=null;stage.classList.remove('pan');if(p.el)p.el.classList.remove('drag','resizing-node');
  if(p.resize&&p.moved){saveNodeScale(cur().id,p.id,p.node.s);if(window.WF)WF.saveLayout();toast(`${p.node.name}：${Math.round(p.node.s*100)}%`);return;}
  if(p.node&&p.moved){if(window.WF)WF.saveLayout();return;}
  if(!p.moved){S.inboxOpen=false;if(p.id){if(typeof window.__focusRunningOnNode==='function')window.__focusRunningOnNode(p.id);S.sel=p.id;}}
}
stage.addEventListener('dblclick',e=>{
  const rz=e.target.closest('.n-rz');if(!rz)return;const ne=rz.closest('.node');if(!ne)return;
  const sc=cur(),nid=ne.dataset.id,d=sc.defs[nid],l=sc.lay[nid];
  l.s=1;l.w=d.w;l.h=d.h;saveNodeScale(sc.id,nid,1);if(window.WF)WF.saveLayout();toast(`${l.name} 已恢复 100%`);
});
stage.addEventListener('pointerup',ptrEnd);stage.addEventListener('pointercancel',ptrEnd);
stage.addEventListener('wheel',e=>{
  if(e.target.closest('.ui'))return;e.preventDefault();
  const r=stage.getBoundingClientRect();zoomAt(e.clientX-r.left,e.clientY-r.top,Math.exp(-Math.max(-100,Math.min(100,e.deltaY))*(e.ctrlKey?0.01:0.0016)));
},{passive:false});
/* 画布尺寸变化时，若用户没有手动平移/缩放过，则自动重新适应 */
if(window.ResizeObserver)new ResizeObserver(()=>{const sc=S.scenes[S.scene];if(sc&&!sc.touched)fit();}).observe(stage);

/* 右侧面板手动拖拽调宽（固定默认 470px，可自由拉宽/拉窄，双击重置） */
function setPopWidth(px){
  const w=Math.max(360,Math.min(820,Math.round(px)));
  document.documentElement.style.setProperty('--pop-w',w+'px');
  try{localStorage.setItem('sl_pop_w',String(w));}catch(_){}
}
{
  try{const sw=+localStorage.getItem('sl_pop_w');if(sw>=360&&sw<=820)document.documentElement.style.setProperty('--pop-w',sw+'px');}catch(_){}
  const rz=$('#popResize');let rdrag=null;
  if(rz){
    rz.addEventListener('pointerdown',e=>{rdrag={x:e.clientX,w:pop.offsetWidth||470};rz.classList.add('drag');document.body.classList.add('resizing');try{rz.setPointerCapture(e.pointerId);}catch(_){}});
    rz.addEventListener('pointermove',e=>{if(!rdrag)return;setPopWidth(rdrag.w+(rdrag.x-e.clientX));});
    const endR=()=>{if(!rdrag)return;rdrag=null;rz.classList.remove('drag');document.body.classList.remove('resizing');};
    rz.addEventListener('pointerup',endR);rz.addEventListener('pointercancel',endR);
    rz.addEventListener('dblclick',()=>{setPopWidth(470);toast('工作区已恢复默认宽度 470px');});
  }
}

/* ================= 启动 ================= */
document.querySelectorAll('#toolbar button').forEach(b=>b.setAttribute('aria-label',b.dataset.tip));
initAll();
{
  const uv=loadUiView(),vw=stage.clientWidth,vh=stage.clientHeight;
  if(uv.scene&&S.scenes[uv.scene])S.scene=uv.scene;
  if('sel' in uv)S.sel=uv.sel;
  for(const k in S.scenes){
    const sc=S.scenes[k],sv=uv.views&&uv.views[k];
    if(sv&&sv.k>0&&(sv.touched||(sv.sw===vw&&sv.sh===vh))){sc.view={x:sv.x,y:sv.y,k:sv.k};sc.fitted=true;sc.touched=!!sv.touched;}
  }
}
build();
S.running=false;S.started=false;
let _ls='zh',_th='dark';try{_ls=localStorage.getItem('sl_lang')||'zh';_th=localStorage.getItem('sl_theme')||'dark';}catch(_){}
setTheme(_th);S.lang='zh';if(_ls==='en')setLang('en');
let _lastViewK='',_pvT=null;
function persistView(imm){
  const sc=cur();if(!sc||!posUser())return;
  const rl=sc.flows[sc.fi]&&sc.flows[sc.fi].realLead,lid=rl&&rl.id?rl.id:null;
  const v=sc.view,vx=Math.round(v.x),vy=Math.round(v.y),vk=+v.k.toFixed(4);
  const sig=`${S.scene}|${S.sel}|${lid||''}|${vx},${vy},${vk},${sc.touched?1:0}`;
  if(sig===_lastViewK&&!imm)return;
  const write=()=>{_lastViewK=sig;const patch={scene:S.scene,sel:S.sel,views:{[sc.id]:{x:vx,y:vy,k:vk,touched:!!sc.touched,sw:stage.clientWidth,sh:stage.clientHeight}}};if(lid)patch.leadId=lid;saveUiView(patch);};
  clearTimeout(_pvT);
  if(imm)write();else _pvT=setTimeout(write,300);
}
window.addEventListener('pagehide',()=>persistView(true));
window.addEventListener('beforeunload',()=>persistView(true));
let last=performance.now();S.anim=0;
function frame(now){
  requestAnimationFrame(frame);
  const dt=Math.min(.1,(now-last)/1000);last=now;
  S.anim=(S.anim||0)+dt;
  if(S.running)tick(dt*S.speed);
  try{render();persistView(false);}catch(err){if(!S._errShown){S._errShown=1;console.error(err);}}
}
requestAnimationFrame(frame);
/* 自测钩子：按模拟时钟快进（不影响演示） */
window.__sl={S,cur,F,A,C,cx,CFG,AI,WORK,tr,setLang,setTheme,advance(sec){for(let t=0;t<sec;t+=.05)tick(.05);render();},render,calc,parseCmd,cfgCheck,costItems,slots,fmtAt,fit,todo};
