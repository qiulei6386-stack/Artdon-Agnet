/* Soulighting AI Workflow Center · js/llm.js — 模型接入、任务分配、密钥存储与调用统计 */
'use strict';
/* ================= 模型接入与任务分配 ================= */
/* 默认模型名只是建议值：各家模型更新很快，接入时请用「测试并拉取模型」取官方当前列表 */
const PROV={
 openai:{name:'OpenAI（GPT）',base:'https://api.openai.com/v1',models:['gpt-6.2-sol','gpt-6-luna'],doc:'developers.openai.com/api/docs/models',
  good:'适合：多语言商务写作（开发信、客户回复）、按固定字段输出 JSON（需求提取、指令解析）、函数调用。小型号适合大量短任务。'},
 gemini:{name:'Google Gemini',base:'https://generativelanguage.googleapis.com/v1beta',models:['gemini-3.8-flash','gemini-3.5-flash-lite'],doc:'ai.google.dev/gemini-api/docs/models',
  good:'适合：读取长文档、PDF、图片等多模态输入（客户附件、现场照片）；可开启 Google 搜索联网取证，适合客户资料补全（联网按次另计费，本原型未启用）；Flash-Lite 适合大批量、低成本任务。'},
 claude:{name:'Anthropic Claude',base:'https://api.anthropic.com/v1',models:['claude-sonnet-5-5','claude-haiku-5-5','claude-opus-5-5'],doc:'docs.claude.com',
  good:'适合：长文本写作与语气把控、遵循复杂指令、审阅与改写草稿。Haiku 适合快速、低成本的短任务。'},
 compat:{name:'OpenAI 兼容接口（自定义）',base:'',models:[],doc:'由服务方提供',
  good:'适合：DeepSeek、通义千问等提供 OpenAI 兼容接口的模型，或公司自建网关。需要填写 Base URL，例如 https://example.com/v1 。'}
};
const AITASK=[
 {k:'enr',name:'客户资料补全与分析',rec:'gemini',why:'理想做法是联网检索加长网页阅读。本原型的真实调用不联网，只分析已有资料，不编造事实。'},
 {k:'letter',name:'开发信起草',rec:'openai',why:'多语言商务写作；只根据已确认的档案写，不编造认证、价格、交期。'},
 {k:'reply',name:'需求提取与回复草稿',rec:'gemini',why:'读取客户消息，按固定字段输出，缺失的字段生成追问。'},
 {k:'cmd',name:'一句话指令解析',rec:'openai',why:'短文本结构化解析，小模型即可；调用失败时自动回退到前端规则。'},
 {k:'rule',name:'产品匹配 / 配置校验 / 成本 / 报价计算',lock:true,why:'来自规则与业务系统数据，不使用语言模型，不可改为模型生成。'}
];
const SYS=[['crm','CRM（自建）','客户档案、潜在客户名单'],['erp','易飞 ERP','物料成本、库存、销售订单'],['mes','黑湖小工单','生产工单'],['quote','报价系统','报价单、版本、审批'],['pim','产品库','产品、配置规则、资料'],['mail','邮件服务','收发、排程、退订'],['wa','WhatsApp Cloud API','Webhook 收消息、API 发消息'],['web','官网询盘','询盘表单 Webhook'],['n8n','n8n','流程编排']];
function loadCfg(){
  const d={remember:false,tab:'prov',prov:{},tasks:{},sys:{}};
  try{Object.assign(d,JSON.parse(localStorage.getItem('sl_cfg')||'{}'));}catch(_){}
  for(const k in PROV)d.prov[k]=Object.assign({key:'',base:PROV[k].base,model:PROV[k].models[0]||'',list:[],st:''},d.prov[k]);
  for(const t of AITASK)if(!t.lock)d.tasks[t.k]=Object.assign({mode:'demo',prov:t.rec,model:''},d.tasks[t.k]);
  try{const ks=JSON.parse((d.remember?localStorage:sessionStorage).getItem('sl_keys')||'{}');for(const k in ks)if(d.prov[k])d.prov[k].key=ks[k]||'';}catch(_){}
  d.usage=[];return d;
}
const CFG=loadCfg();
/* 密钥与其余设置分开保存：默认只放在本次会话（sessionStorage），勾选「记住」才写入 localStorage */
function saveCfg(){
  try{const c=JSON.parse(JSON.stringify(CFG)),ks={};for(const k in c.prov){ks[k]=c.prov[k].key;delete c.prov[k].key;c.prov[k].st='';}delete c.usage;
    localStorage.setItem('sl_cfg',JSON.stringify(c));localStorage.removeItem('sl_keys');sessionStorage.removeItem('sl_keys');
    (CFG.remember?localStorage:sessionStorage).setItem('sl_keys',JSON.stringify(ks));}catch(_){}
}
const taskModel=k=>{const t=CFG.tasks[k];return t.model||CFG.prov[t.prov].model;};
const provBase=pk=>(CFG.prov[pk].base||PROV[pk].base||'').replace(/\/+$/,'');
const netErr=e=>/Failed to fetch|NetworkError|Load failed/i.test(e.message||'')?'网络或跨域错误：无法连接到接口地址':String(e.message||e).slice(0,220);
async function jfetch(url,opt){const r=await fetch(url,opt),j=await r.json().catch(()=>({}));
  if(!r.ok){const m=j.error&&(j.error.message||j.error.type||j.error);throw new Error(`HTTP ${r.status}${m?' · '+String(m).slice(0,160):''}`);}return j;}
