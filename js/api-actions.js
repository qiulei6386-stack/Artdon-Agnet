/* Soulighting AI Workflow Center · js/api-actions.js — 真实节点的全部操作。每个操作都留在对应节点的工作区里，执行期间该节点显示「处理中」 */
'use strict';
(function(){
const SAPI=window.__slApi;if(!SAPI)return;
const {API,B,api,refreshData,rr}=SAPI;
const lead=id=>B.leads.find(x=>x.id===+id);
const pickedLevel=id=>{const el=$('#crmLevelSel');if(el&&+el.dataset.crmlvl===+id)return el.value;return typeof gzLevelOf==='function'?gzLevelOf(lead(id)):'P3';};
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
  discCampRun(id){A.agOpen('plans:'+id);},
  discCampToggle(v){A.agOpen('plans:'+String(v).split(':')[0]);},
  discSyncCatalog(){job('src','正在同步官网产品库',()=>api('/catalog/sync',{method:'POST'}),r=>`已同步 ${r.synced} 款 Artdon 产品`);},
  discImportCsv(){const el=$('#ds-csv'),txt=el.value.trim();if(!txt)return toast('请先粘贴名单');
    job('src','正在导入名单',()=>api('/leads/import-csv',{method:'POST',json:{csv_text:txt}}),r=>{el.value='';return `新增 ${r.created} 家，重复跳过 ${r.skipped_duplicates} 家`;});},
  async discResearchAll(){const r=await job('src','正在加入背调队列',()=>api('/leads/research-pending',{method:'POST'}),r=>r.queued?`${r.queued} 家客户已开始背调`:'没有需要背调的客户');
    if(r&&r.lead_ids&&r.lead_ids.length)go(r.lead_ids[0],'enr');},
  agentWorkOpen(id){if(typeof window.__focusRunningOnNode==='function')window.__focusRunningOnNode(id);S.sel=id;const sc=$('#pScroll');if(sc)sc.scrollTop=0;},
  async recResearchScore(v){const [min,inc,st]=String(v||'75:0:0').split(':').map(Number);
    const r=await job('enr:batch','手动启动背调',()=>api('/leads/research-by-score',{method:'POST',json:{min_score:min||75,include_unscored:!!inc,rerun_stale:!!st,limit:8}}),
      r=>r.queued?`已按推荐启动 ${r.queued} 家（≥${r.min_score}分）深度背调`:`当前没有符合 ≥${r.min_score} 分条件的可执行客户`);
    if(r&&r.lead_ids&&r.lead_ids.length)go(r.lead_ids[0],'enr');},
  recGptPreset(idx){
    const sc=S.scenes.lead,f=sc&&sc.flows[sc.fi],l=f&&f.realLead,nm=(l&&l.name)||'Mestar Lighting';
    const ps=[`结合 artdonlighting.com 产品特点和 ${nm} 的业务，起草一段 100 词以内的英文 WhatsApp 破冰消息，突出光学表现与工程交期。`,
      '请核对上传的灯具图片与规格书参数，整理英文产品卖点与规格对比摘要。',
      '汇总当前已背调、已同步广州 CRM（SUKIE）及待审批开发信的推进清单，给出今日跟进优先级建议。'];
    S.sel='gpt';if(window.GA&&GA.panel&&l&&l.id)GA.panel.src={node:'gpt',label:'智能推荐',lead_id:l.id,lead_name:l.name,refs:[{type:'lead',id:l.id,label:'客户 '+l.name}]};
    setTimeout(()=>{const g=$('#gpGoal');if(g){g.value=ps[+idx]||ps[0];g.focus();}},80);
  },
  recJumpQuote(){const sc=S.scenes.lead,f=sc&&sc.flows[sc.fi],l=f&&f.realLead;
    S.scene='quote';S.sel=null;build();S.dockOpen=true;
    const cmd=$('#cmd');if(cmd){cmd.value=`给 ${(l&&l.name)||'Mestar Lighting'} 做报价：20W 导轨射灯，CREE 芯片，Tridonic 电源，500 套，美元报价。`;cmd.focus();}},
  discSaveSettings(){
    const en=$('#autoResEn')?$('#autoResEn').checked:true,min=+$('#autoResMin').value||85;
    job('src','正在保存规则',()=>api('/discovery/settings',{method:'PUT',json:{auto_research_enabled:en,auto_research_min_score:min}}),r=>`规则已保存：评分 ≥ ${r.auto_research_min_score} 分自动背调`+(r.triggered_ids&&r.triggered_ids.length?`（已自动触发 ${r.triggered_ids.length} 家）`:''));
  },
  discBulkOk(){job('src','正在批量入库',()=>api('/leads/bulk-confirm',{method:'POST',json:{}}),r=>`已入库 ${r.confirmed} 家客户`);},
  realSyncGz(id){job('crm:'+id,'正在同步广州 CRM',()=>api(`/leads/${id}/sync-gz`,{method:'POST'}),'已加入广州 CRM（SUKIE）同步队列，数秒后完成');},
  /* —— ② 深度背调 —— */
  discResearch(id){const l=lead(id);B.enrLive=B.enrLive||{};B.enrLive[String(id)]={lead_id:+id,name:(l&&l.name)||'',step:1,total_steps:6,stage_short:'启动中',stage:'正在提交深度背调任务…',pct:6,started_at:new Date().toISOString()};if(SAPI.syncCanvasFromReal)SAPI.syncCanvasFromReal();go(id,'enr');job('enr:'+id,'深度背调中',()=>api(`/leads/${id}/research`,{method:'POST'}),'已开始背调，完成后这里会自动显示报告');},
  discStreetview(id){job('enr:'+id,'正在抓取 Google 街景与展厅图',()=>api(`/leads/${id}/research/streetview`,{method:'POST'}),r=>{B.imgVer++;const n=(r.streetview&&r.streetview.photos||[]).length;return n?`已获取 ${n} 张街景/展厅实拍并更新 PDF`:`街景核验完成：${(r.streetview&&r.streetview.error)||'暂无可用街景'}`;});},
  discSocialIntel(id){job('enr:'+id,'正在补查工商 / 目录 / 社媒 / 决策人',()=>api(`/leads/${id}/research/enrich-intel`,{method:'POST'}),r=>{const si=r.social_intel||{},fi=r.free_intel||{},c=((si.hunter&&si.hunter.contacts)||[]).length,p=Object.keys(si.profiles||{}).length,rep=(fi.registry&&fi.registry.legal_rep)?` · 法人 ${fi.registry.legal_rep}`:'';return `已更新档案与 PDF（社媒 ${p} · 决策人 ${c}${rep}）`;});},
  discViewResearch(id){go(id,'enr');},
  discOpenPdf(id){openPdf(id);},
  photoOpen(k){const u=SAPI.photoUrl(k);if(u)showModal('photo','客户实景与产品大图',`<img class="bigph" src="${u}" alt="">`,'',true);},
  /* —— ③ 审阅入库 —— */
  discReview(id){go(id,'crm');},
  async realLeadOk(id){go(id,'crm');const r=await job('crm:'+id,'正在写入 CRM',()=>api(`/leads/${id}/confirm-crm`,{method:'POST',json:{customer_level:pickedLevel(id)}}),'已入库 CRM');if(r)S.sel='out';},
  discDropAsk(id){B.ui.dropAsk=id?+id:null;},
  discDrop(id){B.ui.dropAsk=null;job('crm:'+id,'正在标记',()=>api(`/leads/${id}/drop`,{method:'POST'}),'已标记为不跟进');},
  /* —— ④ 营销触达 —— */
  async discOnboardDraft(id){
    go(id,'crm');const l=lead(id);
    if(l&&!l.in_crm){const r=await job('crm:'+id,'正在写入 CRM',()=>api(`/leads/${id}/confirm-crm`,{method:'POST',json:{customer_level:pickedLevel(id)}}));if(!r)return;}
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
document.addEventListener('change',e=>{
  const t=e.target;if(!t||t.id!=='crmLevelSel')return;
  const id=+t.dataset.crmlvl,val=t.value,l=lead(id);if(!id||!val)return;
  if(l)l.customer_level=val;
  api(`/leads/${id}/level`,{method:'PUT',json:{customer_level:val}}).then(()=>{toast(`已设客户等级：${(window.GZ_LEVEL_MAP&&GZ_LEVEL_MAP[val])||val}`);rr();}).catch(err=>toast(err.message));
});
})();
