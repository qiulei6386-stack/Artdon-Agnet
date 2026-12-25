/* Soulighting AI Workflow Center · js/canvas.js — 画布渲染视图与内嵌 SVG 示例素材（ART） */
'use strict';
/* ================= 视图：画布 ================= */
const stage=$('#stage'),world=$('#world'),nodesEl=$('#nodes'),edgeG=$('#edgeG'),pop=$('#pop'),dock=$('#dock');
const NS='http://www.w3.org/2000/svg';
const USE_ZOOM=typeof CSS!=='undefined'&&CSS.supports&&CSS.supports('zoom','1.5');
let els={n:{},e:[]};
function build(){
  const sc=cur();nodesEl.innerHTML='';edgeG.innerHTML='';els={n:{},e:[]};
  for(const e of sc.edges){const g=document.createElementNS(NS,'path'),b=document.createElementNS(NS,'path'),f=document.createElementNS(NS,'path');g.setAttribute('class','e-glow');b.setAttribute('class','e-base');f.setAttribute('class','e-flow');edgeG.append(g,b,f);els.e.push({e,g,b,f});}
  for(const id of sc.order){const d=sc.defs[id],l=sc.lay[id],el=document.createElement('div');el.dataset.id=id;
    if(d.kind==='res'){el.className='node res';el.innerHTML='<span class="nm" style="font-size:13px;font-weight:500"></span>';els.n[id]={el,nm:el.firstChild};}
    else{el.className='node';el.innerHTML=`<div class="nh"><span class="ic"></span><span class="no">${stepNo(sc,id)}</span><span class="nm"></span><span class="ty t-${d.type}" title="${TYPE[d.type][1]}">${TYPE[d.type][0]}</span></div><div class="tk"></div><div class="nf"><span class="badge"></span><span class="oth"></span><span class="pc"></span><button class="n-go" data-act="agentWorkOpen" data-v="${id}" title="手动派活 · 查看智能推荐">▶ 派活</button></div><div class="bar"><i></i></div><span class="n-rz" title="拖拽右下角调大/调小（双击恢复 100%）"></span><span class="n-lk" aria-hidden="true"><i></i><i></i><i></i><b>SYNC</b></span>`;
      els.n[id]={el,nm:el.querySelector('.nm'),ty:el.querySelector('.ty'),bd:el.querySelector('.badge'),tk:el.querySelector('.tk'),oth:el.querySelector('.oth'),pc:el.querySelector('.pc'),go:el.querySelector('.n-go'),bar:el.querySelector('.bar i')};
      el.querySelector('.ic').innerHTML=robotSVG(sc.id,id,'c');el.style.height=d.h+'px';}
    el.style.width=d.w+'px';nodesEl.append(el);}
  pop._edit=null;
  if(!sc.fitted){sc.fitted=true;fit();}
  fxEnter(sc);
}
/* 排布面板打开时左侧给它让出位置 */
function pads(){return {l:64+(window.LY&&LY.open?404:0),r:24,t:64,b:(dock.hidden?0:dock.offsetHeight)+38};}
function fit(){
  const sc=cur(),W=stage.clientWidth,H=stage.clientHeight;if(!W||!H)return;
  let x0=1e9,y0=1e9,x1=-1e9,y1=-1e9;for(const id of sc.order){const n=sc.lay[id];x0=Math.min(x0,n.x);y0=Math.min(y0,n.y);x1=Math.max(x1,n.x+n.w);y1=Math.max(y1,n.y+n.h);}
  const p=pads(),aw=Math.max(120,W-p.l-p.r),ah=Math.max(120,H-p.t-p.b);
  const k=Math.max(.25,Math.min(1.15,aw/(x1-x0),ah/(y1-y0)));
  sc.view={k,x:p.l+(aw-(x1-x0)*k)/2-x0*k,y:p.t+(ah-(y1-y0)*k)/2-y0*k};sc.touched=false;
  /* 画布太窄、整张图会小到看不清时：改为以选中的节点为中心，保持可读的大小（仍可拖动、缩放查看其他部分） */
  const n=S.sel&&sc.lay[S.sel];if(n&&k<.5){const kk=Math.min(.72,Math.max(.5,aw/760));sc.view={k:kk,x:p.l+aw/2-(n.x+n.w/2)*kk,y:p.t+ah/2-(n.y+n.h/2)*kk};}
}
let glideT;function refit(){world.classList.add('glide');clearTimeout(glideT);glideT=setTimeout(()=>world.classList.remove('glide'),380);fit();}
function zoomAt(px,py,f){const v=cur().view,k=Math.max(.25,Math.min(2.2,v.k*f)),wx=(px-v.x)/v.k,wy=(py-v.y)/v.k;v.k=k;v.x=px-wx*k;v.y=py-wy*k;cur().touched=true;}
function zoomBy(f){zoomAt(stage.clientWidth/2,stage.clientHeight/2,f);}
function port(n,s){const cx=n.x+n.w/2,cy=n.y+n.h/2;return s==='r'?[n.x+n.w,cy,1,0]:s==='l'?[n.x,cy,-1,0]:s==='b'?[cx,n.y+n.h,0,1]:[cx,n.y,0,-1];}
function edgePath(a,b){
  const dx=(b.x+b.w/2)-(a.x+a.w/2),dy=(b.y+b.h/2)-(a.y+a.h/2);let sa,sb;
  if(b.x+b.w<a.x&&b.y>a.y+a.h+20){ /* 换行：从上一行末尾走到下一行开头，沿两行之间的通道折返，不穿过节点 */
    const ax=a.x+a.w/2,ay=a.y+a.h,bx=b.x+b.w/2,my=Math.min(ay+42,(ay+b.y)/2),r=Math.min(18,(b.y-my)/2,my-ay);
    return `M${ax},${ay} L${ax},${my-r} Q${ax},${my} ${ax-r},${my} L${bx+r},${my} Q${bx},${my} ${bx},${my+r} L${bx},${b.y}`;}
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
const live_tick=()=>{const a=window.__slApi;if(a&&a.tickLive)a.tickLive();};
function render(){
  live_tick();
  {const sc=cur(),k=S.sel+'|'+stage.clientWidth+'|'+stage.clientHeight;if(sc._fk!==k){const first=!sc._fk;sc._fk=k;if(!sc.touched&&!first)refit();stage.classList.toggle('narrow',stage.clientWidth<820);}}
  const sc=cur(),v=sc.view,f=F(),live=isLive(),clk=S.running?S.clock:(live?(S.anim||0):S.clock);
  const vk=Math.round(v.x)+','+Math.round(v.y)+','+v.k.toFixed(4);
  if(world._vk!==vk){
    world._vk=vk;
    if(USE_ZOOM){
      world.style.transform=`translate(${Math.round(v.x)}px,${Math.round(v.y)}px)`;
      nodesEl.style.zoom=v.k;
      edgeG.setAttribute('transform',`scale(${v.k})`);
    }else{
      world.style.transform=`translate(${v.x}px,${v.y}px) scale(${v.k})`;
    }
    stage.style.backgroundSize=`${28*v.k}px ${28*v.k}px,${112*v.k}px ${112*v.k}px,${112*v.k}px ${112*v.k}px`;
    stage.style.backgroundPosition=`${Math.round(v.x)}px ${Math.round(v.y)}px`;
  }
  stage.classList.toggle('edit',S.mode==='edit');stage.classList.toggle('paused',!S.running&&!live);
  const pl=(0.5+0.5*Math.sin(clk*3.2)).toFixed(2);if(world._pl!==pl){world._pl=pl;world.style.setProperty('--pulse',pl);}
  const vs={},activeRun={};
  for(const id of sc.order){const l=sc.lay[id],d=sc.defs[id],r=els.n[id];if(!r)continue;
    const s=d.kind==='res'?1:(l.s||1),pos=l.x+','+l.y+','+s;
    if(r._p!==pos){r._p=pos;
      if(USE_ZOOM){
        if(d.kind!=='res'){r.el.style.zoom=s;r.el.style.left=(l.x/s)+'px';r.el.style.top=(l.y/s)+'px';}
        else{r.el.style.left=l.x+'px';r.el.style.top=l.y+'px';}
      }else{
        r.el.style.left=l.x+'px';r.el.style.top=l.y+'px';
        if(d.kind!=='res'){r.el.style.transformOrigin='0 0';r.el.style.transform=s===1?'':'scale('+s+')';}
      }
    }
    setText(r.nm,l.name);if(r.nm._tt!==l.name){r.nm._tt=l.name;r.nm.title=l.name;}
    const sel=S.sel===id,dg=r.el.classList.contains('drag')?' drag':'';
    if(d.kind==='res'){const c='node res'+(sel?' sel':'');if(r._c!==c){r._c=c;r.el.className=c+dg;}continue;}
    const w=vs[id]=vw(sc,f,id);
    const ot=(!d.agg&&sc.flows.length>1)?others(sc,f,id):[];
    const bgRun=(!d.agg&&w.cls!=='run')?ot.filter(x=>x.cls==='run'):[];
    const dCls=bgRun.length?'run':w.cls,dHeld=bgRun.length?false:w.held;
    const dTxt=bgRun.length?(bgRun.length>1?`运行中 (${bgRun.length} 家)`:bgRun[0].txt):w.txt;
    const dTk=bgRun.length?`正在为 ${bgRun[0].f.label}${bgRun.length>1?` 等 ${bgRun.length} 家`:''} 执行${l.name}`:taskLine(w);
    const dN=(bgRun.length&&bgRun[0].n)||w.n;
    if(dCls==='run')activeRun[id]=true;
    const c='node st-'+dCls+(dHeld?' held':'')+(sel?' sel':'');
    if(r._c!==c){r._c=c;r.el.className=c+dg;r.bd.className='badge s-'+dCls;}
    const mi=window.AGENT_RECS?window.AGENT_RECS.modelInfo(id,d):null;
    if(mi){setText(r.ty,mi.label);if(r.ty._tt!==mi.full){r.ty._tt=mi.full;r.ty.title=mi.full;}const tc='ty m-'+mi.cls;if(r.ty._cl!==tc){r.ty._cl=tc;r.ty.className=tc;}}
    setText(r.bd,dTxt);setText(r.tk,dTk);if(r.tk._tt!==r.tk._t){r.tk._tt=r.tk._t;r.tk.title=r.tk._t;}
    const pc=Math.round(((dN&&dN.progress)||0)*100);setText(r.pc,(dN.status==='running'&&!dHeld?pc+'%':'')+(dN.attempt>1?' 第'+dN.attempt+'次':''));
    r.go.hidden=(dCls==='run');
    const bw=(dN.status==='idle'||dN.status==='queued'?0:pc)+'%';if(r._w!==bw){r._w=bw;r.bar.style.width=bw;}
    /* 其他客户停在此节点的提示点 */
    let o='';if(ot.length){o=ot.slice(0,4).map(x=>`<i class="s-${x.cls}"></i>`).join('')+(ot.length>4?`<small>+${ot.length-4}</small>`:'');const ott='其他客户在此节点：'+ot.map(x=>`${x.f.label}（${x.txt}）`).join('、');if(r.oth._tt!==ott){r.oth._tt=ott;r.oth.title=ott;}}
    setHTML(r.oth,o);
  }
  /* 能量流速：运行中最快、待审核脉冲、已完成缓慢回流；虚线周期均整除 72，偏移按 72 取模不会跳帧 */
  const off={act:-(clk*64%72),pend:-(clk*22%72),done:-(clk*14%72)};
  const lk={}; /* 联动同步：正在交接的一对（上游已完成 → 下游在干活）两端都标记 */
  for(const o of els.e){const a=sc.lay[o.e.a],b=sc.lay[o.e.b],d=edgePath(a,b);
    if(o._d!==d){o._d=d;o.g.setAttribute('d',d);o.b.setAttribute('d',d);o.f.setAttribute('d',d);}
    let c='res';
    if(!o.e.res){const A1=sc.defs[o.e.a].agg||f.nodes[o.e.a].status==='done',B1=vs[o.e.b],bs=B1.n.status;
      c=activeRun[o.e.b]?'act':bs==='failed'?'fail':(A1&&(bs==='running'||bs==='queued')&&!B1.held)?'act':(A1&&(bs==='review'||bs==='wait')&&!B1.held)?'pend':(A1&&bs!=='idle')?'done':'idle';}
    if(o._c!==c){o._c=c;o.g.setAttribute('class','e-glow '+c);o.b.setAttribute('class','e-base '+c);o.f.setAttribute('class','e-flow '+c);if(c==='res')o.b.removeAttribute('marker-end');else o.b.setAttribute('marker-end',`url(#m-${c})`);}
    if(off[c]!=null)o.f.setAttribute('stroke-dashoffset',off[c].toFixed(1));
    if(c==='act'){lk[o.e.a]=lk[o.e.b]=1;}
    fxEdge(o,c);
  }
  for(const id in vs){const el=els.n[id].el,on=!!lk[id];if(el.classList.contains('lk')!==on)el.classList.toggle('lk',on);}
  renderTop(sc,f);renderSide(sc,f);renderPop(sc,f,vs);renderLog(sc);renderDock();
  fxNodes(sc,f,vs);fxUI();
}
function others(sc,f,id){const r=[];for(const x of sc.flows){if(x===f)continue;const w=vw(sc,x,id);if(['running','queued','wait','review','failed'].includes(w.n.status))r.push({f:x,cls:w.cls,txt:w.txt,n:w.n});}return r;}
function stageOf(sc,f){for(const id of sc.order){const d=sc.defs[id];if(d.kind==='res'||d.agg)continue;const w=vw(sc,f,id);if(w.n.status!=='done')return w.n.status==='idle'&&id==='cmd'?'等待指令':`${sc.lay[id].name} · ${w.txt}`;}return '流程已完成';}
function todo(){const r=[];for(const k in S.scenes){const sc=S.scenes[k];for(const f of sc.flows)for(const id of sc.order){const n=f.nodes[id];if(n&&(n.status==='review'||n.status==='failed'))r.push({sc,f,id,n});}}return r;}
function renderTop(sc,f){
  document.querySelectorAll('#scenes button').forEach(b=>b.classList.toggle('on',b.dataset.v===S.scene));
  $('#editTip').hidden=S.mode!=='edit';$('#tEdit').classList.toggle('on',S.mode==='edit');
  $('#tLog').classList.toggle('on',S.logOpen);
  setText($('#cbLabel'),sc.def.flowLabel);setText($('#cbName'),f.label);
  setText($('#cbStage'),(f.takeover?'人工接管中 · ':'')+stageOf(sc,f));
  const bt=$('#bTake');setText(bt,f.takeover?'交还自动流程':'人工接管');bt.classList.toggle('pri',f.takeover);
  const td=todo(),bi=$('#bInbox');setText(bi,'待我处理 '+td.length);bi.classList.toggle('has',td.length>0);
  const ib=$('#inbox');ib.hidden=!S.inboxOpen;
  if(S.inboxOpen)setHTML(ib,'<h4>待我处理</h4>'+(td.length?td.map(t=>`<button class="it" data-act="goto" data-v="${t.sc.id}|${t.f.id}|${t.id}"><span class="s-${ST[t.n.status][0]}">●</span> ${esc(t.f.label)} · ${esc(t.sc.lay[t.id].name)}<small>${esc(taskLine(vw(t.sc,t.f,t.id)))}</small></button>`).join(''):'<div class="note">当前没有需要你处理的事项。</div>')+'<div class="note">只列出需要确认、审批、补充或重试的事项。</div>');
}
const evHTML=l=>l.map(e=>`<li><time>${mmss(e.t)}</time><span class="d s-${({run:'run',done:'done',rev:'rev',fail:'fail'})[e.type]||'idle'}"></span><span>${e.name?`<b>${esc(e.name)}</b>`:''}${esc(e.text)}</span></li>`).join('');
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
  if(dock.hidden===inQ){dock.hidden=!inQ;if(!cur().touched)fit();}
  $('#dkBody').hidden=!open;$('#bDock').hidden=!inQ;setText($('#bDock'),S.dockOpen?'收起':'展开');
  const gzReady=window.GZ_QUOTE&&window.GZ_QUOTE.status&&window.GZ_QUOTE.status.bom_count;
  setText($('#dkSub'),inQ?(gzReady?'AI 模型智能拆解 · 广州 ERP 真实 BOM + 易飞物料实时核价':'前端规则解析 · 登录后切换广州 ERP 真实 AI 报价'):'发送后会切换到「② 一句话报价」');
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
