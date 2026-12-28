/* Soulighting AI Workflow Center · js/adm-users.js — 系统后台：账号与逐项授权管理（不再按职位/部门授权，每个账号单独勾选） */
'use strict';
(function(){
const SAPI=window.__slApi,ADM=window.ADM;if(!SAPI||!ADM)return;
const {B,api}=SAPI;
const ST={pending_approval:['i','待审批'],active:['f','正常'],disabled:['u','已停用']},SRC={gz_erp:['m','广州 ERP'],register:['i','注册'],local:['u','本地']};
const ust=s=>{const v=ST[s]||['u',s];return tag(v[0],v[1]);};
const ACT={register:'提交注册',login_ok:'登录成功',login_fail:'登录失败',login_locked:'登录被锁定',login_mfa_challenge:'等待 2FA','2fa_ok':'2FA 通过','2fa_fail':'2FA 失败','2fa_locked':'2FA 被锁定',google_ok:'Google 登录',google_unmatched:'Google 未授权',
  user_create:'新建账号',user_patch:'修改账号/授权',user_reset_2fa:'重置 2FA',user_reset_password:'重置密码',password_change:'修改密码',password_change_fail:'改密码失败'};
const matrix=()=>ADM.permsUI?ADM.permsUI.renderMatrix():'<div class="note">读取中…</div>';
function permBadge(u){
  if(u.role==='super_admin')return `${tag('x','超级管理员')}<br><small class="mut">固定全部权限 · 全部国家</small>`;
  const s=ADM.permsUI?ADM.permsUI.ovStats(u):{total:u.perm_count||0,all:u.perm_total||44};
  const ct=ADM.permsUI&&ADM.permsUI.ctryTags?`<div class="pm-ctry-mini">🌍 ${ADM.permsUI.ctryTags(u)}</div>`:'';
  return `${tag('m','普通账号')}<br><small class="mut">已授权 <b>${s.total}</b> / ${s.all} 项</small>${ct}`;
}
function pendingCard(u){return `<div class="adm-req"><div><b data-notr>${esc(u.display_name||u.username)}</b> <small data-notr>@${esc(u.username)}${u.email?' · '+esc(u.email):''}</small><p class="mut">申请时间 ${esc(ADM.when(u.created_at))} · 批准后默认 0 权限，请在权限表逐项勾选</p></div>
    <div class="adm-acts">${btn('批准','admUApprove',u.id,1)}${btn('拒绝','admUStatus',u.id+':disabled')}</div></div>`;}
function userRow(u){const self=u.id===(B.me||{}).uid,sup=u.role==='super_admin',src=SRC[u.source]||['u',u.source],editing=ADM.pm&&ADM.pm.uUid===u.id;
  return `<tr class="${u.status!=='active'?'dim':''}${editing?' on':''}"><td><b data-notr>${esc(u.display_name||u.username)}</b>${self?' <small class="mut">（我）</small>':''}<br><small data-notr>@${esc(u.username)}${u.email?' · '+esc(u.email):''}${u.gz_dept?' · '+esc(u.gz_dept):''}</small></td>
    <td>${permBadge(u)}</td>
    <td>${ust(u.status)} ${tag(src[0],src[1])}</td>
    <td>${u.totp_verified?tag('f','已绑定'):u.must_use_2fa?tag('i','待绑定'):tag('u','未开启')}${sup||self?'':`<br><button class="ghost sm" data-act="admU2fa" data-v="${u.id}:${u.require_2fa?0:1}">${u.require_2fa?'✓ 已指定必须使用':'指定必须使用'}</button>`}</td>
    <td>${esc(ADM.when(u.last_login_at))}</td>
    <td class="adm-acts">${btn('📋 日志','auOpenUser',u.username)}${sup?'':u.status==='active'?`${btn('⚙ 授权','pmUserOpen',u.id,editing)}${self?'':btn('重置密码','admUReset',u.id)}${!self&&u.totp_verified?btn('重置 2FA','admUReset2fa',u.id):''}${self?'':btn('停用','admUStatus',u.id+':disabled')}`:btn('重新启用','admUStatus',u.id+':active',1)}</td></tr>`;}
ADM.views.users=()=>{
  const can=ADM.can('can_manage_users'),tab=ADM.tab.users||(can?'list':'matrix');
  const tabs=`<div class="adm-bar"><nav class="seg">${[['list','账号'],['matrix','权限表'],['audit','操作日志']].map(([k,l])=>`<button class="${tab===k?'on':''}" data-act="admTab" data-v="users:${k}">${l}</button>`).join('')}</nav>${tab==='list'&&can?ADM.search('users','搜索姓名、账号'):''}</div>`;
  const us=ADM.users,editU=ADM.pm&&ADM.pm.uUid&&us?us.find(u=>u.id===ADM.pm.uUid):null;
  if(tab==='matrix')return [['tabs',tabs],['mx',`<div class="adm-split${editU?' has':''}"><div class="adm-card flush adm-list">${matrix()}</div>${editU&&ADM.permsUI?ADM.permsUI.renderUserDrawer(editU):''}</div>`]];
  if(!can)return [['tabs',tabs],['no',ADM.empty('只有管理员可以管理账号','你可以在「权限表」里查看自己被单独授予的权限')]];
  if(tab==='audit'){if(ADM.auditUI)return [['tabs',tabs],...ADM.auditUI.renderTab()];const a=ADM.audit||[];return [['tabs',tabs],['audit',a.length?`<div class="adm-card flush"><table class="adm-t"><thead><tr><th>时间</th><th>操作人</th><th>操作</th><th>结果</th><th>对象</th><th>说明</th><th>IP</th></tr></thead><tbody>${a.map(x=>`<tr><td>${esc(ADM.when(x.created_at))}</td><td data-notr>${esc(x.actor)}</td><td>${esc(ACT[x.action]||x.action)}</td><td>${x.ok?tag('f','成功'):tag('x','拦截')}</td><td data-notr>${esc(x.target)}</td><td data-notr>${esc(x.detail)}</td><td data-notr>${esc(x.ip)}</td></tr>`).join('')}</tbody></table></div>`:ADM.empty('还没有操作日志')]];}
  if(!us)return [['tabs',tabs],['load','<div class="note">读取中…</div>']];
  const pend=us.filter(u=>u.status==='pending_approval'),rest=us.filter(u=>u.status!=='pending_approval'&&ADM.match('users',u.username,u.display_name,u.email)),gz=ADM.gz;
  const temp=ADM.temp?`<div class="adm-temp"><div><b>${esc(ADM.temp.who)} 的一次性临时密码</b><p>只显示这一次。请当面或用安全的方式交给本人，并提醒对方登录后在「我的账号」里修改。</p><code data-notr>${esc(ADM.temp.pw)}</code></div><div class="adm-acts">${btn('复制','admTempCopy',null,1)}${btn('我已记下，关闭','admTempClose')}</div></div>`:'';
  return [['tabs',tabs],['temp',temp],
    ['pend',pend.length?`<div class="adm-card hot"><h4>待审批的注册申请 <em>${pend.length}</em></h4>${pend.map(pendingCard).join('')}</div>`:''],
    ['new',`<details class="adm-card adm-fold"><summary>＋ 直接新建账号（默认 0 权限，创建后逐项勾选授权）</summary><div class="adm-form two"><label>账号名<input id="nu-u" placeholder="3–32 位字母、数字"></label><label>姓名<input id="nu-n"></label></div>
      <div class="adm-acts"><label class="adm-ck"><input id="nu-2fa" type="checkbox"> 必须使用 Google 验证器</label>${btn('创建账号','admUCreate',null,1)}</div></details>`],
    ['list',`<div class="adm-split${editU?' has':''}"><div class="adm-card flush adm-list"><table class="adm-t"><thead><tr><th>账号</th><th>身份 / 已授权限</th><th>状态 / 来源</th><th>2FA</th><th>上次登录</th><th></th></tr></thead><tbody>${rest.map(userRow).join('')}</tbody></table></div>${editU&&ADM.permsUI?ADM.permsUI.renderUserDrawer(editU):''}</div>`],
    ['gz',gz?`<p class="mut adm-foot">广州 ERP 账号同步：已同步 ${gz.gz_user_count} 个账号${gz.last_sync_at?' · 最近 '+esc(ADM.when(gz.last_sync_at)):''}（新增账号默认 0 权限，需在「权限表」逐项授权）。</p>`:'']];
};
const val=id=>document.getElementById(id).value,find=id=>(ADM.users||[]).find(x=>x.id===+id)||{},nm=u=>u.display_name||u.username;
const patch=(id,body,ok)=>ADM.run(()=>api('/users/'+id,{method:'PATCH',json:body}),ok);
const tempPw=()=>{const a=new Uint8Array(12);crypto.getRandomValues(a);return 'T'+[...a].map(x=>'abcdefghjkmnpqrstuvwxyz23456789'[x%31]).join('')+'9';};
Object.assign(A,{
  admUApprove(id){patch(id,{status:'active',role:'member',permissions:{}},'已批准。请点该账号的「⚙ 授权」或到「权限表」单独勾选权限');},
  admUStatus(v){const [id,st]=v.split(':'),u=find(id);if(st==='disabled'&&!confirm(u.status==='pending_approval'?`拒绝 ${nm(u)} 的注册申请？`:`停用 ${nm(u)}？对方会立刻被退出，数据保留。`))return;
    patch(id,{status:st},st==='disabled'?(u.status==='pending_approval'?'已拒绝':'已停用'):'已重新启用');},
  admU2fa(v){const [id,on]=v.split(':');patch(id,{require_2fa:on==='1'},on==='1'?'已指定：下次登录必须绑定 Google 验证器':'已取消指定');},
  admUReset2fa(id){const u=find(id);if(!confirm(`重置 ${nm(u)} 的 Google 验证器？对方需要重新绑定，现有登录失效。`))return;ADM.run(()=>api(`/users/${id}/reset-2fa`,{method:'POST'}),'已重置 2FA');},
  async admUReset(id){const u=find(id);if(!confirm(`重置 ${nm(u)} 的密码？对方现有的登录会失效。`))return;
    const r=await ADM.run(()=>api(`/users/${id}/reset-password`,{method:'POST'}));if(r){ADM.temp={who:nm(u),pw:r.temp_password};ADM.render();}},
  async admUCreate(){const name=val('nu-u').trim(),pw=tempPw(),who=val('nu-n').trim()||name;
    const r=await ADM.run(()=>api('/users',{method:'POST',json:{username:name,display_name:val('nu-n').trim(),password:pw,role:'member',require_2fa:document.getElementById('nu-2fa').checked,permissions:{}}}));
    if(r){ADM.temp={who,pw};document.getElementById('nu-u').value='';document.getElementById('nu-n').value='';ADM.render();toast('账号已创建，请点「⚙ 授权」勾选所需权限');}},
  admTempCopy(){navigator.clipboard.writeText(ADM.temp.pw).then(()=>toast('已复制'),()=>toast('复制失败，请手动选择'));},
  admTempClose(){ADM.temp=null;ADM.render();}
});
})();
