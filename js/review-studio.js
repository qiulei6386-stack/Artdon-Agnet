/* Soulighting AI Workflow Center · js/review-studio.js — 独立审核入库工作台：逐家看图详审 + 批量导入 CRM */
'use strict';
(function(){
const SAPI=window.__slApi;if(!SAPI)return;
const {B,api,refreshData}=SAPI;

const ST={open:false,tab:'pending',flt:'all',q:'',activeId:null,checked:new Set(),busy:false,bulkLvl:'',bulkNote:''};
let modal=null,imgTimer=null;

const leadScore=l=>{
  const rj=l.research_json||{},pj=l.profile_json||{};
  const s=+(rj.fit_score||(pj.fit_score&&pj.fit_score.v)||0);
  if(s>0)return s;
  const g=(rj.fit_grade||(pj.fit_grade&&pj.fit_grade.v)||'').trim();
  return g==='A'?88:g==='B'?72:0;
};
const isGzDup=l=>!l.in_crm&&l.gz_sync_status==='linked_existing'&&!!l.gz_customer_code;
const meOwner=()=>(B.me&&(B.me.display_name||B.me.sub))||'当前账号';
const verTs=l=>String(l.researched_at||'').replace(/\D/g,'').slice(0,14);

function photoSrc(l,file){
  const k=`${l.id}/${file}?${verTs(l)}`,c=B.img[k];
  if(c&&c!=='…'&&c!=='x')return {url:c,key:k};
  if(!c&&B.tok){
    B.img[k]='…';
    fetch(`${SAPI.API}/leads/${l.id}/research/image/${file}?v=${verTs(l)}`,{headers:{Authorization:'Bearer '+B.tok}})
      .then(r=>r.ok?r.blob():Promise.reject())
      .then(b=>{B.img[k]=URL.createObjectURL(b);})
      .catch(()=>{B.img[k]='x';})
      .finally(()=>{clearTimeout(imgTimer);imgTimer=setTimeout(()=>{if(ST.open)renderBody();},140);});
  }
  return {url:'',key:k};
}

function updateHeaderBtn(){
  const b=document.getElementById('bReview');if(!b)return;
  const pend=(B.leads||[]).filter(l=>!l.in_crm&&l.status!=='dropped').length;
  b.textContent=pend?`📥 审核入库 ${pend}`:'📥 审核入库';
}

function filteredLeads(){
  const kw=ST.q.trim().toLowerCase(),hideEx=getHideExisting();
  return (B.leads||[]).filter(l=>{
    if(ST.tab==='pending'&&(l.in_crm||l.status==='dropped'))return false;
    if(ST.tab==='picked'&&(!ST.checked.has(l.id)||l.in_crm||l.status==='dropped'))return false;
    if(ST.tab==='in_crm'&&!l.in_crm)return false;
    if(ST.tab==='dropped'&&l.status!=='dropped')return false;
    if(hideEx&&ST.tab==='pending'&&ST.flt!=='gz_dup'&&isGzDup(l))return false;
    const sc=leadScore(l),sv=(l.research_json&&l.research_json.streetview)||{};
    if(ST.flt==='new_only'&&isGzDup(l))return false;
    if(ST.flt==='gz_dup'&&!isGzDup(l))return false;
    if(ST.flt==='hi85'&&sc<85)return false;
    if(ST.flt==='res'&&l.research_status!=='done')return false;
    if(ST.flt==='maps'&&!(sv.photos&&sv.photos.length))return false;
    if(kw){
      const hay=[l.name,l.domain,l.country,l.city,l.email,l.source,l.gz_customer_code,l.gz_owner_name,l.review_note].join(' ').toLowerCase();
      if(!hay.includes(kw))return false;
    }
    return true;
  });
}

function ensureModal(){
  if(modal)return modal;
  modal=document.createElement('div');modal.id='rvModal';modal.hidden=true;
  modal.innerHTML='<div id="rvBox" role="dialog" aria-label="审核入库工作台"></div>';
  document.body.appendChild(modal);
  modal.addEventListener('click',e=>{if(e.target===modal)close();else onClick(e);});
  modal.addEventListener('change',onChange);
  modal.addEventListener('input',onInput);
  modal.addEventListener('focusout',e=>{if(e.target&&e.target.dataset&&e.target.dataset.rvnote&&window.__rvNote){const l=(B.leads||[]).find(a=>a.id===+e.target.dataset.rvnote);if(l)window.__rvNote.saveNote(l,true);}});
  return modal;
}

function open(id){
  ensureModal();ST.open=true;
  if(id)ST.activeId=+id;
  modal.hidden=false;
  renderAll();
  if(B.tok)refreshData().then(()=>{if(ST.open)renderAll();});
}
function close(){if(modal)modal.hidden=true;ST.open=false;}

function renderAll(){
  updateHeaderBtn();
  if(!modal||!ST.open)return;
  const box=$('#rvBox');if(!box)return;
  const leads=B.leads||[],pend=leads.filter(l=>!l.in_crm&&l.status!=='dropped'),hideEx=getHideExisting();
  const gzDupCnt=pend.filter(isGzDup).length,visPend=hideEx?pend.filter(l=>!isGzDup(l)):pend;
  const tabs=[['pending',`待审阅 (${visPend.length})`],['picked',`已勾选 (${ST.checked.size})`],
    ['in_crm',`已入库 (${leads.filter(l=>l.in_crm).length})`],['dropped',`已淘汰 (${leads.filter(l=>l.status==='dropped').length})`]];
  const flts=[['all','全部'],['new_only','仅新客户'],['gz_dup','🏷️ CRM已有'],['hi85','🔥 ≥85分'],['res','已背调'],['maps','有实景图']];

  box.innerHTML=`
    <div class="rv-hd">
      <h2>📥 审核入库工作台</h2>
      <div class="rv-tabs">${tabs.map(([k,t])=>`<button class="${ST.tab===k?'on':''}" data-rv="tab:${k}">${t}</button>`).join('')}</div>
      <span class="rv-kbd">↑↓ 切换 · Space 勾选 · Enter 勾选并下一家</span>
      <button class="sm" data-rv="refresh">↻ 刷新</button>
      <button class="ghost" data-rv="close" aria-label="关闭">✕</button>
    </div>
    <div class="rv-main">
      <div class="rv-left">
        <div class="rv-ctrl">
          <input id="rvQ" type="search" name="rv_kw_filter" autocomplete="off" spellcheck="false" readonly onfocus="this.removeAttribute('readonly')" value="${esc(ST.q)}" placeholder="搜索公司、域名、国家…">
          <div class="rv-flt">${flts.map(([k,t])=>`<button class="${ST.flt===k?'on':''}" data-rv="flt:${k}">${t}</button>`).join('')}</div>
          <div class="rv-qsel">
            <button class="sm" data-rv="sel85">全选 ≥85分</button>
            <button class="sm" data-rv="selAll">全选当前页</button>
            <button class="sm" data-rv="selClear">清空勾选</button>
            <button class="sm rv-hide-btn${hideEx?' on':''}" data-rv="toggleHideEx">${hideEx?'👁 已隐藏':'🙈 隐藏'}系统已有${gzDupCnt?` (${gzDupCnt})`:''}</button>
          </div>
        </div>
        <div class="rv-list" id="rvList"></div>
      </div>
      <div class="rv-right" id="rvDetail"></div>
    </div>
    <div class="rv-foot" id="rvFoot"></div>`;
  renderBody();
}

function renderBody(){
  const listEl=$('#rvList'),detEl=$('#rvDetail'),ftEl=$('#rvFoot');
  if(!listEl||!detEl||!ftEl)return;
  const pkTab=modal&&modal.querySelector('[data-rv="tab:picked"]');
  if(pkTab)pkTab.textContent=`已勾选 (${ST.checked.size})`;
  const list=filteredLeads();
  if(!list.some(l=>l.id===ST.activeId))ST.activeId=list[0]?list[0].id:null;

  listEl.innerHTML=list.length?list.map(l=>{
    const sc=leadScore(l),lvl=gzLevelOf(l),sv=(l.research_json&&l.research_json.streetview)||{},ph=(sv.photos||[]).length;
    const on=l.id===ST.activeId,pk=ST.checked.has(l.id);
    const rsTxt=l.research_status==='done'?'已背调':l.research_status==='running'?'背调中':'未背调';
    const rsDot=l.research_status==='done'?'ok':l.research_status==='running'?'run':'warn';
    return `<div class="rv-it${on?' on':''}${pk?' picked':''}" data-rv="sel:${l.id}">
      <input type="checkbox" class="rv-chk" data-rvchk="${l.id}"${pk?' checked':''}${l.in_crm?' disabled':''}>
      <div style="min-width:0">
        <div class="rv-it-top"><b>${esc(l.name)}</b>${window.__rvNote?window.__rvNote.noteBadge(l):''}<span class="rv-plvl pl-${esc(lvl)}">${esc(gzLevelShort(lvl))}</span><span class="rv-sc${sc>=85?' hi':''}">${sc||'-'}分</span></div>
        <div class="rv-it-sub">
          <span>${esc(l.country||'—')}</span>
          <span><i class="rv-dot ${rsDot}"></i> ${rsTxt}</span>
          ${ph?`<span>📍${ph}图</span>`:''}
          ${l.gz_sync_status==='linked_existing'&&l.gz_customer_code?`<span class="t t-m">🏷️ CRM已有 ${esc(l.gz_customer_code)}</span>`:''}
        </div>
      </div>
    </div>`;
  }).join(''):'<div class="rv-empty">当前筛选下暂无客户</div>';

  const l=list.find(x=>x.id===ST.activeId)||null;
  if(!l){detEl.innerHTML='<div class="rv-empty">左侧选择一位客户开始逐家审阅，勾选后可在底部批量导入 CRM。</div>';}
  else renderDetail(detEl,l,list);

  const validIds=[...ST.checked].filter(id=>{const x=(B.leads||[]).find(a=>a.id===id);return x&&!x.in_crm&&x.status!=='dropped';});
  const chips=validIds.slice(0,6).map(id=>{const x=(B.leads||[]).find(a=>a.id===id);return x?`<span class="rv-chip">${esc(x.name)}</span>`:'';}).join('')+(validIds.length>6?`<span class="rv-chip">+${validIds.length-6} 家</span>`:'');
  ftEl.innerHTML=`<span>已选待入库：<b>${validIds.length}</b> 家（推广州 · 归属 ${esc(meOwner())}）</span>
    <div class="rv-chips">${chips||'<span class="mut">勾选左侧客户，或点右上「加入入库清单 & 下一家」</span>'}</div>
    <input id="rvBulkNote" class="rv-bnote" value="${esc(ST.bulkNote)}" maxlength="240" placeholder="批量补充备注（选填，同步广州）">
    <select id="rvBulkLvl" class="rv-blvl" title="批量入库客户等级"><option value="">按各家已选等级</option>${gzLevelOpts(ST.bulkLvl)}</select>
    ${validIds.length?'<button class="sm" data-rv="selClear">清空勾选</button>':''}
    <button class="pri" data-rv="bulkImport"${!validIds.length||ST.busy?' disabled':''}>🚀 批量导入 CRM（${validIds.length} 家）</button>`;
}

function renderDetail(detEl,l,list){
  const idx=list.findIndex(x=>x.id===l.id),sc=leadScore(l),rj=l.research_json||{},pj=l.profile_json||{};
  const cp=rj.company_profile||{},cv=rj.contacts_verified||{},opp=rj.artdon_opportunity||{},sv=rj.streetview||{};
  const svPhotos=(sv.photos||[]).map(p=>({file:p.file,title:p.label||'Google 街景/地图',sub:p.date||''}));
  const webPhotos=[...(rj.project_cases||[]),...(rj.website_products||[])].filter(x=>x.image).map(x=>({file:x.image,title:x.name||'',sub:x.category||x.sector||''}))
    .concat((rj.gallery||[]).slice(0,8).map(g=>({file:g.file,title:'官网实拍',sub:g.kind||''})));
  const photos=svPhotos.concat(webPhotos).slice(0,12);
  const em=(cv.emails||[]).join(', ')||l.email||'—',ph=(cv.phones||[]).concat(cv.whatsapp||[]).join(', ')||l.phone||'—';
  const pk=ST.checked.has(l.id),done=l.research_status==='done',lvl=gzLevelOf(l);

  const photoHtml=photos.length?`<div class="rv-gal">${photos.map(p=>{const src=photoSrc(l,p.file);
    return `<button class="rv-ph" data-act="photoOpen" data-v="${esc(src.key)}" title="点击放大查看">
      ${src.url?`<img src="${src.url}" alt="">`:'<div class="wait">加载实景图中…</div>'}
      <span>${esc(p.title)}${p.sub?' · '+esc(p.sub):''}</span>
    </button>`;}).join('')}</div>`:`<div class="note">暂无实景/官网图片${!done?'，请先点击右上角启动深度背调':''}</div>`;

  const matched=(opp.matched_artdon_products||[]).map(m=>typeof m==='string'?m:(m.name||m.slug||'')).filter(Boolean);
  const si=rj.social_intel||{},profs=si.profiles||{},hCts=(si.hunter&&si.hunter.contacts)||[],ap=si.apollo||{},yt=si.youtube||{};
  const socLinks=[['linkedin','💼 LinkedIn'],['instagram','📸 Instagram'],['youtube','▶ YouTube'],['facebook','📘 Facebook']].filter(([k])=>profs[k])
    .map(([k,lb])=>`<a class="rv-slink" href="${esc(profs[k])}" target="_blank" rel="noopener">${lb}</a>`).join('')
    +(yt.videos||[]).slice(0,2).map(v=>`<a class="rv-slink" href="${esc(v.url)}" target="_blank" rel="noopener">🎬 ${esc((v.title||'YouTube').slice(0,24))}</a>`).join('');
  const dmHtml=hCts.slice(0,4).map(c=>`<div class="rv-dm-it"><b>${esc(c.name||'未署名')}</b><span>${esc(c.position||c.department||'商务联系')}</span><code>${esc(c.email)}</code><small>${c.confidence||0}%</small>${c.linkedin?`<a href="${esc(c.linkedin)}" target="_blank" rel="noopener">in ↗</a>`:''}</div>`).join('');
  const fi=rj.free_intel||{},reg=fi.registry||{},dh=fi.domain_health||{},pdfc=fi.pdf_catalog||{};
  const fiBits=[
    reg.legal_rep||reg.reg_id?`🏛 ${[reg.legal_rep&&'法人 '+reg.legal_rep,reg.reg_id&&'税号 '+reg.reg_id].filter(Boolean).join(' · ')}`:'',
    dh.age_years!=null||dh.mail_provider?`🌐 ${[dh.age_years!=null?`建站 ${dh.age_years} 年`:'',dh.mail_provider||''].filter(Boolean).join(' · ')}`:'',
    (pdfc.chips&&pdfc.chips.length)||(pdfc.drivers&&pdfc.drivers.length)?`📑 目录参数：${[...(pdfc.chips||[]),...(pdfc.drivers||[]),...(pdfc.controls||[])].slice(0,5).join(' / ')}`:'',
    (fi.hiring&&fi.hiring[0])?`📌 招聘：${fi.hiring[0]}`:'',
    (fi.project_signals&&fi.project_signals[0])?`🏗 项目：${fi.project_signals[0]}`:'',
  ].filter(Boolean).map(x=>`<div class="rv-dm-it">${esc(x)}</div>`).join('');
  const svRevs=(sv.reviews||[]).slice(0,2).map(r=>`<div class="rv-dm-it"><b>${esc(r.author)}</b><small>${r.rating||'-'}★</small><span>${esc(r.text)}</span></div>`).join('');
  detEl.innerHTML=`
    <div class="rv-dh">
      <div class="rv-dh-info">
        <h3><span>${esc(l.name)}</span><span class="rv-plvl pl-${esc(lvl)}">${esc(gzLevelShort(lvl))}</span><span class="rv-sc${sc>=85?' hi':''}">${sc||'-'} 分</span>
          ${l.in_crm?tag('f','已入库 CRM'):l.status==='dropped'?tag('x','已淘汰'):isGzDup(l)?tag('m',`🏷️ CRM已有 ${l.gz_customer_code}${l.gz_owner_name?' · 归属 '+l.gz_owner_name:''}`):tag('i','待审阅')}</h3>
        <div class="rv-dh-meta">
          <span>📍 ${esc([l.country,l.city].filter(Boolean).join(' · ')||'—')}</span>
          ${l.domain?`<a href="https://${esc(l.domain)}" target="_blank" rel="noopener">🌐 ${esc(l.domain)}</a>`:''}
          <span>✉ ${esc(em)}</span><span>📞 ${esc(ph)}</span>
        </div>
      </div>
      <div class="rv-dh-acts">
        <button class="sm" data-rv="step:-1"${idx<=0?' disabled':''}>◀ 上一家</button>
        <span class="mut" style="font:11.5px var(--mono)">${idx+1}/${list.length}</span>
        <button class="sm" data-rv="step:1"${idx>=list.length-1?' disabled':''}>下一家 ▶</button>
        <label class="rv-lvl" title="按广州 CRM 客户等级">等级<select data-rvlvl="${l.id}">${gzLevelOpts(lvl)}</select></label>
        ${!l.in_crm?`<button class="pri sm" data-rv="pickNext:${l.id}">${pk?'✓ 已在清单 · 下一家':'☑ 加入入库清单 & 下一家'}</button>
          <button class="sm" data-rv="confirmOne:${l.id}"${ST.busy?' disabled':''}>⚡ 单独入库</button>
          <button class="warn sm" data-rv="dropOne:${l.id}"${ST.busy?' disabled':''}>✕ 淘汰</button>`:''}
        ${done&&l.dossier_pdf_path?`<button class="sm" data-rv="pdf:${l.id}">📄 PDF</button>`:`<button class="sm" data-rv="res:${l.id}"${l.research_status==='running'?' disabled':''}>🔍 ${l.research_status==='running'?'背调中…':'补跑背调'}</button>`}
        <button class="sm" data-rv="go:${l.id}">画布 ↗</button>
      </div>
    </div>
    <div class="rv-dc">
      ${window.__rvNote?window.__rvNote.renderNoteBox(l,ST.busy):''}
      <div class="rv-sec">
        <div class="rv-sec-hd"><span>📸 Google Maps 街景 / 商家实拍 &amp; 官网案例（${photos.length} 张）</span><span class="sp"></span>
          ${sv.maps_url?`<a class="sm" href="${esc(sv.maps_url)}" target="_blank" rel="noopener">Google Maps ↗</a>`:''}
          <button class="sm" data-rv="sv:${l.id}"${ST.busy?' disabled':''}>📍 ${svPhotos.length?'刷新街景':'补抓街景'}</button>
        </div>
        ${sv.place_name?`<div class="note" style="margin-bottom:8px"><b>${esc(sv.place_name)}</b>${sv.branch_count>1?` · 共 ${sv.branch_count} 处门店`:''}${sv.formatted_address?' · '+esc(sv.formatted_address):''}${sv.rating!=null?' · ★'+sv.rating:''}</div>`:''}
        ${photoHtml}
        ${svRevs?`<div class="rv-dm" style="margin-top:8px"><small class="mut">Google 客户评价：</small>${svRevs}</div>`:''}
      </div>
      <div class="rv-grid2">
        <div class="rv-sec">
          <div class="rv-sec-hd"><span>🧠 背调结论与 Artdon 切入点</span></div>
          <div class="rv-sum">${esc(rj.executive_summary||rj.fit_reason||(pj.fit&&pj.fit.v)||'暂无背调总结')}</div>
          ${opp.entry_angle?`<div class="note"><b>切入建议：</b>${esc(opp.entry_angle)}</div>`:''}
          ${matched.length?`<div class="rv-tags">${matched.slice(0,6).map(x=>`<span class="rv-tag">${esc(x)}</span>`).join('')}</div>`:''}
        </div>
        <div class="rv-sec">
          <div class="rv-sec-hd"><span>🏢 企业档案与联系核验</span><span class="sp"></span><button class="sm" data-rv="intel:${l.id}"${ST.busy?' disabled':''}>🔎 补查工商/目录/决策人</button></div>
          <dl class="rv-kv">
            <dt>业务类型</dt><dd>${esc(cp.business_type||(pj.type&&pj.type.v)||'—')}</dd>
            <dt>经营规模</dt><dd>${esc(cp.scale_and_showrooms||(ap.employees?`约 ${ap.employees} 人`:'—'))}</dd>
            <dt>总部地址</dt><dd>${esc(cp.headquarters_address||sv.formatted_address||'—')}</dd>
            <dt>决策人/品牌</dt><dd>${esc([cp.decision_makers,cp.brands_carried].filter(Boolean).join(' · ')||'—')}</dd>
            <dt>待确认项</dt><dd>${esc((rj.unknowns||[]).slice(0,3).join('；')||'已核验核心资料')}</dd>
          </dl>
          ${socLinks?`<div class="rv-slinks">${socLinks}</div>`:''}
          ${fiBits?`<div class="rv-dm"><small class="mut">工商 / 域名 / 目录配置深挖（$0）：</small>${fiBits}</div>`:''}
          ${dmHtml?`<div class="rv-dm"><small class="mut">Hunter.io 核验决策人邮箱（${hCts.length} 条）：</small>${dmHtml}</div>`:''}
        </div>
      </div>
    </div>`;
}

function moveStep(delta){
  const list=filteredLeads(),i=list.findIndex(x=>x.id===ST.activeId),ni=Math.max(0,Math.min(list.length-1,(i<0?0:i+delta)));
  if(list[ni]){ST.activeId=list[ni].id;renderBody();const el=modal.querySelector(`.rv-it[data-rv="sel:${ST.activeId}"]`);if(el)el.scrollIntoView({block:'nearest'});}
}
function onInput(e){
  if(e.target.id==='rvQ'){ST.q=e.target.value;renderBody();return;}
  if(e.target.id==='rvBulkNote'){ST.bulkNote=e.target.value;return;}
  if(e.target.dataset&&e.target.dataset.rvnote&&window.__rvNote){
    const l=(B.leads||[]).find(a=>a.id===+e.target.dataset.rvnote);
    if(l){l.review_note=e.target.value;window.__rvNote.scheduleSave(l);}
  }
}
async function onChange(e){
  if(e.target.id==='rvBulkLvl'){ST.bulkLvl=e.target.value;return;}
  if(e.target.dataset.rvlvl){
    const id=+e.target.dataset.rvlvl,val=e.target.value,x=(B.leads||[]).find(a=>a.id===id);
    if(x)x.customer_level=val;
    try{await api(`/leads/${id}/level`,{method:'PUT',json:{customer_level:val}});toast(`已设客户等级：${GZ_LEVEL_MAP[val]||val}`);renderBody();}
    catch(err){toast(err.message);}
    return;
  }
  const id=+e.target.dataset.rvchk;if(!id)return;
  if(e.target.checked)ST.checked.add(id);else ST.checked.delete(id);
  renderBody();
}

async function onClick(e){
  if(e.target.matches('[data-rvchk]')){e.stopPropagation();return;}
  const nTag=e.target.closest('[data-rvnote-tag]');
  if(nTag&&window.__rvNote){const l=(B.leads||[]).find(a=>a.id===ST.activeId);if(l)window.__rvNote.appendTag(l,nTag.dataset.rvnoteTag);return;}
  const b=e.target.closest('[data-rv]');if(!b)return;
  const v=b.dataset.rv;
  if(v==='close'){close();return;}
  if(v==='refresh'){await refreshData();renderAll();toast('已刷新审核队列');return;}
  if(v==='toggleHideEx'){setHideExisting(!getHideExisting());renderAll();return;}
  if(v.startsWith('tab:')){ST.tab=v.slice(4);renderAll();return;}
  if(v.startsWith('flt:')){ST.flt=v.slice(4);renderAll();return;}
  if(v.startsWith('sel:')){ST.activeId=+v.slice(4);renderBody();return;}
  if(v.startsWith('step:')){moveStep(+v.slice(5));return;}
  if(v==='sel85'){filteredLeads().forEach(l=>{if(!l.in_crm&&l.status!=='dropped'&&!isGzDup(l)&&leadScore(l)>=85&&l.research_status==='done')ST.checked.add(l.id);});renderAll();return;}
  if(v==='selAll'){filteredLeads().forEach(l=>{if(!l.in_crm&&l.status!=='dropped'&&!isGzDup(l))ST.checked.add(l.id);});renderAll();return;}
  if(v==='selClear'){ST.checked.clear();renderAll();return;}
  if(v.startsWith('pickNext:')){ST.checked.add(+v.slice(9));moveStep(1);return;}
  if(v.startsWith('pdf:')){if(A.discOpenPdf)A.discOpenPdf(+v.slice(4));return;}
  if(v.startsWith('go:')){const id=+v.slice(3);close();if(A.discReview)A.discReview(id);return;}

  if(v==='bulkImport'){
    const ids=[...ST.checked].filter(id=>{const x=(B.leads||[]).find(a=>a.id===id);return x&&!x.in_crm&&x.status!=='dropped';});
    if(!ids.length)return;
    const lead_levels={},lead_notes={};ids.forEach(id=>{const x=(B.leads||[]).find(a=>a.id===id);if(x){lead_levels[String(id)]=ST.bulkLvl||gzLevelOf(x);lead_notes[String(id)]=x.review_note||'';}});
    ST.busy=true;renderBody();
    try{const r=await api('/leads/bulk-confirm',{method:'POST',json:{lead_ids:ids,lead_levels,default_level:ST.bulkLvl,lead_notes,bulk_note:ST.bulkNote}});
      ST.bulkNote='';ids.forEach(id=>ST.checked.delete(id));await refreshData();toast(`已批量导入 ${r.confirmed||ids.length} 家客户到 CRM 并推入广州（归属 ${r.owner_name||meOwner()}）`);}
    catch(err){toast(err.message);}finally{ST.busy=false;renderAll();}
    return;
  }
  if(v.startsWith('saveNote:')&&window.__rvNote){const l=(B.leads||[]).find(a=>a.id===+v.slice(9));if(l)await window.__rvNote.saveNote(l,false);return;}
  if(v.startsWith('confirmOne:')||v.startsWith('dropOne:')||v.startsWith('res:')||v.startsWith('sv:')||v.startsWith('intel:')){
    const [act,rawId]=v.split(':'),id=+rawId;ST.busy=true;renderBody();
    try{
      if(act==='confirmOne'){const x=(B.leads||[]).find(a=>a.id===id);await api(`/leads/${id}/confirm-crm`,{method:'POST',json:{customer_level:gzLevelOf(x),review_note:(x&&x.review_note)||''}});ST.checked.delete(id);toast(`已入库正式 CRM 并推送广州（归属 ${meOwner()}）`);}
      else if(act==='dropOne'){await api(`/leads/${id}/drop`,{method:'POST'});ST.checked.delete(id);toast('已淘汰该线索');}
      else if(act==='res'){await api(`/leads/${id}/research`,{method:'POST'});toast('已启动深度背调');}
      else if(act==='sv'){await api(`/leads/${id}/research/streetview`,{method:'POST'});B.imgVer++;toast('已刷新 Google Maps 街景实拍');}
      else if(act==='intel'){await api(`/leads/${id}/research/enrich-intel`,{method:'POST'});toast('已补查工商/目录/社媒/决策人并更新 PDF');}
      await refreshData();
    }catch(err){toast(err.message);}finally{ST.busy=false;renderAll();}
  }
}

document.addEventListener('keydown',e=>{
  if(!ST.open)return;
  const m=document.getElementById('modal');if(m&&!m.hidden)return;
  if(e.key==='Escape'){close();return;}
  if(e.target.matches('input,textarea,select'))return;
  if(e.key==='ArrowDown'){e.preventDefault();moveStep(1);}
  else if(e.key==='ArrowUp'){e.preventDefault();moveStep(-1);}
  else if(e.key===' '&&ST.activeId){e.preventDefault();const l=(B.leads||[]).find(x=>x.id===ST.activeId);if(l&&!l.in_crm){if(ST.checked.has(l.id))ST.checked.delete(l.id);else ST.checked.add(l.id);renderBody();}}
  else if(e.key==='Enter'&&ST.activeId){e.preventDefault();const l=(B.leads||[]).find(x=>x.id===ST.activeId);if(l&&!l.in_crm&&l.status!=='dropped')ST.checked.add(l.id);moveStep(1);}
});

const _origInj=SAPI.injectBtn;
if(_origInj)SAPI.injectBtn=function(){const r=_origInj.apply(this,arguments);updateHeaderBtn();if(ST.open)renderAll();return r;};
window.RV={open,close};
Object.assign(A,{rvOpen:id=>open(id),rvClose:close});
updateHeaderBtn();
})();
