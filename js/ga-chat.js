/* Soulighting AI Workflow Center · js/ga-chat.js — GPT Agent 对话：消息流、空白页欢迎区、圆角输入框（＋ 菜单：上传 / 生成图片 / 去背 / 润色 / 沟通 / 查资料 / 读文件）、流式回复与停止 */
'use strict';
(function(){
const SAPI=window.__slApi,GA=window.GA;if(!SAPI||!GA)return;
const {api}=SAPI;
const TOOLS=[['生图','生成图片','根据描述生成一张新图'],['去背','去掉背景','透明 PNG + 白底版'],['润色','润色','锁定型号与数字，只改表达'],
  ['沟通','客户沟通','邮件 / 简短消息 / 内部说明'],['查资料','查资料','联网检索并附出处'],['读文件','读文件','PDF、Word、Excel、图片']];
const HINT={auto:'有问题，尽管问',生图:'描述你想要的图片，例如：现代暖棕风大平层客厅，软装齐全，暖色灯光',去背:'上传产品照片，说明要透明图还是白底图',
  润色:'粘贴要润色的文字，或上传方案文件',沟通:'说明要和客户沟通什么',查资料:'想查什么？会联网检索并附出处',读文件:'上传文件，说明要提取什么'};
const SUG=[['生图','🖼','生成一张效果图'],['去背','✂️','去掉产品图背景'],['润色','✍️','润色一段英文'],['查资料','🔎','查一下最新资料']];
const I=GA.icons;
GA.tm=false;
function bar(){
  const t=TOOLS.find(x=>x[0]===GA.mode),live=GA.live!=null;
  const menu=GA.tm?`<div class="gc-menu" role="menu"><button data-act="gaPick">${I.plus}<span><b>添加照片和文件</b><small>也可以粘贴图片或拖进来</small></span></button><hr>
    ${TOOLS.map(([k,l,d])=>`<button class="${GA.mode===k?'on':''}" data-act="gaMode" data-v="${k}">${k==='生图'?I.img:'<i class="gc-mi">'+l.slice(0,1)+'</i>'}<span><b>${l}</b><small>${d}</small></span></button>`).join('')}</div>`:'';
  return `<div class="gc-bar"><span class="gc-plusw"><button class="gc-ib gc-plus${GA.tm?' on':''}" data-act="gaTools" title="添加文件和工具" aria-label="添加文件和工具">${I.plus}</button>${menu}</span>
    ${t?`<span class="gc-chip">${t[0]==='生图'?I.img:''}${t[1]}<button class="gc-ib" data-act="gaMode" data-v="auto" title="取消" aria-label="取消">${I.x}</button></span>`:''}<span class="sp"></span>
    ${live?`<button class="gc-send stop" data-act="gaStop" data-v="${GA.live}" title="停止" aria-label="停止">${I.stop}</button>`:`<button class="gc-send" id="gaSend" data-act="gaSend" title="发送（Enter）" aria-label="发送">${I.up}</button>`}
    <input type="file" id="gaFile" multiple hidden accept=".pdf,.docx,.txt,.csv,.xlsx,.jpg,.jpeg,.png,.webp"></div>`;
}
GA.viewChat=()=>{
  const c=GA.conv&&GA.conv.conversation.id===GA.convId?GA.conv:null,msgs=c?c.messages:[];
  const live=msgs.filter(m=>!m.superseded),old=msgs.filter(m=>m.superseded);
  const refs=c&&(c.conversation.refs_json||[]).length?`<div class="gc-refs">本次引用：${c.conversation.refs_json.map((r,i)=>`<span class="ag-chip">${esc(r.label)} <button class="ghost sm" data-act="gaRefDel" data-v="${i}">✕</button></span>`).join('')}</div>`:'';
  const att=`<div class="gc-att">${GA.attach.map((f,i)=>`<span class="gc-file">${f.mime&&f.mime.startsWith('image/')?GA.img(f.id):'<b>📄</b>'}<small data-notr>${esc(f.name)}</small><button class="gc-ib" data-act="gaUnattach" data-v="${i}" aria-label="移除">${I.x}</button></span>`).join('')}</div>`;
  const comp=[['c-att',att],['c-in',`<textarea id="gaInput" rows="1" placeholder="${esc(HINT[GA.mode]||HINT.auto)}"></textarea>`],['c-bar',bar()],
    ['c-note','<div class="gc-note">GPT Agent 也可能会出错，重要信息请核实；发信、发消息和写 CRM 都不会自动执行。</div>']];
  if(!live.length)return [['hero',`<div class="gc-hero"><h1>今天想做点什么？</h1></div>`],...comp,
    ['sug',`<div class="gc-sug">${SUG.map(([k,e,l])=>`<button data-act="gaMode" data-v="${k}"><span>${e}</span>${l}</button>`).join('')}</div>${GA.samplesBtn||''}`]];
  return [['msgs',`<div class="gc-msgs" id="gaMsgs"><div class="gc-col">${refs}${live.map(GA.msgView).join('')}${old.length?`<details class="fold"><summary>编辑前的版本（${old.length} 条）</summary>${old.map(GA.msgView).join('')}</details>`:''}</div></div>`],...comp];
};
function grow(el){if(!el)return;el.style.height='auto';el.style.height=Math.min(el.scrollHeight,240)+'px';const s=document.getElementById('gaSend');if(s)s.classList.toggle('ready',!!el.value.trim()||GA.attach.length>0);}
GA.afterRender=()=>{
  const el=document.getElementById('gaMsgs');
  if(el&&(GA.stick||Date.now()<(GA.stickUntil||0))){const end=()=>{el.scrollTop=el.scrollHeight;};end();GA.stick=false;  /* 刚打开对话的几秒内，图片加载撑高后仍停在最新一条 */
    el.querySelectorAll('img').forEach(im=>{if(!im.complete&&!im._st){im._st=1;im.addEventListener('load',()=>{if(Date.now()<(GA.stickUntil||0))end();},{once:true});}});}
  if(el&&!el._sc){el._sc=1;el.addEventListener('wheel',()=>{GA.stickUntil=0;},{passive:true});el.addEventListener('touchmove',()=>{GA.stickUntil=0;},{passive:true});}
  const ta=document.getElementById('gaInput');if(ta){if(!ta.value&&GA.draft)ta.value=GA.draft;if(ta.placeholder!==(HINT[GA.mode]||HINT.auto))ta.placeholder=HINT[GA.mode]||HINT.auto;grow(ta);}
  const w=document.getElementById('gaw');if(w)w.classList.toggle('gc-empty-state',GA.view==='chat'&&!document.getElementById('gaMsgs'));
};
GA.addFiles=async list=>{for(const f of list){try{GA.attach.push(await GA.upload(f));GA.render();}catch(e){toast(e.message);}}};
async function ensureConv(){if(GA.convId)return GA.convId;const c=await api('/agent/conversations',{method:'POST',json:{title:'新对话'}});GA.convId=c.id;await GA.loadConv(c.id);return c.id;}
async function run(path,body,tempUser){
  const c=GA.conv;const temp={id:-1,role:'assistant',content:'',status:'streaming',citations_json:[],variant:1};
  if(tempUser)c.messages.push(tempUser);c.messages.push(temp);GA.live=-1;GA.stick=true;GA.render();
  try{await GA.stream(path,body,ev=>{if(ev.type==='ids'){temp.id=ev.assistant_id;GA.live=ev.assistant_id;}else if(ev.type==='delta'){temp.content+=ev.text;GA.stick=true;GA.render();}
      else if(ev.type==='status'){temp.model_note=ev.text;GA.render();}else if(ev.type==='done'){temp.status=ev.status;if(ev.task_id)GA.loadTask(ev.task_id);}});}
  catch(e){if(e.name!=='AbortError')toast(e.message);}
  GA.live=null;await GA.loadConv(GA.convId);GA.stick=true;GA.loadConvs();
}
document.addEventListener('input',e=>{if(e.target.id==='gaSearch'){GA.search=e.target.value;clearTimeout(GA.st);GA.st=setTimeout(GA.loadConvs,300);}
  if(e.target.id==='gaInput'){GA.draft=e.target.value;grow(e.target);}});
document.addEventListener('keydown',e=>{if(e.target.id==='gaInput'&&e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();A.gaSend();}});
document.addEventListener('paste',e=>{if(e.target.id!=='gaInput')return;const imgs=[...(e.clipboardData||{}).files||[]].filter(f=>f.type.startsWith('image/'));if(imgs.length){e.preventDefault();GA.addFiles(imgs);}});
document.addEventListener('change',e=>{if(e.target.id==='gaFile'){GA.addFiles([...e.target.files]);e.target.value='';}});
document.addEventListener('click',e=>{if(GA.tm&&!e.target.closest('.gc-plusw')){GA.tm=false;GA.render();}});
const msgOf=id=>(GA.conv.messages||[]).find(m=>m.id===+id);
const focus=()=>setTimeout(()=>{const t=document.getElementById('gaInput');if(t)t.focus();},30);
Object.assign(A,{
  async gaNew(){GA.convId=null;GA.conv=null;GA.attach=[];GA.mode='auto';GA.draft='';GA.view='chat';GA.render();focus();},
  gaConv(id){GA.convId=+id;GA.view='chat';GA.attach=[];GA.loadConv(+id);GA.stick=true;if(innerWidth<=760){GA.side=false;}},
  async gaRename(id){const c=GA.convs.find(x=>x.id===+id);const t=prompt('新名称',c?c.title:'');if(!t)return;await api(`/agent/conversations/${id}`,{method:'PATCH',json:{title:t}});GA.loadConvs();},
  async gaDel(id){if(!confirm('删除这个对话？（只影响你自己的对话）'))return;await api(`/agent/conversations/${id}`,{method:'DELETE'});if(GA.convId===+id){GA.convId=null;GA.conv=null;}GA.loadConvs();},
  gaTools(){GA.tm=!GA.tm;GA.render();},
  gaMode(v){GA.mode=GA.mode===v&&v!=='auto'?'auto':v;GA.tm=false;GA.render();if(v==='去背'&&GA.mode==='去背'&&!GA.attach.length)A.gaPick();else focus();},
  gaPick(){GA.tm=false;GA.render();const f=document.getElementById('gaFile');if(f)f.click();},
  gaUnattach(i){GA.attach.splice(+i,1);GA.render();},
  async gaSend(){
    const el=document.getElementById('gaInput'),text=el.value.trim();if(!text&&!GA.attach.length)return;if(GA.busy)return;GA.busy=true;
    try{const cid=await ensureConv();const files=GA.attach.map(f=>f.id),mode=GA.mode;el.value='';GA.draft='';GA.attach=[];grow(el);
      await run(`/agent/conversations/${cid}/messages`,{content:text,mode,file_ids:files},{id:-2,role:'user',content:text,file_ids:files,mode});}
    finally{GA.busy=false;GA.render();focus();}
  },
  async gaStop(id){if(GA.ctl)GA.ctl.abort();if(+id>0)await api(`/agent/messages/${id}/stop`,{method:'POST'}).catch(()=>{});GA.live=null;GA.loadConv(GA.convId);},
  async gaRegen(id){await run(`/agent/messages/${id}/regenerate`,{});},
  async gaEdit(id){const m=msgOf(id);const t=prompt('修改这条消息（会生成新一轮回复，旧的一轮保留在「编辑前的版本」）',m.content);if(t==null)return;
    await run(`/agent/messages/${id}/edit`,{content:t,mode:m.mode,file_ids:m.file_ids||[]});},
  gaCopy(id){const m=msgOf(id);navigator.clipboard.writeText(m.content).then(()=>toast('已复制'),()=>toast('复制失败，请手动选择文字'));},
  gaDlText(id){const m=msgOf(id);const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([m.content],{type:'text/plain'}));a.download=`reply-${id}.txt`;a.click();},
  async gaRefDel(i){const c=GA.conv.conversation;const refs=(c.refs_json||[]).filter((_,k)=>k!==+i);await api(`/agent/conversations/${c.id}`,{method:'PATCH',json:{refs}});GA.loadConv(c.id);}
});
})();
