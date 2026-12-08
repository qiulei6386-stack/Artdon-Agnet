/* Soulighting AI Workflow Center · js/skins.js — AGENT 外观切换（8 种，实时预览）+ 联动同步效果开关；选择保存在本机 */
'use strict';
(function(){
const SK=window.SK={open:false};
const LIST=[
  ['hud','HUD 标准','四角定位框的全息面板'],
  ['capsule','能量胶囊','圆头舱体，机器人在发光圆舱里'],
  ['hex','蜂巢六边','左右收尖的六边形装甲片'],
  ['armor','切角装甲','对角切掉的赛博装甲板'],
  ['slant','疾速斜切','向前倾的平行四边形，带能量条'],
  ['orb','全息圆核','圆形能量核心加悬浮文字'],
  ['star','星芒徽章','机器人身后是旋转的星芒'],
  ['wire','线框终端','透明虚线框与等宽字，最轻的一种']
];
const get=(k,d)=>{try{return localStorage.getItem(k)||d;}catch(_){return d;}};
const set=(k,v)=>{try{localStorage.setItem(k,v);}catch(_){}};
let cur=get('sl_skin','hud'),sync=get('sl_sync','1')!=='0';
if(!LIST.some(x=>x[0]===cur))cur='hud';
function apply(){nodesEl.dataset.skin=cur;stage.classList.toggle('nosync',!sync);}
apply();

/* 预览：用真实卡片结构 + 同一套样式缩小显示，所见即所得 */
const sample=k=>`<div class="sk-prev" data-skin="${k}"><div class="node st-run lk" style="position:relative;left:0;top:0;width:268px;height:134px">
  <div class="nh"><span class="ic">${robotSVG('sk','out','sk_'+k)}</span><span class="no">4</span><span class="nm">营销触达</span><span class="ty m-ai" data-notr>GPT</span></div>
  <div class="tk">为客户匹配产品并写开发信</div>
  <div class="nf"><span class="badge s-run">处理中</span><span class="oth"></span><span class="pc">46%</span></div>
  <div class="bar"><i style="width:46%"></i></div><span class="n-lk"><i></i><i></i><i></i><b>SYNC</b></span></div></div>`;
function panel(){
  let p=document.getElementById('skPanel');
  if(!p){p=document.createElement('div');p.id='skPanel';p.className='ui card';stage.append(p);
    p.addEventListener('change',e=>{if(e.target.id==='skSync'){sync=e.target.checked;set('sl_sync',sync?'1':'0');apply();toast(sync?'已开启联动同步效果':'已关闭联动同步效果');}});}
  p.innerHTML=`<h6>AGENT 外观<small>${LIST.length} 种 · 保存在这台设备上</small></h6>
    <div class="sk-grid">${LIST.map(([k,n,d])=>`<button class="sk-tile${k===cur?' on':''}" data-act="skApply" data-v="${k}" title="${d}">${sample(k)}<b>${n}</b></button>`).join('')}</div>
    <h6>联动同步</h6>
    <label class="sk-sync"><input type="checkbox" id="skSync"${sync?' checked':''}><span>AGENT 干活时显示联动同步<small>交接中的一对 AGENT 同时亮起 SYNC 标记和信号波，连线两端出现对接环，并有数据点反向回传</small></span></label>`;
  p.hidden=false;
}
function close(){SK.open=false;const p=document.getElementById('skPanel');if(p)p.hidden=true;const b=document.querySelector('#toolbar [data-act="skOpen"]');if(b)b.classList.remove('on');}
Object.assign(A,{
  skOpen(){if(SK.open)return close();if(window.LY&&LY.open)A.lyOpen();SK.open=true;const b=document.querySelector('#toolbar [data-act="skOpen"]');if(b)b.classList.add('on');panel();},
  skApply(k){const it=LIST.find(x=>x[0]===k);if(!it)return;cur=k;set('sl_skin',k);apply();if(SK.open)panel();toast('AGENT 外观已切换为「'+it[1]+'」');}
});
{const ly=A.lyOpen;if(ly)A.lyOpen=function(){if(SK.open)close();return ly.apply(this,arguments);};}
document.addEventListener('pointerdown',e=>{if(SK.open&&!e.target.closest('#skPanel,#toolbar'))close();},true);
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&SK.open)close();});
})();
