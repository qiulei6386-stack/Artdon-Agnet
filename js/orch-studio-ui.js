/* Soulighting AI Workflow Center · js/orch-studio-ui.js — 多 Agent 调度、提示词版本与统一模型看板渲染 */
'use strict';
(function(W){
const ST_ZH={
  pending:'待运行',queued:'排队中',running:'运行中',waiting_approval:'等待人工确认',
  done:'执行成功',failed:'执行失败',retrying:'重试中',syncing:'同步中',paused:'已暂停',cancelled:'已取消',
};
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

function renderTasksTab(ST){
  const tasks=ST.tasks||[],det=ST.taskDet,flows=Object.entries(ST.flows||{});
  const listHtml=tasks.length?tasks.map(t=>`<button class="or-it${det&&det.id===t.id?' on':''}" data-or="selTask:${t.id}">
    <div class="or-it-top"><b>${esc(t.title||t.task_uid)}</b>${stBadge(t.status)}</div>
    <div class="or-it-sub"><span>${esc(t.task_uid)}</span><span>步 ${t.current_step_no||0}</span><span>$${(+t.total_cost_usd||0).toFixed(4)}</span></div>
  </button>`).join(''):'<div class="mut" style="padding:24px;text-align:center">暂无调度任务，可在左侧发起</div>';

  let rightHtml='';
  if(det){
    const nodes=det.nodes||[],actNode=nodes.find(n=>n.step_no===ST.nodeStep)||nodes.find(n=>n.status==='waiting_approval'||n.status==='failed')||nodes[0];
    const pipe=nodes.map((n,i)=>{
      const on=actNode&&actNode.step_no===n.step_no,edge=i<nodes.length-1?`<div class="or-edge${n.status==='running'?' active':n.status==='done'?' done':''}">→</div>`:'';
      return `<div class="or-node st-${esc(n.status)}${on?' on':''}" data-or="selNode:${n.step_no}">
        <div style="display:flex;align-items:center;gap:6px"><small class="mut">#${n.step_no}</small><b style="font-size:12px;flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(n.label||n.agent_key)}</b></div>
        <div>${stBadge(n.status)}</div>
        <div class="mut" style="font:10.5px var(--mono)">${esc(n.model||'—')} · ${n.latency_ms||0}ms</div>
        <div class="mut" style="font:10.5px var(--mono)">tok ${(n.tokens_in||0)+(n.tokens_out||0)+(n.thoughts_tokens||0)} · $${(+n.cost_usd||0).toFixed(5)}</div>
      </div>${edge}`;
    }).join('');
    const ndHtml=actNode?`<div class="or-card">
      <div class="or-card-hd"><span>节点 #${actNode.step_no} · ${esc(actNode.label||actNode.agent_key)}</span>${stBadge(actNode.status)}
        <small class="mut" style="font-weight:400">v${actNode.prompt_version||1} · ${esc(actNode.provider||'—')}/${esc(actNode.model||'—')} · 尝试 ${actNode.attempt||0} 次</small><span class="sp"></span>
        ${actNode.status==='waiting_approval'?`<button class="pri sm" data-or="approveNode:${det.id}:${actNode.step_no}"${ST.busy?' disabled':''}>✓ 确认通过并继续</button>`:''}
        ${actNode.status!=='running'?`<button class="sm" data-or="retryNode:${det.id}:${actNode.step_no}"${ST.busy?' disabled':''}>↻ 从此节点重跑</button>`:''}
      </div>
      ${actNode.error?`<div class="note" style="color:#fca5a5;margin-bottom:8px">异常：${esc(actNode.error)}</div>`:''}
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px">
        <div><small class="mut">输入上下文（共享 JSON）</small><pre class="or-pre">${esc(jstr(actNode.input_json))}</pre></div>
        <div><small class="mut">节点输出（结构化结果）</small><pre class="or-pre">${esc(jstr(actNode.output_json))}</pre></div>
      </div>
    </div>`:'';
    rightHtml=`<div class="or-card">
      <div class="or-card-hd"><span>${esc(det.title)}</span>${stBadge(det.status)}<span class="or-pill">${esc(det.task_uid)}</span><span class="sp"></span>
        ${nodes.some(n=>n.agent_key==='product_matching')?`<button class="pri sm" data-or="openSourcing:${det.id}">🎯 选型与对比</button>`:''}
        ${nodes.some(n=>n.agent_key==='quotation')?`<button class="pri sm" data-or="openQuote:${det.id}">💰 报价与校验</button>`:''}
        ${['queued','running','waiting_approval'].includes(det.status)?`<button class="sm" data-or="pauseTask:${det.id}">⏸ 暂停</button>`:''}
        ${det.status!=='done'&&det.status!=='cancelled'?`<button class="warn sm" data-or="cancelTask:${det.id}">✕ 取消</button>`:''}
      </div>
      <div class="mut" style="font-size:12px;margin-bottom:8px">原始输入：${esc(det.input_text)}</div>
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
        <textarea id="orInput" rows="3" placeholder="如：为客户A寻找开孔75mm、10W、3000K、24°深杯防眩射灯，数量500套，使用美元报价。">${esc(ST.inputDraft)}</textarea>
        <button class="pri sm" data-or="createTask"${ST.busy?' disabled':''}>${ST.busy?'⏳ 启动中…':'▶ 调度运行'}</button>
      </div>
      <div class="or-ctrl" style="flex-direction:row"><input id="orQ" value="${esc(ST.q)}" placeholder="搜索任务名/客户/UID…"></div>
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
    <div class="or-it-sub"><span>${esc(a.agent_key)}</span><span>v${a.prompt_version||1}</span><span>${esc(a.primary_provider||'auto')}/${esc(a.primary_model||'默认')}</span></div>
  </button>`).join('');
  const pvHtml=(ST.promptVers||[]).map(v=>`<div style="padding:5px 0;border-bottom:1px solid var(--line);font-size:11.5px"><b>v${v.version}</b> · ${esc(v.note||'')} <small class="mut">${esc(v.created_by)} · ${esc(String(v.created_at||'').slice(0,16))}</small></div>`).join('');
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
      <label style="flex-direction:row;align-items:center;gap:6px"><input type="checkbox" style="width:auto" data-ag="enabled"${ag.enabled!==false?' checked':''}> 启用该 Agent</label>
      <label style="flex-direction:row;align-items:center;gap:6px"><input type="checkbox" style="width:auto" data-ag="require_human_approval"${ag.require_human_approval?' checked':''}> 输出后需要人工审核通过</label>
      <label class="full">系统提示词（修改自动升版本号，不影响历史任务快照）<textarea rows="4" data-ag="system_prompt">${esc(ag.system_prompt||'')}</textarea></label>
      <label class="full">变更备注<input data-ag="prompt_note" value="${esc(ag.prompt_note||'')}" placeholder="如：收紧缺失字段校验"></label>
    </div>
  </div>
  ${ST.isNewAgent?'':`<div class="or-card"><div class="or-card-hd"><span>提示词版本记录</span></div>${pvHtml||'<div class="mut">暂无历史版本</div>'}</div>`}`:'';

  return `<div class="or-split">
    <div class="or-left"><div class="or-ctrl"><button class="pri sm" data-or="newAgent">＋ 新增 Agent</button></div><div class="or-list">${listHtml}</div></div>
    <div class="or-right">${formHtml}</div>
  </div>`;
}

function renderModelsTab(ST){
  const s=ST.stats||{},tk=s.tasks||{},cs=s.calls||{},rd=s.redis||{},pols=ST.policies||[],ags=ST.agents||[];
  const test=ST.testRes?`<div class="note" style="margin-top:8px"><b>${testStatus(ST.testRes)}</b></div>`:'';
  function testStatus(r){return r.ok?`✓ ${esc(r.provider)}/${esc(r.model)}${r.is_fallback?'（备用切换）':''} · ${r.latency_ms}ms · tok ${r.tokens_in}+${r.tokens_out}+th:${r.thoughts_tokens} · $${r.cost_usd} · 回复：${esc((r.text||'').slice(0,80))}`:`✕ 失败：${esc(r.error||'')}`;}
  return `<div class="or-right" style="flex:1">
    <div class="or-kpis">
      <div class="or-kpi"><small>今日任务</small><b>${tk.today_tasks||0}</b></div>
      <div class="or-kpi"><small>运行中节点</small><b>${tk.active_nodes||0}</b></div>
      <div class="or-kpi"><small>今日 Token</small><b>${cs.today_tokens||0}</b></div>
      <div class="or-kpi"><small>今日 AI 费用</small><b>$${(+cs.today_cost_usd||0).toFixed(4)}</b></div>
      <div class="or-kpi"><small>本月 AI 费用</small><b>$${(+cs.month_cost_usd||0).toFixed(4)}</b></div>
      <div class="or-kpi"><small>调用成功率 / 均耗时</small><b>${cs.success_rate_pct??100}% · ${cs.avg_latency_ms||0}ms</b></div>
      <div class="or-kpi"><small>Redis 队列</small><b style="color:${rd.ok?'#6ee7b7':'#fca5a5'}">${rd.ok?'已连通':'异常'}</b></div>
    </div>
    <div class="or-card">
      <div class="or-card-hd"><span>模型路由实时连通性测试</span><span class="sp"></span>
        <select id="orTestAg" style="width:auto">${ags.map(a=>`<option value="${esc(a.agent_key)}">${esc(a.name)}</option>`).join('')}</select>
        <button class="pri sm" data-or="runModelTest"${ST.busy?' disabled':''}>⚡ 实测路由</button>
      </div>${test}
    </div>
    <div class="or-card"><div class="or-card-hd"><span>各模型消耗与费用统计（真实日志）</span></div>
      <table class="or-tbl"><tr><th>提供商 / 模型</th><th>调用数</th><th>成功</th><th>总 Token</th><th>均耗时</th><th>费用(USD)</th></tr>
        ${(s.by_model||[]).map(m=>`<tr><td>${esc(m.provider)} / <b>${esc(m.model)}</b></td><td>${m.calls}</td><td>${m.ok_calls}</td><td>${m.tokens}</td><td>${m.avg_ms}ms</td><td>$${(+m.cost_usd||0).toFixed(5)}</td></tr>`).join('')||'<tr><td colspan="6" class="mut">暂无调用记录</td></tr>'}
      </table>
    </div>
    <div class="or-card"><div class="or-card-hd"><span>模型预算、并发与单价策略（wf_model_policies）</span></div>
      <table class="or-tbl"><tr><th>策略键</th><th>匹配模型</th><th>输入 $/1M</th><th>输出 $/1M</th><th>并发</th><th>日限 $</th><th>月限 $</th><th></th></tr>
        ${pols.map(p=>`<tr data-pol="${esc(p.policy_key)}"><td><b>${esc(p.policy_key)}</b></td><td>${esc(p.provider)}:${esc(p.model_pattern)}</td>
          <td><input data-pf="input_usd_per_1m" value="${p.input_usd_per_1m}"></td>
          <td><input data-pf="output_usd_per_1m" value="${p.output_usd_per_1m}"></td>
          <td><input data-pf="max_concurrency" value="${p.max_concurrency}"></td>
          <td><input data-pf="daily_budget_usd" value="${p.daily_budget_usd}"></td>
          <td><input data-pf="monthly_budget_usd" value="${p.monthly_budget_usd}"></td>
          <td><button class="sm" data-or="savePol:${esc(p.policy_key)}">保存</button></td></tr>`).join('')}
      </table>
    </div>
  </div>`;
}

W.__orchUI={renderTasksTab,renderAgentsTab,renderModelsTab};
})(window);
