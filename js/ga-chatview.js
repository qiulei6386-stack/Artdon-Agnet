/* Soulighting AI Workflow Center · js/ga-chatview.js — GPT Agent 对话界面的显示部分：左侧栏（新对话 / 搜索 / 任务 / 能力 / 按日期分组的历史）、消息（右侧气泡 + 左侧全宽回复）、图片结果大图显示 */
'use strict';
(function(){
const SAPI=window.__slApi,GA=window.GA;if(!SAPI||!GA)return;
const {B}=SAPI;
const sv=p=>`<svg viewBox="0 0 24 24" aria-hidden="true">${p}</svg>`;
const I=GA.icons={
  side:sv('<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M9 4v16"/>'),
  neu:sv('<path d="M12 20h8M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>'),
  search:sv('<circle cx="11" cy="11" r="6.5"/><path d="m20 20-4.2-4.2"/>'),
  task:sv('<path d="M9 6h11M9 12h11M9 18h11"/><path d="m3.5 6 1.2 1.2L7 5M3.5 12l1.2 1.2L7 11M3.5 18l1.2 1.2L7 17"/>'),
  caps:sv('<path d="M4 7h10M18 7h2M4 17h4M12 17h8"/><circle cx="16" cy="7" r="2"/><circle cx="10" cy="17" r="2"/>'),
  copy:sv('<rect x="8" y="8" width="12" height="12" rx="2.5"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>'),
  regen:sv('<path d="M20 12a8 8 0 1 1-2.3-5.6M20 4v5h-5"/>'),
  dl:sv('<path d="M12 4v11m0 0-4.5-4.5M12 15l4.5-4.5M5 19h14"/>'),
  edit:sv('<path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>'),
  plus:sv('<path d="M12 5v14M5 12h14"/>'),
  up:sv('<path d="M12 19V5m0 0-6 6m6-6 6 6"/>'),
  stop:'<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="7" y="7" width="10" height="10" rx="1.5" fill="currentColor" stroke="none"/></svg>',
  img:sv('<rect x="3" y="4" width="18" height="16" rx="3"/><circle cx="9" cy="10" r="1.8"/><path d="m4 18 5-5 4 4 3-3 4 4"/>'),
  zoom:sv('<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>'),
  hd:sv('<path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M5.6 18.4l2.1-2.1M16.3 7.7l2.1-2.1"/>'),
  x:sv('<path d="m6 6 12 12M18 6 6 18"/>'),
  trash:sv('<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>')
};
const ib=(icon,act,v,tip)=>`<button class="gc-ib" data-act="${act}"${v!=null?` data-v="${esc(String(v))}"`:''} title="${esc(tip)}" aria-label="${esc(tip)}">${icon}</button>`;
GA.ib=ib;

/* —— 左侧栏 —— */
const dayKey=iso=>{try{return new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'}).format(new Date(iso));}catch(_){return '';}};
function group(iso){const d=dayKey(iso),now=Date.now(),t=dayKey(new Date(now).toISOString()),y=dayKey(new Date(now-864e5).toISOString());
  if(d===t)return '今天';if(d===y)return '昨天';const age=(now-new Date(iso).getTime())/864e5;return age<7?'7 天内':age<30?'30 天内':'更早';}
GA.viewSide=()=>{
  const me=B.me||{},name=me.display_name||me.username||'';
  const groups=[];GA.convs.forEach(c=>{const g=group(c.updated_at);let last=groups[groups.length-1];if(!last||last.g!==g)groups.push(last={g,items:[]});last.items.push(c);});
  const list=groups.map(x=>`<h6>${x.g}</h6>`+x.items.map(c=>`<div class="gc-ci${c.id===GA.convId&&GA.view==='chat'?' on':''}"><button class="gc-cl" data-act="gaConv" data-v="${c.id}" data-notr>${esc(c.title)}</button>
    <span class="gc-ops">${ib(I.edit,'gaRename',c.id,'重命名')}${ib(I.trash,'gaDel',c.id,'删除')}</span></div>`).join('')).join('');
  return [['s-top',`<div class="gc-nav"><button class="gc-row" data-act="gaNew">${I.neu}<span>新对话</span></button>
      <label class="gc-row gc-search">${I.search}<input id="gaSearch" type="search" placeholder="搜索对话" value="${esc(GA.search)}"></label>
      <button class="gc-row${GA.view==='task'?' on':''}" data-act="gaView" data-v="task">${I.task}<span>任务</span></button>
      <button class="gc-row${GA.view==='caps'?' on':''}" data-act="gaView" data-v="caps">${I.caps}<span>能力与设置</span></button></div>`],
    ['s-list',`<div class="gc-hist">${list||'<div class="gc-empty">还没有对话</div>'}</div>`],
    ['s-foot',name?`<div class="gc-me"><span class="gc-av">${esc(name.slice(0,1).toUpperCase())}</span><b data-notr>${esc(name)}</b></div>`:'']];
};

/* —— 消息 —— */
const KIND={chat:'普通聊天',web_search:'联网检索',writing:'写作',task:'工具任务',sample:'本地测试模型'};
function fileChip(id){const f=GA.files[id]||{name:'#'+id,mime:''};
  return f.mime&&f.mime.startsWith('image/')?`<button class="gc-uimg" data-act="gaImgOpen" data-v="${id}">${GA.img(id)}</button>`:`<span class="gc-file"><b>📄</b><small data-notr>${esc(f.name)}</small></span>`;}
const isImg=id=>((GA.files[id]||{}).mime||'').startsWith('image/');
function bigImg(fid,key){
  return `<figure class="gc-img${key==='cutout'?' ga-chk':''}"><button class="gc-imgb" data-act="gaImgOpen" data-v="${fid}" title="点击查看大图">${GA.img(fid)}</button>
    <figcaption>${ib(I.dl,'gaDl',fid,'下载')}${ib(I.zoom,'gaImgOpen',fid,'查看大图')}${ib(I.hd,'gaUpscale',fid,'AI 超清放大 (3K)')}</figcaption></figure>`;}
GA.taskInChat=id=>{
  const d=GA.tasks[id];if(!d)return '<div class="gc-tk mut">读取任务…</div>';if(d.error)return `<div class="gc-tk bad">${esc(d.error)}</div>`;
  const t=d.task,res=t.result_json||{},live=['queued','running'].includes(t.status),dl=res.deliverables||[];
  const imgs=[],rest=[];dl.forEach(x=>{const f=(x.file_ids||[]).filter(isImg);if(f.length&&x.status==='ok')f.forEach(fid=>imgs.push(bigImg(fid,x.key)));else rest.push(x);});
  const gen=d.steps.some(s=>s.tool==='generate_image'),gs=d.steps.find(s=>s.tool==='generate_image');
  const prompt=gs&&gs.output_json&&gs.output_json.prompt;
  const wait=live&&gen&&!imgs.length?'<div class="gc-imgwait"><span>正在创建图片…</span></div>':'';
  const steps=d.steps.filter(s=>s.tool!=='check_deliverables').map(s=>`<span class="gc-step s-${s.status}">${esc((GA.TOOLS||{})[s.tool]||s.tool)}</span>`).join('');
  return `${imgs.length?`<div class="gc-imgs">${imgs.join('')}</div>`:wait}${prompt?`<details class="gc-prompt"><summary>画面描述</summary><div data-notr>${esc(prompt)}</div></details>`:''}
    ${rest.length?GA.deliverables(t,rest):''}${res.gaps&&res.gaps.length?`<div class="note bad">待办：${res.gaps.map(esc).join('；')}</div>`:''}
    <div class="gc-tk">${GA.tst(t.status)}<span class="gc-steps">${steps}</span><button class="gc-link" data-act="gaTask" data-v="${t.id}">任务 #${t.id} 详情</button></div>`;
};
GA.msgView=m=>{
  if(m.role==='user')return `<div class="gc-m u">${(m.file_ids||[]).length?`<div class="gc-ufiles">${m.file_ids.map(fileChip).join('')}</div>`:''}
    ${m.content?`<div class="gc-ub">${esc(m.content).replace(/\n/g,'<br>')}</div>`:''}
    <div class="gc-act">${m.mode&&m.mode!=='auto'?`<span class="gc-modet">${esc(m.mode)}</span>`:''}${m.id>0?ib(I.copy,'gaCopy',m.id,'复制')+ib(I.edit,'gaEdit',m.id,'编辑'):''}</div></div>`;
  const live=m.status==='streaming';let src=KIND[m.source_kind]||'';
  let note=m.model_note?(m.model_note.startsWith(src)?m.model_note.slice(src.length).replace(/^\s*·\s*/,''):m.model_note):'';
  if(/^(GPT 对话|AI 生成图片)/.test(note))src='';  /* 新的对话说明已经写明来源与模型 */
  const cites=(m.citations_json||[]).map((c,i)=>`<a href="${esc(c.url)}" target="_blank" rel="noopener" data-notr><b>${i+1}</b>${esc(c.title||c.url)}</a>`).join('');
  const body=m.task_id&&m.status==='task'?'':GA.md(m.content);
  return `<div class="gc-m a">${src||note?`<div class="gc-src">${esc(src)}${note?` · ${esc(note)}`:''}</div>`:''}
    <div class="gc-ab">${body||(live?'<span class="gc-dot"></span>':'')}${cites?`<div class="gc-cites"><small>来源（查询于 ${esc(GA.when(m.created_at))}）</small>${cites}</div>`:''}${m.task_id?GA.taskInChat(m.task_id):''}
    ${m.status==='failed'?'<div class="bad">未完成</div>':m.status==='stopped'?'<div class="mut">已停止</div>':''}</div>
    ${live?'':`<div class="gc-act">${ib(I.copy,'gaCopy',m.id,'复制')}${ib(I.regen,'gaRegen',m.id,'重新生成')}${ib(I.dl,'gaDlText',m.id,'下载文字')}${m.variant>1?`<small class="mut">第 ${m.variant} 版</small>`:''}</div>`}</div>`;
};
})();
