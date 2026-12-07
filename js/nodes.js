/* Soulighting AI Workflow Center · js/nodes.js — 三个场景的节点与连线定义 */
'use strict';
/* ================= 节点定义 ================= */
function N(id,ic,name,x,y,o){return Object.assign({id,ic,name,x,y,w:268,h:134,deps:[],dur:6,type:'ai',params:[]},o);}
function loadNodeScales(){try{return JSON.parse(localStorage.getItem('sl_node_scales')||'{}')||{};}catch(_){return {};}}
function saveNodeScale(scId,id,s){try{const m=loadNodeScales(),k=scId+'.'+id;if(Math.abs(s-1)<0.005)delete m[k];else m[k]=s;localStorage.setItem('sl_node_scales',JSON.stringify(m));}catch(_){}}
/* AGENT 位置的本机副本（按登录账号分开）：页面一打开就按上次的位置画，不等服务器返回；synced=false 表示还没存到服务器 */
function posUser(){try{const t=localStorage.getItem('sl_jwt')||'';if(!t)return '';let b=t.split('.')[1].replace(/-/g,'+').replace(/_/g,'/');while(b.length%4)b+='=';return JSON.parse(atob(b)).sub||'';}catch(_){return '';}}
function loadNodePos(){const u=posUser();if(!u)return {};try{return (JSON.parse(localStorage.getItem('sl_node_pos')||'{}')[u])||{};}catch(_){return {};}}
function saveNodePos(scId,lay,synced){const u=posUser();if(!u)return;try{const all=JSON.parse(localStorage.getItem('sl_node_pos')||'{}');(all[u]=all[u]||{})[scId]={lay,synced:!!synced};localStorage.setItem('sl_node_pos',JSON.stringify(all));}catch(_){}}
function loadUiView(){const u=posUser();if(!u)return {};try{return (JSON.parse(localStorage.getItem('sl_ui_view')||'{}')[u])||{};}catch(_){return {};}}
function saveUiView(patch){const u=posUser();if(!u)return;try{const all=JSON.parse(localStorage.getItem('sl_ui_view')||'{}'),cur=all[u]||{};all[u]=Object.assign({},cur,patch,{views:Object.assign({},cur.views||{},patch.views||{})});localStorage.setItem('sl_ui_view',JSON.stringify(all));}catch(_){}}
function loadWfCache(){const u=posUser();if(!u)return [];try{return (JSON.parse(localStorage.getItem('sl_wf_cache')||'{}')[u])||[];}catch(_){return [];}}
function saveWfCache(list){const u=posUser();if(!u)return;try{const all=JSON.parse(localStorage.getItem('sl_wf_cache')||'{}');all[u]=Array.isArray(list)?list:[];localStorage.setItem('sl_wf_cache',JSON.stringify(all));}catch(_){}}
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

