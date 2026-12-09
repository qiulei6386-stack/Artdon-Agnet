/* Soulighting AI Workflow Center · js/adm-mail.js — 系统后台「系统与模型」里的收信（IMAP）：每个发信邮箱的收信密码与开关、测试连接、最近 7 天统计、最近收到的邮件 */
'use strict';
(function(){
const SAPI=window.__slApi,ADM=window.ADM;if(!SAPI||!ADM||!ADM.views.system)return;
const {api}=SAPI;
const ML=window.ML={d:null,log:[],loading:false,err:'',msg:{}};
const KIND={reply:['f','客户回复'],optout:['i','退订'],bounce:['x','退信'],auto:['u','自动回复'],unmatched:['u','未对应到客户']};
async function load(){if(ML.loading)return;ML.loading=true;
  try{[ML.d,ML.log]=await Promise.all([api('/mail-inbound/mailboxes'),api('/mail-inbound/log?limit=20')]);ML.err='';}catch(e){ML.err=e.message;}
  ML.loading=false;if(ADM.open&&ADM.view==='system')ADM.render();}
function row(m){
  const s=!m.imap_enabled?tag('u','未开启'):m.last_error?tag('x','出错'):m.watching?tag('f','收信中'):tag('i','等待首次连接');
  const r=ML.msg[m.id];
  return `<tr><td><b data-notr>${esc(m.email)}</b><br><small class="mut">${esc(m.owner||'')}${m.last_check?' · 上次检查 '+esc(ADM.when(m.last_check)):''}</small>${m.last_error?`<div class="bad" data-notr>${esc(m.last_error)}</div>`:''}${r?`<div class="${r.ok?'ok':'bad'}">${esc(r.message)}</div>`:''}</td>
    <td>${s}</td>
    <td><input id="ml-pw-${m.id}" type="password" autocomplete="off" placeholder="${m.has_pass?'已保存（留空不修改）':'收信密码 / 客户端专用密码'}">
      <details class="al-help"><summary>服务器设置</summary><div class="adm-form two"><label>IMAP 服务器<input id="ml-host-${m.id}" value="${esc(m.imap_host)}" placeholder="${esc(m.imap_host_default)}"></label><label>端口<input id="ml-port-${m.id}" type="number" value="${m.imap_port}"></label></div><label class="al-full">登录账号<input id="ml-user-${m.id}" value="${esc(m.imap_user)}" placeholder="${esc(m.email)}"></label></details></td>
    <td class="num"><label class="al-sw"><input type="checkbox" id="ml-en-${m.id}"${m.imap_enabled?' checked':''}> 收信</label><div class="adm-acts">${btn('保存','mlSave',m.id,1)}${m.has_pass?btn('测试','mlTest',m.id):''}</div></td></tr>`;
}
function card(){
  if(!ADM.can('can_manage_llm'))return '';
  if(!ML.d){if(!ML.loading&&!ML.err)load();return `<div class="adm-card"><h4>收信（IMAP）</h4>${ML.err?`<div class="adm-warn">读取失败：${esc(ML.err)}</div>`:'<div class="note">正在读取…</div>'}</div>`;}
  const d=ML.d,on=d.mailboxes.filter(m=>m.imap_enabled).length,w=d.week||{};
  const stat=[['reply','客户回复'],['bounce','退信'],['optout','退订'],['auto','自动回复'],['unmatched','未对应']].map(([k,t])=>`<div><b>${w[k]||0}</b><small>${t}</small></div>`).join('');
  const log=ML.log.map(g=>{const k=KIND[g.kind]||['u',g.kind];return `<tr><td>${esc(ADM.when(g.created_at))}</td><td>${tag(k[0],k[1])}</td><td data-notr>${esc(g.from_addr)}<br><small class="mut">${esc(g.subject)}</small></td><td>${g.lead_id?`<b data-notr>${esc(g.lead_name||'#'+g.lead_id)}</b>`:'<span class="mut">—</span>'}<br><small class="mut">${esc(g.note||'')}</small></td><td data-notr><small>${esc(g.mailbox||'')}</small></td></tr>`;}).join('');
  return `<div class="adm-card ml-card"><h4>收信（IMAP） <small class="mut">自动收客户回信、退信和退订</small><span class="sp"></span>${on?tag('f',`${on} 个邮箱收信中`):tag('u','未开启')}</h4>
    <div class="note">只读收件箱，不会标记已读、移动或删除邮件；第一次连接只记下当前位置，不导入以前的邮件。腾讯企业邮开启了安全登录时，请在企业邮「设置 → 账户 → 客户端专用密码」生成一个，并确认已开启 IMAP 服务。密码加密保存在服务器，页面不会显示。</div>
    <div class="wfb-stats ml-stats">${stat}<div><b>${d.bounced_leads}</b><small>邮箱无效客户</small></div></div>
    <table class="adm-t"><thead><tr><th>邮箱</th><th>状态</th><th>收信密码</th><th class="num"></th></tr></thead><tbody>${d.mailboxes.map(row).join('')}</tbody></table>
    <div class="adm-acts">${on?btn('立即收一次','mlCheck'):''}</div>
    <h4 style="margin-top:14px">最近收到的邮件 <small class="mut">只显示发件人和标题；客户回复的正文在画布「回复与需求解析」里</small></h4>
    ${log?`<table class="adm-t"><thead><tr><th>时间</th><th>类型</th><th>发件人 / 标题</th><th>客户</th><th>邮箱</th></tr></thead><tbody>${log}</tbody></table>`:ADM.empty('还没有收到邮件','开启收信后，新邮件每 5 分钟检查一次')}</div>`;
}
const base=ADM.views.system;
ADM.views.system=()=>{const v=base(),c=card();if(!c)return v;const i=v.findIndex(x=>x[0]==='alerts');v.splice(i<0?0:i+1,0,['mail',c]);return v;};
const val=id=>(($('#'+id)||{}).value||'').trim();
Object.assign(A,{
  async mlSave(id){try{await api(`/mail-inbound/mailboxes/${id}`,{method:'PUT',json:{imap_enabled:$('#ml-en-'+id).checked,imap_pass:val('ml-pw-'+id)||null,imap_host:val('ml-host-'+id),imap_port:+val('ml-port-'+id)||993,imap_user:val('ml-user-'+id)}});
    ML.msg[id]=null;await load();toast('收信设置已保存');}catch(e){toast('没有成功：'+e.message);}},
  async mlTest(id){ML.msg[id]={ok:true,message:'正在连接…'};ADM.render();try{ML.msg[id]=await api(`/mail-inbound/mailboxes/${id}/test`,{method:'POST'});}catch(e){ML.msg[id]={ok:false,message:e.message};}ADM.render();},
  async mlCheck(){try{const r=await api('/mail-inbound/check-now',{method:'POST'});await load();const n=Object.values(r.result||{}).reduce((a,x)=>a+Object.entries(x).filter(([k])=>k!=='error').reduce((s,[,v])=>s+v,0),0);toast(n?`收到 ${n} 封新邮件`:'没有新邮件');}catch(e){toast('没有成功：'+e.message);}}
});
})();
