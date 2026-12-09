/* Soulighting AI Workflow Center · js/mail-rep.js — 「回复与需求解析」节点里的邮件往来：客户回信（收信模块自动收进来）、退信提示、开发信状态、回复建议 */
'use strict';
(function(){
const SAPI=window.__slApi;if(!SAPI||!window.WA||!WA.renderRepPanel)return;
const {B,api}=SAPI;
const TS={sent:['f','已发送'],bounced:['x','被退回'],pending_approval:['i','待审批'],scheduled:['m','已排程'],failed:['x','发送失败'],cancelled_replied:['u','客户已回复，取消'],cancelled_optout:['u','客户退订，取消'],cancelled_bounced:['u','邮箱无效，取消']};
const st=s=>{const v=TS[s]||['u',s||'—'];return tag(v[0],v[1]);};
const FL={product:'产品',power:'功率',qty:'数量',chip:'芯片',driver:'电源',acc:'配件',currency:'币种',customer:'客户'};
const when=iso=>{if(!iso)return '—';const d=new Date(iso);return isNaN(d)?String(iso):`${d.getMonth()+1}-${d.getDate()} ${p2(d.getHours())}:${p2(d.getMinutes())}`;};
function data(id){
  B.mailRep=B.mailRep||{};const c=B.mailRep[id];
  if(!c||(!c.loading&&!c.data&&!c.err)){B.mailRep[id]={loading:true};
    api(`/leads/${id}`).then(d=>{B.mailRep[id]={data:d};B.imgVer++;}).catch(e=>{B.mailRep[id]={err:e.message};});}
  return (B.mailRep[id]||{}).data;
}
/* 回复框：AI 起草 → 修改 → 经同一个邮箱发出；发出后显示这封回复的状态 */
function replyBox(l,lead,m,tmap,sender,bad){
  const t=m.reply_touch_id&&tmap[m.reply_touch_id],can=!!(B.me&&B.me.perms&&B.me.perms.can_send_outreach),k=l.id+':'+m.id;
  const stat=t?(t.status==='sent'?`<div class="ok">✓ 已回复客户 · ${esc(when(t.sent_at))}${t.sender_email?` · 经 <span data-notr>${esc(t.sender_email)}</span>`:''}</div>`
    :t.status==='failed'?`<div class="bad">回复发送失败：${esc(t.send_error||'未知原因')}，可以修改后重新发送</div>`
    :`<div class="note">回复正在排队发送${t.sender_email?`（经 <span data-notr>${esc(t.sender_email)}</span>）`:''}，通常 1 分钟内发出</div>`):'';
  if(t&&t.status!=='failed')return stat;
  if(!can)return stat+`<div class="note">需要「发送外联」权限才能在这里回复；也可以直接在${sender?` <b data-notr>${esc(sender)}</b> `:'发信'}邮箱里回复。</div>`;
  if(bad)return stat;
  B.mrDraft=B.mrDraft||{};const v=k in B.mrDraft?B.mrDraft[k]:(m.reply_draft||'');
  return stat+`<div class="mr-box"><textarea id="mr-${m.id}" data-mr="${k}" rows="6" placeholder="写给客户的回复…" data-notr>${esc(v)}</textarea>
    <div class="frow"><button class="sm" data-act="mrDraft" data-v="${k}">AI 重新起草</button><button class="sm pri" data-act="mrSend" data-v="${k}">发送回复</button>
    <small class="mut">发给 <span data-notr>${esc(lead.email||'')}</span>，带上客户原文，接在原邮件下面</small></div></div>`;
}
function section(l){
  const d=data(l.id);if(!d)return '';
  const ins=(d.messages||[]).filter(m=>m.direction==='in'&&m.channel==='email'),tch=(d.touches||[]).filter(t=>t.status!=='draft');
  const tmap=Object.fromEntries((d.touches||[]).map(t=>[t.id,t]));
  const lead=d.lead||l,bad=lead.email_status==='bounced',sender=(tch.find(t=>t.sender_email)||{}).sender_email||'';
  const warn=bad?`<div class="adm-warn" style="margin:0 0 8px">这个客户的邮箱 <b data-notr>${esc(lead.email||'')}</b> 退过信，后续跟进已停止。请核实邮箱，或改用 WhatsApp / 电话联系。</div>`:'';
  const msgs=ins.length?ins.slice().reverse().map(m=>{const ex=m.extracted_json||{},miss=m.missing_json||[],keys=Object.keys(ex).filter(k=>ex[k]&&!['无','none','—'].includes(String(ex[k])));
    return `<div class="msg"><small>客户邮件 · ${esc(when(m.created_at))}${m.attachment?` · 附件 <span data-notr>${esc(m.attachment)}</span>`:''}</small><div class="mail-body" data-notr>${esc(m.body)}</div>
      ${keys.length?`<div class="note">识别到：${keys.map(k=>`${esc(FL[k]||k)} <b data-notr>${esc(ex[k])}</b>`).join(' · ')}</div>`:''}${miss.length?`<div class="note">还缺：${miss.map(k=>esc(FL[k]||k)).join('、')}</div>`:''}
      ${replyBox(l,lead,m,tmap,sender,bad)}</div>`;}).join('')
    :`<div class="note">${tch.some(t=>t.status==='sent')?'还没有收到客户回信。开启收信的邮箱每 5 分钟检查一次，客户回信会自动出现在这里。':'开发信还没有发出。'}</div>`;
  const list=tch.length?`<ul class="plain">${tch.map(t=>`<li>${st(t.status)} <span data-notr>${esc(t.subject||t.touch_name||'')}</span> <small class="mut">${esc(when(t.sent_at||t.scheduled_utc))}${t.send_error?' · '+esc(t.send_error):''}</small></li>`).join('')}</ul>`:'';
  const body=warn+msgs+(list?`<div class="note" style="margin-top:8px">开发信</div>${list}`:'');
  const sum=`${ins.length?ins.length+' 封客户回信':'暂无回信'}${bad?' · 邮箱退信':''}`;
  return typeof PFOLD!=='undefined'?PFOLD.fold('rep-mail','邮件往来',sum,body,true):`<div class="ps"><h4>邮件往来 <small>${esc(sum)}</small></h4>${body}</div>`;
}
const base=WA.renderRepPanel;
WA.renderRepPanel=l=>{const out=base(l)||[],s=section(l);return s?[['rep-mail-'+l.id,s],...out]:out;};
document.addEventListener('input',e=>{const k=e.target.dataset&&e.target.dataset.mr;if(k){B.mrDraft=B.mrDraft||{};B.mrDraft[k]=e.target.value;}});
Object.assign(A,{
  async mrDraft(k){const [lid,mid]=k.split(':');toast('正在起草…');try{const r=await api(`/leads/${lid}/messages/${mid}/draft-reply`,{method:'POST'});B.mrDraft=B.mrDraft||{};B.mrDraft[k]=r.draft;
    const el=$('#mr-'+mid);if(el)el.value=r.draft;toast(r.used_llm?'AI 已起草，请修改后发送':'模型未开启，已用模板起草');}catch(e){toast('没有成功：'+e.message);}},
  async mrSend(k){const [lid,mid]=k.split(':'),el=$('#mr-'+mid),body=(el&&el.value||'').trim();if(body.length<5)return toast('回复内容太短');
    const lead=((B.mailRep||{})[lid]||{}).data;const to=lead&&lead.lead&&lead.lead.email||'客户';
    if(!confirm(`把这封回复发给 ${to}？\n\n发出后无法撤回。`))return;
    try{const r=await api(`/leads/${lid}/messages/${mid}/send-reply`,{method:'POST',json:{body}});if(B.mrDraft)delete B.mrDraft[k];delete B.mailRep[lid];B.imgVer++;toast(`已排队，经 ${r.mailbox} 发出`);}catch(e){toast('没有发出：'+e.message);}}
});
const prev=SAPI.onEvent;
SAPI.onEvent=ev=>{if(prev)prev(ev);if(ev&&ev.scene==='lead'&&B.mailRep){const id=ev.entity_id||ev.lead_id;if(id&&B.mailRep[id])delete B.mailRep[id];else B.mailRep={};}};
})();
