/* Soulighting AI Workflow Center · js/search-studio.js — 客户搜索管理中心：流水线/批量重复/结果过滤/新建任务 */
'use strict';
(function(){
const SAPI=window.__slApi,UI=window.__dsUI;if(!SAPI||!UI)return;
const {B,api,refreshData}=SAPI;
const {ST_ZH,ST_CLS,dayCST,dayOf,fmtDT,renderPlanCard,renderRunCard,renderCoList,renderCreateForm,renderTargetForm,parseTargetLines,formatExtractedLines}=UI;

const ST={
  open:false,tab:'pipeline',shellTab:'',range:'today',stFlt:'all',country:'',q:'',
  resFlt:'all',coQ:'',selRunId:null,lastRightId:null,targetResults:[],targetDraft:null,targetImg:null,
  checkedPlans:new Set(),checkedRuns:new Set(),plans:[],runs:[],runDet:{},meta:null,busy:false,poll:null,
};
let modal=null;

function ensureModal(){
  if(modal)return modal;
  modal=document.createElement('div');modal.id='dsModal';modal.hidden=true;
  modal.innerHTML='<div id="dsBox" role="dialog" aria-label="客户搜索管理中心"></div>';
  document.body.appendChild(modal);
  modal.addEventListener('click',e=>{if(e.target===modal)close();else onClick(e);});
  modal.addEventListener('change',onChange);
  modal.addEventListener('input',onInput);
  modal.addEventListener('dragover',e=>{const z=e.target.closest&&e.target.closest('[data-ds-drop]');if(z){e.preventDefault();z.classList.add('over');}});
  modal.addEventListener('dragleave',e=>{const z=e.target.closest&&e.target.closest('[data-ds-drop]');if(z&&!z.contains(e.relatedTarget))z.classList.remove('over');});
  modal.addEventListener('drop',e=>{const z=e.target.closest&&e.target.closest('[data-ds-drop]');if(!z)return;e.preventDefault();z.classList.remove('over');const f=e.dataTransfer&&e.dataTransfer.files&&e.dataTransfer.files[0];if(f)uploadTargetImage(f);});
  return modal;
}

async function loadAll(silent){
  if(!B.tok)return;
  try{
    const [plans,runs,meta]=await Promise.all([
      api('/discovery/campaigns'),api('/discovery/runs'),
      ST.meta?Promise.resolve(ST.meta):api('/discovery/meta').catch(()=>null),
    ]);
    ST.plans=plans||[];ST.runs=runs||[];if(meta)ST.meta=meta;
    if(!ST.selRunId&&ST.runs.length)ST.selRunId=ST.runs[0].run_id||ST.runs[0].id;
    if(ST.selRunId)await loadRun(ST.selRunId,true);
  }catch(e){if(!silent)toast(e.message);}
  render();syncPoll();
}
async function loadRun(rid,noRender){
  if(!rid)return;
  try{ST.runDet[rid]=await api('/discovery/runs/'+rid);}catch(_){}
  if(!noRender)renderBody();
}
function syncPoll(){
  const live=ST.open&&ST.runs.some(r=>r.status==='queued'||r.status==='running');
  if(live&&!ST.poll)ST.poll=setInterval(()=>{if(ST.open&&B.tok)loadAll(true);},3000);
  else if(!live&&ST.poll){clearInterval(ST.poll);ST.poll=null;}
}

function open(tab){
  ensureModal();ST.open=true;
  if(tab)ST.tab=tab;
  modal.hidden=false;render();
  if(B.tok)loadAll(false);else toast('请先登录工作台');
}
function close(){if(modal)modal.hidden=true;ST.open=false;syncPoll();}

function splitPipeline(){
  const today=dayCST(0),weekAgo=dayCST(-6);
  const ranPlanToday=new Set(ST.runs.filter(r=>r.plan_id&&dayOf(r.started&&r.started.utc)===today).map(r=>r.plan_id));
  const enabledPlans=ST.plans.filter(p=>p.enabled&&!p.archived);
  const pendingPlans=enabledPlans.filter(p=>!ranPlanToday.has(p.id));
  const rangeRuns=ST.runs.filter(r=>{
    const d=dayOf(r.started&&r.started.utc);
    if(ST.range==='today')return d===today;
    if(ST.range==='7d')return d>=weekAgo;
    return true;
  });
  return {enabledPlans,pendingPlans,rangeRuns,ranPlanToday};
}

function matchCommon(country,kw,name){
  if(ST.country&&country!==ST.country)return false;
  const q=ST.q.trim().toLowerCase();
  return !q||[country,kw,name].join(' ').toLowerCase().includes(q);
}

function renderRight(){
  const rightEl=$('#dsRight');if(!rightEl)return;
  const rid=ST.selRunId,d=rid?ST.runDet[rid]:null;
  if(!rid){ST.lastRightId=null;rightEl.innerHTML='<div class="ds-empty">点击左侧任意任务，查看详细漏斗、抓取与过滤的客户列表</div>';return;}
  if(!d){ST.lastRightId=null;rightEl.innerHTML=`<div class="ds-empty">正在加载运行 #${rid} 详情…</div>`;return;}
  const headerHTML=`<h3><span>运行 #${rid} · ${esc(d.plan_name||`${d.country} 搜索`)}</span>${tag(ST_CLS[d.status]||'u',ST_ZH[d.status]||d.status)}<span class="sp"></span>
    <button class="sm pri" data-ds="repeatRun:${rid}"${ST.busy?' disabled':''}>↻ 重复执行</button>
    ${d.status==='failed'||d.status==='partial'?`<button class="sm" data-ds="retryRun:${rid}">⚡ 重试失败</button>`:''}</h3>
    <div class="mut" style="font-size:11.5px">${esc(d.country)}${d.city?' · '+esc(d.city):''} · ${esc(d.keywords||'')} · ${d.started?esc(fmtDT(d.started.utc)):''}${d.duration_s!=null?' · 耗时 '+Math.round(d.duration_s)+'s':''}</div>`;
  if(ST.lastRightId!==rid||!$('#dsCoQ')){
    ST.lastRightId=rid;
    rightEl.innerHTML=`<div class="ds-rhd" id="dsRhd"><div id="dsRtop">${headerHTML}</div><div class="ds-rstat" id="dsRStat"></div><div class="ds-flt rv-flt" id="dsRFlt"></div>
      <input id="dsCoQ" class="ds-coq" type="search" name="ds_co_filter" autocomplete="off" spellcheck="false" readonly onfocus="this.removeAttribute('readonly')" value="${esc(ST.coQ)}" placeholder="过滤本轮客户名 / 域名 / 核验或过滤原因…"></div>
      <div class="ds-rbody" id="dsRBody"></div>`;
  }else{
    const rt=$('#dsRtop');if(rt)rt.innerHTML=headerHTML;
  }
  renderCoList(d,ST);
}

function render(forceShell){
  if(!modal||!ST.open)return;
  const box=$('#dsBox');if(!box)return;
  if(ST.shellTab!==ST.tab||forceShell){
    ST.shellTab=ST.tab;ST.lastRightId=null;
    const isForm=ST.tab==='create'||ST.tab==='target';
    const tabs=[['pipeline','流水线视图'],['all','全部计划与记录'],['target','🎯 指定公司查'],['create','＋ 新建搜索任务']];
    const countries=[...new Set([...ST.plans.map(p=>p.country),...ST.runs.map(r=>r.country)].filter(Boolean))].sort();
    const rngBtns=[['today','今日'],['7d','近 7 天'],['all','全部时段']],stBtns=[['all','全部状态'],['pending','未执行'],['running','运行中'],['done','已完成'],['failed','失败/部分']];
    box.innerHTML=`
      <div class="ds-hd"><h2>🔍 客户搜索管理中心</h2>
        <div class="ds-tabs">${tabs.map(([k,l])=>`<button class="${ST.tab===k?'on':''}" data-ds="tab:${k}">${l}</button>`).join('')}</div>
        <span class="ds-live" id="dsLiveBadge" hidden></span><span id="dsGzBadge" class="mut" style="font-size:11.5px" hidden></span><span class="sp"></span>
        <button class="sm pri" id="dsRunPendingBtn" data-ds="runAllPending">▶ 执行今日未跑</button><button class="sm" id="dsRerunAllBtn" data-ds="rerunAllPlans">↻ 全部重新执行</button>
        <button class="sm" data-ds="openAdv">⚙ 高级渠道</button><button class="sm" data-ds="refresh">↻ 刷新</button><button class="ghost" data-ds="close" aria-label="关闭">✕</button>
      </div>
      ${isForm?'':`<div class="ds-fbar"><div class="ds-seg">${rngBtns.map(([k,l])=>`<button data-ds="rng:${k}">${l}</button>`).join('')}</div><div class="ds-seg">${stBtns.map(([k,l])=>`<button data-ds="st:${k}">${l}</button>`).join('')}</div><select id="dsCtry"><option value="">全部国家</option>${countries.map(c=>`<option value="${esc(c)}">${esc(c)}</option>`).join('')}</select><input id="dsQ" type="search" name="ds_kw_filter" autocomplete="off" spellcheck="false" readonly onfocus="this.removeAttribute('readonly')" value="${esc(ST.q)}" placeholder="过滤计划名、关键词、国家…"><span class="sp"></span><button class="sm" data-ds="selPending">全选未执行</button><button class="sm" data-ds="selVisible">全选当前</button><button class="sm" data-ds="resetFlt">重置筛选</button></div>`}
      <div class="ds-kpis" id="dsKpis"${isForm?' hidden':''}></div>
      ${ST.tab==='create'?renderCreateForm(ST):ST.tab==='target'?renderTargetForm(ST):`<div class="ds-main"><div class="ds-left" id="dsLeft"></div><div class="ds-right" id="dsRight"></div></div>`}
      <div class="ds-foot" id="dsFoot"${isForm?' hidden':''}></div>`;
  }
  renderBody();
}

function renderBody(){
  const kpiEl=$('#dsKpis'),leftEl=$('#dsLeft'),ftEl=$('#dsFoot');if(!ftEl)return;
  const {enabledPlans,pendingPlans,rangeRuns,ranPlanToday}=splitPipeline();
  const runN=ST.runs.filter(r=>r.status==='queued'||r.status==='running').length;
  const lb=$('#dsLiveBadge');if(lb){lb.hidden=!runN;if(runN)lb.textContent=`● ${runN} 个搜索运行中`;}
  const gzIdx=ST.meta&&ST.meta.gz_crm_index,gzB=$('#dsGzBadge');
  if(gzB){if(gzIdx&&gzIdx.total>0){gzB.hidden=false;gzB.textContent=`🔗 广州CRM已打通 · ${gzIdx.total} 家自动去重`;}else gzB.hidden=true;}
  const rpBtn=$('#dsRunPendingBtn');if(rpBtn){rpBtn.textContent=`▶ 执行今日未跑 (${pendingPlans.length})`;rpBtn.disabled=ST.busy||!pendingPlans.length;}
  const raBtn=$('#dsRerunAllBtn');if(raBtn){raBtn.textContent=`↻ 全部重新执行 (${enabledPlans.length})`;raBtn.disabled=ST.busy||!enabledPlans.length;}

  const isForm=ST.tab==='create'||ST.tab==='target';
  if(!isForm){
    modal.querySelectorAll('[data-ds^="rng:"]').forEach(b=>b.classList.toggle('on',b.dataset.ds.slice(4)===ST.range));
    modal.querySelectorAll('[data-ds^="st:"]').forEach(b=>b.classList.toggle('on',b.dataset.ds.slice(3)===ST.stFlt));
    const cSel=$('#dsCtry');if(cSel&&cSel.value!==ST.country)cSel.value=ST.country;
    const qIn=$('#dsQ');if(qIn&&document.activeElement!==qIn&&qIn.value!==ST.q)qIn.value=ST.q;
  }

  const filtRuns=rangeRuns.filter(r=>{
    if(!matchCommon(r.country,r.keywords,r.plan_name))return false;
    if(ST.stFlt==='pending')return false;
    if(ST.stFlt==='running')return r.status==='running'||r.status==='queued';
    if(ST.stFlt==='done')return r.status==='done';
    if(ST.stFlt==='failed')return r.status==='failed'||r.status==='partial'||r.status==='interrupted';
    return true;
  });
  const filtPending=(ST.stFlt==='all'||ST.stFlt==='pending')?pendingPlans.filter(p=>matchCommon(p.country,p.keywords,p.name)):[];
  const runningRuns=filtRuns.filter(r=>r.status==='running'||r.status==='queued'),doneRuns=filtRuns.filter(r=>r.status!=='running'&&r.status!=='queued');
  const hiddenCnt=(pendingPlans.length-filtPending.length)+(rangeRuns.length-filtRuns.length);

  if(kpiEl&&!isForm){
    const hits=rangeRuns.reduce((s,r)=>s+(r.hits||0),0),cands=rangeRuns.reduce((s,r)=>s+(r.candidates||0),0),news=rangeRuns.reduce((s,r)=>s+(r.new||0),0);
    kpiEl.innerHTML=`<div class="ds-kpi k-wait"><small>今日未执行计划</small><strong>${pendingPlans.length}</strong><span>总启用计划 ${enabledPlans.length} 个</span></div>
      <div class="ds-kpi k-run"><small>执行中 / 时段已执行</small><strong>${runningRuns.length} / ${doneRuns.length}</strong><span>当前范围运行 ${rangeRuns.length} 次</span></div>
      <div class="ds-kpi k-ver"><small>抓取命中 → 核验官网</small><strong>${hits} → ${cands}</strong><span>去重保留 ${rangeRuns.reduce((s,r)=>s+(r.existing||0),0)} 家</span></div>
      <div class="ds-kpi k-new"><small>新增待审客户</small><strong>${news}</strong><span>含自动 ≥85 分背调联动</span></div>`;
  }
  if(leftEl){
    const prevTop=leftEl.scrollTop;
    const warn=hiddenCnt>0&&(ST.country||ST.q||ST.stFlt!=='all')?`<div class="ds-warn"><span>当前筛选条件隐藏了 <b>${hiddenCnt}</b> 个任务</span><button class="sm pri" data-ds="resetFlt">重置筛选显示全部</button></div>`:'';
    if(ST.tab==='pipeline'){
      leftEl.innerHTML=warn+`
        <section class="ds-stage"><div class="ds-sthd s-wait"><i></i><span>阶段 1 · 今日尚未执行计划（${filtPending.length}）</span><span class="sp"></span>${filtPending.length?'<button class="sm" data-ds="selPending">全选</button>':''}</div>
          ${filtPending.length?filtPending.map(p=>renderPlanCard(p,true,ST)).join(''):'<div class="note">当前条件下的启用计划今日已全部运行，或点顶部「↻ 全部重新执行」重跑</div>'}</section>
        ${runningRuns.length?`<section class="ds-stage"><div class="ds-sthd s-run"><i></i><span>阶段 2 · 正在搜索执行中（${runningRuns.length}）</span></div>${runningRuns.map(r=>renderRunCard(r,ST)).join('')}</section>`:''}
        <section class="ds-stage"><div class="ds-sthd s-done"><i></i><span>阶段 3 · 已执行任务与结果（${doneRuns.length}）</span></div>
          ${doneRuns.length?doneRuns.map(r=>renderRunCard(r,ST)).join(''):`<div class="note">今日暂未完成任务${ST.range==='today'&&ST.runs.length?` · <button class="sm" data-ds="rng:7d">查看近 7 天（${ST.runs.length} 次）</button>`:''}</div>`}</section>`;
    }else if(ST.tab==='all'){
      const pList=ST.plans.filter(p=>matchCommon(p.country,p.keywords,p.name));
      leftEl.innerHTML=warn+`
        <section class="ds-stage"><div class="ds-sthd s-wait"><i></i><span>全部定时搜索计划（${pList.length}）</span></div>${pList.map(p=>renderPlanCard(p,p.enabled&&!ranPlanToday.has(p.id),ST)).join('')||'<div class="note">暂无计划</div>'}</section>
        <section class="ds-stage"><div class="ds-sthd s-done"><i></i><span>全部历史运行记录（${filtRuns.length}）</span></div>${filtRuns.map(r=>renderRunCard(r,ST)).join('')||'<div class="note">暂无运行记录</div>'}</section>`;
    }
    leftEl.scrollTop=prevTop;
  }
  renderRight();
  const pN=ST.checkedPlans.size,rN=ST.checkedRuns.size,tot=pN+rN;
  const chips=[...[...ST.checkedPlans].map(id=>{const p=ST.plans.find(x=>x.id===id);return `<span class="ds-chip">计划: ${esc((p&&p.name)||'#'+id)}</span>`;}),
    ...[...ST.checkedRuns].map(id=>`<span class="ds-chip">重跑运行 #${id}</span>`)].slice(0,6).join('')+(tot>6?`<span class="ds-chip">+${tot-6} 项</span>`:'');
  ftEl.innerHTML=`<span>已选批量任务：<b>${tot}</b> 项（计划 ${pN} · 重复运行 ${rN}）</span>
    <div class="ds-chips">${chips||'<span class="mut">勾选多个任务批量执行，或直接点顶部「▶ 执行今日未跑 / ↻ 全部重新执行」</span>'}</div>
    ${tot?'<button class="sm" data-ds="selClear">清空勾选</button>':''}
    <button class="pri" data-ds="batchRun"${!tot||ST.busy?' disabled':''}>🚀 批量执行所选（${tot} 项）</button>`;
}

function onInput(e){
  if(e.target.hasAttribute('readonly')||document.activeElement!==e.target)return;
  if(e.target.id==='dsQ'){ST.q=e.target.value;renderBody();}
  else if(e.target.id==='dsCoQ'){ST.coQ=e.target.value;const d=ST.runDet[ST.selRunId];if(d)renderCoList(d,ST);}
}
async function savePlanQuota(el){
  const [kind,rawId]=el.dataset.dsquota.split(':'),id=+rawId;
  const wrap=el.closest('.ds-quota'),minEl=wrap&&wrap.querySelector(`[data-dsquota="min:${id}"]`),maxEl=wrap&&wrap.querySelector(`[data-dsquota="max:${id}"]`);
  let min=Math.max(0,Math.min(30,+(minEl?minEl.value:5)||0)),max=Math.max(1,Math.min(30,+(maxEl?maxEl.value:8)||8));
  if(kind==='min'&&min>max)max=min;else if(kind==='max'&&min>max)min=max;
  try{
    const updated=await api(`/discovery/campaigns/${id}`,{method:'PATCH',json:{min_new:min,target_new:max}});
    const idx=ST.plans.findIndex(x=>x.id===id);if(idx>=0&&updated)ST.plans[idx]=updated;
    toast(`已更新计划目标：最少 ${min} ~ 最多 ${max} 家`);renderBody();
  }catch(err){toast(err.message);}
}
function onChange(e){
  if(e.target.id==='dsCtry'){ST.country=e.target.value;renderBody();return;}
  if(e.target.id==='ds-mk'&&e.target.value){const [c,ct]=e.target.value.split('|');$('#ds-ctry').value=c;$('#ds-city').value=ct;return;}
  if(e.target.id==='ds-tmk'&&e.target.value){const [c,ct]=e.target.value.split('|');$('#ds-tctry').value=c;$('#ds-tcity').value=ct;return;}
  if(e.target.id==='ds-timg'){const f=e.target.files&&e.target.files[0];if(f)uploadTargetImage(f);e.target.value='';return;}
  if(e.target.dataset.dsquota){savePlanQuota(e.target);return;}
  const v=e.target.dataset.dschk;if(!v)return;
  const [kind,rawId]=v.split(':'),id=+rawId,set=kind==='p'?ST.checkedPlans:ST.checkedRuns;
  if(e.target.checked)set.add(id);else set.delete(id);
  renderBody();
}

async function createTask(saveDaily){
  const ctry=($('#ds-ctry').value||'').trim(),city=($('#ds-city').value||'').trim(),kw=($('#ds-kw').value||'').trim();
  const types=[...modal.querySelectorAll('.ds-ct:checked')].map(x=>x.value),chs=[...modal.querySelectorAll('.ds-ch:checked')].map(x=>x.value);
  let min=Math.max(0,Math.min(30,+($('#ds-min')&&$('#ds-min').value||5)));
  const max=Math.max(1,Math.min(30,+($('#ds-max')&&$('#ds-max').value||8))),rnd=Math.max(1,Math.min(5,+($('#ds-rnd')&&$('#ds-rnd').value||3)));
  if(min>max)min=max;
  if(!ctry||!kw)return toast('请填写目标国家和搜索词');
  if(!chs.length)return toast('请至少选择一个搜索渠道');
  const channels={web:{enabled:chs.includes('web'),sources:['company_site']},linkedin:{enabled:chs.includes('linkedin'),modes:['web_search']},instagram:{enabled:chs.includes('instagram')},youtube:{enabled:chs.includes('youtube')}};
  const cfg={market:{country:ctry,city,timezone:'Asia/Shanghai'},customer_types:types.length?types:['distributor','contractor'],product_terms:kw,channels,min_new:min,target_new:max,max_rounds:rnd};
  ST.busy=true;renderBody();
  try{
    let runId=null;
    if(saveDaily){
      const nm=($('#ds-name').value||'').trim()||`${ctry} ${city||kw.slice(0,12)} 搜客计划`,hr=Math.max(0,Math.min(23,+$('#ds-hr').value||9));
      const p=await api('/discovery/campaigns',{method:'POST',json:{name:nm,config:cfg,rule:{freq:'daily',hour:hr,minute:0,timezone:'Asia/Shanghai'},enabled:true}});
      const r=await api('/discovery/run',{method:'POST',json:{plan_id:p.id}});runId=r.run_id;toast(`已创建计划「${nm}」并启动运行 #${runId}`);
    }else{const r=await api('/discovery/run',{method:'POST',json:{config:cfg}});runId=r.run_id;toast(`已新建并启动搜索运行 #${runId}`);}
    ST.tab='pipeline';ST.selRunId=runId;await loadAll(false);refreshData();
  }catch(err){toast(err.message);}finally{ST.busy=false;render(true);}
}

function saveTargetDraft(){
  if(!$('#ds-tname'))return ST.targetDraft||{};
  ST.targetDraft={ctry:($('#ds-tctry').value||'').trim(),city:($('#ds-tcity').value||'').trim(),nameText:$('#ds-tname').value||'',site:($('#ds-tsite').value||'').trim(),autoRes:!!($('#ds-tauto')&&$('#ds-tauto').checked),forceEx:!!($('#ds-tforce')&&$('#ds-tforce').checked)};
  return ST.targetDraft;
}
async function uploadTargetImage(file){
  if(!file||!file.type.startsWith('image/'))return toast('请上传 PNG / JPG / WebP / GIF 图片');
  if(file.size>10*1024*1024)return toast('图片大小不能超过 10MB');
  if(ST.targetImg&&ST.targetImg.preview)URL.revokeObjectURL(ST.targetImg.preview);
  const d=saveTargetDraft(),preview=URL.createObjectURL(file);
  ST.targetImg={busy:true,preview,name:file.name,items:[],summary:{}};render(true);
  try{
    const fd=new FormData();fd.append('file',file,file.name||'list.png');fd.append('country',d.ctry||'');
    const r=await api('/discovery/target-search/extract-image',{method:'POST',body:fd}),items=r.items||[];
    ST.targetImg={busy:false,preview,name:file.name,items,summary:r.summary||{},provider:r.provider,model:r.model};
    if(!items.length){toast('未从图片中识别到公司名称，请更换清晰图片');return render(true);}
    ST.targetDraft=Object.assign({},ST.targetDraft||{},{nameText:formatExtractedLines(items)});
    toast(`已识别 ${items.length} 家公司（待建档 ${(r.summary&&r.summary.new)||0} 家），已填入下方名单`);
  }catch(err){ST.targetImg={busy:false,preview,name:file.name,error:err.message};toast(err.message);}
  render(true);
}
async function runTargetSearch(){
  const d=saveTargetDraft(),items=parseTargetLines(d.nameText,d.ctry,d.city,d.site);
  if(!items.length)return toast('请填写至少一家公司名称（或先上传名单图片）');
  ST.busy=true;render(true);
  try{
    const r=await api('/discovery/target-search',{method:'POST',json:{items,auto_research:d.autoRes,allow_existing_research:d.forceEx}});
    ST.targetResults=r.results||[];const c=r.counts||{};
    toast(`精准查找完成：新建 ${c.created||0} 家 · 广州CRM已有 ${c.gz_existing||0} 家 · 库内已有 ${c.lead_existing||0} 家`);
    refreshData();
  }catch(err){toast(err.message);}finally{ST.busy=false;render(true);}
}

async function onClick(e){
  if(e.target.matches('[data-dschk],[data-dsquota]')){e.stopPropagation();return;}
  const b=e.target.closest('[data-ds]');if(!b)return;
  const v=b.dataset.ds;
  if(v==='close')return close();
  if(v==='refresh'){await loadAll(false);return toast('已刷新搜索管理中心');}
  if(v==='openAdv'){close();if(A.agOpen)A.agOpen('channels');return;}
  if(v==='createNow'||v==='createPlan')return createTask(v==='createPlan');
  if(v==='runTarget')return runTargetSearch();
  if(v==='clearImg'){saveTargetDraft();if(ST.targetImg&&ST.targetImg.preview)URL.revokeObjectURL(ST.targetImg.preview);ST.targetImg=null;render(true);return;}
  if(v==='keepNewOnly'){const img=ST.targetImg||{};const nw=(img.items||[]).filter(x=>x.pre_status==='new');saveTargetDraft();ST.targetDraft.nameText=formatExtractedLines(nw);toast(`已仅保留 ${nw.length} 家未建档新客户到下方名单`);render(true);return;}
  if(v==='toggleHideEx'){if(typeof setHideExisting==='function')setHideExisting(!getHideExisting());if(ST.tab==='target'){saveTargetDraft();render(true);}else{const d=ST.runDet[ST.selRunId];if(d)renderCoList(d,ST);}return;}
  if(v==='resetFlt'){ST.country='';ST.q='';ST.stFlt='all';const q=$('#dsQ');if(q)q.value='';renderBody();return;}
  if(v.startsWith('tab:')){ST.tab=v.slice(4);render(true);return;}
  if(v.startsWith('rng:')){ST.range=v.slice(4);renderBody();return;}
  if(v.startsWith('st:')){ST.stFlt=v.slice(3);renderBody();return;}
  if(v.startsWith('resFlt:')){ST.resFlt=v.slice(7);const d=ST.runDet[ST.selRunId];if(d)renderCoList(d,ST);return;}
  if(v.startsWith('selRun:')){ST.selRunId=+v.slice(7);renderRight();loadRun(ST.selRunId);return;}
  if(v==='selPending'){splitPipeline().pendingPlans.filter(p=>matchCommon(p.country,p.keywords,p.name)).forEach(p=>ST.checkedPlans.add(p.id));renderBody();return;}
  if(v==='selVisible'){const {pendingPlans,rangeRuns}=splitPipeline();pendingPlans.filter(p=>matchCommon(p.country,p.keywords,p.name)).forEach(p=>ST.checkedPlans.add(p.id));rangeRuns.filter(r=>matchCommon(r.country,r.keywords,r.plan_name)).forEach(r=>ST.checkedRuns.add(r.run_id||r.id));renderBody();return;}
  if(v==='selClear'){ST.checkedPlans.clear();ST.checkedRuns.clear();renderBody();return;}
  if(v.startsWith('openRv:')){close();if(A.rvOpen)A.rvOpen(+v.slice(7));return;}
  if(v.startsWith('openCv:')){const id=+v.slice(7);close();if(A.discViewResearch)A.discViewResearch(id);return;}
  if(v.startsWith('togCh:')){const [,pid,chKey]=v.split(':'),p=ST.plans.find(x=>x.id===+pid);if(!p)return;
    const curCh=(p.config&&p.config.channels)||{},isOn=k=>!!((curCh[k]&&curCh[k].enabled)||(Array.isArray(p.channels)&&p.channels.includes(k)));
    const next=!isOn(chKey);if(!next&&['web','linkedin','instagram','youtube'].filter(isOn).length<=1)return toast('至少保留一个搜索渠道');}

  ST.busy=true;renderBody();
  try{
    if(v==='runAllPending'){const ids=splitPipeline().pendingPlans.map(p=>p.id);if(ids.length){const r=await api('/discovery/runs/batch',{method:'POST',json:{plan_ids:ids}});if(r.run_ids[0])ST.selRunId=r.run_ids[0];toast(`已启动今日未跑的 ${r.started} 个搜索计划`);}}
    else if(v==='rerunAllPlans'){const ids=splitPipeline().enabledPlans.map(p=>p.id);if(ids.length){const r=await api('/discovery/runs/batch',{method:'POST',json:{plan_ids:ids}});if(r.run_ids[0])ST.selRunId=r.run_ids[0];toast(`已重新启动全部 ${r.started} 个启用计划`);}}
    else if(v.startsWith('runPlan:')){const r=await api('/discovery/run',{method:'POST',json:{plan_id:+v.slice(8)}});ST.selRunId=r.run_id;toast(`已启动运行 #${r.run_id}`);}
    else if(v.startsWith('repeatRun:')){const r=await api('/discovery/runs/batch',{method:'POST',json:{run_ids:[+v.slice(10)]}});if(r.run_ids[0])ST.selRunId=r.run_ids[0];toast(`已重复启动运行 #${r.run_ids[0]||''}`);}
    else if(v==='batchRun'){const r=await api('/discovery/runs/batch',{method:'POST',json:{plan_ids:[...ST.checkedPlans],run_ids:[...ST.checkedRuns]}});
      ST.checkedPlans.clear();ST.checkedRuns.clear();if(r.run_ids[0])ST.selRunId=r.run_ids[0];toast(`已批量启动 ${r.started} 个搜索任务`);}
    else if(v.startsWith('retryRun:')){await api(`/discovery/runs/${+v.slice(9)}/retry`,{method:'POST'});toast('已重试失败渠道');}
    else if(v.startsWith('togglePlan:')){const [,id,en]=v.split(':');await api(`/discovery/campaigns/${id}`,{method:'PATCH',json:{enabled:en==='1'}});toast(en==='1'?'已启用定时计划':'已暂停计划');}
    else if(v.startsWith('togCh:')){const [,pid,chKey]=v.split(':'),p=ST.plans.find(x=>x.id===+pid),curCh=(p.config&&p.config.channels)||{};
      const next=!((curCh[chKey]&&curCh[chKey].enabled)||(Array.isArray(p.channels)&&p.channels.includes(chKey)));
      const patchCh={[chKey]:chKey==='web'?{enabled:next,sources:(curCh.web&&curCh.web.sources)||['company_site']}:chKey==='linkedin'?{enabled:next,modes:(curCh.linkedin&&curCh.linkedin.modes)||['web_search']}:{enabled:next}};
      await api(`/discovery/campaigns/${pid}`,{method:'PATCH',json:{channels:patchCh}});
      toast(`${({web:'网页',linkedin:'LinkedIn',instagram:'Instagram',youtube:'YouTube'})[chKey]||chKey} 已${next?'开启':'关闭'}`);}
    await loadAll(true);refreshData();
  }catch(err){toast(err.message);}finally{ST.busy=false;renderBody();}
}

document.addEventListener('keydown',e=>{if(e.key==='Escape'&&ST.open&&!S.modal)close();});
document.addEventListener('paste',e=>{if(!ST.open||ST.tab!=='target')return;const item=[...((e.clipboardData&&e.clipboardData.items)||[])].find(x=>x.type&&x.type.startsWith('image/'));if(item){const f=item.getAsFile();if(f){e.preventDefault();uploadTargetImage(f);}}});
window.DS={open,close,reload:()=>loadAll(false)};
Object.assign(A,{dsOpen:tab=>open(tab),dsClose:close});
})();
