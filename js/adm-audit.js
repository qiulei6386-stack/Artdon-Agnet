/* Soulighting AI Workflow Center · js/adm-audit.js — 账号登录、操作、修改对比、删除快照审计日志（管理员全局视图 + 个人日志） */
'use strict';
(function(){
const SAPI=window.__slApi,ADM=window.ADM;if(!SAPI||!ADM)return;
const {B,api}=SAPI;
const CAT={auth:['i','登录安全'],create:['f','新增'],update:['w','修改'],delete:['x','删除'],action:['m','业务操作']};
const MODS=[['','全部模块 / Agent'],['discovery','客户搜索 Agent'],['research','企业背调 Agent'],['crm','客户审核与 CRM'],['outreach','开发信与 WhatsApp'],['sourcing','智能选型与资料'],['quotation','智能报价与快速报价'],['wf_email','报价邮件与跟进'],['order','订单交接 Agent'],['orchestrator','多 Agent 编排中枢'],['gpt_ppt','GPT 助手与 PPT'],['docs_wf','技术资料与画布'],['system','系统与安全']];
const AU=ADM.au={actor:'',cat:'',mod:'',ok:'',q:'',range:'7d',from:'',to:'',page:1,size:40,data:null,loading:false,openId:null,my:null,myCat:'',myPage:1,err:''};
const pad=n=>String(n).padStart(2,'0');
const fmtDay=d=>`${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())}`;
function calcRange(r){
  const now=new Date(),today=fmtDay(now);
  if(r==='today')return [today,today];
  if(r==='7d'){const d=new Date(now.getTime()-6*864e5);return [fmtDay(d),today];}
  if(r==='30d'){const d=new Date(now.getTime()-29*864e5);return [fmtDay(d),today];}
  return ['',''];
}
const initR=calcRange('7d');AU.from=initR[0];AU.to=initR[1];
const qs=()=>{const p=new URLSearchParams();
  if(AU.actor)p.set('actor',AU.actor);if(AU.cat)p.set('category',AU.cat);if(AU.mod)p.set('module',AU.mod);
  if(AU.ok)p.set('ok',AU.ok);if(AU.q.trim())p.set('q',AU.q.trim());
  if(AU.from)p.set('date_from',AU.from);if(AU.to)p.set('date_to',AU.to);
  p.set('page',String(AU.page));p.set('page_size',String(AU.size));return p.toString();};
const catTag=c=>{const v=CAT[c]||['u',c||'—'];return `<span class="au-cat au-c-${esc(c||'other')}">${esc(v[1])}</span>`;};
const valText=v=>{if(v==null||v==='')return '(空)';if(typeof v==='boolean')return v?'是':'否';if(typeof v==='object')return JSON.stringify(v);return String(v);};
const uaShort=ua=>{if(!ua)return '—';const b=/Edg\//.test(ua)?'Edge':/Chrome\//.test(ua)?'Chrome':/Safari\//.test(ua)&&!/Chrome/.test(ua)?'Safari':/Firefox\//.test(ua)?'Firefox':/curl|python/i.test(ua)?'API':'其他';
  const o=/Mac OS/.test(ua)?'macOS':/Windows/.test(ua)?'Windows':/Android/.test(ua)?'Android':/iPhone|iPad/.test(ua)?'iOS':/Linux/.test(ua)?'Linux':'';return o?`${b} · ${o}`:b;};

async function load(){
  if(!ADM.can('can_manage_users'))return;
  AU.loading=true;
  try{AU.data=await api('/audit/logs?'+qs());AU.err='';}catch(e){AU.err=e.message;}
  AU.loading=false;
}
async function loadMy(){
  try{const p=new URLSearchParams({page:String(AU.myPage),page_size:'15'});if(AU.myCat)p.set('category',AU.myCat);AU.my=await api('/audit/my?'+p.toString());}
  catch(_){AU.my=null;}
}
function openForUser(username){
  ADM.tab.users='audit';
  AU.actor=username||'';AU.page=1;AU.openId=null;
  ADM.openAt('users');
  load().then(()=>ADM.render());
}
async function exportCsv(){
  try{
    const p=new URLSearchParams(qs());p.delete('page');p.delete('page_size');
    const r=await fetch('/api/v1/audit/export?'+p.toString(),{headers:{Authorization:'Bearer '+B.tok}});
    if(!r.ok)throw new Error('导出失败 HTTP '+r.status);
    const blob=await r.blob(),url=URL.createObjectURL(blob),a=document.createElement('a');
    a.href=url;a.download=`audit-logs-${fmtDay(new Date())}.csv`;document.body.append(a);a.click();a.remove();
    setTimeout(()=>URL.revokeObjectURL(url),1500);
    toast('已导出 CSV 操作日志');
  }catch(e){toast('导出失败：'+e.message);}
}

function renderExpanded(x){
  const diffs=Array.isArray(x.diff_json)?x.diff_json:[];
  const hasB=x.before_json&&typeof x.before_json==='object'&&Object.keys(x.before_json).length;
  const hasA=x.after_json&&typeof x.after_json==='object'&&Object.keys(x.after_json).length;
  let body='';
  if(diffs.length){
    body+=`<div class="au-exp-h">变更明细（共 ${diffs.length} 项）</div><table class="au-diff"><thead><tr><th>字段</th><th>修改前</th><th>修改后</th></tr></thead><tbody>${diffs.map(d=>`<tr><td>${esc(d.label||d.field)} <small class="mut">${esc(d.field)}</small></td><td class="old" data-notr>${esc(valText(d.before))}</td><td class="new" data-notr>${esc(valText(d.after))}</td></tr>`).join('')}</tbody></table>`;
  }else if(x.category==='delete'&&hasB){
    body+=`<div class="au-exp-h">删除前记录快照（留存可追溯）</div><table class="au-diff"><thead><tr><th>字段</th><th>删除前内容</th></tr></thead><tbody>${Object.entries(x.before_json).map(([k,v])=>`<tr><td>${esc(k)}</td><td class="old" data-notr>${esc(valText(v))}</td></tr>`).join('')}</tbody></table>`;
  }else if(hasA){
    body+=`<div class="au-exp-h">${x.category==='create'?'新增内容快照':'提交 / 变更后快照'}</div><table class="au-diff"><thead><tr><th>字段</th><th>内容</th></tr></thead><tbody>${Object.entries(x.after_json).map(([k,v])=>`<tr><td>${esc(k)}</td><td data-notr>${esc(valText(v))}</td></tr>`).join('')}</tbody></table>`;
  }
  const tech=`<div class="au-tech"><span><b>接口：</b>${esc((x.method||'')+' '+(x.path||'—'))}</span><span><b>状态：</b>${esc(x.status_code||'—')}</span><span><b>耗时：</b>${x.duration_ms||0}ms</span><span><b>IP：</b>${esc(x.ip||'—')}</span><span><b>设备：</b>${esc(x.user_agent||'—')}</span></div>`;
  return `<tr class="au-exp"><td colspan="9">${body||`<div class="mut">${esc(x.detail||'无额外快照')}</div>`}${tech}</td></tr>`;
}

function renderTab(){
  if(!AU.data&&!AU.loading){load().then(()=>ADM.render());return [['load','<div class="note">正在读取操作日志…</div>']];}
  const d=AU.data||{items:[],total:0,page:1,pages:1,summary:{},actors:[]};
  const sm=d.summary||{},actors=d.actors||[];
  const strip=`<div class="au-actors"><button class="au-acard${!AU.actor?' on':''}" data-act="auActor" data-v=""><b>全部账号</b><small>共 ${sm.total||0} 条 · 今日 ${sm.today||0}</small></button>${actors.map(a=>`<button class="au-acard${AU.actor.toLowerCase()===a.username.toLowerCase()?' on':''}" data-act="auActor" data-v="${esc(a.username)}"><div class="au-aname"><b data-notr>${esc(a.display_name||a.username)}</b><small data-notr>@${esc(a.username)}</small></div><div class="au-astats"><span>登录 ${esc(ADM.when(a.last_login_at))}</span><span>改 <b>${a.edits_count||0}</b> · 删 <b class="bad">${a.deletes_count||0}</b> · 总 ${a.total_events||0}</span></div></button>`).join('')}</div>`;
  const cats=`<div class="adm-chips">${[['','全部',sm.total],['auth','登录与安全',sm.auth],['create','新增',sm.create],['update','修改',sm.update],['delete','删除',sm.delete],['action','业务操作',sm.action]].map(([k,l,n])=>`<button class="${AU.cat===k&&!AU.ok?'on':''}" data-act="auCat" data-v="${k}">${l}${n!=null?`<i>${n}</i>`:''}</button>`).join('')}<button class="${AU.ok==='false'?'on badchip':''}" data-act="auFail">失败/拦截<i>${sm.failed||0}</i></button></div>`;
  const modSel=`<select id="au-mod" data-au-f="mod">${MODS.map(([k,l])=>`<option value="${k}"${AU.mod===k?' selected':''}>${l}</option>`).join('')}</select>`;
  const ranges=[['today','今日'],['7d','近7天'],['30d','近30天'],['all','全部']].map(([k,l])=>`<button class="${AU.range===k?'on':''}" data-act="auRange" data-v="${k}">${l}</button>`).join('');
  const bar=`<div class="au-bar">${cats}<div class="au-filters">${modSel}<div class="au-rng">${ranges}</div><input type="date" id="au-from" value="${esc(AU.from)}" aria-label="开始日期"><span class="mut">—</span><input type="date" id="au-to" value="${esc(AU.to)}" aria-label="结束日期"><input type="search" id="au-q" class="adm-search" value="${esc(AU.q)}" placeholder="搜账号、对象、变更内容、IP…">${btn('筛选','auApply',null,1)}${btn('↻','auReload')}${btn('⬇ 导出 CSV','auExport')}</div>${AU.err?`<div class="adm-warn">${esc(AU.err)}</div>`:''}</div>`;
  const items=d.items||[];
  const rows=items.map(x=>{
    const open=AU.openId===x.id,hasDiff=(Array.isArray(x.diff_json)&&x.diff_json.length)||x.before_json||x.after_json;
    return `<tr class="au-row${open?' open':''}" data-act="auToggleRow" data-v="${x.id}"><td>${esc(ADM.when(x.created_at))}</td><td data-notr><b>${esc(x.actor_name||x.actor)}</b>${x.actor_name&&x.actor_name!==x.actor?`<br><small class="mut">@${esc(x.actor)}</small>`:''}</td><td>${catTag(x.category)}</td><td><small>${esc(x.module_label||'—')}</small></td><td>${esc(x.action_label||x.action)}${hasDiff?' <em class="au-more">详情</em>':''}</td><td data-notr>${esc(x.target||'—')}</td><td class="au-det" data-notr>${esc(x.detail||'—')}</td><td>${x.ok?tag('f','成功'):tag('x','拦截')}</td><td data-notr><small>${esc(x.ip||'—')}<br><span class="mut">${esc(uaShort(x.user_agent))}</span></small></td></tr>`+(open?renderExpanded(x):'');
  }).join('');
  const table=items.length?`<div class="adm-card flush au-scroll"><table class="adm-t au-table"><thead><tr><th>时间</th><th>账号</th><th>分类</th><th>所属 Agent</th><th>操作</th><th>对象</th><th>变更 / 说明</th><th>结果</th><th>IP / 设备</th></tr></thead><tbody>${rows}</tbody></table></div>`:ADM.empty('没有符合条件的操作记录','可以切换时间范围、账号或分类试试');
  const pager=`<div class="au-pager"><span>共 <b>${d.total||0}</b> 条 · 第 ${d.page||1} / ${d.pages||1} 页</span><span class="sp"></span>${d.page>1?btn('上一页','auPage',d.page-1):'<button disabled>上一页</button>'}${d.page<d.pages?btn('下一页','auPage',d.page+1):'<button disabled>下一页</button>'}</div>`;
  return [['strip',strip],['bar',bar],['tbl',table],['pg',pager]];
}

function renderMyActivity(){
  const d=AU.my;
  const chips=`<div class="adm-chips" style="margin-bottom:8px">${[['','全部'],['auth','登录安全'],['update','修改'],['delete','删除'],['action','业务操作']].map(([k,l])=>`<button class="${AU.myCat===k?'on':''}" data-act="auMyCat" data-v="${k}">${l}</button>`).join('')}</div>`;
  if(!d)return `<div class="adm-card"><h4>我的最近登录与操作记录</h4>${chips}<div class="mut">读取中…</div></div>`;
  const rows=(d.items||[]).map(x=>`<tr><td>${esc(ADM.when(x.created_at))}</td><td>${catTag(x.category)}</td><td>${esc(x.action_label||x.action)}</td><td data-notr>${esc(x.target||'—')}</td><td data-notr class="au-det">${esc(x.detail||'—')}</td><td data-notr><small>${esc(x.ip||'—')} · ${esc(uaShort(x.user_agent))}</small></td></tr>`).join('');
  return `<div class="adm-card"><h4>我的最近登录与操作记录 <small class="mut">（共 ${d.total||0} 条）</small></h4>${chips}${rows?`<div class="au-scroll"><table class="adm-t au-table"><thead><tr><th>时间</th><th>分类</th><th>操作</th><th>对象</th><th>说明</th><th>IP / 设备</th></tr></thead><tbody>${rows}</tbody></table></div>`:ADM.empty('暂无记录')}${d.pages>1?`<div class="au-pager"><span>第 ${d.page}/${d.pages} 页</span><span class="sp"></span>${d.page>1?btn('上一页','auMyPage',d.page-1):''}${d.page<d.pages?btn('下一页','auMyPage',d.page+1):''}</div>`:''}</div>`;
}

document.addEventListener('change',e=>{
  if(e.target&&e.target.id==='au-mod'){AU.mod=e.target.value;AU.page=1;load().then(()=>ADM.render());}
});
Object.assign(A,{
  auOpenUser:openForUser,
  auActor(u){AU.actor=u||'';AU.page=1;AU.openId=null;load().then(()=>ADM.render());},
  auCat(c){AU.cat=c||'';AU.ok='';AU.page=1;AU.openId=null;load().then(()=>ADM.render());},
  auFail(){AU.ok=AU.ok==='false'?'':'false';AU.cat='';AU.page=1;load().then(()=>ADM.render());},
  auRange(r){AU.range=r;const [f,t]=calcRange(r);AU.from=f;AU.to=t;AU.page=1;load().then(()=>ADM.render());},
  auApply(){const g=id=>document.getElementById(id);AU.from=(g('au-from')||{}).value||'';AU.to=(g('au-to')||{}).value||'';AU.q=(g('au-q')||{}).value||'';AU.range='custom';AU.page=1;load().then(()=>ADM.render());},
  auReload(){load().then(()=>{ADM.render();toast('日志已刷新');});},
  auExport:exportCsv,
  auPage(p){AU.page=+p||1;AU.openId=null;load().then(()=>ADM.render());},
  auToggleRow(id){const n=+id;AU.openId=AU.openId===n?null:n;ADM.render();},
  auMyCat(c){AU.myCat=c||'';AU.myPage=1;loadMy().then(()=>ADM.render());},
  auMyPage(p){AU.myPage=+p||1;loadMy().then(()=>ADM.render());}
});
ADM.auditUI={load,loadMy,openForUser,renderTab,renderMyActivity};
})();
