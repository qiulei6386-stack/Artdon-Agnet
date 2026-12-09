/* Soulighting AI Workflow Center · js/adm-alerts.js — 系统后台「系统与模型」里的告警通知：群机器人 Webhook、每日待办摘要、规则开关、测试与最近告警 */
'use strict';
(function(){
const SAPI=window.__slApi,ADM=window.ADM;if(!SAPI||!ADM||!ADM.views.system)return;
const {api}=SAPI;
const AL=window.AL={cfg:null,events:[],loading:false,err:''};
const KIND={fire:['x','触发'],remind:['i','仍未恢复'],resolve:['f','已恢复'],test:['m','测试'],digest:['u','每日摘要']};
const HOURS=[[-1,'关闭'],[8,'每天 08:00'],[9,'每天 09:00'],[10,'每天 10:00'],[18,'每天 18:00']];
async function load(){if(AL.loading)return;AL.loading=true;
  try{[AL.cfg,AL.events]=await Promise.all([api('/alerts/config'),api('/alerts/events?limit=20')]);AL.err='';}catch(e){AL.err=e.message;}
  AL.loading=false;if(ADM.open&&ADM.view==='system')ADM.render();}
function card(){
  if(!ADM.can('can_manage_llm'))return '';
  if(!AL.cfg){if(!AL.loading&&!AL.err)load();return `<div class="adm-card"><h4>告警通知</h4>${AL.err?`<div class="adm-warn">读取失败：${esc(AL.err)}</div>`:'<div class="note">正在读取…</div>'}</div>`;}
  const c=AL.cfg,firing=c.rules.filter(r=>r.firing&&r.enabled).length;
  const st=!c.webhook_set?tag('u','未配置'):c.enabled?(firing?tag('x',`开启 · ${firing} 项告警中`):tag('f','已开启 · 一切正常')):tag('i','已配置 · 未开启');
  const rules=c.rules.map(r=>`<tr><td><b>${esc(r.name)}</b><br><small class="mut">${esc(r.desc)}</small></td><td>${!c.enabled||!r.enabled?'<span class="mut">—</span>':r.firing?tag('x','告警中 '+r.value):tag('f','正常')}</td>
    <td class="num"><label class="al-sw"><input type="checkbox" data-al-rule="${esc(r.key)}"${r.enabled?' checked':''}> 检查</label></td></tr>`).join('');
  const ev=AL.events.map(e=>{const k=KIND[e.kind]||['u',e.kind];return `<tr><td>${esc(ADM.when(e.created_at))}</td><td>${e.source==='host'?'服务器':'应用'}</td><td>${tag(k[0],k[1])}</td><td>${esc(e.title)}</td>
    <td>${e.sent_ok?tag('f','已送达'):tag('x','未送达')}${e.error?` <small class="mut" data-notr>${esc(e.error)}</small>`:''}</td></tr>`;}).join('');
  return `<div class="adm-card al-card"><h4>告警通知 <small class="mut">出问题、有待办时推送到群聊</small><span class="sp"></span>${st}</h4>
    <div class="adm-form two">
      <label>群机器人 Webhook <small class="mut">${c.webhook_set?esc(c.channel_label)+'：'+esc(c.webhook_hint):'企业微信 / 钉钉 / 飞书'}</small>
        <input id="al-url" type="password" autocomplete="off" placeholder="${c.webhook_set?'已配置，留空不修改；粘贴新地址可替换':'粘贴群机器人的 Webhook 地址（https://…）'}"></label>
      <label>每日待办摘要 <small class="mut">北京时间</small><select id="al-hour">${HOURS.map(([h,t])=>`<option value="${h}"${+c.digest_hour===h?' selected':''}>${t}</option>`).join('')}</select></label>
    </div>
    <label class="al-sw al-main"><input type="checkbox" id="al-en"${c.enabled?' checked':''}> 开启告警</label>
    <div class="adm-acts">${btn('保存','alSave',null,1)}${c.webhook_set?btn('发送测试消息','alTest'):''}${c.enabled?btn('立即检查一次','alCheck'):''}${c.webhook_set?btn('清除 Webhook','alClear'):''}</div>
    <div class="note">应用每 5 分钟检查一次下面的规则：触发时发一次，12 小时仍未恢复再提醒，恢复时发「已恢复」。API 宕机、磁盘、备份和证书由服务器上的看门狗检查，记录也显示在下面。钉钉机器人如果设了「自定义关键词」，请填 <b data-notr>Artdon</b>。</div>
    <table class="adm-t al-rules"><thead><tr><th>规则</th><th>当前</th><th class="num"></th></tr></thead><tbody>${rules}</tbody></table>
    <h4 style="margin-top:14px">最近的告警</h4>${ev?`<table class="adm-t"><thead><tr><th>时间</th><th>来源</th><th>类型</th><th>内容</th><th>结果</th></tr></thead><tbody>${ev}</tbody></table>`:ADM.empty('还没有告警记录','开启后，第一条可以先点「发送测试消息」')}</div>`;
}
const base=ADM.views.system;
ADM.views.system=()=>{const v=base(),a=card();if(!a)return v;const i=v.findIndex(x=>x[0]==='prov');v.splice(i<0?v.length:i,0,['alerts',a]);return v;};
async function run(fn,ok){try{const r=await fn();await load();if(ok)toast(typeof ok==='function'?ok(r):ok);return r;}catch(e){toast('没有成功：'+e.message);}}
Object.assign(A,{
  alSave(){const url=($('#al-url')||{}).value||'',rules={};document.querySelectorAll('[data-al-rule]').forEach(x=>rules[x.dataset.alRule]=x.checked);
    run(()=>api('/alerts/config',{method:'PUT',json:{enabled:$('#al-en').checked,webhook_url:url.trim()||null,digest_hour:+$('#al-hour').value,rules}}),'告警设置已保存');},
  alTest(){run(()=>api('/alerts/test',{method:'POST'}),r=>r.ok?'测试消息已送达，请到群里查看':'没有送达：'+(r.error||'未知原因'));},
  alCheck(){run(()=>api('/alerts/check-now',{method:'POST'}),r=>r.sent.length?'已发送：'+r.sent.join('、'):'检查完成，没有需要发送的告警');},
  alClear(){if(!confirm('清除已保存的 Webhook 地址？告警会同时关闭。'))return;run(()=>api('/alerts/config',{method:'PUT',json:{enabled:false,clear_webhook:true}}),'已清除 Webhook');}
});
})();
