/* Soulighting AI Workflow Center · js/wfb-view.js — 拖拽式工作流编排器：整页外壳、左侧 AGENT 库、中间编排画布、右侧检查面板的渲染 */
'use strict';
(function(){
const W=window.WFB;if(!W)return;
const sm=(t,a,v,cls,tip)=>`<button class="${cls||''}" data-act="${a}"${v!=null?` data-v="${esc(v)}"`:''}${tip?` title="${tip}"`:''}>${t}</button>`;
const bot=(id,slot)=>typeof robotSVG==='function'?robotSVG('wfb',id,slot):'';
const p2n=n=>String(n).padStart(2,'0');
const $w=id=>document.getElementById(id);

function ensure(){
  if(W.root)return W.root;
  const r=document.createElement('div');r.id='wfb';r.hidden=true;
  r.innerHTML=`<header class="wfb-top" id="wfbTop"></header>
  <div class="wfb-body">
    <aside class="wfb-lib"><div class="wfb-lib-hd"><input type="search" id="wfbQ" placeholder="搜索 AGENT 名称或用途…" autocomplete="off"></div><div class="wfb-lib-list" id="wfbLib"></div></aside>
    <main class="wfb-cv" id="wfbCv">
      <div class="wfb-world" id="wfbWorld"><svg class="wfb-edges" id="wfbEdges"><defs>
        <marker id="wfbArr" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,1.5 L9,5 L0,8.5z" fill="#38bdf8"/></marker>
        <marker id="wfbArrS" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,1.5 L9,5 L0,8.5z" fill="#fbbf24"/></marker>
      </defs><g id="wfbEG"></g><path id="wfbTmp" class="wfb-tmp" d=""/></svg><div id="wfbNodes"></div></div>
      <div class="wfb-empty" id="wfbEmpty"><div><i>⬡</i><b>把左侧的 AGENT 拖到这里</b><span>也可以直接点击左侧卡片，或从「模板快速开始」载入一整条流程</span></div></div>
      <div class="wfb-zoom">${sm('＋','wfbZoom','1.2','','放大')}${sm('－','wfbZoom','0.83','','缩小')}${sm('⤢','wfbFit','','','适配视图')}<span id="wfbZv">100%</span></div>
      <div class="wfb-drop" id="wfbDrop">松开即可添加到画布</div>
    </main>
    <aside class="wfb-ins" id="wfbIns"></aside>
  </div>`;
  document.body.append(r);W.root=r;
  $w('wfbQ').addEventListener('input',e=>{W.q=e.target.value;renderLib();});
  r.addEventListener('input',e=>{if(e.target.id==='wfbTitle'){W.title=e.target.value;W.dirty=true;renderIns();}});
  r.addEventListener('focusin',e=>{if(e.target.id==='wfbTitle')W._t0=W.title;});
  r.addEventListener('change',e=>{
    if(e.target.id==='wfbTitle'&&W._t0!==W.title){const now=W.title;W.title=W._t0;W.snap();W.title=now;renderTop();}
    if(e.target.id==='wfbPick')A.wfbPick(e.target.value);
  });
  if(W.bind)W.bind(r);
  return r;
}

function renderTop(){
  const mine=W.mine(),t=$w('wfbTop');
  t.innerHTML=`<div class="wfb-brand"><i>⬡</i><div><b>工作流编排器</b><small>${W.key?'编辑已保存的工作流':'新建工作流'}${W.dirty?' · <em>有未保存的改动</em>':''}</small></div></div>
    <input id="wfbTitle" class="wfb-title" maxlength="40" placeholder="给这条工作流起个名字" value="${esc(W.title)}">
    <select id="wfbPick" title="切换要编辑的工作流"><option value="">＋ 新建空白工作流</option>${mine.map(w=>`<option value="${esc(w.wf_key)}"${w.wf_key===W.key?' selected':''}>✎ ${esc(w.title)}</option>`).join('')}</select>
    <span class="wfb-sp"></span>
    <div class="wfb-grp-btn">${sm('↶ 撤销','wfbUndo',null,W.hist.length?'':'off','Ctrl+Z')}${sm('↷ 重做','wfbRedo',null,W.fut.length?'':'off','Ctrl+Shift+Z')}</div>
    <div class="wfb-grp-btn">${sm('⇶ 自动排布','wfbAuto',null,'','按上下游从左到右整齐排列')}${sm('⌫ 清空','wfbClear',null,W.nodes.length?'':'off')}</div>
    ${W.key?sm('删除此工作流','wfbDel',W.key,'warn'):''}
    ${sm('关闭','wfbClose')}${sm(W.key?'保存并打开':'创建并打开','wfbSave',null,'pri')}`;
}

function renderLib(){
  const cat=W.cat(),q=(W.q||'').trim().toLowerCase(),hit=a=>!q||[a.name,a.desc,a.group,a.id].some(x=>String(x||'').toLowerCase().includes(q));
  const tpls=cat.templates.map(t=>`<button class="wfb-tpl" data-act="wfbTpl" data-v="${esc(t.key)}" title="${esc(t.desc)}"><b>${esc(t.title)}</b><small>${t.agents.length} 个 AGENT · ${esc(t.desc)}</small></button>`).join('');
  const groups={};cat.agents.filter(hit).forEach(a=>(groups[a.group]=groups[a.group]||[]).push(a));
  const list=Object.entries(groups).map(([g,l])=>`<div class="wfb-grp"><h6>${esc(g)}<i>${l.length}</i></h6>${l.map(a=>{const u=W.has(a.id);
    return `<div class="wfb-item${u?' used':''}" data-agent="${a.id}" title="${esc(a.desc)}"><span class="wfb-ic">${bot(a.id,'p')}</span><div><b>${esc(a.name)}</b><small>${esc(a.desc)}</small></div><em>${u?'已添加':'拖入'}</em></div>`;}).join('')}</div>`).join('');
  $w('wfbLib').innerHTML=(q?'':`<div class="wfb-sec"><button class="wfb-sec-h" data-act="wfbTplToggle">模板快速开始<span>${W.tplOpen?'▾':'▸'}</span></button>${W.tplOpen?`<div class="wfb-tpls">${tpls}</div>`:''}</div>`)+
    (list||`<div class="wfb-none">没有找到「${esc(W.q)}」相关的 AGENT</div>`);
}

/* 连线：从上游右侧端口出发，进入下游左侧端口 */
W.edgeGeo=(a,b)=>{
  const sa=W.size(a.id),sb=W.size(b.id);
  if(b.x+sb.w<=a.x&&b.y>=a.y+sa.h+30){ /* 换行：从上一行卡片底部下到两行之间的通道，折回到下一行卡片顶部，不穿过其他卡片 */
    const ax=a.x+sa.w/2,ay=a.y+sa.h,bx=b.x+sb.w/2,my=Math.min(ay+48,(ay+b.y)/2),r=Math.min(18,(b.y-my)/2,my-ay);
    return {d:`M${ax},${ay} L${ax},${my-r} Q${ax},${my} ${ax-r},${my} L${bx+r},${my} Q${bx},${my} ${bx},${my+r} L${bx},${b.y}`,mx:(ax+bx)/2,my};}
  const p=[a.x+sa.w,a.y+sa.h/2],q=[b.x,b.y+sb.h/2],dx=Math.max(60,Math.abs(q[0]-p[0])*.5);
  const c1=[p[0]+dx,p[1]],c2=[q[0]-dx,q[1]];
  return {d:`M${p[0]},${p[1]} C${c1[0]},${c1[1]} ${c2[0]},${c2[1]} ${q[0]},${q[1]}`,mx:(p[0]+3*c1[0]+3*c2[0]+q[0])/8,my:(p[1]+3*c1[1]+3*c2[1]+q[1])/8};
};
W.renderEdges=()=>{
  const g=$w('wfbEG');if(!g)return;let h='',x='';
  W.edges.forEach((e,i)=>{const a=W.node(e[0]),b=W.node(e[1]);if(!a||!b)return;const o=W.edgeGeo(a,b),s=i===W.selEdge;
    h+=`<path class="wfb-e-hit" data-ei="${i}" d="${o.d}"/><path class="wfb-e${s?' sel':''}" d="${o.d}" marker-end="url(#${s?'wfbArrS':'wfbArr'})"/><path class="wfb-e-flow${s?' sel':''}" d="${o.d}"/>`;
    if(s)x=`<button class="wfb-ex" data-act="wfbRmEdge" data-v="${i}" style="left:${o.mx}px;top:${o.my}px" title="删除这条连线（Delete）">×</button>`;});
  g.innerHTML=h;const old=$w('wfbNodes').querySelector('.wfb-ex');if(old)old.remove();
  if(x)$w('wfbNodes').insertAdjacentHTML('beforeend',x);
};
function renderNodes(){
  const ord=W.order(),el=$w('wfbNodes');
  el.innerHTML=W.nodes.map(n=>{const a=W.agent(n.id),sz=W.size(n.id),u=W.ups(n.id).length,d=W.downs(n.id).length;
    return `<div class="wfb-n${W.sel===n.id?' sel':''}${!u&&!d&&W.nodes.length>1?' lone':''}" data-id="${n.id}" style="left:${n.x}px;top:${n.y}px;width:${sz.w}px;height:${sz.h}px">
      <i class="wfb-port in" title="上游连到这里"></i>
      <div class="wfb-nh"><span class="wfb-ic">${bot(n.id,'b')}</span><div class="wfb-nt"><b>${esc(a.name)}</b><small>${esc(a.group)}</small></div><span class="wfb-step">${p2n(ord.indexOf(n.id)+1)}</span></div>
      <p class="wfb-nd">${esc(a.desc)}</p>
      <div class="wfb-nf"><span>${u?'◂ '+u+' 个上游':'◆ 起点'}</span><span>${d?d+' 个下游 ▸':'终点 ◆'}</span></div>
      <button class="wfb-x" data-act="wfbRmNode" data-v="${n.id}" title="从工作流中移除">×</button>
      <i class="wfb-port out" title="按住拖到另一个 AGENT 上，建立连线"></i></div>`;}).join('');
  $w('wfbEmpty').hidden=W.nodes.length>0;
  W.renderEdges();
}
W.applyView=()=>{
  const v=W.view,cv=$w('wfbCv');if(!cv)return;
  $w('wfbWorld').style.transform=`translate(${v.x}px,${v.y}px) scale(${v.k})`;
  cv.style.backgroundSize=`${28*v.k}px ${28*v.k}px,${140*v.k}px ${140*v.k}px,${140*v.k}px ${140*v.k}px`;
  cv.style.backgroundPosition=`${v.x}px ${v.y}px`;$w('wfbZv').textContent=Math.round(v.k*100)+'%';
};
W.fit=()=>{
  const cv=$w('wfbCv');if(!cv)return;const Wd=cv.clientWidth,H=cv.clientHeight;
  if(!W.nodes.length){W.view={k:.7,x:Wd*.3,y:H*.35};return W.applyView();}
  let x0=1e9,y0=1e9,x1=-1e9,y1=-1e9;W.nodes.forEach(n=>{const s=W.size(n.id);x0=Math.min(x0,n.x);y0=Math.min(y0,n.y);x1=Math.max(x1,n.x+s.w);y1=Math.max(y1,n.y+s.h);});
  const k=Math.max(.3,Math.min(.95,(Wd-120)/(x1-x0),(H-120)/(y1-y0)));
  W.view={k,x:(Wd-(x1-x0)*k)/2-x0*k,y:(H-(y1-y0)*k)/2-y0*k};W.applyView();
};
W.toWorld=(cx,cy)=>{const r=$w('wfbCv').getBoundingClientRect(),v=W.view;return [(cx-r.left-v.x)/v.k,(cy-r.top-v.y)/v.k];};

function renderIns(){
  const c=W.check(),lv=W.layers(),depth=W.nodes.length?Math.max(...Object.values(lv))+1:0,nm=id=>esc(W.agent(id).name);
  const chk=c.err.map(t=>`<li class="e">✕ ${esc(t)}</li>`).join('')+c.warn.map(t=>`<li class="w">! ${t}</li>`).join('')||'<li class="ok">✓ 结构完整，可以保存</li>';
  let sel='';
  if(W.sel&&W.has(W.sel)){const a=W.agent(W.sel),up=W.ups(W.sel),dn=W.downs(W.sel);
    sel=`<section class="wfb-sel"><h6>选中的 AGENT</h6><div class="wfb-sel-hd"><span class="wfb-ic big st-run">${bot(W.sel,'i')}</span><div><b>${esc(a.name)}</b><small>${esc(a.group)}</small></div></div><p>${esc(a.desc)}</p>
      <dl><dt>上游</dt><dd>${up.length?up.map(nm).join('、'):'无（起点）'}</dd><dt>下游</dt><dd>${dn.length?dn.map(nm).join('、'):'无（终点）'}</dd></dl>${sm('从工作流中移除','wfbRmNode',W.sel,'warn wide')}</section>`;}
  else if(W.selEdge>=0&&W.edges[W.selEdge]){const e=W.edges[W.selEdge];
    sel=`<section class="wfb-sel"><h6>选中的连线</h6><div class="wfb-link"><b>${nm(e[0])}</b><i>完成后交给</i><b>${nm(e[1])}</b></div>${sm('删除这条连线','wfbRmEdge',W.selEdge,'warn wide')}</section>`;}
  const steps=W.order().map(id=>`<li data-act="wfbFocus" data-v="${id}" class="${W.sel===id?'on':''}"><i>${p2n(lv[id]+1)}</i>${nm(id)}</li>`).join('');
  $w('wfbIns').innerHTML=`<section><h6>概览</h6><div class="wfb-stats"><div><b>${W.nodes.length}</b><small>AGENT</small></div><div><b>${W.edges.length}</b><small>连线</small></div><div><b>${depth}</b><small>层级</small></div></div></section>
    <section><h6>保存前检查</h6><ul class="wfb-chk">${chk}</ul></section>${sel}
    ${W.nodes.length?`<section><h6>执行顺序 <small>编号 = 第几层，同层并行</small></h6><ol class="wfb-steps">${steps}</ol></section>`:''}
    <section class="wfb-tips"><h6>怎么用</h6><ul><li>把左侧卡片<b>拖进</b>画布，或直接点击添加</li><li>从卡片<b>右侧圆点</b>按住拖到另一张卡片，建立「完成后交给」的连线</li><li>点选卡片或连线后按 <kbd>Delete</kbd> 删除</li><li>拖空白处平移，滚轮缩放，<kbd>Ctrl</kbd>+<kbd>Z</kbd> 撤销</li></ul></section>`;
}
W.render=part=>{
  if(!ensure()||!W.open)return;
  if(part!=='cv')renderTop();
  renderLib();renderNodes();renderIns();
};
W.renderIns=renderIns;W.renderTop=renderTop;
W.show=()=>{ensure();W.root.hidden=false;document.body.classList.add('wfb-on');$w('wfbQ').value=W.q||'';W.render();requestAnimationFrame(W.fit);};
W.hide=()=>{if(W.root)W.root.hidden=true;document.body.classList.remove('wfb-on');W.open=false;};
})();
