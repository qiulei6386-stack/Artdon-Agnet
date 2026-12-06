/* Soulighting AI Workflow Center · js/robots.js — 精密科幻 AI Core / Mecha 矢量头像（48×48），唯一渐变 ID 确保放大锐利 */
'use strict';
let _rbUid=0;

/* 流程外壳轮廓：主框体 + 光学面罩区域；GPT 通用 Agent 使用专属全息神经网络球 */
const RB_SHELL={
  lead:(sg,vg)=>
    `<path class="rb-body" d="M12.5 34.5C13 30.8 16.2 29 22 29C27.8 29 31 30.8 31.5 34.5L32.4 39.2C32.5 40 31.9 40.6 31.1 40.6H12.9C12.1 40.6 11.5 40 11.6 39.2Z" fill="url(#${sg})"/>`+
    `<rect class="rb-core-slit" x="18" y="34" width="8" height="2" rx="1"/>`+
    `<rect class="rb-head" x="8.5" y="10.5" width="27" height="19.5" rx="9" fill="url(#${sg})"/>`+
    `<rect class="rb-visor" x="11.5" y="14" width="21" height="11.5" rx="5.6" fill="url(#${vg})"/>`+
    `<path class="rb-glint" d="M14 15.8H26.5"/>`,
  quote:(sg,vg)=>
    `<path class="rb-body" d="M12 34L15 29.5H29L32 34V39.5C32 40.1 31.5 40.6 30.9 40.6H13.1C12.5 40.6 12 40.1 12 39.5Z" fill="url(#${sg})"/>`+
    `<rect class="rb-core-slit" x="18" y="34.2" width="8" height="2" rx="1"/>`+
    `<polygon class="rb-head" points="12.5,10.5 31.5,10.5 36,15 36,26.5 31.5,30 12.5,30 8,26.5 8,15" fill="url(#${sg})"/>`+
    `<polygon class="rb-visor" points="14,14 30,14 33,16.8 33,24.2 30,26.2 14,26.2 11,24.2 11,16.8" fill="url(#${vg})"/>`+
    `<path class="rb-glint" d="M14.5 15.6H27.5"/>`,
  doc:(sg,vg)=>
    `<path class="rb-body" d="M12.5 34.5L15.5 29.5H28.5L31.5 34.5V39.5C31.5 40.1 31 40.6 30.4 40.6H13.6C13 40.6 12.5 40.1 12.5 39.5Z" fill="url(#${sg})"/>`+
    `<rect class="rb-core-slit" x="18" y="34.2" width="8" height="2" rx="1"/>`+
    `<polygon class="rb-head" points="14,10 30,10 36,20.2 30,30.2 14,30.2 8,20.2" fill="url(#${sg})"/>`+
    `<polygon class="rb-visor" points="15.5,13.5 28.5,13.5 32.5,20.2 28.5,26.5 15.5,26.5 11.5,20.2" fill="url(#${vg})"/>`+
    `<path class="rb-glint" d="M16 15.4H26"/>`
};

