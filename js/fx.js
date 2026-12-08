/* Soulighting AI Workflow Center · js/fx.js — 流转动画与操作反馈：连线粒子、交接彗星、节点状态切换特效、完成庆祝、浮层 / 待办 / 指令卡反馈 */
'use strict';
/* 持续性的流动由模拟时钟驱动（暂停即停）；一次性的反馈用 CSS 动画（css/fx.css）。系统开启「减少动态效果」时全部关闭 */
const FXS={key:'',prev:{},hand:{},clock:0,todo:-1,popId:null,popF:'',dock:{},rm:!!(window.matchMedia&&matchMedia('(prefers-reduced-motion: reduce)').matches)};
const FXS_NODE=['fx-run','fx-wait','fx-rev','fx-done','fx-fail','fx-idle','fx-held'];
function fxRestart(el,cls,drop){el.classList.remove(cls,...(drop||[]));void el.offsetWidth;el.classList.add(cls);}
/* 从节点向外迸发的小光点：整条流程走完，或人工审批通过时出现 */
function fxBurst(el,n,col){
  const b=document.createElement('div');b.className='burst';b.style.setProperty('--c',col);
  for(let i=0;i<n;i++){const s=document.createElement('i');s.style.setProperty('--a',(360/n*i+14)+'deg');s.style.setProperty('--d',(30+(i*37)%26)+'px');b.append(s);}
  el.append(b);setTimeout(()=>b.remove(),1000);
}
/* 切换场景：节点依次入场，连线淡入 */
function fxEnter(sc){
  if(FXS.rm)return;let i=0;
  for(const id of sc.order)els.n[id].el.style.setProperty('--i',i++);
  fxRestart(world,'enter',['swap']);clearTimeout(FXS.te);FXS.te=setTimeout(()=>world.classList.remove('enter'),900);
}
const fxClock=()=>S.running?S.clock:((window.__slApi&&window.__slApi.B&&window.__slApi.B.tok)?(S.anim||0):S.clock);
/* 节点状态变化：播放一次对应特效，并登记「交接」，让上游连线跑一颗彗星过来 */
function fxNodes(sc,f,vs){
  const clk=fxClock(),key=sc.id+'|'+f.id,back=clk<FXS.clock;let quiet=back;FXS.clock=clk;
  if(back)FXS.hand={};
  if(FXS.key!==key){ /* 换了客户或场景：只做一次整体过渡，不逐个放特效 */
    if(!FXS.rm&&FXS.key.split('|')[0]===sc.id){fxRestart(world,'swap',['enter']);clearTimeout(FXS.ts);FXS.ts=setTimeout(()=>world.classList.remove('swap'),420);}
    FXS.key=key;FXS.prev={};FXS.hand={};quiet=true;
  }
  for(const id in vs){
    const w=vs[id],st=w.held?'held':w.cls,pv=FXS.prev[id];FXS.prev[id]=st;
    if(quiet||FXS.rm||pv===undefined||pv===st)continue;
    const r=els.n[id],el=r.el;
    if(pv==='idle'&&st!=='idle'&&st!=='held'&&!sc.defs[id].agg)FXS.hand[id]=clk; /* 这一步被唤醒：上游连线跑一颗彗星过来 */
    fxRestart(el,'fx-'+st,FXS_NODE);fxRestart(r.bd,'bump');
    clearTimeout(el._fx);el._fx=setTimeout(()=>{el.classList.remove(...FXS_NODE);r.bd.classList.remove('bump');},1200); /* 页面在后台时 animationend 可能不触发，定时兜底 */
    if(st==='done'){const last=!sc.edges.some(e=>e.a===id&&!e.res);if(last)fxBurst(el,16,'var(--done)');else if(pv==='rev')fxBurst(el,9,'var(--done)');}
    else if(st==='fail')fxBurst(el,7,'var(--fail)');
  }
}
/* 连线：运行中的连线上有三颗匀速流动的光点；下游节点刚启动时，一段发光的拖尾带着彗星头从上游冲到下游 */
function fxEdge(o,c){
  if(FXS.rm||o.e.res)return;
  if(!o.fx){const mk=(t,cl,r)=>{const e=document.createElementNS(NS,t);e.setAttribute('class',cl);if(r)e.setAttribute('r',r);edgeG.append(e);return e;};
    o.fx={tr:mk('path','e-trail'),hd:mk('circle','e-comet',4.6),dots:[0,1,2].map(()=>mk('circle','e-dot',2.7)),bk:mk('path','e-back'),dk:[mk('circle','e-dock',7),mk('circle','e-dock',7)]};}
  const x=o.fx;if(x.d!==o._d){x.d=o._d;x.tr.setAttribute('d',o._d);x.bk.setAttribute('d',o._d);x.len=o.b.getTotalLength();
    [0,x.len].forEach((at,i)=>{const p=o.b.getPointAtLength(at);x.dk[i].setAttribute('cx',p.x.toFixed(1));x.dk[i].setAttribute('cy',p.y.toFixed(1));});}
  /* 联动同步：运行中的连线两端显示对接环，数据点沿线反向回传（与正向光脉冲形成双向流） */
  const sy=c==='act';if(x.sy!==sy){x.sy=sy;const v=sy?'inline':'none';x.bk.style.display=v;x.dk[0].style.display=x.dk[1].style.display=v;}
  if(sy)x.bk.setAttribute('stroke-dashoffset',(fxClock()*46%72).toFixed(1));
  const pend=c==='pend',act=c==='act'||pend,clk=fxClock(),sp=pend?.14:Math.min(.5,150/Math.max(120,x.len)),nd=pend?1:3;
  if(x.c!==c){x.c=c;for(const d of x.dots)d.setAttribute('class','e-dot'+(pend?' pend':''));}
  for(let i=0;i<3;i++){const d=x.dots[i];
    if(!act||i>=nd){if(d._on){d._on=0;d.style.display='none';}continue;}
    const p=o.b.getPointAtLength(((clk*sp+i/3)%1)*x.len);d.setAttribute('cx',p.x.toFixed(1));d.setAttribute('cy',p.y.toFixed(1));
    if(!d._on){d._on=1;d.style.display='inline';}}
  const t0=FXS.hand[o.e.b],p=t0==null?2:(clk-t0)/Math.max(.6,x.len/900);
  if(p>=0&&p<=1){
    const seg=Math.min(64,x.len*.5),at=p*(x.len+seg),h=o.b.getPointAtLength(Math.min(x.len,at));
    x.tr.setAttribute('stroke-dasharray',`${seg.toFixed(1)} ${(x.len+seg*2).toFixed(1)}`);x.tr.setAttribute('stroke-dashoffset',(seg-at).toFixed(1));
    x.hd.setAttribute('cx',h.x.toFixed(1));x.hd.setAttribute('cy',h.y.toFixed(1));
    x.tr.style.display='inline';x.hd.style.display=at<=x.len?'inline':'none';x.on=1;
  }else if(x.on){x.on=0;x.tr.style.display='none';x.hd.style.display='none';}
}
/* 界面反馈：待办数量变化、详情浮层弹出、指令卡结果块状态变化 */
function fxUI(){
  if(FXS.rm)return;
  const n=todo().length;if(FXS.todo>=0&&n!==FXS.todo)fxRestart($('#bInbox'),n>FXS.todo?'ping':'bump',['ping','bump']);FXS.todo=n;
  const id=pop.hidden?null:S.scene+'|'+S.sel,fk=id&&(id+'|'+cur().fi);
  if(id&&!FXS.popId)fxRestart(pop,'open',['pin']);else if(fk&&fk!==FXS.popF)fxRestart(pop,'pin',['open']);FXS.popId=id;FXS.popF=fk;
  if(pop.classList.contains('pin')||pop.classList.contains('open')){clearTimeout(pop._fx);pop._fx=setTimeout(()=>pop.classList.remove('pin','open'),450);}
  if(!$('#dkRes').hidden&&!$('#dkBody').hidden)for(const k of ['rb1','rb2','rb3','rb4']){
    const el=$('#'+k),b=el.querySelector('h4 .badge'),v=b?b.className:'';
    if(FXS.dock[k]!==undefined&&v&&FXS.dock[k]!==v)fxRestart(el,'flash');FXS.dock[k]=v;}
}
/* 一次性特效结束后摘掉类名，避免之后被别的动画规则重放 */
document.addEventListener('animationend',e=>{
  const t=e.target,c=t.classList;if(!c)return;
  if(c.contains('node')&&/^fx-/.test(e.animationName))c.remove(...FXS_NODE);
  else if(e.animationName==='fx-bump'||e.animationName==='fx-ping')c.remove('bump','ping');
  else if(e.animationName==='fx-tap')c.remove('tap');
  else if(e.animationName==='fx-flash')c.remove('flash');
  else if(t.id==='pop'||t.id==='pScroll')$('#pop').classList.remove('pin','open');
});
/* 按钮按下的反馈 */
document.addEventListener('click',e=>{const b=e.target.closest('button');if(b&&!b.disabled&&!FXS.rm)fxRestart(b,'tap');},true);
