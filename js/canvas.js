/* Soulighting AI Workflow Center · js/canvas.js — 画布渲染视图与内嵌 SVG 示例素材（ART） */
'use strict';
/* ================= 视图：画布 ================= */
const stage=$('#stage'),world=$('#world'),nodesEl=$('#nodes'),edgeG=$('#edgeG'),pop=$('#pop'),dock=$('#dock');
const NS='http://www.w3.org/2000/svg';
let els={n:{},e:[]};
function build(){
  const sc=cur();nodesEl.innerHTML='';edgeG.innerHTML='';els={n:{},e:[]};
  for(const e of sc.edges){const b=document.createElementNS(NS,'path'),f=document.createElementNS(NS,'path');b.setAttribute('class','e-base');f.setAttribute('class','e-flow');edgeG.append(b,f);els.e.push({e,b,f});}
  for(const id of sc.order){const d=sc.defs[id],l=sc.lay[id],el=document.createElement('div');el.dataset.id=id;
    if(d.kind==='res'){el.className='node res';el.innerHTML='<span class="nm" style="font-size:13px;font-weight:500"></span>';els.n[id]={el,nm:el.firstChild};}
    else{el.className='node';el.innerHTML=`<div class="nh"><span class="ic"></span><span class="nm"></span><span class="ty t-${d.type}" title="${TYPE[d.type][1]}">${TYPE[d.type][0]}</span></div><div class="tk"></div><div class="nf"><span class="badge"></span><span class="oth"></span><span class="pc"></span></div><div class="bar"><i></i></div>`;
      els.n[id]={el,nm:el.querySelector('.nm'),bd:el.querySelector('.badge'),tk:el.querySelector('.tk'),oth:el.querySelector('.oth'),pc:el.querySelector('.pc'),bar:el.querySelector('.bar i')};
      el.querySelector('.ic').innerHTML=robotSVG(sc.id,id);}
    el.style.width=l.w+'px';nodesEl.append(el);}
  pop._edit=null;$('#fsel')._h=null;
  if(!sc.fitted){sc.fitted=true;fit();}
  fxEnter(sc);
}
function pads(){return {l:64,r:20,t:64,b:dock.offsetHeight+30};}
function fit(){
  const sc=cur(),W=stage.clientWidth,H=stage.clientHeight;if(!W||!H)return;
  let x0=1e9,y0=1e9,x1=-1e9,y1=-1e9;for(const id of sc.order){const n=sc.lay[id];x0=Math.min(x0,n.x);y0=Math.min(y0,n.y);x1=Math.max(x1,n.x+n.w);y1=Math.max(y1,n.y+n.h);}
  const p=pads(),aw=Math.max(120,W-p.l-p.r),ah=Math.max(120,H-p.t-p.b);
  const k=Math.max(.25,Math.min(1.15,aw/(x1-x0),ah/(y1-y0)));
  sc.view={k,x:p.l+(aw-(x1-x0)*k)/2-x0*k,y:p.t+(ah-(y1-y0)*k)/2-y0*k};sc.touched=false;
}
function zoomAt(px,py,f){const v=cur().view,k=Math.max(.25,Math.min(2.2,v.k*f)),wx=(px-v.x)/v.k,wy=(py-v.y)/v.k;v.k=k;v.x=px-wx*k;v.y=py-wy*k;cur().touched=true;}
function zoomBy(f){zoomAt(stage.clientWidth/2,stage.clientHeight/2,f);}
function port(n,s){const cx=n.x+n.w/2,cy=n.y+n.h/2;return s==='r'?[n.x+n.w,cy,1,0]:s==='l'?[n.x,cy,-1,0]:s==='b'?[cx,n.y+n.h,0,1]:[cx,n.y,0,-1];}
function edgePath(a,b){
  const dx=(b.x+b.w/2)-(a.x+a.w/2),dy=(b.y+b.h/2)-(a.y+a.h/2);let sa,sb;
  if(Math.abs(dx)>=Math.abs(dy)*.9){sa=dx>0?'r':'l';sb=dx>0?'l':'r';}else{sa=dy>0?'b':'t';sb=dy>0?'t':'b';}
  const p=port(a,sa),q=port(b,sb),d=Math.max(30,Math.hypot(q[0]-p[0],q[1]-p[1])*.42);
  return `M${p[0]},${p[1]} C${p[0]+p[2]*d},${p[1]+p[3]*d} ${q[0]+q[2]*d},${q[1]+q[3]*d} ${q[0]},${q[1]}`;
}
/* 节点的显示状态：全部由状态源推导 */
function vw(sc,f,id){
  const c=C(sc,f,id),n=c.n;let cls=ST[n.status][0],txt=n.label||ST[n.status][1],held=false;
  if(f.takeover&&!c.d.agg&&(n.status==='running'||n.status==='queued'||(n.status==='wait'&&n.label==='已排程'))){cls='wait';txt='人工接管';held=true;}
  return {c,n,cls,txt,held};
}
function taskLine(v){
  const c=v.c,n=v.n,d=c.d;
  if(v.held)return '负责人已接管，自动任务暂停';
  if(n.status==='failed')return n.err;
  if(n.status==='review')return T(d.revT,c)||'等待人工处理';
  if(n.status==='wait')return T(d.waitT,c)||n.label;
  if(n.status==='queued')return `排队中 · ${MACH[c.D.machine].name}`;
  if(n.status==='stop')return n.label==='暂停联系'?'客户拒收，已暂停联系':'负责人标记为不跟进';
  if(n.status==='idle'&&n.gate)return d.idleText;
  return T(d.task,c);
}
function whyLine(v){
  const c=v.c,n=v.n,d=c.d;
  if(v.held)return '该流程已由负责人接管；交还后从原节点继续';
  if(n.status==='failed')return '调用失败，等待重试；重试只重做本节点';
  if(n.status==='review'||n.status==='wait'||n.status==='queued'||n.status==='stop')return T(d.why,c)||'需要人工处理后才会继续';
  if(n.status==='idle'){if(n.gate)return d.idleText;const w=d.deps.filter(x=>!depDone(c.sc,c.f,x)).map(x=>c.sc.lay[x].name);return w.length?'等待上游完成：'+w.join('、'):(d.agg?n.label:'即将开始');}
  return '';
}
const isLive=()=>!!(window.__slApi&&window.__slApi.B&&window.__slApi.B.tok);
function render(){
  const sc=cur(),v=sc.view,f=F(),live=isLive(),clk=S.running?S.clock:(live?(S.anim||0):S.clock);
  world.style.transform=`translate(${v.x}px,${v.y}px) scale(${v.k})`;
  stage.style.backgroundSize=`${24*v.k}px ${24*v.k}px`;stage.style.backgroundPosition=`${v.x}px ${v.y}px`;
  stage.classList.toggle('edit',S.mode==='edit');stage.classList.toggle('paused',!S.running&&!live);
  world.style.setProperty('--pulse',(0.5+0.5*Math.sin(clk*3.2)).toFixed(3));
  const vs={};
  for(const id of sc.order){const l=sc.lay[id],d=sc.defs[id],r=els.n[id];if(!r)continue;
    const pos=l.x+','+l.y;if(r._p!==pos){r._p=pos;r.el.style.left=l.x+'px';r.el.style.top=l.y+'px';}
    setText(r.nm,l.name);if(r.nm._tt!==l.name){r.nm._tt=l.name;r.nm.title=l.name;}
    const sel=S.sel===id,dg=r.el.classList.contains('drag')?' drag':'';
    if(d.kind==='res'){const c='node res'+(sel?' sel':'');if(r._c!==c){r._c=c;r.el.className=c+dg;}continue;}
    const w=vs[id]=vw(sc,f,id),n=w.n,c='node st-'+w.cls+(w.held?' held':'')+(sel?' sel':'');
    if(r._c!==c){r._c=c;r.el.className=c+dg;r.bd.className='badge s-'+w.cls;}
    setText(r.bd,w.txt);setText(r.tk,taskLine(w));if(r.tk._tt!==r.tk._t){r.tk._tt=r.tk._t;r.tk.title=r.tk._t;}
    const pc=Math.round(n.progress*100);setText(r.pc,(n.status==='running'&&!w.held?pc+'%':'')+(n.attempt>1?' 第'+n.attempt+'次':''));
    const bw=(n.status==='idle'||n.status==='queued'?0:pc)+'%';if(r._w!==bw){r._w=bw;r.bar.style.width=bw;}
    /* 其他客户停在此节点的提示点 */
    let o='';if(!d.agg&&sc.flows.length>1){const ot=others(sc,f,id);o=ot.slice(0,4).map(x=>`<i class="s-${x.cls}"></i>`).join('')+(ot.length>4?`<small>+${ot.length-4}</small>`:'');const ott=ot.length?'其他客户在此节点：'+ot.map(x=>`${x.f.label}（${x.txt}）`).join('、'):'';if(r.oth._tt!==ott){r.oth._tt=ott;r.oth.title=ott;}}
    setHTML(r.oth,o);
  }
  const off=-(clk*38%18);
  for(const o of els.e){const a=sc.lay[o.e.a],b=sc.lay[o.e.b],d=edgePath(a,b);
    if(o._d!==d){o._d=d;o.b.setAttribute('d',d);o.f.setAttribute('d',d);}
    let c='res';
    if(!o.e.res){const A1=sc.defs[o.e.a].agg||f.nodes[o.e.a].status==='done',B1=vs[o.e.b],bs=B1.n.status;
      c=bs==='failed'?'fail':(A1&&(bs==='running'||bs==='queued')&&!B1.held)?'act':(A1&&bs!=='idle')?'done':'idle';}
    if(o._c!==c){o._c=c;o.b.setAttribute('class','e-base '+c);o.f.setAttribute('class','e-flow '+c);if(c==='res')o.b.removeAttribute('marker-end');else o.b.setAttribute('marker-end',`url(#m-${c})`);}
    if(c==='act')o.f.setAttribute('stroke-dashoffset',off.toFixed(1));
    fxEdge(o,c);
  }
  renderTop(sc,f);renderPop(sc,f,vs);renderLog(sc);renderDock();
  fxNodes(sc,f,vs);fxUI();
}
function others(sc,f,id){const r=[];for(const x of sc.flows){if(x===f)continue;const w=vw(sc,x,id);if(['running','queued','wait','review','failed'].includes(w.n.status))r.push({f:x,cls:w.cls,txt:w.txt});}return r;}
function stageOf(sc,f){for(const id of sc.order){const d=sc.defs[id];if(d.kind==='res'||d.agg)continue;const w=vw(sc,f,id);if(w.n.status!=='done')return w.n.status==='idle'&&id==='cmd'?'等待指令':`${sc.lay[id].name} · ${w.txt}`;}return '流程已完成';}
function todo(){const r=[];for(const k in S.scenes){const sc=S.scenes[k];for(const f of sc.flows)for(const id of sc.order){const n=f.nodes[id];if(n&&(n.status==='review'||n.status==='failed'))r.push({sc,f,id,n});}}return r;}
function renderTop(sc,f){
  document.querySelectorAll('#scenes button').forEach(b=>b.classList.toggle('on',b.dataset.v===S.scene));
  document.querySelectorAll('#modes button').forEach(b=>b.classList.toggle('on',b.dataset.v===S.mode));
  if($('#bPlay'))setText($('#bPlay'),!S.started?'开始演示':S.running?'暂停':'继续');
  if($('#bSpeed'))setText($('#bSpeed'),S.speed+'×');
  if($('#clk'))setHTML($('#clk'),`${!S.started?'未开始':S.running?'运行中':'已暂停'} · <b>${mmss(S.clock)}</b>`);
  $('#editTip').hidden=S.mode!=='edit';
  $('#tLog').classList.toggle('on',S.logOpen);
  setText($('#cbLabel'),sc.def.flowLabel);
  const fs=$('#fsel'),h=sc.flows.map((x,i)=>`<option value="${i}">${esc(x.label)}${x.data.c?' · '+esc(x.data.c.country):''}</option>`).join('');
  if(fs._h!==h){fs._h=h;fs.innerHTML=h;}if(+fs.value!==sc.fi)fs.value=sc.fi;fs.disabled=sc.flows.length<2;
  setText($('#cbStage'),(f.takeover?'人工接管中 · ':'')+stageOf(sc,f));
  const bt=$('#bTake');setText(bt,f.takeover?'交还自动流程':'人工接管');bt.classList.toggle('pri',f.takeover);
  const td=todo(),bi=$('#bInbox');setText(bi,'待我处理 '+td.length);bi.classList.toggle('has',td.length>0);
  const ib=$('#inbox');ib.hidden=!S.inboxOpen;
  if(S.inboxOpen)setHTML(ib,'<h4>待我处理</h4>'+(td.length?td.map(t=>`<button class="it" data-act="goto" data-v="${t.sc.id}|${t.f.id}|${t.id}"><span class="s-${ST[t.n.status][0]}">●</span> ${esc(t.f.label)} · ${esc(t.sc.lay[t.id].name)}<small>${esc(taskLine(vw(t.sc,t.f,t.id)))}</small></button>`).join(''):'<div class="note">当前没有需要人工处理的事项，流程正在自动推进。</div>')+'<div class="note">只列出需要确认、审批、补充或重试的事项；其余步骤自动继续。</div>');
}
const evHTML=l=>l.map(e=>`<li><time>${mmss(e.t)}</time><span class="d s-${({run:'run',done:'done',rev:'rev',fail:'fail'})[e.type]||'idle'}"></span><span>${e.name?`<b>${esc(e.name)}</b>`:''}${esc(e.text)}</span></li>`).join('');
function renderPop(sc,f,vs){
  const id=S.sel,d=id&&sc.defs[id];
  if(!d){pop.hidden=true;return;}
  pop.hidden=false;const l=sc.lay[id],H=$('#pHead'),P=$('#pProg'),Bd=$('#pBody'),X=$('#pX'),AC=$('#pAct'),E=$('#pEv'),ED=$('#pEdit');
  const closeBtn='<button class="ghost" data-act="close" aria-label="关闭详情">✕</button>';
  if(d.kind==='res'){
    setHTML(H,`<h3><span class="t">${esc(l.name)}</span>${closeBtn}</h3><div class="meta">关联资源 · 不参与任务执行</div>`);
    setHTML(P,'');setHTML(Bd,`<div class="kv"><div>${esc(d.desc)}</div></div>`);setHTML(X,'');
    setHTML(AC,`<div class="acts"><button data-act="rsv" data-v="${esc(l.name)} 的真实连接">连接真实系统（规划中）</button></div>`);setHTML(E,'');
  }else{
    const w=vs[id],n=w.n,c=w.c,pc=Math.round(n.progress*100),why=whyLine(w);
    setHTML(H,`<h3><span class="rbw st-${w.cls}${w.held?' held':''}">${robotSVG(sc.id,id)}</span><span class="t">${esc(l.name)}</span><span class="badge s-${w.cls}">${esc(w.txt)}</span>${closeBtn}</h3><div class="meta">机器人：${robotMood(w)} · ${TYPE[d.type][1]}${d.agg?'':' · '+esc(f.label)}${n.attempt>1?' · 第 '+n.attempt+' 次执行':''}</div>`);
    setHTML(P,n.status==='running'&&!w.held?`<div class="pg"><i style="width:${pc}%"></i></div><div class="pgt">进度 ${pc}%${n.pending?' · 等待模型返回':''}${(S.running||isLive())?'':'（演示已暂停）'}</div>`:n.status==='queued'?`<div class="pgt">排队中，预计 ${Math.ceil(n.timer)} 秒后开始（模拟）</div>`:'');
    setHTML(Bd,`<div class="kv"><label>当前任务</label><div>${esc(taskLine(w))}</div></div>
      <div class="kv"><label>输入</label><div>${esc(T(d.inp,c))}</div></div>
      <div class="kv"><label>处理内容</label><div>${esc(d.proc||'')}</div></div>
      ${aiLine(c)?`<div class="kv"><label>模型</label><div>${esc(aiLine(c))}</div></div>`:''}
      <div class="kv"><label>输出</label><div>${n.status==='done'||d.agg?esc(T(d.out,c)):'<span class="dim">尚未产生</span>'}</div></div>
      ${why?`<div class="kv"><label>等待原因</label><div>${esc(why)}</div></div>`:''}`);
    let x=d.extra?d.extra(c):'';
    if(d.preview){const ready=n.status==='done'||n.status==='review';x+='<span class="sec">示例预览</span>'+(ready?'<div class="thumbs">'+d.preview.map(k=>`<button class="thumb" data-act="preview" data-v="${k}">${ART[k].svg()}<span>${ART[k].tag}</span></button>`).join('')+'</div>':'<div class="note">节点完成后可预览。</div>');}
    if(!d.agg&&sc.flows.length>1){const ot=others(sc,f,id);if(ot.length)x+='<span class="sec">其他客户也在此节点</span><div class="acts" style="margin-top:3px">'+ot.map(o=>`<button class="sm" data-act="goto" data-v="${sc.id}|${o.f.id}|${id}"><span class="s-${o.cls}">●</span> ${esc(o.f.label)} · ${esc(o.txt)}</button>`).join('')+'</div>';}
    setHTML(X,x);
    const acts=(d.acts?d.acts(c):[]).slice();if(n.status==='failed'){acts.unshift(B('重试','retry',id,1));if(n.aiErr)acts.push(B('改用演示输出','useDemo',id),B('模型设置','work','cfg'));}
    else if(d.ai&&T(d.ai,c))acts.push(B('模型设置','work','cfg'));
    setHTML(AC,acts.length?'<span class="sec" style="margin-top:8px">可执行操作</span><div class="acts" style="margin-top:3px">'+acts.map(a=>btn(esc(a.t),a.a,a.v,a.p)).join('')+'</div>':'');
    const lg=S.log.filter(e=>e.sc===sc.id&&e.id===id&&(d.agg||e.f===f.id)).slice(-4).reverse();
    setHTML(E,`<span class="sec" style="margin-top:8px">最近事件</span><ul class="evs">${lg.length?evHTML(lg):'<li><span class="dim">暂无事件</span></li>'}</ul>`);
  }
  const ek=S.mode==='edit'?sc.id+id:'';
  if(pop._edit!==ek){pop._edit=ek;
    ED.innerHTML=!ek?'':`<div class="fm"><span class="sec">编辑节点（示例参数）</span>
      <label>节点名称<input data-ed="name" value="${esc(trv(l.name))}"></label>
      ${d.kind!=='res'&&!d.durOf?`<label>处理时长（秒）<input data-ed="dur" type="number" min="1" max="60" value="${l.dur}"></label>`:''}
      ${l.params.map((p,i)=>`<label>${esc(p.label)}<input data-ed="p${i}" value="${esc(trv(p.v))}"></label>`).join('')}
      <div class="note">修改立即作用于本次演示；增删节点与连线是规划中的功能。</div></div>`;}
  /* 浮层贴在节点旁边，并保持在画布内 */
  const v=sc.view,W=stage.clientWidth,Hh=stage.clientHeight,pw=pop.offsetWidth,ph=pop.offsetHeight;
  const nl=v.x+l.x*v.k,nr=nl+l.w*v.k,nt=v.y+l.y*v.k;
  let left=nr+12;if(left+pw>W-8)left=nl-12-pw;if(left<8)left=Math.max(8,Math.min(W-pw-8,nr+12));
  const top=Math.max(8,Math.min(Hh-ph-8,nt));
  pop.style.left=Math.round(left)+'px';pop.style.top=Math.round(top)+'px';
}
function renderLog(sc){
  const p=$('#logPanel');p.hidden=!S.logOpen;if(!S.logOpen)return;
  const lg=S.log.filter(e=>e.sc===sc.id);
  setText($('#logCnt'),lg.length+' 条 · '+sc.def.title);
  setHTML($('#logList'),'<ul class="evs">'+(lg.length?evHTML(lg.slice(-80).reverse().map(e=>({...e,name:`${sc.flows.length>1||!e.f?e.fl+' · ':''}${sc.lay[e.id].name}`}))):'<li><span class="dim">暂无事件</span></li>')+'</ul>');
}
/* 场景二：指令框 */
function syncDock(){
  const D=S.scenes.quote.flows[0].data;
  if(D.p)for(const k of Object.keys(D.p)){const el=$('#p-'+k);if(el)el.value=D.p[k]===''?'':D.p[k];}
}
const chip=w=>`<span class="badge s-${w.cls}">${esc(w.txt)}</span>`;
function renderDock(){
  const sc=S.scenes.quote,f=sc.flows[0],D=f.data,inQ=S.scene==='quote',open=inQ&&S.dockOpen;
  $('#dkBody').hidden=!open;$('#bDock').hidden=!inQ;setText($('#bDock'),S.dockOpen?'收起':'展开');
  setText($('#dkSub'),inQ?'前端规则解析 · 不调用 AI · 价格来自示例价格表':'发送后会切换到「② 一句话报价」');
  $('#hint').hidden=inQ&&S.dockOpen&&D.submitted;
  $('#dkCard').hidden=$('#dkRes').hidden=!D.submitted;
  if(!open||!D.submitted)return;
  const g=id=>vw(sc,f,id),p=D.p,m=missing(p),cmd=g('cmd'),ok=cmd.n.status==='done',lock=!!D.oid||f.nodes.conf.status==='done';
  for(const [k,l] of KEYS)$(`#dkParams label[data-k=${k}]`).classList.toggle('miss',m.includes(l));
  setText($('#dkState'),lock?'客户已确认，参数已锁定':ok?'已确认 · 修改任一字段会重新校验、重新计算':cmd.n.status==='running'?'解析中…':m.length?'缺少：'+m.join('、'):'请核对后确认；字段可直接修改');
  const bo=$('#bCmdOk');bo.hidden=ok;bo.disabled=cmd.n.status!=='review'||m.length>0;
  const cf=g('cfg'),co=g('cost'),qu=g('quo'),ap=g('appr'),cn=g('conf'),od=g('ord'),q=calc(D);
  const wait=ok?'':'<div class="note">确认解析结果后开始。</div>';
  $('#rb1').className='rb'+(cf.n.status==='done'||cf.n.status==='review'?'':' pend');
  setHTML($('#rb1'),`<h4>配置校验${chip(cf)}</h4>`+(wait||(cf.n.status==='idle'||cf.n.status==='running'?'<div class="note">按规则逐条检查中…</div>':`<div class="val">${cfgCheck(p).map(r=>`<div class="${r.ok?'':'bad'}">${r.ok?'<span class="ok">✓</span>':'✗'} ${esc(r.t)}</div>`).join('')}</div>`+(cf.n.status==='review'?'<div class="note">请在上方修改配置，修改后自动重新校验。</div>':''))));
  const it=costItems(D),ms=it.filter(i=>i.cost==null);
  setHTML($('#rb2'),`<h4>成本查询（USD / 套）${chip(co)}</h4>`+(wait||(co.n.status==='idle'?'<div class="note">等待开始…</div>':`<table class="t">${it.map(i=>`<tr><td class="c">${i.code}</td><td>${esc(i.name)}</td><td class="n">${co.n.status==='running'?'查询中':i.cost==null?'<span class="bad">缺失</span>':i.cost.toFixed(2)}</td></tr>`).join('')}${q&&co.n.status==='done'?`<tr><td></td><td>× 数量阶梯 ${q.tier.toFixed(2)} = 单套成本</td><td class="n"><b>${q.cost.toFixed(2)}</b></td></tr>`:''}</table>`+
    (co.n.status==='review'?ms.map(i=>`<div class="row" style="align-items:center;margin-top:4px"><span>补录 ${i.code}</span><input class="s mc" data-code="${i.code}" type="number" min="0.01" step="0.01" placeholder="USD"></div>`).join('')+'<div class="acts"><button class="pri sm" data-act="costFill">补录并继续</button></div><small>缺失成本不按 0 计算</small>':co.n.status==='failed'?`<div class="bad">${esc(co.n.err)}</div><div class="acts"><button class="pri sm" data-act="retry" data-v="cost">重试</button></div>`:'<small>来源：示例价格表（假设数据）</small>'))));
  $('#rb3').className='rb'+(qu.n.status==='done'||qu.n.status==='review'?'':' pend');
  setHTML($('#rb3'),`<h4>报价草稿 v${D.ver}${chip(qu)}</h4>`+(wait||(!q||!(qu.n.status==='done'||qu.n.status==='review')?'<div class="note">配置校验与成本查询都完成后生成。</div>':`<div class="val"><div class="big">${money(q.unit,q.cur)}<small> / 套</small></div><div class="row"><span>合计</span><span>${money(q.total,q.cur)}</span></div><div class="row"><span>交期</span><span>${q.lead} 天</span></div>
    <div class="row" style="align-items:center"><span>目标利润率 %</span>${qu.n.status==='review'?`<input class="s" id="mg" type="number" min="5" max="60" value="${Math.round(D.margin*100)}" data-m="1">`:`<span>${Math.round(q.margin*100)}%</span>`}</div></div>
    ${D.returned?`<div class="bad">退回原因：${esc(D.rej)}</div>`:''}<div class="acts">${qu.n.status==='review'?`<button class="pri sm" data-act="quoSubmit">${D.returned?'重新提交审批':'提交审批'}</button>`:''}<button class="sm" data-act="work" data-v="quote">预览报价单</button></div>`)));
  let r4;
  if(od.n.status==='done')r4=`<div class="ok">模拟订单 ${D.oid}</div><div>${esc(p.customer)} → ${D.qid} v${D.ver} → ${D.oid}</div><small>未写入任何真实系统</small>`;
  else if(od.n.status==='failed')r4=`<div class="bad">${esc(od.n.err)}</div><div class="acts"><button class="pri sm" data-act="retry" data-v="ord">重试建单</button></div>`;
  else if(od.n.status==='running')r4='<div>客户已确认，正在创建模拟订单…</div>';
  else if(cn.n.status==='wait')r4='<div>报价已审批并模拟发送，<b>尚未成交</b>。</div><div class="acts"><button class="pri sm" data-act="custOk">模拟客户确认</button><button class="sm" data-act="custNego">模拟议价</button></div>';
  else if(cn.n.status==='failed')r4=`<div class="bad">${esc(cn.n.err)}</div><div class="acts"><button class="pri sm" data-act="retry" data-v="conf">重试发送</button></div>`;
  else if(cn.n.status==='running')r4='<div>审批已通过，正在模拟发送报价…</div>';
  else if(ap.n.status==='review')r4=`<div>报价 v${D.ver} 等待人工审批</div><input id="rj" placeholder="退回原因（可选）" style="margin-top:4px"><div class="acts"><button class="pri sm" data-act="apprOk">通过审批</button><button class="sm" data-act="apprBack">退回修改</button></div>`;
  else r4=`<div class="mut">${qu.n.status==='review'?(D.returned?'已退回，等待修改后重新提交':'草稿提交后进入审批'):'报价草稿生成后进入审批'}</div>`;
  const last=od.n.status!=='idle'?od:cn.n.status!=='idle'?cn:ap;
  setHTML($('#rb4'),`<h4>审批 → 客户确认 → 订单${chip(last)}</h4>`+(wait||r4));
}

