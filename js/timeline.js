/* Soulighting AI Workflow Center · js/timeline.js — 客户发现日结 / 周结 / 自定义日期时间线视图 */
'use strict';
(function(){
const SAPI=window.__slApi;if(!SAPI)return;
const {B,api,refreshData}=SAPI;

function cstDay(offset){
  const ms=Date.now()+(offset||0)*86400000;
  return new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'}).format(new Date(ms));
}
function shiftDay(iso,delta){
  const d=new Date((iso||cstDay(0))+'T12:00:00Z');
  d.setUTCDate(d.getUTCDate()+delta);
  return d.toISOString().slice(0,10);
}

const ST={
  open:false,mode:'day',date:cstDay(0),start:cstDay(-6),end:cstDay(0),
  filter:'all',q:'',sort:'desc',data:null,loading:false,err:'',
  userPicked:false,autoNotice:'',busy:{},
};

let modal=null;
function ensureModal(){
  if(modal)return modal;
  modal=document.createElement('div');
  modal.id='tlModal';modal.hidden=true;
  modal.innerHTML='<div id="tlBox" role="dialog" aria-label="客户发现日结与周结时间线"></div>';
  document.body.appendChild(modal);
  modal.addEventListener('click',e=>{if(e.target===modal)close();});
  modal.addEventListener('change',onChange);
  modal.addEventListener('input',onInput);
  modal.addEventListener('click',onClick);
  return modal;
}

function queryPath(){
  if(ST.mode==='yesterday')return '/leads/timeline?mode=yesterday';
  if(ST.mode==='week')return `/leads/timeline?mode=week&end=${encodeURIComponent(cstDay(0))}`;
  if(ST.mode==='single')return `/leads/timeline?mode=day&date=${encodeURIComponent(ST.date)}`;
  if(ST.mode==='range')return `/leads/timeline?mode=range&start=${encodeURIComponent(ST.start)}&end=${encodeURIComponent(ST.end)}`;
  return `/leads/timeline?mode=day&date=${encodeURIComponent(cstDay(0))}`;
}

async function load(silent){
  if(!B.tok){ST.err='请先登录后查看真实客户时间线';render();return;}
  if(!silent){ST.loading=true;ST.err='';render();}
  try{
    let d=await api(queryPath());
    if(!ST.userPicked&&ST.mode==='day'&&d.summary&&d.summary.total===0&&(d.recent_active_days||[]).length){
      ST.mode='week';ST.autoNotice='今日暂未新增客户，已自动展示近 7 天周结（可随时切换今日/自选某天）';
      d=await api(queryPath());
    }
    ST.data=d;ST.err='';
  }catch(e){ST.err=e.message||'加载失败';}
  ST.loading=false;
  render();
}

function open(opts){
  ensureModal();
  ST.open=true;ST.userPicked=false;ST.autoNotice='';
  if(opts&&opts.mode){ST.mode=opts.mode;ST.userPicked=true;}
  modal.hidden=false;
  load(false);
}
function close(){if(modal)modal.hidden=true;ST.open=false;}

function passFilter(it){
  if(ST.filter==='high85'&&!it.high_score)return false;
  if(ST.filter==='researched'&&it.research_state!=='done')return false;
  if(ST.filter==='unresearched'&&it.research_state==='done')return false;
  if(ST.filter==='in_crm'&&it.crm_state!=='in_crm')return false;
  if(ST.filter==='not_in_crm'&&it.crm_state==='in_crm')return false;
  const kw=ST.q.trim().toLowerCase();
  if(kw){
    const hay=[it.name,it.domain,it.country,it.city,it.summary,it.email].join(' ').toLowerCase();
    if(!hay.includes(kw))return false;
  }
  return true;
}

function resBadge(it,min){
  if(it.research_state==='done')return `<span class="tl-stp ok">② 已背调${it.researched_hm?' '+esc(it.researched_hm):''}</span>`;
  if(it.research_state==='running')return '<span class="tl-stp run">② 正在背调…</span>';
  if(it.research_state==='failed')return `<span class="tl-stp bad">② 背调失败</span>`;
  return `<span class="tl-stp ${it.high_score?'warn':''}">② 未背调${it.high_score?`（≥${min}分待自动触发）`:''}</span>`;
}
function crmBadge(it){
  if(it.crm_state==='in_crm'){
    const gz=it.gz_sync_status==='synced'||it.gz_sync_status==='linked_existing'
      ?` · 广州${it.gz_customer_code?' '+esc(it.gz_customer_code):'已同步'}`
      :it.gz_sync_status==='failed'?' · 广州同步失败':' · 同步广州中';
    return `<span class="tl-stp ok">③ 已入库 CRM${gz}</span>`;
  }
  if(it.crm_state==='dropped')return '<span class="tl-stp">③ 已标记不跟进</span>';
  return '<span class="tl-stp warn">③ 待审阅入库</span>';
}

function renderItem(it,min){
  const nCls=it.crm_state==='in_crm'?'st-crm':it.research_state==='running'?'st-run':it.research_state==='done'?'st-res':it.high_score?'st-hi':'';
  const hiCls=it.high_score?' hi':'';
  const loc=[it.country,it.city].filter(Boolean).join(' · ');
  const outSt=it.out_sent?`<span class="tl-arr">→</span><span class="tl-stp ok">④ 已发 ${it.out_sent} 封</span>`
    :it.out_draft?`<span class="tl-arr">→</span><span class="tl-stp">④ 待审批草稿 ${it.out_draft}</span>`:'';
  const resBtn=it.research_state==='done'
    ?(it.has_pdf?`<button class="sm" data-tl="pdf:${it.id}">📄 背调报告</button>`:'')
    :it.research_state==='running'
      ?'<button class="sm" disabled>背调中…</button>'
      :`<button class="sm pri" data-tl="res:${it.id}"${ST.busy['r'+it.id]?' disabled':''}>🔍 立即背调</button>`;
  const crmBtn=it.crm_state==='pending'?`<button class="sm" data-tl="crm:${it.id}">📥 审阅入库</button>`:'';

  return `<div class="tl-item">
    <div class="tl-tm"><b>${esc(it.found_hm)}</b><small>发现时间</small></div>
    <div class="tl-node ${nCls}"></div>
    <div class="tl-card${hiCls}">
      <div class="tl-c-top">
        <b>${esc(it.name)}</b>
        ${loc?`<span class="tl-ctry">${esc(loc)}</span>`:''}
        ${it.domain?`<a class="tl-dom" href="https://${esc(it.domain)}" target="_blank" rel="noopener">${esc(it.domain)}</a>`:''}
        <span class="tl-sc${hiCls}">${it.score||0} 分${it.grade?' · '+esc(it.grade)+'级':''}${it.high_score?' 🔥':''}</span>
      </div>
      <div class="tl-steps">
        <span class="tl-stp">① 发现 ${esc(it.found_hm)}</span><span class="tl-arr">→</span>
        ${resBadge(it,min)}<span class="tl-arr">→</span>${crmBadge(it)}${outSt}
      </div>
      <div class="tl-c-ft">
        <div class="tl-sum" title="${esc(it.summary)}">${esc(it.summary||'暂无业务摘要，点击背调或画布查看详情')}</div>
        ${resBtn}${crmBtn}
        <button class="sm" data-tl="go:${it.id}:${it.crm_state==='in_crm'?'out':it.research_state==='done'?'crm':'enr'}">画布 ↗</button>
      </div>
    </div>
  </div>`;
}

function render(){
  if(!modal||!ST.open)return;
  const box=$('#tlBox');if(!box)return;
  const d=ST.data,s=(d&&d.summary)||{},ar=(d&&d.auto_research)||{enabled:true,min_score:85};
  const min=ar.min_score||85,rg=(d&&d.range)||{};
  const tot=s.total||0,resP=tot?Math.round((s.researched||0)*100/tot):0,crmP=tot?Math.round((s.in_crm||0)*100/tot):0;
  const hiP=(s.high_score||0)?Math.round((s.high_researched||0)*100/s.high_score):100;
  const ctryTxt=(s.by_country||[]).slice(0,3).map(([k,n])=>`${k} ${n}`).join(' · ')||'暂无地区分布';

  const modes=[['day','今日日结'],['yesterday','昨日日结'],['week','近7天周结'],['single','自选某天'],['range','自选多日']];
  const picker=ST.mode==='single'
    ?`<div class="tl-pick"><button class="tl-step" data-tl="step:-1" title="前一天">◀</button><input type="date" id="tlDate" value="${esc(ST.date)}"><button class="tl-step" data-tl="step:1" title="后一天">▶</button></div>`
    :ST.mode==='range'
      ?`<div class="tl-pick"><input type="date" id="tlStart" value="${esc(ST.start)}"><span class="mut">至</span><input type="date" id="tlEnd" value="${esc(ST.end)}"></div>`:'';

  const recDays=(d&&d.recent_active_days)||[];
  const quickDays=recDays.length?`<div class="tl-days-q"><span class="mut">有客户记录的日期：</span>${recDays.slice(0,5).map(x=>`<button class="sm" data-tl="day:${esc(x.date)}">${esc(x.date)} (${x.count})</button>`).join('')}</div>`:'';

  let body='';
  if(ST.loading&&!d)body='<div class="tl-empty">正在加载客户发现时间线…</div>';
  else if(ST.err)body=`<div class="tl-empty">${esc(ST.err)}</div>`;
  else{
    const days=((d&&d.days)||[]).slice();
    if(ST.sort==='asc')days.reverse();
    const blocks=days.map(day=>{
      let items=(day.items||[]).filter(passFilter);
      if(ST.sort==='asc')items=items.slice().reverse();
      if(!items.length)return '';
      const ds=day.stats||{};
      return `<section class="tl-day">
        <div class="tl-day-hd"><b>${esc(day.date)}</b><span class="wd">${esc(day.weekday)}</span>
          <span class="tl-mini">发现 ${ds.total||0}</span><span class="tl-mini">≥${min}分 ${ds.high_score||0}</span>
          <span class="tl-mini">已背调 ${ds.researched||0}</span><span class="tl-mini">已入库 ${ds.in_crm||0}</span><span class="sp"></span></div>
        <div class="tl-rail">${items.map(it=>renderItem(it,min)).join('')}</div>
      </section>`;
    }).filter(Boolean);
    body=blocks.length?blocks.join(''):`<div class="tl-empty">当前所选时段与筛选条件下暂无客户记录<br>${quickDays}</div>`;
  }

  const pills=[['all',`全部 (${tot})`],['high85',`🔥 ≥${min}分 (${s.high_score||0})`],
    ['researched',`✓ 已背调 (${s.researched||0})`],['unresearched',`⏳ 未背调 (${s.research_pending||0})`],
    ['in_crm',`✓ 已入库 (${s.in_crm||0})`],['not_in_crm',`📥 待入库 (${Math.max(0,tot-(s.in_crm||0)-(s.dropped||0))})`]];

  box.innerHTML=`
    <div class="tl-hd">
      <h2>📅 客户发现日结 / 周结时间线</h2>
      <span class="tl-auto${ar.enabled?'':' off'}">${ar.enabled?`⚡ ≥${min}分自动背调已开启`:`⚠ 自动背调未开启`}</span>
      <span class="mut" style="font-size:12px">${esc(rg.label||'')}</span><span class="sp"></span>
      <button class="ghost" data-tl="close" aria-label="关闭">✕</button>
    </div>
    <div class="tl-ctrl">
      <div class="tl-seg">${modes.map(([k,l])=>`<button class="${ST.mode===k?'on':''}" data-tl="mode:${k}">${l}</button>`).join('')}</div>
      ${picker}
      <div class="tl-acts">
        <button class="sm${(s.high_pending||0)>0?' pri':''}" data-tl="auto85">⚡ 补跑 ≥${min} 分背调${(s.high_pending||0)>0?' ('+s.high_pending+')':''}</button>
        <button class="sm" data-tl="copy">📋 复制汇报</button>
        <button class="sm" data-tl="reload">↻ 刷新</button>
      </div>
    </div>
    <div class="tl-kpis">
      <div class="tl-kpi k-tot"><small>新发现客户</small><strong>${tot}</strong><span>${esc(ctryTxt)}</span></div>
      <div class="tl-kpi k-hi"><small>≥${min} 分高分客户</small><strong>${s.high_score||0}</strong><span>已自动背调 ${s.high_researched||0} · 待跑 ${s.high_pending||0}</span><div class="tl-kbar"><i style="width:${hiP}%"></i></div></div>
      <div class="tl-kpi k-res"><small>深度背调完成</small><strong>${s.researched||0} / ${tot}</strong><span>完成率 ${resP}%${s.researching?' · 进行中 '+s.researching:''}</span><div class="tl-kbar"><i style="width:${resP}%"></i></div></div>
      <div class="tl-kpi k-crm"><small>正式入库 CRM</small><strong>${s.in_crm||0} / ${tot}</strong><span>入库率 ${crmP}% · 广州已同步 ${s.gz_synced||0}</span><div class="tl-kbar"><i style="width:${crmP}%"></i></div></div>
    </div>
    <div class="tl-fbar">
      ${pills.map(([k,l])=>`<button class="tl-pill${ST.filter===k?' on':''}" data-tl="flt:${k}">${l}</button>`).join('')}
      <button class="sm" data-tl="sort">${ST.sort==='desc'?'时间倒序 ↓':'时间正序 ↑'}</button>
      <input class="tl-search" id="tlQ" type="search" name="tl_kw_filter" autocomplete="off" spellcheck="false" readonly onfocus="this.removeAttribute('readonly')" value="${esc(ST.q)}" placeholder="搜索公司、域名、国家、摘要…">
    </div>
    ${ST.autoNotice?`<div class="tl-note"><span>💡 ${esc(ST.autoNotice)}</span>${quickDays}</div>`:''}
    <div class="tl-body">${body}</div>`;
}

function onInput(e){if(e.target.id==='tlQ'){ST.q=e.target.value;render();const el=$('#tlQ');if(el){el.focus();el.setSelectionRange(el.value.length,el.value.length);}}}
function onChange(e){
  if(e.target.id==='tlDate'&&e.target.value){ST.userPicked=true;ST.autoNotice='';ST.date=e.target.value;load();}
  else if(e.target.id==='tlStart'&&e.target.value){ST.userPicked=true;ST.autoNotice='';ST.start=e.target.value;load();}
  else if(e.target.id==='tlEnd'&&e.target.value){ST.userPicked=true;ST.autoNotice='';ST.end=e.target.value;load();}
}
async function copySummary(){
  const d=ST.data;if(!d)return;
  const s=d.summary||{},min=(d.auto_research&&d.auto_research.min_score)||85,lines=[];
  lines.push(`【${(d.range&&d.range.label)||'客户发现汇总'}】`);
  lines.push(`共发现 ${s.total||0} 家 | ≥${min}分 ${s.high_score||0} 家 | 已背调 ${s.researched||0} 家 | 已入库CRM ${s.in_crm||0} 家（广州同步 ${s.gz_synced||0}）`);
  (d.days||[]).forEach(day=>{
    lines.push('');
    lines.push(`${day.date} ${day.weekday}（发现${day.stats.total} / 背调${day.stats.researched} / 入库${day.stats.in_crm}）：`);
    (day.items||[]).forEach(it=>{
      const r=it.research_state==='done'?'已背调':it.research_state==='running'?'背调中':'未背调';
      const c=it.crm_state==='in_crm'?'已入库':it.crm_state==='dropped'?'不跟进':'未入库';
      lines.push(`- ${it.found_hm} ${it.name}（${it.country}·${it.score}分）｜${r}｜${c}`);
    });
  });
  try{await navigator.clipboard.writeText(lines.join('\n'));toast('已复制时间线日结/周结汇报');}
  catch(_){toast('复制失败，请检查剪贴板权限');}
}

async function onClick(e){
  const b=e.target.closest('[data-tl]');if(!b)return;
  const v=b.dataset.tl;
  if(v==='close'){close();return;}
  if(v==='reload'){load(false);return;}
  if(v==='copy'){copySummary();return;}
  if(v==='sort'){ST.sort=ST.sort==='desc'?'asc':'desc';render();return;}
  if(v==='auto85'){
    const rg=(ST.data&&ST.data.range)||{};
    try{const r=await api('/leads/timeline/auto-research',{method:'POST',json:{start:rg.start||'',end:rg.end||'',limit:20}});
      toast(r.queued?`已自动启动 ${r.queued} 家 ≥${r.min_score} 分客户深度背调`:`该时段内所有 ≥${r.min_score} 分客户均已完成或正在背调`);
      await Promise.all([load(true),refreshData()]);
    }catch(err){toast(err.message);}
    return;
  }
  if(v.startsWith('mode:')){ST.mode=v.slice(5);ST.userPicked=true;ST.autoNotice='';load();return;}
  if(v.startsWith('step:')){ST.mode='single';ST.userPicked=true;ST.autoNotice='';ST.date=shiftDay(ST.date,+v.slice(5));load();return;}
  if(v.startsWith('day:')){ST.mode='single';ST.userPicked=true;ST.autoNotice='';ST.date=v.slice(4);load();return;}
  if(v.startsWith('flt:')){ST.filter=v.slice(4);render();return;}
  if(v.startsWith('res:')){
    const id=+v.slice(4);ST.busy['r'+id]=true;render();
    try{await api(`/leads/${id}/research`,{method:'POST'});toast('已启动深度背调');await Promise.all([load(true),refreshData()]);}
    catch(err){toast(err.message);}finally{delete ST.busy['r'+id];}
    return;
  }
  if(v.startsWith('pdf:')){if(A.discOpenPdf)A.discOpenPdf(+v.slice(4));return;}
  if(v.startsWith('crm:')){close();if(A.discReview)A.discReview(+v.slice(4));return;}
  if(v.startsWith('go:')){
    const [,id,node]=v.split(':');close();
    const sc=S.scenes.lead;if(S.scene!=='lead'){S.scene='lead';build();}
    const i=sc.flows.findIndex(f=>f.realLead&&f.realLead.id===+id);if(i>=0)sc.fi=i;
    S.sel=node||'enr';
  }
}

document.addEventListener('keydown',e=>{if(e.key==='Escape'&&ST.open)close();});
window.TL={open,close,reload:()=>load(false)};
Object.assign(A,{tlOpen:opts=>open(opts),tlClose:close});
})();
