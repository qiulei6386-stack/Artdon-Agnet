/* Soulighting AI Workflow Center · js/robots-art.js — 23 个 Agent 专属机甲/全息核心轮廓库（56×56 矢量坐标，均围绕 (26,26) 平衡） */
'use strict';
(function(){
const V=(sg,vg,x=14.5,y=17,w=23,h=11,rx=5)=>
  `<rect class="rb-visor" x="${x}" y="${y}" width="${w}" height="${h}" rx="${rx}" fill="url(#${vg})"/>`+
  `<path class="rb-glint" d="M${x+2.5} ${y+1.8}H${x+w-4.5}"/>`;
const B_STD=(sg,w1=15,w2=37,sl=1)=>
  `<path class="rb-body" d="M${w1+1.5} 37C${w1+2} 33.8 ${w1+5} 32.5 26 32.5C${w2-5} 32.5 ${w2-2} 33.8 ${w2-1.5} 37L${w2} 43.2C${w2+.2} 44 ${w2-.4} 44.6 ${w2-1.2} 44.6H${w1+1.2}C${w1+.4} 44.6 ${w1-.2} 44 ${w1} 43.2Z" fill="url(#${sg})"/>`+
  (sl?'<rect class="rb-core-slit" x="21.5" y="37.4" width="9" height="2.4" rx="1.2"/>':'');

/* 23 个节点各自的独立机身轮廓 (sg=机身金属渐变, vg=面罩深玻渐变) */
const RB_ART={
  /* —— 场景① 获客到订单（13 个节点各不相同） —— */
  src:(sg,vg)=> /* Scout Radar Drone：顶部抛物线雷达碟 + 两侧气动翼鳍 */
    `<path class="rb-crest" d="M19 9.5Q26 5 33 9.5M26 11.5V14"/><circle class="rb-core-dot" cx="26" cy="7.5" r="1.4"/>`+
    `<path class="rb-fin" d="M9.5 22L5 19.5V27.5L10.5 26.5M42.5 22L47 19.5V27.5L41.5 26.5"/>`+
    B_STD(sg,16,36)+`<rect class="rb-head" x="11" y="13.5" width="30" height="18" rx="9" fill="url(#${sg})"/>`+V(sg,vg,14.5,17,23,11,5.5),

  enr:(sg,vg)=> /* Optical Analyst Mech：非对称双镜头扫描额眉 + 高挑窄精密头盔 */
    `<rect class="rb-head" x="12.5" y="10" width="27" height="22" rx="6.5" fill="url(#${sg})"/>`+
    `<circle class="rb-crest" cx="20" cy="12" r="2.6"/><circle class="rb-core-dot" cx="20" cy="12" r="1.1"/><rect class="rb-crest" x="25.5" y="10.8" width="10" height="2.4" rx="1.2"/>`+
    B_STD(sg,16.5,35.5)+V(sg,vg,14.5,17,23,11,4),

  crm:(sg,vg)=> /* Vault Guardian：重装盾牌六边形头盔 + 皇冠徽嵴 + 宽大肩甲 */
    `<path class="rb-body" d="M10.5 36.5L15 32.5H37L41.5 36.5L40 44.5H12Z" fill="url(#${sg})"/><rect class="rb-core-slit" x="21" y="37.4" width="10" height="2.6" rx="1.3"/>`+
    `<polygon class="rb-head" points="16,11 36,11 41.5,19.5 37.5,31.5 14.5,31.5 10.5,19.5" fill="url(#${sg})"/>`+
    `<path class="rb-crest" d="M21 11L26 7.5L31 11"/><rect class="rb-core-slit" x="23" y="9.2" width="6" height="1.6" rx=".8"/>`+
    `<polygon class="rb-visor" points="16,17 36,17 38,22.5 35,28 17,28 14,22.5" fill="url(#${vg})"/><path class="rb-glint" d="M18 18.8H33"/>`,

  out:(sg,vg)=> /* Aero Courier Drone：前掠翼信使头盔 + 倾斜双尾翼 + 锐利流线面罩 */
    `<path class="rb-fin" d="M12.5 15L7 9.5L10.5 19.5M39.5 15L45 9.5L41.5 19.5"/>`+
    B_STD(sg,16.5,35.5)+
    `<path class="rb-head" d="M13 15.5Q26 11.5 39 15.5L41 25.5Q26 32.5 11 25.5Z" fill="url(#${sg})"/>`+
    `<polygon class="rb-visor" points="15,17.5 37,17.5 38.5,24 34,27.5 18,27.5 13.5,24" fill="url(#${vg})"/><path class="rb-glint" d="M17.5 19.2H34.5"/>`,

  rep:(sg,vg)=> /* Comms Listener：圆润声学头盔 + 双侧环形发光通讯耳罩 */
    `<rect class="rb-crest" x="8" y="17.5" width="4.5" height="9.5" rx="2.2"/><rect class="rb-crest" x="39.5" y="17.5" width="4.5" height="9.5" rx="2.2"/>`+
    `<path class="rb-crest" d="M10.5 18C10.5 9.5 41.5 9.5 41.5 18"/>`+
    B_STD(sg,16,36)+`<rect class="rb-head" x="12" y="13" width="28" height="19" rx="9" fill="url(#${sg})"/>`+V(sg,vg,14.5,17,23,11,5.5),

  match:(sg,vg)=> /* Optical Turret Droid：Artdon 导轨射灯圆柱光学机首 + 外圈散热鳍 */
    `<path class="rb-fin" d="M10 15.5H12.5M10 20.5H12.5M10 25.5H12.5M39.5 15.5H42M39.5 20.5H42M39.5 25.5H42"/>`+
    B_STD(sg,17,35)+`<rect class="rb-head" x="12.5" y="12" width="27" height="19.5" rx="4.5" fill="url(#${sg})"/>`+
    `<circle class="rb-visor" cx="26" cy="22" r="10.2" fill="url(#${vg})"/><circle class="rb-crest" cx="26" cy="22" r="8.2" style="stroke-dasharray:8 5"/><path class="rb-glint" d="M20 15.5A7.5 7.5 0 0 1 30.5 14.5"/>`,

  cfg:(sg,vg)=> /* Logic Cube Sentinel：高精度切角方阵逻辑核 + 顶部双 diagnostic bar */
    B_STD(sg,16.5,35.5)+
    `<polygon class="rb-head" points="14.5,11 37.5,11 40.5,14 40.5,28.5 37.5,31.5 14.5,31.5 11.5,28.5 11.5,14" fill="url(#${sg})"/>`+
    `<rect class="rb-core-slit" x="19" y="12.6" width="6" height="1.8" rx=".9"/><rect class="rb-core-slit" x="27" y="12.6" width="6" height="1.8" rx=".9"/>`+
    V(sg,vg,14.5,17,23,11,3),

  cost:(sg,vg)=> /* Ledger Vault Bot：深嵌式金库保险门头盔 + 左右双金属锁栓 */
    `<rect class="rb-crest" x="9.5" y="14.5" width="3.2" height="5" rx="1"/><rect class="rb-crest" x="9.5" y="23.5" width="3.2" height="5" rx="1"/>`+
    `<rect class="rb-crest" x="39.3" y="14.5" width="3.2" height="5" rx="1"/><rect class="rb-crest" x="39.3" y="23.5" width="3.2" height="5" rx="1"/>`+
    B_STD(sg,15.5,36.5)+`<rect class="rb-head" x="12" y="12" width="28" height="19.5" rx="4" fill="url(#${sg})"/>`+V(sg,vg,14.5,17,23,11,2.5),

  quo:(sg,vg)=> /* Scribe Tablet Droid：极简手写板顶嵴 + 宽矩形屏面 */
    `<path class="rb-crest" d="M18 11.5L21 8.5H31L34 11.5"/>`+B_STD(sg,17,35)+
    `<rect class="rb-head" x="11.5" y="13" width="29" height="18.5" rx="5.5" fill="url(#${sg})"/>`+V(sg,vg,14.5,17,23,11,3.5),

  appr:(sg,vg)=> /* Arbiter Crest Mech：权威 V 形羽翼王冠 + 雕琢护目面罩 */
    `<path class="rb-crest" d="M14 12.5L20 7.5L26 11L32 7.5L38 12.5"/>`+
    `<path class="rb-body" d="M12.5 36.5L16.5 32.5H35.5L39.5 36.5L38 44.5H14Z" fill="url(#${sg})"/><rect class="rb-core-slit" x="21.5" y="37.4" width="9" height="2.4" rx="1.2"/>`+
    `<polygon class="rb-head" points="14,13 38,13 40,21 36,31.5 16,31.5 12,21" fill="url(#${sg})"/>`+V(sg,vg,14.5,17,23,11,4),

  conf:(sg,vg)=> /* Chrono Beacon Bot：圆顶悬浮光环信标机甲 */
    `<ellipse class="rb-core-ring" cx="26" cy="9.5" rx="9" ry="2.2"/>`+B_STD(sg,16.5,35.5)+
    `<rect class="rb-head" x="12" y="13" width="28" height="19" rx="9.5" fill="url(#${sg})"/>`+V(sg,vg,14.5,17,23,11,5.5),

  ord:(sg,vg)=> /* Cargo Industrial Mech：双顶龙门防滚架 + 硬朗物流厚重体格 */
    `<path class="rb-crest" d="M15 13V9H21V13M31 13V9H37V13"/>`+
    `<path class="rb-body" d="M11 36L14 32.5H38L41 36V44.5H11Z" fill="url(#${sg})"/><rect class="rb-core-slit" x="21" y="37.4" width="10" height="2.4" rx="1"/>`+
    `<rect class="rb-head" x="11.5" y="13" width="29" height="19" rx="3.5" fill="url(#${sg})"/>`+V(sg,vg,14.5,17,23,11,2.5),

  /* —— 场景② / 场景③ 独立机甲轮廓（10 个各不相同） —— */
  cmd:(sg,vg)=> /* Terminal CRT Unit：复古极客双天线终端屏 */
    `<path class="rb-crest" d="M20 12.5L16.5 8M32 12.5L35.5 8"/><circle class="rb-core-dot" cx="16" cy="7.5" r="1.2"/><circle class="rb-core-dot" cx="36" cy="7.5" r="1.2"/>`+
    B_STD(sg,16.5,35.5)+`<rect class="rb-head" x="11" y="13" width="30" height="19" rx="4" fill="url(#${sg})"/>`+V(sg,vg,14.5,17,23,11,3),
  up:(sg,vg)=> /* Uplift Rocket Probe：尖顶垂直尾翼上传探测器 */
    `<path class="rb-crest" d="M22.5 13L26 6.5L29.5 13"/>`+B_STD(sg,17,35)+
    `<path class="rb-head" d="M13 31.5V19Q26 9.5 39 19V31.5Z" fill="url(#${sg})"/>`+V(sg,vg,14.5,17,23,11,5),
  mdl:(sg,vg)=> /* Faceted Crystal Core：双层棱镜八面体核心 */
    B_STD(sg,16.5,35.5)+`<polygon class="rb-head" points="26,9 40,17 37,31.5 15,31.5 12,17" fill="url(#${sg})"/>`+V(sg,vg,14.5,17,23,11,4),
  mat:(sg,vg)=> /* Luminaire Halo Dome：柔光罩穹顶灯具机甲 */
    `<path class="rb-core-ring" d="M15.5 12.5Q26 6 36.5 12.5"/>`+B_STD(sg,16,36)+
    `<rect class="rb-head" x="11.5" y="13.5" width="29" height="18" rx="9" fill="url(#${sg})"/>`+V(sg,vg,14.5,17,23,11,5.5),
  rnd:(sg,vg)=> /* Cinema Camera Turret：顶置取景器电影摄影机炮塔 */
    `<rect class="rb-crest" x="18" y="9" width="16" height="4" rx="1.5"/>`+B_STD(sg,16,36)+
    `<rect class="rb-head" x="11.5" y="13" width="29" height="19" rx="5" fill="url(#${sg})"/>`+
    `<circle class="rb-visor" cx="26" cy="22.5" r="9.8" fill="url(#${vg})"/><path class="rb-glint" d="M20 16A7 7 0 0 1 31 15.2"/>`,
  cad:(sg,vg)=> /* Architect Caliper Bot：游标卡尺双角工程梯形机甲 */
    `<path class="rb-crest" d="M13 13L11 8H16M39 13L41 8H36"/>`+B_STD(sg,17,35)+
    `<polygon class="rb-head" points="11.5,13 40.5,13 37,31.5 15,31.5" fill="url(#${sg})"/>`+V(sg,vg,14.5,17,23,11,3),
  dim:(sg,vg)=> /* Vernier Scale Droid：顶边刻度微距测量帧 */
    `<path class="rb-crest" d="M16 10.5H36M19 10.5V13M26 10.5V13M33 10.5V13"/>`+B_STD(sg,16.5,35.5)+
    `<rect class="rb-head" x="12" y="13" width="28" height="18.5" rx="3" fill="url(#${sg})"/>`+V(sg,vg,14.5,17,23,11,2.5),
  ds:(sg,vg)=> /* Folio Glass Droid：层叠文档翻页顶冠 */
    `<path class="rb-crest" d="M16 11H32L36 13.5"/><path class="rb-crest" d="M18 8.5H30L33 11"/>`+B_STD(sg,16.5,35.5)+
    `<rect class="rb-head" x="12" y="13" width="28" height="19" rx="4.5" fill="url(#${sg})"/>`+V(sg,vg,14.5,17,23,11,3.5),
  dappr:(sg,vg)=> /* Seal-Keeper Mech：六角封印徽记守护者 */
    `<polygon class="rb-crest" points="26,7 29.5,10.5 26,13.5 22.5,10.5"/>`+B_STD(sg,16,36)+
    `<polygon class="rb-head" points="15,12.5 37,12.5 41,22 37,31.5 15,31.5 11,22" fill="url(#${sg})"/>`+V(sg,vg,14.5,17,23,11,4),
  lib:(sg,vg)=> /* Archive Sentinel：双尖塔知识库守卫 */
    `<path class="rb-crest" d="M15.5 13V8.5L19 13M36.5 13V8.5L33 13"/>`+B_STD(sg,16,36)+
    `<rect class="rb-head" x="12" y="13" width="28" height="19" rx="5" fill="url(#${sg})"/>`+V(sg,vg,14.5,17,23,11,4),
  ppt:(sg,vg)=> /* Holographic Slide Projector Mech：宽幕全息投影头 + 双侧光幕翼 + 顶部光学聚光环 */
    `<path class="rb-crest" d="M19 11L26 7L33 11"/><circle class="rb-core-dot" cx="26" cy="9.5" r="1.6"/>`+
    `<path class="rb-fin" d="M9.5 17L5.5 21.5L9.5 26M42.5 17L46.5 21.5L42.5 26"/>`+
    B_STD(sg,16,36)+`<rect class="rb-head" x="10.5" y="13" width="31" height="19" rx="4.5" fill="url(#${sg})"/>`+
    V(sg,vg,13,16.8,26,11.4,3.2)
};

/* 右下角功能微章（44,44 为圆心，r=6.8） */
const RB_ROLE={
  lens:'<circle cx="43.2" cy="43.2" r="2.1"/><path d="M44.8 44.8l2 2"/>',
  chart:'<path d="M41.4 46.5v-2.4M44 46.5v-4.8M46.6 46.5v-3.5"/>',
  check:'<path d="M41.2 44.2l1.8 1.9 3.8-4.2"/>',
  mail:'<rect x="40.5" y="41.5" width="7" height="5" rx=".9"/><path d="M40.8 42l3.2 2.4 3.2-2.4"/>',
  chat:'<path d="M40.8 41.6h6.4v4.1h-3.6l-1.5 1.5v-1.5h-1.3z"/>',
  gear:'<circle cx="44" cy="44" r="1.7"/><path d="M44 40.8v1.1M44 46.1v1.1M40.8 44h1.1M46.1 44h1.1M41.8 41.8l.8.8M45.4 45.4l.8.8M46.2 41.8l-.8.8M42.6 45.4l-.8.8"/>',
  coin:'<circle cx="44" cy="44" r="3"/><path d="M44 42.3v3.4M42.8 43.2h2.4"/>',
  doc:'<path d="M41.6 40.8h3.3l1.5 1.5v4.8h-4.8z"/><path d="M42.8 43.6h2.4M42.8 45.2h2.4"/>',
  stamp:'<path d="M42.8 41.2h2.4v2.1l1.4 1.6h-5.2l1.4-1.6zM41 46.6h6"/>',
  clock:'<circle cx="44" cy="44" r="3"/><path d="M44 42.2v1.9l1.3.9"/>',
  box:'<path d="M44 40.8l2.9 1.5v3.4L44 47.2l-2.9-1.5v-3.4zM41.1 42.3l2.9 1.5 2.9-1.5M44 43.8v3.4"/>',
  term:'<rect x="40.6" y="41.3" width="6.8" height="5.4" rx="1"/><path d="M42 43.1l1.2.9-1.2.9M44.2 45.1h1.8"/>',
  up:'<path d="M44 46.6v-5.2M41.8 43.4L44 41.2l2.2 2.2M41.4 47.2h5.2"/>',
  cube:'<path d="M44 40.8l2.8 1.6v3.2L44 47.2l-2.8-1.6v-3.2zM41.2 42.4l2.8 1.6 2.8-1.6M44 44v3.2"/>',
  sun:'<circle cx="44" cy="44" r="1.5"/><path d="M44 40.6v1.1M44 46.3v1.1M40.6 44h1.1M46.3 44h1.1M41.6 41.6l.8.8M45.6 45.6l.8.8M46.4 41.6l-.8.8M42.4 45.6l-.8.8"/>',
  cam:'<path d="M40.8 42.6h1.6l.6-1h2l.6 1h1.6v4.1h-6.4z"/><circle cx="44" cy="44.6" r="1.2"/>',
  pen:'<path d="M41.5 46.5l.5-2 3.5-3.5 1.5 1.5-3.5 3.5z"/>',
  ruler:'<path d="M40.6 42.6h6.8v2.8h-6.8zM42.3 42.6v1.2M44 42.6v1.6M45.7 42.6v1.2"/>',
  book:'<path d="M44 42c-1-.6-2.1-.6-3.2 0v4.6c1.1-.6 2.2-.6 3.2 0 1-.6 2.1-.6 3.2 0V42c-1.1-.6-2.2-.6-3.2 0zM44 42v4.6"/>',
  slides:'<rect x="40.2" y="41.4" width="7.6" height="5" rx=".9"/><path d="M42 46.4l-.8 1.5M46 46.4l.8 1.5M42 43.9h4"/>',
  spark:'<path d="M44 40.6l.8 2.6 2.6.8-2.6.8-.8 2.6-.8-2.6-2.6-.8 2.6-.8z"/>'
};

const ROBOT={
  src:['lens',198],enr:['chart',258],crm:['check',38],out:['mail',188],rep:['chat',284],match:['gear',166],
  cfg:['check',172],cost:['coin',44],quo:['doc',216],appr:['stamp',36],conf:['clock',278],ord:['box',152],
  cmd:['term',216],gpt:['spark',192],ppt:['slides',312],
  up:['up',204],mdl:['cube',258],mat:['sun',42],rnd:['cam',334],cad:['pen',190],dim:['ruler',168],ds:['doc',216],dappr:['stamp',38],lib:['book',152]
};

window.RB_DATA={RB_ART,RB_ROLE,ROBOT};
})();
