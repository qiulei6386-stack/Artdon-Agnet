/* Soulighting AI Workflow Center · js/topmenu.js — 顶栏下拉菜单：流程 / 工作台 / 界面设置。原按钮（id、data-act）不变，只是收进下拉面板 */
'use strict';
(function(){
const top=document.getElementById('top');if(!top)return;
const dds=[...top.querySelectorAll('.tm-dd')];
function close(except){dds.forEach(d=>{if(d!==except&&d.classList.contains('open')){d.classList.remove('open');d.querySelector('.tm-trig').setAttribute('aria-expanded','false');}});}
function toggle(d){const o=!d.classList.contains('open');close(d);d.classList.toggle('open',o);d.querySelector('.tm-trig').setAttribute('aria-expanded',String(o));
  if(o)place(d);}
/* 面板用 fixed 定位贴在按钮下方：顶栏可以横向滚动（窄屏），面板也不会被裁掉 */
function place(d){const m=d.querySelector('.tm-menu'),r=d.querySelector('.tm-trig').getBoundingClientRect(),w=m.offsetWidth;
  const left=d.classList.contains('tm-r')?r.right-w:r.left;m.style.top=Math.round(r.bottom+6)+'px';m.style.left=Math.round(Math.max(6,Math.min(left,innerWidth-w-6)))+'px';}
document.addEventListener('click',e=>{
  const t=e.target.closest('.tm-trig');
  if(t&&top.contains(t)){toggle(t.closest('.tm-dd'));return;}
  const it=e.target.closest('.tm-menu [data-act]');
  if(it&&top.contains(it)){close();return;}
  if(!e.target.closest('.tm-menu'))close();
});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&dds.some(d=>d.classList.contains('open'))){close();e.stopPropagation();}},true);
addEventListener('resize',()=>close());top.addEventListener('scroll',()=>close(),{passive:true});

/* 流程按钮上显示当前流程名；工作台按钮在「未读背调」等有新内容时亮一个小点 */
const nav=document.getElementById('scenes'),lbl=document.getElementById('tmSceneLbl');
const work=document.getElementById('tmWork'),dot=document.getElementById('tmWorkDot');
function paint(){
  const on=nav&&(nav.querySelector('button.on[data-act="scene"]')||nav.querySelector('button[data-act="scene"]'));
  if(on&&lbl){const txt=[...on.childNodes].filter(n=>n.nodeType===3).map(n=>n.nodeValue).join('').trim();if(lbl.textContent!==txt)lbl.textContent=txt;}
  if(work&&dot){const n=work.querySelectorAll('button.has:not([hidden])').length;dot.classList.toggle('on',n>0);}
}
const mo=new MutationObserver(()=>{mo.disconnect();paint();watch();});
function watch(){if(nav)mo.observe(nav,{subtree:true,childList:true,attributes:true,attributeFilter:['class'],characterData:true});
  if(work)mo.observe(work,{subtree:true,childList:true,attributes:true,attributeFilter:['class','hidden']});}
paint();watch();
})();