const SRC=[{k:'web',name:'网络搜索',task:'',y:[5,3,4],f0:0},{k:'off',name:'线下收集',task:'整理展会收集的客户资料',y:[2,1],f0:0},{k:'imp',name:'名单导入',task:'解析手动导入的客户名单',y:[8,0],f0:0},{k:'site',name:'官网询盘',task:'识别官网新询盘',y:[1,2],f0:0},{k:'wa',name:'邮件 / WhatsApp',task:'识别邮件与 WhatsApp 中的新线索',y:[1,1],f0:0}];
const DEFS={
lead:{title:'从客户搜寻到订单',flowLabel:'当前客户',nodes:[
 N('src','搜','客户搜寻',0,30,{agg:true,type:'mix',dur:7,
  task:c=>{const B=window.__slApi&&window.__slApi.B;if(B&&B.tok)return `已核验 ${B.leads.length} 家真实客户 · 官网产品 ${B.catalog.length} 款`;return '等待连接真实后端';},
  inp:c=>{const B=window.__slApi&&window.__slApi.B;return B&&B.tok?`每日自动搜客计划 ${B.campaigns.filter(x=>x.enabled).length} 条启用（东南亚）`:'登录后同步真实搜客计划';},proc:'Gemini Google Search 联网搜客 + 官网实时抓取核验',
  out:c=>{const B=window.__slApi&&window.__slApi.B;return B&&B.tok?`累计真实客户 ${B.leads.length} 家`:'尚未加载';},
  extra:c=>{const B=window.__slApi&&window.__slApi.B;if(B&&B.tok&&B.campaigns.length)return '<span class="sec">每日自动搜客计划</span><div class="opt">'+B.campaigns.map(cp=>`<button class="${cp.enabled?'on':''}" data-act="agOpen" data-v="plans:${cp.id}">${cp.enabled?'✓':'○'} ${esc(cp.name)}<small>${esc(cp.country)} · ${esc(cp.keywords)}</small></button>`).join('')+'</div>';return '';},
  acts:()=>[B('登录系统后台','realOpen',null,1)],
  params:[{k:'market',label:'目标市场',v:'东南亚'},{k:'platform',label:'搜索引擎',v:'Gemini Google Search'},{k:'kw',label:'关键词',v:'commercial lighting distributor'}]}),
 N('enr','析','深度背调',320,30,{deps:['src'],dur:8,ai:'enr',
  task:c=>c.f&&c.f.realLead?`对 ${c.f.realLead.name} 做深度背调并生成 PDF`:`分析客户资料`,
  inp:c=>c.f&&c.f.realLead?`官网：${c.f.realLead.domain||'未知'} · 来源：${c.f.realLead.source}`:'公开网页与全网检索',
  proc:'多页面抓取官网产品/案例/联系方式 + Gemini 全网搜索 + 生成 A4 中文背调 PDF',
  out:c=>{const rl=c.f&&c.f.realLead;if(!rl)return '待分析';const rj=rl.research_json||{};const p=(rj.website_products||[]).length,cs=(rj.project_cases||[]).length;
    if(rl.research_status==='done')return `已完成背调（官网产品 ${p} 项 · 案例 ${cs} 项 · PDF 已生成）`;
    if(rl.research_status==='running')return '正在深度抓取官网与全网搜索…';return '待执行深度背调（点击下方开始）';},
  extra:c=>c.f&&c.f.realLead&&c.f.realLead.ai_note?`<span class="sec">背调核心结论</span><div class="note" style="margin-top:0;white-space:pre-line">${esc(c.f.realLead.ai_note)}</div>`:'',
  acts:c=>{const rl=c.f&&c.f.realLead;if(!rl)return [B('去找客户','findOpen',null,1)];
    if(rl.research_status==='done')return [B('查看背调报告','discViewResearch',rl.id,1),B('打开 A4 PDF','discOpenPdf',rl.id),B('重新背调','discResearch',rl.id)];
    return [B('立即深度背调','discResearch',rl.id,1),B('去找客户','findOpen')];}}),
 N('crm','确','审阅入库',640,30,{deps:['enr'],dur:2,type:'human',
  task:c=>c.f&&c.f.realLead?`审阅 ${c.f.realLead.name} 背调 PDF 并决定是否入库`:'等待真实线索',
  inp:'第 2 步深度背调 PDF（产品、案例、联系方式与匹配建议）',proc:'按域名 / 邮箱 / 电话自动去重；真人查看背调 PDF 无误后点击确认入库 CRM',
  fin(c){setSt(c,'review','待确认');},
  revT:'等待负责人看 PDF 后确认入库',why:'确认无误并入库后才可起草个性化开发信',
  out:c=>c.f&&c.f.realLead&&c.f.realLead.in_crm?'已确认写入真实 CRM 客户库':'尚未入库',
  extra:c=>{const rl=c.f&&c.f.realLead;if(!rl)return '';const rj=rl.research_json||{};const st=rl.research_status==='done'?`已背调（${(rj.website_products||[]).length} 产品 / ${(rj.project_cases||[]).length} 案例）`:'尚未背调';
    return `<span class="sec">背调与联系方式核验</span><div class="note" style="margin-top:0">背调：${st}<br>官网：${esc(rl.domain||'未知')}<br>邮箱：${esc(rl.email||'未查到')}<br>电话：${esc(rl.phone||'未知')}</div>`;},
  acts:c=>{const rl=c.f&&c.f.realLead;if(!rl)return [B('去找客户','findOpen',null,1)];
    if(rl.status==='pending_confirm'){
      if(rl.research_status==='done')return [B('先看背调 PDF','discViewResearch',rl.id,1),B('确认入库 + AI 写信','discOnboardDraft',rl.id,1),B('仅入库','realLeadOk',rl.id),B('不跟进','discDrop',rl.id)];
      return [B('先执行深度背调','discResearch',rl.id,1),B('不跟进','discDrop',rl.id)];
    }
    if(rl.in_crm)return [B('查看背调报告','discViewResearch',rl.id),B(rl.touch_count>0?'预览开发信':'AI 写开发信',rl.touch_count>0?'discPreview':'discDraft',rl.id,1)];
    return [B('去找客户','findOpen')];}}),
 N('out','信','营销触达',960,30,{deps:['crm'],dur:7,ai:c=>c.n.phase==='draft'?'letter':'',durOf:c=>c.n.phase==='send'?3:+c.lay.dur,api:'邮件发送通道',
  enter(c){c.n.phase='draft';c.D.letter='';c.D.letterAI=false;runNode(c);},
  task:c=>c.f&&c.f.realLead?`为 ${c.f.realLead.name} 匹配 artdonlighting.com 产品写信`:'等待确认入库',
  inp:'已确认客户档案 + artdonlighting.com 真实产品库（78 款）',proc:'由 OpenAI GPT-6.2 匹配官网产品起草英文开发信；批准前不发送',fxAt:.5,
  fx(c){},
  fin(c){setSt(c,'review','待审批');},
  tick(c,dt){},
  revT:'开发信待审批（可预览）',waitT:'已批准排程，等待发送',
  why:'开发信必须经过你预览并批准排程后才会发送',
  out:c=>{const rl=c.f&&c.f.realLead;if(rl&&rl.touch_count>0)return `已生成 ${rl.touch_count} 次触达计划（状态：${rl.draft_status}）`;return '尚未起草开发信';},
  extra:c=>{const rl=c.f&&c.f.realLead;return rl&&rl.touch_count>0?`<div class="note">点击下方「预览开发信」即可直接在网页中查看完整主题、正文与匹配的官网产品链接。</div>`:'';},
  acts:c=>{const rl=c.f&&c.f.realLead;if(!rl)return [B('去找客户','findOpen',null,1)];
    if(rl.status==='pending_confirm')return [B('一键入库 + AI 写信','discOnboardDraft',rl.id,1)];
    if(rl.touch_count>0)return [B('预览开发信','discPreview',rl.id,1),B('重新 AI 生成','discDraft',rl.id),B('批准排程','discApproveOut',rl.id)];
    return [B('AI 写开发信','discDraft',rl.id,1)];}}),
 N('rep','复','回复与需求解析',1280,30,{deps:['out'],dur:8,ai:c=>c.n.phase==='read'?'reply':'',durOf:c=>c.n.phase==='supp'?3:+c.lay.dur,
  enter(c){c.n.phase='read';c.D.aiX=null;runNode(c);},
  task:c=>c.n.phase==='supp'?'合并客户补充的信息':`读取${CH[c.D.c.msg.ch]}回复并提取需求`,
  inp:c=>`${c.D.c.name} · ${[...new Set(c.D.thread.map(m=>CH[m.ch]))].join('、')||'各渠道'}（同一客户档案）`,proc:'AI 读取文字、图片与附件并提取需求；缺失信息生成追问，不自行猜测',
  fin(c){const D=c.D;if(c.n.phase==='supp')return 'done';D.reply=D.replyAI||draftReply(D);D.replyAI='';D.round=(D.round||0)+1;setSt(c,'review','待审批');
    L(c,'rev',D.miss.length?`需求已提取，客户未提供：${D.miss.join('、')}；追问草稿待审批`:'需求已提取；回复草稿待审批，批准前不会发送');},
  revT:c=>c.D.miss.length?`追问草稿待审批（缺 ${c.D.miss.join('、')}）`:'回复草稿待审批',waitT:c=>`已追问，等待客户补充：${c.D.miss.join('、')}`,
  why:c=>c.n.status==='review'?'询盘 / 报价类回复必须审批后才发送':'关键信息缺失时不自行猜测，等待客户补充',
  out:c=>`需求已确认：${cfgS(c.D.p)} · ${c.D.p.qty} 套 · ${c.D.p.currency}`,
  acts:c=>c.n.status==='review'?[B('审阅回复草稿','work','rep',1)]:c.n.status==='wait'?[B('模拟客户补充信息','custSupp',null,1),B('查看对话','work','rep')]:c.n.status==='done'?[B('查看对话与需求','work','rep')]:[]}),
 N('match','配','产品匹配',0,360,{deps:['rep'],dur:5,type:'rule',
  task:c=>`在产品库中匹配 ${c.D.p.power}W ${c.D.p.product}`,inp:'已确认的需求',proc:'产品库检索 + 配置规则筛选',
  out:c=>`推荐 ${model(c.D.p)} 系列 · ${cfgS(c.D.p)}`,
  extra:c=>c.n.status==='done'?matchHTML(c.D):''}),
 ...tail({cfg:[320,275],cost:[320,455],quo:[640,360],appr:[960,360],conf:[1280,360],ord:[1600,360]},'match'),
 N('gpt','智','GPT 通用 Agent',1600,30,{agg:true,type:'ai',dur:6,
  task:()=>'接收画布、聊天和各节点派来的任务',inp:'目标 + 图片 / 规格书 / 方案 / 表格 + 来源节点的记录',proc:'服务端工具循环：读文件、去背、联网检索、核对官网、写稿、生成文件、交付前检查',
  out:()=>'带版本的产物 + 来源 + 待核实项；发送与审批走原有流程',acts:()=>[B('打开 GPT Agent','gaOpen','chat',1)]}),
 N('ppt','演','PPT 方案 Agent',1600,195,{agg:true,type:'ai',dur:6,
  task:()=>'文字 / 图片 / Word / 客户背调一键生成可编辑 PPT',inp:'文字要求 + Word/PDF/Excel + 多图素材 + 预设风格或自传 .pptx 母版',proc:'Gemini / GPT 策划每页大纲与配图 → 16:9 专业排版引擎输出真 .pptx 文件',
  out:()=>'可直接下载编辑的 16:9 .pptx 文件 + 每页大纲预览与一键换肤重出',acts:()=>[]}),
 R('r1','广州真实 CRM（SUKIE）',685,-56,['crm'],'审阅确认入库后，会自动去重并同步写入广州正式 CRM（novlight.com · 归属 SUKIE），生成正式客户编号。',190),
 R('r2','邮件 / WhatsApp / 官网',1020,-56,['out','rep'],'对外通道。批准前不发送；WhatsApp 接入说明见左侧工具条。',190),
 R('r3','产品库',44,530,['match'],'artdonlighting.com 真实产品库（78 款，含图片、规格与 Catalogue PDF）。'),
 R('r4','易飞 ERP · 成本',364,618,['cost'],'成本、库存、交期来自广州易飞 ERP 同步缓存。'),
 R('r5','报价系统',685,530,['quo'],'报价单、版本与审批记录管理。'),
 R('r6','易飞 ERP · 订单',1644,530,['ord'],'客户确认后建单。')
 ],init(sc){
  sc.agg.gpt={status:'idle',label:'登录后可用',progress:0,attempt:1,err:''};
  sc.agg.ppt={status:'idle',label:'登录后可用',progress:0,attempt:1,err:''};
  sc.agg.src={status:'done',label:'已就绪',progress:1,attempt:1,err:'',idx:0,tasks:SRC.map(t=>({...t,on:true,runs:0,found:0}))};
  mkFlow(sc,'loading','等待加载真实客户…',{c:{name:'等待加载',country:'—',tz:7,src:'',unk:[],ids:[],msg:{ch:'email'}},prof:{},p:{customer:'',product:'导轨射灯',power:20,chip:'CREE',driver:'Tridonic',acc:'无',qty:500,currency:'USD'},ext:{},miss:[],thread:[],margin:.28,manual:{},ver:1,auto:true,plan:{lang:'英语',time:'09:30',gap:3,max:3},touches:[],letter:''});
  sc.fi=0;
 }},
quote:{title:'一句话报价',flowLabel:'当前任务',nodes:[
 N('cmd','令','指令解析',0,140,{dur:2,type:'rule',gate:true,ai:'cmd',
  task:'解析报价指令（前端规则，不调用 AI）',idleText:'等待下方输入指令',inp:c=>c.D.cmd?`“${c.D.cmd}”`:'尚未收到指令',proc:'用预设规则从一句话里识别客户、产品、配置、数量、币种',
  fin(c){const m=missing(c.D.p);setSt(c,'review',m.length?'待补充':'待确认');L(c,'rev',m.length?'指令已解析，缺少关键字段：'+m.join('、'):'指令已解析，等待确认解析结果');},
  revT:c=>{const m=missing(c.D.p);return m.length?'待补充：'+m.join('、'):'等待确认解析结果';},why:'解析结果需要确认后才会触发校验与成本查询',
  out:c=>`已确认：${c.D.p.customer} · ${c.D.p.qty} 套 · ${c.D.p.currency} · ${cfgS(c.D.p)}`,
  acts:c=>c.n.status==='review'?[B('在下方核对并确认','dockFocus',null,1)]:[]}),
 ...tail({cfg:[320,20],cost:[320,260],quo:[640,140],appr:[960,140],conf:[1280,140],ord:[1600,140]},'cmd'),
 R('r7','示例价格表',364,415,['cost'],'写在前端里的假设价格表：灯体、芯片、电源、配件、包装、工时与数量阶梯。所有金额均为演示数据。'),
 R('r8','易飞 ERP · 订单',1644,300,['ord'],'客户确认后才会建单。演示中只生成模拟订单号，不写入任何真实系统。')
 ],init(sc){mkFlow(sc,'q','一句话报价任务',{p:null,cmd:'',submitted:false,margin:.28,manual:{},ver:1,auto:false});}},
doc:{title:'技术资料生成',flowLabel:'当前型号',nodes:[
 N('up','传','示例模型上传',0,170,{dur:4,type:'api',api:'文件存储',task:'登记 TL-20 示例模型',inp:'TL-20_demo.step（示例文件名，未真实上传）',proc:'只登记文件信息；本阶段不做真实 STP / STEP / X_T 转换',out:'示例模型已登记'}),
 N('mdl','模','模型处理',320,170,{deps:['up'],dur:7,type:'calc',task:'整理零件层级与命名（模拟）',inp:'示例模型',proc:'拆出两份数据，分别给渲染分支与 CAD 分支',out:'输出两份：渲染用模型、CAD 几何体'}),
 N('mat','材','材质与灯光',640,20,{deps:['mdl'],dur:6,type:'rule',task:c=>`套用「${pv(c.sc,'mat','mat')}」材质与「${pv(c.sc,'mat','hdr')}」灯光`,inp:'渲染用模型',proc:'按预设套用材质与灯光方案',out:'材质灯光方案 1 套（示例）',params:[{k:'mat',label:'材质预设',v:'哑黑喷涂'},{k:'hdr',label:'灯光预设',v:'柔光棚'}]}),
 N('rnd','渲','3D 渲染',960,20,{deps:['mat'],type:'api',api:'渲染队列',durOf:c=>MACH[c.D.machine].dur,
  enter(c){setSt(c,'queued','排队中');c.n.progress=0;c.n.timer=MACH[c.D.machine].queue;L(c,'info',`进入队列：${MACH[c.D.machine].name}`);},
  tick(c,dt){c.n.timer-=dt;if(c.n.timer<=0)runNode(c,'开始渲染');},
  task:c=>`渲染产品图 · ${MACH[c.D.machine].name}`,inp:'材质灯光方案',proc:'把渲染任务派给办公室渲染机并排队；本阶段不做真实 GPU 渲染',
  why:'等待渲染机空闲（模拟排队）',out:c=>`产品图 1 张（演示素材）· 执行机器：${MACH[c.D.machine].name}`,preview:['lamp'],
  extra:c=>'<span class="sec">渲染资源</span><div class="opt">'+MACH.map((m,i)=>`<button class="${c.D.machine===i?'on':''}" data-act="machine" data-v="${i}">${esc(m.name)}<small>${esc(m.note)}</small></button>`).join('')+'</div>'}),
 N('cad','投','CAD 几何投影',640,320,{deps:['mdl'],dur:6,type:'calc',task:'由 CAD 几何体生成三视图投影',inp:'CAD 几何体（不使用渲染图）',proc:'从几何体投影出视图；本阶段不做真实几何测量',out:'侧视 / 俯视投影（示例）'}),
 N('dim','尺','尺寸标注',960,320,{deps:['cad'],dur:5,type:'calc',task:'在投影视图上标注尺寸',inp:'CAD 投影视图',proc:'尺寸来自 CAD 几何，不从渲染图推测',out:'尺寸图 1 张（演示尺寸，来自 CAD 分支）',preview:['dims']}),
 N('ds','表','Data Sheet 合成',1280,170,{deps:['rnd','dim'],dur:6,type:'calc',task:c=>`合并产品图、尺寸图与参数（v${c.D.ver}）`,inp:'产品图 + 尺寸图 + 产品参数（两个分支都完成才开始）',proc:'按模板合成 Data Sheet',out:c=>`Data Sheet 草稿 v${c.D.ver}（演示素材）`,preview:['sheet']}),
 N('dappr','审','资料审批',1600,170,{deps:['ds'],dur:1.5,type:'human',task:'整理审批材料',inp:c=>`Data Sheet 草稿 v${c.D.ver}`,proc:'人工审批：通过后才入库',
  fin(c){setSt(c,'review','待审批');L(c,'rev',`Data Sheet v${c.D.ver} 等待人工审批`);},revT:c=>`Data Sheet v${c.D.ver} 等待人工审批`,why:'资料审批通过后才会进入产品资料库',
  out:c=>`资料审批通过（v${c.D.ver}）`,preview:['sheet'],
  acts:c=>c.n.status==='review'?[B('通过审批','docOk',null,1),B('退回：重排 Data Sheet','docBack','ds'),B('退回：重做渲染','docBack','mat'),B('退回：重做尺寸图','docBack','cad')]:[]}),
 N('lib','库','产品资料库',1600,375,{deps:['dappr'],dur:5,type:'api',api:'产品库 / 官网资料接口',task:'归档并同步到产品库与官网资料区（模拟）',inp:'已审批的资料',proc:'模拟同步；不写入任何真实系统',fxAt:.5,
  fx(c){effect(c,`lib:TL-20:v${c.D.ver}`,`同步 TL-20 资料包 v${c.D.ver}`,()=>{c.D.synced=c.D.ver;L(c,'info',`TL-20 资料包 v${c.D.ver} 已模拟同步到产品库与官网资料区`);});},
  out:c=>`已归档 TL-20 资料包 v${c.D.ver}，并模拟同步到产品库与官网资料区`,preview:['lamp','dims','sheet']}),
 R('r9','易飞 ERP',1324,335,['ds'],'Data Sheet 中的物料编码与参数在真实运行时来自 ERP 与产品库。'),
 R('r10','公司官网',1324,405,['lib'],'审批通过后，资料同步到官网的资料下载区（模拟）。'),
 R('r11','销售网站',1324,465,['lib'],'销售网站的产品页从资料库取用 Data Sheet（模拟）。')
 ],init(sc){
  mkFlow(sc,'tl20','等待上传真实 STEP 模型',{machine:0,ver:1});
 }}
};
const flowData=c=>({c,prof:mkProf(c),p:{customer:c.name,...c.req},ext:{...c.ext},miss:[...c.miss],thread:c.pre.map(m=>({...m})),margin:.28,manual:{},ver:1,auto:true,plan:{lang:c.mlang,time:'09:30',gap:3,max:3},touches:[],letter:''});
const FOLLOW=16,TAIL=['cfg','cost','quo','appr','conf','ord'];

