/* Soulighting AI Workflow Center · js/workflows.js — 按账号云端保存 AGENT 位置/大小 + 自建工作流 + 6 套预设模板 + 23 个预设 AGENT 选用 */
'use strict';
(function(){
const SAPI=window.__slApi;if(!SAPI)return;
const {B,api,refreshData}=SAPI;
const sm=(t,a,v,p)=>`<button class="sm${p?' pri':''}" data-act="${a}"${v!=null?` data-v="${v}"`:''}>${t}</button>`;
let saveTimer=null;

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
  S.scenes[wf.wf_key]=sc;
}

function renderScenesBar(){
  const nav=$('#scenes');if(!nav)return;
  const custom=(B.workflows||[]).filter(w=>!w.is_builtin);
  const btns=[['lead','① 获客到订单'],['quote','② 一句话报价'],['doc','③ 技术资料'],...custom.map(w=>[w.wf_key,w.title])]
    .map(([k,l])=>`<button class="${S.scene===k?'on':''}" data-act="scene" data-v="${esc(k)}">${esc(l)}</button>`).join('');
  const add=B.tok?`<button data-act="wfOpen" title="新建工作流 / 选用预设模板与 AGENT">＋ 工作流</button>`:'';
  setHTML(nav,btns+add);
}

const WF=window.WF={
  saveLayout(immediate){
    if(!B.tok)return;
    const sc=cur(),k=S.scene;if(!sc)return;
    clearTimeout(saveTimer);
    const send=()=>api(`/workflows/${encodeURIComponent(k)}/layout`,{method:'PUT',json:{layout:collectLayout(sc)}}).catch(()=>{});
    if(immediate)send();else saveTimer=setTimeout(send,380);
  },
  applyServerWorkflows(){
    const list=B.workflows||[];
    for(const wf of list){
      if(wf.is_builtin&&S.scenes[wf.wf_key])applyLayoutMap(S.scenes[wf.wf_key],wf.layout_json);
      else if(!wf.is_builtin)syncCustomScene(wf);
    }
    renderScenesBar();
    if(S.scenes[S.scene]&&!S.scenes[S.scene].touched)fit();
  },
  resetBar(){renderScenesBar();}
};

let editKey='',selAgents=[],selTpl='';
function drawWfModal(){
  const cat=B.wfCatalog||{agents:[],templates:[]};
  const custom=(B.workflows||[]).filter(w=>!w.is_builtin);
  const myList=custom.length?`<div class="cl" style="margin-bottom:8px">${custom.map(w=>`<div class="ci"><b>${esc(w.title)}</b><small>${(w.agent_ids_json||[]).length} 个 AGENT</small>
    <span class="ops">${sm('切换',`wfSwitch`,w.wf_key,1)}${sm('编辑',`wfEdit`,w.wf_key)}<button class="sm warn" data-act="wfDel" data-v="${esc(w.wf_key)}">删除</button></span></div>`).join('')}</div>`:'<div class="note">还没有自定义工作流，可点下方模板或自由勾选 AGENT 新建。</div>';
  const tpls=cat.templates.filter(t=>!t.builtin).map(t=>`<button class="rec-it${selTpl===t.key?' pri':''}" data-act="wfPickTpl" data-v="${esc(t.key)}"><b>${esc(t.title)}</b><small>${esc(t.desc)}</small></button>`).join('');
  const groups={};
  cat.agents.forEach(a=>{(groups[a.group]=groups[a.group]||[]).push(a);});
  const agHtml=Object.entries(groups).map(([g,list])=>`<div class="wf-grp"><b>${esc(g)}</b><div class="wf-chips">${list.map(a=>
    `<button class="wf-chip${selAgents.includes(a.id)?' on':''}" data-act="wfToggleAgent" data-v="${a.id}" title="${esc(a.desc)}">${selAgents.includes(a.id)?'✓ ':''}${esc(a.name)}</button>`
  ).join('')}</div></div>`).join('');
  const body=`<h5>我的工作流（归属账号：${esc(B.user||'当前用户')}）</h5>${myList}
    <h5>从预设工作流模板快速创建</h5><div class="rec-list" style="margin-bottom:8px">${tpls}</div>
    <h5>${editKey?'编辑工作流':'新建自定义工作流'} · 选用预设 AGENT（已选 ${selAgents.length} 个）</h5>
    <input id="wf-title" value="${esc(editKey?((B.workflows||[]).find(x=>x.wf_key===editKey)||{}).title||'':(selTpl?((cat.templates.find(t=>t.key===selTpl)||{}).title||''):'我的定制工作流'))}" placeholder="工作流名称">
    <div class="wf-grid">${agHtml}</div>
    <div class="frow" style="margin-top:10px">${btn(editKey?'保存修改并打开':'创建并打开工作流','wfSave',null,1)}${editKey?sm('重置为新建','wfNew'):''}</div>`;
  showModal('wf','工作流模板与 AGENT 选用中心',body,'',true);
}

Object.assign(A,{
  wfOpen(){if(!B.tok)return toast('请先登录，工作流会保存在你的账号下');editKey='';selTpl='tpl_fast_sea';selAgents=['src','enr','crm','out','gpt'];drawWfModal();},
  wfNew(){editKey='';selTpl='';selAgents=['src','enr','crm','out'];drawWfModal();},
  wfPickTpl(k){const t=(B.wfCatalog&&B.wfCatalog.templates||[]).find(x=>x.key===k);if(!t)return;selTpl=k;selAgents=t.agents.slice();drawWfModal();},
  wfToggleAgent(id){const i=selAgents.indexOf(id);if(i>=0)selAgents.splice(i,1);else selAgents.push(id);drawWfModal();},
  wfSwitch(k){closeModal();A.scene(k);renderScenesBar();},
  wfEdit(k){const w=(B.workflows||[]).find(x=>x.wf_key===k);if(!w)return;editKey=k;selTpl='';selAgents=(w.agent_ids_json||[]).slice();drawWfModal();},
  async wfSave(){
    const title=($('#wf-title').value||'').trim();if(!title)return toast('请填写工作流名称');if(!selAgents.length)return toast('请至少选择 1 个 AGENT');
    try{
      const r=editKey?await api('/workflows/'+encodeURIComponent(editKey),{method:'PUT',json:{title,agent_ids:selAgents}})
        :await api('/workflows',{method:'POST',json:{title,template_key:selTpl,agent_ids:selAgents}});
      await refreshData();closeModal();A.scene(r.wf_key);renderScenesBar();toast('已保存并切换到工作流：'+r.title);
    }catch(e){toast(e.message);}
  },
  async wfDel(k){try{await api('/workflows/'+encodeURIComponent(k),{method:'DELETE'});if(S.scene===k)A.scene('lead');await refreshData();drawWfModal();toast('已删除工作流');}catch(e){toast(e.message);}}
});
renderScenesBar();
})();
