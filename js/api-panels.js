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
const allPhotos=l=>{const rj=l.research_json||{};return [...(rj.project_cases||[]),...(rj.website_products||[])].filter(x=>x.image).map(x=>[x.image,x.name]).concat((rj.gallery||[]).map(g=>[g.file,''])).concat(((rj.streetview||{}).photos||[]).map(p=>[p.file,p.label||'']));};

/* 折叠分区（js/pfold.js）；没有加载时退回普通分区 */
const fold=(k,title,sum,body,def)=>typeof PFOLD!=='undefined'?PFOLD.fold(k,title,sum,body,def):sec(title,typeof body==='function'?body():body);
const pfv=()=>typeof PFOLD!=='undefined'?PFOLD.ver:0;
const meta=parts=>`<div class="pmeta">${parts.filter(Boolean).join('<i>·</i>')}</div>`;

/* ① 客户搜寻：顶部只放最近一次运行与下一步；规则、计划、运行记录、导入都收进可折叠分区 */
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
  const found=comps.filter(c=>c.lead_id&&(c.outcome==='new'||c.outcome==='existing'||c.legacy_status==='created'));
  const chips=found.length?`<div class="run-chips">${found.slice(0,4).map(x=>`<button class="run-chip" data-act="discViewResearch" data-v="${x.lead_id}" title="${esc(x.domain||'')}"><b>${esc(x.name)}</b><span class="mut">${x.outcome==='existing'?'已有':'新增'}</span></button>`).join('')}${found.length>4?`<button class="run-chip" data-act="agOpen" data-v="run:${run.id}">+${found.length-4}</button>`:''}</div>`:'';
  const lastAt=run?(run.finished&&(run.finished.bjt||run.finished.local))||(run.started&&(run.started.bjt||run.started.local))||fmtTime(run.finished_at||run.started_at):'—';
  const sum=run?meta([`#${run.id} ${esc(run.country||'—')}`,`候选 ${run.candidates??run.verified_sites??0}`,`新增 <b>${run.new??run.created_leads??0}</b>`,`已有 ${run.existing??run.skipped_duplicates??0}`]):'暂无运行记录';
  const top=live.length?hero('run',`正在搜索：运行 #${live.map(r=>r.id).join('、#')}`,`各渠道查询与官网核验会实时更新；命中 ≥${cfg.auto_research_min_score} 分将自动背调。`,live.map(r=>btn(`查看运行 #${r.id}`,'agOpen','run:'+r.id,1)).join(''),1)
    :busy?hero('run',esc(busy),'','',1)
    :hero('idle','最近运行 · '+lastAt,`${sum}${chips}${run&&run.error?'<span class="bad">'+esc(run.error)+'</span>':''}`,
      btn('打开客户搜索 Agent','agOpen','plans',1)+btn('🎯 指定查公司','dsOpen','target')+btn('新建计划','agOpen','plans:new')+(run?btn('运行详情','agOpen','run:'+run.id):''));
  /* 两个最常用的入口：未读背调报告、待背调客户 */
  const need=B.leads.filter(l=>l.status!=='dropped'&&(!l.research_status||l.research_status==='pending'||l.research_status==='failed')).length,R=window.RC;
  const quick=`<div class="pquick">${R?`<button data-act="rcOpen" data-v="list"${R.unread?' class="hot"':''}><span>未读背调</span><b>${R.unread}</b></button>`:''}<button data-act="discResearchAll"${need?'':' disabled'} title="${need?'为全部待背调客户立即开始背调':'没有待背调客户'}"><span>待背调</span><b>${need}</b>${need?'<em>全部开始</em>':''}</button></div>`;
  const rule=fold('src-rule','自动背调规则',cfg.auto_research_enabled?`评分 ≥ ${cfg.auto_research_min_score} 分自动背调`:'已关闭',`<div class="rule-box">
    <label style="display:inline-flex;align-items:center;gap:5px"><input id="autoResEn" type="checkbox"${cfg.auto_research_enabled?' checked':''}> 评分 ≥</label>
    <input id="autoResMin" type="number" min="0" max="100" value="${cfg.auto_research_min_score}">
    <span>分自动深度背调并生成 PDF</span><span class="sp"></span>${sm('保存规则','discSaveSettings',null,1)}</div>`,false);
  const plans=(B.campaigns||[]).filter(p=>!p.archived),on=plans.filter(p=>p.enabled),nx=on.map(p=>p.next_run&&p.next_run.bjt).filter(Boolean).sort()[0];
  const pl=fold('src-plans','搜索计划',plans.length?`${plans.length} 个 · ${on.length} 个启用${nx?` · 下次 ${esc(nx.slice(5))} 北京`:''}`:'还没有计划',
    ()=>plans.length?'<div class="agl">'+plans.map(p=>`<button data-act="agOpen" data-v="plans:${p.id}"><b data-notr>${esc(p.name)}</b>${tag(p.enabled?'f':'u',p.enabled?'启用':'暂停')}
      <small>${esc(p.rule_text||'')}${p.next_run?` · 下次 北京 ${esc(p.next_run.bjt)}`:''}</small></button>`).join('')+'</div>'+`<div class="frow">${sm('＋ 新建计划','agOpen','plans:new')}</div>`:`<div class="frow">${sm('＋ 新建计划','agOpen','plans:new',1)}</div>`,false);
  const r0=runs[0];
  const rl=fold('src-runs','最近的运行',runs.length?`${runs.length} 次 · 最近 #${r0.id} ${esc(r0.country||'')}`:'还没有运行记录',
    ()=>runs.length?'<div class="agl">'+runs.slice(0,5).map(r=>`<button data-act="agOpen" data-v="run:${r.id}"><b>运行 #${r.id} · <span data-notr>${esc(r.plan_name||'临时搜索')}</span></b>${AG_st(r.status)}
      <small>${esc(r.country||'')} · ${r.legacy?`新增 ${r.created_leads}（旧记录）`:`候选 ${r.candidates??0} · 新增 ${r.new??0} · 已有 ${r.existing??0}`}</small></button>`).join('')+'</div>':'',false);
  const more=fold('src-more','批量导入 / 官网产品库',`产品库 ${B.catalog.length} 款`,`<div class="note">每行：公司名称,国家,官网,邮箱,电话,联系人</div>
    <textarea id="ds-csv" rows="2" placeholder="Lumina Co.,Vietnam,lumina.vn,sales@lumina.vn,+84901234567,Minh"></textarea>
    <div class="frow">${sm('导入并去重','discImportCsv')}${sm('重新同步产品库','discSyncCatalog')}</div>`,false);
  return [['src-hero',top+quick],['src-folds',rule+pl+rl+more]];
}
const AG_st=s=>window.AG?window.AG.st(s):esc(s);
/* 客户详情里的「发现历史」：从哪次搜索、哪个渠道、哪条来源发现了它，点开回到那次运行 */
function discHistory(l){
  const h=B.dhist[l.id];
  if(!B.dhistLoading[l.id]){B.dhistLoading[l.id]=1;SAPI.api(`/leads/${l.id}/discovery-history`).then(x=>{B.dhist[l.id]=x;B.imgVer++;}).catch(()=>{});}
  if(!h)return '';
  if(!h.sources.length&&!h.legacy_runs.length)return fold('hist','发现历史','手动录入或 CSV 导入','<div class="note">没有搜索记录（可能是手动录入或 CSV 导入）</div>',false);
  return fold('hist','发现历史',`首次 ${h.first_seen?esc(h.first_seen.local):'—'} · ${h.runs.length} 次运行`,
    '<div class="agl">'+h.sources.map(s=>`<button data-act="agOpen" data-v="run:${s.run_id}:${s.id}"><b>运行 #${s.run_id} · ${esc(({web:'网页',linkedin:'LinkedIn',youtube:'YouTube'})[s.channel]||s.channel)}</b><small>${esc(s.at.local)} · ${esc(s.title||s.url)}</small></button>`).join('')
    +h.legacy_runs.map(r=>`<button data-act="agOpen" data-v="run:${r.run_id}"><b>运行 #${r.run_id}</b><small>${esc(r.note)}</small></button>`).join('')+'</div>',false);
}
/* 深度背调摘要：初筛分与分项、最新任务、最新报告（阅读状态是当前账号自己的）。默认收起，只露一句摘要 */
function rsData(l){if(!B.rsLoading[l.id]){B.rsLoading[l.id]=1;SAPI.api(`/research/leads/${l.id}`).then(x=>{B.rs[l.id]=x;B.imgVer++;}).catch(()=>{});}return B.rs[l.id];}
function rsBox(l){
  const d=rsData(l);if(!d)return '';const s=d.screening,t=(d.tasks||[])[0],r=d.report,R=window.RC;
  const sum=[s?`初筛 <b>${s.score}</b>/100`:'尚未初筛',`阈值 ${d.threshold}`,r?`报告 v${r.version}${r.read?'':' · 未读'}`:t?`任务 ${R?R.t2(R.TASK,t.status):esc(t.status)}`:'还没有背调任务'].join(' · ');
  return fold('rs','企业深度背调',sum,()=>`${s?`<div class="rs-items">${s.breakdown_json.map(i=>`<span class="${i.unknown?'unk':''}">${esc(i.label)} <b>${i.points}/${i.max}</b>${i.unknown?' 未知':''}</span>`).join('')}</div>`:''}
    ${t?`<div class="note">最新任务 #${t.id}：${R?R.t2(R.TASK,t.status):esc(t.status)} ${esc(t.reason||'')}</div>`:'<div class="note">还没有背调任务（≥阈值自动建立，低于阈值可手动发起）</div>'}
    ${r?`<div class="note">报告 v${r.version}：${R?R.t2(R.REC,r.recommendation):esc(r.recommendation)} ${r.read?'':tag('m','未读')} ${esc((r.conclusion||{}).reason||'')}</div>`:''}
    <div class="frow">${r?sm('打开背调报告','rcReport',r.id,1):''}${sm(r?'重新背调':'手动发起背调','rcStart',`${l.id}:${r?'rerun':'manual'}`)}${sm('重新初筛','rcRescore',l.id)}${sm('客户时间线','rcLead',l.id)}</div>`,false);
}
const backBar=()=>{const rb=window.RC&&window.RC.back;if(rb&&rb.reportId)return `<div class="agback">从背调报告过来<span class="sp"></span>${sm('← 返回报告','rcBack',null,1)}</div>`;const b=window.AG&&window.AG.back;return b?`<div class="agback">从运行 #${b.runId} 的结果过来<span class="sp"></span>${sm('← 返回这次运行','agBack',null,1)}</div>`:'';};

/* ② 深度背调：Google 街景 + 展厅实拍 + 官网产品/案例分区折叠 */
function streetviewFold(l,prefix){
  const sv=(l.research_json||{}).streetview||{},ph=sv.photos||[];
  const sum=ph.length?`${ph.length} 张${sv.pano_date?' · '+esc(sv.pano_date):''}${sv.rating!=null?' · '+sv.rating+'★':''}`:(sv.status==='no_key'?'未配置 Google Maps Key':'点击抓取街景与展厅图');
  return fold(prefix+'-sv','Google 街景与展厅实景',sum,()=>{
    const info=[sv.place_name?`<b>${esc(sv.place_name)}</b>`:'',sv.branch_count>1?`共 ${sv.branch_count} 处门店`:'',sv.formatted_address?esc(sv.formatted_address):'',sv.rating!=null?`评分 ${sv.rating}★（${sv.user_rating_count||0}）`:'',sv.pano_date?`街景 ${esc(sv.pano_date)}`:''].filter(Boolean).join(' · ');
    const pics=ph.length?`<div class="phs small">${ph.map(p=>card(l.id,p.file,p.label||'',p.date||'')).join('')}</div>`:`<div class="note">${esc(sv.error||'暂未抓取 Google 街景/展厅实拍图')}</div>`;
    const revs=(sv.reviews||[]).slice(0,2).map(r=>`<li><b>${esc(r.author)}</b>（${r.rating||'-'}★）：${esc(r.text)}</li>`).join('');
    const acts=`<div class="frow plinks">${sm(ph.length?'刷新街景':'抓取 Google 街景与展厅图','discStreetview',l.id,!ph.length)}${sv.streetview_url?ext(sv.streetview_url,'打开 Google 街景 ↗'):''}${sv.maps_url?ext(sv.maps_url,'Google Maps ↗'):''}</div>`;
    return (info?`<div class="note" style="margin-bottom:6px">${info}</div>`:'')+pics+(revs?`<ul style="margin:6px 0 4px 16px;padding:0;font-size:11.5px">${revs}</ul>`:'')+acts;
  },true);
}
function socialIntelFold(l,prefix){
  const rj=l.research_json||{},si=rj.social_intel||{},fi=rj.free_intel||{},profs=si.profiles||{},hCts=(si.hunter&&si.hunter.contacts)||[],ap=si.apollo||{},yt=si.youtube||{};
  const reg=fi.registry||{},dh=fi.domain_health||{},pdfc=fi.pdf_catalog||{};
  const nProf=['linkedin','instagram','youtube','facebook','twitter'].filter(k=>profs[k]).length,has=!!(si.fetched_at||fi.fetched_at);
  const sum=has?`社媒 ${nProf} 个 · 决策人 ${hCts.length} 条${dh.age_years!=null?' · 域名 '+dh.age_years+'年':''}${reg.legal_rep?' · '+esc(reg.legal_rep):''}`:'点击补查工商 / 目录 / 社媒 / 决策人';
  return fold(prefix+'-si','工商、PDF目录、社媒与决策人',sum,()=>{
    const links=[['linkedin','LinkedIn'],['instagram','Instagram'],['youtube','YouTube'],['facebook','Facebook'],['twitter','X']].filter(([k])=>profs[k]).map(([k,lb])=>ext(profs[k],lb))
      .concat((yt.videos||[]).slice(0,2).map(v=>ext(v.url,'▶ '+(v.title||'视频').slice(0,18)))).join(' · ');
    const fiRows=[
      reg.legal_rep||reg.reg_id?`<dt>工商 / 法人</dt><dd>${esc([reg.legal_rep&&'法人 '+reg.legal_rep,reg.reg_id&&'税号 '+reg.reg_id,reg.reg_status].filter(Boolean).join(' · '))}</dd>`:'',
      dh.age_years!=null||dh.mail_provider?`<dt>域名 / 邮箱</dt><dd>${esc([dh.age_years!=null?`建站 ${dh.age_years} 年 (${dh.registered_at})`:'',dh.mail_provider].filter(Boolean).join(' · '))}</dd>`:'',
      (pdfc.pdfs&&pdfc.pdfs.length)?`<dt>官网 PDF 配置</dt><dd>${esc([...(pdfc.chips||[]),...(pdfc.drivers||[]),...(pdfc.controls||[])].slice(0,6).join(' / ')||'已解析 '+pdfc.pdfs.length+' 份目录')}</dd>`:'',
      (fi.hiring&&fi.hiring.length)||(fi.project_signals&&fi.project_signals.length)?`<dt>招聘 / 项目</dt><dd>${esc([...(fi.hiring||[]).slice(0,2),...(fi.project_signals||[]).slice(0,2)].join('；'))}</dd>`:'',
    ].filter(Boolean).join('');
    const dmRows=hCts.slice(0,4).map(c=>`<tr><td><b>${esc(c.name||'未署名')}</b></td><td>${esc(c.position||c.department||'—')}</td><td><code>${esc(c.email||'')}</code></td><td>${c.confidence||0}%</td></tr>`).join('');
    const dmTbl=dmRows?`<table class="t" style="margin:6px 0"><tr><th>姓名</th><th>职务</th><th>邮箱</th><th>可信度</th></tr>${dmRows}</table>`
      :`<div class="note">${esc((si.hunter&&si.hunter.note)||'暂未查到实名决策人邮箱（点击下方按钮补查）')}</div>`;
    const acts=`<div class="frow plinks">${sm(has?'刷新工商/目录/决策人':'补查工商、目录与决策人','discSocialIntel',l.id,!has)}</div>`;
    return (fiRows?`<dl class="kvg">${fiRows}</dl>`:'')+(links?`<div class="note" style="margin:6px 0">社媒与视频：${links}</div>`:'')+dmTbl+acts;
  },false);
}
function report(l){
  const rj=l.research_json||{},cp=rj.company_profile||{},cv=rj.contacts_verified||{},opp=rj.artdon_opportunity||{},ex=rj.external_intel||{};
  const prods=rj.website_products||[],cases=rj.project_cases||[],matched=opp.matched_artdon_products||[],gal=rj.gallery||[],kf=ex.key_findings||[];
  const socials=(cv.socials||[]).map(s=>`${esc(s.platform)} ${ext(s.url,'链接')}`).join(' · ');
  const old=!('gallery' in rj)?'<div class="warnbox">这份背调是旧版生成的，没有实拍图。点击「重新背调」即可补上案例与产品照片。</div>':'';
  const has=v=>v?'✓':'✗',em=(cv.emails||[]).join(', ')||l.email,ph=(cv.phones||[]).concat(cv.whatsapp||[]).join(', ')||l.phone;
  return old+streetviewFold(l,'enr')+socialIntelFold(l,'enr')
    +fold('enr-cases','项目案例实拍',`${cases.length} 项 · 图片取自客户官网`,()=>photoWall(l,cases,['sector','details'],'官网没有公开项目案例'),false)
    +fold('enr-prods','产品实拍',`${prods.length} 项`,()=>photoWall(l,prods,['category','highlights'],'官网没有直接列出产品','fit'),false)
    +(gal.length?fold('enr-gal','官网其余实拍图',`${gal.length} 张`,()=>`<div class="phs small">${gal.map(g=>card(l.id,g.file,'',({project:'案例页',product:'产品页',home:'首页'})[g.kind]||'')).join('')}</div>`,false):'')
    +fold('enr-contact','联系方式与公司概况',`官网 ${has(cv.website||l.domain)} · 邮箱 ${has(em)} · 电话 ${has(ph)}${cp.business_type?' · '+esc(cp.business_type):''}`,()=>`<dl class="kvg"><dt>官网</dt><dd>${ext(cv.website||l.domain)}</dd><dt>邮箱</dt><dd>${val(em)}</dd>
      <dt>电话 / WhatsApp</dt><dd>${val(ph)}</dd><dt>客户类型</dt><dd>${val(cp.business_type)}</dd>
      <dt>地址 / 规模</dt><dd>${val([cp.headquarters_address,cp.scale_and_showrooms].filter(Boolean).join(' · '))}</dd><dt>品牌 / 决策人</dt><dd>${val([cp.brands_carried,cp.decision_makers].filter(Boolean).join(' · '))}</dd>
      <dt>社媒</dt><dd>${socials||none}</dd></dl>`,false)
    +fold('enr-intel','全网公开情报',kf.length?`${kf.length} 条`:'暂无',()=>`<ul style="margin:0 0 4px 18px;padding:0">${kf.map(x=>`<li>${esc(x)}</li>`).join('')||'<li class="mut">暂无额外公开情报</li>'}</ul>${(ex.web_sources||[]).length?`<div class="note">来源：${ex.web_sources.slice(0,6).map(s=>ext(s.url,s.title||s.url)).join(' · ')}</div>`:''}`,false)
    +fold('enr-match','可以推荐的 Artdon 产品',matched.length?`${matched.length} 款 · ${matched.slice(0,2).map(m=>esc(m.name)).join('、')}`:'暂无匹配',()=>`<table class="t"><tr><th>产品</th><th>推荐理由</th><th></th></tr>${matched.length?matched.map(m=>`<tr><td><b>${esc(m.name)}</b></td><td>${esc(m.reason||'')}</td><td>${m.url?ext(m.url,'打开'):''}</td></tr>`).join(''):'<tr><td colspan="3" class="mut">暂无匹配记录</td></tr>'}</table>`,false);
}
/* 匹配度：分数 + 一句话结论，默认 3 行，点一下看全文 */
function scoreBox(l){const rj=l.research_json||{},gl=l.customer_level||'',g=gl||rj.fit_grade||'·',full=typeof PFOLD!=='undefined'&&PFOLD.isOpen('sumfull',false);
  return `<div class="score${full?' full':''}" data-act="pfToggle" data-v="sumfull" title="${full?'收起':'展开全文'}"><span class="gr ${gl?'pl-'+gl:'g-'+g}" data-notr>${esc(gl?gzLevelShort(gl):g)}</span><div><b>匹配度 ${rj.fit_score||'—'} 分</b><small>${esc(rj.executive_summary||l.ai_note||'')}</small></div></div>`;}
const rsDone=l=>!!((B.rsStates||{})[String(l.id)]||{}).report_id;
function activeResearchLeads(){
  return (B.leads||[]).filter(x=>{
    const rs=((B.rsStates||{})[String(x.id)]||{}).task_status;
    return x.research_status==='running'||!!B.busy['enr:'+x.id]||!!(B.enrLive&&B.enrLive[String(x.id)])||rs==='running'||rs==='queued';
  });
}
function fmtElapsed(live){
  if(live&&typeof live.elapsed_sec==='number'&&live.elapsed_sec>=0)return `${live.elapsed_sec}s`;
  const t=live&&live.started_at?Date.parse(live.started_at):0;
  return t?`${Math.max(0,Math.floor((Date.now()-t)/1000))}s`:'';
}
function enrLiveStrip(curLead){
  const list=activeResearchLeads();if(!list.length)return '';
  const onCur=list.some(x=>curLead&&x.id===curLead.id);
  return `<div class="enr-q"><div class="enr-q-hd"><span class="enr-dot"></span><b>正在背调中（${list.length} 家）</b><small class="mut">${onCur?'点击切换追踪其他客户':'点击立即追踪对应客户'}</small></div>
    <div class="enr-q-list">${list.map(x=>{
      const lv=(B.enrLive&&B.enrLive[String(x.id)])||null,pct=lv&&typeof lv.pct==='number'?lv.pct:null,el=fmtElapsed(lv);
      const stTxt=lv?`${lv.step||1}/${lv.total_steps||6} · ${lv.stage_short||'背调中'}`:'背调运行中';
      return `<button class="enr-q-it${curLead&&x.id===curLead.id?' on':''}" data-act="discViewResearch" data-v="${x.id}">
        <span class="enr-q-nm" data-notr>${esc(x.name)}</span>
        <span class="enr-q-st">${esc(stTxt)}${pct!=null?` <b>${pct}%</b>`:''}${el?` <small>${el}</small>`:''}</span>
      </button>`;
    }).join('')}</div></div>`;
}
function pEnr(l){
  const st=l.research_status||'pending',k='enr:'+l.id,rj=l.research_json||{},opp=rj.artdon_opportunity||{},ns=(B.rsStates||{})[String(l.id)]||{};
  const live=(B.enrLive&&B.enrLive[String(l.id)])||null,strip=['enr-live-q',enrLiveStrip(l)];
  const m=meta([l.researched_at?'最近背调 '+esc(fmtTime(l.researched_at)):'',allPhotos(l).length?`实景与产品图 ${allPhotos(l).length} 张 + PDF`:'']);
  if(rsDone(l)&&!live&&st!=='running'&&!B.busy[k]){const d=rsData(l),r=d&&d.report,R=window.RC;
    const top=hero('done',`背调报告${r?' v'+r.version:''}已生成${r&&!r.read?' · 未读':''}`,(rj.fit_score?scoreBox(l):'')+(r?`<div>${R?R.t2(R.REC,r.recommendation):esc(r.recommendation)} ${esc((r.conclusion||{}).reason||'')}</div>`:'')+m,
      btn('打开背调报告','rcReport',ns.report_id,1)+(l.in_crm||l.status==='dropped'?'':btn('下一步：审阅入库 →','sel','crm'))+btn('重新背调','rcStart',`${l.id}:rerun`));
    return [['enr-back',backBar()],strip,['enr-hero-'+l.id,top],['enr-fold-'+l.id,rsBox(l)+discHistory(l)]];}
  let top;
  if(st==='running'||B.busy[k]||live){
    const pct=live&&typeof live.pct==='number'?Math.max(4,Math.min(99,live.pct)):null,el=fmtElapsed(live);
    const stepMeta=live?`步骤 ${live.step||1}/${live.total_steps||6} · ${esc(live.stage_short||'背调中')}${pct!=null?` · ${pct}%`:''}${el?` · 已耗时 ${el}`:''}`:'实时同步中…';
    const desc=`<div class="enr-meta">${stepMeta}</div><div>${esc((live&&live.stage)||'抓取官网产品页/案例页与实拍图 → Gemini 全网检索 → 生成 A4 PDF，完成后自动更新。')}</div>`
      +(pct!=null?`<div class="enr-pb"><i style="width:${pct}%"></i></div>`:'');
    const evs=(B.events||[]).filter(e=>e.entity_type==='research'&&(String(e.entity_id)===String(l.id)||(l.name&&(e.message||'').includes(l.name)))).slice(0,3);
    const evHtml=evs.length?`<ul class="enr-evs">${evs.map(e=>`<li>${esc(e.message)}</li>`).join('')}</ul>`:'';
    top=hero('run',`正在背调 ${esc(l.name)}`,desc+evHtml,'',pct==null);
  }
  else if(st==='done')top=hero('done','背调已完成',`${scoreBox(l)}${opp.pitch_angle?'<div><b>切入建议：</b>'+esc(opp.pitch_angle)+'</div>':''}${m}`,
    (l.in_crm||l.status==='dropped'?'':btn('下一步：审阅入库 →','sel','crm',1))+btn('打开 A4 PDF','discOpenPdf',l.id)+btn('重新背调','discResearch',l.id));
  else if(st==='failed')top=hero('fail','背调失败',esc((rj&&rj.error)||'可能是官网无法访问或联网检索超时。'),btn('重试背调','discResearch',l.id,1));
  else top=hero('rev','等待深度背调',`官网：${ext(l.domain)} · 背调后可审核入库。`,btn('开始深度背调','discResearch',l.id,1));
  return [['enr-back',backBar()],strip,['enr-hero-'+l.id,top],['enr-rep-'+l.id,st==='done'&&!live?memo('rep',[l,B.imgVer,pfv()],()=>report(l)):''],['enr-fold-'+l.id,rsBox(l)+discHistory(l)]];
}

/* 审阅入库的细节：实拍图（默认展开，小图）、联系方式与待核实（默认收起）、报告与 PDF 链接 */
function crmBody(l){
  const rj=l.research_json||{},cv=rj.contacts_verified||{},unk=(rj.artdon_opportunity||{}).risks_and_unknowns||[];
  const chk=[['官网',cv.website||l.domain],['邮箱',(cv.emails||[])[0]||l.email],['电话',(cv.phones||[])[0]||l.phone]],miss=chk.filter(c=>!c[1]);
  const ph=allPhotos(l);
  const body=streetviewFold(l,'crm')+socialIntelFold(l,'crm')+(ph.length?fold('crm-photos','一眼看客户',`实景与产品实拍 ${ph.length} 张`,()=>`<div class="phs tiny">${ph.slice(0,8).map(p=>card(l.id,p[0],p[1],'')).join('')}</div>`,false):'')
    +fold('crm-check','联系方式与待核实',chk.map(c=>`${c[0]} ${c[1]?'✓':'✗'}`).join(' · ')+(unk.length?` · ${unk.length} 项待核实`:''),()=>`<ul class="chk ok">${chk.filter(c=>c[1]).map(c=>`<li>${c[0]}：<span data-notr>${esc(c[1])}</span></li>`).join('')}</ul>`
      +(miss.length?`<ul class="chk" style="margin-top:3px">${miss.map(c=>`<li>${c[0]}未查到，入库后需人工补充</li>`).join('')}</ul>`:'')
      +(unk.length?`<div class="note" style="margin-top:6px">仍需人工核实</div><ul class="chk">${unk.map(u=>`<li>${esc(u)}</li>`).join('')}</ul>`:''),false)
    +`<div class="frow plinks">${sm('查看完整背调报告','sel','enr')}${sm('打开 A4 PDF','discOpenPdf',l.id)}</div>`;
  return body;
}
/* ③ 负责人审阅入库：决定卡片在最上面（分数、结论、同步目标、按钮），实拍图、联系方式、背调摘要、发现历史折叠 */
function pCrm(l){
  const lvl=gzLevelOf(l),gzSt=l.gz_sync_status||'none',gzLbl=gzSt==='synced'?`已同步 ${l.gz_customer_code}`:gzSt==='linked_existing'?`🏷️ 广州 CRM 已有 ${l.gz_customer_code}`:gzSt==='pending'?'排队写入广州…':gzSt==='failed'?'同步失败':'待入库后同步';
  const curActor=(B.me&&(B.me.display_name||B.me.sub))||'当前审核账号';
  const m=meta([`广州 CRM · ${esc(l.gz_owner_name||curActor)}`,esc(gzLbl),l.gz_customer_code?`<span data-notr>${esc(l.gz_customer_code)}</span>`:'']);
  const lvlRow=`<div class="crm-lvl-row"><label>广州客户等级 <select id="crmLevelSel" data-crmlvl="${l.id}">${gzLevelOpts(lvl)}</select></label><small class="mut">${l.customer_level?'已指定':'AI 建议，入库时同步广州'}</small></div>`;
  const ns=(B.rsStates||{})[String(l.id)],ask=B.ui.dropAsk===l.id;
  const drop=ask?`<button class="warn" data-act="discDrop" data-v="${l.id}">确认不跟进</button>`+btn('取消','discDropAsk',''):btn('不跟进','discDropAsk',l.id);
  const tail=()=>[['crm-fold-'+l.id,rsBox(l)+discHistory(l)]];
  if(ns&&ns.report_id&&!l.in_crm&&l.status!=='dropped'){
    const top=hero('rev','先看背调报告，再决定是否入库',(l.research_json&&l.research_json.fit_score?scoreBox(l):'')+lvlRow+'<div>入库后自动去重写入广州正式 CRM，不会发信、也不会建立外联任务。</div>'+m,
      btn('打开背调报告','rcReport',ns.report_id,1)+btn('入库 CRM（按最新报告）','rcOne',`${l.id}:${ns.report_id}:onboard`)+drop);
    return [['crm-back',backBar()],['crm-rv-'+l.id,top],['crm-body-'+l.id,l.research_json&&l.research_json.fit_score?crmBody(l):''],...tail()];
  }
  const st=rsDone(l)?'done':(l.research_status||'pending');
  let top;
  if(B.busy['crm:'+l.id])top=hero('run',esc(B.busy['crm:'+l.id]),'','',1);
  else if(l.status==='dropped')top=hero('idle','已标记为不跟进','这位客户不会进入广州 CRM，也不会收到开发信。');
  else if(l.in_crm){
    const syncActs=btn('下一步：营销触达 →','sel','out',1)+(gzSt==='failed'||gzSt==='none'||gzSt==='pending'?btn('立即重推广州 CRM','realSyncGz',l.id):'');
    top=hero(gzSt==='failed'?'fail':'done',gzSt==='synced'?`已入库并同步至广州 CRM（${l.gz_customer_code}）`:gzSt==='linked_existing'?`已关联广州已有客户（${l.gz_customer_code}）`:'已入库 CRM',
      lvlRow+(gzSt==='failed'?`<span class="bad">${esc(l.gz_sync_error||'广州同步异常')}</span>`:`归属人：<b>${esc(l.gz_owner_name||curActor)}</b> · 自动按域名/名称/邮箱去重`),syncActs);
  }
  else if(st!=='done')top=hero('idle',gzSt==='linked_existing'&&l.gz_customer_code?`🏷️ 广州 CRM 已有该客户（${esc(l.gz_customer_code)}）`:'需要先完成深度背调',lvlRow+(gzSt==='linked_existing'&&l.gz_customer_code?`广州 CRM 中已有该客户（归属 ${esc(l.gz_owner_name||'CRM')}），无需重复建档。`:'看过背调报告后才能决定是否入库。'),btn('去背调','sel','enr',1));
  else if(gzSt==='linked_existing'&&l.gz_customer_code)top=hero('rev',`🏷️ 广州 CRM 已有该客户（${esc(l.gz_customer_code)}）`,scoreBox(l)+lvlRow+`<div class="note" style="margin:6px 0">广州 CRM 中已存在该客户（编号 <b>${esc(l.gz_customer_code)}</b> · 归属 <b>${esc(l.gz_owner_name||'CRM')}</b>），无需重复建档；如需关联记录可点击下方操作。</div>`+m,btn('关联入库（不新建）','realLeadOk',l.id)+drop);
  else top=hero('rev','审阅后决定是否入库',scoreBox(l)+lvlRow+m,
    btn('确认入库 + AI 写开发信','discOnboardDraft',l.id,1)+btn('仅入库（同步广州）','realLeadOk',l.id)+drop);
  if(st!=='done')return [['crm-back',backBar()],['crm-hero-'+l.id,top],...tail()];
  const body=crmBody(l);
  return [['crm-back',backBar()],['crm-hero-'+l.id,top],['crm-body-'+l.id,body],...tail()];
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
  if(window.OUTREACH&&window.OUTREACH.render)return window.OUTREACH.render(l,{fmtLocal,ext,memo});
  return [['out-load',`<div class="note">正在加载多域名营销面板…</div>`]];
}

/* 节点工作区入口：返回 [[key, html], …]；返回 null 表示这个节点用通用的工作区 */
SAPI.panel=function(id,c){
  if(id==='src')return pSrc();
  const l=c.f&&c.f.realLead;
  if(!l||!l.id)return id==='enr'||id==='crm'||id==='out'||id==='rep'?[['empty',hero('idle','还没有客户','先到「客户搜寻」找客户。',btn('去找客户','findOpen',null,1))]]:null;
  if(id==='rep'&&window.WA&&WA.renderRepPanel)return WA.renderRepPanel(l);
  return id==='enr'?pEnr(l):id==='crm'?pCrm(l):id==='out'?pOut(l):null;
};
})();
