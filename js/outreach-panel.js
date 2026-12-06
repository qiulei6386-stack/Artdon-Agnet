/* Soulighting AI Workflow Center · js/outreach-panel.js — 多域名发信池（广州同步 + 自建SMTP）、每周AI版式切换、PNG视觉图预览与发送控制 */
'use strict';
(function(){
const SAPI=window.__slApi;if(!SAPI)return;
const {API,B,api,refreshData,rr}=SAPI;
const sec=(title,body,extra)=>`<div class="ps"><h4>${title}${extra?`<span class="sp"></span>${extra}`:''}</h4>${body}</div>`;
const sm=(t,a,v,p)=>`<button class="sm${p?' pri':''}" data-act="${a}"${v!=null?` data-v="${v}"`:''}>${t}</button>`;
const hero=(cls,title,desc,acts,bar)=>`<div class="hero h-${cls}"><div class="ht">${title}</div>${desc?`<div class="hd">${desc}</div>`:''}${bar?'<div class="hbar"><i></i></div>':''}${acts?`<div class="acts">${acts}</div>`:''}</div>`;
const STYLES=[['spec_table','参数对比表'],['case_gallery','案例画报'],['visual_card','生成视觉图 PNG'],['exec_brief','极简顾问信']];

function ensureOutreachState(){
  B.outreach=B.outreach||{loaded:false,loading:false,mailboxes:[],tpl:null,styles:{},addOpen:false,style:'',mbId:''};
  if(!B.outreach.loaded&&!B.outreach.loading){
    B.outreach.loading=true;
    Promise.all([api('/outreach/mailboxes').catch(()=>({mailboxes:[]})),api('/outreach/templates').catch(()=>({current:null}))]).then(([m,t])=>{
      B.outreach.mailboxes=m.mailboxes||[];B.outreach.tpl=t.current||null;
      if(!B.outreach.style&&t.current)B.outreach.style=t.current.layout_style||'spec_table';
      if(!B.outreach.mbId&&B.outreach.mailboxes.length)B.outreach.mbId=String(B.outreach.mailboxes[0].id);
      B.outreach.loaded=true;B.outreach.loading=false;B.imgVer++;
    });
  }
  return B.outreach;
}

function cardUrl(leadId,touch){
  const p=(touch&&touch.card_image_path)||'';if(!p)return '';
  const k='card:'+leadId+'?'+p;const c=B.img[k];
  if(c&&c!=='x'&&c!=='…')return c;
  if(!c){B.img[k]='…';fetch(`${API}/leads/${leadId}/outreach/card.png?v=${encodeURIComponent(p)}`,{headers:{Authorization:'Bearer '+B.tok}}).then(r=>r.ok?r.blob():Promise.reject()).then(b=>{B.img[k]=URL.createObjectURL(b);}).catch(()=>{B.img[k]='x';}).finally(()=>{B.imgVer++;});}
  return '';
}

function mailboxSection(){
  const O=ensureOutreachState(),mbs=O.mailboxes||[];
  const opts=mbs.map(m=>`<option value="${m.id}"${String(m.id)===String(O.mbId)?' selected':''}>${esc(m.email)} · ${m.source==='gz_erp'?'广州':'自建'} (${m.sent_today}/${m.daily_limit})</option>`).join('');
  const list=mbs.slice(0,8).map(m=>`<div style="display:flex;align-items:center;gap:6px;font-size:12px;padding:4px 0;border-bottom:1px solid #eef2f6">
    <b data-notr>${esc(m.email)}</b>${tag(m.source==='gz_erp'?'i':'f',m.source==='gz_erp'?'广州邮箱':'自建域名')}
    <span class="mut">${m.sent_today}/${m.daily_limit}</span><span class="sp"></span>
    ${m.is_default?tag('f','默认'):sm('设为默认','outDefMb',m.id)}${sm(m.enabled?'停用':'启用','outTogMb',m.id)}
    ${m.source==='custom_smtp'?sm('删','outDelMb',m.id):''}</div>`).join('');
  const addForm=O.addOpen?`<div class="fgrid" style="margin-top:8px;padding-top:8px;border-top:1px dashed #cbd5e1">
    <label>发件邮箱<input id="om-email" placeholder="sales@newdomain.com"></label><label>发件人姓名<input id="om-name" placeholder="Artdon Sales"></label>
    <label>SMTP 服务器<input id="om-host" placeholder="smtp.exmail.qq.com"></label><label>端口<input id="om-port" type="number" value="465"></label>
    <label>加密方式<select id="om-sec"><option value="ssl">SSL (465)</option><option value="tls">STARTTLS (587)</option></select></label>
    <label>日上限<input id="om-lim" type="number" value="30"></label>
    <label class="full">SMTP 授权码 / 密码<input id="om-pass" type="password" placeholder="加密保存于服务器"></label>
    <div class="frow">${sm('保存邮箱','outAddMb',null,1)}${sm('取消','outToggleAddMb')}</div></div>`:'';
  return sec('多域名发件箱池',`<div class="frow"><select id="out-mb-sel" style="flex:1">${opts||'<option value="">暂未同步邮箱</option>'}</select>${sm('+ 新增域名邮箱','outToggleAddMb')}</div>
    ${mbs.length?`<details class="fold" style="margin-top:6px"><summary>已接入 ${mbs.length} 个邮箱（广州 + 自建域名）</summary>${list}</details>`:''}${addForm}`);
}

function templateSection(l){
  const O=ensureOutreachState(),t=O.tpl||{};
  const chips=STYLES.map(([k,lbl])=>`<button class="sm${(O.style||t.layout_style)===k?' pri':''}" data-act="outPickStyle" data-v="${k}">${lbl}</button>`).join('');
  return sec(`本周 AI 邮件版式 <small data-notr>${esc(t.week_key||'—')} · ${esc(t.name||'加载中')}</small>`,
    `<div class="frow" style="flex-wrap:wrap;gap:5px">${chips}</div>
    <div class="frow" style="margin-top:6px">${sm('AI 重新设计本周版式','outRegenTpl')}${sm('按选中版式写信','outDraft',l.id,1)}</div>`);
}

window.OUTREACH={render(l,deps){
  const O=ensureOutreachState(),k='out:'+l.id,has=(l.touch_count||0)>0,d=has?(B.draft[l.id]||(B.draft[l.id]={loading:true,touches:[],matched:[]},api(`/leads/${l.id}`).then(r=>{B.draft[l.id]={touches:r.touches||[],matched:r.matched||[],loading:false};B.imgVer++;}).catch(()=>{}))):null;
  const t0=d&&d.touches&&d.touches[0],edit=B.ui.edit===l.id&&t0;
  const {fmtLocal,ext,memo}=deps;
  let top;
  if(B.busy[k])top=hero('run',esc(B.busy[k]),'正在调用模型匹配 Artdon 案例与参数并渲染图文邮件/视觉图。','',1);
  else if(l.status==='dropped')top=hero('idle','这位客户已标记为不跟进','');
  else if(!l.in_crm)top=hero('idle','客户还没有入库','确认入库后才会起草开发信。',`<button class="btn" data-act="sel" data-v="crm">去审阅入库</button>`);
  else if(!has)top=hero('rev','还没有开发信','选好发件邮箱和本周 AI 版式后，点击起草图文开发信。',`<button class="btn pri" data-act="outDraft" data-v="${l.id}">让 AI 写开发信</button>`);
  else if(edit)top=hero('rev','正在编辑文案','保存后按客户时区排程发送。',`<button class="btn pri" data-act="discApproveEdited" data-v="${l.id}">保存并批准排程</button><button class="btn" data-act="discToggleEdit" data-v="${l.id}">放弃修改</button>`);
  else if(t0&&t0.status==='sent')top=hero('done','已发送第一封开发信',`发件箱：${esc(t0.sender_email||'—')}`,`<button class="btn" data-act="outDraft" data-v="${l.id}">重新生成一轮</button>`);
  else if(l.draft_status==='scheduled')top=hero('wait','已批准，按客户时区排程',t0?`发件：${esc(t0.sender_email||'默认')} · ${esc(fmtLocal(t0.scheduled_utc,l.tz_offset))}`:'',`<button class="btn pri" data-act="outSendNow" data-v="${l.id}">立即发送第一封</button><button class="btn" data-act="outDraft" data-v="${l.id}">重新生成</button>`);
  else top=hero('rev','开发信等你审批',`当前发件箱：${esc((t0&&t0.sender_email)||'未指定')} · 批准前不会对外发出`,`<button class="btn pri" data-act="outApprove" data-v="${l.id}">批准并排程</button><button class="btn" data-act="discToggleEdit" data-v="${l.id}">编辑文案</button><button class="btn" data-act="outDraft" data-v="${l.id}">重做</button>`);

  const testBar=t0?sec('内部测试投递（不触发客户真实发送）',`<div class="frow"><input id="out-test-to" placeholder="输入内部测试邮箱如 tech@artdon.cn" value="tech@artdon.cn">${sm('发测试信','outSendTest',l.id,1)}</div>`):'';
  const waBox=window.WA?[['out-wa-'+l.id,WA.renderOutreachBox(l)]]:[];
  const cards=[['out-hero-'+l.id,top],['out-mb-'+l.id,mailboxSection()],['out-tpl-'+l.id,templateSection(l)],...waBox];
  if(!has||B.busy[k]||!t0)return cards;

  const cu=cardUrl(l.id,t0),renderedHtml=(t0.html_body||'').replace(/__ARTDON_CARD_CID__/g,cu||'');
  const mail=memo('mail',[t0,edit,l.email,cu,B.imgVer],()=>edit
    ?sec('编辑第一封开发信',`<div class="fgrid"><label class="full">邮件主题<input id="dp-sub" value="${esc(t0.subject)}"></label><label class="full">正文<textarea id="dp-body" rows="12">${esc(t0.body)}</textarea></label></div>`)
    :sec('图文邮件预览',`<div class="mailhd"><div><span class="dim">发件箱</span> <span data-notr>${esc(t0.sender_email||'默认邮箱')}</span></div>
        <div><span class="dim">收件人</span> <span data-notr>${esc(l.name)}${l.email?' &lt;'+esc(l.email)+'&gt;':''}</span> ${l.email?'':tag('x','缺少收件邮箱')}</div><div class="sub" data-notr>${esc(t0.subject)}</div></div>`
      +(renderedHtml?`<iframe class="mailfr" sandbox="allow-popups allow-popups-to-escape-sandbox" srcdoc="${esc(renderedHtml)}" title="开发信预览"></iframe>`:`<div class="mailtx" data-notr>${esc(t0.body)}</div>`),
      (cu?sm('看 PNG 视觉图','outOpenCard',l.id):'')+(renderedHtml?sm('新窗口预览','discPopEmail',l.id):'')));
  const plan=sec('触达计划',`<div class="tl">${d.touches.map((t,i)=>`<div><i>${i+1}</i><span data-notr>${esc(t.touch_name||t.subject||'')}</span><small class="mut">${esc(t.sender_email||'')} · ${esc(fmtLocal(t.scheduled_utc,l.tz_offset))}</small>${tag(t.status==='sent'?'f':t.status==='scheduled'?'m':'i',t.status==='sent'?'已发送':t.status==='scheduled'?'已排程':t.status==='failed'?'失败':'待审批')}${t.send_error?`<small class="bad">${esc(t.send_error)}</small>`:''}</div>`).join('')}</div>`);
  return [...cards,['out-test-'+l.id,testBar],['out-mail-'+l.id+(edit?'e':''),mail],['out-plan-'+l.id,plan]];
}};

const reloadOutreach=()=>api('/outreach/mailboxes').then(m=>{B.outreach.mailboxes=m.mailboxes||[];B.imgVer++;});
const selectedMb=()=>{const el=$('#out-mb-sel');return el&&el.value?+el.value:(B.outreach&&B.outreach.mbId?+B.outreach.mbId:null);};
Object.assign(A,{
  outToggleAddMb(){ensureOutreachState().addOpen=!B.outreach.addOpen;B.imgVer++;},
  outPickStyle(v){ensureOutreachState().style=v;B.imgVer++;},
  async outRegenTpl(){const O=ensureOutreachState();try{const r=await api('/outreach/templates/regenerate',{method:'POST',json:{layout_style:O.style||''}});O.tpl=r.current;O.style=r.current.layout_style;B.imgVer++;toast(`已生成本周新版式：${r.current.name}`);}catch(e){toast(e.message);}},
  async outAddMb(){const email=$('#om-email').value.trim(),host=$('#om-host').value.trim(),pass=$('#om-pass').value;if(!email||!host||!pass)return toast('邮箱、SMTP 和密码不能为空');
    try{const r=await api('/outreach/mailboxes',{method:'POST',json:{email,display_name:$('#om-name').value.trim(),smtp_host:host,smtp_port:+$('#om-port').value||465,smtp_secure:$('#om-sec').value,smtp_pass:pass,daily_limit:+$('#om-lim').value||30}});
      B.outreach.addOpen=false;B.outreach.mbId=String(r.mailbox.id);await reloadOutreach();toast(`已新增发信邮箱 ${email}`);}catch(e){toast(e.message);}},
  async outDefMb(id){await api(`/outreach/mailboxes/${id}`,{method:'PATCH',json:{is_default:true}});await reloadOutreach();toast('已设为默认发件邮箱');},
  async outTogMb(id){const m=(B.outreach.mailboxes||[]).find(x=>x.id===+id);await api(`/outreach/mailboxes/${id}`,{method:'PATCH',json:{enabled:!(m&&m.enabled)}});await reloadOutreach();},
  async outDelMb(id){await api(`/outreach/mailboxes/${id}`,{method:'DELETE'});await reloadOutreach();toast('已删除自建邮箱');},
  outDraft(id){const O=ensureOutreachState();const mb=selectedMb();B.ui.edit=null;
    SAPI.setBusy('out:'+id,'AI 正在设计并起草图文开发信');api(`/leads/${id}/outreach/draft`,{method:'POST',json:{max_touches:3,mailbox_id:mb,layout_style:O.style||''}})
      .then(async r=>{B.draft[id]={touches:r.touches||[],matched:r.matched_products||[],loading:false};await refreshData();rr();toast(`已起草：${(r.template&&r.template.name)||'图文版'}（${(r.sender&&r.sender.email)||'默认'}）`);})
      .catch(e=>toast('起草失败：'+e.message)).finally(()=>SAPI.setBusy('out:'+id,''));},
  async outApprove(id){const mb=selectedMb();try{const r=await api(`/leads/${id}/outreach/approve`,{method:'POST',json:{mailbox_id:mb}});await refreshData();B.draft[id]=null;toast(`已批准排程 ${r.scheduled} 封开发信`);}catch(e){toast(e.message);}},
  async outSendNow(id){const mb=selectedMb();try{const r=await api(`/leads/${id}/outreach/send-now`,{method:'POST',json:{mailbox_id:mb}});await refreshData();B.draft[id]=null;toast(`已提交发送：${r.from} → ${r.to}`);}catch(e){toast(e.message);}},
  async outSendTest(id){const mb=selectedMb(),to=$('#out-test-to').value.trim();if(!to)return toast('请先填测试邮箱');
    try{const r=await api(`/leads/${id}/outreach/send-now`,{method:'POST',json:{mailbox_id:mb,test_to_email:to}});toast(`测试邮件已提交（${r.from} → ${r.to}）`);}catch(e){toast(e.message);}},
  outOpenCard(id){const d=B.draft[id],t=d&&d.touches&&d.touches[0],u=cardUrl(id,t);if(u)showModal('photo','AI 生成的 PNG 视觉图卡片',`<img class="bigph" src="${u}" alt="">`,'',true);}
});
document.addEventListener('change',e=>{if(e.target&&e.target.id==='out-mb-sel'&&B.outreach)B.outreach.mbId=e.target.value;});
})();
