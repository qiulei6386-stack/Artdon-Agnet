/* Soulighting AI Workflow Center · js/robots.js — 节点机器人形象：每个流程一个机器人家族，状态由节点状态类驱动（动画在 css/robots.css） */
'use strict';
/* 流程 → 头型：获客到订单 = 圆头，一句话报价 = 方头，技术资料 = 六角头 */
const RB_HEAD={
  lead:'<rect class="rb-head" x="8" y="9" width="20" height="15" rx="7"/>',
  quote:'<rect class="rb-head" x="8" y="9" width="20" height="15" rx="2.5"/>',
  doc:'<polygon class="rb-head" points="12.5,9 23.5,9 29,16.5 23.5,24 12.5,24 7,16.5"/>'
};
/* 天线：尖端带 rb-tip 类，工作时闪烁 */
const RB_ANT={
  ball:'<path d="M18 9V5"/><circle class="rb-tip" cx="18" cy="3.6" r="1.8"/>',
  fork:'<path d="M18 9V6"/><path class="rb-tip" d="M15 2.8l3 3.2 3-3.2"/>',
  dish:'<path d="M18 9V6.5"/><path class="rb-tip" d="M14 3a4 4 0 0 0 8 0"/>',
  bolt:'<path class="rb-tip" d="M18 9l-1.8-3 3.4-1L18 2"/>',
  none:'<path class="rb-tip" d="M15.5 8.2h5"/>'
};
/* 手里的工具代表岗位；画在以 (34,24) 为中心的 9×9 区域内 */
const RB_TOOL={
  lens:'<circle cx="33.4" cy="23.2" r="2.7"/><path d="M35.4 25.2l2.4 2.6"/>',
  chart:'<path d="M31 28v-3M34 28v-6.5M37 28v-4.5"/>',
  check:'<rect x="30.4" y="20.4" width="7.4" height="7.4" rx="1.4"/><path d="M32.2 24.2l1.5 1.6 2.5-3"/>',
  mail:'<rect x="30" y="21" width="8.4" height="6.2" rx="1"/><path d="M30.4 21.6l3.8 3 3.8-3"/>',
  chat:'<path d="M30.2 20.8h8v5.2h-4.6l-2 2v-2h-1.4z"/>',
  gear:'<circle cx="34" cy="24" r="2.2"/><path d="M34 20v1.4M34 26.6V28M30 24h1.4M36.6 24H38M31.2 21.2l1 1M35.8 25.8l1 1M36.8 21.2l-1 1M32.2 25.8l-1 1"/>',
  coin:'<circle cx="34" cy="24" r="3.6"/><path d="M34 22v4M32.6 23.2h2.8"/>',
  doc:'<path d="M31 20h4.4l2 2v6H31z"/><path d="M32.6 23.6h3M32.6 25.6h3"/>',
  stamp:'<path d="M32.6 20.4h2.8v2.6l1.8 2H30.8l1.8-2zM30.4 27.4h7.2"/>',
  clock:'<circle cx="34" cy="24" r="3.6"/><path d="M34 21.8V24l1.6 1"/>',
  box:'<path d="M30.4 22l3.6-1.8 3.6 1.8v4.4L34 28.2l-3.6-1.8zM30.4 22l3.6 1.8 3.6-1.8M34 23.8v4.4"/>',
  term:'<rect x="29.8" y="20.6" width="8.6" height="6.8" rx="1.2"/><path d="M31.6 22.8l1.6 1.2-1.6 1.2M34.4 25.4h2.2"/>',
  up:'<path d="M34 28v-7M31.2 23.6L34 20.8l2.8 2.8M30.6 28.4h6.8"/>',
  cube:'<path d="M34 20.2l3.4 2v3.8L34 28l-3.4-2v-3.8zM30.6 22.2l3.4 2 3.4-2M34 24.2V28"/>',
  sun:'<circle cx="34" cy="24" r="1.9"/><path d="M34 19.8v1.4M34 26.8v1.4M29.8 24h1.4M36.8 24h1.4M31 21l1 1M36 26l1 1M37 21l-1 1M32 26l-1 1"/>',
  cam:'<path d="M30 22h2l.8-1.2h2.4L36 22h2v5.4h-8z"/><circle cx="34" cy="24.6" r="1.5"/>',
  pen:'<path d="M31 27.4l.6-2.4 4.6-4.6 1.8 1.8-4.6 4.6zM35.4 21.2l1.8 1.8"/>',
  ruler:'<path d="M29.8 22.2h8.4v3.6h-8.4zM31.8 22.2v1.6M34 22.2v2.2M36.2 22.2v1.6"/>',
  book:'<path d="M34 21.4c-1.2-.8-2.6-.8-4 0v6c1.4-.8 2.8-.8 4 0 1.2-.8 2.6-.8 4 0v-6c-1.4-.8-2.8-.8-4 0zM34 21.4v6"/>'
};
/* 节点 → [天线, 工具, 色相]；同一个节点 id 在不同流程里换头型，其余不变 */
const ROBOT={
  src:['dish','lens',212],enr:['ball','chart',262],crm:['none','check',38],out:['fork','mail',192],rep:['ball','chat',288],match:['bolt','gear',172],
  cfg:['fork','check',172],cost:['ball','coin',44],quo:['none','doc',226],appr:['bolt','stamp',38],conf:['dish','clock',288],ord:['ball','box',150],
  cmd:['fork','term',226],gpt:['bolt','chat',150],
  up:['dish','up',212],mdl:['ball','cube',262],mat:['bolt','sun',44],rnd:['fork','cam',330],cad:['none','pen',192],dim:['ball','ruler',172],ds:['bolt','doc',226],dappr:['dish','stamp',38],lib:['none','book',150]
};
/* 四组眼睛同时画出，由状态类决定显示哪一组：普通 / 开心 / 出错 / 休息 */
const RB_EYES='<g class="rb-eyes"><g class="rb-e rb-e-n"><circle cx="14" cy="16.4" r="2"/><circle cx="22" cy="16.4" r="2"/></g>'+
  '<path class="rb-e rb-e-h" d="M12 17.4q2-3.2 4 0M20 17.4q2-3.2 4 0"/>'+
  '<path class="rb-e rb-e-x" d="M12.4 14.8l3.2 3.2m0-3.2l-3.2 3.2M20.4 14.8l3.2 3.2m0-3.2l-3.2 3.2"/>'+
  '<path class="rb-e rb-e-s" d="M12 16.8h4M20 16.8h4"/></g>';
