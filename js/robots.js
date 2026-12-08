/* Soulighting AI Workflow Center · js/robots.js — 合成每个 Agent 专属机器人与三大核心状态（待命/干活/审核） */
'use strict';

const RB_EYES='<g class="rb-eyes">'+
  '<g class="rb-e rb-e-n"><rect x="18.2" y="20.8" width="4.8" height="3.4" rx="1.7"/><rect x="29" y="20.8" width="4.8" height="3.4" rx="1.7"/></g>'+
  '<path class="rb-e rb-e-h" d="M18 23.2c1-2.2 3.8-2.2 4.8 0M29.2 23.2c1-2.2 3.8-2.2 4.8 0"/>'+
  '<path class="rb-e rb-e-x" d="M18.8 20.6l3.6 3.6m0-3.6l-3.6 3.6M29.6 20.6l3.6 3.6m0-3.6l-3.6 3.6"/>'+
  '<path class="rb-e rb-e-s" d="M18.4 22.5h4.4M29.2 22.5h4.4"/></g>'+
  '<line class="rb-scan-bar" x1="16" y1="22.5" x2="36" y2="22.5"/>';

/* 干活装置：双臂敲击全息控制台 + 键位闪烁 + 上升数据碎片 + 头顶全息投影窗（仅「干活中」显示） */
const RB_ARMS='<g class="rb-arms"><path class="rb-arm rb-arm-l" d="M16.8 38.2L12.6 42.6L17.6 46.2"/><path class="rb-arm rb-arm-r" d="M35.2 38.2L39.4 42.6L34.4 46.2"/></g>';
const RB_WORK='<g class="rb-work">'+
  '<path class="rb-holo-beam" d="M20 12.5L9 2.5H43L32 12.5Z"/>'+
  '<rect class="rb-holo-win" x="9" y="-6.5" width="34" height="9" rx="1.6"/>'+
  '<path class="rb-holo-txt" d="M12 -3.6H24M12 -.6H30M27 -3.6H34"/>'+
  '<path class="rb-con" d="M14.5 46.2H37.5L40 51.2H12Z"/>'+
  '<g class="rb-keys"><rect x="16" y="47.6" width="3" height="1.6" rx=".4"/><rect x="20.6" y="47.6" width="3" height="1.6" rx=".4"/><rect x="25.2" y="47.6" width="3" height="1.6" rx=".4"/><rect x="29.8" y="47.6" width="3" height="1.6" rx=".4"/><rect x="34.2" y="47.6" width="2.6" height="1.6" rx=".4"/></g>'+
  '<g class="rb-bits"><rect x="7" y="38" width="1.8" height="1.8"/><rect x="44" y="34" width="1.6" height="1.6"/><rect x="5" y="30" width="1.4" height="1.4"/><rect x="46" y="26" width="1.8" height="1.8"/></g></g>';

function gptCoreSVG(sg,vg){
  return `<ellipse class="rb-gpt-ring" cx="26" cy="26" rx="19" ry="7.2" transform="rotate(-24 26 26)"/>`+
    `<ellipse class="rb-gpt-ring2" cx="26" cy="26" rx="19" ry="7.2" transform="rotate(34 26 26)"/>`+
    `<circle class="rb-head" cx="26" cy="26" r="14" fill="url(#${sg})"/>`+
    `<circle class="rb-visor" cx="26" cy="26" r="10" fill="url(#${vg})"/>`+
    `<path class="rb-gpt-star" d="M26 18.2L27.9 24.1L33.8 26L27.9 27.9L26 33.8L24.1 27.9L18.2 26L24.1 24.1Z"/>`+
    `<path class="rb-glint" d="M19.8 20A7.8 7.8 0 0 1 30 18.6"/>`;
}

function robotSVG(scene,id,slot){
  const {RB_ART,RB_ROLE,ROBOT}=window.RB_DATA;
  const r=ROBOT[id]||['gear',216],gk=(String(scene||'s')+'_'+String(id||'n')+(slot?'_'+slot:'')).replace(/[^a-zA-Z0-9_]/g,'_'),sg='rbs_'+gk,vg='rbv_'+gk;
  const isGpt=id==='gpt',shellFn=RB_ART[id]||RB_ART.cfg;
  const body=isGpt?gptCoreSVG(sg,vg):RB_ARMS+shellFn(sg,vg)+RB_EYES;
  return `<svg class="bot${isGpt?' bot-gpt':''}" viewBox="0 0 56 56" shape-rendering="geometricPrecision" style="--rb:hsl(${r[1]} 84% 64%);--rbl:hsl(${r[1]} 74% 44%)" aria-hidden="true">`+
    `<defs><linearGradient id="${sg}" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="var(--rb-s1)"/><stop offset="100%" stop-color="var(--rb-s2)"/></linearGradient>`+
    `<linearGradient id="${vg}" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="var(--rb-v1)"/><stop offset="100%" stop-color="var(--rb-v2)"/></linearGradient></defs>`+
    `<circle class="rb-rev-ping" cx="26" cy="26" r="21"/>`+
    `<circle class="rb-orbit-1" cx="26" cy="26" r="23.5" stroke-dasharray="32 18 12 24"/>`+
    `<circle class="rb-orbit-2" cx="26" cy="26" r="20.5" stroke-dasharray="18 22 10 18"/>`+
    `<ellipse class="rb-thrust" cx="26" cy="48.5" rx="9.5" ry="2.2"/>`+
    RB_WORK+`<g class="rb-all">${body}</g>`+
    `<g class="rb-link"><circle cx="9" cy="14" r="1.5"/><path d="M5.2 14.8a4 4 0 0 1 3-4.4"/><path d="M1.6 15.6a7.6 7.6 0 0 1 5.8-8.6"/></g>`+
    `<g class="rb-medallion"><circle class="rb-med-bg" cx="44" cy="44" r="7.2"/><g class="rb-tool">${RB_ROLE[r[0]]||RB_ROLE.gear}</g></g>`+
    `<g class="rb-flag rb-flag-rev"><polygon points="45,4 50.5,9.5 45,15 39.5,9.5"/><path d="M45 6.8v3.1M45 11.4v.5"/></g>`+
    `<g class="rb-flag rb-flag-fail"><circle cx="45" cy="9.5" r="5.2"/><path d="M45 6.8v3.1M45 11.4v.5"/></g>`+
    `<g class="rb-flag rb-flag-ok"><circle cx="45" cy="9.5" r="5.2"/><path d="M42.8 9.6l1.5 1.6 2.9-3.2"/></g>`+
    `<g class="rb-flag rb-flag-z"><circle cx="45" cy="9.5" r="3.4"/><path d="M45 6.8v2.2"/></g></svg>`;
}

const RB_MOOD={run:'干活中',wait:'等待响应',rev:'需要审核',done:'已完成',fail:'执行异常',idle:'待命不干活'};
const robotMood=w=>{const live=!!(window.__slApi&&window.__slApi.B&&window.__slApi.B.tok);return w.held||(!S.running&&!live)?'已暂停':RB_MOOD[w.cls]||'待命不干活';};
function robotLegend(){
  const it=[['idle','待命不干活','src','lead'],['run','干活中','enr','lead'],['wait','等待响应','conf','lead'],['rev','需要审核','crm','lead'],['done','已完成','out','lead'],['fail','执行异常','rnd','doc']];
  return '<div class="rbrow">'+it.map(([c,t,id,sc])=>`<span class="rbw st-${c}">${robotSVG(sc,id,'lg_'+c)}<small>${t}</small></span>`).join('')+'</div>';
}
