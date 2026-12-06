/* Soulighting AI Workflow Center · js/ga-task.js — GPT Agent 任务详情（时间线、产物对比、下载、单项修改、只补缺失步骤、回传）与能力矩阵 */
'use strict';
(function(){
const SAPI=window.__slApi,GA=window.GA;if(!SAPI||!GA)return;
const {api}=SAPI;
GA.TOOLS={read_file:'读取文件',analyze_image:'分析图片',remove_background:'去背',white_background:'白底版',edit_image:'AI 改图',generate_image:'AI 生图',upscale_image:'超清放大',web_search:'联网检索',fetch_page:'读取网页',
  verify_specs:'核对参数',sheet_sum:'表格计算',write_text:'写稿',make_docx:'生成 DOCX',check_deliverables:'交付前检查'};
const DST={ok:['f','已交付'],pending:['i','待办'],running:['m','进行中'],queued:['m','排队中']};
const SST={done:'f',failed:'x',skipped:'u',running:'m',queued:'u',pending:'u',cancelled:'u'};
const texts={};
GA.text=id=>{if(texts[id]!=null)return texts[id];texts[id]='';GA.fileUrl(id).then(u=>fetch(u)).then(r=>r.text()).then(t=>{texts[id]=t;GA.render();}).catch(()=>{});return '';};
const isImg=f=>f&&f.mime&&f.mime.startsWith('image/'),isTxt=f=>f&&f.mime&&f.mime.startsWith('text/');
function fileView(t,fid,key){
  const f=GA.files[fid]||{name:'#'+fid};
  const dl=`<button class="ghost sm" data-act="gaDl" data-v="${fid}">⬇ 下载 ${esc(f.name)}${f.version>1?' · v'+f.version:''}</button>`;
  if(isImg(f)){const orig=f.parent_file_id;
    return `<div class="ga-cmp">${orig?`<figure><figcaption>原图（点击放大）</figcaption><button class="ga-imgbtn" data-act="gaImgOpen" data-v="${orig}" title="放大查看">${GA.img(orig)}</button></figure>`:''}<figure><figcaption>结果${f.mime==='image/png'&&key==='cutout'?'（棋盘格 = 透明 · 点击放大）':'（点击放大）'}</figcaption><button class="ga-imgbtn ${key==='cutout'?'ga-chk':''}" data-act="gaImgOpen" data-v="${fid}" title="放大查看高清原图">${GA.img(fid)}</button></figure></div>
      ${(f.meta_json||{}).check?`<small class="mut">${esc(chkLine(f.meta_json.check))}</small>`:''}<div class="ga-row"><button class="sm" data-act="gaImgOpen" data-v="${fid}">🔍 放大看高清</button><button class="sm" data-act="gaUpscale" data-v="${fid}">✨ 3K 超清放大</button>${dl}</div>`;}
  if(isTxt(f))return `<pre class="ga-pre" data-notr>${esc(GA.text(fid).slice(0,2400))}</pre><div>${dl}</div>`;
  return `<div>${dl}</div>`;
}
const chkLine=c=>c.ai_cutout?`AI 去背：透明 ${c.transparent_pct}% · ${c.width||''}×${c.height||''}${(c.problems||[]).length?' · 问题：'+c.problems.join('、'):''}`
  :`检查：透明 ${c.transparent_pct}% · 主体像素${c.subject_pixels_unchanged?'未改动':'有改动'} · 细线保留 ${c.dark_detail_kept_pct}%${c.enclosed_light_kept_pct!=null?' · 内部浅色保留 '+c.enclosed_light_kept_pct+'%':''}${(c.problems||[]).length?' · 问题：'+c.problems.join('、'):''}`;
GA.deliverables=(t,list,full)=>`<div class="ga-dl">${list.map(d=>{const s=DST[d.status]||['u',d.status];
  return `<div class="ga-di"><div class="ag-h"><b>${esc(d.label)}</b>${tag(s[0],s[1])}<span class="sp"></span>${full&&d.status==='ok'?`<button class="ghost sm" data-act="gaRevise" data-v="${t.id}:${d.key}">只改这一项</button>`:''}</div>
    ${d.note?`<small class="mut">${esc(d.note)}</small>`:''}${full?(d.file_ids||[]).map(fid=>fileView(t,fid,d.key)).join(''):`<div class="ga-fs">${(d.file_ids||[]).map(fid=>{const f=GA.files[fid]||{};return isImg(f)?`<div class="ga-imgcard"><button class="ga-imgbtn ${d.key==='cutout'?'ga-chk':''}" data-act="gaImgOpen" data-v="${fid}" title="点击放大查看高清原图">${GA.img(fid)}</button><div class="ga-imgmeta"><b data-notr>${esc(f.name||'图片 #'+fid)}</b><div class="ga-row"><button class="ghost sm" data-act="gaImgOpen" data-v="${fid}">🔍 放大</button><button class="ghost sm" data-act="gaUpscale" data-v="${fid}">✨ 3K超清</button><button class="sm pri" data-act="gaDl" data-v="${fid}">⬇ 下载</button></div></div></div>`:`<button class="ghost sm" data-act="gaDl" data-v="${fid}">📄 ${esc(f.name||'#'+fid)}</button>`;}).join('')}</div>`}</div>`;}).join('')}</div>`;

GA.viewTask=()=>{
  const d=GA.tasks[GA.taskId];
  if(!GA.taskId)return [['none',`<div class="ga-pad">${tasksList()}</div>`]];
  if(!d)return [['load','<div class="ga-pad note">读取中…</div>']];if(d.error)return [['err',`<div class="ga-pad bad">${esc(d.error)}</div>`]];
  const t=d.task,r=t.result_json||{},live=['queued','running'].includes(t.status),src=t.source_json||{};
  const head=`<div class="ga-pad"><div class="ag-h"><h3>任务 #${t.id}</h3>${GA.tst(t.status)}<span class="sp"></span>
      ${live?btn('停止','gaCancel',t.id):''}${['partial','failed'].includes(t.status)?btn('只补缺失的步骤','gaRetry',t.id,1):''}${t.status==='needs_input'?btn('补充资料','gaSupply',t.id,1):''}
      ${!live&&(r.deliverables||[]).some(x=>x.status==='ok')?btn('回传给来源','gaHandoff',t.id):''}</div>
    <div class="kv"><label>目标</label><div data-notr>${esc(t.goal)}</div></div>
    <div class="kv"><label>来源</label><div>${esc(src.label||src.kind||'—')}${src.lead_name?' · '+esc(src.lead_name):''}${(t.record_refs||[]).length?' · 引用 '+t.record_refs.map(x=>esc(x.label||x.type+'#'+x.id)).join('、'):''}</div></div>
    <div class="kv"><label>计划</label><div>${esc(t.planner||'')} · 工具调用 ${t.tool_calls} 次${t.question?' · <b class="bad">'+esc(t.question)+'</b>':''}</div></div>
    ${r.summary?`<div class="hero h-${t.status==='succeeded'?'done':t.status==='failed'?'failed':'wait'}"><div class="ht">${esc(r.summary)}</div></div>`:live?'<div class="hero h-run"><div class="ht">后台执行中</div><div class="hd">关掉页面或重启服务后会从未完成的步骤继续</div><div class="hbar"><i></i></div></div>':''}</div>`;
  const deliv=(r.deliverables||[]).length?`<div class="ga-pad"><h4>交付物</h4>${GA.deliverables(t,r.deliverables,true)}</div>`:'';
  const extra=`<div class="ga-pad">${(r.sources||[]).length?`<h4>来源</h4><ol class="ga-cites">${r.sources.map(s=>`<li><a href="${esc(s.url)}" target="_blank" rel="noopener" data-notr>${esc(s.title||s.url)}</a></li>`).join('')}</ol>`:''}
    ${(r.to_verify||[]).length?`<h4>待核实</h4><ul>${r.to_verify.map(x=>`<li>${esc(x)}</li>`).join('')}</ul>`:''}${(r.gaps||[]).length?`<h4>未完成</h4><ul class="bad">${r.gaps.map(x=>`<li>${esc(x)}</li>`).join('')}</ul>`:''}
    ${checks(d)}${(d.handoffs||[]).length?`<h4>已回传</h4><ul>${d.handoffs.map(h=>`<li>${esc((h.target_json||{}).label||'来源节点')} · ${h.file_ids.length} 个文件 · ${esc(GA.when(h.created_at))}</li>`).join('')}</ul>`:''}</div>`;
  const steps=`<div class="ga-pad"><h4>步骤</h4><div class="ga-sl">${d.steps.map(s=>`<div class="ga-sr"><span class="tag tg-${SST[s.status]||'u'}">${esc(s.status)}</span><b>${esc(GA.TOOLS[s.tool]||s.tool)}</b><small class="mut">${esc(s.key)}${s.attempt>1?' · 第 '+s.attempt+' 次':''}</small><span class="sp"></span><small>${esc((s.output_json||{}).note||s.error||'')}</small></div>`).join('')}</div></div>`;
  const tl=`<div class="ga-pad"><h4>时间线</h4><ul class="ga-tl">${d.events.map(e=>`<li class="k-${esc(e.kind)}"><small class="mut">${esc(GA.when(e.created_at))}</small> ${esc(e.message)}</li>`).join('')}</ul></div>`;
  return [['head-'+t.id,head],['deliv-'+t.id,deliv],['extra-'+t.id,extra],['steps-'+t.id,steps],['tl-'+t.id,tl]];
};
function checks(d){const s=d.steps.find(x=>x.tool==='check_deliverables'&&x.status==='done');const rep=s&&(s.output_json||{}).report;if(!rep||!rep.length)return '';
  return `<h4>交付前检查</h4><ul>${rep.map(i=>`<li>${i.ok?'✓':'✗'} <span data-notr>${esc(i.name)}</span>：${esc(i.detail)}</li>`).join('')}</ul>`;}
function tasksList(){const l=GA.taskList||[];if(!GA.taskList)GA.loadTasks();
  return `<h3>我的任务</h3>${l.length?`<div class="ga-sl">${l.map(t=>`<button class="ga-sr" data-act="gaTask" data-v="${t.id}">${GA.tst(t.status)}<b>#${t.id}</b><span data-notr>${esc(t.goal.slice(0,80))}</span><span class="sp"></span><small class="mut">${esc((t.source_json||{}).label||'')} · ${esc(GA.when(t.created_at))}</small></button>`).join('')}</div>`:'<div class="note">还没有任务</div>'}`;}
GA.loadTasks=async()=>{try{GA.taskList=await api('/agent/tasks');}catch(e){GA.taskList=[];GA.err=e.message;}GA.render();};

const MODE={real:['f','真实服务'],sample:['i','本地测试样例'],local:['m','本地算法'],unsupported:['u','本期不提供'],unavailable:['x','未安装 OCR 引擎']};
GA.viewCaps=()=>{const c=GA.caps;if(!c)return [['load','<div class="ga-pad note">读取中…</div>']];
  const rows=c.caps.map(x=>{const m=x.mode.startsWith('not_configured')?['x','未配置']:MODE[x.mode]||['u',x.mode];
    return `<tr><td><b>${esc(x.label)}</b><br><small class="mut">${esc(x.api)}</small></td><td>${tag(m[0],m[1])}${x.is_fallback?' '+tag('i','回退服务商'):''}</td>
      <td data-notr>${esc(x.provider||'—')}<br><small>${esc(x.model||'未设置模型')}</small></td><td>${x.has_key?'已配置':'<span class="bad">无</span>'}</td>
      <td>${tag(x.probe_status==='ok'?'f':x.probe_status==='untested'?'u':'x',{ok:'通过',untested:'未测试',failed:'失败',unsupported:'不支持',skipped:'未自动测试'}[x.probe_status]||x.probe_status)}<br><small class="mut">${esc(x.probe_detail||'')}</small></td>
      <td>${c.admin?`<button class="ghost sm" data-act="gaCapEdit" data-v="${x.cap}">设置</button><button class="ghost sm" data-act="gaProbe" data-v="${x.cap}">探测</button>`:''}</td></tr>`;}).join('');
  return [['caps',`<div class="ga-pad"><h3>能力矩阵</h3><p class="mut">每项能力单独配置、单独探测；模型名由管理员填写，不写死在代码里。密钥只在服务端使用。${c.samples?'<br><b>本地开发：未配置真实凭据的能力使用本地测试样例，结果会标明。</b>':''}</p>
    <table class="ga-cap"><thead><tr><th>能力</th><th>当前方式</th><th>服务商 / 模型</th><th>密钥</th><th>探测</th><th></th></tr></thead><tbody>${rows}</tbody></table>
    <p class="mut">语音：已列入矩阵，本期不提供。图片编辑 / 生成的探测会产生费用，需要手动点「探测」。</p></div>`],['prefs',prefs()]];};
function prefs(){const p=GA.prefs;if(!p){api('/agent/prefs').then(x=>{GA.prefs=x;GA.render();}).catch(()=>{});return '';}
  return `<div class="ga-pad"><h4>我的偏好（可选）</h4><label class="ga-chkl"><input type="checkbox" id="gaPrefOn" ${p.enabled?'checked':''}> 记住我的语气与语言偏好（只用于我自己的会话）</label>
    <div class="ga-row"><input id="gaPrefTone" placeholder="语气，例如：简洁、专业" value="${esc(p.tone||'')}"><input id="gaPrefLang" placeholder="语言，例如：English" value="${esc(p.language||'')}">${btn('保存','gaPrefSave')}${btn('清除','gaPrefClear')}</div></div>`;}

GA.samplesBtn='<div class="ga-dev"><button class="ghost sm" data-act="gaSamples">本地开发：载入测试素材（灯具照片、规格书 PDF、方案 DOCX、报价 XLSX）</button></div>';
Object.assign(A,{
  gaDl(id){const f=GA.files[id]||{};GA.download(+id,f.name);},
  async gaRetry(id){try{const r=await api(`/agent/tasks/${id}/retry`,{method:'POST'});toast('只重跑：'+(r.rerun||[]).join('、'));}catch(e){toast(e.message);}GA.loadTask(+id);},
  async gaCancel(id){await api(`/agent/tasks/${id}/cancel`,{method:'POST'});toast('已请求停止，当前步骤结束后停下');GA.loadTask(+id);},
  async gaRevise(v){const [id,key]=v.split(':');const ins=prompt('怎么改这一项？（其他交付物保持不变，会生成新版本）');if(!ins)return;
    try{await api(`/agent/tasks/${id}/revise`,{method:'POST',json:{key,instruction:ins}});toast('已生成新版本');}catch(e){toast(e.message);}GA.loadTask(+id);},
  async gaSupply(id){const inp=document.createElement('input');inp.type='file';inp.multiple=true;inp.onchange=async()=>{const ids=[];for(const f of inp.files)ids.push((await GA.upload(f)).id);
    await api(`/agent/tasks/${id}/supply`,{method:'POST',json:{file_ids:ids}});GA.loadTask(+id);};inp.click();},
  async gaHandoff(id){const d=GA.tasks[id];const ids=(d.task.result_json.deliverables||[]).filter(x=>x.status==='ok').flatMap(x=>x.file_ids);
    if(!confirm(`把 ${ids.length} 个产物回传给「${(d.task.source_json||{}).label||'来源'}」？只交接文件，不会发送或发布。`))return;
    await api(`/agent/tasks/${id}/handoff`,{method:'POST',json:{file_ids:ids}});toast('已回传');GA.loadTask(+id);},
  async gaCapEdit(cap){const x=GA.caps.caps.find(c=>c.cap===cap);const model=prompt(`「${x.label}」使用的模型名（留空 = 文字类沿用服务商默认模型）`,x.model);if(model==null)return;
    await api(`/agent/capabilities/${cap}`,{method:'PUT',json:{provider:x.provider||'openai',model,enabled:true}});GA.loadCaps();},
  async gaProbe(cap){toast('探测中…');try{const r=await api(`/agent/capabilities/${cap}/probe`,{method:'POST'});toast(r.status+'：'+r.detail);}catch(e){toast(e.message);}GA.loadCaps();},
  async gaPrefSave(){await api('/agent/prefs',{method:'PUT',json:{enabled:document.getElementById('gaPrefOn').checked,tone:document.getElementById('gaPrefTone').value,language:document.getElementById('gaPrefLang').value}});GA.prefs=null;toast('已保存');GA.render();},
  async gaPrefClear(){await api('/agent/prefs',{method:'DELETE'});GA.prefs=null;toast('已清除');GA.render();},
  async gaSamples(){try{const l=await api('/agent/dev/samples',{method:'POST'});l.forEach(f=>{GA.files[f.id]=f;GA.attach.push(f);});GA.render();toast('已加入附件：'+l.map(f=>f.name).join('、'));}catch(e){toast(e.message);}}
});
})();
