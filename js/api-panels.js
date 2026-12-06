/* Soulighting AI Workflow Center · js/api-panels.js — 四个真实节点各自的工作区内容：客户搜寻 / 深度背调 / 审阅入库 / 营销触达 */
'use strict';
(function(){
const SAPI=window.__slApi;if(!SAPI)return;
const {B,api}=SAPI;
const PRESETS=[['Vietnam|Ho Chi Minh City|7','越南 · 胡志明市'],['Thailand|Bangkok|7','泰国 · 曼谷'],['Singapore|Singapore|8','新加坡'],['Malaysia|Kuala Lumpur|8','马来西亚 · 吉隆坡'],['Indonesia|Jakarta|7','印尼 · 雅加达'],['Philippines|Manila|8','菲律宾 · 马尼拉']];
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

/* ① 客户搜寻：紧凑看板 — 最近运行时间、找到的客户芯片、≥85分自动背调规则与每日巡航 */
function pSrc(){
  const run=B.runs[0],on=run&&run.status==='running',busy=B.busy.src,cfg=B.settings||{auto_research_enabled:true,auto_research_min_score:85};
  const found=(run&&Array.isArray(run.details_json)?run.details_json:[]).filter(x=>x.status==='created');
  const chips=found.length?`<div class="run-chips">${found.map(x=>`<button class="run-chip" data-act="discViewResearch" data-v="${x.lead_id}" title="${esc(x.domain||'')}"><b>${esc(x.name)}</b><span class="mut">${x.score?x.score+'分':esc(x.grade||'')}</span></button>`).join('')}</div>`:'';
  const lastAt=run?fmtTime(run.finished_at||run.started_at):'—';
  const top=on?hero('run',`正在联网搜客 #${run.id}`,`${esc(run.country)} ${esc(run.city||'')} · ${esc(run.keywords||'')}<br>启动于 ${esc(fmtTime(run.started_at))} · 命中 ≥${cfg.auto_research_min_score}分 将自动触发背调`,'',1)
    :busy?hero('run',esc(busy),'','',1)
    :hero('idle','找新客户 · 最近运行 '+lastAt,run?`任务 #${run.id}（${esc(run.country)}）：候选 ${run.found_raw} · 官网核验 ${run.verified_sites} · 新增 ${run.created_leads} · 去重 ${run.skipped_duplicates}${chips}${run.error?'<br><span class="bad">'+esc(run.error)+'</span>':''}`:'选择市场与关键词，启动联网搜客与自动评分。');

  const form=sec('快速启动搜客',`<div class="fgrid"><label>目标市场<select id="ds-preset">${PRESETS.map(([v,l])=>`<option value="${v}">${l}</option>`).join('')}</select></label>
    <label>数量（1–10）<input id="ds-num" type="number" min="1" max="10" value="5"></label>
    <label class="full">英文关键词<input id="ds-kw" value="commercial lighting distributor track spotlight"></label></div>
    <div class="frow">${btn('立即搜索','discRun',null,1)}<span class="note" style="margin:0">含官网实时抓取核验</span></div>`);

  const need=B.leads.filter(l=>l.status!=='dropped'&&(!l.research_status||l.research_status==='pending'||l.research_status==='failed')).length;
  const autoRule=sec('自动背调规则',`<div class="rule-box">
    <label style="display:inline-flex;align-items:center;gap:5px"><input id="autoResEn" type="checkbox"${cfg.auto_research_enabled?' checked':''}> 评分 ≥</label>
    <input id="autoResMin" type="number" min="0" max="100" value="${cfg.auto_research_min_score}">
    <span>分自动深度背调并生成 PDF</span><span class="sp"></span>${sm('保存规则','discSaveSettings',null,1)}</div>`
    +(need?`<div class="frow"><span class="note" style="margin:0">当前还有 <b>${need}</b> 家未完成背调</span>${sm('全部立即背调','discResearchAll')}</div>`:''));

  const camps=sec('每日自动巡航计划',B.campaigns.length?'<div class="cl">'+B.campaigns.map(c=>`<div class="ci"><b>${esc(c.name)}</b><small>${esc(c.country)} · 每日 ${(c.schedule_hour_utc+8)%24}:00 BJT · 上次 ${esc(fmtTime(c.last_run_at))}</small>
    <span class="ops">${tag(c.enabled?'f':'u',c.enabled?'启用':'暂停')}${sm(c.enabled?'暂停':'启用','discCampToggle',`${c.id}:${c.enabled?0:1}`)}${sm('运行','discCampRun',c.id)}</span></div>`).join('')+'</div>':'<div class="note">暂无计划</div>');
  const more=`<details class="fold"><summary>批量导入名单（CSV） / 官网产品库（${B.catalog.length} 款）</summary>
    <div class="note">CSV 每行：公司名称,国家,官网,邮箱,电话,联系人</div>
    <textarea id="ds-csv" rows="2" placeholder="Lumina Co.,Vietnam,lumina.vn,sales@lumina.vn,+84901234567,Minh"></textarea>
    <div class="frow">${sm('导入并去重','discImportCsv')}${sm('同步 artdonlighting.com','discSyncCatalog')}</div></details>`;
  return [['src-hero',top],['src-rule',autoRule],['src-form',form],['src-camps',camps],['src-more',more]];
}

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
function pEnr(l){
  const st=l.research_status||'pending',k='enr:'+l.id,rj=l.research_json||{},opp=rj.artdon_opportunity||{},cfg=B.settings||{auto_research_min_score:85};
  const tele=`<div class="tgrid"><div class="tstat"><label>触发规则</label><b>≥${cfg.auto_research_min_score}分自动</b></div><div class="tstat"><label>最近背调</label><b>${esc(fmtTime(l.researched_at))}</b></div><div class="tstat"><label>官网实拍图</label><b>${allPhotos(l).length} 张 + PDF</b></div></div>`;
  let top;
  if(st==='running'||B.busy[k])top=hero('run',`正在背调 ${esc(l.name)}`,'抓取官网产品页/案例页与实拍图 → Gemini 全网检索 → 生成 A4 PDF，完成后自动更新。','',1);
  else if(st==='done')top=hero('done','背调已完成',`${scoreBox(l)}${opp.pitch_angle?'<b>切入建议：</b>'+esc(opp.pitch_angle):''}`,
    (l.in_crm||l.status==='dropped'?'':btn('下一步：审阅入库 →','sel','crm',1))+btn('打开 A4 PDF','discOpenPdf',l.id)+btn('重新背调','discResearch',l.id));
  else if(st==='failed')top=hero('fail','背调失败','可能是官网无法访问或联网检索超时。',btn('重试背调','discResearch',l.id,1));
  else top=hero('rev','等待深度背调',`官网：${ext(l.domain)} · 背调后可审核入库。`,btn('开始深度背调','discResearch',l.id,1));
  return [['enr-hero-'+l.id,top+tele],['enr-rep-'+l.id,st==='done'?memo('rep',[l,B.imgVer],()=>report(l)):'']];
}

/* ③ 负责人审阅入库：背调摘要 + 广州正式 CRM 同步状态（归属 SUKIE） */
function pCrm(l){
  const st=l.research_status||'pending',rj=l.research_json||{},cv=rj.contacts_verified||{},unk=(rj.artdon_opportunity||{}).risks_and_unknowns||[],ask=B.ui.dropAsk===l.id;
  const gzSt=l.gz_sync_status||'none',gzLbl=gzSt==='synced'?`已同步 ${l.gz_customer_code}`:gzSt==='linked_existing'?`已有去重关联 ${l.gz_customer_code}`:gzSt==='pending'?'排队写入广州…':gzSt==='failed'?'同步失败':'待入库后同步';
  const tele=`<div class="tgrid"><div class="tstat"><label>目标 CRM</label><b>广州 · ${esc(l.gz_owner_name||'SUKIE')}</b></div><div class="tstat"><label>同步状态</label><b>${esc(gzLbl)}</b></div><div class="tstat"><label>广州编号</label><b data-notr>${esc(l.gz_customer_code||'—')}</b></div></div>`;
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
  if(st!=='done')return [['crm-hero-'+l.id,top+tele]];
  const chk=[['官网',cv.website||l.domain],['邮箱',(cv.emails||[])[0]||l.email],['电话',(cv.phones||[])[0]||l.phone]];
  const ph=allPhotos(l).slice(0,8);
  const body=sec('审阅要点',scoreBox(l))
    +(ph.length?sec(`一眼看客户 <small>案例与产品实拍</small>`,`<div class="phs small">${ph.map(p=>card(l.id,p[0],p[1],'')).join('')}</div>`):'')
    +sec('联系方式核验',`<ul class="chk ok">${chk.filter(c=>c[1]).map(c=>`<li>${c[0]}：<span data-notr>${esc(c[1])}</span></li>`).join('')}</ul><ul class="chk" style="margin-top:3px">${chk.filter(c=>!c[1]).map(c=>`<li>${c[0]}未查到，入库后需人工补充</li>`).join('')}</ul>`)
    +(unk.length?sec('仍需人工核实',`<ul class="chk">${unk.map(u=>`<li>${esc(u)}</li>`).join('')}</ul>`):'')
    +`<div class="frow">${sm('查看完整背调报告','sel','enr')}${sm('打开 A4 PDF','discOpenPdf',l.id)}</div>`;
  return [['crm-hero-'+l.id,top+tele],['crm-body-'+l.id,body]];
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
