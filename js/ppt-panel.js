/* Soulighting AI Workflow Center · js/ppt-panel.js — PPT 方案 Agent 工作台（多源素材、预设风格/自传母版、大纲预览与 .pptx 下载） */
'use strict';
(function(){
const SAPI=window.__slApi;if(!SAPI)return;
const {B,api}=SAPI;
const sm=(t,a,v,p)=>`<button class="sm${p?' pri':''}" data-act="${a}"${v!=null?` data-v="${v}"`:''}>${t}</button>`;
const DEFAULT_THEMES=[
  {key:'obsidian_gold',name:'Artdon 暗曜照明风',bg:'#0B1120',accent:'#F59E0B',fg:'#F8FAFC'},
  {key:'editorial_white',name:'极简画册白',bg:'#F8FAFC',accent:'#2563EB',fg:'#0F172A'},
  {key:'architectural_navy',name:'国际工程深蓝',bg:'#0E1B36',accent:'#38BDF8',fg:'#F1F5F9'},
  {key:'warm_gallery',name:'暖光展厅艺术风',bg:'#F5F2EB',accent:'#B45309',fg:'#1C1917'}
];
const PS=window.PPT_STATE={meta:null,decks:null,att:[],theme:'obsidian_gold',tplId:null,prov:'auto',lang:'zh',slides:0,useLead:true,openDeck:0,busy:false,at:0,err:''};

function syncPptNodes(){
  if(!PS.decks||typeof S==='undefined'||!S.scenes)return;
  const run=PS.decks.filter(d=>d.status==='running').length,last=PS.decks[0];
  const st=run?{status:'running',label:`生成 PPT 中 (${run})`,progress:.55}
    :last&&last.status==='failed'?{status:'failed',label:'最近一份失败',progress:1}
    :PS.decks.length?{status:'done',label:`已生成 ${PS.decks.filter(d=>d.status==='done').length} 份`,progress:1}
    :{status:'idle',label:'待命（可生成）',progress:0};
  Object.values(S.scenes).forEach(sc=>{if(sc&&sc.agg&&sc.agg.ppt)Object.assign(sc.agg.ppt,st);});
}

async function load(force){
  if(!B.tok||(!force&&Date.now()-PS.at<3000))return;PS.at=Date.now();
  try{[PS.meta,PS.decks]=await Promise.all([api('/ppt/meta'),api('/ppt/decks')]);PS.err='';syncPptNodes();}
  catch(e){PS.err=e.message;}
}
setInterval(()=>{if(B.tok&&(S.sel==='ppt'||(PS.decks||[]).some(d=>d.status==='running')))load();},1800);
setTimeout(()=>load(true),1600);

function themeCards(){
  const ths=(PS.meta&&PS.meta.themes)||DEFAULT_THEMES;
  return `<div class="ppt-themes">${ths.map(t=>{
    const on=!PS.tplId&&PS.theme===t.key;
    return `<button class="ppt-th${on?' on':''}" data-act="pptSelTheme" data-v="${esc(t.key)}" title="${esc(t.desc||t.name)}">
      <span class="ppt-sw" style="background:${t.bg};border-color:${t.accent}"><i style="background:${t.accent}"></i></span>
      <small>${esc(t.name)}</small></button>`;
  }).join('')}</div>`;
}

function customMasters(){
  const tpls=(PS.meta&&PS.meta.templates)||[];
  const chips=tpls.map(t=>`<span class="wf-chip${PS.tplId===t.id?' on':''}" style="display:inline-flex;align-items:center;gap:5px">
    <button class="ghost sm" data-act="pptSelTpl" data-v="${t.id}" style="padding:0">${PS.tplId===t.id?'✓ ':''}${esc(t.name)}</button>
    <button class="ghost sm" data-act="pptDelTpl" data-v="${t.id}" title="删除母版" style="padding:0">✕</button></span>`).join('');
  return `<div class="frow" style="margin-top:6px;flex-wrap:wrap">${chips}${sm('＋ 上传公司 .pptx 母版','pptPickTpl')}</div>
    <input type="file" id="pptTplFile" hidden accept=".pptx">`;
}

function outlineBox(d){
  if(PS.openDeck!==d.id||!d.outline_json||!Array.isArray(d.outline_json.slides))return '';
  const ths=(PS.meta&&PS.meta.themes)||DEFAULT_THEMES;
  const reBtns=ths.map(t=>`<button class="sm${d.theme_key===t.key&&!d.template_id?' pri':''}" data-act="pptRegenTheme" data-v="${d.id}:${t.key}">${esc(t.name)}</button>`).join('');
  const sls=d.outline_json.slides.map((s,i)=>`<div class="ppt-sl"><b>P${i+1} · [${esc(s.layout)}] ${esc(s.title)}</b>
    ${s.subtitle?`<small class="mut">${esc(s.subtitle)}</small>`:''}
    ${(s.bullets||[]).length?`<ul>${s.bullets.slice(0,4).map(b=>`<li>${esc(b)}</li>`).join('')}</ul>`:''}</div>`).join('');
  return `<div class="ppt-out"><div class="frow" style="margin-bottom:6px;flex-wrap:wrap"><span class="mut">一键换肤重出：</span>${reBtns}</div>${sls}</div>`;
}

function deckRow(d){
  const st=d.status==='done'?tag('f',`${d.slide_count} 页 .pptx`):d.status==='failed'?tag('x','生成失败'):tag('i','策划排版中…');
  const note=d.outline_json&&d.outline_json.fallback_reason?`<div class="note" style="margin:4px 0">离线结构模式提示：${esc(d.outline_json.fallback_reason)}</div>`:'';
  const err=d.error?`<div class="bad">${esc(d.error)}</div>`:'';
  return `<div class="ppt-deck"><div class="ag-h">${st}<b data-notr>${esc(d.title)}</b><span class="sp"></span>
    ${d.status==='done'?btn('⬇ 下载 .pptx','pptDownload',d.id,1):''}
    ${d.status==='done'?sm(PS.openDeck===d.id?'收起大纲':'预览大纲','pptToggleOutline',d.id):''}
    <button class="ghost sm" data-act="pptDelDeck" data-v="${d.id}" title="删除">✕</button></div>
    <small class="mut">模型：${esc(d.provider||'auto')}${d.model?' / '+d.model:''} · 语言：${esc(d.language||'zh')}</small>
    ${note}${err}${outlineBox(d)}</div>`;
}

SAPI.pptPanel=function(){
  if(!B.tok)return [['ppt-auth',`<div class="hero h-idle"><div class="ht">PPT 方案 Agent</div><div class="hd">请先登录工作台，即可把文字、Word、PDF、Excel、图片和客户背调一键转为可编辑 .pptx。</div><div class="acts">${btn('立即登录','realOpen',null,1)}</div></div>`]];
  load();
  const sc=S.scenes&&S.scenes[S.scene],f=sc&&sc.flows&&sc.flows[sc.fi],rl=f&&f.realLead&&f.realLead.id?f.realLead:null;
  const run=(PS.decks||[]).filter(d=>d.status==='running').length;
  const hero=run?`<div class="hero h-run"><div class="ht">正在制作 ${run} 份 PPT 方案</div><div class="hd">AI 正在读取素材、策划每页大纲与配图，并排版 16:9 可编辑 .pptx…</div><div class="hbar"><i></i></div></div>`
    :`<div class="hero h-idle"><div class="ht">PPT 方案 Agent · 16:9 真 .pptx 引擎</div><div class="hd">放入一段文字 + 图片 + Word/PDF/Excel（可选带入当前客户背调），自动生成可下载编辑的专业 PPT。</div></div>`;

  const styles=`<div class="ps"><h4>① 模板与视觉风格（预设 4 套 或 自传 .pptx 母版）</h4>${themeCards()}${customMasters()}</div>`;
  const attHtml=PS.att.length?`<div class="ga-att">${PS.att.map((x,i)=>`<span class="ga-fc">${x.mime.startsWith('image/')?'🖼️':'📄'}<small data-notr>${esc(x.name)}</small><button class="ghost sm" data-act="pptUnatt" data-v="${i}">✕</button></span>`).join('')}</div>`:'';
  const leadChk=rl?`<label style="display:flex;align-items:center;gap:6px;margin:6px 0;font-size:12.5px"><input id="pptUseLead" type="checkbox"${PS.useLead?' checked':''} onchange="PPT_STATE.useLead=this.checked" style="width:auto"> 自动带入当前客户「<b data-notr>${esc(rl.name)}</b>」背调数据与实拍图</label>`:'';
  const form=`<div class="ps"><h4>② 投喂素材与要求</h4>
    <textarea id="pptPrompt" rows="3" placeholder="输入主题或制作要求，例如：为客户准备 20W 导轨射灯照明工程提案，突出高显指防眩与报价方案…"></textarea>
    ${attHtml}
    <div class="frow" style="margin-top:6px"><button class="sm" data-act="pptPickMat">📎 上传素材（Word / PDF / Excel / 图片）</button><span class="note" style="margin:0">支持 .docx/.pdf/.xlsx/.jpg/.png</span></div>
    <input type="file" id="pptMatFile" multiple hidden accept=".docx,.pdf,.xlsx,.csv,.txt,.md,.jpg,.jpeg,.png,.webp">
    ${leadChk}
    <div class="grid3" style="margin-top:6px">
      <label class="fl">AI 模型<select id="pptProv" onchange="PPT_STATE.prov=this.value"><option value="auto"${PS.prov==='auto'?' selected':''}>自动(推荐Gemini)</option><option value="gemini"${PS.prov==='gemini'?' selected':''}>Gemini</option><option value="openai"${PS.prov==='openai'?' selected':''}>GPT</option></select></label>
      <label class="fl">语言<select id="pptLang" onchange="PPT_STATE.lang=this.value"><option value="zh"${PS.lang==='zh'?' selected':''}>简体中文</option><option value="en"${PS.lang==='en'?' selected':''}>English</option><option value="bilingual"${PS.lang==='bilingual'?' selected':''}>中英双语</option></select></label>
      <label class="fl">目标页数<select id="pptCnt" onchange="PPT_STATE.slides=+this.value"><option value="0"${PS.slides===0?' selected':''}>AI 自动 (6-10页)</option><option value="6"${PS.slides===6?' selected':''}>精简 6 页</option><option value="8"${PS.slides===8?' selected':''}>标准 8 页</option><option value="12"${PS.slides===12?' selected':''}>详尽 12 页</option></select></label>
    </div>
    <div class="frow" style="margin-top:8px">${btn('✨ 立即生成可编辑 PPT','pptGenerate',null,1)}</div></div>`;
  const list=`<div class="ps"><h4>③ 已生成的 PPT（可下载编辑与换肤）</h4>${PS.decks==null?'<div class="note">读取中…</div>':PS.decks.length?PS.decks.map(deckRow).join(''):'<div class="note">还没有生成的 PPT，填写上方素材后点击立即生成</div>'}</div>`;
  return [['ppt-hero',hero],['ppt-styles',styles],['ppt-form',form],['ppt-list',list],['ppt-err',PS.err?`<div class="bad">${esc(PS.err)}</div>`:'']];
};

const origPanel=SAPI.panel;
SAPI.panel=function(id,c,w){
  if(id==='ppt')return SAPI.pptPanel();
  return origPanel?origPanel(id,c,w):null;
};

document.addEventListener('change',async e=>{
  if(e.target.id==='pptMatFile'){
    const files=[...e.target.files];e.target.value='';
    for(const file of files){
      const fd=new FormData();fd.append('file',file);
      try{PS.att.push(await api('/ppt/upload',{method:'POST',body:fd}));toast('已上传素材：'+file.name);}
      catch(err){toast(err.message);}
    }
  }else if(e.target.id==='pptTplFile'){
    const file=e.target.files[0];e.target.value='';if(!file)return;
    const name=prompt('给这套公司 .pptx 母版起个名字：',file.name.replace(/\.pptx$/i,''))||file.name;
    const fd=new FormData();fd.append('file',file);fd.append('name',name);
    try{const r=await api('/ppt/templates',{method:'POST',body:fd});PS.tplId=r.id;await load(true);toast('母版上传成功并已选中：'+r.name);}
    catch(err){toast(err.message);}
  }
});

Object.assign(A,{
  pptSelTheme(k){PS.theme=k;PS.tplId=null;},
  pptSelTpl(id){PS.tplId=+id;},
  pptPickTpl(){const el=$('#pptTplFile');if(el)el.click();},
  pptPickMat(){const el=$('#pptMatFile');if(el)el.click();},
  pptUnatt(i){PS.att.splice(+i,1);},
  pptToggleOutline(id){PS.openDeck=PS.openDeck===+id?0:+id;},
  async pptDelTpl(id){try{await api('/ppt/templates/'+id,{method:'DELETE'});if(PS.tplId===+id)PS.tplId=null;await load(true);toast('已删除母版');}catch(e){toast(e.message);}},
  async pptPreset(mode){
    S.sel='ppt';
    setTimeout(()=>{const el=$('#pptPrompt');if(!el)return;
      if(mode==='lead'){PS.useLead=true;el.value='根据当前客户背景与匹配到的 Artdon 商业照明产品，生成一份客户定制工程合作方案 PPT，包含客户需求洞察、推荐灯具实拍、核心参数对比与合作推进建议。';}
      else{PS.useLead=false;el.value='请把下面上传的文档资料与产品图片整理成一套逻辑清晰、视觉高级的 Artdon 16:9 演示 PPT。';}
      el.focus();},60);
  },
  async pptGenerate(){
    if(!B.tok)return toast('请先登录');if(PS.busy)return;
    const sc=S.scenes&&S.scenes[S.scene],f=sc&&sc.flows&&sc.flows[sc.fi],rl=f&&f.realLead&&f.realLead.id?f.realLead:null;
    const promptTxt=($('#pptPrompt')&&$('#pptPrompt').value.trim())||'';
    const leadId=rl&&PS.useLead?rl.id:null;
    if(!promptTxt&&!PS.att.length&&!leadId)return toast('请先输入一段文字、上传素材文件，或带入当前客户');
    PS.busy=true;
    try{
      const r=await api('/ppt/generate',{method:'POST',json:{
        prompt:promptTxt,file_ids:PS.att.map(x=>x.id),lead_id:leadId,include_lead_images:!!leadId,
        theme_key:PS.theme,template_id:PS.tplId,provider:PS.prov,language:PS.lang,slide_count:PS.slides
      }});
      PS.att=[];if($('#pptPrompt'))$('#pptPrompt').value='';PS.openDeck=r.id;
      await load(true);toast('已提交 PPT 生成任务，通常 10–25 秒完成');
    }catch(e){toast(e.message);}finally{PS.busy=false;}
  },
  async pptRegenTheme(v){
    const [id,theme]=v.split(':');
    try{await api(`/ppt/decks/${id}/regenerate`,{method:'POST',json:{theme_key:theme,template_id:null}});await load(true);toast('已换肤并重新生成 .pptx');}
    catch(e){toast(e.message);}
  },
  async pptDownload(id){
    try{
      const r=await fetch(`${SAPI.API}/ppt/decks/${id}/download`,{headers:{Authorization:'Bearer '+B.tok}});
      if(!r.ok)throw new Error('下载失败 HTTP '+r.status);
      const url=URL.createObjectURL(await r.blob()),d=(PS.decks||[]).find(x=>x.id===+id);
      const a=document.createElement('a');a.href=url;a.download=(d&&d.file_name)||`Artdon-PPT-${id}.pptx`;document.body.appendChild(a);a.click();a.remove();
      setTimeout(()=>URL.revokeObjectURL(url),4000);
    }catch(e){toast(e.message);}
  },
  async pptDelDeck(id){try{await api('/ppt/decks/'+id,{method:'DELETE'});await load(true);toast('已删除 PPT 记录');}catch(e){toast(e.message);}}
});
})();