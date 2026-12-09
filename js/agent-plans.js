/* Soulighting AI Workflow Center · js/agent-plans.js — 视图 1：搜索计划与市场预设（新建、复制、编辑、暂停、恢复、立即搜索、临时改词搜索，开始前展示配置摘要） */
'use strict';
(function(){
const SAPI=window.__slApi,AG=window.AG;if(!SAPI||!AG)return;
const {api}=SAPI;
const TZS=['Asia/Ho_Chi_Minh','Asia/Bangkok','Asia/Singapore','Asia/Kuala_Lumpur','Asia/Jakarta','Asia/Manila','Africa/Cairo','Africa/Casablanca','Africa/Tunis','Asia/Riyadh','Asia/Shanghai','Asia/Dubai','Europe/Berlin','Europe/London','America/New_York','Australia/Sydney','UTC'];
const clone=o=>JSON.parse(JSON.stringify(o));
const get=(o,p)=>p.split('.').reduce((a,k)=>a==null?a:a[k],o);
const put=(o,p,v)=>{const ks=p.split('.'),last=ks.pop();ks.reduce((a,k)=>a[k]=a[k]||{},o)[last]=v;};
const chk=(path,val,label)=>{const arr=get(AG.draft,path)||[];return `<label class="ck"><input type="checkbox" data-agarr="${path}" value="${val}"${arr.includes(val)||arr.includes(+val)?' checked':''}> ${label}</label>`;};
const inp=(path,label,ph,cls,type)=>`<label class="${cls||''}">${label}<input data-agf="${path}"${type?` type="${type}"`:''} value="${esc(get(AG.draft,path)??'')}" placeholder="${esc(ph||'')}"></label>`;
const sel=(path,label,opts,cls)=>`<label class="${cls||''}">${label}<select data-agf="${path}">${opts.map(([v,t])=>`<option value="${esc(v)}"${String(get(AG.draft,path))===String(v)?' selected':''}>${esc(t)}</option>`).join('')}</select></label>`;
const flag=(path,label)=>`<label class="ck"><input type="checkbox" data-agb="${path}"${get(AG.draft,path)?' checked':''}> ${label}</label>`;
const chanState=k=>{const c=AG.data.channels.find(x=>x.key===k);return c?AG.st(c.state):'';};

function newDraft(kind,src){
  const m=(AG.data.meta||{}).markets||[];const base=src?clone(src.config):{market:{country:m[0]?.country||'Vietnam',city:m[0]?.city||'',timezone:m[0]?.timezone||'Asia/Ho_Chi_Minh'},search_lang:'en',
    customer_types:['distributor','contractor','showroom'],product_terms:'commercial lighting, track spotlight',local_synonyms:'',exclude_terms:'residential',
    channels:{web:{enabled:true,sources:['company_site']},linkedin:{enabled:false,modes:['web_search']},instagram:{enabled:false},youtube:{enabled:false}},min_new:5,target_new:8,max_rounds:2,per_channel_limit:2,sample:''};
  delete base.summary;delete base.legacy_migrated;
  const rule=src&&src.rule&&src.rule.kind?clone(src.rule):{kind:'weekly',days:[0],time:'09:30',timezone:base.market.timezone};
  if(!rule.days)rule.days=[0];if(!rule.time)rule.time='09:30';
  AG.draft={kind,id:kind==='edit'&&src?src.id:null,presetId:kind==='preset-edit'&&src?src.id:null,name:src?(kind==='copy'?src.name+'（副本）':src.name):'',enabled:src?!!src.enabled||kind==='copy':true,cfg:base,rule};
  AG.draftVer++;AG.preview=null;AG.confirm=null;AG.tab='plans';schedulePreview();AG.render();requestAnimationFrame(()=>{const b=document.querySelector('#agent .ag-body');if(b)b.scrollTop=0;});
}
let pvT=null;
function schedulePreview(){clearTimeout(pvT);pvT=setTimeout(async()=>{const d=AG.draft;if(!d)return;
  try{AG.preview=await api('/discovery/preview',{method:'POST',json:{config:d.cfg,rule:d.kind.startsWith('preset')||d.kind==='adhoc'?null:d.rule}});}catch(e){AG.preview={error:e.message};}AG.render();},450);}

function editor(){
  const d=AG.draft,meta=AG.data.meta||{},isPlan=!d.kind.startsWith('preset')&&d.kind!=='adhoc',ch=d.cfg.channels;
  const title={new:'新建搜索计划',edit:'编辑计划',copy:'复制计划',preset:'新建市场预设','preset-edit':'编辑市场预设',adhoc:'临时搜索（不保存为计划）'}[d.kind];
  const days=(meta.weekdays||[]).map((w,i)=>chk('rule.days',i,w)).join('');
  return `<div class="ag-card ag-edit" data-ver="${AG.draftVer}"><div class="ag-h"><b>${title}</b><span class="sp"></span><button class="ghost" data-act="agCancel">取消</button></div>
    <div class="fgrid">${d.kind==='adhoc'?'':inp('name',isPlan?'计划名称':'预设名称','例如：越南·胡志明市·商业照明经销商','full')}
    <div class="full ag-sub">目标市场 <small class="mut">（搜哪个国家；公司实际所在地由官网核验另行记录）</small></div>
    ${inp('cfg.market.country','国家','Vietnam')}${inp('cfg.market.city','城市（留空 = 全国）','Ho Chi Minh City')}
    ${sel('cfg.market.timezone','时区（IANA）',TZS.map(t=>[t,t]).concat(TZS.includes(d.cfg.market.timezone)?[]:[[d.cfg.market.timezone,d.cfg.market.timezone]]))}
    ${sel('cfg.search_lang','搜索语言',Object.entries(meta.langs||{en:'English'}))}
    <div class="full">目标客户类型：${Object.entries(meta.customer_types||{}).map(([k,v])=>chk('cfg.customer_types',k,v)).join('')}</div>
    ${inp('cfg.product_terms','产品词（逗号分隔）','commercial lighting, track spotlight','full')}
    ${inp('cfg.local_synonyms','本地语言同义词','đèn ray, đèn chiếu sáng thương mại')}${inp('cfg.exclude_terms','排除词','residential, solar')}
    <div class="full ag-sub">渠道 <small class="mut">（详细状态见「渠道」页）</small></div>
    <div class="full ag-chan">${flag('cfg.channels.web.enabled','网页与企业官网')} ${chanState('web:gemini_google_search')}
      ${ch.web.enabled?`<div class="ag-ind">来源：${Object.entries(meta.web_sources||{}).map(([k,v])=>chk('cfg.channels.web.sources',k,v)).join('')}<small class="mut">展会、协会、名录目前通过同一网页检索限定来源词实现</small></div>`:''}</div>
    <div class="full ag-chan">${flag('cfg.channels.linkedin.enabled','LinkedIn')} ${chanState('linkedin:web_search')} <small class="mut">网页检索 · LinkedIn 企业页（不登录 LinkedIn）；已知链接请用「渠道 → 导入」</small></div>
    <div class="full ag-chan">${flag('cfg.channels.instagram.enabled','Instagram')} ${chanState('instagram:web_search')} <small class="mut">网页检索 · 公开商业展厅/照明设计师主页（免 Meta 审核）</small></div>
    <div class="full ag-chan">${flag('cfg.channels.youtube.enabled','YouTube')} ${chanState('youtube:data_api')} <small class="mut">YouTube Data API 搜公开视频/频道</small></div>
    ${inp('cfg.min_new','最少新增保底（家）','5','','number')}${inp('cfg.target_new','每次新增上限（家）','8','','number')}
    ${inp('cfg.max_rounds','自动补搜上限（轮）','3','','number')}${inp('cfg.per_channel_limit','每渠道查询上限（条）','2','','number')}
    ${Object.keys(meta.samples||{}).length?sel('cfg.sample','本地测试样例（只在开发环境出现）',[['','不使用（真实搜索）']].concat(Object.entries(meta.samples)),'full'):''}
    ${isPlan?`<div class="full ag-sub">执行时间 <small class="mut">（按计划时区的当地时间；实际事件以 UTC 保存）</small></div>
      ${sel('rule.kind','方式',[['weekly','每周指定星期'],['daily','每天'],['once','一次性']])}
      ${d.rule.kind==='once'?inp('rule.run_at_local','当地日期时间','2026-12-08T09:30','','datetime-local'):inp('rule.time','当地时分','09:30','','time')}
      ${sel('rule.timezone','计划时区',TZS.map(t=>[t,t]).concat(TZS.includes(d.rule.timezone)?[]:[[d.rule.timezone,d.rule.timezone]]))}
      ${d.rule.kind==='weekly'?`<div class="full">星期：${days}</div>`:''}
      <div class="full">${flag('enabled','保存后启用定时执行')}</div>
      <div class="full note">夏令时：当地不存在的时刻顺延到第一个有效分钟；重复的时刻只执行第一次。错过执行：6 小时内补跑一次，超过则记录「错过执行」并等下一次。</div>`:''}
    </div>
    <div class="frow">${isPlan?btn('保存计划','agSave',null,1):d.kind==='adhoc'?'':btn('保存预设','agSavePreset',null,1)}
      ${btn(d.kind==='adhoc'?'预览并开始搜索':'用此配置临时搜索一次（不保存）','agAdhoc',null,d.kind==='adhoc')}${isPlan?btn('另存为市场预设','agAsPreset'):''}</div></div>`;
}
function previewBox(){
  const p=AG.preview;if(!AG.draft)return '';if(!p)return '<div class="ag-card note">正在生成配置摘要…</div>';
  if(p.error)return `<div class="ag-card warnbox">${esc(p.error)}</div>`;
  return `<div class="ag-card"><div class="ag-h"><b>配置摘要</b></div><ul class="ag-sum">${p.summary.map(s=>`<li>${esc(s)}</li>`).join('')}</ul>
    ${p.next_run?`<div class="ag-next">${esc(p.rule_text)} → 下次执行：${AG.when(p.next_run)}</div>`:''}</div>`;
}
function confirmBox(){
  const c=AG.confirm;if(!c)return '';
  return `<div class="ag-card ag-confirm"><div class="ag-h"><b>开始前确认</b><span class="sp"></span><button class="ghost" data-act="agConfirmX">取消</button></div>
    <div class="note">${esc(c.title)}；开始后本次配置会被冻结，之后修改计划不影响这次运行。</div><ul class="ag-sum">${c.summary.map(s=>`<li>${esc(s)}</li>`).join('')}</ul>
    <div class="frow">${btn('开始搜索','agGo',null,1)}</div></div>`;
}
function planCard(p){
  const on=AG.planId===p.id;
  return `<div class="ag-pl${on?' on':''}"><button class="ag-plh" data-act="agPlan" data-v="${p.id}"><b data-notr>${esc(p.name)}</b>${AG.st(p.enabled?'ok':'not_connected').replace(/成功|未接入/,p.enabled?'启用中':'已暂停')}
    <small>${esc(p.rule_text)}${p.rule.timezone?` · ${esc(p.rule.timezone)}`:''}</small><small>下次：${p.next_run?`${esc(p.next_run.local)} ${p.rule.timezone==='UTC'?'UTC':'当地'} · 北京 ${esc(p.next_run.bjt)}`:'—'}</small></button>
    ${on?`<div class="ag-plb"><ul class="ag-sum">${p.summary.map(s=>`<li>${esc(s)}</li>`).join('')}</ul>${p.legacy_migrated?'<div class="note">由旧计划迁移：保留原来的 UTC 整点执行，可在编辑中改为当地时间。</div>':''}
      <div class="frow">${btn('立即搜索','agRunPlan',p.id,1)}${btn('编辑','agEdit',p.id)}${btn('复制','agCopy',p.id)}${btn(p.enabled?'暂停':'恢复','agToggle',p.id)}${btn('查看时间线','agPlanTl',p.id)}</div>
      <details class="fold"><summary>临时修改关键词再搜一次（不改动计划）</summary><div class="fgrid">
        <label class="full">产品词<input id="ag-ov-terms" value="${esc(p.config.product_terms||'')}"></label><label>本地同义词<input id="ag-ov-local" value="${esc(p.config.local_synonyms||'')}"></label>
        <label>排除词<input id="ag-ov-excl" value="${esc(p.config.exclude_terms||'')}"></label></div><div class="frow">${btn('预览并搜索','agRunOverride',p.id)}</div></details></div>`:''}</div>`;
}
AG.views=AG.views||{};
AG.views.plans=()=>{
  const d=AG.data;
  const list=`<div class="ag-card"><div class="ag-h"><b>搜索计划</b><small class="mut">${d.plans.length} 个</small><span class="sp"></span>${btn('＋ 新建计划','agNew',null,1)}${btn('临时搜索','agAdhocNew')}</div>
    ${d.plans.length?d.plans.map(planCard).join(''):'<div class="note">还没有计划</div>'}</div>`;
  const presets=`<div class="ag-card"><div class="ag-h"><b>市场预设</b><small class="mut">保存常用市场，从预设发起一次临时搜索</small><span class="sp"></span>${btn('＋ 新增市场','agPresetNew')}</div>
    <div class="cl">${d.presets.map(p=>`<div class="ci"><b data-notr>${esc(p.name)}</b><small>${esc(p.config.market.country)} ${esc(p.config.market.city||'全国')} · ${esc(p.config.market.timezone)}</small>
      <span class="ops">${btn('用它搜一次','agRunPreset',p.id)}${btn('新建计划','agPresetPlan',p.id)}${btn('编辑','agPresetEdit',p.id)}</span></div>`).join('')}</div></div>`;
  /* 编辑框只在结构变化（draftVer）时重新生成；后台刷新、实时事件都不会重写它，正在输入的内容和光标不受影响 */
  if(AG.draft&&(!AG._ed||AG._ed.ver!==AG.draftVer||AG._ed.d!==AG.draft))AG._ed={ver:AG.draftVer,d:AG.draft,html:editor()};
  const right=AG.draft?[['ed-'+AG.draftVer,AG._ed.html],['pv',previewBox()]]:[];
  return [['cf',confirmBox()],...right,['list',list],['presets',presets]];
};

/* —— 输入：只改草稿，不重画编辑框（光标不跳）；勾选渠道、切换方式这类结构变化才重画 —— */
document.addEventListener('input',e=>{const t=e.target,d=AG.draft;if(!d||!t.closest('#agent'))return;
  if(t.dataset.agf){let v=t.value;if(t.type==='number')v=+v;put(d,t.dataset.agf,v);if(t.dataset.agf==='cfg.market.timezone'&&d.rule)d.rule.timezone=v;
    if(t.dataset.agf==='rule.kind'){AG.draftVer++;AG.render();}schedulePreview();}});
document.addEventListener('change',e=>{const t=e.target,d=AG.draft;if(!d||!t.closest('#agent'))return;
  if(t.dataset.agarr){const p=t.dataset.agarr,isNum=p==='rule.days',v=isNum?+t.value:t.value,arr=(get(d,p)||[]).filter(x=>x!==v);if(t.checked)arr.push(v);put(d,p,arr.sort());schedulePreview();}
  if(t.dataset.agb){put(d,t.dataset.agb,t.checked);if(t.dataset.agb.startsWith('cfg.channels')){AG.draftVer++;AG.render();}schedulePreview();}
  if(t.dataset.agf&&t.tagName==='SELECT'){put(d,t.dataset.agf,t.value);if(['rule.kind','cfg.market.timezone'].includes(t.dataset.agf)){if(t.dataset.agf==='cfg.market.timezone'&&d.rule)d.rule.timezone=t.value;AG.draftVer++;AG.render();}schedulePreview();}});

const plan=id=>AG.data.plans.find(p=>p.id===+id);
async function ask(title,body){try{const p=await api('/discovery/preview',{method:'POST',json:body});AG.confirm={title,body,summary:p.summary,token:'c'+Date.now()+Math.random().toString(36).slice(2,7)};AG.render();
  const el=document.querySelector('#agent .ag-body');if(el)el.scrollTop=0;}catch(e){toast('配置有误：'+e.message);}}
async function call(fn,ok){try{const r=await fn();await AG.load(['plans']);if(ok)toast(typeof ok==='function'?ok(r):ok);return r;}catch(e){toast('没有成功：'+e.message);}}
Object.assign(A,{
  agNew(){newDraft('new');},agAdhocNew(){newDraft('adhoc');},agPresetNew(){newDraft('preset');},
  agEdit(id){newDraft('edit',plan(id));},agCopy(id){call(()=>api(`/discovery/campaigns/${id}/copy`,{method:'POST'}),r=>{AG.planId=r.id;return '已复制为新计划（默认暂停），可编辑后启用';});},
  agPresetEdit(id){const p=AG.data.presets.find(x=>x.id===+id);newDraft('preset-edit',{...p,rule:null});},
  agPresetPlan(id){const p=AG.data.presets.find(x=>x.id===+id);newDraft('new',{config:p.config,name:p.name,enabled:true,rule:null});},
  agCancel(){AG.draft=null;AG.preview=null;AG.render();},
  agPlan(id){AG.planId=AG.planId===+id?null:+id;AG.render();},
  agPlanFocus(){requestAnimationFrame(()=>{const el=document.querySelector('#agent .ag-pl.on');if(el)el.scrollIntoView({block:'center'});});},
  agPlanTl(id){AG.filters.plan=String(id);A.agTab('timeline');},
  agToggle(id){const p=plan(id);call(()=>api(`/discovery/campaigns/${id}`,{method:'PATCH',json:{enabled:!p.enabled}}),p.enabled?'计划已暂停':'计划已恢复');},
  async agSave(){const d=AG.draft;const body={name:d.name,config:d.cfg,rule:d.rule,enabled:!!d.enabled};
    const r=await call(()=>api(d.id?`/discovery/campaigns/${d.id}`:'/discovery/campaigns',{method:d.id?'PUT':'POST',json:body}),r=>`计划已保存${r.next_run?'，下次执行：当地 '+r.next_run.local+'（北京 '+r.next_run.bjt+'）':''}`);
    if(r){AG.draft=null;AG.planId=r.id;AG.render();A.agPlanFocus();}},
  async agSavePreset(){const d=AG.draft;const r=await call(()=>api(d.presetId?`/discovery/presets/${d.presetId}`:'/discovery/presets',{method:d.presetId?'PUT':'POST',json:{name:d.name||'未命名市场',config:d.cfg}}),'市场预设已保存');if(r){AG.draft=null;AG.render();}},
  async agAsPreset(){const d=AG.draft;await call(()=>api('/discovery/presets',{method:'POST',json:{name:d.name||d.cfg.market.country,config:d.cfg}}),'已另存为市场预设');},
  agAdhoc(){const d=AG.draft;ask('临时搜索（不保存为计划）',{config:d.cfg});},
  agRunPlan(id){ask(`按计划「${plan(id).name}」立即搜索`,{plan_id:+id});},
  agRunOverride(id){const ov={product_terms:$('#ag-ov-terms').value,local_synonyms:$('#ag-ov-local').value,exclude_terms:$('#ag-ov-excl').value};
    ask(`按计划「${plan(id).name}」临时改词搜索（原计划不变）`,{plan_id:+id,overrides:ov});},
  agRunPreset(id){const p=AG.data.presets.find(x=>x.id===+id);ask(`从市场预设「${p.name}」发起一次临时搜索`,{preset_id:+id});},
  agConfirmX(){AG.confirm=null;AG.render();},
  async agGo(){const c=AG.confirm;if(!c||AG.busy.go)return;AG.busy.go=1;
    try{const body={...c.body,client_token:c.token};if(body.config===undefined)delete body.config;const r=await api('/discovery/run',{method:'POST',json:body});
      AG.confirm=null;AG.draft=null;toast(r.duplicate?'这次搜索已经开始过，打开原来的运行':'已开始搜索，正在打开本次运行');AG.openAt('run',r.run_id);}
    catch(e){toast('没有成功：'+e.message);}finally{AG.busy.go=0;}}
});
})();