/* 右下角功能微章（归一化到以 (37,37) 为中心、7.5 半径内的高精度矢量图标） */
const RB_ROLE={
  lens:'<circle cx="36.2" cy="36.2" r="2.2"/><path d="M37.9 37.9l2 2"/>',
  chart:'<path d="M34.4 39.5v-2.6M37 39.5v-5M39.6 39.5v-3.6"/>',
  check:'<path d="M34.2 37.2l1.8 1.9 3.8-4.2"/>',
  mail:'<rect x="33.5" y="34.5" width="7" height="5" rx=".9"/><path d="M33.8 35l3.2 2.4 3.2-2.4"/>',
  chat:'<path d="M33.8 34.6h6.4v4.1h-3.6l-1.5 1.5v-1.5h-1.3z"/>',
  gear:'<circle cx="37" cy="37" r="1.7"/><path d="M37 33.8v1.1M37 39.1v1.1M33.8 37h1.1M39.1 37h1.1M34.8 34.8l.8.8M38.4 38.4l.8.8M39.2 34.8l-.8.8M35.6 38.4l-.8.8"/>',
  coin:'<circle cx="37" cy="37" r="3"/><path d="M37 35.3v3.4M35.8 36.2h2.4"/>',
  doc:'<path d="M34.6 33.8h3.3l1.5 1.5v4.8h-4.8z"/><path d="M35.8 36.6h2.4M35.8 38.2h2.4"/>',
  stamp:'<path d="M35.8 34.2h2.4v2.1l1.4 1.6h-5.2l1.4-1.6zM34 39.6h6"/>',
  clock:'<circle cx="37" cy="37" r="3"/><path d="M37 35.2v1.9l1.3.9"/>',
  box:'<path d="M37 33.8l2.9 1.5v3.4L37 40.2l-2.9-1.5v-3.4zM34.1 35.3l2.9 1.5 2.9-1.5M37 36.8v3.4"/>',
  term:'<rect x="33.6" y="34.3" width="6.8" height="5.4" rx="1"/><path d="M35 36.1l1.2.9-1.2.9M37.2 38.1h1.8"/>',
  up:'<path d="M37 39.6v-5.2M34.8 36.4L37 34.2l2.2 2.2M34.4 40.2h5.2"/>',
  cube:'<path d="M37 33.8l2.8 1.6v3.2L37 40.2l-2.8-1.6v-3.2zM34.2 35.4l2.8 1.6 2.8-1.6M37 37v3.2"/>',
  sun:'<circle cx="37" cy="37" r="1.5"/><path d="M37 33.6v1.1M37 39.3v1.1M33.6 37h1.1M39.3 37h1.1M34.6 34.6l.8.8M38.6 38.6l.8.8M39.4 34.6l-.8.8M35.4 38.6l-.8.8"/>',
  cam:'<path d="M33.8 35.6h1.6l.6-1h2l.6 1h1.6v4.1h-6.4z"/><circle cx="37" cy="37.6" r="1.2"/>',
  pen:'<path d="M34.5 39.5l.5-2 3.5-3.5 1.5 1.5-3.5 3.5z"/>',
  ruler:'<path d="M33.6 35.6h6.8v2.8h-6.8zM35.3 35.6v1.2M37 35.6v1.6M38.7 35.6v1.2"/>',
  book:'<path d="M37 35c-1-.6-2.1-.6-3.2 0v4.6c1.1-.6 2.2-.6 3.2 0 1-.6 2.1-.6 3.2 0V35c-1.1-.6-2.2-.6-3.2 0zM37 35v4.6"/>',
  spark:'<path d="M37 33.6l.8 2.6 2.6.8-2.6.8-.8 2.6-.8-2.6-2.6-.8 2.6-.8z"/>'
};

/* 节点 → [功能图标, 主题色相] */
const ROBOT={
  src:['lens',198],enr:['chart',252],crm:['check',38],out:['mail',190],rep:['chat',282],match:['gear',165],
  cfg:['check',168],cost:['coin',42],quo:['doc',215],appr:['stamp',38],conf:['clock',278],ord:['box',154],
  cmd:['term',215],gpt:['spark',192],
  up:['up',204],mdl:['cube',252],mat:['sun',42],rnd:['cam',332],cad:['pen',192],dim:['ruler',168],ds:['doc',215],dappr:['stamp',38],lib:['book',154]
};

/* 光学面罩瞳孔与运行光束 */
const RB_EYES='<g class="rb-eyes">'+
  '<g class="rb-e rb-e-n"><rect x="15.2" y="18.2" width="4.4" height="3.2" rx="1.6"/><rect x="24.4" y="18.2" width="4.4" height="3.2" rx="1.6"/></g>'+
  '<path class="rb-e rb-e-h" d="M15 20.6c.8-2 3.6-2 4.4 0M24.6 20.6c.8-2 3.6-2 4.4 0"/>'+
  '<path class="rb-e rb-e-x" d="M15.6 18l3.4 3.4m0-3.4l-3.4 3.4M25 18l3.4 3.4m0-3.4l-3.4 3.4"/>'+
  '<path class="rb-e rb-e-s" d="M15.4 19.8h4M24.6 19.8h4"/></g>'+
  '<line class="rb-scan-bar" x1="13" y1="19.8" x2="31" y2="19.8"/>';