function robotSVG(scene,id){
  const r=ROBOT[id]||['ball','gear',226],head=RB_HEAD[scene]||RB_HEAD.lead;
  return `<svg class="bot" viewBox="0 0 42 38" style="--rb:hsl(${r[2]} 68% 60%);--rbl:hsl(${r[2]} 62% 42%)" aria-hidden="true"><g class="rb-all">`+
    `<g class="rb-ant">${RB_ANT[r[0]]}</g>${head}${RB_EYES}`+
    `<path class="rb-body" d="M11 26h14l2 9.4H9z"/><circle class="rb-core" cx="18" cy="30.6" r="1.6"/><path class="rb-arm-l" d="M10.4 28.4l-5 3"/>`+
    `<g class="rb-arm"><path d="M25.6 28.6l5-2.4"/><g class="rb-tool">${RB_TOOL[r[1]]}</g></g></g>`+
    `<g class="rb-flag rb-flag-a"><circle cx="35.5" cy="7.5" r="5"/><path d="M35.5 4.6v3.4M35.5 10v.4"/></g>`+
    `<g class="rb-flag rb-flag-ok"><circle cx="35.5" cy="7.5" r="5"/><path d="M33.2 7.6l1.7 1.8 2.9-3.6"/></g>`+
    `<path class="rb-flag rb-flag-z" d="M32 4h3.4L32 8h3.4M37 9.4h2.2L37 12h2.2"/></svg>`;
}
/* 机器人此刻在做什么（显示在详情浮层里） */
const RB_MOOD={run:'工作中',wait:'张望等待',rev:'举手等你处理',done:'开心完成',fail:'出错了',idle:'待命'};
const robotMood=w=>{const live=!!(window.__slApi&&window.__slApi.B&&window.__slApi.B.tok);return w.held||(!S.running&&!live)?'已停住':RB_MOOD[w.cls]||'待命';};
/* 体验指引里的状态示例 */
function robotLegend(){
  const it=[['idle','待命','cmd','quote'],['run','工作中','src','lead'],['wait','张望等待','conf','lead'],['rev','举手等你处理','appr','quote'],['done','开心完成','lib','doc'],['fail','出错了','rnd','doc']];
  return '<div class="rbrow">'+it.map(([c,t,id,sc])=>`<span class="rbw st-${c}">${robotSVG(sc,id)}<small>${t}</small></span>`).join('')+'</div>';
}
