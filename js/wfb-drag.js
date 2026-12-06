/* Soulighting AI Workflow Center · js/wfb-drag.js — 拖拽式工作流编排器：从库拖入、拖动卡片、端口拖线连线、平移缩放、快捷键与按钮操作 */
'use strict';
(function(){
const W=window.WFB;if(!W)return;
const $w=id=>document.getElementById(id);
let g=null; /* 当前手势：{t:'lib'|'node'|'link'|'pan', ...} */

function overCanvas(cx,cy){const r=$w('wfbCv').getBoundingClientRect();return cx>=r.left&&cx<=r.right&&cy>=r.top&&cy<=r.bottom;}
function nodeAt(cx,cy){const el=document.elementFromPoint(cx,cy);const n=el&&el.closest('.wfb-n');return n?n.dataset.id:null;}
function linkPath(a,cx,cy){const n=W.node(a),s=W.size(a),p=[n.x+s.w,n.y+s.h/2],[x,y]=W.toWorld(cx,cy),dx=Math.max(50,Math.abs(x-p[0])*.5);return `M${p[0]},${p[1]} C${p[0]+dx},${p[1]} ${x-dx},${y} ${x},${y}`;}
function ghost(id,cx,cy){
  let el=$w('wfbGhost');
  if(!el){el=document.createElement('div');el.id='wfbGhost';el.className='wfb-ghost';const a=W.agent(id);
    el.innerHTML=`<span class="wfb-ic">${typeof robotSVG==='function'?robotSVG('wfb',id,'g'):''}</span><b>${esc(a.name)}</b>`;document.body.append(el);}
  el.style.left=cx+'px';el.style.top=cy+'px';
}
const dropGhost=()=>{const el=$w('wfbGhost');if(el)el.remove();};
function say(msg){if(msg)toast(msg);}

W.bind=root=>{
  root.addEventListener('pointerdown',e=>{
    if(e.button!==0)return;
    const t=e.target;
    const item=t.closest('.wfb-item');
    if(item){g={t:'lib',id:item.dataset.agent,x0:e.clientX,y0:e.clientY,moved:false};e.preventDefault();return;}
    if(!t.closest('#wfbCv')||t.closest('button,.wfb-zoom'))return;
    const port=t.closest('.wfb-port.out');
    if(port){const id=port.closest('.wfb-n').dataset.id;g={t:'link',id};$w('wfbTmp').setAttribute('d',linkPath(id,e.clientX,e.clientY));root.classList.add('linking');e.preventDefault();return;}
    const hit=t.closest('.wfb-e-hit');
    if(hit){W.selEdge=+hit.dataset.ei;W.sel=null;W.render('cv');return;}
    const n=t.closest('.wfb-n');
    if(n){const id=n.dataset.id,nd=W.node(id);if(W.sel!==id||W.selEdge>=0){W.sel=id;W.selEdge=-1;W.render('cv');}
      g={t:'node',id,x0:e.clientX,y0:e.clientY,nx:nd.x,ny:nd.y,moved:false};e.preventDefault();return;}
    if(W.sel||W.selEdge>=0){W.sel=null;W.selEdge=-1;W.render('cv');}
    g={t:'pan',x0:e.clientX,y0:e.clientY,vx:W.view.x,vy:W.view.y};$w('wfbCv').classList.add('panning');
  });
  window.addEventListener('pointermove',e=>{
    if(!g||!W.open)return;
    const dx=e.clientX-g.x0,dy=e.clientY-g.y0;
    if(g.t==='lib'){if(!g.moved&&Math.hypot(dx,dy)<5)return;g.moved=true;ghost(g.id,e.clientX,e.clientY);
      const on=overCanvas(e.clientX,e.clientY);$w('wfbCv').classList.toggle('dropping',on);return;}
    if(g.t==='node'){if(!g.moved&&Math.hypot(dx,dy)<3)return;if(!g.moved){g.moved=true;W.snap();}
      const n=W.node(g.id),k=W.view.k;n.x=Math.round((g.nx+dx/k)/10)*10;n.y=Math.round((g.ny+dy/k)/10)*10;
      const el=root.querySelector(`.wfb-n[data-id="${g.id}"]`);if(el){el.style.left=n.x+'px';el.style.top=n.y+'px';el.classList.add('moving');}
      W.renderEdges();return;}
    if(g.t==='link'){$w('wfbTmp').setAttribute('d',linkPath(g.id,e.clientX,e.clientY));
      const over=nodeAt(e.clientX,e.clientY);root.querySelectorAll('.wfb-n.target').forEach(x=>x.classList.remove('target'));
      if(over&&over!==g.id){const el=root.querySelector(`.wfb-n[data-id="${over}"]`);if(el)el.classList.add('target');}return;}
    if(g.t==='pan'){W.view.x=g.vx+dx;W.view.y=g.vy+dy;W.applyView();}
  });
  window.addEventListener('pointerup',e=>{
    if(!g||!W.open){g=null;return;}
    const cur=g;g=null;
    if(cur.t==='lib'){dropGhost();$w('wfbCv').classList.remove('dropping');
      if(!cur.moved)say(W.addNode(cur.id));
      else if(overCanvas(e.clientX,e.clientY)){const [x,y]=W.toWorld(e.clientX,e.clientY);say(W.addNode(cur.id,x,y));}
      else return;
      W.render();return;}
    if(cur.t==='node'){if(cur.moved){W.renderTop();W.renderIns();const el=root.querySelector('.wfb-n.moving');if(el)el.classList.remove('moving');}return;}
    if(cur.t==='link'){root.classList.remove('linking');$w('wfbTmp').setAttribute('d','');root.querySelectorAll('.wfb-n.target').forEach(x=>x.classList.remove('target'));
      const to=nodeAt(e.clientX,e.clientY);if(to&&to!==cur.id){const err=W.addEdge(cur.id,to);say(err);if(!err)W.render();}return;}
    if(cur.t==='pan')$w('wfbCv').classList.remove('panning');
  });
  root.addEventListener('wheel',e=>{
    if(!e.target.closest('#wfbCv'))return;e.preventDefault();
    const r=$w('wfbCv').getBoundingClientRect();zoomAt(e.clientX-r.left,e.clientY-r.top,Math.exp(-e.deltaY*.0015));
  },{passive:false});
};
function zoomAt(px,py,f){const v=W.view,k=Math.max(.25,Math.min(1.6,v.k*f)),wx=(px-v.x)/v.k,wy=(py-v.y)/v.k;v.k=k;v.x=px-wx*k;v.y=py-wy*k;W.applyView();}

document.addEventListener('keydown',e=>{
  if(!W.open||S.modal)return;
  const typing=/INPUT|TEXTAREA|SELECT/.test(e.target.tagName),mod=e.metaKey||e.ctrlKey;
  if(e.key==='Escape'){if(g&&g.t==='link'){g=null;W.root.classList.remove('linking');$w('wfbTmp').setAttribute('d','');}else if(!typing)A.wfbClose();e.stopImmediatePropagation();return;}
  if(typing)return;
  if((e.key==='Delete'||e.key==='Backspace')&&(W.sel||W.selEdge>=0)){e.preventDefault();if(W.sel)W.removeNode(W.sel);else W.removeEdge(W.selEdge);W.render();return;}
  if(mod&&e.key.toLowerCase()==='z'){e.preventDefault();if(e.shiftKey?W.redo():W.undo())W.render();return;}
  if(mod&&e.key.toLowerCase()==='y'){e.preventDefault();if(W.redo())W.render();}
},true);

/* —— 按钮操作 —— */
const confirmDrop=()=>!W.dirty||confirm('当前工作流有未保存的改动，确定放弃吗？');
Object.assign(A,{
  wfbOpen(k){
    if(!window.__slApi||!window.__slApi.B.tok)return toast('请先登录，工作流会保存在你的账号下');
    if(!W.cat().agents.length)return toast('AGENT 目录还没加载好，请稍后再试');
    if(k)W.loadSaved(k);else W.loadBlank();W.open=true;W.show();
  },
  wfbClose(){if(!confirmDrop())return;W.hide();},
  wfbPick(k){if(k===W.key)return;if(!confirmDrop()){W.renderTop();return;}if(k)W.loadSaved(k);else W.loadBlank();W.render();W.fit();},
  wfbTpl(k){const had=W.nodes.length;W.loadTpl(k);W.render();W.fit();toast(had?'已用模板替换画布内容（可撤销）':'已载入模板，可继续拖拽调整');},
  wfbTplToggle(){W.tplOpen=!W.tplOpen;W.render('cv');},
  wfbUndo(){if(W.undo())W.render();},
  wfbRedo(){if(W.redo())W.render();},
  wfbAuto(){W.autoLayout();W.render();W.fit();},
  wfbClear(){if(W.nodes.length&&confirm('清空画布上的全部 AGENT 和连线？（可撤销）')){W.clear();W.render();}},
  wfbFit(){W.fit();},
  wfbZoom(f){const cv=$w('wfbCv');zoomAt(cv.clientWidth/2,cv.clientHeight/2,+f||1);},
  wfbRmNode(id){W.removeNode(id);W.render();},
  wfbRmEdge(i){W.removeEdge(+i);W.render();},
  wfbFocus(id){const n=W.node(id),cv=$w('wfbCv');if(!n)return;const s=W.size(id),k=W.view.k;W.sel=id;W.selEdge=-1;
    W.view.x=cv.clientWidth/2-(n.x+s.w/2)*k;W.view.y=cv.clientHeight/2-(n.y+s.h/2)*k;W.applyView();W.render('cv');},
  async wfbSave(){
    try{const r=await W.save();if(r.err)return toast(r.err);
      W.hide();A.scene(r.ok.wf_key);if(window.WF)WF.resetBar();toast('已保存并打开工作流：'+r.ok.title);}
    catch(e){toast('没有保存成功：'+e.message);}
  },
  async wfbDel(k){
    const w=W.mine().find(x=>x.wf_key===k);if(!w||!confirm(`删除工作流「${w.title}」？删除后不能恢复。`))return;
    try{await W.del(k);if(S.scene===k)A.scene('lead');if(window.WF)WF.resetBar();W.loadBlank();W.render();W.fit();toast('已删除工作流');}
    catch(e){toast('没有删除成功：'+e.message);}
  }
});
window.addEventListener('resize',()=>{if(W.open)W.applyView();});
})();
