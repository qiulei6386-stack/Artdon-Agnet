/* Soulighting AI Workflow Center · js/adm-auth.js — 登录 / 注册 / Google 验证器（独立整屏），我的账号（2FA 绑定、改密码、我的权限）。接口沿用 routes_users 的两段式登录 */
'use strict';
(function(){
const SAPI=window.__slApi,ADM=window.ADM;if(!SAPI||!ADM)return;
const {B,api,refreshData,injectBtn}=SAPI;
const AU={open:false,mode:'login',msg:'',ok:'',busy:false,codes:null};
let root=null;
function shell(){if(root)return root;root=document.createElement('div');root.id='authx';root.hidden=true;
  root.innerHTML=`<div class="au-card"><aside class="au-side"><h2>Artdon AI<br>Workflow Center</h2><p>从找客户、背调、开发信，到报价、订单和技术资料，一个地方完成。</p>
      <ul><li>入库、对外发送、报价都要有人确认</li><li>管理员和有审批权限的账号，登录时需要 Google 验证器</li><li>新注册的账号由管理员批准后才能使用</li></ul><small class="au-health"></small></aside>
    <section class="au-main"><button class="ghost au-x" data-act="authxClose" aria-label="关闭">✕</button><div class="au-tabs"></div><div class="au-form"></div></section></div>`;
  document.body.append(root);
  root.addEventListener('keydown',e=>{if(e.key==='Enter'&&e.target.tagName==='INPUT'){e.preventDefault();A[{login:'authxLogin',register:'authxRegister',mfa:'authxVerify'}[AU.mode]||'authxLogin']();}});
  return root;}
const field=(id,label,type,ph,ac)=>`<label class="au-f"><span>${label}</span><input id="${id}" type="${type||'text'}" placeholder="${ph||''}" autocomplete="${ac||'off'}"></label>`;
/* 二维码与密钥：服务端生成的 SVG，首次绑定时显示 */
ADM.qrBox=s=>`<div class="au-qr"><div class="au-qrimg" data-notr>${s.qr_svg}</div><div><b>首次使用：绑定 Google 验证器</b><ol><li>手机打开 Google Authenticator，扫描左边的二维码</li><li>扫不了就手动输入密钥：</li></ol><code data-notr>${esc(s.secret_manual)}</code> <button class="ghost sm" data-act="authxCopy" data-v="${esc(s.secret_manual)}">复制</button></div></div>`;
ADM.codesBox=codes=>`<div class="au-codes"><b>请立即保存这 ${codes.length} 个一次性备用恢复码</b><p>手机丢失或换机时用它登录。只显示这一次。</p><div data-notr>${codes.map(c=>`<code>${esc(c)}</code>`).join('')}</div></div>`;
function paint(){
  const r=shell();r.hidden=!AU.open;if(!AU.open)return;
  const h=B.health;setText(r.querySelector('.au-health'),h?(h.db==='ok'?'服务正常':'服务暂时连不上，请稍后再试'):'');
  setHTML(r.querySelector('.au-tabs'),AU.mode==='login'||AU.mode==='register'?[['login','登录'],['register','注册账号']].map(([k,l])=>`<button class="${AU.mode===k?'on':''}" data-act="authxMode" data-v="${k}">${l}</button>`).join(''):`<button class="on">${AU.mode==='mfa'?'Google 身份验证':AU.mode==='codes'?'备用恢复码':'注册'}</button>`);
  const msg=`<div class="au-msg ${AU.msg?'bad':AU.ok?'ok':''}">${esc(AU.msg||AU.ok||'')}</div>`,m=B.mfa||{};
  const form=AU.mode==='login'?`${field('au-u','账号','text','','username')}${field('au-p','密码','password','','current-password')}${msg}
      <button class="pri au-go" data-act="authxLogin">登录</button><p class="au-hint">还没有账号？<button class="ghost sm" data-act="authxMode" data-v="register">注册一个</button></p>`
    :AU.mode==='register'?`${field('au-rn','姓名','text','例如：王小明','name')}${field('au-ru','账号名','text','3–32 位字母、数字','username')}${field('au-re','邮箱（可选）','email','','email')}
      ${field('au-rp','密码','password','至少 10 位，含字母和数字','new-password')}${field('au-rp2','再输一次密码','password','','new-password')}${msg}
      <button class="pri au-go" data-act="authxRegister">提交注册申请</button><p class="au-hint">提交后由管理员批准并分配角色，批准前不能登录。</p>`
    :AU.mode==='mfa'?`<p class="au-hint">账号 <b data-notr>${esc(m.username||'')}</b> 需要 Google 验证器二次确认。</p>${m.setup?ADM.qrBox(m.setup):''}${field('au-code','6 位动态码'+(m.setup?'':' 或备用恢复码'),'text','','one-time-code')}${msg}
      <button class="pri au-go" data-act="authxVerify">验证并登录</button><p class="au-hint"><button class="ghost sm" data-act="authxMode" data-v="login">← 换个账号登录</button></p>`
    :AU.mode==='codes'?`${ADM.codesBox(AU.codes||[])}<button class="pri au-go" data-act="authxCodesDone">我已保存，进入系统</button>`
    :`<div class="au-done"><i>✓</i><h3>申请已提交</h3><p>管理员批准并分配角色后，你就可以用刚才的账号和密码登录。</p><button class="pri au-go" data-act="authxMode" data-v="login">返回登录</button></div>`;
  /* 只在切换步骤时重建表单，避免输入中的内容被重画清掉；提示信息单独更新 */
  const f=r.querySelector('.au-form');if(f._m!==AU.mode){f._m=AU.mode;f.innerHTML=form;const first=f.querySelector('input');if(first)setTimeout(()=>first.focus(),60);}
  else{const el=f.querySelector('.au-msg');if(el){el.className='au-msg '+(AU.msg?'bad':AU.ok?'ok':'');el.textContent=AU.msg||AU.ok||'';}}
}
ADM.showAuth=()=>{AU.open=true;AU.msg='';if(B.mfa&&B.mfa.token)AU.mode='mfa';paint();};
ADM.onLogout=()=>{ADM.open=false;ADM.users=null;ADM.audit=null;injectBtn();ADM.render();};
const v=id=>{const el=document.getElementById(id);return el?el.value:'';};
async function enter(res,name){B.tok=res.token;B.mfa=null;localStorage.setItem('sl_jwt',B.tok);await refreshData();
  if(res.recovery_codes&&res.recovery_codes.length){AU.codes=res.recovery_codes;AU.mode='codes';AU.msg='';return paint();}
  AU.open=false;AU.mode='login';shell().querySelector('.au-form')._m=null;paint();toast('登录成功，'+(res.display_name||name||''));}
Object.assign(A,{
  authxClose(){AU.open=false;paint();},
  authxMode(m){AU.mode=m;AU.msg='';AU.ok='';if(m==='login')B.mfa=null;paint();},
  authxCopy(s){navigator.clipboard.writeText(s).then(()=>toast('已复制密钥'),()=>toast('复制失败，请手动选择'));},
  async authxLogin(){if(AU.busy)return;const u=v('au-u').trim(),p=v('au-p');if(!u||!p){AU.msg='请输入账号和密码';return paint();}
    AU.busy=true;AU.msg='';try{const res=await api('/auth/login',{method:'POST',json:{username:u,password:p}});
      if(res.mfa_required){B.mfa={token:res.mfa_token,username:res.username,setup:null};
        if(res.mfa_setup_required)B.mfa.setup=await api('/auth/2fa/setup',{method:'POST',headers:{'X-MFA-Token':res.mfa_token},json:{mfa_token:res.mfa_token}});
        AU.mode='mfa';return paint();}
      await enter(res,u);}
    catch(e){AU.msg=e.message;paint();}finally{AU.busy=false;}},
  async authxVerify(){if(AU.busy)return;const code=v('au-code').trim();if(!code){AU.msg='请输入验证码';return paint();}
    AU.busy=true;AU.msg='';try{const t=(B.mfa||{}).token||'',name=(B.mfa||{}).username;await enter(await api('/auth/2fa/verify',{method:'POST',headers:t?{'X-MFA-Token':t}:{},json:{mfa_token:t,code}}),name);}
    catch(e){AU.msg=e.message;paint();}finally{AU.busy=false;}},
  authxCodesDone(){AU.codes=null;AU.open=false;AU.mode='login';shell().querySelector('.au-form')._m=null;paint();toast('已进入系统');},
  async authxRegister(){if(AU.busy)return;const pw=v('au-rp');if(pw!==v('au-rp2')){AU.msg='两次输入的密码不一样';return paint();}
    AU.busy=true;AU.msg='';try{await api('/auth/register',{method:'POST',json:{username:v('au-ru').trim(),password:pw,display_name:v('au-rn').trim(),email:v('au-re').trim()}});AU.mode='done';paint();}
    catch(e){AU.msg=e.message;paint();}finally{AU.busy=false;}},
  admLogout(){if(B.tok)api('/auth/logout',{method:'POST'}).catch(()=>{});B.tok='';B.me=null;B.user='';B.mfa=null;B.workflows=[];B.users=null;if(ADM.au){ADM.au.data=null;ADM.au.my=null;}localStorage.removeItem('sl_jwt');if(B.ws){try{B.ws.close();}catch(_){}}if(window.WF&&WF.resetBar)WF.resetBar();ADM.onLogout();AU.mode='login';ADM.showAuth();toast('已退出');},
  async admPwSave(){const o=v('me-old'),n=v('me-new');if(n!==v('me-new2'))return toast('两次输入的新密码不一样');
    try{const r=await api('/auth/change-password',{method:'POST',json:{old_password:o,new_password:n}});B.tok=r.token;localStorage.setItem('sl_jwt',B.tok);
      ['me-old','me-new','me-new2'].forEach(id=>document.getElementById(id).value='');await refreshData();ADM.render();toast('密码已修改，其他设备需要重新登录');}catch(e){toast('没有成功：'+e.message);}},
  async adm2faStart(){try{ADM.setup=await api('/auth/2fa/setup',{method:'POST'});ADM.render();}catch(e){toast('没有成功：'+e.message);}},
  adm2faCancel(){ADM.setup=null;ADM.render();},
  async adm2faVerify(){const code=v('me-code').trim();if(!code)return toast('请输入 6 位验证码');
    try{const res=await api('/auth/2fa/verify',{method:'POST',json:{code}});B.tok=res.token;localStorage.setItem('sl_jwt',B.tok);ADM.setup=null;ADM.codes=res.recovery_codes||null;await refreshData();ADM.render();toast('Google 验证器已绑定');}catch(e){toast('没有成功：'+e.message);}},
  adm2faCodesDone(){ADM.codes=null;ADM.render();}
});
ADM.views.me=()=>{const me=B.me||{},R=ADM.roles||{},perms=R.perms||[],mine=perms.filter(p=>(me.perms||{})[p.key]),not=perms.filter(p=>!(me.perms||{})[p.key]),env=R.env_admin===me.sub;
  const fa=ADM.codes?`${ADM.codesBox(ADM.codes)}<div class="adm-acts">${btn('我已保存','adm2faCodesDone',null,1)}</div>`
    :ADM.setup?`${ADM.qrBox(ADM.setup)}<div class="adm-form two"><label>6 位动态码<input id="me-code" maxlength="6" autocomplete="one-time-code"></label></div><div class="adm-acts">${btn('确认绑定','adm2faVerify',null,1)}${btn('取消','adm2faCancel')}</div>`
    :me.totp_verified?`<p>${tag('f','已绑定')} 登录时需要输入手机上的 6 位动态码。换手机或丢失时，请管理员在「账号与权限」里重置。</p>`
    :`<p>${me.require_2fa?tag('x','必须绑定'):tag('u','未开启')} 绑定后，登录除了密码还要输入手机上的动态码，账号更安全。</p><div class="adm-acts">${btn('绑定 Google 验证器','adm2faStart',null,1)}</div>`;
  return [['card',`<div class="adm-two"><div class="adm-card"><h4>账号资料</h4>${ADM.kv([['账号',`<span data-notr>${esc(me.sub||'')}</span>`],['姓名',`<span data-notr>${esc(me.display_name||'')}</span>`],['邮箱',me.email?`<span data-notr>${esc(me.email)}</span>`:'<span class="mut">未填写</span>'],['身份',`${ADM.roleTag(me.role)}${me.role==='super_admin'?'':' · 已授 '+mine.length+' 项'}`],
        ['负责国家',`<span>${esc(ADM.permsUI&&ADM.permsUI.ctrySummary?ADM.permsUI.ctrySummary(me.allowed_countries):(me.allowed_countries&&me.allowed_countries.length?me.allowed_countries.join('、'):'全部国家（不限）'))}</span>`],
        ['来源',{gz_erp:'广州 ERP 同步',register:'自行注册',local:'管理员创建'}[me.source]||esc(me.source||'')],me.gz_dept?['部门',esc(me.gz_dept)]:null])}<small class="mut">权限与负责国家范围均按账号单独配置，如需调整请联系管理员。</small>
      <h4 style="margin-top:16px">Google 验证器（2FA）</h4>${fa}</div>
    <div class="adm-card"><h4>修改密码</h4>${env?'<p class="mut">这是服务器内置的超级管理员，密码写在服务器的配置里，每次启动都会按配置重置，所以不能在这里修改。</p>'
      :`<div class="adm-form"><label>当前密码<input id="me-old" type="password" autocomplete="current-password"></label><label>新密码<input id="me-new" type="password" placeholder="至少 10 位，含字母和数字" autocomplete="new-password"></label>
        <label>再输一次<input id="me-new2" type="password" autocomplete="new-password"></label></div><div class="adm-acts">${btn('修改密码','admPwSave',null,1)}</div><small class="mut">修改后，其他设备上的登录会立即失效。</small>`}</div></div>`],
    ['perm',`<div class="adm-card"><h4>我能做什么（按 Agent 分组）</h4>${ADM.permsUI?ADM.permsUI.renderMyPerms(me):`<div class="adm-perms">${mine.map(p=>`<span class="y">✓ ${esc(p.label)}</span>`).join('')}${not.map(p=>`<span class="n">— ${esc(p.label)}</span>`).join('')}</div>`}</div>`],
    ['mylog',ADM.auditUI?ADM.auditUI.renderMyActivity():'']];};
})();
