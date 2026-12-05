/* Soulighting AI Workflow Center · js/nodes.js — 三个场景的节点与连线定义 */
'use strict';
/* ================= 节点定义 ================= */
function N(id,ic,name,x,y,o){return Object.assign({id,ic,name,x,y,w:216,h:104,deps:[],dur:6,type:'ai',params:[]},o);}
function R(id,name,x,y,links,desc,w){return {id,name,x,y,w:w||150,h:38,kind:'res',links,desc,deps:[],params:[]};}
const B=(t,a,v,p)=>({t,a,v,p});
/* 报价尾段：场景一与场景二共用同一套节点与规则 */
function tail(pos,first){return [
 N('cfg','校','配置校验',pos.cfg[0],pos.cfg[1],{deps:[first],dur:4,type:'rule',
  task:c=>c.D.p?`校验 ${cfgS(c.D.p)}`:'等待配置',inp:'芯片、电源、功率、配件组合',proc:'按配置规则逐条检查',
  fin(c){const bad=cfgCheck(c.D.p).filter(x=>!x.ok);if(!bad.length)return 'done';setSt(c,'review','待调整');L(c,'rev','配置不符合规则：'+bad.map(x=>x.t).join('；')+'。需修改配置后重新校验');},
  revT:'配置不符合规则，需修改',why:'规则未通过时不会生成报价草稿',
  out:c=>`配置符合规则（${cfgCheck(c.D.p).length} 项全部通过）`,
  extra:c=>c.n.status==='done'||c.n.status==='review'?rulesHTML(c.D.p):'',
  acts:c=>c.n.status==='review'?[B(c.sc.id==='quote'?'在下方修改配置':'修改配置',c.sc.id==='quote'?'dockFocus':'work','params',1)]:[]}),
 N('cost','本','成本查询',pos.cost[0],pos.cost[1],{deps:[first],dur:6,type:'api',api:'易飞 ERP 成本接口',
  task:c=>c.D.p?`查询 ${costItems(c.D).length} 个物料的成本`:'等待配置',inp:'按配置展开的物料编码',proc:'逐个物料编码查询成本（演示用示例价格表代替）',
  fin(c){const m=costItems(c.D).filter(i=>i.cost==null);if(!m.length)return 'done';setSt(c,'review','待补充');L(c,'rev',`物料 ${m.map(i=>i.code).join('、')} 成本缺失：不按 0 处理，等待补充或转人工`);},
  revT:c=>'成本缺失：'+costItems(c.D).filter(i=>i.cost==null).map(i=>i.code).join('、'),why:'缺失的成本不会被当作 0；补录或人工处理后才会继续',
  out:c=>{const q=calc(c.D);return q?`单套成本 ${money(q.cost,'USD')}（示例，含数量阶梯）`:'—';},
  extra:c=>c.n.status==='idle'?'':costHTML(c.D,c.n.status),
  acts:c=>c.n.status==='review'?[B('补录成本','work','cost',1),B('转人工处理','take')]:[]}),
 N('quo','价','报价草稿',pos.quo[0],pos.quo[1],{deps:['cfg','cost'],dur:4,type:'calc',
  task:c=>`生成报价草稿 v${c.D.ver}`,inp:'配置校验结果 + 物料成本（两个分支都完成才开始）',proc:'成本 × 数量阶梯 ÷（1 − 目标利润率）× 汇率，全部来自规则与价格表',
  fin(c){const D=c.D;D.qid=D.qid||nextId('Q');D.drafted=true;if(D.auto&&!D.returned){L(c,'info',`草稿 v${D.ver} 已生成并自动提交审批`);return 'done';}
    setSt(c,'review',D.returned?'待修改':'待提交');L(c,'rev',`草稿 v${D.ver} 已生成，等待提交审批`);},
  revT:c=>c.D.returned?`被退回：${c.D.rej||'请修改后重新提交'}`:`草稿 v${c.D.ver} 待提交审批`,why:c=>c.D.returned?'审批人退回了报价，需要修改后重新提交':'草稿需要提交后才进入审批',
  out:c=>quoteLine(c.D),
  acts:c=>c.n.status==='review'?[B('查看 / 修改草稿','work','quote',1),B(c.D.returned?'重新提交审批':'提交审批','quoSubmit')]:c.n.status==='done'?[B('预览报价单','work','quote')]:[]}),
 N('appr','审','报价审批',pos.appr[0],pos.appr[1],{deps:['quo'],dur:1.5,type:'human',
  task:'整理审批材料',inp:c=>`报价草稿 v${c.D.ver}`,proc:'人工审批：正式报价必须经过审批',
  fin(c){setSt(c,'review','待审批');L(c,'rev',`报价 v${c.D.ver} 等待人工审批`);},
  revT:c=>`报价 v${c.D.ver} 等待人工审批`,why:'正式报价必须审批后才能发给客户',
  out:c=>`审批通过（v${c.D.ver}）· 仅代表可以发给客户，不代表成交`,
  acts:c=>c.n.status==='review'?[B('审阅报价','work','quote',1),B('通过审批','apprOk'),B('退回修改','apprBack')]:[]}),
 N('conf','确','客户确认',pos.conf[0],pos.conf[1],{deps:['appr'],dur:3,type:'api',api:'邮件发送通道',
  task:'发送正式报价（模拟）',inp:'已审批的报价单',proc:'模拟发送报价，然后等待客户答复',fxAt:.5,
  fx(c){effect(c,`send:quote:${c.D.qid}:v${c.D.ver}`,`发送报价 ${c.D.qid} v${c.D.ver}`,()=>{c.D.sent=c.D.ver;L(c,'info',`报价 ${c.D.qid} v${c.D.ver} 已模拟发送（未发出任何真实邮件）`);});},
  fin(c){setSt(c,'wait','等待客户确认');L(c,'info','报价已审批并发出，尚未成交：等待客户确认');},
  waitT:'报价已发出，等待客户确认（尚未成交）',why:'审批通过不等于成交；客户确认后才会创建订单',
  out:'客户已确认（模拟）',
  acts:c=>c.n.status==='wait'?[B('模拟客户确认','custOk',null,1),B('模拟客户议价','custNego')]:[]}),
 N('ord','单','ERP 订单（模拟）',pos.ord[0],pos.ord[1],{deps:['conf'],dur:6,type:'api',api:'易飞 ERP 订单接口',
  task:'创建易飞销售订单（模拟）',inp:'客户确认记录 + 已审批报价',proc:'模拟建单，并保留 客户 → 报价 → 订单 的关联',fxAt:.55,
  fx(c){effect(c,`order:${c.D.qid}`,`为报价 ${c.D.qid} 创建销售订单`,()=>{c.D.oid=nextId('SO');L(c,'info',`模拟订单 ${c.D.oid} 已创建`);});},
  out:c=>`模拟订单 ${c.D.oid} · ${c.D.p.customer} → 报价 ${c.D.qid} v${c.D.ver} → 订单 ${c.D.oid}（未写入任何真实系统）`})
];}

