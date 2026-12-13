/* Soulighting AI Workflow Center · js/orch-studio-viz.js — 第九步：多 Agent 实时看板、SSE 推送与成本/性能管理中心 */
'use strict';
(function(W){
const {B,api}=W.__slApi||{};
const ST_ZH={running:'运行中',waiting_approval:'等待人工确认',retrying:'重试中',syncing:'同步中',failed:'执行失败',idle:'待命',disabled:'已停用'};
const VZ={monitor:null,telemetry:null,calls:[],callFilter:{agent_key:'',provider:'',ok:''},days:14,es:null,sseState:'off',liveEvents:[],loading:false};

function pctBar(val,max){
  const p=max>0?Math.min(100,Math.round((val/max)*1000)/10):0;
  const cls=p>=85?' bad':p>=60?' warn':'';
  return `<div class="vz-bar"><span class="vz-fill${cls}" style="width:${p}%"></span></div>`;
}

async function load(render,opts){
  if(!B||!B.tok)return;
  if(VZ.loading&&!(opts&&opts.force))return;
  VZ.loading=true;
  try{
    const cf=VZ.callFilter,qs=new URLSearchParams({limit:'50'});
    if(cf.agent_key)qs.set('agent_key',cf.agent_key);
    if(cf.provider)qs.set('provider',cf.provider);
    if(cf.ok)qs.set('ok',cf.ok);
    const [m,t,c]=await Promise.all([api('/orch/monitor'),api(`/orch/telemetry?days=${VZ.days}`),api(`/orch/calls?${qs}`)]);
    VZ.monitor=m;VZ.telemetry=t;VZ.calls=(c&&c.calls)||[];
    if(Array.isArray(m&&m.recent_events)&&!VZ.liveEvents.length)VZ.liveEvents=m.recent_events.slice(0,25);
  }catch(e){toast(e.message);}
  finally{VZ.loading=false;if(render)render();}
}

let _deb=null;
function connectStream(onEvent,onStatus){
  if(!B||!B.tok||typeof EventSource==='undefined')return;
  if(VZ.es)return;
  const url=`${B.base||'/api/v1'}/orch/stream?token=${encodeURIComponent(B.tok)}`;
  const es=new EventSource(url);
  VZ.es=es;VZ.sseState='connecting';
  es.addEventListener('ready',()=>{VZ.sseState='connected';if(onStatus)onStatus();});
  es.addEventListener('orch',e=>{
    let ev={message:e.data,event_type:'event',created_at:new Date().toISOString()};
    try{ev={...ev,...JSON.parse(e.data)};}catch(_){}
    VZ.liveEvents.unshift(ev);
    if(VZ.liveEvents.length>40)VZ.liveEvents.length=40;
    clearTimeout(_deb);
    _deb=setTimeout(()=>{if(onEvent)onEvent();},450);
  });
  es.onerror=()=>{VZ.sseState='fallback';if(onStatus)onStatus();};
}

function disconnectStream(){
  clearTimeout(_deb);
  if(VZ.es){try{VZ.es.close();}catch(_){} VZ.es=null;}
  VZ.sseState='off';
}

function renderTrendSvg(trend){
  const list=trend||[],maxC=Math.max(0.0001,...list.map(x=>+x.cost_usd||0));
  const bw=38,gap=10,h=106,padTop=14,w=Math.max(420,list.length*(bw+gap)+20);
  const bars=list.map((d,i)=>{
    const c=+d.cost_usd||0,bh=c>0?Math.max(4,Math.round((c/maxC)*(h-padTop-24))):2,x=12+i*(bw+gap),y=h-20-bh;
    const op=c>0?0.9:0.22;
    return `<g><rect x="${x}" y="${y}" width="${bw}" height="${bh}" rx="4" fill="#38bdf8" fill-opacity="${op}"><title>${esc(d.day)}: $${c.toFixed(5)} · ${d.tokens||0} tok · ${d.calls||0} 次</title></rect>
      <text x="${x+bw/2}" y="${h-5}" text-anchor="middle" font-size="9.5" fill="currentColor" opacity=".65">${esc(String(d.day||'').slice(5))}</text>
      ${c>0?`<text x="${x+bw/2}" y="${y-3}" text-anchor="middle" font-size="9" fill="#7dd3fc">$${c>=0.01?c.toFixed(2):c.toFixed(4)}</text>`:''}</g>`;
  }).join('');
  return `<svg class="vz-svg-chart" viewBox="0 0 ${w} ${h}" role="img" aria-label="近${list.length}天每日AI费用趋势">${bars}</svg>`;
}

function render(ST,renderFn){
  if(!VZ.monitor&&!VZ.loading)setTimeout(()=>load(renderFn),10);
  const mon=VZ.monitor||{},tel=VZ.telemetry||{},k=tel.kpis||{},s=ST.stats||{},pols=ST.policies||[],ags=ST.agents||[];
  const sseTxt=VZ.sseState==='connected'?'SSE 实时推送已连接':VZ.sseState==='fallback'?'轮询降级中':'准备连接';
  const sseOk=VZ.sseState==='connected';
  const alerts=tel.budget_alerts||[];
  const alertHtml=alerts.length?`<div class="qt-warn">⚠ 预算预警：${alerts.map(a=>`${esc(a.scope)} 已消耗 $${a.today_cost_usd} / 上限 $${a.limit_usd}`).join('；')}</div>`:'';

  const cards=(mon.agents_live||[]).map(a=>{
    const stCls=a.live_status==='running'||a.live_status==='retrying'||a.live_status==='syncing'?'st-running':a.live_status==='waiting_approval'?'st-waiting_approval':a.live_status==='failed'?'st-failed':a.live_status==='disabled'?'st-cancelled':'st-done';
    const actTxt=a.current_task_uid?`任务 <a href="#" data-vz="openTask:${a.current_task_id}">${esc(a.current_task_uid)}</a> #${a.current_step_no||0} · ${a.elapsed_s}s`:'当前待命 · 无阻塞任务';
    return `<div class="vz-card st-${esc(a.live_status)}">
      <div class="vz-top"><b>${esc(a.name)}</b><span class="or-st ${stCls}">${esc(ST_ZH[a.live_status]||a.live_status)}</span></div>
      <div class="mut" style="font-size:11px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${actTxt}</div>
      <div class="mut" style="font:10.5px var(--mono)">${esc(a.primary_provider||'auto')}/${esc(a.current_model||'默认')} · 今日 ${a.today_calls} 次 (${a.success_rate_pct}%)</div>
      <div style="display:flex;align-items:center;gap:6px;font:11px var(--mono)"><span>$${(+a.today_cost_usd||0).toFixed(4)} / $${(+a.daily_budget_usd||0).toFixed(1)}</span><span class="sp"></span><span>${a.today_tokens} tok</span></div>
      ${pctBar(a.today_cost_usd,a.daily_budget_usd)}
    </div>`;
  }).join('')||'<div class="mut">正在加载 Agent 实时状态…</div>';

  const kpiItems=[
    ['今日任务',k.today_tasks||0],['运行中 Agent / 节点',`${k.running_agents||0} / ${k.active_nodes||0}`],
    ['等待人工确认',k.waiting_tasks||0],['今日 Token',k.today_tokens||0],
    ['今日 AI 费用',`$${(+k.today_cost_usd||0).toFixed(4)}`],['本月 AI 费用',`$${(+k.month_cost_usd||0).toFixed(4)}`],
    ['每张报价均摊成本',`$${(+k.avg_cost_per_quote_usd||0).toFixed(5)}`],['每次选型均摊成本',`$${(+k.avg_cost_per_sourcing_usd||0).toFixed(5)}`],
    ['平均任务耗时',`${k.avg_task_duration_s||0}s`],['任务成功率',`${k.task_success_rate_pct??100}%`],
    ['邮件 / 广州同步成功率',`${k.email_success_rate_pct??100}% / ${k.gz_sync_success_rate_pct??100}%`],
  ];

  const test=ST.testRes?`<div class="note" style="margin-top:8px"><b>${ST.testRes.ok?`✓ ${esc(ST.testRes.provider)}/${esc(ST.testRes.model)} · ${ST.testRes.latency_ms}ms · $${ST.testRes.cost_usd} · ${esc((ST.testRes.text||'').slice(0,70))}`:`✕ ${esc(ST.testRes.error||'')}`}</b></div>`:'';
  const evHtml=(VZ.liveEvents||[]).slice(0,15).map(ev=>`<div class="vz-ev"><span class="or-st st-${esc(ev.event_type||'queued')}">${esc(ev.event_type||'ev')}</span><b>#${esc(ev.entity_id||ev.task_id||'')}</b><span>${esc(ev.message||'')}</span><small class="mut">${esc(String(ev.created_at||'').slice(11,19))}</small></div>`).join('')||'<div class="mut" style="font-size:11.5px">暂无实时执行事件</div>';

  return `<div class="or-right" style="flex:1">
    <div class="or-card">
      <div class="or-card-hd"><span>📡 多 Agent 实时运行看板</span>
        <span class="or-pill${sseOk?'':' bad'}">${sseTxt}</span>
        <span class="or-pill">日预算 $${(+k.today_cost_usd||0).toFixed(4)} / $${k.global_daily_budget_usd||15}</span>
        <span class="or-pill">月预算 $${(+k.month_cost_usd||0).toFixed(4)} / $${k.global_monthly_budget_usd||250}</span>
        <span class="sp"></span>
        <button class="sm" data-vz="reload"${VZ.loading?' disabled':''}>↻ 刷新遥测</button>
      </div>
      ${alertHtml}
      <div class="vz-grid">${cards}</div>
    </div>
    <div class="or-kpis">${kpiItems.map(([t,v])=>`<div class="or-kpi"><small>${t}</small><b>${v}</b></div>`).join('')}</div>
    <div class="or-card">
      <div class="or-card-hd"><span>📈 近 ${VZ.days} 天每日 AI 费用与 Token 趋势（真实日志）</span><span class="sp"></span>
        ${[7,14,30].map(n=>`<button class="sm${VZ.days===n?' pri':''}" data-vz="days:${n}">${n}天</button>`).join('')}
      </div>
      ${renderTrendSvg(tel.daily_trend)}
    </div>
    <div class="br-grid">
      <div class="or-card"><div class="or-card-hd"><span>各 Agent 成本分布</span></div>
        <table class="or-tbl"><tr><th>Agent</th><th>调用</th><th>总 Token</th><th>今日 / 总费用</th></tr>
          ${(tel.by_agent||[]).filter(x=>x.calls>0).map(a=>`<tr><td><b>${esc(a.name)}</b></td><td>${a.ok_calls}/${a.calls}</td><td>${a.tokens}</td><td>$${(+a.today_cost_usd||0).toFixed(4)} / $${(+a.total_cost_usd||0).toFixed(5)}</td></tr>`).join('')||'<tr><td colspan="4" class="mut">暂无 Agent 费用记录</td></tr>'}
        </table>
      </div>
      <div class="or-card"><div class="or-card-hd"><span>各模型消耗统计</span></div>
        <table class="or-tbl"><tr><th>提供商 / 模型</th><th>成功/总</th><th>总 Token</th><th>均耗时</th><th>费用</th></tr>
          ${(tel.by_model||[]).map(m=>`<tr><td>${esc(m.provider)}/<b>${esc(m.model)}</b></td><td>${m.ok_calls}/${m.calls}</td><td>${m.tokens}</td><td>${m.avg_ms}ms</td><td>$${(+m.cost_usd||0).toFixed(5)}</td></tr>`).join('')||'<tr><td colspan="5" class="mut">暂无调用记录</td></tr>'}
        </table>
      </div>
    </div>
    <div class="or-card">
      <div class="or-card-hd"><span>🎛 统一模型路由实测与预算策略（wf_model_policies）</span><span class="sp"></span>
        <select id="orTestAg" style="width:auto">${ags.map(a=>`<option value="${esc(a.agent_key)}">${esc(a.name)}</option>`).join('')}</select>
        <button class="pri sm" data-or="runModelTest"${ST.busy?' disabled':''}>⚡ 实测路由</button>
      </div>${test}
      <table class="or-tbl" style="margin-top:8px"><tr><th>策略键</th><th>匹配模型</th><th>输入 $/1M</th><th>输出 $/1M</th><th>并发</th><th>日限 $</th><th>月限 $</th><th></th></tr>
        ${pols.map(p=>`<tr data-pol="${esc(p.policy_key)}"><td><b>${esc(p.policy_key)}</b></td><td>${esc(p.provider)}:${esc(p.model_pattern)}</td>
          <td><input data-pf="input_usd_per_1m" value="${p.input_usd_per_1m}"></td><td><input data-pf="output_usd_per_1m" value="${p.output_usd_per_1m}"></td>
          <td><input data-pf="max_concurrency" value="${p.max_concurrency}"></td><td><input data-pf="daily_budget_usd" value="${p.daily_budget_usd}"></td>
          <td><input data-pf="monthly_budget_usd" value="${p.monthly_budget_usd}"></td><td><button class="sm" data-or="savePol:${esc(p.policy_key)}">保存</button></td></tr>`).join('')}
      </table>
    </div>
    <div class="br-grid">
      <div class="or-card"><div class="or-card-hd"><span>🧾 模型调用执行日志（wf_model_calls）</span><span class="sp"></span>
        <select data-vzf="agent_key" style="width:auto"><option value="">全部 Agent</option>${ags.map(a=>`<option value="${esc(a.agent_key)}"${VZ.callFilter.agent_key===a.agent_key?' selected':''}>${esc(a.name)}</option>`).join('')}</select>
        <select data-vzf="ok" style="width:auto"><option value="">全部状态</option><option value="true"${VZ.callFilter.ok==='true'?' selected':''}>成功</option><option value="false"${VZ.callFilter.ok==='false'?' selected':''}>失败</option></select>
      </div>
        <div style="max-height:240px;overflow:auto"><table class="or-tbl"><tr><th>Agent</th><th>模型</th><th>耗时</th><th>Token</th><th>费用</th><th>结果</th></tr>
          ${(VZ.calls||[]).slice(0,25).map(c=>`<tr><td>${esc(c.agent_key)}</td><td>${esc(c.provider)}/${esc(c.model)}${c.is_fallback?'(备)':''}</td><td>${c.latency_ms}ms</td><td>${(+c.tokens_in||0)+(+c.tokens_out||0)+(+c.thoughts_tokens||0)}</td><td>$${(+c.cost_usd||0).toFixed(5)}</td><td>${c.ok?'<span class="or-st st-done">OK</span>':`<span class="or-st st-failed" title="${esc(c.error)}">FAIL</span>`}</td></tr>`).join('')||'<tr><td colspan="6" class="mut">暂无日志</td></tr>'}
        </table></div>
      </div>
      <div class="or-card"><div class="or-card-hd"><span>⚡ 实时调度事件流（Redis/SSE）</span></div><div class="vz-feed">${evHtml}</div></div>
    </div>
  </div>`;
}

function onFilter(el,renderFn){if(el.dataset&&el.dataset.vzf){VZ.callFilter[el.dataset.vzf]=el.value;load(renderFn,{force:true});}}
async function onClick(cmd,ST,renderFn,switchTask){
  if(cmd==='reload')return load(renderFn,{force:true});
  if(cmd.startsWith('days:')){VZ.days=+cmd.slice(5);return load(renderFn,{force:true});}
  if(cmd.startsWith('openTask:')&&switchTask){return switchTask(+cmd.slice(9));}
}

W.__orchViz={load,connectStream,disconnectStream,render,onFilter,onClick};
})(window);
