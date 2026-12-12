/* Soulighting AI Workflow Center · js/ga-core.js — GPT 通用 Agent：状态、接口（上传 / 流式读取）、地址栏（#ga/…）、外壳与轮询 */
'use strict';
(function(){
const SAPI=window.__slApi,AG=window.AG;if(!SAPI||!AG)return;
const {B,api}=SAPI;
const GA=window.GA={open:false,view:'chat',convId:null,taskId:null,convs:[],search:'',conv:null,files:{},tasks:{},attach:[],mode:'auto',streaming:null,side:innerWidth>760,caps:null,draft:''};
const TST={queued:['m','排队中'],running:['m','运行中'],needs_input:['i','等你补资料'],partial:['i','部分完成'],succeeded:['f','已完成'],failed:['x','失败'],cancelled:['u','已取消']};
GA.tst=s=>{const v=TST[s]||['u',s];return tag(v[0],v[1]);};
GA.when=iso=>{if(!iso)return '—';try{return new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'}).format(new Date(iso));}catch(_){return iso;}};

/* 文件：带登录凭证取回后转成本地地址（图片预览、下载都走这里） */
const blobs={};
GA.fileUrl=async id=>{if(blobs[id])return blobs[id];const r=await fetch(`${SAPI.API}/agent/files/${id}`,{headers:{Authorization:'Bearer '+B.tok},cache:'no-store'});
  if(!r.ok)throw new Error('文件不可用');return blobs[id]=URL.createObjectURL(await r.blob());};
GA.img=(id,cls)=>{const u=blobs[id];if(!u)GA.fileUrl(id).then(()=>GA.render()).catch(()=>{});return u?`<img class="${cls||''}" src="${u}" alt="">`:'<span class="ga-ph"></span>';};
GA.download=async(id,name)=>{try{const f=GA.files[id]||{},fn=name||f.name||(`artdon-file-${id}.png`);
  const u=await GA.fileUrl(id);const a=document.createElement('a');a.href=u;a.download=fn;a.style.display='none';
  document.body.appendChild(a);a.click();setTimeout(()=>a.remove(),200);toast('已开始下载：'+fn);}catch(e){toast('下载失败：'+e.message);}};

let lbState={id:null,zoom:false,bg:'chk',busy:false};
function renderLightbox(){
  let el=document.getElementById('gaLb');
  if(!lbState.id){if(el)el.remove();return;}
  if(!el){el=document.createElement('div');el.id='gaLb';el.addEventListener('click',e=>{if(e.target===el||e.target.classList.contains('ga-lbb'))A.gaLbClose();});document.body.appendChild(el);}
  const id=lbState.id,f=GA.files[id]||{},sz=f.size?(f.size>=1048576?(f.size/1048576).toFixed(2)+' MB':Math.round(f.size/1024)+' KB'):'';
  const u=blobs[id]||'';if(!u)GA.fileUrl(id).then(()=>renderLightbox()).catch(e=>{toast(e.message);A.gaLbClose();});
  const bgLbl={chk:'棋盘格',dark:'深色背景',white:'纯白背景'}[lbState.bg];
  el.innerHTML=`<div class="ga-lbh"><b data-notr>${esc(f.name||'图片 #'+id)}</b><span id="gaLbDim" class="mut">${sz}</span><span class="sp"></span>
    <button class="sm" data-act="gaLbZoom">${lbState.zoom?'适应窗口':'1:1 原尺寸'}</button>
    <button class="sm" data-act="gaLbBg">背景：${bgLbl}</button>
    <button class="sm" data-act="gaUpscale" data-v="${id}"${lbState.busy?' disabled':''}>${lbState.busy?'正在 3K 超清放大…':'✨ AI 超清放大 (3K)'}</button>
    <button class="sm pri" data-act="gaDl" data-v="${id}">⬇ 下载高清原图</button>
    <button class="ghost" data-act="gaLbClose" aria-label="关闭">✕</button></div>
    <div class="ga-lbb bg-${lbState.bg}${lbState.zoom?' zoom':''}">${u?`<img src="${u}" alt="" onload="const d=document.getElementById('gaLbDim');if(d)d.textContent=this.naturalWidth+'×'+this.naturalHeight+'${sz?' · '+sz:''}';">`:'<span class="note">加载高清原图中…</span>'}</div>`;
}
GA.openLightbox=id=>{lbState={id:+id,zoom:false,bg:((GA.files[id]||{}).deliverable_key==='cutout'||String((GA.files[id]||{}).name||'').includes('transparent'))?'chk':'dark',busy:false};renderLightbox();};
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&lbState.id)A.gaLbClose();});
GA.upload=async file=>{const fd=new FormData();fd.append('file',file);const r=await fetch(`${SAPI.API}/agent/files`,{method:'POST',headers:{Authorization:'Bearer '+B.tok},body:fd});
  const j=await r.json().catch(()=>({}));if(!r.ok)throw new Error(j.detail||('上传失败：'+file.name));GA.files[j.id]=j;return j;};
/* 流式：POST 后逐段读取 Server-Sent Events（只走本人这次请求，不经过公共推送） */
GA.stream=async(path,body,on)=>{
  const ctl=new AbortController();GA.ctl=ctl;
  const r=await fetch(SAPI.API+path,{method:'POST',headers:{'content-type':'application/json',Authorization:'Bearer '+B.tok},body:JSON.stringify(body||{}),signal:ctl.signal});
  if(!r.ok){const j=await r.json().catch(()=>({}));throw new Error(j.detail||('HTTP '+r.status));}
  const rd=r.body.getReader(),dec=new TextDecoder();let buf='';
  for(;;){const {value,done}=await rd.read();if(done)break;buf+=dec.decode(value,{stream:true});let i;
    while((i=buf.indexOf('\n\n'))>=0){const line=buf.slice(0,i).trim();buf=buf.slice(i+2);if(line.startsWith('data:'))on(JSON.parse(line.slice(5)));}}
};

GA.loadConvs=async()=>{try{GA.convs=await api('/agent/conversations?search='+encodeURIComponent(GA.search));}catch(e){GA.err=e.message;}GA.render();};
GA.loadConv=async id=>{try{const d=await api(`/agent/conversations/${id}`);if(!GA.conv||GA.conv.conversation.id!==id){GA.stick=true;GA.stickUntil=Date.now()+4000;}GA.conv=d;d.files.forEach(f=>GA.files[f.id]=f);
  for(const m of d.messages)if(m.task_id&&!GA.tasks[m.task_id])GA.loadTask(m.task_id);}catch(e){GA.err=e.message;GA.conv=null;}GA.render();};
GA.loadTask=async id=>{try{const d=await api(`/agent/tasks/${id}`);GA.tasks[id]=d;d.files.forEach(f=>GA.files[f.id]=f);}catch(e){GA.tasks[id]={error:e.message};}GA.render();};
GA.loadCaps=async()=>{try{GA.caps=await api('/agent/capabilities');}catch(e){GA.err=e.message;}GA.render();};

function toHash(){if(!GA.open){if(location.hash.startsWith('#ga'))history.replaceState(null,'',location.pathname+location.search);return;}
  const h='#ga/'+(GA.view==='task'&&GA.taskId?'task/'+GA.taskId:GA.view==='caps'?'caps':GA.convId?'conv/'+GA.convId:'chat');if(location.hash!==h)history.replaceState(null,'',h);}
function fromHash(){const m=location.hash.match(/^#ga\/(\w+)(?:\/(\d+))?/);if(!m)return false;GA.open=true;
  if(m[1]==='task'){GA.view='task';GA.taskId=+m[2];}else if(m[1]==='caps')GA.view='caps';else{GA.view='chat';GA.convId=+m[2]||null;}return true;}
let root=null;
function shell(){if(root)return root;root=document.createElement('div');root.id='gaw';root.hidden=true;
  root.innerHTML=`<div class="ga-wrap"><aside class="ga-side"></aside><section class="ga-body"><div class="ag-top gc-top"><button class="gc-ib" data-act="gaSide" title="显示 / 隐藏侧栏" aria-label="侧栏"></button>
    <b class="gc-brand">GPT Agent</b><span class="gc-title" data-notr></span><span class="sp"></span><span class="ag-err bad"></span><button class="gc-ib" data-act="gaClose" title="关闭" aria-label="关闭">✕</button></div>
    <section class="ga-main"></section></section></div>`;
  document.body.append(root);
  root.addEventListener('dragover',e=>{if(GA.view==='chat'){e.preventDefault();root.classList.add('drop');}});
  root.addEventListener('dragleave',e=>{if(e.target===root||!root.contains(e.relatedTarget))root.classList.remove('drop');});
  root.addEventListener('drop',e=>{e.preventDefault();root.classList.remove('drop');GA.addFiles([...e.dataTransfer.files]);});
  return root;}
GA.render=()=>{
  ensureBtn();const r=shell();r.hidden=!GA.open;toHash();if(!GA.open)return;
  if(AG.open){AG.open=false;AG.render();}if(window.RC&&RC.open){RC.open=false;RC.render();}
  r.classList.toggle('noside',!GA.side);
  const sb=r.querySelector('[data-act=gaSide]');if(GA.icons&&!sb.innerHTML)sb.innerHTML=GA.icons.side;
  const cv=GA.conv&&GA.conv.conversation&&GA.conv.conversation.id===GA.convId?GA.conv.conversation.title:'';
  setText(r.querySelector('.gc-title'),GA.view==='task'?(GA.taskId?`任务 #${GA.taskId}`:'任务'):GA.view==='caps'?'能力与设置':cv&&cv!=='新对话'?cv:'');
  setText(r.querySelector('.ag-err'),GA.err||'');
  AG.blocks(r.querySelector('.ga-side'),GA.viewSide?GA.viewSide():[]);
  const fn={chat:GA.viewChat,task:GA.viewTask,caps:GA.viewCaps}[GA.view];AG.blocks(r.querySelector('.ga-main'),fn?fn():[]);
  if(GA.afterRender)GA.afterRender();
};
function ensureBtn(){let b=document.getElementById('bGa');if(b||!B.tok)return;b=document.createElement('button');b.id='bGa';b.dataset.act='gaOpen';b.textContent='GPT Agent';
  const nav=document.getElementById('scenes');nav.parentNode.insertBefore(b,nav.nextSibling);}
GA.openAt=(view,id)=>{GA.open=true;GA.view=view||'chat';if(view==='task')GA.taskId=+id;if(view==='chat'&&id)GA.convId=+id;if(S.modal)closeModal();
  GA.render();GA.loadConvs();if(GA.view==='chat'&&GA.convId)GA.loadConv(GA.convId);if(GA.view==='task')GA.loadTask(GA.taskId);if(GA.view==='caps')GA.loadCaps();};
/* 运行中的任务每 2 秒刷新一次（任务在后台执行，关掉页面也不受影响） */
setInterval(()=>{if(!GA.open)return;Object.entries(GA.tasks).forEach(([id,d])=>{if(d&&d.task&&['queued','running'].includes(d.task.status))GA.loadTask(+id);});},2000);
Object.assign(A,{
  gaOpen(v){const [view,id]=String(v||'chat').split(':');GA.openAt(view,id);},
  gaClose(){GA.open=false;GA.render();},
  gaSide(){GA.side=!GA.side;GA.render();},
  gaView(v){GA.view=v;if(v==='caps')GA.loadCaps();if(v==='task'&&GA.taskId)GA.loadTask(GA.taskId);GA.render();},
  gaTask(id){GA.openAt('task',id);},
  gaImgOpen(id){GA.openLightbox(+id);},
  gaLbClose(){lbState.id=null;renderLightbox();},
  gaLbZoom(){lbState.zoom=!lbState.zoom;renderLightbox();},
  gaLbBg(){const ord=['chk','dark','white'];lbState.bg=ord[(ord.indexOf(lbState.bg)+1)%ord.length];renderLightbox();},
  async gaUpscale(id){if(lbState.busy)return;lbState.busy=true;if(lbState.id)renderLightbox();toast('正在调用 GPT Image 2.6 进行 3K 超清放大…');
    try{const r=await api(`/agent/files/${id}/upscale`,{method:'POST'});const nf=r.file;GA.files[nf.id]=nf;await GA.fileUrl(nf.id);
      toast(`超清放大完成：${nf.meta_json&&nf.meta_json.width||''}×${nf.meta_json&&nf.meta_json.height||''}`);lbState.busy=false;GA.openLightbox(nf.id);GA.render();if(SAPI.syncCanvasFromReal)SAPI.syncCanvasFromReal();}
    catch(e){lbState.busy=false;if(lbState.id)renderLightbox();toast('放大失败：'+e.message);}}
});
const agOpenAt=AG.openAt;AG.openAt=(...a)=>{if(GA.open){GA.open=false;GA.render();}return agOpenAt(...a);};
window.addEventListener('hashchange',()=>{if(B.tok&&fromHash())GA.openAt(GA.view,GA.view==='task'?GA.taskId:GA.convId);});
function boot(){if(!B.tok){setTimeout(boot,800);return;}ensureBtn();if(fromHash())GA.openAt(GA.view,GA.view==='task'?GA.taskId:GA.convId);}
setTimeout(boot,500);
})();
