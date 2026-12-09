/* Soulighting AI Workflow Center · js/adm-alerts.js — 系统后台「系统与模型」里的告警通知：WhatsApp 官方 / CallMeBot / 群机器人（主备顺序）、每日待办摘要、规则开关、逐个通道测试与最近告警 */
'use strict';
(function(){
const SAPI=window.__slApi,ADM=window.ADM;if(!SAPI||!ADM||!ADM.views.system)return;
const {api}=SAPI;
const AL=window.AL={cfg:null,events:[],loading:false,err:'',test:null};
const KIND={fire:['x','触发'],remind:['i','仍未恢复'],resolve:['f','已恢复'],test:['m','测试'],digest:['u','每日摘要']};
const CH={whatsapp:'WhatsApp 官方',callmebot:'CallMeBot',webhook:'群机器人'};
const HOURS=[[-1,'关闭'],[8,'每天 08:00'],[9,'每天 09:00'],[10,'每天 10:00'],[18,'每天 18:00']];
async function load(){if(AL.loading)return;AL.loading=true;
  try{[AL.cfg,AL.events]=await Promise.all([api('/alerts/config'),api('/alerts/events?limit=20')]);AL.err='';}catch(e){AL.err=e.message;}
  AL.loading=false;if(ADM.open&&ADM.view==='system')ADM.render();}
const v=id=>(($('#'+id)||{}).value||'').trim();
function chanBox(c,ch,i,body){
  return `<div class="al-ch${ch.ready?' ok':''}"><div class="al-ch-h"><i>${i+1}</i><b>${esc(ch.label)}</b>${ch.ready?tag('f','可用'):tag('u','未配置')}<small class="mut">${esc(ch.detail)}</small></div>${body}</div>`;}
function card(){
  if(!ADM.can('can_manage_llm'))return '';
  if(!AL.cfg){if(!AL.loading&&!AL.err)load();return `<div class="adm-card"><h4>告警通知</h4>${AL.err?`<div class="adm-warn">读取失败：${esc(AL.err)}</div>`:'<div class="note">正在读取…</div>'}</div>`;}
  const c=AL.cfg,C=Object.fromEntries(c.channels.map(x=>[x.key,x])),firing=c.rules.filter(r=>r.firing&&r.enabled).length;
  const st=!c.order.length?tag('u','未配置通道'):c.enabled?(firing?tag('x',`开启 · ${firing} 项告警中`):tag('f','已开启 · 一切正常')):tag('i','已配置 · 未开启');
  const order=c.order.length?`发送顺序：${c.order.map(k=>CH[k]).join(' → ')}（前一个失败才用下一个）`:'还没有可用的通道';
  const wa=chanBox(c,C.whatsapp,0,`<div class="adm-form two">
      <label>接收号码 <small class="mut">带国家区号，多个用逗号分隔</small><input id="al-wa-to" value="${esc(c.wa_to)}" placeholder="+60123456789"></label>
      <label>提醒模板 <small class="mut">审核通过后填写；留空只能在 24 小时会话窗口内送达</small><span class="al-row"><input id="al-wa-tpl" value="${esc(c.wa_template)}" placeholder="artdon_alert"><select id="al-wa-lang">${['zh_CN','en_US','en'].map(l=>`<option${c.wa_lang===l?' selected':''}>${l}</option>`).join('')}</select></span></label></div>
    ${c.wa.connected?`<div class="note">使用系统的 WhatsApp 企业号${c.wa.display_phone?' <b data-notr>'+esc(c.wa.display_phone)+'</b>':''}发送。</div>`:'<div class="adm-warn">系统还没连接 WhatsApp Cloud API：先在 WhatsApp 控制台填好 Phone Number ID 和 Access Token 并启用，这个通道才会生效。</div>'}
    <details class="al-help"><summary>怎么申请提醒模板</summary><ol><li>打开 Meta 的 WhatsApp Manager → 消息模板 → 新建模板</li><li>类别选「实用工具（Utility）」，名称填 <code data-notr>artdon_alert</code>，语言选中文（zh_CN）</li><li>正文填：<code data-notr>Artdon 系统提醒：{{1}}</code>，示例填「广州 CRM 同步失败 1 条，请到系统后台查看」</li><li>审核通过后，把模板名填在上面并保存</li></ol></details>`);
  const cmb=chanBox(c,C.callmebot,1,`<div class="adm-form two">
      <label>你的 WhatsApp 号码 <small class="mut">带国家区号</small><input id="al-cmb-phone" value="${esc(c.cmb_phone)}" placeholder="+60123456789"></label>
      <label>CallMeBot apikey <small class="mut">${c.cmb_apikey_set?'已保存，留空不修改':'只保存在服务器'}</small><input id="al-cmb-key" type="password" autocomplete="off" placeholder="${c.cmb_apikey_set?'已保存（留空不修改）':'例如 123456'}"></label></div>
    <details class="al-help"${C.callmebot.ready?'':' open'}><summary>怎么拿到 apikey</summary><ol><li>打开 <a href="https://www.callmebot.com/blog/free-api-whatsapp-messages/" target="_blank" rel="noopener">CallMeBot 的 WhatsApp 说明页</a>，把页面上给出的 CallMeBot 号码存进手机通讯录</li><li>用你自己的 WhatsApp 给这个号码发送页面上写的授权语句</li><li>收到回复里的 apikey，填在上面并保存</li></ol><div class="note">告警内容只有系统状态和数量，不含客户资料；消息会经过 CallMeBot 的服务器，免费服务不保证一定送达，所以只作备用。</div></details>`);
  const hook=`<details class="al-ch al-more${C.webhook.ready?' ok':''}"${C.webhook.ready?' open':''}><summary><i>3</i><b>群机器人 Webhook（可选）</b>${C.webhook.ready?tag('f','可用'):''}<small class="mut">${esc(C.webhook.detail)}</small></summary>
    <label class="al-full">Webhook 地址 <small class="mut">企业微信 / 钉钉 / 飞书 / 通用 JSON</small><input id="al-url" type="password" autocomplete="off" placeholder="${c.webhook_set?'已保存（留空不修改）':'https://…'}"></label>${c.webhook_set?`<div class="adm-acts">${btn('清除 Webhook','alClear','webhook')}</div>`:''}</details>`;
  const rules=c.rules.map(r=>`<tr><td><b>${esc(r.name)}</b><br><small class="mut">${esc(r.desc)}</small></td><td>${!c.enabled||!r.enabled?'<span class="mut">—</span>':r.firing?tag('x','告警中 '+r.value):tag('f','正常')}</td>
    <td class="num"><label class="al-sw"><input type="checkbox" data-al-rule="${esc(r.key)}"${r.enabled?' checked':''}> 检查</label></td></tr>`).join('');
  const tr=AL.test?`<div class="al-test">${AL.test.map(t=>`<div>${t.ok?tag('f','已送达'):tag('x','失败')} <b>${esc(t.label)}</b>${t.error?` <small data-notr>${esc(t.error)}</small>`:''}</div>`).join('')}</div>`:'';
  const ev=AL.events.map(e=>{const k=KIND[e.kind]||['u',e.kind];return `<tr><td>${esc(ADM.when(e.created_at))}</td><td>${e.source==='host'?'服务器':'应用'}</td><td>${tag(k[0],k[1])}</td><td>${esc(e.title)}</td>
    <td>${e.sent_ok?tag('f','已送达')+(e.channel?` <small class="mut">${esc(CH[e.channel]||e.channel)}</small>`:''):tag('x','未送达')}${e.error?` <small class="mut" data-notr>${esc(e.error)}</small>`:''}</td></tr>`;}).join('');
  return `<div class="adm-card al-card"><h4>告警通知 <small class="mut">出问题、有待办时发到 WhatsApp</small><span class="sp"></span>${st}</h4>
    <div class="note">${order}</div>${wa}${cmb}${hook}
    <div class="adm-form two"><label>每日待办摘要 <small class="mut">北京时间</small><select id="al-hour">${HOURS.map(([h,t])=>`<option value="${h}"${+c.digest_hour===h?' selected':''}>${t}</option>`).join('')}</select></label></div>
    <label class="al-sw al-main"><input type="checkbox" id="al-en"${c.enabled?' checked':''}> 开启告警</label>
    <div class="adm-acts">${btn('保存','alSave',null,1)}${c.order.length?btn('逐个通道发送测试','alTest'):''}${c.enabled?btn('立即检查一次','alCheck'):''}</div>${tr}
    <div class="note">应用每 5 分钟检查下面的规则，同一轮的变化合并成一条消息：触发时发一次，12 小时仍未恢复再提醒，恢复时发「已恢复」。API 宕机、磁盘、备份和证书由服务器上的看门狗检查，记录也显示在下面。</div>
    <table class="adm-t al-rules"><thead><tr><th>规则</th><th>当前</th><th class="num"></th></tr></thead><tbody>${rules}</tbody></table>
    <h4 style="margin-top:14px">最近的告警</h4>${ev?`<table class="adm-t"><thead><tr><th>时间</th><th>来源</th><th>类型</th><th>内容</th><th>结果</th></tr></thead><tbody>${ev}</tbody></table>`:ADM.empty('还没有告警记录','配置好通道后，先点「逐个通道发送测试」')}</div>`;
}
const base=ADM.views.system;
ADM.views.system=()=>{const vw=base(),a=card();if(!a)return vw;const i=vw.findIndex(x=>x[0]==='prov');vw.splice(i<0?vw.length:i,0,['alerts',a]);return vw;};
async function run(fn,ok){try{const r=await fn();await load();if(ok)toast(typeof ok==='function'?ok(r):ok);return r;}catch(e){toast('没有成功：'+e.message);}}
Object.assign(A,{
  alSave(){const rules={};document.querySelectorAll('[data-al-rule]').forEach(x=>rules[x.dataset.alRule]=x.checked);
    run(()=>api('/alerts/config',{method:'PUT',json:{enabled:$('#al-en').checked,wa_to:v('al-wa-to'),wa_template:v('al-wa-tpl'),wa_lang:v('al-wa-lang'),
      cmb_phone:v('al-cmb-phone'),cmb_apikey:v('al-cmb-key')||null,webhook_url:v('al-url')||null,digest_hour:+$('#al-hour').value,rules}}),'告警设置已保存');},
  async alTest(){AL.test=null;const r=await run(()=>api('/alerts/test',{method:'POST'}),r=>r.ok?'测试消息都已送达，请查看 WhatsApp':'有通道没有送达，见下方结果');if(r){AL.test=r.results;ADM.render();}},
  alCheck(){run(()=>api('/alerts/check-now',{method:'POST'}),r=>r.sent.length?'已发送：'+r.sent.join('、'):'检查完成，没有需要发送的告警');},
  alClear(){if(!confirm('清除已保存的 Webhook 地址？'))return;run(()=>api('/alerts/config',{method:'PUT',json:{clear_webhook:true}}),'已清除 Webhook');}
});
})();
