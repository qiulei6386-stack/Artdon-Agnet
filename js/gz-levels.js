/* Soulighting AI Workflow Center · js/gz-levels.js — 广州 CRM 客户等级(P0-P5/黑名单)与隐藏已有客户偏好 */
'use strict';
(function(W){
const GZ_LEVELS=[
  ['P0','P0 · 战略 VIP'],
  ['P1','P1 · 重点客户'],
  ['P2','P2 · 活跃客户'],
  ['P3','P3 · 潜力客户'],
  ['P4','P4 · 低优先级'],
  ['P5','P5 · 不匹配'],
  ['Blacklist','黑名单'],
];
const GZ_LEVEL_MAP=Object.fromEntries(GZ_LEVELS);
const VALID=new Map(GZ_LEVELS.map(([k])=>[k.toLowerCase(),k]));
const HIDE_KEY='sl_hide_existing_crm';

function normGzLevel(v){return VALID.get(String(v||'').trim().toLowerCase())||'';}
function gzLevelOf(l){
  const cur=l&&normGzLevel(l.customer_level);
  if(cur)return cur;
  const rj=(l&&l.research_json)||{},pj=(l&&l.profile_json)||{};
  const sc=+(rj.fit_score||(pj.fit_score&&pj.fit_score.v)||0);
  if(sc>=92)return 'P1';
  if(sc>=85)return 'P2';
  if(sc>=70)return 'P3';
  if(sc>0)return 'P4';
  return 'P3';
}
function gzLevelShort(lvl){const n=normGzLevel(lvl);return n==='Blacklist'?'黑名单':n;}
function gzLevelOpts(sel){
  const cur=normGzLevel(sel);
  return GZ_LEVELS.map(([v,t])=>`<option value="${v}"${cur===v?' selected':''}>${t}</option>`).join('');
}
function getHideExisting(){try{return localStorage.getItem(HIDE_KEY)==='1';}catch(_){return false;}}
function setHideExisting(v){try{localStorage.setItem(HIDE_KEY,v?'1':'0');}catch(_){}return !!v;}
function isGzExistingLead(l){return !!(l&&l.gz_sync_status==='linked_existing'&&l.gz_customer_code);}
function isSystemExistingLead(l){return !!(l&&(l.in_crm||l.gz_sync_status==='synced'||isGzExistingLead(l)));}

Object.assign(W,{GZ_LEVELS,GZ_LEVEL_MAP,normGzLevel,gzLevelOf,gzLevelShort,gzLevelOpts,getHideExisting,setHideExisting,isGzExistingLead,isSystemExistingLead});
})(window);