function mkScene(id){
  const def=DEFS[id],sc={id,def,defs:{},order:[],edges:[],lay:{},view:{x:0,y:0,k:1},fitted:false,flows:[],fi:0,agg:{}},ms=loadNodeScales(),pc=(loadNodePos()[id]||{}).lay||{};
  const sv=(loadUiView().views||{})[id],stW=typeof stage!=='undefined'&&stage?stage.clientWidth:0,stH=typeof stage!=='undefined'&&stage?stage.clientHeight:0;
  if(sv&&sv.k>0&&(sv.touched||!stW||(sv.sw===stW&&sv.sh===stH))){sc.view={x:sv.x,y:sv.y,k:sv.k};sc.fitted=true;sc.touched=!!sv.touched;}
  for(const d of def.nodes){sc.defs[d.id]=d;sc.order.push(d.id);const p=pc[d.id]||{};
    const rawS=d.kind==='res'?1:(+p.s||+ms[id+'.'+d.id]||1),s=Math.max(.75,Math.min(1.85,rawS));
    sc.lay[d.id]={x:typeof p.x==='number'?p.x:d.x,y:typeof p.y==='number'?p.y:d.y,w:Math.round(d.w*s),h:Math.round(d.h*s),s,name:d.name,dur:d.dur,params:(d.params||[]).map(p=>({...p}))};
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
