/* Soulighting AI Workflow Center · js/search-studio.js — 客户搜索管理中心：流水线/批量重复/结果过滤/新建任务 */
'use strict';
(function(){
const SAPI=window.__slApi;if(!SAPI)return;
const {B,api,refreshData}=SAPI;

const ST_ZH={queued:'排队中',running:'运行中',done:'已完成',partial:'部分完成',failed:'失败',missed:'错过',interrupted:'中断'};
const ST_CLS={queued:'i',running:'m',done:'f',partial:'i',failed:'x',missed:'u',interrupted:'i'};
const OUT_ZH={new:'新增待审',existing:'已有重复',pending_review:'待确认',pending:'核验中',unverified:'未核验',skipped:'上限跳过',irrelevant:'已过滤'};
const OUT_CLS={new:'f',existing:'m',pending_review:'i',pending:'m',unverified:'u',skipped:'u',irrelevant:'u'};
const TRIG_ZH={manual:'手动',schedule:'定时',retry:'重试',import:'导入',legacy:'历史'};
const FILT_OUT=new Set(['unverified','skipped','irrelevant']);

const dayCST=(off=0)=>new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'}).format(new Date(Date.now()+off*86400000));
const dayOf=iso=>{if(!iso)return '';try{return new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'}).format(new Date(iso));}catch(_){return '';}};
const hmOf=iso=>{if(!iso)return '';try{return new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',hour:'2-digit',minute:'2-digit'}).format(new Date(iso));}catch(_){return '';}};
const fmtDT=iso=>iso?`${dayOf(iso).slice(5)} ${hmOf(iso)}`:'—';

const ST={
  open:false,tab:'pipeline',shellTab:'',range:'today',stFlt:'all',country:'',q:'',
  resFlt:'all',coQ:'',selRunId:null,lastRightId:null,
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

function renderPlanCard(p,pendingToday){
  const pk=ST.checkedPlans.has(p.id),nxt=p.next_run?`${p.next_run.bjt}`:'已暂停';
  return `<div class="ds-card${pk?' picked':''}"><input type="checkbox" class="ds-chk" data-dschk="p:${p.id}"${pk?' checked':''}><div style="min-width:0">
    <div class="ds-ctop"><b>${esc(p.name)}</b><span class="ds-ctry">${esc(p.country)}${p.city?' · '+esc(p.city):''}</span>${pendingToday?tag('i','今日未执行'):tag(p.enabled?'f':'u',p.enabled?'每日自动':'已暂停')}<small class="mut" style="margin-left:auto">下次: ${esc(nxt)}</small></div>
    <div class="ds-kw">${esc(p.keywords)}</div>
    <div class="ds-cbot"><span class="ds-fn">${esc(p.rule_text||'每日计划')} · 上限 ${p.max_results||5}</span>
      <div class="ds-cacts"><button class="sm pri" data-ds="runPlan:${p.id}"${ST.busy?' disabled':''}>▶ 立即执行</button><button class="sm" data-ds="togglePlan:${p.id}:${p.enabled?0:1}">${p.enabled?'暂停':'启用'}</button></div>
    </div></div></div>`;
}

function renderRunCard(r){
  const rid=r.run_id||r.id,pk=ST.checkedRuns.has(rid),on=ST.selRunId===rid,st=ST_CLS[r.status]||'u',stL=ST_ZH[r.status]||r.status,trig=TRIG_ZH[r.trigger]||r.trigger,tm=r.started?fmtDT(r.started.utc):'—';
  return `<div class="ds-card${on?' on':''}${pk?' picked':''}" data-ds="selRun:${rid}"><input type="checkbox" class="ds-chk" data-dschk="r:${rid}"${pk?' checked':''}><div style="min-width:0">
    <div class="ds-ctop"><b>#${rid} ${esc(r.plan_name||`${r.country} 搜索`)}</b><span class="ds-ctry">${esc(r.country)}${r.city?' · '+esc(r.city):''}</span>${tag(st,stL)}<small class="mut" style="margin-left:auto">${esc(trig)} · ${esc(tm)}</small></div>
    <div class="ds-kw">${esc(r.keywords||'')}</div>
    <div class="ds-cbot"><span class="ds-fn">抓 ${r.hits??0} → 验 ${r.candidates??0} → 新增 ${r.new??0} · 重复 ${r.existing??0}</span>
      <div class="ds-cacts"><button class="sm" data-ds="repeatRun:${rid}"${ST.busy?' disabled':''}>↻ 重复执行</button>${r.status==='failed'||r.status==='partial'?`<button class="sm" data-ds="retryRun:${rid}">⚡ 重试</button>`:''}</div>
    </div></div></div>`;
}

function liveStats(d){
  const all=d.companies||[],outOf=c=>c.outcome||c.legacy_status||'pending';
  const cntNew=Math.max(d.new||0,all.filter(c=>outOf(c)==='new').length);
  const cntEx=Math.max(d.existing||0,all.filter(c=>outOf(c)==='existing').length);
  const cntPend=all.filter(c=>{const o=outOf(c);return o==='pending_review'||o==='pending';}).length;
  const cntFilt=all.filter(c=>FILT_OUT.has(outOf(c))).length;
  const cntHits=Math.max(d.hits||0,all.length),cntCand=Math.max(d.candidates||0,all.filter(c=>c.domain).length);
  return {all,outOf,cntNew,cntEx,cntPend,cntFilt,cntHits,cntCand};
}

function renderCoList(d){
  const rb=$('#dsRBody');if(!rb)return;
  const {all,outOf,cntNew,cntEx,cntPend,cntFilt,cntHits,cntCand}=liveStats(d);
  const q=ST.coQ.trim().toLowerCase();
  const cos=all.filter(c=>{
    const o=outOf(c);
    if(ST.resFlt==='filtered'&&!FILT_OUT.has(o))return false;
    else if(ST.resFlt==='pending'&&o!=='pending_review'&&o!=='pending')return false;
    else if(ST.resFlt!=='all'&&ST.resFlt!=='filtered'&&ST.resFlt!=='pending'&&o!==ST.resFlt)return false;
    if(q){
      const hay=[c.name,c.domain,c.outcome,c.legacy_status,...(c.sources||[]).map(s=>`${s.channel} ${s.verify_reason||''} ${s.outcome_reason||''}`)].join(' ').toLowerCase();
      if(!hay.includes(q))return false;
    }
    return true;
  });
  const evs=(d.events||[]).slice(-15).reverse();
  const stEl=$('#dsRStat');if(stEl)stEl.innerHTML=`<div><b>${cntHits}</b><small>渠道命中</small></div><div><b>${cntCand}</b><small>核验官网</small></div><div><b>${cntNew}</b><small>新增线索</small></div><div><b>${cntEx}</b><small>去重已有</small></div>`;
  const fltEl=$('#dsRFlt');if(fltEl){
    const flts=[['all',`全部 (${all.length})`],['new',`新增 (${cntNew})`],['existing',`重复 (${cntEx})`],['pending',`待确认 (${cntPend})`],['filtered',`已过滤/未核验 (${cntFilt})`]];
    fltEl.innerHTML=flts.map(([k,t])=>`<button class="${ST.resFlt===k?'on':''}" data-ds="resFlt:${k}">${t}</button>`).join('');
  }
  const prevTop=rb.scrollTop;
  rb.innerHTML=`
    ${d.legacy_note?`<div class="note">${esc(d.legacy_note)}</div>`:''}
    ${cos.length?cos.map(c=>{
      const o=outOf(c),srcs=(c.sources||[]).map(s=>`${esc(s.channel||'')}: ${esc(s.verify_reason||s.outcome_reason||'')}`).filter(Boolean).slice(0,2).join('；');
      return `<div class="ds-co"><div class="ds-co-top"><b>${esc(c.name||'未命名公司')}</b>${c.domain?`<a href="https://${esc(c.domain)}" target="_blank" rel="noopener">${esc(c.domain)}</a>`:''}${tag(OUT_CLS[o]||'u',OUT_ZH[o]||o)}</div>
        ${srcs?`<div class="ds-co-meta">${srcs}</div>`:''}
        ${c.lead_id?`<div class="ds-co-acts"><button class="sm pri" data-ds="openRv:${c.lead_id}">📥 去审核入库</button><button class="sm" data-ds="openCv:${c.lead_id}">画布详情 ↗</button></div>`:''}
      </div>`;
    }).join(''):'<div class="ds-empty">当前过滤条件下无客户结果（可清空过滤或切换上方标签）</div>'}
    ${evs.length?`<details class="note" style="margin-top:6px"><summary style="cursor:pointer;font-weight:600">执行步骤日志（最近 ${evs.length} 条）</summary>
      <ul style="margin:6px 0 0 16px;padding:0;font-size:11.5px">${evs.map(ev=>`<li><span class="mut">${esc(hmOf(ev.ts&&ev.ts.utc||ev.created_at))}</span> ${esc(ev.message)}</li>`).join('')}</ul>
    </details>`:''}`;
  rb.scrollTop=prevTop;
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
  renderCoList(d);
}

function renderCreateForm(){
  const mkts=(ST.meta&&ST.meta.markets)||[],cts=Object.entries((ST.meta&&ST.meta.customer_types)||{distributor:'商业照明经销商',contractor:'照明工程承包商',project:'项目集成商'});
  const mOpts=mkts.map(m=>`<option value="${esc(m.country)}|${esc(m.city)}|${esc(m.timezone)}">${esc(m.label)} (${esc(m.country)})</option>`).join('');
  return `<div class="ds-form"><div class="ds-fgrid">
    <div class="ds-field"><label>快速市场预设</label><select id="ds-mk"><option value="">自定义市场…</option>${mOpts}</select></div><div class="ds-field"><label>任务 / 计划名称</label><input id="ds-name" placeholder="如：泰国酒店照明工程商专项搜索"></div>
    <div class="ds-field"><label>目标国家（英文）</label><input id="ds-ctry" value="Vietnam" placeholder="Vietnam / Malaysia / Thailand / Germany"></div><div class="ds-field"><label>目标城市（可选）</label><input id="ds-city" value="Ho Chi Minh City" placeholder="Ho Chi Minh City / Bangkok"></div>
    <div class="ds-field full"><label>产品与客群搜索词</label><input id="ds-kw" value="commercial lighting distributor track spotlight downlight"></div>
    <div class="ds-field full"><label>目标客户类型</label><div class="ds-chks">${cts.map(([k,v])=>`<label><input type="checkbox" class="ds-ct" value="${esc(k)}" checked>${esc(v)}</label>`).join('')}</div></div>
    <div class="ds-field"><label>单次目标新增客户数</label><input id="ds-max" type="number" min="1" max="15" value="5"></div><div class="ds-field"><label>每日自动执行时间（北京时间）</label><input id="ds-hr" type="number" min="0" max="23" value="9"></div>
    <div class="ds-field full" style="display:flex;gap:10px;justify-content:flex-end;flex-wrap:wrap"><button class="sm" data-ds="openAdv">⚙ 配置 YouTube / Maps 等高级渠道</button><button data-ds="createNow"${ST.busy?' disabled':''}>⚡ 仅立即执行一次</button><button class="pri" data-ds="createPlan"${ST.busy?' disabled':''}>📅 保存为每日计划并立即执行</button></div>
  </div></div>`;
}

function render(forceShell){
  if(!modal||!ST.open)return;
  const box=$('#dsBox');if(!box)return;
  if(ST.shellTab!==ST.tab||forceShell){
    ST.shellTab=ST.tab;ST.lastRightId=null;
    const tabs=[['pipeline','流水线视图'],['all','全部计划与记录'],['create','＋ 新建搜索任务']];
    const countries=[...new Set([...ST.plans.map(p=>p.country),...ST.runs.map(r=>r.country)].filter(Boolean))].sort();
    const rngBtns=[['today','今日'],['7d','近 7 天'],['all','全部时段']],stBtns=[['all','全部状态'],['pending','未执行'],['running','运行中'],['done','已完成'],['failed','失败/部分']];
    box.innerHTML=`
      <div class="ds-hd"><h2>🔍 客户搜索管理中心</h2>
        <div class="ds-tabs">${tabs.map(([k,l])=>`<button class="${ST.tab===k?'on':''}" data-ds="tab:${k}">${l}</button>`).join('')}</div>
        <span class="ds-live" id="dsLiveBadge" hidden></span><span class="sp"></span>
        <button class="sm pri" id="dsRunPendingBtn" data-ds="runAllPending">▶ 执行今日未跑</button><button class="sm" id="dsRerunAllBtn" data-ds="rerunAllPlans">↻ 全部重新执行</button>
        <button class="sm" data-ds="openAdv">⚙ 高级渠道</button><button class="sm" data-ds="refresh">↻ 刷新</button><button class="ghost" data-ds="close" aria-label="关闭">✕</button>
      </div>
      ${ST.tab==='create'?'':`<div class="ds-fbar"><div class="ds-seg">${rngBtns.map(([k,l])=>`<button data-ds="rng:${k}">${l}</button>`).join('')}</div><div class="ds-seg">${stBtns.map(([k,l])=>`<button data-ds="st:${k}">${l}</button>`).join('')}</div><select id="dsCtry"><option value="">全部国家</option>${countries.map(c=>`<option value="${esc(c)}">${esc(c)}</option>`).join('')}</select><input id="dsQ" type="search" name="ds_kw_filter" autocomplete="off" spellcheck="false" readonly onfocus="this.removeAttribute('readonly')" value="${esc(ST.q)}" placeholder="过滤计划名、关键词、国家…"><span class="sp"></span><button class="sm" data-ds="selPending">全选未执行</button><button class="sm" data-ds="selVisible">全选当前</button><button class="sm" data-ds="resetFlt">重置筛选</button></div>`}
      <div class="ds-kpis" id="dsKpis"${ST.tab==='create'?' hidden':''}></div>
      ${ST.tab==='create'?renderCreateForm():`<div class="ds-main"><div class="ds-left" id="dsLeft"></div><div class="ds-right" id="dsRight"></div></div>`}
      <div class="ds-foot" id="dsFoot"></div>`;
  }
  renderBody();
}

function renderBody(){
  const kpiEl=$('#dsKpis'),leftEl=$('#dsLeft'),ftEl=$('#dsFoot');if(!ftEl)return;
  const {enabledPlans,pendingPlans,rangeRuns,ranPlanToday}=splitPipeline();
  const runN=ST.runs.filter(r=>r.status==='queued'||r.status==='running').length;
  const lb=$('#dsLiveBadge');if(lb){lb.hidden=!runN;if(runN)lb.textContent=`● ${runN} 个搜索运行中`;}
  const rpBtn=$('#dsRunPendingBtn');if(rpBtn){rpBtn.textContent=`▶ 执行今日未跑 (${pendingPlans.length})`;rpBtn.disabled=ST.busy||!pendingPlans.length;}
  const raBtn=$('#dsRerunAllBtn');if(raBtn){raBtn.textContent=`↻ 全部重新执行 (${enabledPlans.length})`;raBtn.disabled=ST.busy||!enabledPlans.length;}

  if(ST.tab!=='create'){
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

  if(kpiEl&&ST.tab!=='create'){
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
          ${filtPending.length?filtPending.map(p=>renderPlanCard(p,true)).join(''):'<div class="note">当前条件下的启用计划今日已全部运行，或点顶部「↻ 全部重新执行」重跑</div>'}</section>
        ${runningRuns.length?`<section class="ds-stage"><div class="ds-sthd s-run"><i></i><span>阶段 2 · 正在搜索执行中（${runningRuns.length}）</span></div>${runningRuns.map(renderRunCard).join('')}</section>`:''}
        <section class="ds-stage"><div class="ds-sthd s-done"><i></i><span>阶段 3 · 已执行任务与结果（${doneRuns.length}）</span></div>
          ${doneRuns.length?doneRuns.map(renderRunCard).join(''):`<div class="note">今日暂未完成任务${ST.range==='today'&&ST.runs.length?` · <button class="sm" data-ds="rng:7d">查看近 7 天（${ST.runs.length} 次）</button>`:''}</div>`}</section>`;
    }else if(ST.tab==='all'){
      const pList=ST.plans.filter(p=>matchCommon(p.country,p.keywords,p.name));
      leftEl.innerHTML=warn+`
        <section class="ds-stage"><div class="ds-sthd s-wait"><i></i><span>全部定时搜索计划（${pList.length}）</span></div>${pList.map(p=>renderPlanCard(p,p.enabled&&!ranPlanToday.has(p.id))).join('')||'<div class="note">暂无计划</div>'}</section>
        <section class="ds-stage"><div class="ds-sthd s-done"><i></i><span>全部历史运行记录（${filtRuns.length}）</span></div>${filtRuns.map(renderRunCard).join('')||'<div class="note">暂无运行记录</div>'}</section>`;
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
  else if(e.target.id==='dsCoQ'){ST.coQ=e.target.value;const d=ST.runDet[ST.selRunId];if(d)renderCoList(d);}
}
function onChange(e){
  if(e.target.id==='dsCtry'){ST.country=e.target.value;renderBody();return;}
  if(e.target.id==='ds-mk'&&e.target.value){const [c,ct]=e.target.value.split('|');$('#ds-ctry').value=c;$('#ds-city').value=ct;return;}
  const v=e.target.dataset.dschk;if(!v)return;
  const [kind,rawId]=v.split(':'),id=+rawId,set=kind==='p'?ST.checkedPlans:ST.checkedRuns;
  if(e.target.checked)set.add(id);else set.delete(id);
  renderBody();
}

async function createTask(saveDaily){
  const ctry=($('#ds-ctry').value||'').trim(),city=($('#ds-city').value||'').trim(),kw=($('#ds-kw').value||'').trim();
  const types=[...modal.querySelectorAll('.ds-ct:checked')].map(x=>x.value),max=Math.max(1,Math.min(15,+$('#ds-max').value||5));
  if(!ctry||!kw)return toast('请填写目标国家和搜索词');
  const cfg={market:{country:ctry,city,timezone:'Asia/Shanghai'},customer_types:types.length?types:['distributor','contractor'],product_terms:kw,channels:{web:{enabled:true}},target_new:max};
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

async function onClick(e){
  if(e.target.matches('[data-dschk]')){e.stopPropagation();return;}
  const b=e.target.closest('[data-ds]');if(!b)return;
  const v=b.dataset.ds;
  if(v==='close')return close();
  if(v==='refresh'){await loadAll(false);return toast('已刷新搜索管理中心');}
  if(v==='openAdv'){close();if(A.agOpen)A.agOpen('channels');return;}
  if(v==='createNow'||v==='createPlan')return createTask(v==='createPlan');
  if(v==='resetFlt'){ST.country='';ST.q='';ST.stFlt='all';const q=$('#dsQ');if(q)q.value='';renderBody();return;}
  if(v.startsWith('tab:')){ST.tab=v.slice(4);render(true);return;}
  if(v.startsWith('rng:')){ST.range=v.slice(4);renderBody();return;}
  if(v.startsWith('st:')){ST.stFlt=v.slice(3);renderBody();return;}
  if(v.startsWith('resFlt:')){ST.resFlt=v.slice(7);const d=ST.runDet[ST.selRunId];if(d)renderCoList(d);return;}
  if(v.startsWith('selRun:')){ST.selRunId=+v.slice(7);renderRight();loadRun(ST.selRunId);return;}
  if(v==='selPending'){splitPipeline().pendingPlans.filter(p=>matchCommon(p.country,p.keywords,p.name)).forEach(p=>ST.checkedPlans.add(p.id));renderBody();return;}
  if(v==='selVisible'){const {pendingPlans,rangeRuns}=splitPipeline();pendingPlans.filter(p=>matchCommon(p.country,p.keywords,p.name)).forEach(p=>ST.checkedPlans.add(p.id));rangeRuns.filter(r=>matchCommon(r.country,r.keywords,r.plan_name)).forEach(r=>ST.checkedRuns.add(r.run_id||r.id));renderBody();return;}
  if(v==='selClear'){ST.checkedPlans.clear();ST.checkedRuns.clear();renderBody();return;}
  if(v.startsWith('openRv:')){close();if(A.rvOpen)A.rvOpen(+v.slice(7));return;}
  if(v.startsWith('openCv:')){const id=+v.slice(7);close();if(A.discViewResearch)A.discViewResearch(id);return;}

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
    await loadAll(true);refreshData();
  }catch(err){toast(err.message);}finally{ST.busy=false;renderBody();}
}

document.addEventListener('keydown',e=>{if(e.key==='Escape'&&ST.open&&!S.modal)close();});
window.DS={open,close,reload:()=>loadAll(false)};
Object.assign(A,{dsOpen:tab=>open(tab),dsClose:close});
})();