const SRC=[{k:'web',name:'网络搜索',task:'',y:[5,3,4],f0:12},{k:'off',name:'线下收集',task:'整理展会收集的客户资料',y:[2,1],f0:6},{k:'imp',name:'名单导入',task:'解析手动导入的客户名单',y:[8,0],f0:8},{k:'site',name:'官网询盘',task:'识别官网新询盘',y:[1,2],f0:3},{k:'wa',name:'邮件 / WhatsApp',task:'识别邮件与 WhatsApp 中的新线索',y:[1,1],f0:2}];
const DEFS={
lead:{title:'从客户搜寻到订单',flowLabel:'当前客户',nodes:[
 N('src','搜','客户搜寻',0,30,{agg:true,type:'mix',dur:7,
  task:c=>{const n=c.n;return n.status==='running'?srcTask(c.sc,n.tasks[n.idx]):'所有来源已停用';},
  inp:c=>`已启用来源 ${c.n.tasks.filter(t=>t.on).length} / ${c.n.tasks.length} · 目标市场：${pv(c.sc,'src','market')}`,proc:'轮流处理各个线索来源；第三方获客平台尚未确定，入口做成可配置',
  out:c=>`累计线索 ${c.n.tasks.reduce((s,t)=>s+t.found,0)} 条（示例）`,
  extra:c=>'<span class="sec">线索来源（可开关）</span><div class="opt">'+c.n.tasks.map((t,i)=>`<button class="${t.on?'on':''}" data-act="srcToggle" data-v="${t.k}">${t.on?'✓':'○'} ${esc(t.name)}${c.n.status==='running'&&i===c.n.idx?' · 处理中':''}<small>${esc(srcTask(c.sc,t))} · 累计 ${t.found} 条</small></button>`).join('')+'</div>',
  acts:()=>[B('手动录入线索','work','lead',1),B('添加来源（规划中）','rsv','添加线索来源')],
  params:[{k:'market',label:'目标市场',v:'越南'},{k:'platform',label:'搜索平台',v:'待定（可配置）'},{k:'kw',label:'关键词',v:'commercial lighting distributor'}]}),
 N('enr','析','资料补全与分析',255,30,{deps:['src'],dur:8,ai:'enr',
  task:c=>`补全并分析 ${c.D.c.name} 的资料`,inp:c=>`线索来源：${c.D.c.src}；公开网页与来往消息（均为示例）`,proc:'AI 汇总公司信息，并把每一项标为「已查到 / 推测 / 未知」',
  out:c=>{const k=certCount(c.D);return `客户画像：${c.D.c.type} · 已查到 ${k.f+k.m} 项 / 推测 ${k.i} 项 / 未知 ${k.u} 项`;},
  extra:c=>c.n.status==='done'?`<span class="sec">待核实</span><div class="note" style="margin-top:0">${esc(c.D.c.unk.join('、'))}</div>`:'',
  acts:c=>c.n.status==='done'?[B('查看客户档案','work','crm')]:[]}),
 N('crm','确','负责人确认入库',510,30,{deps:['enr'],dur:2,type:'human',
  task:c=>`去重比对并整理 ${c.D.c.name} 的档案`,inp:'AI 补全的客户档案',proc:'先按域名 / 邮箱 / 电话去重，再由负责人确认',
  fin(c){setSt(c,'review','待确认');L(c,'rev','档案已整理，等待负责人确认；确认前不会写入 CRM');},
  revT:'等待负责人确认档案',why:'AI 补充的资料必须由负责人确认，才进入 CRM 潜在客户名单',
  out:c=>'已写入 CRM 潜在客户名单（模拟）',
  extra:c=>`<span class="sec">去重结果</span><div class="note" style="margin-top:0">${esc(c.D.c.dup||'按域名、邮箱、电话比对：未发现重复记录')}</div>`,
  acts:c=>c.n.status==='review'?[B('审阅并修改档案','work','crm',1),B('确认入库','crmOk')]:c.n.status==='stop'?[B('恢复跟进','crmUndrop')]:c.n.status==='done'?[B('查看客户档案','work','crm')]:[]}),
 N('out','信','营销触达',765,30,{deps:['crm'],dur:7,ai:c=>c.n.phase==='draft'?'letter':'',durOf:c=>c.n.phase==='send'?3:+c.lay.dur,api:'邮件发送通道',
  enter(c){c.n.phase='draft';c.D.letter=draftLetter(c.D);c.D.letterAI=false;mkTouches(c.D);runNode(c);},
  task:c=>c.n.phase==='send'?`发送开发信（模拟）给 ${c.D.c.name}`:`起草个性化开发信与跟进计划：${c.D.c.name}`,
  inp:'已确认的客户档案 + 产品资料',proc:'AI 起草开发信；发送时间按客户所在时区的工作时间排程',fxAt:.5,
  fx(c){if(c.n.phase==='send')effect(c,`send:out:${c.f.id}:1`,'发送开发信 #1',()=>{c.D.touches[0].st='已发送';L(c,'info','开发信已模拟发送（未发出任何真实邮件）');});},
  fin(c){if(c.n.phase==='draft'){setSt(c,'review','待审批');L(c,'rev','开发信与跟进计划已起草，等待审批；批准前不会排程或发送');}
    else{setSt(c,'wait','等待回复');c.n.timer=FOLLOW;L(c,'info','等待客户回复；后续跟进按计划排程');}},
  tick(c,dt){const n=c.n,D=c.D;n.timer-=dt;if(n.timer>0)return;
    if(n.label==='已排程'){n.phase='send';runNode(c,'到达排程时间');return;}
    const t=D.touches.find(x=>x.st==='已排程');
    if(t){effect(c,`send:out:${c.f.id}:${t.k}`,`发送跟进 #${t.k}`,()=>{t.st='已发送';L(c,'info',`第 ${t.k} 次触达「${t.name}」已模拟发送`);});n.timer=FOLLOW;}
    else if(!D.maxed){D.maxed=true;L(c,'info','已达到最多触达次数：停止自动跟进，继续等待回复');n.timer=1e9;}},
  revT:'开发信待审批',waitT:c=>c.n.label==='已排程'?`已排程：客户当地 ${fmtAt(c.D.touches[0].at,c.D.c.tz)}`:'开发信已发送，等待客户回复',
  why:c=>c.n.status==='review'?'开发信与营销计划需要审批后才会排程':c.n.status==='stop'?'客户拒收，已停止全部自动联系':c.n.label==='已排程'?'等待到达客户当地的工作时间（演示中已压缩等待时间）':'等待客户回复；回复、拒收、成交或人工接管都会取消未发送的跟进',
  out:c=>'客户已回复；未发送的跟进已取消',
  extra:c=>c.D.touches.length?touchHTML(c.D):'',
  acts:c=>{const n=c.n,sent=c.D.touches[0]&&c.D.touches[0].st==='已发送';
    return n.status==='review'?[B('审阅开发信与计划','work','out',1)]:n.status==='wait'&&sent?[B('模拟客户回复','custReply',null,1),B('模拟客户拒收','optOut'),B('查看开发信','work','out')]:n.status==='stop'?[B('恢复为等待回复','optIn')]:c.D.letter?[B('查看开发信与计划','work','out')]:[];}}),
 N('rep','复','回复与需求解析',1020,30,{deps:['out'],dur:8,ai:c=>c.n.phase==='read'?'reply':'',durOf:c=>c.n.phase==='supp'?3:+c.lay.dur,
  enter(c){c.n.phase='read';c.D.aiX=null;runNode(c);},
  task:c=>c.n.phase==='supp'?'合并客户补充的信息':`读取${CH[c.D.c.msg.ch]}回复并提取需求`,
  inp:c=>`${c.D.c.name} · ${[...new Set(c.D.thread.map(m=>CH[m.ch]))].join('、')||'各渠道'}（同一客户档案）`,proc:'AI 读取文字、图片与附件并提取需求；缺失信息生成追问，不自行猜测',
  fin(c){const D=c.D;if(c.n.phase==='supp')return 'done';D.reply=D.replyAI||draftReply(D);D.replyAI='';D.round=(D.round||0)+1;setSt(c,'review','待审批');
    L(c,'rev',D.miss.length?`需求已提取，客户未提供：${D.miss.join('、')}；追问草稿待审批`:'需求已提取；回复草稿待审批，批准前不会发送');},
  revT:c=>c.D.miss.length?`追问草稿待审批（缺 ${c.D.miss.join('、')}）`:'回复草稿待审批',waitT:c=>`已追问，等待客户补充：${c.D.miss.join('、')}`,
  why:c=>c.n.status==='review'?'询盘 / 报价类回复必须审批后才发送':'关键信息缺失时不自行猜测，等待客户补充',
  out:c=>`需求已确认：${cfgS(c.D.p)} · ${c.D.p.qty} 套 · ${c.D.p.currency}`,
  acts:c=>c.n.status==='review'?[B('审阅回复草稿','work','rep',1)]:c.n.status==='wait'?[B('模拟客户补充信息','custSupp',null,1),B('查看对话','work','rep')]:c.n.status==='done'?[B('查看对话与需求','work','rep')]:[]}),
 N('match','配','产品匹配',1275,330,{deps:['rep'],dur:5,type:'rule',
  task:c=>`在产品库中匹配 ${c.D.p.power}W ${c.D.p.product}`,inp:'已确认的需求',proc:'产品库检索 + 配置规则筛选',
  out:c=>`推荐 ${model(c.D.p)} 系列 · ${cfgS(c.D.p)}`,
  extra:c=>c.n.status==='done'?matchHTML(c.D):''}),
 ...tail({cfg:[1020,245],cost:[1020,415],quo:[765,330],appr:[510,330],conf:[255,330],ord:[0,330]},'match'),
 R('r1','CRM（自建）',543,-48,['crm'],'客户档案与潜在客户名单由自建 CRM 管理。演示中只展示关联关系，不连接真实 CRM。'),
 R('r2','邮件 / WhatsApp / 官网',906,-48,['out','rep'],'对外通道。演示中所有发送都是模拟；WhatsApp 的真实接入方式取决于账号类型，见左侧工具条「WhatsApp 接入说明」。',190),
 R('r3','产品库',1308,478,['match'],'产品与配置规则由产品管理系统提供。演示中使用写在前端的示例产品库。'),
 R('r4','易飞 ERP · 成本',1053,560,['cost'],'成本、库存、交期在真实运行时必须来自业务系统，不能由语言模型生成。演示中使用示例价格表。'),
 R('r5','报价系统',798,478,['quo'],'报价单、版本与审批记录由报价系统管理。演示中只展示关联关系。'),
 R('r6','易飞 ERP · 订单',33,478,['ord'],'客户确认后在易飞 ERP 建单。演示中只生成模拟订单号，不写入任何真实系统。')
 ],init(sc){
  sc.agg.src={status:'running',label:'',progress:.35,attempt:1,err:'',idx:0,tasks:SRC.map(t=>({...t,on:true,runs:0,found:t.f0}))};
  L(C(sc,null,'src'),'run','开始：'+srcTask(sc,sc.agg.src.tasks[0]),28);
  for(const c of CUST)mkFlow(sc,c.id,c.name,flowData(c));
  const fl=id=>sc.flows.find(f=>f.id===id),g=(f,id)=>C(sc,f,id);
  const pre=(f,ids)=>{let t=2;for(const id of ids){const c=g(f,id);c.n.status='done';c.n.progress=1;L(c,'done','完成：'+T(c.d.out,c),t);t+=3;}};
  const sentOut=(f,replied)=>{const D=f.data;D.inCRM=true;S.ledger['crm:'+f.id]=0;D.letter=draftLetter(D);mkTouches(D);D.touches.forEach((t,i)=>t.st=i?(replied?'已取消（客户已回复）':'已排程'):'已发送');S.ledger[`send:out:${f.id}:1`]=0;
    if(replied){const m=D.c.msg;D.thread.push({ch:m.ch,dir:'in',text:m.text,att:m.att},...D.c.post.map(x=>({...x})));S.ledger['evt:msg:'+m.id]=0;}};
  /* Viet Lumen：档案待负责人确认 */
  let f=fl('vl');pre(f,['enr']);let c=g(f,'crm');c.n.status='review';c.n.label='待确认';c.n.progress=1;L(c,'rev','档案已整理，等待负责人确认；确认前不会写入 CRM',9);
  /* Aurora：客户已回复，追问草稿待审批 */
  f=fl('au');sentOut(f,true);pre(f,['enr','crm','out']);f.nodes.out.label='已回复';S.lastIn={sc:'lead',f:'au',id:'out',key:'evt:msg:'+f.data.c.msg.id,desc:'客户回复消息'};
  c=g(f,'rep');f.data.reply=draftReply(f.data);f.data.round=1;c.n.phase='read';c.n.status='review';c.n.label='待审批';c.n.progress=1;L(c,'rev','需求已提取，客户未提供：色温、光束角；追问草稿待审批',22);
  /* Nordlys：开发信已发送，等待回复 */
  f=fl('nd');sentOut(f,false);pre(f,['enr','crm']);c=g(f,'out');c.n.phase='send';c.n.status='wait';c.n.label='等待回复';c.n.progress=1;c.n.timer=18;L(c,'info','开发信已模拟发送，等待客户回复',16);
  /* Saigon Decor：配置校验与成本查询并行处理中 */
  f=fl('sg');sentOut(f,true);pre(f,['enr','crm','out','rep','match']);f.nodes.out.label='已回复';f.data.round=1;
  c=g(f,'cfg');c.n.status='running';c.n.progress=.5;L(c,'run','开始：'+T(c.d.task,c),27);c=g(f,'cost');c.n.status='running';c.n.progress=.25;L(c,'run','开始：'+T(c.d.task,c),27);
  sc.fi=0;
 }},
quote:{title:'一句话报价',flowLabel:'当前任务',nodes:[
 N('cmd','令','指令解析',0,120,{dur:2,type:'rule',gate:true,ai:'cmd',
  task:'解析报价指令（前端规则，不调用 AI）',idleText:'等待下方输入指令',inp:c=>c.D.cmd?`“${c.D.cmd}”`:'尚未收到指令',proc:'用预设规则从一句话里识别客户、产品、配置、数量、币种',
  fin(c){const m=missing(c.D.p);setSt(c,'review',m.length?'待补充':'待确认');L(c,'rev',m.length?'指令已解析，缺少关键字段：'+m.join('、'):'指令已解析，等待确认解析结果');},
  revT:c=>{const m=missing(c.D.p);return m.length?'待补充：'+m.join('、'):'等待确认解析结果';},why:'解析结果需要确认后才会触发校验与成本查询',
  out:c=>`已确认：${c.D.p.customer} · ${c.D.p.qty} 套 · ${c.D.p.currency} · ${cfgS(c.D.p)}`,
  acts:c=>c.n.status==='review'?[B('在下方核对并确认','dockFocus',null,1)]:[]}),
 ...tail({cfg:[265,10],cost:[265,230],quo:[530,120],appr:[795,120],conf:[1060,120],ord:[1325,120]},'cmd'),
 R('r7','示例价格表',298,362,['cost'],'写在前端里的假设价格表：灯体、芯片、电源、配件、包装、工时与数量阶梯。所有金额均为演示数据。'),
 R('r8','易飞 ERP · 订单',1358,252,['ord'],'客户确认后才会建单。演示中只生成模拟订单号，不写入任何真实系统。')
 ],init(sc){mkFlow(sc,'q','一句话报价任务',{p:null,cmd:'',submitted:false,margin:.28,manual:{},ver:1,auto:false});}},
doc:{title:'技术资料生成',flowLabel:'当前型号',nodes:[
 N('up','传','示例模型上传',0,150,{dur:4,type:'api',api:'文件存储',task:'登记 TL-20 示例模型',inp:'TL-20_demo.step（示例文件名，未真实上传）',proc:'只登记文件信息；本阶段不做真实 STP / STEP / X_T 转换',out:'示例模型已登记'}),
 N('mdl','模','模型处理',255,150,{deps:['up'],dur:7,type:'calc',task:'整理零件层级与命名（模拟）',inp:'示例模型',proc:'拆出两份数据，分别给渲染分支与 CAD 分支',out:'输出两份：渲染用模型、CAD 几何体'}),
 N('mat','材','材质与灯光',510,20,{deps:['mdl'],dur:6,type:'rule',task:c=>`套用「${pv(c.sc,'mat','mat')}」材质与「${pv(c.sc,'mat','hdr')}」灯光`,inp:'渲染用模型',proc:'按预设套用材质与灯光方案',out:'材质灯光方案 1 套（示例）',params:[{k:'mat',label:'材质预设',v:'哑黑喷涂'},{k:'hdr',label:'灯光预设',v:'柔光棚'}]}),
 N('rnd','渲','3D 渲染',765,20,{deps:['mat'],type:'api',api:'渲染队列',durOf:c=>MACH[c.D.machine].dur,
  enter(c){setSt(c,'queued','排队中');c.n.progress=0;c.n.timer=MACH[c.D.machine].queue;L(c,'info',`进入队列：${MACH[c.D.machine].name}`);},
  tick(c,dt){c.n.timer-=dt;if(c.n.timer<=0)runNode(c,'开始渲染');},
  task:c=>`渲染产品图 · ${MACH[c.D.machine].name}`,inp:'材质灯光方案',proc:'把渲染任务派给办公室渲染机并排队；本阶段不做真实 GPU 渲染',
  why:'等待渲染机空闲（模拟排队）',out:c=>`产品图 1 张（演示素材）· 执行机器：${MACH[c.D.machine].name}`,preview:['lamp'],
  extra:c=>'<span class="sec">渲染资源</span><div class="opt">'+MACH.map((m,i)=>`<button class="${c.D.machine===i?'on':''}" data-act="machine" data-v="${i}">${esc(m.name)}<small>${esc(m.note)}</small></button>`).join('')+'</div>'}),
 N('cad','投','CAD 几何投影',510,290,{deps:['mdl'],dur:6,type:'calc',task:'由 CAD 几何体生成三视图投影',inp:'CAD 几何体（不使用渲染图）',proc:'从几何体投影出视图；本阶段不做真实几何测量',out:'侧视 / 俯视投影（示例）'}),
 N('dim','尺','尺寸标注',765,290,{deps:['cad'],dur:5,type:'calc',task:'在投影视图上标注尺寸',inp:'CAD 投影视图',proc:'尺寸来自 CAD 几何，不从渲染图推测',out:'尺寸图 1 张（演示尺寸，来自 CAD 分支）',preview:['dims']}),
 N('ds','表','Data Sheet 合成',1020,150,{deps:['rnd','dim'],dur:6,type:'calc',task:c=>`合并产品图、尺寸图与参数（v${c.D.ver}）`,inp:'产品图 + 尺寸图 + 产品参数（两个分支都完成才开始）',proc:'按模板合成 Data Sheet',out:c=>`Data Sheet 草稿 v${c.D.ver}（演示素材）`,preview:['sheet']}),
 N('dappr','审','资料审批',1275,150,{deps:['ds'],dur:1.5,type:'human',task:'整理审批材料',inp:c=>`Data Sheet 草稿 v${c.D.ver}`,proc:'人工审批：通过后才入库',
  fin(c){setSt(c,'review','待审批');L(c,'rev',`Data Sheet v${c.D.ver} 等待人工审批`);},revT:c=>`Data Sheet v${c.D.ver} 等待人工审批`,why:'资料审批通过后才会进入产品资料库',
  out:c=>`资料审批通过（v${c.D.ver}）`,preview:['sheet'],
  acts:c=>c.n.status==='review'?[B('通过审批','docOk',null,1),B('退回：重排 Data Sheet','docBack','ds'),B('退回：重做渲染','docBack','mat'),B('退回：重做尺寸图','docBack','cad')]:[]}),
 N('lib','库','产品资料库',1275,345,{deps:['dappr'],dur:5,type:'api',api:'产品库 / 官网资料接口',task:'归档并同步到产品库与官网资料区（模拟）',inp:'已审批的资料',proc:'模拟同步；不写入任何真实系统',fxAt:.5,
  fx(c){effect(c,`lib:TL-20:v${c.D.ver}`,`同步 TL-20 资料包 v${c.D.ver}`,()=>{c.D.synced=c.D.ver;L(c,'info',`TL-20 资料包 v${c.D.ver} 已模拟同步到产品库与官网资料区`);});},
  out:c=>`已归档 TL-20 资料包 v${c.D.ver}，并模拟同步到产品库与官网资料区`,preview:['lamp','dims','sheet']}),
 R('r9','易飞 ERP',1053,288,['ds'],'Data Sheet 中的物料编码与参数在真实运行时来自 ERP 与产品库。演示中仅展示关联关系。'),
 R('r10','公司官网',1050,366,['lib'],'审批通过后，资料同步到官网的资料下载区（模拟）。不为每个资源单独做管理后台。'),
 R('r11','销售网站',1050,420,['lib'],'销售网站的产品页从资料库取用 Data Sheet（模拟）。')
 ],init(sc){
  const f=mkFlow(sc,'tl20','TL-20 导轨射灯（示例型号）',{machine:0,ver:1}),g=id=>C(sc,f,id);
  for(const [id,t] of [['up',3],['mdl',10]]){const c=g(id);c.n.status='done';c.n.progress=1;L(c,'done','完成：'+T(c.d.out,c),t);}
  let c=g('mat');c.n.status='running';c.n.progress=.55;L(c,'run','开始：'+T(c.d.task,c),24);c=g('cad');c.n.status='running';c.n.progress=.4;L(c,'run','开始：'+T(c.d.task,c),24);
 }}
};
const flowData=c=>({c,prof:mkProf(c),p:{customer:c.name,...c.req},ext:{...c.ext},miss:[...c.miss],thread:c.pre.map(m=>({...m})),margin:.28,manual:{},ver:1,auto:true,plan:{lang:c.mlang,time:'09:30',gap:3,max:3},touches:[],letter:''});
const FOLLOW=16,TAIL=['cfg','cost','quo','appr','conf','ord'];

