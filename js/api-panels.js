/* Soulighting AI Workflow Center · js/api-panels.js — 四个真实节点各自的工作区内容：客户搜寻 / 深度背调 / 审阅入库 / 营销触达 */
'use strict';
(function(){
const SAPI=window.__slApi;if(!SAPI)return;
const {B,api}=SAPI;
const none='<span class="mut">未查到（待核实）</span>';
const ext=(u,t)=>{if(!u)return none;const h=/^https?:\/\//i.test(u)?u:'https://'+u;return `<a href="${esc(h)}" target="_blank" rel="noopener" data-notr>${esc(t||u)}</a>`;};
const val=v=>v?`<span data-notr>${esc(v)}</span>`:none;
const hero=(cls,title,desc,acts,bar)=>`<div class="hero h-${cls}"><div class="ht">${title}</div>${desc?`<div class="hd">${desc}</div>`:''}${bar?'<div class="hbar"><i></i></div>':''}${acts?`<div class="acts">${acts}</div>`:''}</div>`;
const sec=(title,body,extra)=>`<div class="ps"><h4>${title}${extra?`<span class="sp"></span>${extra}`:''}</h4>${body}</div>`;
const sm=(t,a,v,p)=>`<button class="sm${p?' pri':''}" data-act="${a}"${v!=null?` data-v="${v}"`:''}>${t}</button>`;
/* 内容只在依赖变化时重新拼装（主循环每帧都会来取） */
const MEMO={};
function memo(k,deps,fn){const m=MEMO[k];if(m&&m.d.length===deps.length&&m.d.every((x,i)=>x===deps[i]))return m.v;const v=fn();MEMO[k]={d:deps,v};return v;}
function fmtTime(iso){const d=new Date(iso||'');return isNaN(d)?'—':`${d.getMonth()+1}-${d.getDate()} ${p2(d.getHours())}:${p2(d.getMinutes())}`;}
function fmtLocal(iso,tz){
  if(!iso)return '未排程';const d=new Date(iso);if(isNaN(d))return iso;const l=new Date(d.getTime()+(+tz||0)*36e5);
  return `${l.getUTCFullYear()}-${p2(l.getUTCMonth()+1)}-${p2(l.getUTCDate())} ${p2(l.getUTCHours())}:${p2(l.getUTCMinutes())}（客户当地 UTC${(+tz>=0?'+':'')+(+tz||0)}）`;
}

/* 背调时从客户官网下载的实拍图：带登录凭证取回后转成本地地址，取到一批就让报告重画一次 */
let imgT=null;
function photo(id,file){
  const l=B.leads.find(x=>x.id===+id)||{},v=String(l.researched_at||'').replace(/\D/g,'').slice(0,14),k=id+'/'+file+'?'+v,c=B.img[k];if(c)return c==='x'?'':c==='…'?'':c;
  B.img[k]='…';
  fetch(`${SAPI.API}/leads/${id}/research/image/${file}?v=${v}`,{headers:{Authorization:'Bearer '+B.tok}}).then(r=>r.ok?r.blob():Promise.reject()).then(b=>{B.img[k]=URL.createObjectURL(b);}).catch(()=>{B.img[k]='x';})
    .finally(()=>{clearTimeout(imgT);imgT=setTimeout(()=>{B.imgVer++;},180);});
  return '';
}
SAPI.photoUrl=k=>{const u=B.img[k];return u&&u.length>1?u:'';};
const card=(id,file,title,subt)=>{const u=photo(id,file);return `<button class="ph${u?'':' wait'}" data-act="photoOpen" data-v="${id}/${file}?${String((B.leads.find(x=>x.id===+id)||{}).researched_at||'').replace(/\D/g,'').slice(0,14)}" title="点击看大图">${u?`<img src="${u}" alt="">`:'<i></i>'}${title?`<b data-notr>${esc(title)}</b>`:''}${subt?`<small>${esc(subt)}</small>`:''}</button>`;};
/* 一组条目：有图的排成图片墙，没图的列成一行文字 */
function photoWall(l,items,keys,empty,cls){
  const w=items.filter(x=>x.image),rest=items.filter(x=>!x.image),st=x=>keys.map(k=>x[k]).filter(Boolean).join(' · ');
  return (w.length?`<div class="phs ${cls||''}">${w.map(x=>card(l.id,x.image,x.name,st(x))).join('')}</div>`:'')
    +(rest.length?`<ul class="plain">${rest.map(x=>`<li><b data-notr>${esc(x.name)}</b>${st(x)?' — '+esc(st(x)):''}</li>`).join('')}</ul>`:'')||`<div class="note">${empty}</div>`;
}
const allPhotos=l=>{const rj=l.research_json||{};return [...(rj.project_cases||[]),...(rj.website_products||[])].filter(x=>x.image).map(x=>[x.image,x.name]).concat((rj.gallery||[]).map(g=>[g.file,'']));};

/* ① 客户搜寻：右侧紧凑看板（最近运行时间、找到的客户芯片、≥85自动背调规则、搜索计划与更多） */
function loadRunDet(id){
  if(!id||B.runDetLoad[id])return B.runDet[id];
  B.runDetLoad[id]=1;
  SAPI.api('/discovery/runs/'+id).then(x=>{B.runDet[id]=x;B.imgVer++;}).catch(()=>{});
  return B.runDet[id];
}
function pSrc(){
  const runs=B.runs||[],run=runs[0],live=runs.filter(r=>['queued','running'].includes(r.status)),busy=B.busy.src;
  const cfg=B.settings||{auto_research_enabled:true,auto_research_min_score:85};
  const det=run?loadRunDet(run.id):null,comps=(det&&det.companies)||[];
  const found=comps.filter(c=>c.lead_id&&(c.outcome==='new'||c.outcome==='existing'||c.legacy_status==='created')).slice(0,8);
  const chips=found.length?`<div class="run-chips">${found.map(x=>`<button class="run-chip" data-act="discViewResearch" data-v="${x.lead_id}" title="${esc(x.domain||'')}"><b>${esc(x.name)}</b><span class="mut">${x.outcome==='existing'?'已有':'新增'}</span></button>`).join('')}</div>`:'';
  const lastAt=run?(run.finished&&run.finished.local)||(run.started&&run.started.local)||fmtTime(run.finished_at||run.started_at):'—';
  const sum=run?`任务 #${run.id}（${esc(run.country||'—')}）：候选 ${run.candidates??run.verified_sites??0} · 新增 ${run.new??run.created_leads??0} · 已有 ${run.existing??run.skipped_duplicates??0}`:'暂无运行记录';
  const top=live.length?hero('run',`正在搜索：运行 #${live.map(r=>r.id).join('、#')}`,`各渠道查询与官网核验会实时更新；命中 ≥${cfg.auto_research_min_score} 分将自动背调。`,live.map(r=>btn(`查看运行 #${r.id}`,'agOpen','run:'+r.id,1)).join(''),1)
    :busy?hero('run',esc(busy),'','',1)
    :hero('idle','客户搜索 · 最近运行 '+lastAt,`${sum}${chips}${run&&run.error?'<br><span class="bad">'+esc(run.error)+'</span>':''}`,
      btn('打开客户搜索 Agent','agOpen','plans',1)+btn('新建计划','agOpen','plans:new')+(run?btn(`运行 #${run.id} 详情`,'agOpen','run:'+run.id):''));

  const need=B.leads.filter(l=>l.status!=='dropped'&&(!l.research_status||l.research_status==='pending'||l.research_status==='failed')).length;
  const autoRule=sec('自动背调规则',`<div class="rule-box">
    <label style="display:inline-flex;align-items:center;gap:5px"><input id="autoResEn" type="checkbox"${cfg.auto_research_enabled?' checked':''}> 评分 ≥</label>
    <input id="autoResMin" type="number" min="0" max="100" value="${cfg.auto_research_min_score}">
    <span>分自动深度背调并生成 PDF</span><span class="sp"></span>${sm('保存规则','discSaveSettings',null,1)}</div>`
    +(need?`<div class="frow"><span class="note" style="margin:0">当前还有 <b>${need}</b> 家待背调</span>${sm('全部立即背调','discResearchAll')}</div>`:''));

  const R=window.RC,rc=R?sec('企业深度背调',`<div class="agl"><button data-act="rcOpen" data-v="list"><b>未读背调 ${R.unread}</b>${tag(R.unread?'m':'u',R.unread?'有新报告':'没有新报告')}<small>初筛 ≥ ${cfg.auto_research_min_score} 分自动背调；报告审阅后确认入库广州 CRM</small></button></div>`):'';
  const plans=(B.campaigns||[]).filter(p=>!p.archived);
  const pl=sec(`搜索计划 <small>${plans.length} 个</small>`,plans.length?'<div class="agl">'+plans.map(p=>`<button data-act="agOpen" data-v="plans:${p.id}"><b data-notr>${esc(p.name)}</b>${tag(p.enabled?'f':'u',p.enabled?'启用':'暂停')}
    <small>${esc(p.rule_text||'')}${p.next_run?` · 下次 ${esc(p.next_run.local)} ${p.rule&&p.rule.timezone==='UTC'?'UTC':'当地'} / 北京 ${esc(p.next_run.bjt)}`:''}</small></button>`).join('')+'</div>':'<div class="note">还没有计划</div>');
  const rl=sec('最近的运行 <small>点击查看时间线与结果</small>',runs.length?'<div class="agl">'+runs.slice(0,5).map(r=>`<button data-act="agOpen" data-v="run:${r.id}"><b>运行 #${r.id} · <span data-notr>${esc(r.plan_name||'临时搜索')}</span></b>${AG_st(r.status)}
    <small>${esc(r.country||'')} · ${r.legacy?`新增 ${r.created_leads}（旧记录）`:`候选 ${r.candidates??0} · 新增 ${r.new??0} · 已有 ${r.existing??0}`}</small></button>`).join('')+'</div>':'<div class="note">还没有运行记录</div>');
  const more=`<details class="fold"><summary>批量导入（CSV） / 官网产品库（${B.catalog.length} 款）</summary>
    <div class="note">每行：公司名称,国家,官网,邮箱,电话,联系人</div>
    <textarea id="ds-csv" rows="2" placeholder="Lumina Co.,Vietnam,lumina.vn,sales@lumina.vn,+84901234567,Minh"></textarea>
    <div class="frow">${sm('导入并去重','discImportCsv')}${sm('重新同步产品库','discSyncCatalog')}</div></details>`;
  return [['src-hero',top],['src-rule',autoRule],...(rc?[['src-rc',rc]]:[]),['src-plans',pl],['src-runs',rl],['src-more',more]];
}
const AG_st=s=>window.AG?window.AG.st(s):esc(s);
/* 客户详情里的「发现历史」：从哪次搜索、哪个渠道、哪条来源发现了它，点开回到那次运行 */
function discHistory(l){
  const h=B.dhist[l.id];
  if(!B.dhistLoading[l.id]){B.dhistLoading[l.id]=1;SAPI.api(`/leads/${l.id}/discovery-history`).then(x=>{B.dhist[l.id]=x;B.imgVer++;}).catch(()=>{});}
  if(!h)return '';
  if(!h.sources.length&&!h.legacy_runs.length)return sec('发现历史','<div class="note">没有搜索记录（可能是手动录入或 CSV 导入）</div>');
  return sec(`发现历史 <small>首次 ${h.first_seen?esc(h.first_seen.local):'—'} · 最近 ${h.last_seen?esc(h.last_seen.local):'—'} · ${h.runs.length} 次运行</small>`,
    '<div class="agl">'+h.sources.map(s=>`<button data-act="agOpen" data-v="run:${s.run_id}:${s.id}"><b>运行 #${s.run_id} · ${esc(({web:'网页',linkedin:'LinkedIn',youtube:'YouTube'})[s.channel]||s.channel)}</b><small>${esc(s.at.local)} · ${esc(s.title||s.url)}</small></button>`).join('')
    +h.legacy_runs.map(r=>`<button data-act="agOpen" data-v="run:${r.run_id}"><b>运行 #${r.run_id}</b><small>${esc(r.note)}</small></button>`).join('')+'</div>');
}
/* 深度背调摘要：初筛分与分项、最新任务、最新报告（阅读状态是当前账号自己的） */
function rsBox(l){
  if(!B.rsLoading[l.id]){B.rsLoading[l.id]=1;SAPI.api(`/research/leads/${l.id}`).then(x=>{B.rs[l.id]=x;B.imgVer++;}).catch(()=>{});}
  const d=B.rs[l.id];if(!d)return '';const s=d.screening,t=(d.tasks||[])[0],r=d.report,R=window.RC;
  const items=s?s.breakdown_json.map(i=>`${esc(i.label)} ${i.points}/${i.max}${i.unknown?'（未知）':''}`).join(' · '):'';
  return `<div class="rcbox"><div class="ag-h" style="margin:0"><b>企业深度背调</b>${s?`<span class="tag tg-${s.score>=d.threshold?'f':'u'}">初筛 ${s.score} / 100</span>`:'<span class="tag tg-u">尚未初筛</span>'}<small class="mut">阈值 ${d.threshold}</small></div>
    ${items?`<div class="note" style="margin:3px 0">${items}</div>`:''}
    ${t?`<div>最新任务 #${t.id}：${R?R.t2(R.TASK,t.status):esc(t.status)} ${esc(t.reason||'')}</div>`:'<div class="mut">还没有背调任务（≥阈值自动建立，低于阈值可手动发起）</div>'}
    ${r?`<div>报告 v${r.version}：${R?R.t2(R.REC,r.recommendation):esc(r.recommendation)} ${r.read?'':tag('m','未读')} ${esc((r.conclusion||{}).reason||'')}</div>`:''}
    <div class="frow">${r?sm('打开背调报告','rcReport',r.id,1):''}${sm(r?'重新背调':'手动发起背调','rcStart',`${l.id}:${r?'rerun':'manual'}`)}${sm('重新初筛','rcRescore',l.id)}${sm('客户时间线','rcLead',l.id)}</div></div>`;
}
const backBar=()=>{const rb=window.RC&&window.RC.back;if(rb&&rb.reportId)return `<div class="agback">从背调报告过来<span class="sp"></span>${sm('← 返回报告','rcBack',null,1)}</div>`;const b=window.AG&&window.AG.back;return b?`<div class="agback">从运行 #${b.runId} 的结果过来<span class="sp"></span>${sm('← 返回这次运行','agBack',null,1)}</div>`:'';};

/* ② 深度背调：只放这位客户的背调报告 */
function report(l){
  const rj=l.research_json||{},cp=rj.company_profile||{},cv=rj.contacts_verified||{},opp=rj.artdon_opportunity||{},ex=rj.external_intel||{};
  const prods=rj.website_products||[],cases=rj.project_cases||[],matched=opp.matched_artdon_products||[];
  const socials=(cv.socials||[]).map(s=>`${esc(s.platform)} ${ext(s.url,'链接')}`).join(' · ');
  const rows=(a,f,empty,cols)=>a.length?a.map(f).join(''):`<tr><td colspan="${cols}" class="mut">${empty}</td></tr>`,gal=rj.gallery||[];
  const old=!('gallery' in rj)?'<div class="warnbox">这份背调是旧版生成的，没有实拍图。点击上方「重新背调」即可补上案例与产品照片。</div>':'';
  return old+sec(`项目案例实拍 <small>${cases.length} 项 · 图片取自客户官网</small>`,photoWall(l,cases,['sector','details'],'官网没有公开项目案例'))
    +sec(`产品实拍 <small>${prods.length} 项 · 图片取自客户官网</small>`,photoWall(l,prods,['category','highlights'],'官网没有直接列出产品','fit'))
    +(gal.length?sec(`官网其余实拍图 <small>${gal.length} 张</small>`,`<div class="phs small">${gal.map(g=>card(l.id,g.file,'',({project:'案例页',product:'产品页',home:'首页'})[g.kind]||'')).join('')}</div>`):'')
    +sec('联系方式与公司概况',`<dl class="kvg"><dt>官网</dt><dd>${ext(cv.website||l.domain)}</dd><dt>邮箱</dt><dd>${val((cv.emails||[]).join(', ')||l.email)}</dd>
      <dt>电话 / WhatsApp</dt><dd>${val((cv.phones||[]).concat(cv.whatsapp||[]).join(', ')||l.phone)}</dd><dt>客户类型</dt><dd>${val(cp.business_type)}</dd>
      <dt>地址 / 规模</dt><dd>${val([cp.headquarters_address,cp.scale_and_showrooms].filter(Boolean).join(' · '))}</dd><dt>品牌 / 决策人</dt><dd>${val([cp.brands_carried,cp.decision_makers].filter(Boolean).join(' · '))}</dd>
      <dt>社媒</dt><dd>${socials||none}</dd></dl>`)
    +sec('全网公开情报',`<ul style="margin:0 0 4px 18px;padding:0">${(ex.key_findings||[]).map(x=>`<li>${esc(x)}</li>`).join('')||'<li class="mut">暂无额外公开情报</li>'}</ul>${(ex.web_sources||[]).length?`<div class="note">来源：${ex.web_sources.slice(0,6).map(s=>ext(s.url,s.title||s.url)).join(' · ')}</div>`:''}`)
    +sec('可以推荐的 Artdon 产品',`<table class="t"><tr><th>产品</th><th>推荐理由</th><th></th></tr>${rows(matched,m=>`<tr><td><b>${esc(m.name)}</b></td><td>${esc(m.reason||'')}</td><td>${m.url?ext(m.url,'打开'):''}</td></tr>`,'暂无匹配记录',3)}</table>`);
}
function scoreBox(l){const rj=l.research_json||{},g=rj.fit_grade||'·';
  return `<div class="score"><span class="gr g-${g}" data-notr>${esc(g)}</span><div><b>匹配度 ${rj.fit_score||'—'} 分</b><small>${esc(rj.executive_summary||l.ai_note||'')}</small></div></div>`;}
const rsDone=l=>!!((B.rsStates||{})[String(l.id)]||{}).report_id;
function pEnr(l){
  const st=l.research_status||'pending',k='enr:'+l.id,rj=l.research_json||{},opp=rj.artdon_opportunity||{},cfg=B.settings||{auto_research_min_score:85};
  const tele=`<div class="tgrid"><div class="tstat"><label>触发规则</label><b>≥${cfg.auto_research_min_score}分自动</b></div><div class="tstat"><label>最近背调</label><b>${esc(fmtTime(l.researched_at))}</b></div><div class="tstat"><label>官网实拍图</label><b>${allPhotos(l).length} 张 + PDF</b></div></div>`;
  if(rsDone(l))return [['enr-back',backBar()],['enr-rs-'+l.id,rsBox(l)+tele],['enr-hist-'+l.id,discHistory(l)]];
  let top;
  if(st==='running'||B.busy[k])top=hero('run',`正在背调 ${esc(l.name)}`,'抓取官网产品页/案例页与实拍图 → Gemini 全网检索 → 生成 A4 PDF，完成后自动更新。','',1);
  else if(st==='done')top=hero('done','背调已完成',`${scoreBox(l)}${opp.pitch_angle?'<b>切入建议：</b>'+esc(opp.pitch_angle):''}`,
    (l.in_crm||l.status==='dropped'?'':btn('下一步：审阅入库 →','sel','crm',1))+btn('打开 A4 PDF','discOpenPdf',l.id)+btn('重新背调','discResearch',l.id));
  else if(st==='failed')top=hero('fail','背调失败','可能是官网无法访问或联网检索超时。',btn('重试背调','discResearch',l.id,1));
  else top=hero('rev','等待深度背调',`官网：${ext(l.domain)} · 背调后可审核入库。`,btn('开始深度背调','discResearch',l.id,1));
  return [['enr-back',backBar()],['enr-rs-'+l.id,rsBox(l)],['enr-hero-'+l.id,top+tele],['enr-hist-'+l.id,discHistory(l)],['enr-rep-'+l.id,st==='done'?memo('rep',[l,B.imgVer],()=>report(l)):'']];
}

/* ③ 负责人审阅入库：背调摘要 + 广州正式 CRM 同步状态（归属 SUKIE） */
function pCrm(l){
  const gzSt=l.gz_sync_status||'none',gzLbl=gzSt==='synced'?`已同步 ${l.gz_customer_code}`:gzSt==='linked_existing'?`已有去重关联 ${l.gz_customer_code}`:gzSt==='pending'?'排队写入广州…':gzSt==='failed'?'同步失败':'待入库后同步';
  const tele=`<div class="tgrid"><div class="tstat"><label>目标 CRM</label><b>广州 · ${esc(l.gz_owner_name||'SUKIE')}</b></div><div class="tstat"><label>同步状态</label><b>${esc(gzLbl)}</b></div><div class="tstat"><label>广州编号</label><b data-notr>${esc(l.gz_customer_code||'—')}</b></div></div>`;
  const ns=(B.rsStates||{})[String(l.id)];
  if(ns&&ns.report_id&&!l.in_crm&&l.status!=='dropped'){
    const ask=B.ui.dropAsk===l.id;
    const top=hero('rev','先看背调报告，再决定是否入库（同步广州 SUKIE）','入库确认后将自动去重写入广州正式 CRM（归属 SUKIE），不会发信、也不会建立外联任务。',
      btn('打开背调报告','rcReport',ns.report_id,1)+btn('入库 CRM（按最新报告）','rcOne',`${l.id}:${ns.report_id}:onboard`)+(ask?`<button class="warn" data-act="discDrop" data-v="${l.id}">确认不跟进</button>`+btn('取消','discDropAsk',''):btn('不跟进','discDropAsk',l.id)));
    return [['crm-back',backBar()],['crm-rs-'+l.id,rsBox(l)],['crm-rv-'+l.id,top+tele],['crm-hist-'+l.id,discHistory(l)]];
  }
  const st=rsDone(l)?'done':(l.research_status||'pending'),rj=l.research_json||{},cv=rj.contacts_verified||{},unk=(rj.artdon_opportunity||{}).risks_and_unknowns||[],ask=B.ui.dropAsk===l.id;
  let top;
  if(B.busy['crm:'+l.id])top=hero('run',esc(B.busy['crm:'+l.id]),'','',1);
  else if(l.status==='dropped')top=hero('idle','已标记为不跟进','这位客户不会进入广州 CRM，也不会收到开发信。');
  else if(l.in_crm){
    const syncActs=btn('下一步：营销触达 →','sel','out',1)+(gzSt==='failed'||gzSt==='none'||gzSt==='pending'?btn('立即重推广州 CRM','realSyncGz',l.id):'');
    top=hero(gzSt==='failed'?'fail':'done',gzSt==='synced'?`已入库并同步至广州 CRM（${l.gz_customer_code}）`:gzSt==='linked_existing'?`已关联广州已有客户（${l.gz_customer_code}）`:'已入库 CRM',
      gzSt==='failed'?`<span class="bad">${esc(l.gz_sync_error||'广州同步异常')}</span>`:`默认归属人：<b>${esc(l.gz_owner_name||'SUKIE')}</b> · 自动按域名/名称/邮箱去重`,syncActs);
  }
  else if(st!=='done')top=hero('idle','需要先完成深度背调','看过背调报告后才能决定是否入库。',btn('去背调','sel','enr',1));
  else top=hero('rev','请审阅后决定是否入库（同步广州 SUKIE）','确认后自动写入广州正式 CRM（已有客户自动去重关联）。',
    btn('确认入库 + AI 写开发信','discOnboardDraft',l.id,1)+btn('仅入库（同步广州）','realLeadOk',l.id)+(ask?`<button class="warn" data-act="discDrop" data-v="${l.id}">确认不跟进</button>`+btn('取消','discDropAsk',''):btn('不跟进','discDropAsk',l.id)));
  if(st!=='done')return [['crm-back',backBar()],['crm-rs-'+l.id,rsBox(l)],['crm-hero-'+l.id,top+tele],['crm-hist-'+l.id,discHistory(l)]];
  const chk=[['官网',cv.website||l.domain],['邮箱',(cv.emails||[])[0]||l.email],['电话',(cv.phones||[])[0]||l.phone]];
  const ph=allPhotos(l).slice(0,8);
  const body=sec('审阅要点',scoreBox(l))
    +(ph.length?sec(`一眼看客户 <small>案例与产品实拍</small>`,`<div class="phs small">${ph.map(p=>card(l.id,p[0],p[1],'')).join('')}</div>`):'')
    +sec('联系方式核验',`<ul class="chk ok">${chk.filter(c=>c[1]).map(c=>`<li>${c[0]}：<span data-notr>${esc(c[1])}</span></li>`).join('')}</ul><ul class="chk" style="margin-top:3px">${chk.filter(c=>!c[1]).map(c=>`<li>${c[0]}未查到，入库后需人工补充</li>`).join('')}</ul>`)
    +(unk.length?sec('仍需人工核实',`<ul class="chk">${unk.map(u=>`<li>${esc(u)}</li>`).join('')}</ul>`):'')
    +`<div class="frow">${sm('查看完整背调报告','sel','enr')}${sm('打开 A4 PDF','discOpenPdf',l.id)}</div>`;
  return [['crm-back',backBar()],['crm-rs-'+l.id,rsBox(l)],['crm-hero-'+l.id,top+tele],['crm-body-'+l.id,body],['crm-hist-'+l.id,discHistory(l)]];
}

/* ④ 营销触达：只放这位客户的开发信 */
function loadDraft(l){
  const key=`${l.touch_count}|${l.draft_status}`,d=B.draft[l.id];
  if(d&&(d.key===key||d.loading))return d;
  const nd=B.draft[l.id]={key,loading:true,touches:(d&&d.touches)||[],matched:(d&&d.matched)||[]};
  api(`/leads/${l.id}`).then(r=>{nd.touches=r.touches||[];nd.loading=false;}).catch(e=>{nd.loading=false;nd.err=e.message;});
  return nd;
}
function pOut(l){
  const k='out:'+l.id,has=(l.touch_count||0)>0,d=has?loadDraft(l):null,t0=d&&d.touches[0],edit=B.ui.edit===l.id&&t0;
  let top;
  if(B.busy[k])top=hero('run',esc(B.busy[k]),/写/.test(B.busy[k])?'正在按客户的官网与项目案例匹配 Artdon 产品，生成图文开发信，约 10–20 秒。':'','',1);
  else if(l.status==='dropped')top=hero('idle','这位客户已标记为不跟进','');
  else if(!l.in_crm)top=hero('idle','客户还没有入库','确认入库后才会起草开发信。',btn('去审阅入库','sel','crm',1));
  else if(!has)top=hero('rev','还没有开发信','AI 会根据背调报告和官网产品库起草，起草后由你审批。',btn('让 AI 写开发信','discDraft',l.id,1));
  else if(edit)top=hero('rev','正在编辑文案','保存后按客户时区排程发送。',btn('保存并批准排程','discApproveEdited',l.id,1)+btn('放弃修改','discToggleEdit',l.id));
  else if(l.draft_status==='scheduled')top=hero('wait','已批准，按客户时区排程',t0?'第一封：'+esc(fmtLocal(t0.scheduled_utc,l.tz_offset)):'',btn('重新生成','discDraft',l.id));
  else top=hero('rev','开发信等你审批','批准之前不会发出任何邮件。',btn('批准并排程','discApproveOut',l.id,1)+btn('编辑文案','discToggleEdit',l.id)+btn('重新生成','discDraft',l.id));
  if(!has||B.busy[k])return [['out-hero-'+l.id,top]];
  if(!t0)return [['out-hero-'+l.id,top],['out-load',`<div class="note">${d.err?'<span class="bad">'+esc(d.err)+'</span>':'正在读取开发信…'}</div>`]];
  const teleOut=`<div class="tgrid"><div class="tstat"><label>收件邮箱</label><b data-notr>${esc(l.email||'未查到')}</b></div><div class="tstat"><label>触发排程</label><b>${d.touches.length} 封（按时区）</b></div><div class="tstat"><label>状态</label><b>${l.draft_status==='scheduled'?'已排程':'待审批'}</b></div></div>`;
  const mail=memo('mail',[t0,edit,l.email],()=>edit
    ?sec('编辑第一封开发信',`<div class="fgrid"><label class="full">邮件主题<input id="dp-sub" value="${esc(t0.subject)}"></label><label class="full">正文<textarea id="dp-body" rows="14">${esc(t0.body)}</textarea></label></div><div class="note">保存后改用这份文字版正文发送。</div>`)
    :sec('第一封开发信预览',`<div class="mailhd"><div><span class="dim">发件人</span> <span data-notr>Artdon Lighting Sales Team &lt;sales@artdonlighting.com&gt;</span></div>
        <div><span class="dim">收件人</span> <span data-notr>${esc(l.name)}${l.email?' &lt;'+esc(l.email)+'&gt;':''}</span> ${l.email?'':tag('x','没有邮箱，无法发送')}</div><div class="sub" data-notr>${esc(t0.subject)}</div></div>`
      +(t0.html_body?`<iframe class="mailfr" sandbox="allow-popups allow-popups-to-escape-sandbox" srcdoc="${esc(t0.html_body)}" title="开发信预览"></iframe>`:`<div class="mailtx" data-notr>${esc(t0.body)}</div>`),
      t0.html_body?sm('在新窗口打开','discPopEmail',l.id):''));
  const plan=memo('plan',[d.touches,l.tz_offset,d.matched],()=>sec('触达计划',`<div class="tl">${d.touches.map((t,i)=>`<div><i>${i+1}</i><span data-notr>${esc(t.subject||'')}</span><small class="mut">${esc(fmtLocal(t.scheduled_utc,l.tz_offset))}</small>${tag(t.status==='scheduled'?'f':t.status==='sent'?'m':'i',t.status==='scheduled'?'已排程':t.status==='sent'?'已发送':'待审批')}</div>`).join('')}</div>`)
    +(d.matched.length?sec('信中引用的 Artdon 产品',d.matched.map(m=>ext(m.url,m.name)).join(' · ')):''));
  return [['out-hero-'+l.id,top+teleOut],['out-mail-'+l.id+(edit?'e':''),mail],['out-plan-'+l.id,plan]];
}

/* 节点工作区入口：返回 [[key, html], …]；返回 null 表示这个节点用通用的工作区 */
SAPI.panel=function(id,c){
  if(id==='src')return pSrc();
  const l=c.f&&c.f.realLead;
  if(!l||!l.id)return id==='enr'||id==='crm'||id==='out'?[['empty',hero('idle','还没有客户','先到「客户搜寻」找客户。',btn('去找客户','findOpen',null,1))]]:null;
  return id==='enr'?pEnr(l):id==='crm'?pCrm(l):id==='out'?pOut(l):null;
};
})();
