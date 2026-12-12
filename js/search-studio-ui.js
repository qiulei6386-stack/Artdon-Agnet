/* Soulighting AI Workflow Center · js/search-studio-ui.js — 客户搜索管理中心视图渲染辅助 */
'use strict';
(function(){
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

const CH_PILLS=[['web','🌐 网页'],['linkedin','💼 LinkedIn'],['instagram','📸 Instagram'],['youtube','▶ YouTube']];

function renderPlanCard(p,pendingToday,ST){
  const pk=ST.checkedPlans.has(p.id),nxt=p.next_run?`${p.next_run.bjt}`:'已暂停';
  const minN=p.min_new??5,maxN=p.target_new||p.max_results||8;
  const cfgCh=(p.config&&p.config.channels)||{};
  const pills=CH_PILLS.map(([k,l])=>{const on=(cfgCh[k]&&cfgCh[k].enabled)||(Array.isArray(p.channels)&&p.channels.includes(k));
    return `<button type="button" class="ds-chp${on?' on':''}" data-ds="togCh:${p.id}:${k}" title="点击开启或关闭该渠道">${l}</button>`;}).join('');
  return `<div class="ds-card${pk?' picked':''}"><input type="checkbox" class="ds-chk" data-dschk="p:${p.id}"${pk?' checked':''}><div style="min-width:0">
    <div class="ds-ctop"><b>${esc(p.name)}</b><span class="ds-ctry">${esc(p.country)}${p.city?' · '+esc(p.city):''}</span>${pendingToday?tag('i','今日未执行'):tag(p.enabled?'f':'u',p.enabled?'每日自动':'已暂停')}<small class="mut" style="margin-left:auto">下次: ${esc(nxt)}</small></div>
    <div class="ds-kw">${esc(p.keywords)}</div>
    <div class="ds-chs">${pills}</div>
    <div class="ds-cbot"><span class="ds-fn">${esc(p.rule_text||'每日计划')}</span>
      <span class="ds-quota" title="直接修改保底最少与最多新增数量，失焦或回车自动保存">保底 <input type="number" class="ds-num" data-dsquota="min:${p.id}" min="0" max="30" value="${minN}"> ~ 上限 <input type="number" class="ds-num" data-dsquota="max:${p.id}" min="1" max="30" value="${maxN}"> 家</span>
      <div class="ds-cacts"><button class="sm pri" data-ds="runPlan:${p.id}"${ST.busy?' disabled':''}>▶ 立即执行</button><button class="sm" data-ds="togglePlan:${p.id}:${p.enabled?0:1}">${p.enabled?'暂停':'启用'}</button></div>
    </div></div></div>`;
}

function renderRunCard(r,ST){
  const rid=r.run_id||r.id,pk=ST.checkedRuns.has(rid),on=ST.selRunId===rid,st=ST_CLS[r.status]||'u',stL=ST_ZH[r.status]||r.status,trig=TRIG_ZH[r.trigger]||r.trigger,tm=r.started?fmtDT(r.started.utc):'—';
  let qTag='';
  if(r.min_new>0){
    if(r.target_met===true)qTag=tag('f',`达标 ${r.new??0}/${r.min_new}~${r.target_new||8}`);
    else if(r.target_met===false)qTag=tag('i',`未达保底 ${r.new??0}/${r.min_new}`);
    else qTag=tag('m',`目标 ${r.min_new}~${r.target_new||8}`);
  }
  const exInfo=`抓 ${r.hits??0} → 验 ${r.candidates??0} → 新增 ${r.new??0} · 已有 ${r.existing??0}${r.pre_deduped?` · 预排重 ${r.pre_deduped}`:''}${r.rounds_used>1?` · 第 ${r.rounds_used} 轮`:''}`;
  return `<div class="ds-card${on?' on':''}${pk?' picked':''}" data-ds="selRun:${rid}"><input type="checkbox" class="ds-chk" data-dschk="r:${rid}"${pk?' checked':''}><div style="min-width:0">
    <div class="ds-ctop"><b>#${rid} ${esc(r.plan_name||`${r.country} 搜索`)}</b><span class="ds-ctry">${esc(r.country)}${r.city?' · '+esc(r.city):''}</span>${tag(st,stL)}${qTag}<small class="mut" style="margin-left:auto">${esc(trig)} · ${esc(tm)}</small></div>
    <div class="ds-kw">${esc(r.keywords||'')}</div>
    <div class="ds-cbot"><span class="ds-fn">${exInfo}</span>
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

function renderCoList(d,ST){
  const rb=$('#dsRBody');if(!rb)return;
  const {all,outOf,cntNew,cntEx,cntPend,cntFilt,cntHits,cntCand}=liveStats(d);
  const q=ST.coQ.trim().toLowerCase(),hideEx=typeof getHideExisting==='function'&&getHideExisting();
  const cos=all.filter(c=>{
    const o=outOf(c);
    if(hideEx&&ST.resFlt!=='existing'&&(o==='existing'||!!c.gz_crm))return false;
    if(ST.resFlt==='filtered'&&!FILT_OUT.has(o))return false;
    else if(ST.resFlt==='pending'&&o!=='pending_review'&&o!=='pending')return false;
    else if(ST.resFlt!=='all'&&ST.resFlt!=='filtered'&&ST.resFlt!=='pending'&&o!==ST.resFlt)return false;
    if(q){
      const gzTxt=c.gz_crm?[c.gz_crm.code,c.gz_crm.owner_name,c.gz_crm.match_by].join(' '):'';
      const hay=[c.name,c.domain,c.outcome,c.legacy_status,gzTxt,...(c.sources||[]).map(s=>`${s.channel} ${s.verify_reason||''} ${s.outcome_reason||''}`)].join(' ').toLowerCase();
      if(!hay.includes(q))return false;
    }
    return true;
  });
  const minN=d.min_new||0,maxN=d.target_new||8,dedupTotal=(d.pre_deduped||0)+cntEx;
  const stEl=$('#dsRStat');
  if(stEl)stEl.innerHTML=`<div><b>${cntHits}</b><small>渠道命中</small></div><div><b>${cntCand}</b><small>核验官网</small></div><div><b>${cntNew}</b><small>净新增 (${cntNew}/${minN||0}~${maxN})</small></div><div><b>${dedupTotal}</b><small>自动排重</small></div>`;
  const fltEl=$('#dsRFlt');
  if(fltEl){
    const flts=[['all',`全部 (${hideEx?all.length-cntEx:all.length})`],['new',`新增 (${cntNew})`],['existing',`重复 (${cntEx})`],['pending',`待确认 (${cntPend})`],['filtered',`已过滤/未核验 (${cntFilt})`]];
    fltEl.innerHTML=flts.map(([k,t])=>`<button class="${ST.resFlt===k?'on':''}" data-ds="resFlt:${k}">${t}</button>`).join('')
      +`<button class="rv-hide-btn${hideEx?' on':''}" data-ds="toggleHideEx">${hideEx?'👁 已隐藏':'🙈 隐藏'}系统已有 (${cntEx})</button>`;
  }
  let qBan='';
  if(minN>0){
    const live=d.status==='queued'||d.status==='running';
    const preTxt=d.pre_deduped?` · 已自动预排重 ${d.pre_deduped} 家`:'';
    if(live)qBan=`<div class="ds-qban run">⏳ 目标最少 ${minN} ~ 最多 ${maxN} 家 · 自动排除库内已有客户，不足自动多轮扩词补搜</div>`;
    else if(d.target_met===true)qBan=`<div class="ds-qban ok">✓ 保底达标：净新增 ${cntNew} 家（目标 ${minN}~${maxN} 家 · 共 ${d.rounds_used||1} 轮${preTxt}）</div>`;
    else if(d.target_met===false)qBan=`<div class="ds-qban warn">⚠ 未达保底：实得 ${cntNew} / 最少 ${minN} 家（已扩搜 ${d.rounds_used||1} 轮${preTxt}，建议补充新关键词或城市）</div>`;
  }
  const evs=(d.events||[]).slice(-15).reverse(),prevTop=rb.scrollTop;
  rb.innerHTML=`
    ${qBan}${d.legacy_note?`<div class="note">${esc(d.legacy_note)}</div>`:''}
    ${cos.length?cos.map(c=>{
      const o=outOf(c),srcs=(c.sources||[]).map(s=>`${esc(s.channel||'')}: ${esc(s.verify_reason||s.outcome_reason||'')}`).filter(Boolean).slice(0,2).join('；');
      const gz=c.gz_crm,bTag=gz?tag('m',`🏷️ CRM已有 · ${gz.code||''}${gz.owner_name?' · '+gz.owner_name:''}`):tag(OUT_CLS[o]||'u',OUT_ZH[o]||o);
      return `<div class="ds-co"><div class="ds-co-top"><b>${esc(c.name||'未命名公司')}</b>${c.domain?`<a href="https://${esc(c.domain)}" target="_blank" rel="noopener">${esc(c.domain)}</a>`:''}${bTag}</div>
        ${srcs?`<div class="ds-co-meta">${srcs}</div>`:''}
        ${c.lead_id?`<div class="ds-co-acts"><button class="sm pri" data-ds="openRv:${c.lead_id}">📥 去审核入库</button><button class="sm" data-ds="openCv:${c.lead_id}">画布详情 ↗</button></div>`:''}
      </div>`;
    }).join(''):'<div class="ds-empty">当前过滤条件下无客户结果（可清空过滤或切换上方标签）</div>'}
    ${evs.length?`<details class="note" style="margin-top:6px"><summary style="cursor:pointer;font-weight:600">执行步骤日志（最近 ${evs.length} 条）</summary>
      <ul style="margin:6px 0 0 16px;padding:0;font-size:11.5px">${evs.map(ev=>`<li><span class="mut">${esc(hmOf(ev.ts&&ev.ts.utc||ev.created_at))}</span> ${esc(ev.message)}</li>`).join('')}</ul>
    </details>`:''}`;
  rb.scrollTop=prevTop;
}

function renderCreateForm(ST){
  const mkts=(ST.meta&&ST.meta.markets)||[],cts=Object.entries((ST.meta&&ST.meta.customer_types)||{distributor:'商业照明经销商',contractor:'照明工程承包商',project:'项目集成商'});
  const gzN=(ST.meta&&ST.meta.gz_crm_index&&ST.meta.gz_crm_index.total)||0;
  const mOpts=mkts.map(m=>`<option value="${esc(m.country)}|${esc(m.city)}|${esc(m.timezone)}">${esc(m.label)} (${esc(m.country)})</option>`).join('');
  return `<div class="ds-form"><div class="ds-fgrid">
    <div class="ds-field"><label>快速市场预设</label><select id="ds-mk"><option value="">自定义市场…</option>${mOpts}</select></div><div class="ds-field"><label>任务 / 计划名称</label><input id="ds-name" placeholder="如：泰国酒店照明工程商专项搜索"></div>
    <div class="ds-field"><label>目标国家（英文）</label><input id="ds-ctry" value="Vietnam" placeholder="Vietnam / Malaysia / Thailand / Germany"></div><div class="ds-field"><label>目标城市（可选）</label><input id="ds-city" value="Ho Chi Minh City" placeholder="Ho Chi Minh City / Bangkok"></div>
    <div class="ds-field full"><label>产品与客群搜索词</label><input id="ds-kw" value="commercial lighting distributor track spotlight downlight"></div>
    <div class="ds-field full"><label>目标客户类型</label><div class="ds-chks">${cts.map(([k,v])=>`<label><input type="checkbox" class="ds-ct" value="${esc(k)}" checked>${esc(v)}</label>`).join('')}</div></div>
    <div class="ds-field full"><label>搜索渠道（可多选，点击即可协同抓取）</label><div class="ds-chks">
      <label><input type="checkbox" class="ds-ch" value="web" checked>网页与企业官网</label>
      <label><input type="checkbox" class="ds-ch" value="linkedin" checked>LinkedIn 公开企业页（免Key）</label>
      <label><input type="checkbox" class="ds-ch" value="instagram" checked>Instagram 照明展厅/设计师（免Key）</label>
      <label><input type="checkbox" class="ds-ch" value="youtube">YouTube 频道/视频（需填 Key）</label>
    </div></div>
    <div class="ds-field"><label>最少新增客户数（保底，不足自动补搜）</label><input id="ds-min" type="number" min="0" max="30" value="5"></div>
    <div class="ds-field"><label>最多新增客户数（单次上限）</label><input id="ds-max" type="number" min="1" max="30" value="8"></div>
    <div class="ds-field"><label>未达标自动补搜上限（轮）</label><input id="ds-rnd" type="number" min="1" max="5" value="3"></div>
    <div class="ds-field"><label>每日自动执行时间（北京时间）</label><input id="ds-hr" type="number" min="0" max="23" value="9"></div>
    <div class="ds-field full note" style="margin:0">${gzN?`已打通广州 CRM（<b>${gzN}</b> 家已有客户自动过滤并标注已有）· `:''}自动排除库内已有客户域名，不重复抓取；若首轮净新增不足保底数，将自动跨城/扩词/名录补搜。</div>
    <div class="ds-field full" style="display:flex;gap:10px;justify-content:flex-end;flex-wrap:wrap"><button class="sm" data-ds="openAdv">⚙ 配置 YouTube / Maps 等高级渠道</button><button data-ds="createNow"${ST.busy?' disabled':''}>⚡ 仅立即执行一次</button><button class="pri" data-ds="createPlan"${ST.busy?' disabled':''}>📅 保存为每日计划并立即执行</button></div>
  </div></div>`;
}

function parseTargetLines(text,defCtry,defCity,defSite){
  const lines=String(text||'').split(/\r?\n/).map(s=>s.trim()).filter(Boolean).slice(0,30);
  return lines.map((ln,i)=>{
    let name=ln,ctry=defCtry,city=defCity,site='';
    if(/[|\t]/.test(ln)){
      const p=ln.split(/\s*[|\t]\s*/).map(x=>x.trim());
      name=p[0]||'';
      if(p.length>=3){ctry=p[1]||defCtry;city=p[2]||defCity;site=p[3]||'';}
      else site=p[1]||'';
    }else if(/[,，]/.test(ln)){
      const idx=Math.max(ln.lastIndexOf(','),ln.lastIndexOf('，')),tail=ln.slice(idx+1).trim();
      if(/^(https?:\/\/)?[a-z0-9-]+(\.[a-z0-9-]+)+/i.test(tail)){name=ln.slice(0,idx).trim();site=tail;}
    }
    if(!site&&i===0&&lines.length===1)site=defSite||'';
    return {name,country:ctry,city,website:site};
  }).filter(it=>it.name);
}

function formatExtractedLines(items){
  return (items||[]).slice(0,30).map(it=>{
    const site=it.domain||it.website||'';
    if(it.country||it.city)return [it.name,it.country||'',it.city||'',site].join(' | ').replace(/(\s*\|\s*)+$/,'');
    return site?`${it.name} | ${site}`:it.name;
  }).join('\n');
}

function renderTargetImgZone(ST){
  const img=ST.targetImg||{},items=img.items||[],s=img.summary||{},hideEx=typeof getHideExisting==='function'&&getHideExisting();
  const exCnt=(s.gz_existing||0)+(s.lead_existing||0),visItems=hideEx?items.filter(it=>it.pre_status==='new'):items;
  const msg=img.busy?'⏳ 正在调用视觉 AI 识别名单并预检广州 CRM（1,868+ 家）…'
    :img.error?`<span class="ds-img-err">⚠ ${esc(img.error)}</span>`
    :items.length?`✅ 已识别 <b>${items.length}</b> 家公司（待建档新增 <b>${s.new||0}</b> · 广州CRM已有 <b>${s.gz_existing||0}</b> · 本地已有 <b>${s.lead_existing||0}</b>${img.model?` · ${esc(img.model)}`:''}），已自动填入下方名单`
    :'📷 上传 / 拖入 / <b>⌘V</b> 粘贴客户名单图片（Excel 表格、名片、展会名录、网页截图，最多 30 家）';
  const chips=visItems.length?`<div class="ds-ext-list">${visItems.map(it=>{
    const cls=it.pre_status==='gz_existing'?'m':it.pre_status==='lead_existing'?'i':'f';
    const lbl=it.pre_status==='gz_existing'?`CRM已有${it.gz_crm&&it.gz_crm.code?' '+it.gz_crm.code:''}`:it.pre_status==='lead_existing'?'库内已有':'新客户';
    return `<span class="ds-ext-chip"><b>${esc(it.name)}</b>${it.country?`<em>${esc(it.country)}</em>`:''}${tag(cls,lbl)}</span>`;
  }).join('')}</div>`:(items.length&&hideEx?`<div class="note" style="margin-top:6px">已隐藏 ${exCnt} 家系统已有客户，当前无待建档新客户。</div>`:'');
  return `<div class="ds-imgdrop${img.busy?' busy':''}" data-ds-drop="1">
    <input type="file" id="ds-timg" accept="image/png,image/jpeg,image/webp,image/gif" hidden>
    <div class="ds-imgrow">
      ${img.preview?`<img class="ds-imgprev" src="${esc(img.preview)}" alt="名单预览">`:'<div class="ds-imgico">📷</div>'}
      <div class="ds-imginfo"><div class="ds-imgtxt">${msg}</div><div class="mut" style="font-size:11px">识别后可直接在下方微调公司名、国家或官网，再一键精准查与深度背调</div></div>
      <div class="ds-imgacts">
        <label class="sm pri ds-lblbtn" for="ds-timg">${img.busy?'识别中…':(img.preview?'重新选图':'选择图片')}</label>
        ${items.length&&exCnt?`<button type="button" class="sm" data-ds="keepNewOnly">仅保留未建档 (${s.new||0})</button>`:''}
        ${items.length&&exCnt?`<button type="button" class="sm rv-hide-btn${hideEx?' on':''}" data-ds="toggleHideEx">${hideEx?'👁 已隐藏':'🙈 隐藏'}系统已有 (${exCnt})</button>`:''}
        ${img.preview||items.length||img.error?'<button type="button" class="sm" data-ds="clearImg">清空</button>':''}
      </div>
    </div>${chips}
  </div>`;
}

function renderTargetForm(ST){
  const mkts=(ST.meta&&ST.meta.markets)||[],d=ST.targetDraft||{},res=ST.targetResults||[],hideEx=typeof getHideExisting==='function'&&getHideExisting();
  const resEx=res.filter(r=>r.status==='gz_existing'||r.status==='lead_existing').length;
  const visRes=hideEx?res.filter(r=>r.status!=='gz_existing'&&r.status!=='lead_existing'):res;
  const mOpts=mkts.map(m=>`<option value="${esc(m.country)}|${esc(m.city)}">${esc(m.label)} (${esc(m.country)})</option>`).join('');
  const cards=visRes.map(r=>{
    const gz=r.gz_crm,bTag=r.status==='gz_existing'&&gz?tag('m',`🏷️ CRM已有 · ${gz.code||''}${gz.owner_name?' · '+gz.owner_name:''}`)
      :r.status==='created'?(r.research_started?tag('f','✓ 已建档并启动背调'):tag('i','✓ 已建档（待补官网）'))
      :r.status==='lead_existing'?tag('m','库内已有')
      :tag('x','未匹配');
    return `<div class="ds-co"><div class="ds-co-top"><b>${esc(r.name||'')}</b>${r.country?`<span class="ds-ctry">${esc(r.country)}${r.city?' · '+esc(r.city):''}</span>`:''}${r.domain?`<a href="https://${esc(r.domain)}" target="_blank" rel="noopener">${esc(r.domain)}</a>`:''}${bTag}</div>
      <div class="ds-co-meta">${esc(r.message||'')}</div>
      ${r.lead_id?`<div class="ds-co-acts"><button class="sm pri" data-ds="openRv:${r.lead_id}">📥 去审核入库</button><button class="sm" data-ds="openCv:${r.lead_id}">画布看背调 ↗</button></div>`:''}
    </div>`;
  }).join('');
  return `<div class="ds-form">${renderTargetImgZone(ST)}<div class="ds-fgrid">
    <div class="ds-field"><label>快速国家预设（未识别到国家时作默认国家）</label><select id="ds-tmk"><option value="">自定义国家…</option>${mOpts}</select></div>
    <div class="ds-field"><label>默认目标国家（建议英文）</label><input id="ds-tctry" value="${esc(d.ctry??'Vietnam')}" placeholder="Vietnam / Thailand / Germany / USA"></div>
    <div class="ds-field"><label>所在城市（可选）</label><input id="ds-tcity" value="${esc(d.city??'')}" placeholder="如 Ho Chi Minh City"></div>
    <div class="ds-field"><label>已知官网域名（单家时可选，留空自动搜索定位）</label><input id="ds-tsite" value="${esc(d.site??'')}" placeholder="如 cara.com.vn"></div>
    <div class="ds-field full"><label>公司名单（每行一家，最多 30 家；支持「公司名」「公司名, 官网」或图片识别填入的「公司名 | 国家 | 城市 | 官网」）</label>
      <textarea id="ds-tname" rows="5" placeholder="可上方直接传图/粘贴截图自动填入，也可手动输入，例如：\nVCN Lighting\nHoàng Phát Lighting | Vietnam | Ho Chi Minh City | hoangphatlighting.vn">${esc(d.nameText??'')}</textarea></div>
    <div class="ds-field full" style="display:flex;gap:16px;flex-wrap:wrap">
      <label><input type="checkbox" id="ds-tauto"${d.autoRes!==false?' checked':''}> 找到新客户后立即全自动深度背调 + 生成 10 章 A4 PDF</label>
      <label><input type="checkbox" id="ds-tforce"${d.forceEx?' checked':''}> 即使广州 CRM 已有也强行建档并背调</label>
    </div>
    <div class="ds-field full" style="display:flex;gap:10px;justify-content:flex-end;align-items:center">
      <span class="mut" style="font-size:11.5px;margin-right:auto">自动先查广州 CRM（1,868 家）与本地库，已有客户直接标出；新客户自动定位官网并建档。</span>
      <button class="pri" data-ds="runTarget"${ST.busy||(ST.targetImg&&ST.targetImg.busy)?' disabled':''}>${ST.busy?'⏳ 正在精准查找与核验…':'🎯 开始指定精准查'}</button>
    </div>
  </div>${res.length?`<div style="margin-top:14px"><h4 style="margin:0 0 8px;font-size:13px;display:flex;align-items:center;gap:8px">精准查找结果（${visRes.length}/${res.length} 家）${resEx?`<button type="button" class="sm rv-hide-btn${hideEx?' on':''}" data-ds="toggleHideEx">${hideEx?'👁 已隐藏':'🙈 隐藏'}系统已有 (${resEx})</button>`:''}</h4><div style="display:flex;flex-direction:column;gap:8px">${cards||'<div class="ds-empty">系统已有客户已隐藏，可点上方按钮重新查看</div>'}</div></div>`:''}</div>`;
}

window.__dsUI={ST_ZH,ST_CLS,dayCST,dayOf,fmtDT,renderPlanCard,renderRunCard,renderCoList,renderCreateForm,renderTargetForm,parseTargetLines,formatExtractedLines};
})();
