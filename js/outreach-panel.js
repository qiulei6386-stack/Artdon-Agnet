/* Soulighting AI Workflow Center · js/outreach-panel.js — 折叠式营销触达台：选品、文字指令、多样 AI 图文+表格版式、多域名发件箱 */
'use strict';
(function(){
const SAPI=window.__slApi;if(!SAPI)return;
const {API,B,api,refreshData,rr}=SAPI;
const sec=(title,body,extra)=>`<div class="ps"><h4>${title}${extra?`<span class="sp"></span>${extra}`:''}</h4>${body}</div>`;
const fold=(k,t,sum,body,def)=>typeof PFOLD!=='undefined'?PFOLD.fold(k,t,sum,body,def):sec(t,typeof body==='function'?body():body);
const sm=(t,a,v,p)=>`<button class="sm${p?' pri':''}" data-act="${a}"${v!=null?` data-v="${v}"`:''}>${t}</button>`;
const hero=(cls,title,desc,acts,bar)=>`<div class="hero h-${cls}"><div class="ht">${title}</div>${desc?`<div class="hd">${desc}</div>`:''}${bar?'<div class="hbar"><i></i></div>':''}${acts?`<div class="acts">${acts}</div>`:''}</div>`;

const STYLES=[
  ['editorial_magazine','建筑杂志画报','暖米色衬线画报 · 首推主图 + 双栏产品 + 对比表',['#1c1917','#b45309','#f5f0e8']],
  ['dark_luxury','暗黑奢华展厅','深邃黑金展厅 · 拆分头图 + 格调参数表',['#0b0f19','#f59e0b','#111827']],
  ['split_catalog','双栏产品画册','工业蓝图目录 · 顶栏大图 + 规格矩阵 + 横排卡',['#0f172a','#2563eb','#eef2f7']],
  ['visual_poster','视觉海报 PNG + 表','附带 680px PNG 视觉海报 + 参数对比表',['#0f3d39','#0d9488','#f0fdfa']],
  ['ai_custom','AI 自由原创版式','根据所选产品与一段文字指令每次全新设计',['#1e293b','#e11d48','#f8fafc']],
];
const STYLE_MAP=Object.fromEntries(STYLES.map(s=>[s[0],s]));
const LEGACY={spec_table:'split_catalog',case_gallery:'editorial_magazine',visual_card:'visual_poster',exec_brief:'editorial_magazine'};
const PRESETS=[
  ['新品主推','重点推广我司新款防眩轨道灯与深藏筒灯，突出 Ra97+ 显色、DALI-2 调光与快速打样交期，语气专业干练。'],
  ['酒店案例','结合我司高端酒店与展厅实景案例，强调无眩光洗墙与高显色光学方案，附选型参数对比表。'],
  ['工程对比','主打工程招标与参数对比，清晰列出功率/色温/显色/光束角/调光对比表，适合采购与灯光顾问审阅。'],
  ['暗黑奢华风','采用高端黑金展厅视觉风格，附带精选产品图、实景案例和精简规格对照表。'],
];

function st(){
  B.outreach=B.outreach||{loaded:false,loading:false,mailboxes:[],tpl:null,addOpen:false,style:'',mbId:'',prods:[],brief:'',prodQ:'',presetTick:0};
  if(!B.outreach.loaded&&!B.outreach.loading&&B.tok){
    B.outreach.loading=true;
    Promise.all([api('/outreach/mailboxes').catch(()=>({mailboxes:[]})),api('/outreach/templates').catch(()=>({current:null}))]).then(([m,t])=>{
      B.outreach.mailboxes=m.mailboxes||[];B.outreach.tpl=t.current||null;
      const curSt=t.current&&(LEGACY[t.current.layout_style]||t.current.layout_style);
      if(!B.outreach.style&&curSt)B.outreach.style=curSt;
      if(!B.outreach.mbId&&B.outreach.mailboxes.length)B.outreach.mbId=String(B.outreach.mailboxes[0].id);
      B.outreach.loaded=true;B.outreach.loading=false;B.imgVer++;
    });
  }
  return B.outreach;
}
function cardUrl(leadId,touch){
  const p=(touch&&touch.card_image_path)||'';if(!p)return '';
  const k='card:'+leadId+'?'+p,c=B.img[k];
  if(c&&c!=='x'&&c!=='…')return c;
  if(!c){B.img[k]='…';fetch(`${API}/leads/${leadId}/outreach/card.png?v=${encodeURIComponent(p)}`,{headers:{Authorization:'Bearer '+B.tok}}).then(r=>r.ok?r.blob():Promise.reject()).then(b=>{B.img[k]=URL.createObjectURL(b);}).catch(()=>{B.img[k]='x';}).finally(()=>{B.imgVer++;});}
  return '';
}

function composeBody(l){
  const O=st(),cat=B.catalog||[],sel=new Set(O.prods),q=(O.prodQ||'').toLowerCase().trim();
  const chips=O.prods.map(sl=>{const p=cat.find(x=>x.slug===sl);return p?`<span class="out-chip"><span data-notr>${esc(p.name)}</span><button data-act="outTogProd" data-v="${esc(sl)}" aria-label="移除">✕</button></span>`:'';}).join('');
  const grid=cat.length?`<div class="out-pbox"><div class="out-pgrid" id="out-pgrid">${cat.slice(0,48).map(p=>{
    const on=sel.has(p.slug),img=p.image_url||p.scene_image_url||'';
    const hide=q&&!(p.name+' '+p.category+' '+(p.headline||'')).toLowerCase().includes(q);
    return `<button class="out-pitem${on?' on':''}" data-act="outTogProd" data-v="${esc(p.slug)}" data-q="${esc((p.name+' '+p.category+' '+(p.headline||'')).toLowerCase())}"${hide?' hidden':''}>${img?`<img src="${esc(img)}" alt="">`:''}<span><b data-notr>${esc(p.name)}</b><small>${esc(p.category||'lamp')}</small></span></button>`;
  }).join('')}</div></div>`:'<div class="note">产品库同步后可手动选品（不选则自动匹配）</div>';
  const presets=PRESETS.map(([lbl,txt],i)=>sm(lbl,'outPreset',i)).join('');
  return `${chips?`<div class="out-chips">${chips}</div>`:''}<input id="out-prod-q" type="search" value="${esc(O.prodQ)}" placeholder="筛选 Artdon 官网产品（最多选 4 款，留空按背调自动匹配）">${grid}
    <div style="font-size:12px;font-weight:600;margin:4px 0">推广文案与排版指令（可写一段要求，AI 必配图文与参数表）</div>
    <textarea id="out-brief" rows="3" placeholder="例如：重点推双头防眩射灯与磁吸轨道，强调酒店与展厅案例、Ra97+ 光学性能，要高端杂志风配参数对照表…">${esc(O.brief)}</textarea>
    <div class="out-presets">${presets}</div>
    <div class="frow">${sm('✨ AI 生成图文推广','outDraft',l.id,1)}${sm('🎨 换一套版式重写','outDraftNew',l.id)}</div>`;
}

function styleBody(l){
  const O=st(),t=O.tpl||{},cur=O.style||LEGACY[t.layout_style]||t.layout_style||'split_catalog',dj=t.design_json||{};
  const dots=arr=>`<span class="out-dots">${arr.map(c=>`<i style="background:${esc(c)}"></i>`).join('')}</span>`;
  const cards=STYLES.map(([k,lbl,desc,pal])=>{
    const p=(k===cur&&dj.header_bg)?[dj.header_bg,dj.accent||pal[1],dj.page_bg||pal[2]]:pal;
    return `<button class="out-st${cur===k?' on':''}" data-act="outPickStyle" data-v="${k}"><div class="top"><b>${lbl}</b>${dots(p)}</div><small>${desc}</small></button>`;
  }).join('');
  return `<div class="out-styles">${cards}</div><div class="frow">${sm('✨ 按选品与指令重设本周版式','outRegenTpl')}${sm('按当前风格生成','outDraft',l.id,1)}</div>`;
}

function previewBody(l,t0,edit,cu){
  if(edit)return `<div class="fgrid"><label class="full">邮件主题<input id="dp-sub" value="${esc(t0.subject)}"></label><label class="full">纯文本备选<textarea id="dp-body" rows="10">${esc(t0.body)}</textarea></label></div>`;
  const html=(t0.html_body||'').replace(/__ARTDON_CARD_CID__/g,cu||'');
  return `<div class="out-mail-meta"><span class="k">发件箱</span><span data-notr>${esc(t0.sender_email||'默认邮箱')}</span>
    <span class="k">收件人</span><span data-notr>${esc(l.name)}${l.email?' &lt;'+esc(l.email)+'&gt;':''} ${l.email?'':tag('x','缺收件邮箱')}</span>
    <span class="k">主题</span><b data-notr>${esc(t0.subject)}</b></div>`
    +(html?`<iframe class="mailfr tall" sandbox="allow-popups allow-popups-to-escape-sandbox" srcdoc="${esc(html)}" title="开发信预览"></iframe>`:`<div class="mailtx" data-notr>${esc(t0.body)}</div>`)
    +`<div class="frow" style="margin-top:8px">${html?sm('🔍 全屏看','discPopEmail',l.id):''}${cu?sm('🖼 看 PNG 海报','outOpenCard',l.id):''}${sm('✎ 编辑文案','discToggleEdit',l.id)}${html?sm('📋 复制 HTML','outCopyHtml',l.id):''}</div>`;
}

function mailboxBody(){
  const O=st(),mbs=O.mailboxes||[];
  const opts=mbs.map(m=>`<option value="${m.id}"${String(m.id)===String(O.mbId)?' selected':''}>${esc(m.email)} · ${m.source==='gz_erp'?'广州':'自建'} (${m.sent_today}/${m.daily_limit})</option>`).join('');
  const list=mbs.slice(0,10).map(m=>`<div class="out-mbrow"><b data-notr>${esc(m.email)}</b>${tag(m.source==='gz_erp'?'i':'f',m.source==='gz_erp'?'广州':'自建')}
    <span class="mut">${m.sent_today}/${m.daily_limit}</span><span class="sp"></span>${m.is_default?tag('f','默认'):sm('设为默认','outDefMb',m.id)}${sm(m.enabled?'停用':'启用','outTogMb',m.id)}${m.source==='custom_smtp'?sm('删','outDelMb',m.id):''}</div>`).join('');
  const addForm=O.addOpen?`<div class="fgrid" style="margin-top:8px;padding-top:8px;border-top:1px dashed var(--line)">
    <label>发件邮箱<input id="om-email" placeholder="sales@newdomain.com"></label><label>发件人姓名<input id="om-name" placeholder="Artdon Sales"></label>
    <label>SMTP 服务器<input id="om-host" placeholder="smtp.exmail.qq.com"></label><label>端口<input id="om-port" type="number" value="465"></label>
    <label>加密<select id="om-sec"><option value="ssl">SSL (465)</option><option value="tls">STARTTLS (587)</option></select></label>
    <label>日上限<input id="om-lim" type="number" value="30"></label><label class="full">授权码/密码<input id="om-pass" type="password"></label>
    <div class="frow">${sm('保存邮箱','outAddMb',null,1)}${sm('取消','outToggleAddMb')}</div></div>`:'';
  return `<div class="frow"><select id="out-mb-sel" style="flex:1">${opts||'<option value="">暂未同步邮箱</option>'}</select>${sm('+ 新增域名','outToggleAddMb')}</div>
    <div class="out-mblist">${list||'<div class="note">暂无发件箱</div>'}</div>${addForm}`;
}

function scheduleBody(l,d,fmtLocal){
  const tl=d&&d.touches&&d.touches.length?`<div class="tl">${d.touches.map((t,i)=>`<div><i>${i+1}</i><span data-notr>${esc(t.touch_name||t.subject||'')}</span><small class="mut">${esc(t.sender_email||'')} · ${esc(fmtLocal(t.scheduled_utc,l.tz_offset))}</small>${tag(t.status==='sent'?'f':t.status==='scheduled'?'m':'i',t.status==='sent'?'已发送':t.status==='scheduled'?'已排程':t.status==='failed'?'失败':'待审批')}${t.send_error?`<small class="bad">${esc(t.send_error)}</small>`:''}</div>`).join('')}</div>`:'<div class="note">尚未生成排程，点击上方「AI 生成图文推广」创建。</div>';
  const test=d&&d.touches&&d.touches.length?`<div class="frow" style="margin-top:8px;padding-top:8px;border-top:1px dashed var(--line)"><input id="out-test-to" value="tech@artdon.cn" placeholder="内部测试邮箱">${sm('发测试信','outSendTest',l.id,1)}</div>`:'';
  return tl+test;
}

window.OUTREACH={render(l,deps){
  const O=st(),k='out:'+l.id,has=(l.touch_count||0)>0,d=has?(B.draft[l.id]||(B.draft[l.id]={loading:true,touches:[],matched:[]},api(`/leads/${l.id}`).then(r=>{B.draft[l.id]={touches:r.touches||[],matched:r.matched||[],loading:false};B.imgVer++;}).catch(()=>{}))):null;
  const t0=d&&d.touches&&d.touches[0],edit=B.ui.edit===l.id&&t0,{fmtLocal,memo}=deps;
  let top;
  if(B.busy[k])top=hero('run',esc(B.busy[k]),'正在匹配官网产品图、案例实拍与参数对比表并渲染 HTML 版式。','',1);
  else if(l.status==='dropped')top=hero('idle','这位客户已标记为不跟进','');
  else if(!l.in_crm)top=hero('idle','客户还没有入库','确认入库后才会起草与发送推广信。',`<button class="btn" data-act="sel" data-v="crm">去审阅入库</button>`);
  else if(!has)top=hero('rev','准备起草图文推广','在下方选好产品并写一段要求，AI 将自动生成含图文+表格的高质量开发信。',`<button class="btn pri" data-act="outDraft" data-v="${l.id}">✨ AI 生成图文推广</button>`);
  else if(edit)top=hero('rev','正在编辑文案','保存后按客户当地时区排程。',`<button class="btn pri" data-act="discApproveEdited" data-v="${l.id}">保存并批准排程</button><button class="btn" data-act="discToggleEdit" data-v="${l.id}">放弃修改</button>`);
  else if(t0&&t0.status==='sent')top=hero('done','已发送第一封开发信',`发件箱：${esc(t0.sender_email||'—')}`,`<button class="btn" data-act="outDraftNew" data-v="${l.id}">🎨 换版式写下一轮</button>`);
  else if(l.draft_status==='scheduled')top=hero('wait','已批准 · 按客户时区排程',t0?`${esc(t0.sender_email||'默认')} · ${esc(fmtLocal(t0.scheduled_utc,l.tz_offset))}`:'',`<button class="btn pri" data-act="outSendNow" data-v="${l.id}">立即发送第一封</button><button class="btn" data-act="outDraftNew" data-v="${l.id}">换版式重写</button>`);
  else top=hero('rev','开发信等你审批',`发件：${esc((t0&&t0.sender_email)||'未指定')} · 批准前不会对外发出`,`<button class="btn pri" data-act="outApprove" data-v="${l.id}">批准并排程</button><button class="btn" data-act="outDraftNew" data-v="${l.id}">🎨 换版式重写</button>`);

  const curSt=O.style||LEGACY[(O.tpl||{}).layout_style]||(O.tpl||{}).layout_style||'split_catalog',stMeta=STYLE_MAP[curSt]||STYLES[2],dj=(O.tpl||{}).design_json||{};
  const actMb=(O.mailboxes||[]).find(m=>String(m.id)===String(O.mbId))||(O.mailboxes||[])[0];
  const compSum=O.prods.length?`已选 ${O.prods.length} 款产品${O.brief?' + 已填指令':''}`:`自动选品${O.brief?' · 已填指令':''}`;
  const stDots=`<span class="out-dots" style="margin-right:4px"><i style="background:${esc(dj.header_bg||stMeta[3][0])}"></i><i style="background:${esc(dj.accent||stMeta[3][1])}"></i></span>`;
  const cu=t0?cardUrl(l.id,t0):'';
  const blocks=[['out-hero-'+l.id,top]];
  if(l.in_crm&&l.status!=='dropped'){
    blocks.push(['out-comp-'+l.id,memo('ocmp'+l.id,[O.prods.join(','),(B.catalog||[]).length,O.presetTick,typeof PFOLD!=='undefined'&&PFOLD.isOpen('out-compose',true)],()=>fold('out-compose','选品与推广指令',compSum,()=>composeBody(l),true))]);
    blocks.push(['out-style-'+l.id,fold('out-style','AI 版式风格',`${stDots}${stMeta[1]}`,()=>styleBody(l),false)]);
    if(has&&t0&&!B.busy[k]){
      const stLbl=(STYLE_MAP[LEGACY[t0.layout_style]||t0.layout_style]||['',t0.layout_style||'图文'])[1];
      blocks.push(['out-prev-'+l.id+(edit?'e':''),memo('oprv'+l.id,[t0,edit,l.email,cu,B.imgVer,typeof PFOLD!=='undefined'&&PFOLD.isOpen('out-preview',true)],()=>fold('out-preview','图文推广预览',`${esc(stLbl)} · ✓ 图文+表格`,()=>previewBody(l,t0,edit,cu),true))]);
    }
    blocks.push(['out-mbs-'+l.id,fold('out-mailboxes','多域名发件箱池',actMb?`${esc(actMb.email)} (${actMb.sent_today}/${actMb.daily_limit})`:'未同步邮箱',mailboxBody,false)]);
    blocks.push(['out-sch-'+l.id,fold('out-schedule','触达排程与内部测试',d&&d.touches?`${d.touches.length} 次触达 · ${l.draft_status||'待审批'}`:'未排程',()=>scheduleBody(l,d,fmtLocal),false)]);
    if(window.WA)blocks.push(['out-wa-'+l.id,fold('out-wa','WhatsApp Cloud API 触达',WA.outreachSummary(l),()=>WA.renderOutreachBox(l,true),false)]);
  }
  return blocks;
}};

const reloadOutreach=()=>api('/outreach/mailboxes').then(m=>{B.outreach.mailboxes=m.mailboxes||[];B.imgVer++;});
const selectedMb=()=>{const el=$('#out-mb-sel');return el&&el.value?+el.value:(B.outreach&&B.outreach.mbId?+B.outreach.mbId:null);};
const runDraft=(id,forceNew)=>{const O=st(),mb=selectedMb();B.ui.edit=null;
  SAPI.setBusy('out:'+id,forceNew?'AI 正在切换全新版式并重写推广':'AI 正在设计并起草图文推广');
  api(`/leads/${id}/outreach/draft`,{method:'POST',json:{max_touches:3,mailbox_id:mb,layout_style:O.style||'',product_slugs:O.prods,custom_brief:O.brief||'',force_new_layout:!!forceNew}})
    .then(async r=>{if(r.template)O.tpl=r.template;B.draft[id]={touches:r.touches||[],matched:r.matched_products||[],loading:false};await refreshData();rr();toast(`已生成：${(r.template&&r.template.name)||'图文版'}（含产品图+参数表）`);})
    .catch(e=>toast('生成失败：'+e.message)).finally(()=>SAPI.setBusy('out:'+id,''));};

Object.assign(A,{
  outToggleAddMb(){st().addOpen=!B.outreach.addOpen;B.imgVer++;},
  outPickStyle(v){st().style=v;B.imgVer++;},
  outTogProd(slug){const O=st(),i=O.prods.indexOf(slug);if(i>=0)O.prods.splice(i,1);else if(O.prods.length>=4)return toast('最多选择 4 款产品');else O.prods.push(slug);B.imgVer++;},
  outPreset(idx){const O=st(),p=PRESETS[+idx];if(p){O.brief=p[1];O.presetTick++;B.imgVer++;}},
  async outRegenTpl(){const O=st();try{const r=await api('/outreach/templates/regenerate',{method:'POST',json:{layout_style:O.style||'',custom_brief:O.brief||'',product_slugs:O.prods}});O.tpl=r.current;O.style=r.current.layout_style;B.imgVer++;toast(`已生成新版式：${r.current.name}`);}catch(e){toast(e.message);}},
  async outAddMb(){const email=$('#om-email').value.trim(),host=$('#om-host').value.trim(),pass=$('#om-pass').value;if(!email||!host||!pass)return toast('邮箱、SMTP 和密码不能为空');
    try{const r=await api('/outreach/mailboxes',{method:'POST',json:{email,display_name:$('#om-name').value.trim(),smtp_host:host,smtp_port:+$('#om-port').value||465,smtp_secure:$('#om-sec').value,smtp_pass:pass,daily_limit:+$('#om-lim').value||30}});
      B.outreach.addOpen=false;B.outreach.mbId=String(r.mailbox.id);await reloadOutreach();toast(`已新增发信邮箱 ${email}`);}catch(e){toast(e.message);}},
  async outDefMb(id){await api(`/outreach/mailboxes/${id}`,{method:'PATCH',json:{is_default:true}});await reloadOutreach();toast('已设为默认发件邮箱');},
  async outTogMb(id){const m=(B.outreach.mailboxes||[]).find(x=>x.id===+id);await api(`/outreach/mailboxes/${id}`,{method:'PATCH',json:{enabled:!(m&&m.enabled)}});await reloadOutreach();},
  async outDelMb(id){await api(`/outreach/mailboxes/${id}`,{method:'DELETE'});await reloadOutreach();toast('已删除自建邮箱');},
  outDraft(id){runDraft(id,false);},
  outDraftNew(id){runDraft(id,true);},
  async outApprove(id){const mb=selectedMb();try{const r=await api(`/leads/${id}/outreach/approve`,{method:'POST',json:{mailbox_id:mb}});await refreshData();B.draft[id]=null;toast(`已批准排程 ${r.scheduled} 封开发信`);}catch(e){toast(e.message);}},
  async outSendNow(id){const mb=selectedMb();try{const r=await api(`/leads/${id}/outreach/send-now`,{method:'POST',json:{mailbox_id:mb}});await refreshData();B.draft[id]=null;toast(`已提交发送：${r.from} → ${r.to}`);}catch(e){toast(e.message);}},
  async outSendTest(id){const mb=selectedMb(),to=$('#out-test-to').value.trim();if(!to)return toast('请先填测试邮箱');
    try{const r=await api(`/leads/${id}/outreach/send-now`,{method:'POST',json:{mailbox_id:mb,test_to_email:to}});toast(`测试邮件已提交（${r.from} → ${r.to}）`);}catch(e){toast(e.message);}},
  outOpenCard(id){const d=B.draft[id],t=d&&d.touches&&d.touches[0],u=cardUrl(id,t);if(u)showModal('photo','AI 生成的 PNG 视觉图卡片',`<img class="bigph" src="${u}" alt="">`,'',true);},
  outCopyHtml(id){const d=B.draft[id],t=d&&d.touches&&d.touches[0];if(t&&t.html_body&&navigator.clipboard)navigator.clipboard.writeText(t.html_body).then(()=>toast('已复制完整 HTML 代码'));}
});
document.addEventListener('change',e=>{if(e.target&&e.target.id==='out-mb-sel'&&B.outreach)B.outreach.mbId=e.target.value;});
document.addEventListener('input',e=>{const t=e.target;if(!t||!B.outreach)return;
  if(t.id==='out-brief')B.outreach.brief=t.value;
  else if(t.id==='out-prod-q'){B.outreach.prodQ=t.value;const q=t.value.toLowerCase().trim();document.querySelectorAll('#out-pgrid .out-pitem').forEach(el=>{el.hidden=!!(q&&!(el.dataset.q||'').includes(q));});}
});
})();
