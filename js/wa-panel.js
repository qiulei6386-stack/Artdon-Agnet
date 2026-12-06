/* Soulighting AI Workflow Center · js/wa-panel.js — Meta WhatsApp Cloud API 控制台、触达发送与客户对话收件箱 */
'use strict';
(function(){
const SAPI=window.__slApi;if(!SAPI)return;
const {B,api}=SAPI;
const sec=(title,body,extra)=>`<div class="ps"><h4>${title}${extra?`<span class="sp"></span>${extra}`:''}</h4>${body}</div>`;
const sm=(t,a,v,p)=>`<button class="sm${p?' pri':''}" data-act="${a}"${v!=null?` data-v="${v}"`:''}>${t}</button>`;
const ST={received:['i','已收到'],sent:['f','已发送'],delivered:['f','已送达 ✓✓'],read:['f','已读 ✓✓'],failed:['x','失败']};
const stTag=s=>{const v=ST[s]||['u',s||'—'];return tag(v[0],v[1]);};
const fmtDt=iso=>{if(!iso)return '—';const d=new Date(iso);return isNaN(d)?String(iso):`${d.getMonth()+1}-${d.getDate()} ${p2(d.getHours())}:${p2(d.getMinutes())}`;};

function st(){
  B.wa=B.wa||{loaded:false,loading:false,cfg:null,templates:[],allMsgs:[],msgsByLead:{},mode:'template',draftText:{},tplName:'hello_world',tplLang:'en_US'};
  return B.wa;
}
function ensureLoaded(){
  const W=st();
  if(!W.loaded&&!W.loading&&B.tok){
    W.loading=true;
    Promise.all([
      api('/whatsapp/config').catch(()=>null),
      api('/whatsapp/templates').catch(()=>({templates:[]})),
      api('/whatsapp/messages?limit=30').catch(()=>({messages:[]})),
    ]).then(([c,t,m])=>{
      W.cfg=c;W.templates=(t&&t.templates)||[];W.allMsgs=(m&&m.messages)||[];
      if(W.templates.length&&!W.templates.some(x=>x.name===W.tplName)){W.tplName=W.templates[0].name;W.tplLang=W.templates[0].language||'en_US';}
      W.loaded=true;W.loading=false;B.imgVer++;if(S.modal==='wa')openConfigModal();
    });
  }
  return W;
}
function ensureLeadMsgs(leadId){
  const W=st(),k=String(leadId);
  if(!W.msgsByLead[k]&&B.tok){
    W.msgsByLead[k]={loading:true,messages:[],window_open:false};
    api(`/whatsapp/messages?lead_id=${leadId}&limit=50`).then(r=>{
      W.msgsByLead[k]={loading:false,messages:r.messages||[],window_open:!!r.window_open};B.imgVer++;
    }).catch(()=>{W.msgsByLead[k]={loading:false,messages:[],window_open:false};});
  }
  return W.msgsByLead[k];
}
function leadPhone(l){
  const cv=(l&&l.research_json&&l.research_json.contacts_verified)||{};
  return ((cv.whatsapp&&cv.whatsapp[0])||(cv.phones&&cv.phones[0])||(l&&l.phone)||'').trim();
}

function openConfigModal(){
  const W=ensureLoaded(),c=W.cfg||{};
  const ok=c.enabled&&c.phone_number_id&&c.has_access_token;
  const tplRows=W.templates.length?W.templates.map(t=>`<tr><td data-notr><b>${esc(t.name)}</b></td><td data-notr>${esc(t.language)}</td><td>${esc(t.category)}</td><td>${tag(t.status==='APPROVED'?'f':'i',esc(t.status))}</td></tr>`).join('')
    :'<tr><td colspan="4" class="mut">暂无已同步模板（填好 WABA ID 与 Token 后点「同步 Meta 模板」）</td></tr>';
  const msgRows=W.allMsgs.slice(0,12).map(m=>`<tr><td>${esc(fmtDt(m.created_at))}</td><td>${m.direction==='in'?tag('i','收到'):m.direction==='echo'?tag('u','手机同步'):tag('f','发出')}</td>
    <td data-notr>${esc(m.lead_name||('+'+m.wa_id))}</td><td data-notr>${esc(String(m.body||'').slice(0,60))}</td><td>${stTag(m.status)}</td></tr>`).join('')
    ||'<tr><td colspan="5" class="mut">暂无真实 WhatsApp 消息记录</td></tr>';
  const whUrl=c.webhook_url||'https://raxlio.com/api/v1/whatsapp/webhook';
  const body=`<div class="warnbox">${ok?`${tag('f','已接入 Cloud API')} 认证名称：<b>${esc(c.verified_name||'—')}</b> · 展示号码：<span data-notr>${esc(c.display_phone||c.phone_number_id)}</span> · 质量评级：${esc(c.quality_rating||'—')}`
      :`${tag('i','待完成 Meta 授权')} 将下方 Webhook 填入 Meta 开发者后台并保存 Token 后，即可在「④ 营销触达」和「⑤ 客户回复」自动收发。`}
      ${c.last_test_status?` · 最近检测：<span data-notr>${esc(c.last_test_status)}</span>`:''}${c.last_webhook_at?` · 最近回调：${esc(fmtDt(c.last_webhook_at))}`:''}</div>
    <h5>1. Meta Webhook 回调配置（在 developers.facebook.com 填写）</h5>
    <div class="grid2">
      <label class="fl">Callback URL<div class="frow"><input id="wa-wh-url" readonly value="${esc(whUrl)}">${sm('复制','waCopy','wa-wh-url')}</div></label>
      <label class="fl">Verify Token<div class="frow"><input id="wa-vt" readonly value="${esc(c.verify_token||'加载中…')}">${sm('复制','waCopy','wa-vt')}</div></label>
    </div>
    <div class="note">Webhook 订阅字段建议勾选 <b>messages</b>（如使用 Business App 共存可再勾 <b>smb_message_echoes</b>）。</div>
    <h5>2. Meta Business Platform 凭据</h5>
    <div class="grid2">
      <label class="fl">Phone Number ID<input id="wa-pid" value="${esc(c.phone_number_id||'')}" placeholder="例如 523489012345678"></label>
      <label class="fl">WABA ID（WhatsApp 商业账户 ID）<input id="wa-waba" value="${esc(c.waba_id||'')}" placeholder="例如 498123456789012"></label>
      <label class="fl">永久 Access Token ${c.has_access_token?tag('f','已加密保存'):tag('u','未填')}<input id="wa-tok" type="password" autocomplete="off" placeholder="留空表示保持原有 Token 不变"></label>
      <label class="fl">App Secret（可选，用于校验签名）${c.has_app_secret?tag('f','已保存'):tag('u','未填')}<input id="wa-sec" type="password" autocomplete="off" placeholder="留空表示保持原有 Secret 不变"></label>
      <label class="fl">Graph API 版本<input id="wa-ver" value="${esc(c.graph_version||'v22.0')}"></label>
      <label class="fl" style="justify-content:flex-end"><span style="display:flex;align-items:center;gap:6px"><input id="wa-en" type="checkbox" style="width:auto"${c.enabled?' checked':''}>启用 WhatsApp Cloud API</span></label>
    </div>
    <div class="frow" style="margin:8px 0 12px">${btn('保存配置','waSaveCfg',null,1)}${btn('测试 Meta 连接','waTestConn')}${btn('同步 Meta 模板','waSyncTpls')}</div>
    <h5>3. 已同步的 Meta 审核模板（${W.templates.length} 个）</h5>
    <table class="t"><tr><th>模板名</th><th>语言</th><th>分类</th><th>审核状态</th></tr>${tplRows}</table>
    <h5>4. 最近 WhatsApp 真实收发记录（${c.messages_count||0} 条 · 待处理 ${c.pending_replies||0} 条）</h5>
    <table class="t"><tr><th>时间</th><th>方向</th><th>客户 / 号码</th><th>内容</th><th>状态</th></tr>${msgRows}</table>`;
  showModal('wa','WhatsApp Cloud API 控制台',body,'',true);
}

function outreachSummary(l){
  const W=ensureLoaded(),c=W.cfg||{},ok=c.enabled&&c.phone_number_id&&c.has_access_token,p=leadPhone(l);
  return `${ok?'已接入':'待配凭据'}${p?' · '+esc(p):''}`;
}
function renderOutreachBox(l,bare){
  const W=ensureLoaded(),c=W.cfg||{},ok=c.enabled&&c.phone_number_id&&c.has_access_token;
  const phone=leadPhone(l),tpls=W.templates.length?W.templates:[{name:'hello_world',language:'en_US',status:'APPROVED'}];
  const tplOpts=tpls.map(t=>`<option value="${esc(t.name+'|'+t.language)}"${W.tplName===t.name?' selected':''}>${esc(t.name)} (${esc(t.language)})</option>`).join('');
  const txtVal=W.draftText[l.id]!=null?W.draftText[l.id]:'';
  const modeBtns=[['template','模板消息（主动开发）'],['text','自由文本（24h窗口）'],['image','发 PNG 视觉图']].map(([k,lbl])=>sm(lbl,'waSetMode',k,W.mode===k)).join('');
  const inner=`<div class="frow"><label style="flex:1;font-size:12px">客户 WhatsApp 号码（含区号）<input id="wa-to-phone" value="${esc(phone)}" placeholder="如 +60123456789"></label></div>
    <div class="frow" style="flex-wrap:wrap;gap:5px;margin:6px 0">${modeBtns}</div>
    ${W.mode==='template'?`<div class="fgrid"><label>Meta 审核模板<select id="wa-tpl-sel">${tplOpts}</select></label>
      <label>模板正文参数（逗号分隔，可空）<input id="wa-tpl-params" placeholder="${esc(l.contact||l.name)}"></label></div>`
      :`<div class="fgrid"><label class="full">${W.mode==='image'?'图片附言（将自动上传 AI 生成的 PNG 视觉图）':'WhatsApp 文本内容（客户 24h 内回复可自由发送）'}
        <textarea id="wa-msg-body" rows="4" placeholder="点击「AI 写短讯」按 Artdon 产品与背调自动生成…">${esc(txtVal)}</textarea></label></div>
        <div class="frow" style="margin-top:5px">${sm('AI 写 WhatsApp 短讯','waGenDraft',l.id)}</div>`}
    <div class="frow" style="margin-top:8px">${sm('通过 Cloud API 发送','waSend',l.id,1)}${sm('配置 / 查看状态','work','wa')}</div>`;
  return bare?inner:sec(`WhatsApp Cloud API 触达 ${ok?tag('f','已接入'):tag('i','待填 Meta 凭据')}`,inner);
}

function renderRepPanel(l){
  const W=ensureLoaded(),lm=ensureLeadMsgs(l.id)||{messages:[],window_open:false},msgs=lm.messages||[];
  const phone=leadPhone(l),pend=msgs.slice().reverse().find(m=>m.direction==='in'&&m.reply_status==='pending_approval');
  const bubbles=msgs.length?msgs.map(m=>`<div class="msg ${m.direction==='in'?'':'out'}"><small>${m.direction==='in'?esc(m.contact_name||('+'+m.wa_id)):m.direction==='echo'?'手机 Business App':'Cloud API'} · ${esc(fmtDt(m.created_at))} ${stTag(m.status)}</small>${esc(m.body)}${m.error_detail?`<div class="bad">${esc(m.error_detail)}</div>`:''}</div>`).join('')
    :'<div class="note">该客户暂无 WhatsApp 真实对话记录；客户给企业号发消息后将通过 Webhook 自动出现在这里。</div>';
  const draftBlock=pend?sec('AI 回复草稿待审批（收到客户新消息）',
    `<textarea id="wa-rep-draft" rows="4">${esc(pend.reply_draft||'')}</textarea>
    <div class="frow" style="margin-top:6px">${sm('批准并经 WhatsApp 发送','waApproveReply',`${l.id}:${pend.id}:${pend.wa_id}`,1)}</div>`):'';
  const sendBlock=sec(`直接发送 WhatsApp 回复 ${lm.window_open?tag('f','24h 客服窗口开启'):tag('i','窗口未开 · 建议发模板')}`,
    `<div class="frow"><input id="wa-rep-phone" value="${esc(phone||(pend&&('+'+pend.wa_id))||'')}" placeholder="+区号手机号"></div>
    <textarea id="wa-rep-text" rows="3" style="margin-top:6px" placeholder="输入回复内容…"></textarea>
    <div class="frow" style="margin-top:6px">${sm('发送 WhatsApp','waSendRep',l.id,1)}${sm('打开 Cloud API 控制台','work','wa')}</div>`);
  return [['rep-wa-'+l.id,sec(`WhatsApp 真实对话 · ${esc(l.name)}`,bubbles)], ...(draftBlock?[['rep-dr-'+l.id,draftBlock]]:[]), ['rep-send-'+l.id,sendBlock]];
}

window.WA={openConfig:openConfigModal,renderOutreachBox,outreachSummary,renderRepPanel};
const _prevOnEv=SAPI.onEvent;
SAPI.onEvent=ev=>{if(_prevOnEv)_prevOnEv(ev);if(B.wa&&ev&&ev.scene==='lead'){B.wa.loaded=false;B.wa.msgsByLead={};}};

Object.assign(A,{
  waCopy(id){const el=$('#'+id);if(el){el.select();navigator.clipboard&&navigator.clipboard.writeText(el.value);toast('已复制：'+el.value);}},
  waSetMode(m){st().mode=m;B.imgVer++;},
  async waSaveCfg(){
    try{const r=await api('/whatsapp/config',{method:'PUT',json:{enabled:$('#wa-en').checked,phone_number_id:$('#wa-pid').value.trim(),
      waba_id:$('#wa-waba').value.trim(),graph_version:$('#wa-ver').value.trim()||'v22.0',
      access_token:$('#wa-tok').value.trim()||null,app_secret:$('#wa-sec').value.trim()||null}});
      st().cfg=r.config;st().loaded=false;toast('WhatsApp Cloud API 配置已保存到服务器');openConfigModal();}catch(e){toast('保存失败：'+e.message);}},
  async waTestConn(){try{const r=await api('/whatsapp/test',{method:'POST'});st().loaded=false;toast(`连接成功：${r.verified_name||r.display_phone||'OK'}`);openConfigModal();}catch(e){toast('连接失败：'+e.message);}},
  async waSyncTpls(){try{const r=await api('/whatsapp/templates/sync',{method:'POST'});st().templates=r.templates||[];st().loaded=false;toast(`已同步 ${(r.templates||[]).length} 个模板`);openConfigModal();}catch(e){toast('同步失败：'+e.message);}},
  async waGenDraft(id){try{const r=await api('/whatsapp/draft-text',{method:'POST',json:{lead_id:+id,mode:'outreach'}});st().draftText[+id]=r.text||'';const el=$('#wa-msg-body');if(el)el.value=r.text||'';B.imgVer++;toast('AI 已生成 WhatsApp 短讯');}catch(e){toast(e.message);}},
  async waSend(id){
    const W=st(),phone=($('#wa-to-phone')&&$('#wa-to-phone').value.trim())||'';
    if(!phone)return toast('请先填写客户 WhatsApp 号码');
    const body={lead_id:+id,to_phone:phone,msg_type:W.mode};
    if(W.mode==='template'){const [tn,tl]=($('#wa-tpl-sel').value||'hello_world|en_US').split('|');const ps=($('#wa-tpl-params').value||'').split(',').map(s=>s.trim()).filter(Boolean);
      Object.assign(body,{template_name:tn,template_lang:tl||'en_US',template_params:ps});}
    else{body.text=($('#wa-msg-body')&&$('#wa-msg-body').value.trim())||'';if(W.mode==='image')body.use_outreach_card=true;}
    try{const r=await api('/whatsapp/send',{method:'POST',json:body});W.loaded=false;W.msgsByLead={};toast(`WhatsApp 已发送 (${r.wamid})`);}catch(e){toast(e.message);}},
  async waApproveReply(v){
    const [lid,mid,wid]=String(v).split(':'),txt=$('#wa-rep-draft').value.trim();
    try{await api('/whatsapp/send',{method:'POST',json:{lead_id:+lid,to_phone:wid,msg_type:'text',text:txt,approve_message_id:+mid}});st().msgsByLead={};toast('已批准并经 WhatsApp 发送');}catch(e){toast(e.message);}},
  async waSendRep(id){
    const phone=$('#wa-rep-phone').value.trim(),txt=$('#wa-rep-text').value.trim();
    try{await api('/whatsapp/send',{method:'POST',json:{lead_id:+id,to_phone:phone,msg_type:'text',text:txt}});st().msgsByLead={};$('#wa-rep-text').value='';toast('已发送 WhatsApp 回复');}catch(e){toast(e.message);}}
});
})();
