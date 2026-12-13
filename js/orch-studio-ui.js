/* Soulighting AI Workflow Center · js/orch-studio-ui.js — 10维任务中心、n8n SVG 节点流、Agent 配置与版本回滚 */
'use strict';
(function(W){
const ST_ZH={
  pending:'待运行',queued:'排队中',running:'运行中',waiting_approval:'等待人工确认',
  done:'执行成功',failed:'执行失败',retrying:'重试中',syncing:'同步中',paused:'已暂停',cancelled:'已取消',
};
const BUCKETS=[
  ['all','全部任务'],['mine','我的任务'],['running','运行中'],['waiting_approval','等待审核'],
  ['pending_email','待发邮件'],['pending_gz_sync','待回传广州'],['done','已完成'],['failed','失败'],['paused','已暂停'],['cancelled','已取消'],
];
const stBadge=s=>`<span class="or-st st-${esc(s||'pending')}">${esc(ST_ZH[s]||s||'待运行')}</span>`;
const jstr=o=>{try{return JSON.stringify(o??{},null,2);}catch(_){return String(o||'');}};

function modelOpts(providers,provKey,curModel){
  const p=(providers||[]).find(x=>x.provider===provKey);
  const list=(p&&Array.isArray(p.models_json))?p.models_json:[];
  const opts=[`<option value="">跟随提供商默认${p&&p.default_model?` (${esc(p.default_model)})`:''}</option>`];
  if(curModel&&!list.includes(curModel))opts.push(`<option value="${esc(curModel)}" selected>${esc(curModel)}</option>`);
  list.slice(0,40).forEach(m=>opts.push(`<option value="${esc(m)}"${curModel===m?' selected':''}>${esc(m)}</option>`));
  return opts.join('');
}

function renderSvgEdge(st){
  const cls=st==='running'||st==='retrying'||st==='syncing'?' active':st==='done'?' done':'';
  return `<svg class="or-svg-edge${cls}" viewBox="0 0 36 28" aria-hidden="true"><path class="bg" d="M2 14 C12 14,22 14,31 14"/><path class="flow" d="M2 14 C12 14,22 14,31 14"/><path class="arr" d="M26 9 L32 14 L26 19"/></svg>`;
}

function renderTasksTab(ST){
  const tasks=ST.tasks||[],det=ST.taskDet,flows=Object.entries(ST.flows||{}),bk=ST.buckets||{};
  const bkHtml=BUCKETS.map(([k,lbl])=>`<button class="or-bk${(ST.bucket||'all')===k?' on':''}" data-or="bucket:${k}">${lbl} <small>${bk[k]??''}</small></button>`).join('');
  const listHtml=tasks.length?tasks.map(t=>`<button class="or-it${det&&det.id===t.id?' on':''}" data-or="selTask:${t.id}">
    <div class="or-it-top"><b>${esc(t.title||t.task_uid)}</b>${stBadge(t.status)}</div>
    <div class="or-it-sub"><span>${esc(t.task_uid)}</span><span>${t.done_nodes||0}/${t.total_nodes||0}步</span><span>${t.elapsed_s||0}s</span><span>$${(+t.total_cost_usd||0).toFixed(4)}</span></div>
  </button>`).join(''):'<div class="mut" style="padding:24px;text-align:center">当前筛选下暂无任务</div>';

  let rightHtml='';
  if(det){
    const nodes=det.nodes||[],doneN=nodes.filter(n=>n.status==='done').length,pct=nodes.length?Math.round(doneN*100/nodes.length):0;
    const actNode=nodes.find(n=>n.step_no===ST.nodeStep)||nodes.find(n=>['waiting_approval','failed','running','retrying','syncing'].includes(n.status))||nodes[0];
    const pipe=nodes.map((n,i)=>{
      const on=actNode&&actNode.step_no===n.step_no,edge=i<nodes.length-1?renderSvgEdge(n.status):'';
      return `<div class="or-node st-${esc(n.status)}${on?' on':''}" data-or="selNode:${n.step_no}">
        <div style="display:flex;align-items:center;gap:6px"><small class="mut">#${n.step_no}</small><b style="font-size:12px;flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(n.label||n.agent_key)}</b></div>
        <div>${stBadge(n.status)}</div>
        <div class="mut" style="font:10.5px var(--mono)">${esc(n.model||'—')} · ${n.latency_ms||0}ms</div>
        <div class="mut" style="font:10.5px var(--mono)">tok ${(n.tokens_in||0)+(n.tokens_out||0)+(n.thoughts_tokens||0)} · $${(+n.cost_usd||0).toFixed(5)}</div>
      </div>${edge}`;
    }).join('');
    const nodeCalls=(det.model_calls||[]).filter(c=>actNode&&c.node_id===actNode.id);
    const ncHtml=nodeCalls.length?`<div style="margin-top:8px"><small class="mut">本节点模型调用日志</small><table class="or-tbl"><tr><th>模型</th><th>耗时</th><th>Token</th><th>费用</th><th>结果</th></tr>
      ${nodeCalls.map(c=>`<tr><td>${esc(c.provider)}/${esc(c.model)}${c.is_fallback?'(备)':''}</td><td>${c.latency_ms}ms</td><td>${(+c.tokens_in||0)+(+c.tokens_out||0)+(+c.thoughts_tokens||0)}</td><td>$${(+c.cost_usd||0).toFixed(5)}</td><td>${c.ok?'OK':esc(c.error)}</td></tr>`).join('')}
    </table></div>`:'';
    const ndHtml=actNode?`<div class="or-card">
      <div class="or-card-hd"><span>节点 #${actNode.step_no} · ${esc(actNode.label||actNode.agent_key)}</span>${stBadge(actNode.status)}
        <small class="mut" style="font-weight:400">v${actNode.prompt_version||1} · ${esc(actNode.provider||'—')}/${esc(actNode.model||'—')} · 尝试 ${actNode.attempt||0} 次</small><span class="sp"></span>
        ${actNode.status==='waiting_approval'?`<button class="pri sm" data-or="approveNode:${det.id}:${actNode.step_no}"${ST.busy?' disabled':''}>✓ 确认通过并继续</button>`:''}
        ${actNode.status!=='running'?`<button class="sm" data-or="retryNode:${det.id}:${actNode.step_no}"${ST.busy?' disabled':''}>↻ 幂等重跑此节点</button>`:''}
      </div>
      ${actNode.error?`<div class="note" style="color:#fca5a5;margin-bottom:8px">异常：${esc(actNode.error)}</div>`:''}
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px">
        <div><small class="mut">输入上下文（共享 JSON）</small><pre class="or-pre">${esc(jstr(actNode.input_json))}</pre></div>
        <div><small class="mut">节点输出（结构化结果）</small><pre class="or-pre">${esc(jstr(actNode.output_json))}</pre></div>
      </div>${ncHtml}
    </div>`:'';
    rightHtml=`<div class="or-card">
      <div class="or-card-hd"><span>${esc(det.title)}</span>${stBadge(det.status)}<span class="or-pill">${esc(det.task_uid)}</span>
        <span class="or-pill">进度 ${doneN}/${nodes.length} (${pct}%)</span>
        <span class="sp"></span>
        ${nodes.some(n=>n.agent_key==='product_matching')?`<button class="pri sm" data-or="openSourcing:${det.id}">🎯 选型对比</button>`:''}
        ${nodes.some(n=>n.agent_key==='quotation')?`<button class="pri sm" data-or="openQuote:${det.id}">💰 报价校验</button>`:''}
        ${det.status==='paused'?`<button class="pri sm" data-or="resumeTask:${det.id}">▶ 恢复</button>`:''}
        ${['queued','running','waiting_approval'].includes(det.status)?`<button class="sm" data-or="pauseTask:${det.id}">⏸ 暂停</button>`:''}
        ${det.status!=='done'&&det.status!=='cancelled'?`<button class="warn sm" data-or="cancelTask:${det.id}">✕ 取消</button>`:''}
      </div>
      <div class="or-prog"><span style="width:${pct}%"></span></div>
      <div class="mut" style="font-size:12px;margin:6px 0">原始输入：${esc(det.input_text)}</div>
      <div class="or-pipe">${pipe}</div>
    </div>${ndHtml}
    <div class="or-card"><div class="or-card-hd"><span>任务共享上下文（context_json）</span></div><pre class="or-pre">${esc(jstr(det.context_json))}</pre></div>`;
  }else{
    rightHtml='<div class="or-card mut">左侧选择一个任务查看节点流，或填写客户需求发起新任务。</div>';
  }

  return `<div class="or-split">
    <div class="or-left">
      <div class="or-ctrl">
        <b style="font-size:12.5px">发起新调度任务</b>
        <select id="orFlow">${flows.map(([k,v])=>`<option value="${esc(k)}"${ST.flowKey===k?' selected':''}>${esc(v.label||k)}</option>`).join('')}</select>
        <input id="orCust" value="${esc(ST.custDraft)}" placeholder="客户名称（可选，如 客户A）">
        <textarea id="orInput" rows="2" placeholder="如：为客户A寻找开孔75mm、10W、3000K射灯500套，美元报价">${esc(ST.inputDraft)}</textarea>
        <button class="pri sm" data-or="createTask"${ST.busy?' disabled':''}>${ST.busy?'⏳ 启动中…':'▶ 调度运行'}</button>
      </div>
      <div class="or-buckets">${bkHtml}</div>
      <div class="or-ctrl" style="flex-direction:row;gap:5px">
        <input id="orQ" value="${esc(ST.q)}" placeholder="搜客户/UID…">
        <select id="orAgFilt" style="width:118px"><option value="">全部Agent</option>${(ST.agents||[]).map(a=>`<option value="${esc(a.agent_key)}"${ST.agentFilter===a.agent_key?' selected':''}>${esc(a.name)}</option>`).join('')}</select>
      </div>
      <div class="or-list">${listHtml}</div>
    </div>
    <div class="or-right">${rightHtml}</div>
  </div>`;
}

function renderAgentsTab(ST){
  const list=ST.agents||[],provs=ST.providers||[],ag=ST.agentDraft||list.find(a=>a.agent_key===ST.selAgent)||list[0];
  const pOpts=(cur)=>`<option value="">不指定</option>`+provs.map(p=>`<option value="${esc(p.provider)}"${cur===p.provider?' selected':''}>${esc(p.display_name||p.provider)}${p.configured?'':'（未配Key）'}</option>`).join('');
  const listHtml=list.map(a=>`<button class="or-it${ag&&ag.agent_key===a.agent_key?' on':''}" data-or="selAgent:${esc(a.agent_key)}">
    <div class="or-it-top"><b>${esc(a.name)}</b><span class="or-st ${a.enabled?'st-done':'st-cancelled'}">${a.enabled?'启用':'停用'}</span></div>
    <div class="or-it-sub"><span>${esc(a.agent_key)}</span><span>P${a.priority||50} · v${a.prompt_version||1}</span><span>${esc(a.primary_provider||'auto')}/${esc(a.primary_model||'默认')}</span></div>
  </button>`).join('');
  const pvHtml=(ST.promptVers||[]).map(v=>`<div style="display:flex;align-items:center;gap:8px;padding:6px 0;border-bottom:1px solid var(--line);font-size:11.5px">
    <b>v${v.version}</b><span style="flex:1">${esc(v.note||'')}</span>
    <small class="mut">${esc(v.created_by)} · ${esc(String(v.created_at||'').slice(0,16))}</small>
    ${ag&&v.version!==ag.prompt_version?`<button class="sm" data-or="rollbackPrompt:${esc(ag.agent_key)}:${v.version}"${ST.busy?' disabled':''}>↩ 回滚到此版本</button>`:'<span class="or-st st-done">当前使用</span>'}
  </div>`).join('');
  const scopesStr=Array.isArray(ag&&ag.api_scopes_json)?ag.api_scopes_json.join(', '):(ag&&ag.api_scopes_str)||'';
  const trigsStr=Array.isArray(ag&&ag.trigger_modes_json)?ag.trigger_modes_json.join(', '):(ag&&ag.trigger_modes_str)||'';
  const formHtml=ag?`<div class="or-card">
    <div class="or-card-hd"><span>${ST.isNewAgent?'新建 Agent':'配置 Agent：'+esc(ag.agent_key)}</span><span class="or-pill">Prompt v${ag.prompt_version||1}</span><span class="sp"></span>
      <button class="pri sm" data-or="saveAgent"${ST.busy?' disabled':''}>💾 保存配置</button>
    </div>
    <div class="or-form">
      <label>Agent Key${ST.isNewAgent?'':'（只读）'}<input data-ag="agent_key" value="${esc(ag.agent_key||'')}"${ST.isNewAgent?'':' readonly'}></label>
      <label>显示名称<input data-ag="name" value="${esc(ag.name||'')}"></label>
      <label class="full">职责说明<input data-ag="role_desc" value="${esc(ag.role_desc||'')}"></label>
      <label>主模型提供商<select data-ag="primary_provider">${pOpts(ag.primary_provider)}</select></label>
      <label>主模型<select data-ag="primary_model">${modelOpts(provs,ag.primary_provider,ag.primary_model)}</select></label>
      <label>备用提供商<select data-ag="fallback_provider">${pOpts(ag.fallback_provider)}</select></label>
      <label>备用模型<select data-ag="fallback_model">${modelOpts(provs,ag.fallback_provider,ag.fallback_model)}</select></label>
      <label>复杂度<select data-ag="complexity">${['low','medium','high'].map(c=>`<option value="${c}"${ag.complexity===c?' selected':''}>${c}</option>`).join('')}</select></label>
      <label>模态<select data-ag="modality">${['text','vision','program','hybrid'].map(m=>`<option value="${m}"${ag.modality===m?' selected':''}>${m}</option>`).join('')}</select></label>
      <label>超时（秒）<input type="number" data-ag="timeout_s" value="${ag.timeout_s||45}"></label>
      <label>重试次数<input type="number" data-ag="max_retries" value="${ag.max_retries??1}"></label>
      <label>Max Tokens<input type="number" data-ag="max_tokens" value="${ag.max_tokens||2048}"></label>
      <label>日预算（USD）<input type="number" step="0.5" data-ag="daily_budget_usd" value="${ag.daily_budget_usd??5}"></label>
      <label>任务优先级（0-100）<input type="number" data-ag="priority" value="${ag.priority??50}"></label>
      <label>触发方式（逗号分隔）<input data-ag="trigger_modes_str" value="${esc(trigsStr)}"></label>
      <label class="full">API 权限范围（逗号分隔，遵循最小权限原则）<input data-ag="api_scopes_str" value="${esc(scopesStr)}"></label>
      <label style="flex-direction:row;align-items:center;gap:6px"><input type="checkbox" style="width:auto" data-ag="enabled"${ag.enabled!==false?' checked':''}> 启用该 Agent</label>
      <label style="flex-direction:row;align-items:center;gap:6px"><input type="checkbox" style="width:auto" data-ag="require_human_approval"${ag.require_human_approval?' checked':''}> 输出后需要人工审核通过</label>
      <label class="full">系统提示词（修改自动升版本号，不影响历史任务快照）<textarea rows="4" data-ag="system_prompt">${esc(ag.system_prompt||'')}</textarea></label>
      <label class="full">变更备注<input data-ag="prompt_note" value="${esc(ag.prompt_note||'')}" placeholder="如：收紧缺失字段校验"></label>
    </div>
  </div>
  ${ST.isNewAgent?'':`<div class="or-card"><div class="or-card-hd"><span>提示词版本记录（支持安全回滚）</span></div>${pvHtml||'<div class="mut">暂无历史版本</div>'}</div>`}`:'';

  return `<div class="or-split">
    <div class="or-left"><div class="or-ctrl"><button class="pri sm" data-or="newAgent">＋ 新增 Agent</button></div><div class="or-list">${listHtml}</div></div>
    <div class="or-right">${formHtml}</div>
  </div>`;
}

W.__orchUI={renderTasksTab,renderAgentsTab,renderModelsTab:ST=>(W.__orchViz?W.__orchViz.render(ST):'')};
})(window);
