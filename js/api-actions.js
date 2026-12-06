/* Soulighting AI Workflow Center · js/api-actions.js — 真实节点的全部操作。每个操作都留在对应节点的工作区里，执行期间该节点显示「处理中」 */
'use strict';
(function(){
const SAPI=window.__slApi;if(!SAPI)return;
const {API,B,api,refreshData,rr}=SAPI;
const lead=id=>B.leads.find(x=>x.id===+id);
/* 跳到某位客户的某一步（并关掉系统后台弹窗） */
function go(id,node){
  const sc=S.scenes.lead;if(S.scene!=='lead'){S.scene='lead';build();}
  if(id!=null){const i=sc.flows.findIndex(f=>f.realLead&&f.realLead.id===+id);if(i>=0)sc.fi=i;}
  S.sel=node;if(S.modal==='real')closeModal();
}
/* 执行一次后端请求：期间把节点标成处理中，结束后刷新数据；出错时把原因告诉用户 */
async function job(key,label,fn,okMsg){
  if(B.busy[key])return;SAPI.setBusy(key,label);
  try{const r=await fn();await refreshData();rr();const m=typeof okMsg==='function'?okMsg(r):okMsg;if(m)toast(m);return r;}
  catch(e){toast('没有成功：'+e.message);}
  finally{SAPI.setBusy(key,'');}
}
/* 打开背调 PDF：每次都向服务器取最新文件（不用浏览器缓存），先开窗口再填内容以免被拦截；文件名带生成时间，避免和旧文件混淆 */
async function openPdf(id){
  const l=lead(id)||{},ts=String(l.researched_at||'').replace(/\D/g,'').slice(0,12)||Date.now();
  const w=window.open('','_blank');if(w)w.document.write('<p style="font:14px sans-serif;padding:20px">正在读取最新的背调 PDF…</p>');
  try{const r=await fetch(`${API}/leads/${id}/dossier.pdf?v=${ts}`,{headers:{Authorization:'Bearer '+B.tok},cache:'no-store'});
    if(!r.ok){const j=await r.json().catch(()=>({}));if(w)w.close();return toast(j.detail||'PDF 获取失败');}
    const url=URL.createObjectURL(await r.blob());
    if(w)w.location.href=url;
    else{const a=document.createElement('a');a.href=url;a.download=`artdon_dossier_${(l.name||'lead_'+id).replace(/[^\w-]+/g,'_')}_${ts}.pdf`;a.click();}
  }catch(e){if(w)w.close();toast(e.message);}
}
Object.assign(A,{
  /* —— ① 客户搜寻 —— */
  discRun(){
    const [country,city,tz]=$('#ds-preset').value.split('|'),kw=$('#ds-kw').value.trim(),num=Math.max(1,Math.min(10,+$('#ds-num').value||5));
    if(!kw)return toast('请填写英文关键词');
    job('src','正在启动搜客',()=>api('/discovery/run',{method:'POST',json:{country,city,tz_offset:+tz,keywords:kw,max_results:num}}),'已开始联网搜客，找到的客户会出现在左侧列表');
  },
  discCampRun(id){go(null,'src');job('src','正在启动搜客',()=>api('/discovery/run',{method:'POST',json:{campaign_id:+id}}),'已按该计划开始搜客');},
  discCampToggle(v){const [id,en]=v.split(':');job('camp','',()=>api(`/discovery/campaigns/${id}`,{method:'PATCH',json:{enabled:en==='1'}}),en==='1'?'已启用每日搜客':'已暂停每日搜客');},
  discSyncCatalog(){job('src','正在同步官网产品库',()=>api('/catalog/sync',{method:'POST'}),r=>`已同步 ${r.synced} 款 Artdon 产品`);},
  discImportCsv(){const el=$('#ds-csv'),txt=el.value.trim();if(!txt)return toast('请先粘贴名单');
    job('src','正在导入名单',()=>api('/leads/import-csv',{method:'POST',json:{csv_text:txt}}),r=>{el.value='';return `新增 ${r.created} 家，重复跳过 ${r.skipped_duplicates} 家`;});},
  discResearchAll(){job('src','正在加入背调队列',()=>api('/leads/research-pending',{method:'POST'}),r=>r.queued?`${r.queued} 家客户已开始背调`:'没有需要背调的客户');},
  discSaveSettings(){
    const en=$('#autoResEn')?$('#autoResEn').checked:true,min=+$('#autoResMin').value||85;
    job('src','正在保存规则',()=>api('/discovery/settings',{method:'PUT',json:{auto_research_enabled:en,auto_research_min_score:min}}),r=>`规则已保存：评分 ≥ ${r.auto_research_min_score} 分自动背调`+(r.triggered_ids&&r.triggered_ids.length?`（已自动触发 ${r.triggered_ids.length} 家）`:''));
  },
  discBulkOk(){job('src','正在批量入库',()=>api('/leads/bulk-confirm',{method:'POST',json:{}}),r=>`已入库 ${r.confirmed} 家客户`);},
  realSyncGz(id){job('crm:'+id,'正在同步广州 CRM',()=>api(`/leads/${id}/sync-gz`,{method:'POST'}),'已加入广州 CRM（SUKIE）同步队列，数秒后完成');},
  /* —— ② 深度背调 —— */
  discResearch(id){go(id,'enr');job('enr:'+id,'深度背调中',()=>api(`/leads/${id}/research`,{method:'POST'}),'已开始背调，完成后这里会自动显示报告');},
  discViewResearch(id){go(id,'enr');},
  discOpenPdf(id){openPdf(id);},
  photoOpen(k){const u=SAPI.photoUrl(k);if(u)showModal('photo','实拍图 · 取自客户官网',`<img class="bigph" src="${u}" alt="">`,'',true);},
  /* —— ③ 审阅入库 —— */
  discReview(id){go(id,'crm');},
  async realLeadOk(id){go(id,'crm');const r=await job('crm:'+id,'正在写入 CRM',()=>api(`/leads/${id}/confirm-crm`,{method:'POST'}),'已入库 CRM');if(r)S.sel='out';},
  discDropAsk(id){B.ui.dropAsk=id?+id:null;},
  discDrop(id){B.ui.dropAsk=null;job('crm:'+id,'正在标记',()=>api(`/leads/${id}/drop`,{method:'POST'}),'已标记为不跟进');},
  /* —— ④ 营销触达 —— */
  async discOnboardDraft(id){
    go(id,'crm');const l=lead(id);
    if(l&&!l.in_crm){const r=await job('crm:'+id,'正在写入 CRM',()=>api(`/leads/${id}/confirm-crm`,{method:'POST'}));if(!r)return;}
    A.discDraft(id);
  },
  async discDraft(id){
    go(id,'out');B.ui.edit=null;
    const r=await job('out:'+id,'AI 正在写开发信',()=>api(`/leads/${id}/outreach/draft`,{method:'POST',json:{max_touches:3}}),r=>`开发信已起草（${r.generated_by||'AI'}），请审批`);
    if(r)B.draft[id]={key:'',touches:r.touches||[],matched:r.matched_products||[]};
  },
  discPreview(id){go(id,'out');},
  discToggleEdit(id){B.ui.edit=B.ui.edit===+id?null:+id;},
  async discApproveOut(id){
    const r=await job('out:'+id,'正在排程',()=>api(`/leads/${id}/outreach/approve`,{method:'POST'}),r=>`已批准：${r.scheduled} 封邮件按客户时区排程`);
    if(r&&B.draft[id])B.draft[id].key='';
  },
  async discApproveEdited(id){
    const sub=$('#dp-sub').value.trim(),body=$('#dp-body').value.trim();if(!sub||!body)return toast('主题和正文都不能为空');
    const r=await job('out:'+id,'正在保存并排程',async()=>{await api(`/leads/${id}/outreach/draft`,{method:'POST',json:{subject:sub,body,max_touches:3}});return api(`/leads/${id}/outreach/approve`,{method:'POST'});},r=>`已保存并批准：${r.scheduled} 封邮件已排程`);
    if(r){B.ui.edit=null;if(B.draft[id])B.draft[id].key='';}
  },
  discPopEmail(id){const d=B.draft[id],t=d&&d.touches[0];if(!t||!t.html_body)return;window.open(URL.createObjectURL(new Blob([t.html_body],{type:'text/html'})),'_blank');}
});
})();