const provHeaders=pk=>{const key=CFG.prov[pk].key;return pk==='gemini'?{'x-goog-api-key':key}:pk==='claude'?{'x-api-key':key,'anthropic-version':'2023-06-01','anthropic-dangerous-direct-browser-access':'true'}:{authorization:'Bearer '+key};};
/* 真实调用：浏览器直接请求模型接口。正式上线时应改为由服务器（n8n 凭据）代为调用，密钥不放在浏览器 */
async function callLLM(k,system,user){
  const pk=CFG.tasks[k].prov,model=taskModel(k),base=provBase(pk),t0=performance.now(),u={t:S.clock,task:k,prov:pk,model,ok:false,ms:0,tin:0,tout:0,err:''};
  try{
    if(!base)throw new Error('未填写 Base URL');
    const h={'content-type':'application/json',...provHeaders(pk)};let j,text;
    if(pk==='gemini'){j=await jfetch(`${base}/models/${encodeURIComponent(model)}:generateContent`,{method:'POST',headers:h,body:JSON.stringify({systemInstruction:{parts:[{text:system}]},contents:[{role:'user',parts:[{text:user}]}]})});
      text=(((j.candidates||[])[0]||{}).content||{}).parts;text=(text||[]).map(x=>x.text||'').join('');const m=j.usageMetadata||{};u.tin=m.promptTokenCount||0;u.tout=m.candidatesTokenCount||0;}
    else if(pk==='claude'){j=await jfetch(`${base}/messages`,{method:'POST',headers:h,body:JSON.stringify({model,max_tokens:2000,system,messages:[{role:'user',content:user}]})});
      text=(j.content||[]).filter(x=>x.type==='text').map(x=>x.text).join('');const m=j.usage||{};u.tin=m.input_tokens||0;u.tout=m.output_tokens||0;}
    else{j=await jfetch(`${base}/chat/completions`,{method:'POST',headers:h,body:JSON.stringify({model,messages:[{role:'system',content:system},{role:'user',content:user}]})});
      text=(((j.choices||[])[0]||{}).message||{}).content||'';const m=j.usage||{};u.tin=m.prompt_tokens||0;u.tout=m.completion_tokens||0;}
    if(!text)throw new Error('模型返回了空内容');
    u.ok=true;return {text,u};
  }catch(e){u.err=netErr(e);throw new Error(u.err);}
  finally{u.ms=Math.round(performance.now()-t0);CFG.usage.push(u);}
}
async function listModels(pk){
  const base=provBase(pk);if(!base)throw new Error('未填写 Base URL');
  const j=await jfetch(pk==='gemini'?`${base}/models?pageSize=200`:`${base}/models${pk==='claude'?'?limit=100':''}`,{headers:provHeaders(pk)});
  if(pk==='gemini')return (j.models||[]).filter(m=>(m.supportedGenerationMethods||[]).includes('generateContent')).map(m=>String(m.name).replace(/^models\//,''));
  const ids=(j.data||[]).map(m=>m.id);return pk==='openai'?ids.filter(i=>/^(gpt|o\d|chatgpt)/.test(i)).sort().reverse():ids;
}
const pj=t=>{const m=String(t).match(/\{[\s\S]*\}/);if(!m)return null;try{return JSON.parse(m[0]);}catch(_){return null;}};
const BRAND='你是 Soulighting（商业照明工厂，产品：导轨射灯、嵌入式筒灯、磁吸轨道灯）的外贸销售助理。只根据用户给出的资料工作，不得编造公司事实、联系方式、认证、价格、交期。';
const profText=D=>PF.map(([k,l])=>`${l}：${D.prof[k].v||'未知'}（${CERT[D.prof[k].c][1]}）`).join('\n');
/* 各任务的提示词与结果落点。价格、成本、交期永远不交给模型 */
const AI={
 enr:{p:c=>[BRAND,`以下是一条客户线索的已知资料（示例数据）：\n${profText(c.D)}\n线索来源：${c.D.c.src}\n\n请用${S.lang==='en'?'英文':'中文'}输出四段，每段不超过 3 行：1) 客户类型判断；2) 潜在需求；3) 与我们产品的匹配理由；4) 需要负责人核实的问题。每一条都标明「已知」或「推测」，资料里没有的不要补。`],apply(c,t){c.D.aiNote=t;}},
 letter:{p:c=>[BRAND,`客户档案（示例数据）：\n${profText(c.D)}\n计划推荐的产品：${model(c.D.p)} ${c.D.p.product}，可选 ${c.D.p.chip} 芯片与 ${c.D.p.driver} 电源。\n\n请用${c.D.plan.lang}写一封 130 词以内的开发信，第一行是 Subject。语气专业、简洁，结尾询问是否需要产品摘要与 Data Sheet，署名 Soulighting Sales。不要出现价格、交期、认证名称。`],apply(c,t){c.D.letter=t;c.D.letterAI=true;}},
 reply:{p:c=>{const D=c.D;return [BRAND,`客户 ${D.c.name} 发来的消息（示例数据）：\n"""${D.thread.filter(m=>m.dir==='in').map(m=>m.text+(m.att?'\n[附件] '+m.att:'')).join('\n---\n')}"""\n\n请只输出一个 JSON 对象，不要其它文字：\n{"extracted":{"product":"","scene":"","install":"","power":"","cct":"","beam":"","chip":"","driver":"","accessory":"","qty":"","currency":"","target_price":"","destination":""},"missing":[],"reply":""}\n规则：客户没有提供的字段填 null，不要猜测；missing 列出为了准确报价还必须向客户确认的关键项；reply 用客户所用的语言写一封简短回复，missing 不为空时逐条追问，不要给出价格和交期。`];},
  apply(c,t){const j=pj(t);if(!j||typeof j.reply!=='string'||!j.reply.trim())throw new Error('模型没有按约定返回 JSON');c.D.replyAI=j.reply.trim();c.D.aiX=j;}},
 cmd:{p:c=>['你是报价指令解析器。只输出一个 JSON 对象，不要其它文字。',`把下面的报价指令解析为 JSON，字段与取值范围：\ncustomer：客户名称（字符串）\nproduct：${Object.keys(PRODUCTS).join(' | ')}\npower：功率，数字（W）\nchip：${Object.keys(CHIPS).join(' | ')}\ndriver：${Object.keys(DRIVERS).join(' | ')}\nacc：${Object.keys(ACCS).join(' | ')}\nqty：数量，数字\ncurrency：${Object.keys(FX).join(' | ')}\n指令里没有或不在取值范围内的字段填 null，不要猜测。\n\n指令："""${c.D.cmd}"""`],
  apply(c,t){const j=pj(t);if(!j)throw new Error('模型没有按约定返回 JSON');const p=c.D.p,en={product:PRODUCTS,chip:CHIPS,driver:DRIVERS,acc:ACCS,currency:FX};
    for(const k of Object.keys(p)){const v=j[k];if(v==null||v==='')continue;if(en[k]){if(en[k][v]!==undefined)p[k]=v;}else if(k==='qty'||k==='power'){if(+v>0)p[k]=+v;}else p[k]=String(v).slice(0,60);}
    c.D.parsedBy='model';syncDock();}}
};
function startAI(c,k){
  const n=c.n,tok=n.tok,pn=PROV[CFG.tasks[k].prov].name,[sy,us]=AI[k].p(c),live=()=>n.tok===tok&&n.status==='running';
  n.pending=true;L(c,'info',`真实调用：${pn} · ${taskModel(k)}（发送的是示例数据）`);
  callLLM(k,sy,us).then(r=>{if(!live())return;AI[k].apply(c,r.text);n.pending=false;L(c,'info',`模型已返回：${r.u.ms} ms · 输入 ${r.u.tin} / 输出 ${r.u.tout} tokens`);})
  .catch(e=>{if(!live())return;n.pending=false;
    if(k==='cmd'){L(c,'info',`${pn} 调用失败（${e.message}）：已回退到前端规则解析`);return;}
    n.status='failed';n.label='';n.aiErr=true;n.err=`${pn} 调用失败：${e.message}`;L(c,'fail','失败：'+n.err);if(c.sc===cur()&&c.f===F())S.sel=c.id;});
}
const aiLine=c=>{const k=c.d.ai&&T(c.d.ai,c);if(!k)return '';const t=CFG.tasks[k];return t.mode==='real'?(CFG.prov[t.prov].key?`${PROV[t.prov].name} · ${taskModel(k)}（真实调用）`:'已设为真实调用，但未配置密钥：使用演示输出'):'演示输出（未调用模型）';};
