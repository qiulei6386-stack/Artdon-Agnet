/* Soulighting AI Workflow Center · js/auth-ui.js — 账号登录/注册、Google 身份验证器 2FA 绑定与校验、管理员 RBAC 与广州同步状态 */
'use strict';
(function(){
const SAPI=window.__slApi;if(!SAPI)return;
const {B,api,refreshData,renderReal,rr}=SAPI;
const sm=(t,a,v,p)=>`<button class="sm${p?' pri':''}" data-act="${a}"${v!=null?` data-v="${v}"`:''}>${t}</button>`;
const ROLES=[['super_admin','超级管理员'],['admin','管理员'],['manager','主管'],['sales','外贸业务'],['engineer','工程技术'],['viewer','只读访客']];
let authMode='login',authUser='admin',authErr='',authOk=''; /* login | register */

SAPI.renderAuthBox=function(){
  const errBar=authErr?`<div class="warnbox" style="margin-bottom:8px;border-color:rgba(248,113,113,.65);color:#fca5a5">${esc(authErr)}</div>`:'';
  const okBar=authOk?`<div class="note" style="margin-bottom:8px;color:#6ee7b7">${esc(authOk)}</div>`:'';
  if(B.tok&&B.me){
    const mfaTag=B.me.totp_verified?tag('f','Google 2FA 已绑定'):B.me.require_2fa?tag('x','待绑定 2FA'):tag('u','未开启 2FA');
    const recBox=B.recoveryShow?`<div class="warnbox" style="margin-top:8px"><b>请立即保存以下 8 个一次性备用恢复码（仅显示这一次）：</b><div class="rec-codes" data-notr>${B.recoveryShow.map(c=>`<code>${esc(c)}</code>`).join('')}</div>${sm('我已保存并关闭','authCloseRecovery',null,1)}</div>`:'';
    const bindArea=B.voluntarySetup?`<div class="mfa-box"><b>绑定 Google 身份验证器（Google Authenticator）</b>
      <div class="qr-wrap"><div class="qr-box" data-notr>${B.voluntarySetup.qr_svg}</div><div><small class="mut">1. 打开手机 Google Authenticator 扫描左侧二维码，或手动输入密钥：</small><div class="frow" style="margin-top:4px"><code class="sec-code" data-notr>${esc(B.voluntarySetup.secret_manual)}</code>${sm('复制密钥','authCopySecret')}</div><div class="frow" style="margin-top:8px"><input id="mfa-code" placeholder="输入 6 位验证码" maxlength="6" style="width:150px" onkeydown="if(event.key==='Enter')A.authVerify2fa()">${btn('确认绑定','authVerify2fa',null,1)}${sm('取消','authCancelSetup')}</div></div></div></div>`:'';
    return `${errBar}${okBar}<div class="warnbox" style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
        <span>已登录：<b>${esc(B.me.display_name||B.user)}</b>（${esc(B.me.role||'admin')}）</span>${mfaTag}
        <span class="sp"></span>
        ${!B.me.totp_verified?sm('绑定 Google 验证器','authStartSetup',null,1):''}
        <button data-act="realLogout">退出登录</button></div>${recBox}${bindArea}`;
  }
  if(B.mfa){
    const qr=B.mfa.setup?`<div class="qr-wrap"><div class="qr-box" data-notr>${B.mfa.setup.qr_svg}</div><div><small class="mut"><b>首次开启 Google 验证：</b>用手机 Google Authenticator 扫描二维码（或手动输入密钥）后，填写下方 6 位动态码：</small><div class="frow" style="margin-top:4px"><code class="sec-code" data-notr>${esc(B.mfa.setup.secret_manual)}</code>${sm('复制密钥','authCopySecret')}</div></div></div>`:'';
    return `${errBar}${okBar}<div class="mfa-box"><b>需要 Google 身份验证器二次确认（${esc(B.mfa.username)}）</b>${qr}
      <div class="frow" style="margin-top:8px"><input id="mfa-code" placeholder="6 位动态码 或 备用恢复码" autocomplete="one-time-code" style="max-width:220px" onkeydown="if(event.key==='Enter')A.authVerify2fa()">${btn('验证并登录','authVerify2fa',null,1)}${sm('返回重登','authCancelMfa')}</div></div>`;
  }
  if(authMode==='register'){
    return `<div class="seg" style="margin-bottom:8px"><button data-act="authMode" data-v="login">账号登录</button><button class="on" data-act="authMode" data-v="register">注册新账号</button></div>${errBar}${okBar}
      <div class="grid2"><label class="fl">账号名<input id="rg-u" placeholder="3-32位字母/数字"></label><label class="fl">显示名称<input id="rg-n" placeholder="如 SUKIE / Leo"></label>
      <label class="fl">邮箱<input id="rg-e" placeholder="name@artdonlighting.com"></label><label class="fl">密码（≥10位含字母数字）<input id="rg-p" type="password"></label></div>
      <div class="frow" style="margin-top:8px">${btn('提交注册（待管理员审批）','authRegister',null,1)}</div>`;
  }
  return `<div class="seg" style="margin-bottom:8px"><button class="on" data-act="authMode" data-v="login">账号登录</button><button data-act="authMode" data-v="register">注册新账号</button></div>${errBar}${okBar}
    <div class="grid2"><label class="fl">账号<input id="ra-u" value="${esc(authUser||'admin')}"></label><label class="fl">密码<input id="ra-p" type="password" placeholder="输入密码" onkeydown="if(event.key==='Enter')A.realLogin()"></label></div>
    <div class="frow" style="margin-top:8px">${btn('登录工作台','realLogin',null,1)}<span class="note" style="margin:0">管理员与敏感权限账号自动要求 Google 验证</span></div>`;
};

SAPI.customTabs=function(){
  const base=[['status','状态与登录'],['quote','报价与订单'],['crm','客户与待办'],['doc','技术资料'],['llm','服务端模型']];
  if(B.me&&B.me.perms&&B.me.perms.can_manage_users)base.push(['users','账号与权限']);
  return base.map(([k,l])=>`<button class="${B.tab===k?'on':''}" data-act="realTab" data-v="${k}">${l}</button>`).join('');
};

async function loadUsersTab(){
  if(B._uLoading)return;B._uLoading=true;
  try{[B.users,B.gzUserSync,B.audits]=await Promise.all([api('/users'),api('/erp/users/status'),api('/auth/audit-logs')]);rr();}
  catch(e){toast(e.message);}finally{B._uLoading=false;}
}

SAPI.VIEWS.users=function(){
  if(!B.tok||!(B.me&&B.me.perms&&B.me.perms.can_manage_users))return '<div class="warnbox">仅管理员可管理账号与权限。</div>';
  if(!B.users){loadUsersTab();return '<div class="note">正在加载账号与安全审计列表…</div>';}
  const gz=B.gzUserSync||{gz_user_count:0,endpoint:'/api/v1/erp/users/sync'};
  const rows=B.users.map(u=>{
    const stTag=u.status==='active'?tag('f','启用'):u.status==='pending_approval'?tag('i','待审批'):tag('x','停用');
    const srcTag=u.source==='gz_erp'?tag('m','广州ERP'):u.source==='register'?tag('i','注册'):tag('u','本地');
    const rSel=u.role==='super_admin'?'<b>super_admin</b>':`<select data-act="userRole" data-v="${u.id}" onchange="A.userSetRole(${u.id},this.value)" style="width:auto;padding:1px 5px">${ROLES.filter(r=>r[0]!=='super_admin').map(([k,l])=>`<option value="${k}"${u.role===k?' selected':''}>${l}</option>`).join('')}</select>`;
    const mfaBtn=u.totp_verified?`<button class="sm" data-act="userReset2fa" data-v="${u.id}">重置2FA</button>`:'';
    const reqBtn=`<button class="sm${u.require_2fa?' pri':''}" data-act="userToggle2fa" data-v="${u.id}:${u.require_2fa?0:1}">${u.require_2fa?'必选Google验证 ✓':'指定Google验证'}</button>`;
    const stBtn=u.role==='super_admin'?'':u.status==='active'?`<button class="sm warn" data-act="userStatus" data-v="${u.id}:disabled">停用</button>`:`<button class="sm pri" data-act="userStatus" data-v="${u.id}:active">批准启用</button>`;
    return `<tr><td><b>${esc(u.username)}</b><br><small class="mut">${esc(u.display_name||'')}</small></td><td>${srcTag}</td><td>${rSel}</td><td>${stTag}</td><td>${u.totp_verified?tag('f','已绑'):tag('u','未绑')}</td><td style="white-space:nowrap">${reqBtn} ${mfaBtn} ${stBtn}</td></tr>`;
  }).join('');
  const aud=(B.audits||[]).slice(0,8).map(a=>`<tr><td>${esc(a.actor)}</td><td>${esc(a.action)}</td><td>${a.ok?tag('f','OK'):tag('x','拦截')}</td><td>${esc(a.detail)}</td></tr>`).join('');
  return `<div class="note">广州 ERP 账号拉取接口已就绪：<code>${esc(gz.endpoint)}</code>（当前已同步 <b>${gz.gz_user_count}</b> 个广州账号 · 仅限 <code>X-ERP-Sync-Token</code> + IP 白名单访问）</div>
    <h5>新建账号（本地授权）</h5>
    <div class="grid3"><input id="nu-u" placeholder="账号名"><input id="nu-n" placeholder="显示名称"><input id="nu-p" type="password" placeholder="初始密码(≥8位)"></div>
    <div class="frow" style="margin:6px 0"><select id="nu-r" style="max-width:140px">${ROLES.filter(r=>r[0]!=='super_admin').map(([k,l])=>`<option value="${k}">${l}</option>`).join('')}</select>
      <label style="display:inline-flex;align-items:center;gap:5px"><input id="nu-2fa" type="checkbox" style="width:auto"> 必须 Google 验证</label>${btn('创建账号','userCreate',null,1)}</div>
    <h5>账号列表（共 ${B.users.length} 个）</h5>
    <table class="t"><tr><th>账号</th><th>来源</th><th>角色</th><th>状态</th><th>2FA</th><th>操作</th></tr>${rows}</table>
    <h5>最近安全审计日志</h5>
    <table class="t"><tr><th>操作者</th><th>动作</th><th>结果</th><th>详情</th></tr>${aud||'<tr><td colspan="4" class="mut">暂无日志</td></tr>'}</table>`;
};

SAPI.doLogin=async function(){
  const uEl=$('#ra-u'),pEl=$('#ra-p'),username=(uEl&&uEl.value.trim())||'',password=(pEl&&pEl.value)||'';
  authUser=username||'admin';authErr='';authOk='';
  if(!username||!password){authErr='请输入账号和密码';renderReal();return toast(authErr);}
  try{
    const res=await api('/auth/login',{method:'POST',json:{username,password}});
    if(res.mfa_required){
      B.mfa={token:res.mfa_token,username:res.username,setup:null};
      if(res.mfa_setup_required){
        B.mfa.setup=await api('/auth/2fa/setup',{method:'POST',headers:{'X-MFA-Token':res.mfa_token},json:{mfa_token:res.mfa_token}});
      }
      renderReal();return toast(res.mfa_setup_required?'请用手机 Google Authenticator 扫描二维码绑定':'请完成 Google 身份验证器验证');
    }
    B.tok=res.token;B.mfa=null;localStorage.setItem('sl_jwt',B.tok);await refreshData();closeModal();toast('登录成功：已加载账号工作流与个人布局');
  }catch(e){authErr=e.message||'登录失败';renderReal();toast(authErr);}
};

Object.assign(A,{
  authMode(v){authMode=v;authErr='';authOk='';renderReal();},
  authCancelMfa(){B.mfa=null;authErr='';authOk='';renderReal();},
  authCancelSetup(){B.voluntarySetup=null;authErr='';authOk='';renderReal();},
  authCloseRecovery(){B.recoveryShow=null;if(S.modal==='real')renderReal();else closeModal();},
  authCopySecret(){
    const s=(B.mfa&&B.mfa.setup&&B.mfa.setup.secret_manual)||(B.voluntarySetup&&B.voluntarySetup.secret_manual)||'';
    if(!s)return toast('当前没有可复制的密钥');
    if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(s).then(()=>toast('已复制手动密钥，可粘贴到 Google Authenticator')).catch(()=>toast('请手动长按复制上方密钥'));}
    else toast('请手动选中并复制上方密钥');
  },
  async authStartSetup(){authErr='';authOk='';try{B.voluntarySetup=await api('/auth/2fa/setup',{method:'POST'});renderReal();}catch(e){authErr=e.message;renderReal();toast(e.message);}},
  async authVerify2fa(){
    const code=($('#mfa-code')||{}).value||'';
    if(!code.trim()){authErr='请输入 6 位 Google 验证码或备用恢复码';renderReal();return toast(authErr);}
    authErr='';authOk='';
    try{
      const hdr=B.mfa&&B.mfa.token?{'X-MFA-Token':B.mfa.token}:{};
      const res=await api('/auth/2fa/verify',{method:'POST',headers:hdr,json:{mfa_token:(B.mfa&&B.mfa.token)||'',code:code.trim()}});
      B.tok=res.token;B.mfa=null;B.voluntarySetup=null;localStorage.setItem('sl_jwt',B.tok);
      await refreshData();
      if(res.recovery_codes&&res.recovery_codes.length){B.recoveryShow=res.recovery_codes;B.tab='status';renderReal();toast('绑定成功！请务必保存一次性恢复码');}
      else{closeModal();toast('Google 身份验证通过，已进入个人工作台');}
    }catch(e){authErr=e.message||'验证码无效或已过期';renderReal();toast(authErr);}
  },
  async authRegister(){
    const uname=$('#rg-u').value.trim(),password=$('#rg-p').value;
    authErr='';authOk='';
    try{const r=await api('/auth/register',{method:'POST',json:{username:uname,display_name:$('#rg-n').value.trim(),email:$('#rg-e').value.trim(),password}});
      authMode='login';authUser=uname||'admin';authOk=r.message||'注册已提交，等待管理员审批后可登录';renderReal();toast(authOk);}catch(e){authErr=e.message||'注册失败';renderReal();toast(authErr);}
  },
  async userCreate(){
    try{await api('/users',{method:'POST',json:{username:$('#nu-u').value.trim(),display_name:$('#nu-n').value.trim(),password:$('#nu-p').value,role:$('#nu-r').value,require_2fa:$('#nu-2fa').checked}});
      B.users=null;await loadUsersTab();toast('账号创建成功');}catch(e){toast(e.message);}
  },
  async userStatus(v){const [id,st]=v.split(':');try{await api('/users/'+id,{method:'PATCH',json:{status:st}});B.users=null;await loadUsersTab();toast('状态已更新');}catch(e){toast(e.message);}},
  async userToggle2fa(v){const [id,req]=v.split(':');try{await api('/users/'+id,{method:'PATCH',json:{require_2fa:req==='1'}});B.users=null;await loadUsersTab();toast('2FA 策略已更新');}catch(e){toast(e.message);}},
  async userReset2fa(id){try{await api(`/users/${id}/reset-2fa`,{method:'POST'});B.users=null;await loadUsersTab();toast('已重置 2FA 并强制该账号重新绑定');}catch(e){toast(e.message);}},
  async userSetRole(id,role){try{await api('/users/'+id,{method:'PATCH',json:{role}});B.users=null;await loadUsersTab();toast('角色已更新');}catch(e){toast(e.message);}}
});
})();
