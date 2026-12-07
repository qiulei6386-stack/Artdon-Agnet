/* Soulighting AI Workflow Center · js/workflows.js — 按账号云端保存 AGENT 位置/大小 + 场景栏（新建/编辑交给拖拽式编排器） */
'use strict';
(function(){
const SAPI=window.__slApi;if(!SAPI)return;
const {B,api,refreshData}=SAPI;
let saveTimer=null;const inFlight={};
const sigOf=wf=>JSON.stringify([wf.title,wf.agent_ids_json,wf.edges_json]);
const dragging=()=>!!document.querySelector('.node.drag,.node.resizing-node');
const same=(a,b)=>Object.keys(b).every(id=>!a[id]||(a[id].x===b[id].x&&a[id].y===b[id].y&&Math.abs((a[id].s||1)-(b[id].s||1))<.005));
async function push(k,lay){
  inFlight[k]=true;
  try{await api(`/workflows/${encodeURIComponent(k)}/layout`,{method:'PUT',json:{layout:lay}});
    const cur=(loadNodePos()[k]||{}).lay;if(cur&&JSON.stringify(cur)===JSON.stringify(lay))saveNodePos(k,lay,true);}  /* 期间又拖动过则保持未同步，等下一次保存 */
  catch(_){}finally{inFlight[k]=false;}
}

function collectLayout(sc){
  const out={};if(!sc)return out;
  for(const id of sc.order){const l=sc.lay[id];if(!l)continue;out[id]={x:Math.round(l.x),y:Math.round(l.y),s:l.s||1};}
  return out;
}

function applyLayoutMap(sc,m){
  if(!sc||!m)return;
  for(const id of sc.order){
    const d=sc.defs[id],l=sc.lay[id],saved=m[id];if(!d||!l||!saved)continue;
    if(typeof saved.x==='number')l.x=saved.x;
    if(typeof saved.y==='number')l.y=saved.y;
    if(d.kind!=='res'&&typeof saved.s==='number'){
      const ns=Math.max(.75,Math.min(1.85,saved.s));
      l.s=ns;l.w=Math.round(d.w*ns);l.h=Math.round(d.h*ns);
    }
  }
}

function findNodeSpec(id){
  for(const k of ['lead','quote','doc']){
    const d=DEFS[k]&&DEFS[k].nodes.find(x=>x.id===id);
    if(d)return Object.assign({},d);
  }
  return null;
}

function syncCustomScene(wf){
  if(!wf||wf.is_builtin)return;
  const aids=wf.agent_ids_json||[],edges=wf.edges_json||[],nodes=[];
  aids.forEach((aid,idx)=>{
    const spec=findNodeSpec(aid);if(!spec)return;
    const saved=(wf.layout_json||{})[aid],col=idx%5,row=Math.floor(idx/5);
    spec.x=saved&&typeof saved.x==='number'?saved.x:col*320;
    spec.y=saved&&typeof saved.y==='number'?saved.y:40+row*220;
    spec.deps=edges.filter(e=>e[1]===aid).map(e=>e[0]).filter(a=>aids.includes(a));
    nodes.push(spec);
  });
  DEFS[wf.wf_key]={title:wf.title,flowLabel:'当前客户',nodes,init(sc){
    const rl=B.leads&&B.leads[0]?B.leads[0]:null;
    mkFlow(sc,'custom',rl?rl.name:'自定义工作流',{c:{name:rl?rl.name:'自定义任务',country:'—',tz:7,src:'',unk:[],ids:[],msg:{ch:'email'}},prof:{},p:{customer:'',product:'导轨射灯',power:20,chip:'CREE',driver:'Tridonic',acc:'无',qty:500,currency:'USD'},ext:{},miss:[],thread:[],margin:.28,manual:{},ver:1,auto:true,plan:{lang:'英语',time:'09:30',gap:3,max:3},touches:[],letter:''});
  }};
  const sc=mkScene(wf.wf_key);sc.flows=[];sc.agg={};sc.fi=0;DEFS[wf.wf_key].init(sc);
  const baseAgg=(S.scenes.lead&&S.scenes.lead.agg)||{};
  nodes.forEach(n=>{if(n.agg)sc.agg[n.id]=baseAgg[n.id]||{status:'idle',label:'就绪',progress:0,attempt:1,err:''};});
  applyLayoutMap(sc,wf.layout_json);
  const loc=loadNodePos()[wf.wf_key];if(loc&&!loc.synced)applyLayoutMap(sc,loc.lay);
  S.scenes[wf.wf_key]=sc;
}

function renderScenesBar(){
  const nav=$('#scenes');if(!nav)return;
  const custom=(B.workflows||[]).filter(w=>!w.is_builtin);
  const btns=[['lead','① 获客到订单'],['quote','② 一句话报价'],['doc','③ 技术资料'],...custom.map(w=>[w.wf_key,w.title])]
    .map(([k,l])=>`<button class="${S.scene===k?'on':''}" data-act="scene" data-v="${esc(k)}">${esc(l)}${/^(lead|quote|doc)$/.test(k)?'':`<span class="sc-ed" data-act="wfEdit" data-v="${esc(k)}" title="在编排器中编辑">✎</span>`}</button>`).join('');
  const add=B.tok?`<button data-act="wfOpen" title="打开拖拽式工作流编排器">＋ 工作流</button>`:'';
  setHTML(nav,btns+add);
}

const WF=window.WF={
  /* 拖动结束：先写本机副本（刷新后立刻按新位置显示），再存到服务器；存好后才标记为已同步 */
  saveLayout(immediate){
    if(!B.tok)return;
    const sc=cur(),k=S.scene;if(!sc)return;
    const lay=collectLayout(sc);saveNodePos(k,lay,false);
    clearTimeout(saveTimer);
    if(immediate)push(k,lay);else saveTimer=setTimeout(()=>push(k,lay),380);
  },
  /* 服务器上的布局：本机有还没存上去的改动时以本机为准并补存；否则只有内容不同（例如在另一台设备上改过）才应用 */
  applyServerWorkflows(){
    const list=B.workflows||[],local=loadNodePos();let changed=false;
    if(typeof saveWfCache==='function')saveWfCache(list.filter(w=>!w.is_builtin));
    for(const wf of list){
      const k=wf.wf_key;
      if(!wf.is_builtin&&(!S.scenes[k]||S.scenes[k]._sig!==sigOf(wf))){syncCustomScene(wf);S.scenes[k]._sig=sigOf(wf);if(k===S.scene)changed=true;}
      const sc=S.scenes[k],srv=wf.layout_json||{},loc=local[k];if(!sc||!Object.keys(srv).length)continue;
      if(loc&&!loc.synced){if(!inFlight[k])push(k,loc.lay);continue;}
      if(dragging()||same(collectLayout(sc),srv))continue;
      applyLayoutMap(sc,srv);saveNodePos(k,collectLayout(sc),true);if(k===S.scene)changed=true;
    }
    renderScenesBar();
    if(changed&&S.scenes[S.scene]&&!S.scenes[S.scene].touched)fit();
  },
  resetBar(){renderScenesBar();}
};

/* 新建 / 编辑工作流：整页拖拽式编排器（js/wfb-*.js） */
Object.assign(A,{
  wfOpen(){A.wfbOpen('');},
  wfEdit(k){A.wfbOpen(k);},
  wfSwitch(k){A.scene(k);renderScenesBar();}
});
{
  const cached=typeof loadWfCache==='function'?loadWfCache():[],uv=typeof loadUiView==='function'?loadUiView():{};
  if(B.tok&&cached.length){
    for(const wf of cached){if(!wf.is_builtin&&!S.scenes[wf.wf_key]){syncCustomScene(wf);S.scenes[wf.wf_key]._sig=sigOf(wf);}}
    if(uv.scene&&S.scenes[uv.scene]&&S.scene!==uv.scene){
      S.scene=uv.scene;
      const sc=S.scenes[uv.scene],sv=uv.views&&uv.views[uv.scene];
      if(sv&&sv.k>0&&(sv.touched||(sv.sw===stage.clientWidth&&sv.sh===stage.clientHeight))){sc.view={x:sv.x,y:sv.y,k:sv.k};sc.fitted=true;sc.touched=!!sv.touched;}
      if(typeof build==='function')build();
    }
  }
}
renderScenesBar();
})();
