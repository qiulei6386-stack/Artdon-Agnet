/* Soulighting AI Workflow Center · js/adm-sys.js — 系统后台：技术资料、系统与模型（健康、同步、密钥、任务路由、调用记录） */
'use strict';
(function(){
const SAPI=window.__slApi,ADM=window.ADM;if(!SAPI||!ADM)return;
const {B,api}=SAPI;
const DS={queued:['u','排队'],running:['m','处理中'],done:['f','完成'],failed:['x','失败'],waiting:['u','等待'],ready:['f','已生成'],pending:['i','待审批'],approved:['f','已批准'],archived:['f','已归档'],rejected:['x','已退回']};
const dst=s=>{const v=DS[s]||['u',s];return tag(v[0],v[1]);};
function docDrawer(d){const can=d.ds_status==='ready'&&d.approval_status==='pending',sp=d.specs_json||{};
  return `<div class="adm-dh"><div><h3 data-notr>${esc(d.model_code)} <small>v${d.version}</small></h3><span data-notr>${esc(d.filename)}</span></div>${dst(d.approval_status)}<button class="ghost" data-act="admSel" data-v="docs:${d.id}" aria-label="关闭">✕</button></div>
    <ol class="adm-steps"><li class="${d.render_status==='done'?'done':'on'}"><i>1</i>渲染 ${dst(d.render_status)}</li><li class="${d.cad_status==='done'?'done':'on'}"><i>2</i>CAD 投影 ${dst(d.cad_status)}</li><li class="${d.ds_status==='ready'?'done':''}"><i>3</i>Data Sheet ${dst(d.ds_status)}</li><li class="${d.approval_status==='approved'||d.approval_status==='archived'?'done':can?'on':''}"><i>4</i>审批</li></ol>
    ${d.reject_reason?`<div class="adm-warn">退回原因：${esc(d.reject_reason)}</div>`:''}
    ${ADM.kv([['渲染机',`<span data-notr>${esc(d.machine)}</span>`],['上传时间',esc(ADM.when(d.created_at))],['更新时间',esc(ADM.when(d.updated_at))]].concat(Object.keys(sp).slice(0,8).map(k=>[esc(k),`<span data-notr>${esc(typeof sp[k]==='object'?JSON.stringify(sp[k]):sp[k])}</span>`])))}
    <div class="adm-acts">${can?ADM.btn('agent_doc_approve|can_approve_quote','审批通过','admDocOk',d.id,1)+ADM.btn('agent_doc_approve|can_approve_quote','退回','admDocNo',d.id):''}${d.pdf_path?btn('打开 Data Sheet PDF','realPdf','d:'+d.id):''}</div>`;}
ADM.views.docs=()=>{
  if(!ADM.can('view_docs_wf|agent_doc_upload|agent_doc_approve'))return [['no',ADM.empty('没有查看技术资料的权限','请联系管理员在「权限表」中为你的账号单独授权')]];
  const f=ADM.f.docs||'',pass=d=>!f||(f==='todo'?d.ds_status==='ready'&&d.approval_status==='pending':f==='run'?d.ds_status!=='ready':d.approval_status==='approved'||d.approval_status==='archived');
  const n=k=>{const o=ADM.f.docs;ADM.f.docs=k;const c=B.docs.filter(d=>!k||(k==='todo'?d.ds_status==='ready'&&d.approval_status==='pending':k==='run'?d.ds_status!=='ready':d.approval_status==='approved'||d.approval_status==='archived')).length;ADM.f.docs=o;return c;};
  const list=B.docs.filter(d=>pass(d)&&ADM.match('docs',d.model_code,d.filename)),sel=B.docs.find(d=>d.id===ADM.sel.docs);
  const up=ADM.can('agent_doc_upload')?`<details class="adm-card adm-fold"><summary>＋ 上传 STEP / CAD 模型</summary><div class="adm-form two"><label>型号<input id="rd-model" value="TL-20"></label><label>文件（.step .stp .igs .stl）<input id="rd-file" type="file" accept=".step,.stp,.igs,.iges,.stl"></label></div><div class="adm-acts">${btn('上传并加入队列','realUploadDoc',null,1)}</div></details>`:'';
  const table=list.length?`<table class="adm-t click"><thead><tr><th>型号</th><th>文件</th><th>渲染</th><th>CAD</th><th>Data Sheet</th><th>审批</th><th>更新</th></tr></thead><tbody>${list.map(d=>`<tr class="${sel&&sel.id===d.id?'on':''}" data-act="admSel" data-v="docs:${d.id}"><td><b data-notr>${esc(d.model_code)}</b> <small>v${d.version}</small></td><td data-notr>${esc(d.filename)}</td>
      <td>${dst(d.render_status)}</td><td>${dst(d.cad_status)}</td><td>${dst(d.ds_status)}</td><td>${dst(d.approval_status)}</td><td>${esc(ADM.when(d.updated_at))}</td></tr>`).join('')}</tbody></table>`:ADM.empty(B.docs.length?'没有符合条件的资料':'还没有技术资料任务','上传模型后，渲染和 CAD 两条线会各自处理');
  return [['top',`<div class="adm-bar">${ADM.chips('docs',[['','全部',n('')],['todo','待审批',n('todo')],['run','处理中',n('run')],['ok','已批准',n('ok')]])}${ADM.search('docs','搜索型号、文件名')}</div>`],['up',up],
    ['split',`<div class="adm-split${sel?' has':''}"><div class="adm-card flush adm-list">${table}</div>${sel?`<aside class="adm-drawer">${docDrawer(sel)}</aside>`:''}</div>`]];
};
ADM.views.system=()=>{
  if(!ADM.can('view_system|can_manage_llm'))return [['no',ADM.empty('没有查看系统与模型的权限','请联系管理员在「权限表」中为你的账号单独授权')]];
  const h=B.health||{},s=B.sync||{},adm=ADM.can('can_manage_llm'),dot=(ok,l,d)=>`<div class="adm-svc ${ok?'ok':'bad'}"><i></i><b>${l}</b><small>${d}</small></div>`;
  const provs=B.provs.map(p=>`<tr><td><b data-notr>${esc(p.display_name)}</b><br><small data-notr>${esc(p.default_model||'未设置默认模型')}</small></td><td>${p.has_key?tag('f','已配置密钥'):tag('u','未配置')}${p.last_status?`<br><small class="mut" data-notr>${esc(p.last_status)}</small>`:''}</td>
    ${adm?`<td><input id="rm-${p.provider}" value="${esc(p.default_model||'')}" list="dl-${p.provider}" placeholder="默认模型" style="margin-bottom:4px"><datalist id="dl-${p.provider}">${(p.models||[]).map(m=>`<option value="${esc(m)}">`).join('')}</datalist><input id="rk-${p.provider}" type="password" placeholder="输入新密钥以更新（留空不改密钥）" autocomplete="off"></td><td class="adm-acts">${btn('保存','realSaveKey',p.provider,1)}${btn('测试连接','realTestKey',p.provider)}</td>`:'<td class="mut" colspan="2">需要「模型与系统配置」权限</td>'}</tr>`).join('');
  const tasks=B.tasks.map(t=>`<tr><td><b>${esc(t.task_name)}</b><br><small data-notr>${esc(t.task_key)}</small></td><td>${tag(t.mode==='real'?'f':'u',t.mode==='real'?'真实调用':'演示输出')}</td><td data-notr>${esc(t.provider)}${t.model?' / '+esc(t.model):''}</td>
    <td class="adm-acts">${adm?btn(t.mode==='real'?'切回演示':'启用真实调用','realTaskMode',`${t.task_key}:${t.mode==='real'?'demo':'real'}:${t.provider}`,t.mode!=='real'):''}</td></tr>`).join('');
  const usage=B.usage.slice(0,15).map(u=>`<tr><td>${esc(ADM.when(u.created_at))}</td><td data-notr>${esc(u.task_key)}</td><td data-notr>${esc(u.provider)} / ${esc(u.model)}</td><td class="num">${u.latency_ms} ms</td><td>${u.ok?tag('f','成功'):tag('x','失败')}${u.ok?'':` <small data-notr>${esc(String(u.error||'').slice(0,80))}</small>`}</td></tr>`).join('');
  return [['svc',`<div class="adm-svcs">${dot(h.ok,'API',h.ok?'正常':'有组件异常')}${dot(h.db==='ok','数据库','PostgreSQL')}${dot(h.redis==='ok','Redis','事件与队列')}${dot(!!B.ws,'实时推送',B.ws?'已连接':'未连接')}
      ${dot(!s.missing_cost,'ERP 物料',`${s.total??'—'} 个${s.missing_cost?' · 缺成本 '+s.missing_cost:''}`)}${dot(!!s.fx_as_of,'汇率',s.fx_as_of?'基准日 '+esc(s.fx_as_of):'未同步')}${dot(B.catalog.length>0,'官网产品库',B.catalog.length+' 款')}</div>`],
    ['prov',`<div class="adm-card flush"><h4>模型服务商 <small class="mut">密钥只保存在服务器，浏览器不保存也不回显</small></h4><table class="adm-t"><tbody>${provs}</tbody></table></div>`],
    ['task',`<div class="adm-card flush"><h4>任务路由<span class="sp"></span>${btn('GPT Agent 能力矩阵','gaOpen','caps')}</h4><table class="adm-t"><thead><tr><th>任务</th><th>当前方式</th><th>服务商 / 模型</th><th></th></tr></thead><tbody>${tasks}</tbody></table></div>`],
    ['use',`<div class="adm-card flush"><h4>最近的模型调用</h4>${usage?`<table class="adm-t"><thead><tr><th>时间</th><th>任务</th><th>模型</th><th class="num">耗时</th><th>结果</th></tr></thead><tbody>${usage}</tbody></table>`:ADM.empty('还没有调用记录')}</div>`]];
};
Object.assign(A,{
  admDocOk(id){ADM.run(()=>api(`/docs/${id}/approve`,{method:'POST'}),'资料已批准并生成 Data Sheet PDF');},
  admDocNo(id){const reason=prompt('退回原因：','');if(reason==null)return;ADM.run(()=>api(`/docs/${id}/reject`,{method:'POST',json:{reason:reason||'请修改后重新提交'}}),'已退回');}
});
})();
