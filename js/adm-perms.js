/* Soulighting AI Workflow Center · js/adm-perms.js — 逐账号直接授权矩阵（列=单个账号，行=按 Agent 分组的 44 项权限含 12 项查看权限）、单人权限抽屉与复制权限 */
'use strict';
(function(){
const SAPI=window.__slApi,ADM=window.ADM;if(!SAPI||!ADM)return;
const {B,api}=SAPI;
const PM=ADM.pm={ag:'',risk:'',fold:{},edit:false,draft:null,dirtyUsers:{},uUid:null,uDraft:null,uCountries:null,uAg:''};
const RISK_LBL={critical:['crit','高危·2FA'],sensitive:['sens','敏感'],normal:['','']};
const pTag=p=>{const v=RISK_LBL[p.risk]||['',''];const vt=p.action==='view'?'<em class="pm-view">👁 查看</em>':'';const rt=v[1]?`<em class="pm-risk ${v[0]}">${v[1]}</em>`:'';return vt+rt;};
const roleData=()=>ADM.roles||null;
const ctryCatalog=()=>(roleData()||{}).countries||[];
const ctryLabel=code=>{const c=ctryCatalog().find(x=>x.code===code);return c?c.zh:code;};
const ctrySummary=list=>list&&list.length?list.map(ctryLabel).join('、'):'全部国家（不限）';
const ctryTags=u=>{if(!u||u.role==='super_admin')return '<span class="pm-ctag all">全部国家</span>';const l=u.allowed_countries||[];return l.length?l.map(c=>`<span class="pm-ctag">${esc(ctryLabel(c))}</span>`).join(''):'<span class="pm-ctag all">全部国家</span>';};
const grantedMap=u=>{const eff=(u&&u.effective_perms)||{},o={};Object.keys(eff).forEach(k=>{if(eff[k])o[k]=true;});return o;};
const grantedCnt=(map,allKeys)=>allKeys.filter(k=>!!map[k]).length;
const ovStats=u=>{const n=u&&typeof u.perm_count==='number'?u.perm_count:Object.values((u&&u.effective_perms)||{}).filter(Boolean).length;const tot=(u&&u.perm_total)||((roleData()||{}).perms||[]).length||44;return {total:n,all:tot};};
const matchPerm=(q,ag,p)=>{const s=(q||'').trim().toLowerCase();return !s||[ag.name,ag.desc,p.key,p.label,p.desc].some(x=>String(x||'').toLowerCase().includes(s));};
const matrixUsers=()=>(ADM.users||[]).filter(u=>u.status==='active'||u.status==='pending_approval');

function buildDraft(){
  const d={};matrixUsers().forEach(u=>{if(u.role!=='super_admin')d[u.id]=grantedMap(u);});return d;
}
function calcDirty(){
  const us=matrixUsers();if(!PM.draft)return 0;
  let n=0;PM.dirtyUsers={};
  us.forEach(u=>{
    if(u.role==='super_admin')return;
    const base=grantedMap(u),cur=PM.draft[u.id]||{};
    const keys=new Set([...Object.keys(base),...Object.keys(cur)]);
    keys.forEach(k=>{if(!!cur[k]!==!!base[k]){n++;PM.dirtyUsers[u.id]=true;}});
  });
  return n;
}

function renderMatrix(){
  const R=roleData();if(!R)return '<div class="note">权限表读取中…</div>';
  if(!ADM.can('can_manage_users'))return `<div class="adm-card"><h4>我的已授权权限（按 Agent 分组）</h4>${renderMyPerms(B.me)}</div>`;
  const agents=R.agents||[],allKeys=(R.perms||[]).map(p=>p.key),us=matrixUsers();
  if(!ADM.users)return '<div class="note">账号列表读取中…</div>';
  const dirtyN=PM.edit?calcDirty():0;
  const q=ADM.q.pm||'';
  const agChips=`<div class="adm-chips pm-chips"><button class="${!PM.ag?'on':''}" data-act="pmFilterAg" data-v="">全部 Agent <i>${agents.length}</i></button>${agents.map(a=>`<button class="${PM.ag===a.key?'on':''}" data-act="pmFilterAg" data-v="${a.key}">${esc(`${a.icon} ${a.name}`)}</button>`).join('')}</div>`;
  const riskChips=`<div class="adm-chips">${[['','全部类型'],['view','👁 查看权限'],['critical','高危·2FA'],['sensitive','敏感'],['normal','常规']].map(([k,l])=>`<button class="${PM.risk===k?'on':''}" data-act="pmFilterRisk" data-v="${k}">${l}</button>`).join('')}</div>`;
  const editBar=PM.edit
    ?`<div class="adm-acts pm-eacts"><span class="mut">${dirtyN?`已修改 <b>${dirtyN}</b> 项（${Object.keys(PM.dirtyUsers).length} 个账号）`:'直接点选账号单元格，不再按职位/部门继承'}</span>${btn('取消','pmEditCancel')}${btn(`保存修改${dirtyN?` (${dirtyN})`:''}`,'pmEditSave',null,1)}</div>`
    :`<div class="adm-acts pm-eacts">${btn('✎ 编辑账号权限','pmEditStart',null,1)}</div>`;
  const bar=`<div class="pm-bar"><div class="pm-toprow">${riskChips}${ADM.search('pm','搜索 Agent、查看或操作权限…')}${editBar}</div>${agChips}</div>`;
  const mapOf=u=>u.role==='super_admin'?null:(PM.edit&&PM.draft?(PM.draft[u.id]||{}):grantedMap(u));
  const head=`<thead><tr><th class="pm-col-p">Agent / 权限项</th>${us.map(u=>{
    const sup=u.role==='super_admin',m=mapOf(u),cnt=sup?allKeys.length:grantedCnt(m,allKeys);
    return `<th class="c pm-ucol${PM.dirtyUsers[u.id]?' dirty':''}"><b data-notr>${esc(u.display_name||u.username)}</b><small data-notr>@${esc(u.username)}</small>${sup?'<span class="pm-sup">超管全权</span>':`<small class="mut">${cnt}/${allKeys.length}${u.status==='pending_approval'?' · 待批':''}</small>${PM.edit?`<div class="pm-uhead-acts"><button class="link-btn" data-act="pmColSet" data-v="${u.id}:1">全开</button><button class="link-btn" data-act="pmColSet" data-v="${u.id}:0">清空</button></div>`:''}`}</th>`;
  }).join('')}</tr></thead>`;
  let shownAgents=0,shownPerms=0;
  const bodyRows=agents.map(ag=>{
    if(PM.ag&&PM.ag!==ag.key)return '';
    const ps=(ag.perms||[]).filter(p=>(!PM.risk||(PM.risk==='view'?p.action==='view':p.risk===PM.risk))&&matchPerm(q,ag,p));
    if(!ps.length)return '';
    shownAgents++;shownPerms+=ps.length;
    const folded=!!PM.fold[ag.key]&&!q;
    const agHead=`<tr class="pm-ag${folded?' folded':''}"><td class="pm-ag-t" data-act="pmToggleAg" data-v="${ag.key}"><i class="pm-car">${folded?'▸':'▾'}</i><span class="pm-ic">${ag.icon}</span><b>${esc(ag.name)}</b><small>${esc(ag.desc)}</small></td>${us.map(u=>{
      const sup=u.role==='super_admin',m=mapOf(u),tot=(ag.perms||[]).length,on=sup?tot:(ag.perms||[]).filter(p=>!!m[p.key]).length;
      const cls=on===tot?'full':on>0?'part':'none';
      return PM.edit&&!sup?`<td class="c"><button class="pm-cnt ${cls}" data-act="pmToggleGroupUser" data-v="${ag.key}:${u.id}" title="一键切换「${esc(u.display_name||u.username)}」在「${esc(ag.name)}」的全部权限">${on}/${tot}</button></td>`:`<td class="c"><span class="pm-cnt ${cls}">${on}/${tot}</span></td>`;
    }).join('')}</tr>`;
    if(folded)return agHead;
    const pRows=ps.map(p=>`<tr class="pm-row"><td><div class="pm-pname"><b>${esc(p.label)}</b>${pTag(p)}</div><small class="pm-pdesc" data-notr>${esc(p.desc)} <span class="pm-key">${esc(p.key)}</span></small></td>${us.map(u=>{
      const sup=u.role==='super_admin';if(sup)return '<td class="c"><b class="y">✓</b></td>';
      const val=!!mapOf(u)[p.key],isDirty=PM.edit&&(val!==!!grantedMap(u)[p.key]);
      if(PM.edit)return `<td class="c"><button class="pm-cell ${val?'on':'off'}${isDirty?' dirty':''}" data-act="pmToggleCell" data-v="${u.id}:${p.key}" title="${esc(u.display_name||u.username)} · ${esc(p.label)}">${val?'✓':'—'}</button></td>`;
      return `<td class="c">${val?'<b class="y">✓</b>':'<span class="n">—</span>'}</td>`;
    }).join('')}</tr>`).join('');
    return agHead+pRows;
  }).join('');
  const ctryRow=`<tr class="pm-ctry-row"><td><div class="pm-pname"><b>🌍 负责国家 / 数据范围</b></div><small class="pm-pdesc">留空 = 全部国家；勾选国家后仅可见并操作所分配国家的客户、搜客、背调、邮件与关联报价</small></td>${us.map(u=>{
    if(u.role==='super_admin')return '<td class="c"><span class="pm-ctag all">全部国家</span></td>';
    return `<td class="c"><div class="pm-ctry-cell">${ctryTags(u)}<button class="link-btn" data-act="pmUserOpen" data-v="${u.id}">分配</button></div></td>`;
  }).join('')}</tr>`;
  const table=shownPerms?`<div class="pm-scroll"><table class="adm-t adm-mx pm-mx">${head}<tbody>${ctryRow}${bodyRows}</tbody></table></div>`:ADM.empty('没有匹配的 Agent 或权限','请清空筛选条件重试');
  return `${bar}${table}<p class="mut adm-foot">当前为<b>逐账号独立授权模式</b>（不再按部门或职位继承）：共 ${shownAgents} 个 Agent / ${shownPerms} 项细粒度权限（含 12 项 <em class="pm-view">👁 查看</em> 权限）。未勾选的项目对方既看不到入口，接口也会返回 403。授予 <em class="pm-risk crit">高危·2FA</em> 权限时将强制要求绑定 Google 验证器。</p>`;
}

function userDraftState(u){
  if(!u||PM.uUid!==u.id)return null;
  if(!PM.uDraft)PM.uDraft=grantedMap(u);
  return PM.uDraft;
}

function renderUserDrawer(u){
  const R=roleData();if(!R||!u)return '';
  const agents=R.agents||[],allKeys=(R.perms||[]).map(p=>p.key),cur=userDraftState(u)||{};
  if(!Array.isArray(PM.uCountries))PM.uCountries=[...(u.allowed_countries||[])];
  const selC=PM.uCountries,cat=ctryCatalog(),activeCat=cat.filter(x=>x.lead_count>0||x.campaign_count>0);
  const activeSet=new Set(activeCat.map(x=>x.code)),extraSel=selC.filter(c=>!activeSet.has(c)),restCat=cat.filter(x=>!activeSet.has(x.code)&&!selC.includes(x.code));
  const ctryBox=`<div class="pm-ctry-box"><div class="pm-ctry-h"><b>🌍 负责国家 / 数据范围</b><small class="mut">${esc(selC.length?`已限 ${selC.length} 国`:'不限国家')}</small></div>
    <div class="pm-ctry-chips"><button class="pm-ctry-chip${!selC.length?' on':''}" data-act="pmUserCtryAll">全部国家（不限）</button>${activeCat.map(c=>`<button class="pm-ctry-chip${selC.includes(c.code)?' on':''}" data-act="pmUserCtryToggle" data-v="${esc(c.code)}">${esc(c.zh)}${c.lead_count?` <i>${c.lead_count}</i>`:''}</button>`).join('')}${extraSel.map(c=>`<button class="pm-ctry-chip on" data-act="pmUserCtryToggle" data-v="${esc(c)}">${esc(ctryLabel(c))} ×</button>`).join('')}</div>
    ${restCat.length?`<div class="pm-ctry-add"><select id="pm-add-ctry" aria-label="添加其他国家"><option value="">+ 添加其他国家…</option>${restCat.map(c=>`<option value="${esc(c.code)}">${esc(c.zh)}（${esc(c.en)}）</option>`).join('')}</select>${btn('添加','pmUserCtryAdd',u.id)}</div>`:''}</div>`;
  const q=ADM.q.pmu||'',onTotal=grantedCnt(cur,allKeys),base=grantedMap(u);
  const newCrit=!u.totp_verified&&!u.must_use_2fa&&(R.perms||[]).some(p=>p.risk==='critical'&&cur[p.key]&&!base[p.key]);
  const warn=newCrit?`<div class="adm-warn">⚠ 已授予 <b>高危·2FA</b> 权限，保存后 <b>${esc(u.display_name||u.username)}</b> 下次登录将被强制要求绑定 Google 验证器。</div>`:'';
  const others=(ADM.users||[]).filter(x=>x.id!==u.id&&x.status==='active');
  const copySel=others.length?`<select id="pm-copy-src" aria-label="从其他账号复制权限"><option value="">从其他账号复制…</option>${others.map(x=>`<option value="${x.id}">${esc(x.display_name||x.username)}（${x.role==='super_admin'?'全权':(x.perm_count||0)+'项'}）</option>`).join('')}</select>${btn('复制','pmUserCopy',u.id)}`:'';
  const agChips=`<div class="adm-chips pm-chips sm"><button class="${!PM.uAg?'on':''}" data-act="pmUserAg" data-v="">全部</button>${agents.map(a=>`<button class="${PM.uAg===a.key?'on':''}" data-act="pmUserAg" data-v="${a.key}">${a.icon}</button>`).join('')}</div>`;
  const sections=agents.map(ag=>{
    if(PM.uAg&&PM.uAg!==ag.key)return '';
    const ps=(ag.perms||[]).filter(p=>matchPerm(q,ag,p));if(!ps.length)return '';
    const onCnt=(ag.perms||[]).filter(p=>!!cur[p.key]).length;
    return `<div class="pm-uag"><div class="pm-uag-h"><span>${ag.icon} <b>${esc(ag.name)}</b> <small class="mut">${onCnt}/${ag.perms.length}</small></span><span class="pm-uag-acts"><button class="link-btn" data-act="pmUserSetGroup" data-v="${ag.key}:1">全开</button><button class="link-btn" data-act="pmUserSetGroup" data-v="${ag.key}:0">全禁</button></span></div>
      ${ps.map(p=>{
        const on=!!cur[p.key];
        return `<div class="pm-urow${on?' ov':''}"><div><div class="pm-pname"><span>${esc(p.label)}</span>${pTag(p)}</div><small class="mut">${esc(p.desc)}</small></div>
          <div class="pm-tri"><button class="g ${on?'on':''}" data-act="pmUserSet" data-v="${p.key}:1">✓ 允许</button><button class="d ${!on?'on':''}" data-act="pmUserSet" data-v="${p.key}:0">— 禁止</button></div></div>`;
      }).join('')}</div>`;
  }).join('');
  return `<section class="pm-full"><div class="adm-dh"><button class="ghost" data-act="pmUserClose">← 返回</button><div><h3 data-notr>${esc(u.display_name||u.username)} <small>@${esc(u.username)}</small></h3><span>已直接授权 <b class="y">${onTotal}</b> / ${allKeys.length} 项 · ${esc(ctrySummary(selC))}</span></div><span class="adm-acts" style="margin-top:0">${btn('清空全部','pmUserClear',u.id)}${btn('保存权限','pmUserSave',u.id,1)}</span></div>
    ${warn}${ctryBox}<div class="pm-ubar"><div class="pm-ubar-row">${ADM.search('pmu','筛选 Agent 或权限…')}<div class="pm-copyrow">${copySel}</div></div>${agChips}</div><div class="pm-ulist">${sections||ADM.empty('无匹配权限')}</div>
    <div class="adm-acts pm-ufoot">${btn('清空全部','pmUserClear',u.id)}${btn('保存权限','pmUserSave',u.id,1)}${btn('← 返回','pmUserClose')}</div></section>`;
}

function renderMyPerms(me){
  const R=roleData();if(!R||!R.agents)return '<div class="mut">读取权限中…</div>';
  const up=(me&&me.perms)||{},ovNote=me&&me.role==='super_admin'?'<p class="mut" style="margin:0 0 10px">超级管理员固定拥有全部 Agent 的完整权限。</p>':'<p class="mut" style="margin:0 0 10px">以下权限均按你的账号单独勾选授予，如需开通或调整请联系管理员。</p>';
  return `${ovNote}<div class="pm-mygrid">${R.agents.map(ag=>{
    const ps=ag.perms||[],on=ps.filter(p=>!!up[p.key]).length;
    return `<div class="pm-mycard"><div class="pm-myh"><span>${ag.icon} <b>${esc(ag.name)}</b></span><span class="pm-cnt ${on===ps.length?'full':on?'part':'none'}">${on}/${ps.length}</span></div>
      <div class="adm-perms">${ps.map(p=>`<span class="${up[p.key]?'y':'n'}" title="${esc(p.desc)}">${up[p.key]?'✓':'—'} ${p.action==='view'?'👁 ':''}${esc(p.label)}</span>`).join('')}</div></div>`;
  }).join('')}</div>`;
}

ADM.permsUI={renderMatrix,renderUserDrawer,renderMyPerms,ovStats,ctryTags,ctrySummary};

const findU=id=>(ADM.users||[]).find(x=>x.id===+id);
Object.assign(A,{
  pmFilterAg(k){PM.ag=k||'';ADM.render();},
  pmFilterRisk(k){PM.risk=k||'';ADM.render();},
  pmToggleAg(k){PM.fold[k]=!PM.fold[k];ADM.render();},
  pmEditStart(){if(!ADM.users)return;PM.edit=true;PM.draft=buildDraft();PM.dirtyUsers={};ADM.render();},
  pmEditCancel(){PM.edit=false;PM.draft=null;PM.dirtyUsers={};ADM.render();},
  pmToggleCell(v){
    if(!PM.edit||!PM.draft)return;const [uid,key]=v.split(':');const u=findU(uid);if(!u||u.role==='super_admin')return;
    const m=PM.draft[u.id]||(PM.draft[u.id]={});const next=!m[key];
    if(u.id===(B.me||{}).uid&&key==='can_manage_users'&&!next)return toast('不能取消自己的账号与权限管理权限');
    if(next)m[key]=true;else delete m[key];ADM.render();
  },
  pmColSet(v){
    if(!PM.edit||!PM.draft)return;const [uid,on]=v.split(':');const u=findU(uid);if(!u||u.role==='super_admin')return;
    const m=PM.draft[u.id]={};
    if(on==='1')((roleData()||{}).perms||[]).forEach(p=>{m[p.key]=true;});
    else if(u.id===(B.me||{}).uid)m.can_manage_users=true;
    ADM.render();
  },
  pmToggleGroupUser(v){
    if(!PM.edit||!PM.draft)return;const [agKey,uid]=v.split(':');const u=findU(uid);if(!u||u.role==='super_admin')return;
    const ag=((roleData()||{}).agents||[]).find(a=>a.key===agKey);if(!ag)return;
    const m=PM.draft[u.id]||(PM.draft[u.id]={});
    const target=!ag.perms.every(p=>!!m[p.key]);
    ag.perms.forEach(p=>{if(u.id===(B.me||{}).uid&&p.key==='can_manage_users'&&!target)return;if(target)m[p.key]=true;else delete m[p.key];});
    ADM.render();
  },
  async pmEditSave(){
    calcDirty();const ids=Object.keys(PM.dirtyUsers);
    if(!ids.length){PM.edit=false;PM.draft=null;ADM.render();return toast('没有需要保存的修改');}
    const payload={};ids.forEach(id=>{payload[id]=PM.draft[id]||{};});
    const r=await ADM.run(async()=>{
      await api('/users/permissions-matrix',{method:'PUT',json:{users:payload}});
      PM.edit=false;PM.draft=null;PM.dirtyUsers={};
    },`已保存 ${ids.length} 个账号的独立权限，立即生效`);
    if(!r)ADM.render();
  },
  pmUserOpen(id){const u=findU(id);if(!u)return;PM.uUid=u.id;PM.uDraft=grantedMap(u);PM.uCountries=[...(u.allowed_countries||[])];PM.uAg='';ADM.q.pmu='';ADM.render();
    const b=document.querySelector('#adm .adm-body');if(b)b.scrollTop=0;},
  pmUserClose(){PM.uUid=null;PM.uDraft=null;PM.uCountries=null;ADM.render();},
  pmUserCtryAll(){PM.uCountries=[];ADM.render();},
  pmUserCtryToggle(code){if(!Array.isArray(PM.uCountries))PM.uCountries=[];const i=PM.uCountries.indexOf(code);if(i>=0)PM.uCountries.splice(i,1);else PM.uCountries.push(code);ADM.render();},
  pmUserCtryAdd(){const el=document.getElementById('pm-add-ctry'),c=el&&el.value;if(!c)return toast('请先选择国家');if(!Array.isArray(PM.uCountries))PM.uCountries=[];if(!PM.uCountries.includes(c))PM.uCountries.push(c);ADM.render();},
  pmUserAg(k){PM.uAg=k||'';ADM.render();},
  pmUserSet(v){
    const [key,val]=v.split(':'),u=findU(PM.uUid);if(!u||!PM.uDraft)return;
    if(u.id===(B.me||{}).uid&&key==='can_manage_users'&&val==='0')return toast('不能取消自己的账号与权限管理权限');
    if(val==='1')PM.uDraft[key]=true;else delete PM.uDraft[key];
    ADM.render();
  },
  pmUserSetGroup(v){
    const [agKey,val]=v.split(':'),u=findU(PM.uUid);if(!u||!PM.uDraft)return;
    const ag=((roleData()||{}).agents||[]).find(a=>a.key===agKey);if(!ag)return;
    ag.perms.forEach(p=>{if(u.id===(B.me||{}).uid&&p.key==='can_manage_users'&&val==='0')return;if(val==='1')PM.uDraft[p.key]=true;else delete PM.uDraft[p.key];});
    ADM.render();
  },
  pmUserCopy(id){
    const sel=document.getElementById('pm-copy-src'),src=sel&&findU(sel.value),u=findU(id);if(!src||!u)return toast('请先选择要复制的来源账号');
    PM.uDraft=grantedMap(src);PM.uCountries=[...(src.allowed_countries||[])];ADM.render();toast(`已复制 ${src.display_name||src.username} 的权限与国家范围到草稿，点「保存权限」生效`);
  },
  pmUserClear(id){const u=findU(id);if(!u||!PM.uDraft)return;PM.uDraft={};if(u.id===(B.me||{}).uid)PM.uDraft.can_manage_users=true;ADM.render();},
  pmUserSave(id){const u=findU(id);if(!u||!PM.uDraft)return;
    const ctrs=Array.isArray(PM.uCountries)?PM.uCountries:(u.allowed_countries||[]);
    ADM.run(async()=>{await api('/users/'+id,{method:'PATCH',json:{permissions:PM.uDraft,allowed_countries:ctrs}});PM.uUid=null;PM.uDraft=null;PM.uCountries=null;},`已保存 ${u.display_name||u.username} 的权限与负责国家（${ctrySummary(ctrs)}）`);}
});
})();