/* ================= 示例素材（内嵌 SVG，全部为演示素材） ================= */
const lampG=`<rect x="40" y="26" width="240" height="10" rx="2" fill="#2a2d36"/><rect x="132" y="36" width="56" height="24" rx="3" fill="#1b1d24"/><rect x="156" y="60" width="8" height="34" fill="#22252d"/>
<g transform="rotate(24 160 120)"><rect x="112" y="94" width="96" height="52" rx="8" fill="url(#lg1)"/><rect x="112" y="100" width="6" height="40" rx="2" fill="#0f1014"/><ellipse cx="208" cy="120" rx="7" ry="24" fill="#ffe9b0"/></g>
<polygon points="200,128 214,150 300,214 150,214" fill="url(#lg2)"/>`;
const ART={
 lamp:{tag:'产品图 · 演示素材',cap:'TL-20 导轨射灯产品图。演示素材：手绘示意，不是真实渲染结果。',svg:()=>`<svg viewBox="0 0 320 220" xmlns="${NS}"><defs><linearGradient id="lg0" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3a3d47"/><stop offset="1" stop-color="#6a6e7a"/></linearGradient><linearGradient id="lg1" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3b3e48"/><stop offset=".5" stop-color="#15161b"/><stop offset="1" stop-color="#26282f"/></linearGradient><linearGradient id="lg2" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffe9b0" stop-opacity=".55"/><stop offset="1" stop-color="#ffe9b0" stop-opacity="0"/></linearGradient></defs><rect width="320" height="220" fill="url(#lg0)"/>${lampG}<text x="10" y="210" font-size="11" fill="#fff" opacity=".8" font-family="sans-serif">演示素材 · 非真实渲染</text></svg>`},
 dims:{tag:'尺寸图 · 演示尺寸',cap:'TL-20 侧视尺寸图。演示尺寸：数值为示意，来源是 CAD 几何投影分支，不是从渲染图推测。',svg:()=>`<svg viewBox="0 0 320 220" xmlns="${NS}" font-family="sans-serif"><rect width="320" height="220" fill="#f3f4f7"/><g fill="none" stroke="#20242e" stroke-width="1.4"><rect x="60" y="30" width="150" height="9"/><rect x="112" y="39" width="46" height="22"/><rect x="131" y="61" width="8" height="30"/><rect x="85" y="91" width="100" height="52" rx="4"/><path d="M185 96v42" stroke-dasharray="3 3"/></g>
<g stroke="#3b56c4" stroke-width="1" fill="none"><path d="M85 160h100M85 154v12M185 154v12"/><path d="M230 30v113M224 30h12M224 143h12"/><path d="M200 91v52M196 91h8M196 143h8"/><path d="M60 18h150M60 12v12M210 12v12"/></g>
<g fill="#3b56c4" font-size="11" text-anchor="middle"><text x="135" y="175">145</text><text x="248" y="90">182</text><text x="216" y="120" font-size="10">Ø60</text><text x="135" y="13">220</text></g>
<g font-size="10" fill="#444b5c"><text x="10" y="198">TL-20 侧视图 · 单位 mm · 演示尺寸</text><text x="10" y="212">来源：CAD 几何投影分支（非图片推测）</text></g><rect x="252" y="184" width="60" height="28" fill="none" stroke="#20242e"/><text x="282" y="202" font-size="10" text-anchor="middle" fill="#20242e">比例 1:2</text></svg>`},
 sheet:{tag:'Data Sheet · 演示素材',cap:'TL-20 Data Sheet 草稿。演示素材：图片、尺寸与参数均为示例值。',svg:()=>`<svg viewBox="0 0 320 400" xmlns="${NS}" font-family="sans-serif"><defs><linearGradient id="lg1" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3b3e48"/><stop offset=".5" stop-color="#15161b"/><stop offset="1" stop-color="#26282f"/></linearGradient><linearGradient id="lg2" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffd27a" stop-opacity=".6"/><stop offset="1" stop-color="#ffd27a" stop-opacity="0"/></linearGradient></defs><rect width="320" height="400" fill="#fff"/><rect width="320" height="40" fill="#1d2030"/><text x="14" y="25" fill="#fff" font-size="13" font-weight="600">Soulighting · TL-20 导轨射灯</text><text x="306" y="25" fill="#aab2ff" font-size="10" text-anchor="end">DATA SHEET</text>
<rect x="14" y="52" width="140" height="100" fill="#e9ebf0"/><g transform="translate(14 52) scale(.4375 .4545)">${lampG}</g>
<rect x="166" y="52" width="140" height="100" fill="#f3f4f7" stroke="#d5d8e0"/><g fill="none" stroke="#20242e" transform="translate(176 56) scale(.42)"><rect x="60" y="30" width="150" height="9"/><rect x="112" y="39" width="46" height="22"/><rect x="131" y="61" width="8" height="30"/><rect x="85" y="91" width="100" height="52" rx="4"/><path d="M85 160h100M230 30v113" stroke="#3b56c4"/></g><text x="236" y="146" font-size="8" fill="#555" text-anchor="middle">演示尺寸</text>
<g font-size="11" fill="#20242e">${[['功率','20 W'],['光通量','2,000 lm（示例）'],['色温','3000K / 4000K'],['显色指数','Ra > 90'],['芯片','CREE'],['电源','Tridonic'],['光束角','24° / 36°'],['尺寸','Ø60 × 145 mm（演示）']].map((r,i)=>`<rect x="14" y="${168+i*24}" width="292" height="24" fill="${i%2?'#fff':'#f5f6f9'}"/><text x="22" y="${184+i*24}" fill="#59607a">${r[0]}</text><text x="120" y="${184+i*24}">${r[1]}</text>`).join('')}</g>
<text x="160" y="384" font-size="10" fill="#b0364a" text-anchor="middle">演示素材 · 参数均为示例值</text></svg>`}
};
