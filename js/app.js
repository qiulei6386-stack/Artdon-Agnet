/* Soulighting AI Workflow Center · js/app.js — DOM 事件监听、画布拖拽 / 缩放交互与主循环启动 */
'use strict';
/* ================= 交互 ================= */
let tt;function toast(t){const el=$('#toast');el.textContent=t;el.classList.add('on');clearTimeout(tt);tt=setTimeout(()=>el.classList.remove('on'),3000);}
document.addEventListener('click',e=>{
  const b=e.target.closest('[data-act]');if(!b||b.disabled)return;
  const f=A[b.dataset.act];if(f)f(b.dataset.v);
});
$('#modal').addEventListener('click',e=>{if(e.target.id==='modal')closeModal();});
document.addEventListener('keydown',e=>{if(e.key==='Escape'){if(S.modal)closeModal();else if(S.inboxOpen)S.inboxOpen=false;else S.sel=null;}
  if(e.key==='Enter'&&!e.shiftKey&&e.target.id==='cmd'){e.preventDefault();A.sendCmd();}});
document.addEventListener('input',e=>{
  const t=e.target;
  if(t.dataset.p)onParam(t.dataset.p,t.value);
  else if(t.dataset.ed){const l=cur().lay[S.sel];if(!l)return;const k=t.dataset.ed;
    if(k==='name')l.name=t.value||cur().defs[S.sel].name;else if(k==='dur')l.dur=Math.max(1,Math.min(60,+t.value||1));else l.params[+k.slice(1)].v=t.value;}
});
document.addEventListener('change',e=>{
  const t=e.target;
  if(t.id==='fsel'){const sc=cur();sc.fi=+t.value;S.sel=null;toast('已切换到：'+F().label);}
  else if(t.dataset.plan){const c=cx('out');if(c.n.status!=='review')return;const el=$('#letter');if(el)c.D.letter=el.value;c.D.plan[t.dataset.plan]=t.value;mkTouches(c.D);WORK.out();}
  else if(t.dataset.cfg){const path=t.dataset.cfg.split('.');let o=CFG;for(const k of path.slice(0,-1))o=o[k];o[path[path.length-1]]=t.type==='checkbox'?t.checked:t.value.trim();
    if(path[0]==='tasks'&&path[2]==='prov')CFG.tasks[path[1]].model='';saveCfg();
    if(S.modal==='cfg'&&(t.tagName==='SELECT'||t.type==='checkbox'))WORK.cfg();}
  else if(t.dataset.m){const f=S.scenes.quote.flows[0];if(f.nodes.quo.status==='review'){f.data.margin=Math.max(5,Math.min(60,+t.value||28))/100;L(C(S.scenes.quote,f,'quo'),'info',`草稿修改：目标利润率改为 ${Math.round(f.data.margin*100)}%`);}}
});
let ptr=null;
stage.addEventListener('pointerdown',e=>{
  if(e.button!==0||e.target.closest('.ui'))return;
  const ne=e.target.closest('.node'),sc=cur();
  ptr={x:e.clientX,y:e.clientY,moved:false,id:ne?ne.dataset.id:null,node:ne?sc.lay[ne.dataset.id]:null,el:ne,ox:0,oy:0};
  if(ptr.node){ptr.ox=ptr.node.x;ptr.oy=ptr.node.y;}else{ptr.ox=sc.view.x;ptr.oy=sc.view.y;}
  try{stage.setPointerCapture(e.pointerId);}catch(_){}
});
stage.addEventListener('pointermove',e=>{
  if(!ptr)return;const dx=e.clientX-ptr.x,dy=e.clientY-ptr.y,sc=cur();
  if(!ptr.moved&&Math.hypot(dx,dy)<4)return;
  if(!ptr.moved){ptr.moved=true;if(ptr.el)ptr.el.classList.add('drag');else stage.classList.add('pan');}
  if(ptr.node){ptr.node.x=Math.round(ptr.ox+dx/sc.view.k);ptr.node.y=Math.round(ptr.oy+dy/sc.view.k);}
  else{sc.view.x=ptr.ox+dx;sc.view.y=ptr.oy+dy;sc.touched=true;}
});
function ptrEnd(){
  if(!ptr)return;const p=ptr;ptr=null;stage.classList.remove('pan');if(p.el)p.el.classList.remove('drag');
  if(!p.moved){S.inboxOpen=false;if(p.id)S.sel=S.sel===p.id?null:p.id;else S.sel=null;}
}
stage.addEventListener('pointerup',ptrEnd);stage.addEventListener('pointercancel',ptrEnd);
stage.addEventListener('wheel',e=>{
  if(e.target.closest('.ui'))return;e.preventDefault();
  const r=stage.getBoundingClientRect();zoomAt(e.clientX-r.left,e.clientY-r.top,Math.exp(-Math.max(-100,Math.min(100,e.deltaY))*(e.ctrlKey?0.01:0.0016)));
},{passive:false});
/* 画布尺寸变化时，若用户没有手动平移/缩放过，则自动重新适应 */
if(window.ResizeObserver)new ResizeObserver(()=>{const sc=S.scenes[S.scene];if(sc&&!sc.touched)fit();}).observe(stage);

/* ================= 启动 ================= */
document.querySelectorAll('#toolbar button').forEach(b=>b.setAttribute('aria-label',b.dataset.tip));
initAll();build();
S.running=false;S.started=false;
let _ls='zh',_th='dark';try{_ls=localStorage.getItem('sl_lang')||'zh';_th=localStorage.getItem('sl_theme')||'dark';}catch(_){}
setTheme(_th);S.lang='zh';if(_ls==='en')setLang('en');
let last=performance.now();S.anim=0;
function frame(now){
  const dt=Math.min(.1,(now-last)/1000);last=now;
  S.anim=(S.anim||0)+dt;
  if(S.running)tick(dt*S.speed);
  render();requestAnimationFrame(frame);
}
requestAnimationFrame(frame);
/* 自测钩子：按模拟时钟快进（不影响演示） */
window.__sl={S,cur,F,A,C,cx,CFG,AI,WORK,tr,setLang,setTheme,advance(sec){for(let t=0;t<sec;t+=.05)tick(.05);render();},render,calc,parseCmd,cfgCheck,costItems,slots,fmtAt,fit,todo};