function mkScene(id){
  const def=DEFS[id],sc={id,def,defs:{},order:[],edges:[],lay:{},view:{x:0,y:0,k:1},fitted:false,flows:[],fi:0,agg:{}};
  for(const d of def.nodes){sc.defs[d.id]=d;sc.order.push(d.id);
    sc.lay[d.id]={x:d.x,y:d.y,w:d.w,h:d.h,name:d.name,dur:d.dur,params:(d.params||[]).map(p=>({...p}))};
    for(const dep of d.deps)sc.edges.push({a:dep,b:d.id});
    if(d.kind==='res')for(const l of d.links)sc.edges.push({a:d.id,b:l,res:true});}
  return sc;
}
function mkFlow(sc,id,label,data){
  const f={id,label,data,nodes:{},takeover:false};
  for(const nid of sc.order){const d=sc.defs[nid];if(d.kind==='res'||d.agg)continue;f.nodes[nid]={status:'idle',label:'',progress:0,attempt:1,err:'',fx:false,gate:!!d.gate,phase:'',timer:0};}
  sc.flows.push(f);return f;
}
function initAll(){S.clock=30;S.log=[];S.ledger={};S.lastIn=null;S.fault=false;S.seq={};
  for(const k in DEFS){const sc=S.scenes[k]||(S.scenes[k]=mkScene(k));sc.flows=[];sc.agg={};sc.fi=0;sc.def.init(sc);}}
