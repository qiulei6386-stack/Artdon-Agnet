/* Soulighting AI Workflow Center · js/agent-recs.js — 每个 Agent 的真实模型短标 + 空闲/可派活时的智能推荐引擎 */
'use strict';
(function(){
const TASK_MAP={src:'discover',enr:'enr',out:'letter',rep:'reply',cmd:'cmd',gpt:'gpt',ppt:'ppt'};
const STATIC_TAG={
  crm:['人工·CRM','人工审核 + 广州 CRM 自动去重写入','m'],
  match:['产品规则','Artdon 产品库规则匹配（不调用 LLM）','r'],
  cfg:['配置规则','功率 / 芯片 / 电源 / 配件规则引擎','r'],
  cost:['易飞ERP','易飞 ERP 实时成本缓存查询','a'],
  quo:['报价引擎','阶梯成本 + 利润率 + 汇率计算','r'],
  appr:['人工审批','负责人正式报价审批闸门','m'],
  conf:['邮件回执','报价外发与客户确认追踪','a'],
  ord:['易飞建单','易飞 ERP 销售订单幂等写入','a'],
  up:['文件存储','STEP / CAD 模型文件登记','a'],
  mdl:['几何引擎','模型层级与几何体拆解','r'],
  mat:['材质规则','灯具材质与光学场景预设','r'],
  rnd:['3D渲染','渲染机队列渲染输出','a'],
  cad:['CAD投影','CAD 几何三视图投影','r'],
  dim:['尺寸规则','几何尺寸自动标注','r'],
  ds:['PDF引擎','Data Sheet 版式合成','r'],
  dappr:['人工审批','技术资料发布前人工审批','m'],
  lib:['资料库','产品资料库与官网同步','a']
};

function shortModelName(m){
  const s=String(m||'').trim();if(!s)return '';
  let x;
  if((x=s.match(/^gemini-(\d+(?:\.\d+)?)/i)))return 'Gemini '+x[1];
  if(/gpt-4o-mini/i.test(s))return 'GPT-4o-mini';
  if(/gpt-4o/i.test(s))return 'GPT-4o';
  if((x=s.match(/^gpt-6(?:\.(\d+))?-([a-z]+)/i)))return 'GPT-6.'+(x[1]||'0')+' '+x[2][0].toUpperCase()+x[2].slice(1);
  if((x=s.match(/^gpt-(\d+(?:\.\d+)?\w*)/i)))return 'GPT-'+x[1];
  if((x=s.match(/^claude-(?:sonnet|opus|haiku)-(\d+)[-.](\d+)/i)))return 'Claude '+x[1]+'.'+x[2];
  if(/claude/i.test(s))return 'Claude';
  return s.length>13?s.slice(0,12)+'…':s;
}

function modelInfo(id,d){
  if(STATIC_TAG[id]){const [label,full,cls]=STATIC_TAG[id];return {label,full,cls};}
  const B=window.__slApi&&window.__slApi.B;
  const provs=(B&&B.provs)||[],tasks=(B&&B.tasks)||[];
  const provModel=p=>(provs.find(x=>x.provider===p)||{}).default_model||'';
  const tkKey=TASK_MAP[id];
  if(B&&B.tok&&tkKey){
    if(tkKey==='discover'){
      const m=provModel('gemini')||'gemini-3.8-flash';
      return {label:shortModelName(m),full:`Google Gemini (${m}) · Search Grounding`,cls:'ai'};
    }
    if(tkKey==='gpt'){
      const m=provModel('openai')||'gpt-6.2-sol';
      return {label:shortModelName(m),full:`OpenAI (${m}) · GPT 工具循环`,cls:'ai'};
    }
    const t=tasks.find(x=>x.task_key===tkKey);
    if(t){
      const raw=t.model||provModel(t.provider)||t.provider;
      const lbl=shortModelName(raw)+(t.mode==='demo'?'·演':'');
      return {label:lbl,full:`${t.provider}/${raw}（${t.mode==='real'?'真实调用':'演示模式'}）`,cls:'ai'};
    }
  }
  const def=(id==='src'||id==='enr'||id==='rep'||id==='ppt')?['Gemini 3.8','Google Gemini (gemini-3.8-flash)']:['GPT-6.2 Sol','OpenAI (gpt-6.2-sol)'];
  return {label:def[0],full:def[1],cls:'ai'};
}

function leadScore(B,l){
  if(!l)return 0;
  const rs=(B&&B.rsStates&&B.rsStates[String(l.id)])||{},rj=l.research_json||{},pj=(l.profile_json||{}).fit_score;
  const v=rs.screening_score??rj.fit_score??(pj&&pj.v);
  if(v!=null&&v!=='')return +v||0;
  return ((l.profile_json||{}).fit_grade||{}).v==='A'?88:0;
}

function buildRecs(sc,f,id){
  const B=window.__slApi&&window.__slApi.B,live=!!(B&&B.tok),rl=f&&f.realLead&&f.realLead.id?f.realLead:null;
  if(!live||sc.id!=='lead'){
    const map={
      cmd:{title:'空闲可派活 · 推荐操作',hint:'支持广州 ERP 676 款真实 BOM + 易飞 2,200+ 芯片/驱动物料直接算价',items:[{t:'一键试算：52.08516 + CREE 1820 芯片报价',d:'直接调用广州真实 BOM 与易飞物料价格试算阶梯报价并出 PDF',a:'gzqSampleCmd',p:1},{t:'聚焦一句话报价输入框',d:'自行输入型号、芯片、电源与数量要求',a:'dockFocus',p:0}]},
      up:{title:'空闲可派活 · 推荐操作',hint:'支持上传 .step / .stp / .igs / .stl 真实模型自动生成 Data Sheet',items:[{t:'上传真实 STEP 模型',d:'打开技术资料上传控制台',a:'realOpen',p:1}]}
    };
    return map[id]||{title:'空闲可派活 · 推荐动作',hint:live?'可在当前节点查看详情或发起下一步任务':'请先登录真实后端以获取实时客户队列推荐',items:live?[]:[{t:'登录真实后端',d:'连接 Tokyo API 与真实客户池',a:'realOpen',p:1}]};
  }
  const leads=(B.leads||[]).filter(l=>l.status!=='dropped'),autoThr=+((B.settings||{}).auto_research_min_score||85);
  if(id==='enr'){
    const pend=leads.filter(l=>l.research_status!=='done'&&l.research_status!=='running');
    const geAuto=pend.filter(l=>leadScore(B,l)>=autoThr);
    const midThr=Math.max(55,autoThr-10);
    const geMid=pend.filter(l=>leadScore(B,l)>=midThr&&leadScore(B,l)<autoThr);
    const stale=leads.filter(l=>l.research_status==='done'&&leadScore(B,l)>=midThr&&(!(l.research_json||{}).gallery));
    const items=[];
    if(rl&&rl.research_status!=='done'&&rl.research_status!=='running')
      items.push({t:`背调当前客户「${rl.name}」`,d:`当前评分 ${leadScore(B,rl)||'未评分'} 分 · 抓取官网案例/产品图并生成 A4 PDF`,a:'discResearch',v:rl.id,p:1});
    if(geMid.length)
      items.push({t:`下探手动背调 ≥${midThr} 分（${geMid.length} 家）`,d:`自动档为 ≥${autoThr} 分；这些 ${midThr}–${autoThr-1} 分高潜力客户建议手动补充背调`,a:'recResearchScore',v:`${midThr}:0:0`,p:items.length===0});
    if(geAuto.length)
      items.push({t:`补跑 ≥${autoThr} 分待背调（${geAuto.length} 家）`,d:`已达自动规则线，可立即一键入队`,a:'recResearchScore',v:`${autoThr}:0:0`,p:items.length===0});
    if(pend.length)
      items.push({t:`包含未评分 / ≥60 分批量背调（共 ${pend.length} 家）`,d:`把尚未做过背调或初筛未达自动线的线索一并查清底细`,a:'recResearchScore',v:'60:1:0',p:items.length===0});
    if(stale.length)
      items.push({t:`重跑无实拍图旧报告（≥${midThr} 分，${stale.length} 家）`,d:`为已背调但缺少官网实拍图的老客户升级新版图文 A4 PDF`,a:'recResearchScore',v:`${midThr}:0:1`,p:0});
    if(!items.length)
      items.push({t:`≥${autoThr} 分与 ≥${midThr} 分客户已全部背调完成 ✓`,d:`推荐前往「客户搜寻」开启下一轮东南亚拓客，或重跑重点客户最新动态`,a:'sel',v:'src',p:1});
    return {title:'深度背调 · 智能派活推荐',hint:`当前自动阈值 ≥${autoThr} 分；手动派活可下探 ≥${midThr} 分或重跑旧报告`,items};
  }
  if(id==='src'){
    const camps=(B.campaigns||[]).filter(c=>c.enabled&&!c.archived).slice().sort((a,b)=>String(a.last_run_at||'').localeCompare(String(b.last_run_at||'')));
    const items=[];
    if(camps[0])items.push({t:`运行最久未执行的计划：${camps[0].name}`,d:`${camps[0].country||''} · 上次运行 ${camps[0].last_run_at||'从未运行'}`,a:'agOpen',v:'plans:'+camps[0].id,p:1});
    items.push({t:'新建高客单价市场搜索计划',d:'支持多渠道（Google 网页 / LinkedIn / YouTube）定时搜客',a:'agOpen',v:'plans:new',p:items.length===0});
    items.push({t:`同步 Artdon 官网产品库（当前 ${B.catalog.length} 款）`,d:'让后续背调匹配与开发信引用最新的灯具照片和规格书',a:'discSyncCatalog',v:'',p:0});
    return {title:'客户搜寻 · 智能派活推荐',hint:`当前共 ${leads.length} 家有效客户 · 命中 ≥${autoThr} 分自动进背调`,items};
  }
  if(id==='crm'){
    const ready=leads.filter(l=>!l.in_crm&&(l.research_status==='done'||((B.rsStates||{})[String(l.id)]||{}).report_id)).sort((a,b)=>leadScore(B,b)-leadScore(B,a));
    const failGz=leads.filter(l=>l.in_crm&&(l.gz_sync_status==='failed'||l.gz_sync_status==='none'));
    const items=[];
    if(ready[0])items.push({t:`优先审阅最高分客户：${ready[0].name}（${leadScore(B,ready[0])||'—'}分）`,d:`已完成深度背调，查看 PDF 无误后一键入库广州 CRM（SUKIE）`,a:'discReview',v:ready[0].id,p:1});
    if(ready.length>1)items.push({t:`还有 ${ready.length} 家已背调待确认入库`,d:`前往最新背调报告列表逐批确认入库`,a:'rcOpen',v:'list',p:0});
    if(failGz.length)items.push({t:`重推广州 CRM（${failGz.length} 家待同步）`,d:`立即将「${failGz[0].name}」等客户推入广州 SUKIE 客户库`,a:'realSyncGz',v:failGz[0].id,p:items.length===0});
    if(!items.length)items.push({t:'已背调客户均已审阅入库 ✓',d:'可进入「营销触达」由 GPT 起草图文开发信',a:'sel',v:'out',p:1});
    return {title:'审阅入库 · 智能派活推荐',hint:'确认入库后自动去重写入广州真实 CRM（归属 SUKIE）',items};
  }
  if(id==='out'){
    const needDraft=leads.filter(l=>l.in_crm&&!(l.touch_count>0)).sort((a,b)=>leadScore(B,b)-leadScore(B,a));
    const waitAppr=leads.filter(l=>l.in_crm&&(l.touch_count>0)&&l.draft_status!=='scheduled');
    const items=[];
    if(needDraft[0])items.push({t:`为「${needDraft[0].name}」写图文开发信`,d:`已入库客户（${leadScore(B,needDraft[0])||'—'}分），自动匹配官网案例与 3 款 Artdon 灯具`,a:'discDraft',v:needDraft[0].id,p:1});
    if(waitAppr[0])items.push({t:`审批「${waitAppr[0].name}」开发信草稿`,d:`共有 ${waitAppr.length} 封开发信已写好等待你预览并批准排程`,a:'discPreview',v:waitAppr[0].id,p:items.length===0});
    if(!items.length)items.push({t:'暂无待起草开发信',d:'先去「审阅入库」确认更多高分客户吧',a:'sel',v:'crm',p:1});
    return {title:'营销触达 · 智能派活推荐',hint:'批准之前不会发送任何邮件；支持预览与编辑',items};
  }
  if(id==='gpt'){
    const cname=rl?rl.name:'Mestar Lighting';
    return {title:'GPT 通用 Agent · 一键派单模板',hint:'点选下方任意模板，自动填好指令并立刻可派单（可带文件/图片）',items:[
      {t:`为「${cname}」写一段 WhatsApp 破冰 + 产品卖点`,d:'结合官网与客户所在国工程偏好起草 100 词内英文短讯',a:'recGptPreset',v:'0',p:1},
      {t:'灯具图片去背 + 规格书参数核对',d:'上传灯具图或规格书后，核对官网型号并输出英文卖点页',a:'recGptPreset',v:'1',p:0},
      {t:'生成本周东南亚客户推进简报',d:'汇总待背调、已入库（SUKIE）与待发信进展',a:'recGptPreset',v:'2',p:0}
    ]};
  }
  if(id==='ppt'){
    const cname=rl?rl.name:'目标客户';
    return {title:'PPT 方案 Agent · 一键生成模板',hint:'支持文字 + 图片 + Word/PDF/Excel + 4 套预设风格或自传公司 .pptx 母版',items:[
      {t:`为「${cname}」生成定制照明提案 PPT`,d:'自动带入当前客户背调报告、官网案例图与推荐 Artdon 产品',a:'pptPreset',v:'lead',p:1},
      {t:'把文字 / Word / 图片快速转为 16:9 演示 PPT',d:'填入主题说明并上传文档或实拍图，自动拆页并排版可编辑 .pptx',a:'pptPreset',v:'custom',p:0},
      {t:'上传公司标准 .pptx 母版模板',d:'先传好公司自己的 PPT 母版，后续一键套用公司 Logo 与配色',a:'pptPickTpl',v:'',p:0}
    ]};
  }
  if(id==='rep'||id==='match'||id==='cfg'||id==='cost'||id==='quo'||id==='appr'||id==='conf'||id==='ord'){
    return {title:'下游报价与跟进 · 推荐动作',hint:rl?`当前客户：${rl.name}`:'当前步骤支持智能辅助或一句话报价试算',items:[
      {t:'用「一句话报价」快速试算',d:'输入型号、芯片、电源、数量即可生成真实阶梯报价',a:'recJumpQuote',v:'',p:1},
      {t:'交给 GPT 通用 Agent 协助处理',d:'把当前客户上下文带给 GPT 做英文方案或对比表',a:'gaHand',v:id,p:0}
    ]};
  }
  return null;
}

function renderBox(sc,f,id,w){
  const rec=buildRecs(sc,f,id);if(!rec)return '';
  const mi=modelInfo(id,sc.defs[id]),fold=typeof PFOLD!=='undefined',o=!fold||PFOLD.isOpen('rec',false),more=rec.items.length-1;
  const items=o?rec.items:rec.items.slice(0,1);
  /* 默认只露出最优先的一条建议，其余点标题行展开 */
  return `<div class="rec-box${o?' open':''}"><${fold?'button class="rec-hd pf-h" data-act="pfToggle" data-v="rec"':'div class="rec-hd"'}><b>${esc(rec.title)}</b><span class="tag tg-${mi.cls==='ai'?'m':'u'}" data-notr>${esc(mi.label)}</span>`
    +`${more>0?`<small class="pf-sum">${o?'收起':'另有 '+more+' 条建议'}</small>`:''}${fold&&more>0?'<i class="pf-ar"></i>':''}</${fold?'button':'div'}>`
    +(o?`<div class="note" style="margin:2px 0 7px">${esc(rec.hint)}</div>`:'')
    +`<div class="rec-list">${items.map(it=>`<button class="rec-it${it.p?' pri':''}" data-act="${esc(it.a)}"${it.v!=null?` data-v="${esc(it.v)}"`:''}><b>${esc(it.t)}</b><small>${esc(it.d)}</small></button>`).join('')}</div></div>`;
}

window.AGENT_RECS={modelInfo,renderBox};
})();
