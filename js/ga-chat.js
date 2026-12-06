/* Soulighting AI Workflow Center · js/ga-chat.js — 会话侧栏、消息流（来源标识与引用）、输入区（粘贴 / 拖入 / 选择文件、快捷方式）、流式回复与停止 */
'use strict';
(function(){
const SAPI=window.__slApi,GA=window.GA;if(!SAPI||!GA)return;
const {api}=SAPI;
const MODES=[['auto','自动'],['去背','去背'],['润色','润色'],['沟通','沟通'],['查资料','查资料'],['读文件','读文件']];
const KIND={chat:['普通聊天','u'],web_search:['联网检索','m'],writing:['写作','i'],task:['工具任务','f'],sample:['本地测试模型','u']};
const md=t=>esc(t).replace(/\n/g,'<br>');

GA.viewSide=()=>[['s-top',`<div class="ga-st"><button class="pri" data-act="gaNew">＋ 新对话</button><input id="gaSearch" type="search" placeholder="搜索会话" value="${esc(GA.search)}"></div>`],
  ['s-list','<div class="ga-cl">'+(GA.convs.map(c=>`<div class="ga-ci${c.id===GA.convId?' on':''}"><button data-act="gaConv" data-v="${c.id}"><b data-notr>${esc(c.title)}</b><small>${esc(GA.when(c.updated_at))}</small></button>
    <span class="ga-ops"><button class="ghost sm" data-act="gaRename" data-v="${c.id}" title="重命名">✎</button><button class="ghost sm" data-act="gaDel" data-v="${c.id}" title="删除">🗑</button></span></div>`).join('')||'<div class="note">还没有会话</div>')+'</div>']];

function fileChip(id){const f=GA.files[id]||{name:'#'+id,mime:''};
  return f.mime&&f.mime.startsWith('image/')?`<span class="ga-fc img">${GA.img(id)}<small data-notr>${esc(f.name)}</small></span>`:`<span class="ga-fc"><b>📄</b><small data-notr>${esc(f.name)}</small></span>`;}
function taskCard(id){
  const d=GA.tasks[id];if(!d)return `<div class="ga-task note">读取任务 #${id}…</div>`;if(d.error)return `<div class="ga-task bad">${esc(d.error)}</div>`;
  const t=d.task,res=t.result_json||{},live=['queued','running'].includes(t.status);
  const steps=d.steps.map(s=>`<span class="ga-step s-${s.status}" title="${esc((s.output_json||{}).note||s.error||'')}">${esc((GA.TOOLS||{})[s.tool]||s.tool)}</span>`).join('');
  return `<div class="ga-task"><div class="ag-h"><b>任务 #${t.id}</b>${GA.tst(t.status)}<small class="mut">${esc(t.planner||'')}</small><span class="sp"></span>${btn('详情 / 时间线','gaTask',t.id)}</div>
    <div class="ga-steps">${steps}</div>${live?'<div class="hero h-run" style="margin:6px 0 0;padding:6px 10px"><div class="hd">后台执行中：可以关掉页面，回来再看</div><div class="hbar"><i></i></div></div>':''}
    ${(res.deliverables||[]).length?GA.deliverables(t,res.deliverables):''}${res.gaps&&res.gaps.length?`<div class="note bad">待办：${res.gaps.map(esc).join('；')}</div>`:''}</div>`;
}
function msgView(m){
  if(m.role==='user')return `<div class="ga-m u"><div class="ga-b">${md(m.content)}${(m.file_ids||[]).length?`<div class="ga-fs">${m.file_ids.map(fileChip).join('')}</div>`:''}
    ${m.edited_from?'<small class="mut">（编辑后的新一轮）</small>':''}</div><div class="ga-act">${m.mode!=='auto'?tag('u',esc(m.mode)):''}<button class="ghost sm" data-act="gaEdit" data-v="${m.id}">编辑</button></div></div>`;
  const k=KIND[m.source_kind]||KIND.chat,live=m.status==='streaming';
  const cites=(m.citations_json||[]).map((c,i)=>`<li><a href="${esc(c.url)}" target="_blank" rel="noopener" data-notr>[${i+1}] ${esc(c.title||c.url)}</a></li>`).join('');
  return `<div class="ga-m a"><div class="ga-b">${m.model_note?`<div class="ga-src">${tag(k[1],k[0])} <small class="mut">${esc(m.model_note.startsWith(k[0])?m.model_note.slice(k[0].length).replace(/^\s*·\s*/,''):m.model_note)}</small></div>`:''}${md(m.content)||(live?'<span class="ga-typing">…</span>':'')}
    ${cites?`<div class="ga-cites"><small class="mut">引用来源（查询于 ${esc(GA.when(m.created_at))}）</small><ol>${cites}</ol></div>`:''}${m.task_id?taskCard(m.task_id):''}
    ${m.status==='failed'?'<div class="bad">未完成</div>':m.status==='stopped'?'<div class="mut">已停止</div>':''}</div>
    <div class="ga-act">${live?btn('停止','gaStop',m.id):`<button class="ghost sm" data-act="gaCopy" data-v="${m.id}">复制</button><button class="ghost sm" data-act="gaRegen" data-v="${m.id}">重新生成</button><button class="ghost sm" data-act="gaDlText" data-v="${m.id}">下载</button>`}${m.variant>1?`<small class="mut">第 ${m.variant} 版</small>`:''}</div></div>`;
}
GA.viewChat=()=>{
  const c=GA.conv&&GA.conv.conversation.id===GA.convId?GA.conv:null,msgs=c?c.messages:[];
  const live=msgs.filter(m=>!m.superseded),old=msgs.filter(m=>m.superseded);
  const refs=c&&(c.conversation.refs_json||[]).length?`<div class="ga-refs">本次引用：${c.conversation.refs_json.map((r,i)=>`<span class="ag-chip">${esc(r.label)} <button class="ghost sm" data-act="gaRefDel" data-v="${i}">✕</button></span>`).join('')}</div>`:'';
  const intro=`<div class="ga-intro"><b>可以直接说需求</b>，也可以选快捷方式：去背（透明 PNG + 白底版）、润色（锁定型号与数字）、沟通（邮件 / 简短消息 / 内部说明）、查资料（联网并附出处）、读文件（PDF、DOCX、XLSX、CSV、图片）。
    <br><small class="mut">回复会标明来自普通聊天、联网检索、写作还是工具任务；发信、发消息和写 CRM 都不会自动执行。</small>
    ${GA.samplesBtn||''}</div>`;
  return [['refs',refs],['msgs',`<div class="ga-msgs" id="gaMsgs">${live.length?live.map(msgView).join(''):intro}${old.length?`<details class="fold"><summary>编辑前的版本（${old.length} 条）</summary>${old.map(msgView).join('')}</details>`:''}</div>`],
    ['att',`<div class="ga-att">${GA.attach.map((f,i)=>`<span class="ga-fc">${f.mime&&f.mime.startsWith('image/')?GA.img(f.id):'📄'}<small data-notr>${esc(f.name)}</small><button class="ghost sm" data-act="gaUnattach" data-v="${i}">✕</button></span>`).join('')}</div>`],
    ['modes',`<div class="ga-modes">${MODES.map(([k,l])=>`<button class="${GA.mode===k?'on':''}" data-act="gaMode" data-v="${k}">${l}</button>`).join('')}<span class="sp"></span><small class="mut">可粘贴图片、拖入文件</small></div>`],
    ['comp',`<div class="ga-comp"><button class="ghost" data-act="gaPick" title="选择文件">📎</button><textarea id="gaInput" rows="2" placeholder="例如：去掉背景，再做一个白底版；或：把这份方案润色成给酒店业主的英文版"></textarea>
      <button class="pri" id="gaSend" data-act="gaSend">发送</button><input type="file" id="gaFile" multiple hidden accept=".pdf,.docx,.txt,.csv,.xlsx,.jpg,.jpeg,.png,.webp"></div>`]];
};
GA.afterRender=()=>{const el=document.getElementById('gaMsgs');if(el&&GA.stick){el.scrollTop=el.scrollHeight;GA.stick=false;}};
GA.addFiles=async list=>{for(const f of list){try{GA.attach.push(await GA.upload(f));GA.render();}catch(e){toast(e.message);}}};
async function ensureConv(){if(GA.convId)return GA.convId;const c=await api('/agent/conversations',{method:'POST',json:{title:'新对话'}});GA.convId=c.id;await GA.loadConv(c.id);return c.id;}
async function run(path,body,tempUser){
  const c=GA.conv;const temp={id:-1,role:'assistant',content:'',status:'streaming',citations_json:[],variant:1};
  if(tempUser)c.messages.push(tempUser);c.messages.push(temp);GA.stick=true;GA.render();
  try{await GA.stream(path,body,ev=>{if(ev.type==='ids')temp.id=ev.assistant_id;else if(ev.type==='delta'){temp.content+=ev.text;GA.stick=true;GA.render();}
      else if(ev.type==='status'){temp.model_note=ev.text;GA.render();}else if(ev.type==='done'){temp.status=ev.status;if(ev.task_id)GA.loadTask(ev.task_id);}});}
  catch(e){if(e.name!=='AbortError')toast(e.message);}
  await GA.loadConv(GA.convId);GA.loadConvs();
}
document.addEventListener('input',e=>{if(e.target.id==='gaSearch'){GA.search=e.target.value;clearTimeout(GA.st);GA.st=setTimeout(GA.loadConvs,300);}});
document.addEventListener('keydown',e=>{if(e.target.id==='gaInput'&&e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();A.gaSend();}});
document.addEventListener('paste',e=>{if(e.target.id!=='gaInput')return;const imgs=[...(e.clipboardData||{}).files||[]].filter(f=>f.type.startsWith('image/'));if(imgs.length){e.preventDefault();GA.addFiles(imgs);}});
document.addEventListener('change',e=>{if(e.target.id==='gaFile'){GA.addFiles([...e.target.files]);e.target.value='';}});
const msgOf=id=>(GA.conv.messages||[]).find(m=>m.id===+id);
Object.assign(A,{
  async gaNew(){GA.convId=null;GA.conv=null;GA.attach=[];GA.view='chat';GA.render();},
  gaConv(id){GA.convId=+id;GA.view='chat';GA.attach=[];GA.loadConv(+id);GA.stick=true;},
  async gaRename(id){const c=GA.convs.find(x=>x.id===+id);const t=prompt('新名称',c?c.title:'');if(!t)return;await api(`/agent/conversations/${id}`,{method:'PATCH',json:{title:t}});GA.loadConvs();},
  async gaDel(id){if(!confirm('删除这个会话？（只影响你自己的会话）'))return;await api(`/agent/conversations/${id}`,{method:'DELETE'});if(GA.convId===+id){GA.convId=null;GA.conv=null;}GA.loadConvs();},
  gaMode(v){GA.mode=v;GA.render();},
  gaPick(){document.getElementById('gaFile').click();},
  gaUnattach(i){GA.attach.splice(+i,1);GA.render();},
  async gaSend(){
    const el=document.getElementById('gaInput'),text=el.value.trim();if(!text&&!GA.attach.length)return;if(GA.busy)return;GA.busy=true;
    try{const cid=await ensureConv();const files=GA.attach.map(f=>f.id);el.value='';GA.attach=[];
      await run(`/agent/conversations/${cid}/messages`,{content:text,mode:GA.mode,file_ids:files},{id:-2,role:'user',content:text,file_ids:files,mode:GA.mode});}
    finally{GA.busy=false;}
  },
  async gaStop(id){if(GA.ctl)GA.ctl.abort();if(+id>0)await api(`/agent/messages/${id}/stop`,{method:'POST'}).catch(()=>{});GA.loadConv(GA.convId);},
  async gaRegen(id){await run(`/agent/messages/${id}/regenerate`,{});},
  async gaEdit(id){const m=msgOf(id);const t=prompt('修改这条消息（会生成新一轮回复，旧的一轮保留在「编辑前的版本」）',m.content);if(t==null)return;
    await run(`/agent/messages/${id}/edit`,{content:t,mode:m.mode,file_ids:m.file_ids||[]});},
  gaCopy(id){const m=msgOf(id);navigator.clipboard.writeText(m.content).then(()=>toast('已复制'),()=>toast('复制失败，请手动选择文字'));},
  gaDlText(id){const m=msgOf(id);const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([m.content],{type:'text/plain'}));a.download=`reply-${id}.txt`;a.click();},
  async gaRefDel(i){const c=GA.conv.conversation;const refs=(c.refs_json||[]).filter((_,k)=>k!==+i);await api(`/agent/conversations/${c.id}`,{method:'PATCH',json:{refs}});GA.loadConv(c.id);}
});
})();
