/* Soulighting AI Workflow Center · js/adm-perms.js — 按 Agent 分组的可编辑角色权限表、个人细粒度权限抽屉、我的权限视图 */
'use strict';
(function(){
const SAPI=window.__slApi,ADM=window.ADM;if(!SAPI||!ADM)return;
const {B,api}=SAPI;
const PM=ADM.pm={ag:'',risk:'',fold:{},edit:false,draft:null,dirtyRoles:{},uUid:null,uDraft:null,uAg:'',uFold:{}};
const RISK_LBL={critical:['crit','高危·2FA'],sensitive:['sens','敏感'],normal:['','常规']};
const riskTag=r=>{const v=RISK_LBL[r]||['',''];return v[1]&&r!=='normal'?`<em class="pm-risk ${v[0]}">${v[1]}</em>`:'';};
const roleData=()=>ADM.roles||null;
const cloneMat=m=>{const o={};Object.keys(m||{}).forEach(r=>{o[r]={...m[r]};});return o;};
const ovStats=(ov)=>{let plus=0,minus=0;Object.values(ov||{}).forEach(v=>{if(v===true)plus++;else if(v===false)minus++;});return {plus,minus,total:plus+minus};};
const matchPerm=(q,ag,p)=>{const s=(q||'').trim().toLowerCase();return !s||[ag.name,ag.desc,p.key,p.label,p.desc].some(x=>String(x||'').toLowerCase().includes(s));};

function calcDirtyCount(){
  const R=roleData();if(!R||!PM.draft)return 0;
  let n=0;PM.dirtyRoles={};
  R.roles.forEach(ro=>{
    if(ro.locked)return;
    const base=(R.role_matrix||{})[ro.key]||{},cur=PM.draft[ro.key]||{};
    Object.keys(base).forEach(k=>{if(!!cur[k]!==!!base[k]){n++;PM.dirtyRoles[ro.key]=true;}});
  });
  return n;
}

function renderMatrix(){
  const R=roleData();if(!R)return '<div class="note">权限表读取中…</div>';
  const agents=R.agents||[],roles=R.roles||[],canEdit=!!(R.can_edit_roles||ADM.can('can_manage_users'));
  const mat=PM.edit&&PM.draft?PM.draft:(R.role_matrix||{}),baseMat=R.role_matrix||{},dirtyN=PM.edit?calcDirtyCount():0;
  const q=ADM.q.pm||'',allAg=agents.map(a=>[a.key,`${a.icon} ${a.name}`]);
  const agChips=`<div class="adm-chips pm-chips"><button class="${!PM.ag?'on':''}" data-act="pmFilterAg" data-v="">全部 Agent <i>${agents.length}</i></button>${allAg.map(([k,l])=>`<button class="${PM.ag===k?'on':''}" data-act="pmFilterAg" data-v="${k}">${esc(l)}</button>`).join('')}</div>`;
  const riskChips=`<div class="adm-chips">${[['','全部风险'],['critical','高危·2FA'],['sensitive','敏感'],['normal','常规']].map(([k,l])=>`<button class="${PM.risk===k?'on':''}" data-act="pmFilterRisk" data-v="${k}">${l}</button>`).join('')}</div>`;
  const editBar=canEdit?(PM.edit
    ?`<div class="adm-acts pm-eacts"><span class="mut">${dirtyN?`已修改 <b>${dirtyN}</b> 项（${Object.keys(PM.dirtyRoles).length} 个角色）`:'点击单元格或 Agent 数量徽章即可切换'}</span>${btn('取消','pmEditCancel')}${btn(`保存修改${dirtyN?` (${dirtyN})`:''}`,'pmEditSave',null,1)}</div>`
    :`<div class="adm-acts pm-eacts">${btn('✎ 编辑角色默认权限','pmEditStart',null,1)}</div>`):'';
  const bar=`<div class="pm-bar"><div class="pm-toprow">${riskChips}${ADM.search('pm','搜索 Agent、权限名或说明')}${editBar}</div>${agChips}</div>`;
  const head=`<thead><tr><th class="pm-col-p">Agent / 权限项</th>${roles.map(r=>`<th class="c pm-col-r${PM.dirtyRoles[r.key]?' dirty':''}"><div>${esc(r.label)}</div>${r.locked?'<small class="mut">固定全权</small>':r.customized?`<small class="pm-cust">已自定义</small>${canEdit&&PM.edit?` <button class="link-btn" data-act="pmRoleReset" data-v="${r.key}" title="恢复系统默认">还原</button>`:''}`:'<small class="mut">默认</small>'}</th>`).join('')}</tr></thead>`;
  let shownAgents=0,shownPerms=0;
  const bodyRows=agents.map(ag=>{
    if(PM.ag&&PM.ag!==ag.key)return '';
    const ps=(ag.perms||[]).filter(p=>(!PM.risk||p.risk===PM.risk)&&matchPerm(q,ag,p));
    if(!ps.length)return '';
    shownAgents++;shownPerms+=ps.length;
    const folded=!!PM.fold[ag.key]&&!q;
    const agHead=`<tr class="pm-ag${folded?' folded':''}"><td class="pm-ag-t" data-act="pmToggleAg" data-v="${ag.key}"><i class="pm-car">${folded?'▸':'▾'}</i><span class="pm-ic">${ag.icon}</span><b>${esc(ag.name)}</b><small>${esc(ag.desc)}</small></td>${roles.map(r=>{
      const on=(ag.perms||[]).filter(p=>!!(mat[r.key]||{})[p.key]).length,tot=(ag.perms||[]).length;
      const cls=on===tot?'full':on>0?'part':'none';
      return PM.edit&&!r.locked?`<td class="c"><button class="pm-cnt ${cls}" data-act="pmToggleGroupRole" data-v="${ag.key}:${r.key}" title="点击批量切换「${esc(ag.name)}」下全部权限">${on}/${tot}</button></td>`
        :`<td class="c"><span class="pm-cnt ${cls}">${on}/${tot}</span></td>`;
    }).join('')}</tr>`;
    if(folded)return agHead;
    const pRows=ps.map(p=>`<tr class="pm-row"><td><div class="pm-pname"><b>${esc(p.label)}</b>${riskTag(p.risk)}</div><small class="pm-pdesc" data-notr>${esc(p.desc)} <span class="pm-key">${esc(p.key)}</span></small></td>${roles.map(r=>{
      const val=!!(mat[r.key]||{})[p.key],isDirty=PM.edit&&!r.locked&&(val!==!!(baseMat[r.key]||{})[p.key]);
      if(PM.edit&&!r.locked){
        return `<td class="c"><button class="pm-cell ${val?'on':'off'}${isDirty?' dirty':''}" data-act="pmToggleCell" data-v="${r.key}:${p.key}" title="${esc(r.label)} · ${esc(p.label)}">${val?'✓':'—'}</button></td>`;
      }
      return `<td class="c">${val?'<b class="y">✓</b>':'<span class="n">—</span>'}</td>`;
    }).join('')}</tr>`).join('');
    return agHead+pRows;
  }).join('');
  const table=shownPerms?`<div class="pm-scroll"><table class="adm-t adm-mx pm-mx">${head}<tbody>${bodyRows}</tbody></table></div>`:ADM.empty('没有匹配的 Agent 或权限','请清空筛选条件重试');
  return `${bar}${table}<p class="mut adm-foot">共 ${shownAgents} 个 Agent / ${shownPerms} 项细粒度权限。角色默认权限对同角色全部账号生效；如需对某个员工单独放行或禁用，请在「账号」页点击「⚙ 权限」。标有 <em class="pm-risk crit">高危·2FA</em> 的权限会自动要求绑定 Google 验证器。</p>`;
}

function userDraftState(u){
  if(!u||PM.uUid!==u.id)return null;
  if(!PM.uDraft)PM.uDraft={...(u.permissions_json||{})};
  return PM.uDraft;
}

function renderUserDrawer(u){
  const R=roleData();if(!R||!u)return '';
  const agents=R.agents||[],roleBase=u.role_perms||(R.role_matrix||{})[u.role]||{},ov=userDraftState(u)||{};
  const q=ADM.q.pmu||'',st=ovStats(ov);
  const newCrit=!u.totp_verified&&!u.must_use_2fa&&(R.perms||[]).some(p=>p.risk==='critical'&&ov[p.key]===true&&!roleBase[p.key]);
  const warn=newCrit?`<div class="adm-warn">⚠ 已单独授予 <b>高危·2FA</b> 权限，保存后 <b>${esc(u.display_name||u.username)}</b> 下次登录将被强制要求绑定 Google 验证器。</div>`:'';
  const agChips=`<div class="adm-chips pm-chips sm"><button class="${!PM.uAg?'on':''}" data-act="pmUserAg" data-v="">全部</button>${agents.map(a=>`<button class="${PM.uAg===a.key?'on':''}" data-act="pmUserAg" data-v="${a.key}">${a.icon}</button>`).join('')}</div>`;
  const sections=agents.map(ag=>{
    if(PM.uAg&&PM.uAg!==ag.key)return '';
    const ps=(ag.perms||[]).filter(p=>matchPerm(q,ag,p));if(!ps.length)return '';
    const onCnt=(ag.perms||[]).filter(p=>{const v=Object.prototype.hasOwnProperty.call(ov,p.key)?ov[p.key]:roleBase[p.key];return !!v;}).length;
    const ovCnt=(ag.perms||[]).filter(p=>Object.prototype.hasOwnProperty.call(ov,p.key)).length;
    return `<div class="pm-uag"><div class="pm-uag-h"><span>${ag.icon} <b>${esc(ag.name)}</b> <small class="mut">${onCnt}/${ag.perms.length}${ovCnt?` · 改${ovCnt}`:''}</small></span><span class="pm-uag-acts"><button class="link-btn" data-act="pmUserSetGroup" data-v="${ag.key}:1">全开</button><button class="link-btn" data-act="pmUserSetGroup" data-v="${ag.key}:0">全禁</button><button class="link-btn" data-act="pmUserSetGroup" data-v="${ag.key}:_">继承</button></span></div>
      ${ps.map(p=>{
        const hasOv=Object.prototype.hasOwnProperty.call(ov,p.key),inh=!!roleBase[p.key],cur=hasOv?ov[p.key]:null;
        return `<div class="pm-urow${hasOv?' ov':''}"><div><div class="pm-pname"><span>${esc(p.label)}</span>${riskTag(p.risk)}</div><small class="mut">${esc(p.desc)}</small></div>
          <div class="pm-tri"><button class="${cur===null?'on':''}" data-act="pmUserSet" data-v="${p.key}:_">继承${inh?'✓':'—'}</button><button class="g ${cur===true?'on':''}" data-act="pmUserSet" data-v="${p.key}:1">授予</button><button class="d ${cur===false?'on':''}" data-act="pmUserSet" data-v="${p.key}:0">禁用</button></div></div>`;
      }).join('')}</div>`;
  }).join('');
  return `<aside class="adm-drawer pm-drawer"><div class="adm-dh"><div><h3 data-notr>${esc(u.display_name||u.username)} <small>@${esc(u.username)}</small></h3><span>${ADM.roleTag(u.role)} · 单独覆盖 <b class="y">+${st.plus}</b> / <b class="bad">-${st.minus}</b></span></div><button class="ghost" data-act="pmUserClose" aria-label="关闭">✕</button></div>
    ${warn}<div class="pm-ubar">${ADM.search('pmu','筛选 Agent 或权限…')}${agChips}</div><div class="pm-ulist">${sections||ADM.empty('无匹配权限')}</div>
    <div class="adm-acts pm-ufoot">${btn('一键还原角色默认','pmUserReset',u.id)}${btn('保存细粒度权限','pmUserSave',u.id,1)}${btn('关闭','pmUserClose')}</div></aside>`;
}

function renderMyPerms(me){
  const R=roleData();if(!R||!R.agents)return '<div class="mut">读取权限中…</div>';
  const up=(me&&me.perms)||{},ovNote=me&&me.role==='super_admin'?'<p class="mut" style="margin:0 0 10px">超级管理员固定拥有全部 Agent 的完整权限。</p>':'';
  return `${ovNote}<div class="pm-mygrid">${R.agents.map(ag=>{
    const ps=ag.perms||[],on=ps.filter(p=>!!up[p.key]).length;
    return `<div class="pm-mycard"><div class="pm-myh"><span>${ag.icon} <b>${esc(ag.name)}</b></span><span class="pm-cnt ${on===ps.length?'full':on?'part':'none'}">${on}/${ps.length}</span></div>
      <div class="adm-perms">${ps.map(p=>`<span class="${up[p.key]?'y':'n'}" title="${esc(p.desc)}">${up[p.key]?'✓':'—'} ${esc(p.label)}</span>`).join('')}</div></div>`;
  }).join('')}</div>`;
}

ADM.permsUI={renderMatrix,renderUserDrawer,renderMyPerms,ovStats};

const findU=id=>(ADM.users||[]).find(x=>x.id===+id);
Object.assign(A,{
  pmFilterAg(k){PM.ag=k||'';ADM.render();},
  pmFilterRisk(k){PM.risk=k||'';ADM.render();},
  pmToggleAg(k){PM.fold[k]=!PM.fold[k];ADM.render();},
  pmEditStart(){const R=roleData();if(!R)return;PM.edit=true;PM.draft=cloneMat(R.role_matrix);PM.dirtyRoles={};ADM.render();},
  pmEditCancel(){PM.edit=false;PM.draft=null;PM.dirtyRoles={};ADM.render();},
  pmToggleCell(v){
    if(!PM.edit||!PM.draft)return;const [role,key]=v.split(':');
    if(role==='super_admin')return;
    const next=!PM.draft[role][key];
    if(role===(B.me||{}).role&&key==='can_manage_users'&&!next)return toast('不能取消自己当前角色的「账号、角色与权限表管理」权限');
    PM.draft[role][key]=next;ADM.render();
  },
  pmToggleGroupRole(v){
    if(!PM.edit||!PM.draft)return;const [agKey,role]=v.split(':');if(role==='super_admin')return;
    const ag=((roleData()||{}).agents||[]).find(a=>a.key===agKey);if(!ag)return;
    const allOn=ag.perms.every(p=>!!PM.draft[role][p.key]),target=!allOn;
    ag.perms.forEach(p=>{if(role===(B.me||{}).role&&p.key==='can_manage_users'&&!target)return;PM.draft[role][p.key]=target;});
    ADM.render();
  },
  async pmEditSave(){
    calcDirtyCount();const rolesToSave=Object.keys(PM.dirtyRoles);
    if(!rolesToSave.length){PM.edit=false;PM.draft=null;ADM.render();return toast('没有需要保存的修改');}
    const r=await ADM.run(async()=>{
      for(const rk of rolesToSave){await api('/auth/roles/'+rk,{method:'PUT',json:{perms:PM.draft[rk]}});}
      PM.edit=false;PM.draft=null;PM.dirtyRoles={};
    },`已保存 ${rolesToSave.length} 个角色的默认权限，立即生效`);
    if(!r)ADM.render();
  },
  pmRoleReset(role){
    const R=roleData(),lbl=((R&&R.roles)||[]).find(x=>x.key===role)?.label||role;
    if(!confirm(`把「${lbl}」的默认权限还原为系统初始配置？`))return;
    ADM.run(async()=>{const res=await api(`/auth/roles/${role}/reset`,{method:'POST'});if(res&&res.roles)ADM.roles=res.roles;if(PM.draft&&ADM.roles)PM.draft[role]={...ADM.roles.role_matrix[role]};},`已还原「${lbl}」默认权限`);
  },
  pmUserOpen(id){const u=findU(id);if(!u)return;PM.uUid=u.id;PM.uDraft={...(u.permissions_json||{})};PM.uAg='';ADM.q.pmu='';ADM.render();
    if(innerWidth<=980)setTimeout(()=>{const d=document.querySelector('.pm-drawer');if(d)d.scrollIntoView({block:'start',behavior:'smooth'});},40);},
  pmUserClose(){PM.uUid=null;PM.uDraft=null;ADM.render();},
  pmUserAg(k){PM.uAg=k||'';ADM.render();},
  pmUserSet(v){
    const [key,val]=v.split(':'),u=findU(PM.uUid);if(!u||!PM.uDraft)return;
    const base=(u.role_perms||{})[key];
    if(u.id===(B.me||{}).uid&&key==='can_manage_users'&&val==='0')return toast('不能取消自己的账号与权限管理权限');
    if(val==='_')delete PM.uDraft[key];
    else{const b=val==='1';if(b===!!base)delete PM.uDraft[key];else PM.uDraft[key]=b;}
    ADM.render();
  },
  pmUserSetGroup(v){
    const [agKey,val]=v.split(':'),u=findU(PM.uUid);if(!u||!PM.uDraft)return;
    const ag=((roleData()||{}).agents||[]).find(a=>a.key===agKey);if(!ag)return;
    ag.perms.forEach(p=>{
      const base=!!(u.role_perms||{})[p.key];
      if(u.id===(B.me||{}).uid&&p.key==='can_manage_users'&&val==='0')return;
      if(val==='_')delete PM.uDraft[p.key];
      else{const b=val==='1';if(b===base)delete PM.uDraft[p.key];else PM.uDraft[p.key]=b;}
    });
    ADM.render();
  },
  pmUserReset(id){const u=findU(id);if(!u||!confirm(`还原 ${u.display_name||u.username} 的所有单独覆盖，完全继承「${u.role}」角色默认权限？`))return;
    ADM.run(async()=>{await api('/users/'+id,{method:'PATCH',json:{permissions:{}}});PM.uDraft={};},'已还原为角色默认权限');},
  pmUserSave(id){const u=findU(id);if(!u||!PM.uDraft)return;
    ADM.run(async()=>{await api('/users/'+id,{method:'PATCH',json:{permissions:PM.uDraft}});PM.uUid=null;PM.uDraft=null;},`已保存 ${u.display_name||u.username} 的细粒度权限`);}
});
})();
