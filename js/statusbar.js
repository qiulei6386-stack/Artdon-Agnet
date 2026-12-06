/* Soulighting AI Workflow Center · js/statusbar.js — 底部实时状态栏：服务器、广州链路、Agent、模型、运营告警 */
'use strict';
(function(){
const bar=document.getElementById('sbar');
if(!bar)return;

const ST={data:null,err:'',cliMs:null,loading:false,pop:null,anchorX:10,lastTok:'',timer:null};
const pop=document.createElement('div');
pop.id='sbPop';pop.hidden=true;
document.body.appendChild(pop);

const apiRef=()=>window.__slApi;
const pctCls=v=>v>=90?'bad':v>=75?'warn':'ok';
const ageStr=sec=>sec==null?'未心跳':sec<60?Math.round(sec)+'s 前':sec<3600?Math.round(sec/60)+'m 前':Math.round(sec/3600)+'h 前';
const upStr=sec=>{if(!sec)return '—';const d=Math.floor(sec/86400),h=Math.floor((sec%86400)/3600),m=Math.floor((sec%3600)/60);return d?`${d}天 ${h}小时`:h?`${h}小时 ${m}分`:`${m}分钟`;};
const tmStr=iso=>{if(!iso)return '';try{return new Date(iso).toLocaleTimeString('zh-CN',{hour12:false,hour:'2-digit',minute:'2-digit',second:'2-digit'});}catch(_){return '';}};

function jump(target){
  pop.hidden=true;ST.pop=null;renderBar();
  if(target==='sys'){if(window.A&&A.realOpen)A.realOpen();return;}
  if(target==='cfg'){if(window.A&&A.realOpen){if(apiRef())apiRef().B.tab='llm';A.realOpen();}return;}
  if(target==='ga'){if(window.A&&A.gaOpen){A.gaOpen();return;}if(window.S){S.scene='lead';if(window.build)build();S.sel='ga';}return;}
  if(target==='quote'){if(window.S){S.scene='quote';if(window.build)build();S.sel='quo';}return;}
  if(window.S){S.scene='lead';if(window.build)build();S.sel=target;}
}

function positionPop(){
  const w=Math.min(400,window.innerWidth-16);
  pop.style.width=w+'px';
  const left=Math.max(8,Math.min(ST.anchorX,window.innerWidth-w-8));
  pop.style.left=left+'px';
}

function renderBar(){
  const SAPI=apiRef(),B=SAPI&&SAPI.B,tok=B&&B.tok;
  if(!tok){
    const ok=B&&B.health&&B.health.ok;
    const ms=ST.cliMs!=null?` · 响应 ${ST.cliMs}ms`:'';
    bar.innerHTML=`<button class="sb-seg" data-sb="login"><span class="sb-dot ${ok?'ok':'bad'}"></span><b>东京服务器</b><span class="sb-mono">${ok?'API 正常':'连接检查中'}${ms}</span></button>
      <span class="sb-sep"></span><button class="sb-seg" data-sb="login"><span class="sb-dot idle"></span><span>未登录工作台（点击登录查看实时监控、广州链路与 Agent 状态）</span></button>
      <span class="sb-sp"></span><button class="sb-ref${ST.loading?' spin':''}" data-sb="refresh" title="刷新状态">↻</button>`;
    return;
  }
  const d=ST.data;
  if(!d){
    bar.innerHTML=`<span class="sb-seg"><span class="sb-dot run"></span><span>正在采集服务器与广州链路遥测…</span></span>`;
    return;
  }
  const srv=d.server||{},gz=d.guangzhou||{},ag=d.agents||{},md=d.models||{},ops=d.ops||{};
  const wsOn=!!(B&&B.ws);
  const srvDot=(!srv.db_ok||!srv.redis_ok)?'bad':(srv.cpu_pct>=85||srv.mem_pct>=85||srv.disk_pct>=88||!wsOn)?'warn':'ok';

  const rtt=gz.rtt||{},gzDot=(!rtt.ok||gz.online_count===0)?'bad':(gz.online_count<gz.bridge_total||rtt.rtt_ms>500)?'warn':'ok';
  const rttTxt=rtt.ok?`${Math.round(rtt.rtt_ms)}ms`:'不可达';

  const runN=ag.running_total||0,q=ag.queues||{},qTot=(q.crm_pending||0)+(q.quote_pending||0)+(q.mail_pending||0);
  let agTxt='Agent 全部待命';
  if(runN>0){
    const pts=[];
    if((ag.gpt_agent||[]).length)pts.push(`GPT(${ag.gpt_agent.length})`);
    if((ag.research||[]).length)pts.push(`背调(${ag.research.length})`);
    if((ag.discovery||[]).length)pts.push(`找客户(${ag.discovery.length})`);
    agTxt='运行中: '+pts.join(' · ');
  }else if(qTot>0){agTxt=`Agent 待命 · 待同步 ${qTot}`;}

  const inf=md.in_flight||[],provs=md.providers||[],rec=md.recent||[];
  const pri=provs.find(p=>p.provider==='openai'&&p.has_key)||provs.find(p=>p.has_key)||provs[0]||{};
  let mdDot=inf.length?'run':(pri.has_key?'ok':'idle'),mdTxt=pri.default_model||'未配置模型';
  if(inf.length){
    mdTxt=`调用中: ${inf[0].model||inf[0].provider} (${(inf[0].elapsed_ms/1000).toFixed(1)}s)`;
  }else if(rec.length){
    const last=rec[0];
    mdDot=last.ok?'ok':'warn';
    mdTxt=`${last.model||mdTxt} · 上次 ${(last.latency_ms/1000).toFixed(1)}s`;
  }

  const mb=ops.mailboxes||{},wa=ops.whatsapp||{},alN=ops.alerts_total||0;
  const alCls=alN>0?'warn':'ok';

  bar.innerHTML=`
    <button class="sb-seg${ST.pop==='server'?' on':''}" data-sb="pop:server" title="东京主机负载与连接详情">
      <span class="sb-dot ${srvDot}"></span><b>东京 ${srv.cpus||'?'}C·${srv.mem_total_gb||'?'}G</b>
      <span class="sb-mono sb-sub">CPU ${srv.cpu_pct??0}% · RAM ${srv.mem_pct??0}% · 盘 ${srv.disk_pct??0}%</span>
    </button>
    <span class="sb-sep"></span>
    <button class="sb-seg${ST.pop==='gz'?' on':''}" data-sb="pop:gz" title="东京 ↔ 广州延迟与 3 路 ERP 桥接心跳">
      <span class="sb-dot ${gzDot}"></span><b>广州</b>
      <span class="sb-mono">${rttTxt} · ${gz.online_count||0}/${gz.bridge_total||3}桥接</span>
    </button>
    <span class="sb-sep"></span>
    <button class="sb-seg${ST.pop==='agents'?' on':''}" data-sb="pop:agents" title="运行中的 Agent 与同步队列">
      <span class="sb-dot ${runN>0?'run':'ok'}"></span><span>${esc(agTxt)}</span>
    </button>
    <span class="sb-sep opt"></span>
    <button class="sb-seg sb-opt${ST.pop==='models'?' on':''}" data-sb="pop:models" title="当前调用中的 AI 模型与最近记录">
      <span class="sb-dot ${mdDot}"></span><span class="sb-mono">${esc(mdTxt)}</span>
    </button>
    <span class="sb-sp"></span>
    <button class="sb-seg sb-opt${ST.pop==='ops'?' on':''}" data-sb="pop:ops" title="发信配额、WhatsApp 与待处理告警">
      <span>✉ ${mb.sent_today||0}/${mb.daily_limit||0}</span>
      <span class="sb-sub">· WA ${wa.enabled?'开':'关'}</span>
      <span class="sb-pill ${alCls}">⚠ ${alN}</span>
    </button>
    <button class="sb-ref${ST.loading?' spin':''}" data-sb="refresh" title="立即刷新并重测广州延迟">↻</button>`;
}

function renderPop(){
  if(!ST.pop||!ST.data){pop.hidden=true;return;}
  const d=ST.data,srv=d.server||{},gz=d.guangzhou||{},ag=d.agents||{},md=d.models||{},ops=d.ops||{};
  const B=apiRef()&&apiRef().B,wsOn=!!(B&&B.ws);
  let html='';
  if(ST.pop==='server'){
    html=`<div class="sb-hd"><span class="sb-dot ${srv.db_ok&&srv.redis_ok?'ok':'bad'}"></span><b>东京主服务器（raxlio.com）</b><span class="sp"></span><button class="ghost" data-sb="close">✕</button></div>
      <div class="sb-grid">
        <div class="sb-kv"><small>CPU (${srv.cpus} vCPU · Load ${(srv.load||[]).join('/')})</small><strong>${srv.cpu_pct}%</strong><div class="sb-bar"><i class="${pctCls(srv.cpu_pct)}" style="width:${srv.cpu_pct}%"></i></div></div>
        <div class="sb-kv"><small>内存 (${srv.mem_used_gb} / ${srv.mem_total_gb} GB)</small><strong>${srv.mem_pct}%</strong><div class="sb-bar"><i class="${pctCls(srv.mem_pct)}" style="width:${srv.mem_pct}%"></i></div></div>
        <div class="sb-kv"><small>磁盘 (${srv.disk_used_gb} / ${srv.disk_total_gb} GB)</small><strong>${srv.disk_pct}%</strong><div class="sb-bar"><i class="${pctCls(srv.disk_pct)}" style="width:${srv.disk_pct}%"></i></div></div>
        <div class="sb-kv"><small>本机 ↔ 东京 API 延迟 / 运行时长</small><strong>${ST.cliMs!=null?ST.cliMs+'ms':'—'} · ${upStr(srv.uptime_sec)}</strong></div>
      </div>
      <div class="sb-list">
        <div class="sb-row"><span class="sb-dot ${srv.db_ok?'ok':'bad'}"></span><span class="tx">PostgreSQL 数据库</span><small>${srv.db_ok?'在线':'异常'}</small></div>
        <div class="sb-row"><span class="sb-dot ${srv.redis_ok?'ok':'bad'}"></span><span class="tx">Redis 队列与缓存</span><small>${srv.redis_ok?'在线':'异常'}</small></div>
        <div class="sb-row"><span class="sb-dot ${wsOn?'ok':'warn'}"></span><span class="tx">WebSocket 实时推送</span><small>${wsOn?'已连接':'重连中'}</small></div>
      </div>
      <div class="sb-ft"><button class="sb-btn" data-sb="jump:sys">打开系统后台</button><span class="sp"></span><small class="mut">采集于 ${tmStr(d.ts)}</small></div>`;
  }else if(ST.pop==='gz'){
    const rtt=gz.rtt||{},rows=(gz.bridges||[]).map(b=>`<div class="sb-row"><span class="sb-dot ${b.online?'ok':'bad'}"></span><span class="tx">${esc(b.label)} <small class="mut">${esc(b.ip||'')}</small></span><small>${b.online?'在线 · ':''}${ageStr(b.age_sec)}</small></div>`).join('');
    html=`<div class="sb-hd"><span class="sb-dot ${rtt.ok?'ok':'bad'}"></span><b>东京 ↔ 广州链路与桥接</b><span class="sp"></span><button class="ghost" data-sb="close">✕</button></div>
      <div class="sb-grid">
        <div class="sb-kv"><small>TCP RTT 延迟 (${esc(rtt.host||'—')}:${rtt.port||443})</small><strong>${rtt.ok?rtt.rtt_ms+' ms':'不可达'}</strong></div>
        <div class="sb-kv"><small>广州桥接进程在线数</small><strong>${gz.online_count} / ${gz.bridge_total}</strong></div>
      </div>
      <div class="sb-sec">广州本地同步桥接心跳（65 秒内有轮询视为在线）</div>
      <div class="sb-list">${rows}</div>
      <div class="sb-ft"><button class="sb-btn" data-sb="probe">立即重测 RTT</button><span class="sp"></span><small class="mut">${rtt.error?esc(rtt.error):'检测于 '+tmStr(rtt.checked_at)}</small></div>`;
  }else if(ST.pop==='agents'){
    const list=[];
    (ag.gpt_agent||[]).forEach(t=>list.push(`<div class="sb-row"><span class="sb-dot run"></span><span class="tx">GPT Agent #${t.id} · ${esc(t.goal)}</span><button class="sb-btn" data-sb="jump:ga">打开</button></div>`));
    (ag.research||[]).forEach(t=>list.push(`<div class="sb-row"><span class="sb-dot run"></span><span class="tx">客户背调 · ${esc(t.name)}</span><button class="sb-btn" data-sb="jump:enr">查看</button></div>`));
    (ag.discovery||[]).forEach(t=>list.push(`<div class="sb-row"><span class="sb-dot run"></span><span class="tx">自动找客户 · ${esc(t.target)}</span><button class="sb-btn" data-sb="jump:src">查看</button></div>`));
    const q=ag.queues||{};
    html=`<div class="sb-hd"><span class="sb-dot ${ag.running_total?'run':'ok'}"></span><b>Agent 与后台作业 (${ag.running_total} 运行中)</b><span class="sp"></span><button class="ghost" data-sb="close">✕</button></div>
      <div class="sb-list">${list.length?list.join(''):'<div class="sb-row"><span class="sb-dot ok"></span><span class="tx">当前所有 Agent 处于待命空闲状态</span></div>'}</div>
      <div class="sb-sec">待处理同步与发送队列</div>
      <div class="sb-list">
        <div class="sb-row"><span class="tx">CRM 待推广州</span><small>${q.crm_pending||0} 家</small><button class="sb-btn" data-sb="jump:crm">节点</button></div>
        <div class="sb-row"><span class="tx">报价单待推广州</span><small>${q.quote_pending||0} 单</small><button class="sb-btn" data-sb="jump:quote">报价</button></div>
        <div class="sb-row"><span class="tx">营销邮件待发出</span><small>${q.mail_pending||0} 封</small><button class="sb-btn" data-sb="jump:out">触达</button></div>
      </div>`;
  }else if(ST.pop==='models'){
    const inf=md.in_flight||[],rec=md.recent||[],provs=md.providers||[];
    const infRows=inf.map(x=>`<div class="sb-row"><span class="sb-dot run"></span><span class="tx">${esc(x.model||x.provider)} · ${esc(x.task)}</span><small>${(x.elapsed_ms/1000).toFixed(1)}s</small></div>`).join('');
    const recRows=rec.map(r=>`<div class="sb-row"><span class="sb-dot ${r.ok?'ok':'bad'}"></span><span class="tx">${esc(r.model)} <small class="mut">${esc(r.task)}</small></span><small>${r.latency_ms}ms · ${tmStr(r.created_at)}</small></div>`).join('');
    const pTxt=provs.filter(p=>p.has_key).map(p=>`${p.provider}:${p.default_model||'—'}`).join(' · ');
    html=`<div class="sb-hd"><span class="sb-dot ${inf.length?'run':'ok'}"></span><b>AI 模型工作状态</b><span class="sp"></span><button class="ghost" data-sb="close">✕</button></div>
      ${inf.length?`<div class="sb-sec">当前正在调用</div><div class="sb-list">${infRows}</div>`:''}
      <div class="sb-sec">已就绪默认模型</div>
      <div class="sb-row"><span class="sb-mono tx">${esc(pTxt||'未配置密钥')}</span><button class="sb-btn" data-sb="jump:cfg">设置</button></div>
      <div class="sb-sec">最近 8 次调用审计</div>
      <div class="sb-list">${recRows||'<div class="sb-row"><span class="tx mut">暂无近期调用记录</span></div>'}</div>`;
  }else if(ST.pop==='ops'){
    const mb=ops.mailboxes||{},wa=ops.whatsapp||{},al=ops.alerts||{};
    html=`<div class="sb-hd"><span class="sb-dot ${ops.alerts_total?'warn':'ok'}"></span><b>渠道配额与待处理告警</b><span class="sp"></span><button class="ghost" data-sb="close">✕</button></div>
      <div class="sb-grid">
        <div class="sb-kv"><small>多域名发件箱今日已发 / 上限</small><strong>${mb.sent_today||0} / ${mb.daily_limit||0} (${mb.active_count||0} 个)</strong></div>
        <div class="sb-kv"><small>WhatsApp Cloud API</small><strong>${wa.enabled?'已启用':(wa.configured?'已配置未启用':'未接入')}</strong></div>
      </div>
      <div class="sb-sec">异常与待审批明细</div>
      <div class="sb-list">
        <div class="sb-row"><span class="sb-dot ${al.pending_quotes?'warn':'ok'}"></span><span class="tx">待审批报价单</span><small>${al.pending_quotes||0}</small><button class="sb-btn" data-sb="jump:quote">查看</button></div>
        <div class="sb-row"><span class="sb-dot ${al.pending_docs?'warn':'ok'}"></span><span class="tx">待审批技术资料 PDF</span><small>${al.pending_docs||0}</small><button class="sb-btn" data-sb="jump:sys">后台</button></div>
        <div class="sb-row"><span class="sb-dot ${(al.failed_crm_gz||al.failed_quote_gz)?'warn':'ok'}"></span><span class="tx">广州同步失败 (CRM ${al.failed_crm_gz||0} / 报价 ${al.failed_quote_gz||0})</span><button class="sb-btn" data-sb="jump:sys">排查</button></div>
        <div class="sb-row"><span class="sb-dot ${(al.failed_mail_24h||mb.err_count)?'warn':'ok'}"></span><span class="tx">邮件异常 (24h失败 ${al.failed_mail_24h||0} · 邮箱错 ${mb.err_count||0})</span><button class="sb-btn" data-sb="jump:out">查看</button></div>
      </div>`;
  }
  pop.innerHTML=html;pop.hidden=false;positionPop();
}

async function refresh(force){
  if(ST.loading&&!force)return;
  const SAPI=apiRef(),B=SAPI&&SAPI.B;
  ST.loading=true;renderBar();
  const t0=performance.now();
  try{
    if(B&&B.tok){
      ST.data=await SAPI.api('/system/telemetry'+(force?'?force=1':''));
      ST.err='';
    }else if(SAPI){
      B.health=await fetch(SAPI.API+'/health').then(r=>r.json()).catch(()=>({ok:false}));
    }
    ST.cliMs=Math.round(performance.now()-t0);
  }catch(e){ST.err=e.message;}
  ST.loading=false;
  renderBar();
  if(ST.pop)renderPop();
}

bar.addEventListener('click',e=>{
  const btn=e.target.closest('[data-sb]');if(!btn)return;
  const v=btn.dataset.sb;
  if(v==='refresh'||v==='probe'){refresh(true);return;}
  if(v==='login'){if(window.A&&A.realOpen)A.realOpen();return;}
  if(v.startsWith('pop:')){
    const k=v.slice(4);
    ST.pop=ST.pop===k?null:k;
    ST.anchorX=btn.getBoundingClientRect().left;
    renderBar();renderPop();
  }
});
pop.addEventListener('click',e=>{
  const btn=e.target.closest('[data-sb]');if(!btn)return;
  const v=btn.dataset.sb;
  if(v==='close'){ST.pop=null;renderBar();renderPop();}
  else if(v==='probe'){refresh(true);}
  else if(v.startsWith('jump:')){jump(v.slice(5));}
});
document.addEventListener('click',e=>{
  if(ST.pop&&!e.target.closest('#sbPop')&&!e.target.closest('#sbar')){ST.pop=null;renderBar();renderPop();}
});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&ST.pop){ST.pop=null;renderBar();renderPop();}});
document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='visible')refresh(false);});

function tick(){
  const tok=(apiRef()&&apiRef().B&&apiRef().B.tok)||'';
  if(tok!==ST.lastTok){ST.lastTok=tok;if(!tok)ST.data=null;refresh(false);}
  else if(document.visibilityState==='visible'){refresh(false);}
}
window.SBAR={refresh,getData:()=>ST.data,openPop:k=>{ST.pop=k;renderBar();renderPop();}};
renderBar();
const _sa=apiRef();
if(_sa&&_sa.injectBtn){const _origInj=_sa.injectBtn;_sa.injectBtn=function(){const r=_origInj.apply(this,arguments);tick();return r;};}
setTimeout(()=>{tick();ST.timer=setInterval(tick,8000);},400);
})();
