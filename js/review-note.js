/* Soulighting AI Workflow Center · js/review-note.js — 审核入库备注框、快捷标签与防抖自动保存 */
'use strict';
(function(){
const SAPI=window.__slApi;if(!SAPI)return;
const {B,api}=SAPI;
const QUICK_TAGS=['重点跟进','主推射灯/轨道灯','大工程商','有展厅','需寄样','先发目录'];
let saveT=0;

const noteBadge=l=>(l&&l.review_note&&l.review_note.trim())?`<span class="rv-nbadge" title="${esc(l.review_note)}">📝</span>`:'';

function setNoteStatus(txt,ok){
  const el=document.getElementById('rvNoteSt');
  if(!el)return;
  el.textContent=txt;
  el.style.color=ok===false?'#fca5a5':(ok?'#6ee7b7':'var(--mut)');
}

function renderNoteBox(l,busy){
  const cur=l.review_note||'';
  const tags=QUICK_TAGS.map(t=>`<button type="button" class="sm" data-rvnote-tag="${esc(t)}"${busy?' disabled':''}>+ ${esc(t)}</button>`).join('');
  const syncBtn=l.in_crm?`<button type="button" class="sm pri" data-rv="saveNote:${l.id}"${busy?' disabled':''}>💾 保存并同步广州</button>`:'';
  const gzHint=l.in_crm?(l.gz_sync_status==='pending'?'⏳ 待同步广州':'已同步备注将置顶写入广州档案'):'入库时置顶写入广州客户备注';
  return `<div class="rv-note-box">
    <div class="rv-note-hd"><span>📝 我的审核备注（同步广州 CRM）</span><span class="mut" style="font-size:11px">${gzHint}</span><span class="sp"></span><span id="rvNoteSt" class="rv-note-st"></span>${syncBtn}</div>
    <div class="rv-note-tags">${tags}</div>
    <textarea id="rvNoteIn" rows="2" data-rvnote="${l.id}" maxlength="600" placeholder="写下判断、主推系列或跟进要点（切下一家或失焦自动保存，入库时置顶同步广州 CRM 客户备注）…">${esc(cur)}</textarea>
  </div>`;
}

async function saveNote(l,quiet){
  clearTimeout(saveT);
  if(!l)return;
  const val=String(l.review_note||'').trim();
  const saved=l._savedNote!==undefined?l._savedNote:val;
  if(quiet&&val===saved)return;
  l.review_note=val;
  setNoteStatus('保存中…');
  try{
    const row=await api(`/leads/${l.id}/note`,{method:'PUT',json:{review_note:val}});
    l._savedNote=row.review_note||'';
    l.review_note=l._savedNote;
    l.gz_sync_status=row.gz_sync_status||l.gz_sync_status;
    if(B.leads){const hit=B.leads.find(x=>x.id===l.id);if(hit){hit.review_note=l.review_note;hit._savedNote=l._savedNote;hit.gz_sync_status=l.gz_sync_status;}}
    const it=document.querySelector(`#rvList .rv-it[data-rv="sel:${l.id}"] .rv-it-top`);
    if(it){
      const old=it.querySelector('.rv-nbadge');
      if(l.review_note){
        if(old)old.title=l.review_note;
        else{const sp=document.createElement('span');sp.className='rv-nbadge';sp.title=l.review_note;sp.textContent='📝';it.appendChild(sp);}
      }else if(old)old.remove();
    }
    setNoteStatus(l.in_crm&&l.gz_sync_status==='pending'?'✓ 已保存并推广州同步':'✓ 已保存',true);
  }catch(err){
    setNoteStatus('保存失败：'+err.message,false);
  }
}

function scheduleSave(l){
  if(!l)return;
  if(l._savedNote===undefined)l._savedNote='';
  setNoteStatus('待保存…');
  clearTimeout(saveT);
  saveT=setTimeout(()=>saveNote(l,true),650);
}

function appendTag(l,tag){
  if(!l||!tag)return;
  const parts=String(l.review_note||'').split(/[；;\n]/).map(s=>s.trim()).filter(Boolean);
  if(!parts.includes(tag))parts.push(tag);
  l.review_note=parts.join('；').slice(0,600);
  const ta=document.getElementById('rvNoteIn');
  if(ta&&+ta.dataset.rvnote===l.id)ta.value=l.review_note;
  saveNote(l,false);
}

window.__rvNote={QUICK_TAGS,noteBadge,renderNoteBox,saveNote,scheduleSave,appendTag};
})();
