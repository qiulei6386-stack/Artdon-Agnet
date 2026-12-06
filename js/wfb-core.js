/* Soulighting AI Workflow Center · js/wfb-core.js — 拖拽式工作流编排器：数据模型（节点 / 连线）、撤销重做、循环检测、自动排布、模板载入与云端保存 */
'use strict';
(function(){
const SAPI=window.__slApi;if(!SAPI)return;
const {B,api,refreshData}=SAPI;
/* nodes: [{id,x,y,s}]（每个预设 AGENT 在一条工作流里只出现一次）；edges: [[上游,下游]]；坐标与主画布一致，所见即所得 */
const W=window.WFB={open:false,key:'',title:'',nodes:[],edges:[],sel:null,selEdge:-1,view:{k:.6,x:80,y:80},q:'',dirty:false,hist:[],fut:[],tplOpen:true};
const GAP_X=110,GAP_Y=64;

W.cat=()=>B.wfCatalog||{agents:[],templates:[]};
W.agent=id=>W.cat().agents.find(a=>a.id===id)||{id,name:id,group:'',desc:''};
W.size=id=>{for(const k of ['lead','quote','doc']){const d=typeof DEFS!=='undefined'&&DEFS[k]&&DEFS[k].nodes.find(x=>x.id===id);if(d)return {w:d.w||268,h:d.h||134};}return {w:268,h:134};};
W.node=id=>W.nodes.find(n=>n.id===id);
W.has=id=>!!W.node(id);
W.mine=()=>(B.workflows||[]).filter(w=>!w.is_builtin);

/* —— 撤销 / 重做：每次改动前存一份快照 —— */
const snapOf=()=>JSON.stringify({t:W.title,n:W.nodes,e:W.edges});
W.snap=()=>{W.hist.push(snapOf());if(W.hist.length>80)W.hist.shift();W.fut=[];W.dirty=true;};
function restore(s){const o=JSON.parse(s);W.title=o.t;W.nodes=o.n;W.edges=o.e;W.sel=null;W.selEdge=-1;W.dirty=true;}
W.undo=()=>{if(!W.hist.length)return false;W.fut.push(snapOf());restore(W.hist.pop());return true;};
W.redo=()=>{if(!W.fut.length)return false;W.hist.push(snapOf());restore(W.fut.pop());return true;};

/* —— 图结构 —— */
W.ups=id=>W.edges.filter(e=>e[1]===id).map(e=>e[0]);
W.downs=id=>W.edges.filter(e=>e[0]===id).map(e=>e[1]);
function reach(from,to){const seen=new Set(),st=[from];while(st.length){const a=st.pop();if(a===to)return true;if(seen.has(a))continue;seen.add(a);st.push(...W.downs(a));}return false;}
/* 拓扑顺序：用于显示步骤号、保存 AGENT 顺序；同层按纵坐标排 */
W.order=()=>{
  const ind={},out=[];W.nodes.forEach(n=>ind[n.id]=0);W.edges.forEach(e=>{if(e[1] in ind)ind[e[1]]++;});
  let q=W.nodes.filter(n=>!ind[n.id]);
  while(q.length){q.sort((a,b)=>a.x-b.x||a.y-b.y);const n=q.shift();out.push(n.id);for(const d of W.downs(n.id)){if(--ind[d]===0)q.push(W.node(d));}}
  W.nodes.forEach(n=>{if(!out.includes(n.id))out.push(n.id);});return out;
};
W.layers=()=>{const lv={};for(const id of W.order())lv[id]=Math.max(0,...W.ups(id).map(u=>(lv[u]==null?-1:lv[u])+1));return lv;};

/* —— 编辑操作：返回错误文字（空表示成功） —— */
W.addNode=(id,x,y)=>{
  if(W.has(id)){W.sel=id;W.selEdge=-1;return '「'+W.agent(id).name+'」已经在画布上了';}
  if(!W.cat().agents.some(a=>a.id===id))return '未知的 AGENT';
  W.snap();const sz=W.size(id);
  if(x==null){const p=W.freeSpot();x=p.x;y=p.y;}else{x-=sz.w/2;y-=sz.h/2;}
  W.nodes.push({id,x:Math.round(x/10)*10,y:Math.round(y/10)*10,s:1});W.sel=id;W.selEdge=-1;return '';
};
W.freeSpot=()=>{
  if(!W.nodes.length)return {x:0,y:0};
  const last=W.nodes[W.nodes.length-1],sz=W.size(last.id);let x=last.x+sz.w+GAP_X,y=last.y;
  for(let i=0;i<40&&W.nodes.some(n=>Math.abs(n.x-x)<sz.w&&Math.abs(n.y-y)<sz.h);i++)y+=sz.h+GAP_Y;
  return {x,y};
};
W.removeNode=id=>{if(!W.has(id))return;W.snap();W.nodes=W.nodes.filter(n=>n.id!==id);W.edges=W.edges.filter(e=>e[0]!==id&&e[1]!==id);if(W.sel===id)W.sel=null;W.selEdge=-1;};
W.addEdge=(a,b)=>{
  if(!a||!b||a===b)return '不能连到自己';
  if(W.edges.some(e=>e[0]===a&&e[1]===b))return '这两个 AGENT 已经连过了';
  if(reach(b,a))return '这样连会形成循环：下游会一直等不到上游完成';
  W.snap();W.edges.push([a,b]);W.selEdge=W.edges.length-1;W.sel=null;return '';
};
W.removeEdge=i=>{if(i<0||i>=W.edges.length)return;W.snap();W.edges.splice(i,1);W.selEdge=-1;};
W.clear=()=>{if(!W.nodes.length)return;W.snap();W.nodes=[];W.edges=[];W.sel=null;W.selEdge=-1;};

/* —— 自动排布：按上下游分层从左到右；层数多时折成几行（每行最多 4 层），同层上下排开并居中 —— */
W.autoLayout=quiet=>{
  if(!W.nodes.length)return;if(!quiet)W.snap();
  const lv=W.layers(),cols={};W.order().forEach(id=>(cols[lv[id]]=cols[lv[id]]||[]).push(id));
  const L=Object.keys(cols).length,per=L<=4?L:Math.ceil(L/Math.ceil(L/4)),h0=134;
  let y=0;
  for(let r=0;r*per<L;r++){
    const row=[];for(let c=r*per;c<Math.min(L,(r+1)*per);c++)row.push(cols[c]);
    const tallest=Math.max(...row.map(ids=>ids.length));let x=0;
    row.forEach(ids=>{const w=Math.max(...ids.map(id=>W.size(id).w)),off=(tallest-ids.length)*(h0+GAP_Y)/2;
      ids.forEach((id,i)=>{const n=W.node(id);n.x=x;n.y=Math.round(y+off+i*(h0+GAP_Y));});x+=w+GAP_X;});
    y+=tallest*(h0+GAP_Y)-GAP_Y+GAP_X;
  }
};

/* —— 体检：保存前提示问题 —— */
W.check=()=>{
  const err=[],warn=[],n=W.nodes.length;
  if(!W.title.trim())err.push('还没有填写工作流名称');
  if(!n)err.push('画布上还没有 AGENT：从左侧拖一个进来');
  if(n>1){const lone=W.nodes.filter(x=>!W.ups(x.id).length&&!W.downs(x.id).length);if(lone.length)warn.push(`${lone.map(x=>W.agent(x.id).name).join('、')} 没有连线，会单独运行`);}
  const starts=W.nodes.filter(x=>!W.ups(x.id).length&&W.downs(x.id).length);
  if(starts.length>1)warn.push(`有 ${starts.length} 个起点，会同时开始`);
  return {err,warn};
};

/* —— 载入：已保存的工作流 / 模板 / 空白 —— */
function fromList(ids,edges,lay){
  W.nodes=ids.map((id,i)=>{const p=(lay||{})[id];return {id,x:p&&typeof p.x==='number'?p.x:(i%5)*380,y:p&&typeof p.y==='number'?p.y:(Math.floor(i/5))*200,s:p&&p.s||1};});
  W.edges=(edges||[]).filter(e=>ids.includes(e[0])&&ids.includes(e[1])).map(e=>[e[0],e[1]]);
  if(!lay||!ids.every(id=>lay[id]))W.autoLayout(true);
}
function reset(){W.hist=[];W.fut=[];W.sel=null;W.selEdge=-1;W.dirty=false;W.q='';}
W.loadSaved=k=>{const w=W.mine().find(x=>x.wf_key===k);if(!w)return W.loadBlank();W.key=k;W.title=w.title;fromList((w.agent_ids_json||[]).slice(),w.edges_json,w.layout_json);reset();};
W.loadBlank=()=>{W.key='';W.title='我的工作流';W.nodes=[];W.edges=[];reset();};
/* 模板载入到当前画布（可撤销）。内置三条主流程没有单独的连线表，按节点定义里的上游关系推出 */
W.loadTpl=k=>{
  const t=W.cat().templates.find(x=>x.key===k);if(!t)return;W.snap();
  let edges=t.agents_edges;
  if(!edges&&typeof DEFS!=='undefined'&&DEFS[k])edges=DEFS[k].nodes.filter(d=>t.agents.includes(d.id)).flatMap(d=>(d.deps||[]).filter(u=>t.agents.includes(u)).map(u=>[u,d.id]));
  const keep=W.title;fromList(t.agents.slice(),edges||[],null);
  W.title=(!keep||keep==='我的工作流')?t.title.replace(/^[①-⑦]\s*/,'').replace(/（.*?）/,''):keep;W.sel=null;W.selEdge=-1;
};

/* —— 保存：AGENT 按拓扑顺序、连线、位置一起存；保留主画布上已调整过的卡片大小 —— */
W.save=async()=>{
  const c=W.check();if(c.err.length)return {err:c.err[0]};
  const ids=W.order(),layout={};W.nodes.forEach(n=>layout[n.id]={x:Math.round(n.x),y:Math.round(n.y),s:n.s||1});
  const body={title:W.title.trim(),agent_ids:ids,edges:W.edges,layout};
  const r=W.key?await api('/workflows/'+encodeURIComponent(W.key),{method:'PUT',json:body}):await api('/workflows',{method:'POST',json:body});
  if(typeof saveNodePos==='function')saveNodePos(r.wf_key,layout,true);
  await refreshData();W.key=r.wf_key;W.dirty=false;return {ok:r};
};
W.del=async k=>{await api('/workflows/'+encodeURIComponent(k),{method:'DELETE'});await refreshData();};
})();