function gptCoreSVG(sg,vg){
  return `<ellipse class="rb-gpt-ring" cx="22" cy="22" rx="16.5" ry="6.2" transform="rotate(-24 22 22)"/>`+
    `<circle class="rb-head" cx="22" cy="22" r="12.5" fill="url(#${sg})"/>`+
    `<circle class="rb-visor" cx="22" cy="22" r="8.8" fill="url(#${vg})"/>`+
    `<path class="rb-gpt-star" d="M22 15.2L23.7 20.3L28.8 22L23.7 23.7L22 28.8L20.3 23.7L15.2 22L20.3 20.3Z"/>`+
    `<path class="rb-glint" d="M16.5 16.8A7 7 0 0 1 25.5 15.5"/>`;
}

function robotSVG(scene,id){
  const r=ROBOT[id]||['gear',215],uid=++_rbUid,sg='rbs'+uid,vg='rbv'+uid;
  const isGpt=id==='gpt',body=isGpt?gptCoreSVG(sg,vg):(RB_SHELL[scene]||RB_SHELL.lead)(sg,vg)+RB_EYES;
  return `<svg class="bot${isGpt?' bot-gpt':''}" viewBox="0 0 48 48" shape-rendering="geometricPrecision" style="--rb:hsl(${r[1]} 82% 64%);--rbl:hsl(${r[1]} 72% 45%)" aria-hidden="true">`+
    `<defs><linearGradient id="${sg}" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="var(--rb-s1)"/><stop offset="100%" stop-color="var(--rb-s2)"/></linearGradient>`+
    `<linearGradient id="${vg}" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="var(--rb-v1)"/><stop offset="100%" stop-color="var(--rb-v2)"/></linearGradient></defs>`+
    `<circle class="rb-orbit" cx="22" cy="22" r="19.5" stroke-dasharray="28 16 10 22"/>`+
    `<g class="rb-all">${body}</g>`+
    `<g class="rb-medallion"><circle class="rb-med-bg" cx="37" cy="37" r="6.8"/><g class="rb-tool">${RB_ROLE[r[0]]||RB_ROLE.gear}</g></g>`+
    `<g class="rb-flag rb-flag-a"><circle cx="38.5" cy="8.5" r="4.8"/><path d="M38.5 6.2v2.7M38.5 10.6v.4"/></g>`+
    `<g class="rb-flag rb-flag-ok"><circle cx="38.5" cy="8.5" r="4.8"/><path d="M36.5 8.6l1.4 1.5 2.6-3"/></g>`+
    `<circle class="rb-flag rb-flag-z" cx="38.5" cy="8.5" r="2.2"/></svg>`;
}

const RB_MOOD={run:'运行中',wait:'等待响应',rev:'待你确认',done:'已完成',fail:'执行异常',idle:'待命'};
const robotMood=w=>{const live=!!(window.__slApi&&window.__slApi.B&&window.__slApi.B.tok);return w.held||(!S.running&&!live)?'已暂停':RB_MOOD[w.cls]||'待命';};
function robotLegend(){
  const it=[['idle','待命','cmd','quote'],['run','运行中','src','lead'],['wait','等待响应','conf','lead'],['rev','待你确认','appr','quote'],['done','已完成','lib','doc'],['fail','执行异常','rnd','doc']];
  return '<div class="rbrow">'+it.map(([c,t,id,sc])=>`<span class="rbw st-${c}">${robotSVG(sc,id)}<small>${t}</small></span>`).join('')+'</div>';
}
