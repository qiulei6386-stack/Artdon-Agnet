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
function section(l){
  const d=data(l.id);if(!d)return '';
  const ins=(d.messages||[]).filter(m=>m.direction==='in'&&m.channel==='email'),tch=(d.touches||[]).filter(t=>t.status!=='draft');
  const lead=d.lead||l,bad=lead.email_status==='bounced',sender=(tch.find(t=>t.sender_email)||{}).sender_email||'';
  const warn=bad?`<div class="adm-warn" style="margin:0 0 8px">这个客户的邮箱 <b data-notr>${esc(lead.email||'')}</b> 退过信，后续跟进已停止。请核实邮箱，或改用 WhatsApp / 电话联系。</div>`:'';
  const msgs=ins.length?ins.slice().reverse().map(m=>{const ex=m.extracted_json||{},miss=m.missing_json||[],keys=Object.keys(ex).filter(k=>ex[k]&&!['无','none','—'].includes(String(ex[k])));
    return `<div class="msg"><small>客户邮件 · ${esc(when(m.created_at))}${m.attachment?` · 附件 <span data-notr>${esc(m.attachment)}</span>`:''}</small><div class="mail-body" data-notr>${esc(m.body)}</div>
      ${keys.length?`<div class="note">识别到：${keys.map(k=>`${esc(FL[k]||k)} <b data-notr>${esc(ex[k])}</b>`).join(' · ')}</div>`:''}${miss.length?`<div class="note">还缺：${miss.map(k=>esc(FL[k]||k)).join('、')}</div>`:''}
      ${m.reply_draft?`<details class="al-help"><summary>回复建议</summary><textarea rows="3" readonly data-notr>${esc(m.reply_draft)}</textarea><div class="note">请直接在${sender?` <b data-notr>${esc(sender)}</b> `:'发信'}邮箱里回复客户；客户回信会再次自动出现在这里。</div></details>`:''}</div>`;}).join('')
    :`<div class="note">${tch.some(t=>t.status==='sent')?'还没有收到客户回信。开启收信的邮箱每 5 分钟检查一次，客户回信会自动出现在这里。':'开发信还没有发出。'}</div>`;
  const list=tch.length?`<ul class="plain">${tch.map(t=>`<li>${st(t.status)} <span data-notr>${esc(t.subject||t.touch_name||'')}</span> <small class="mut">${esc(when(t.sent_at||t.scheduled_utc))}${t.send_error?' · '+esc(t.send_error):''}</small></li>`).join('')}</ul>`:'';
  const body=warn+msgs+(list?`<div class="note" style="margin-top:8px">开发信</div>${list}`:'');
  const sum=`${ins.length?ins.length+' 封客户回信':'暂无回信'}${bad?' · 邮箱退信':''}`;
  return typeof PFOLD!=='undefined'?PFOLD.fold('rep-mail','邮件往来',sum,body,true):`<div class="ps"><h4>邮件往来 <small>${esc(sum)}</small></h4>${body}</div>`;
}
const base=WA.renderRepPanel;
WA.renderRepPanel=l=>{const out=base(l)||[],s=section(l);return s?[['rep-mail-'+l.id,s],...out]:out;};
const prev=SAPI.onEvent;
SAPI.onEvent=ev=>{if(prev)prev(ev);if(ev&&ev.scene==='lead'&&B.mailRep){const id=ev.entity_id||ev.lead_id;if(id&&B.mailRep[id])delete B.mailRep[id];else B.mailRep={};}};
})();
