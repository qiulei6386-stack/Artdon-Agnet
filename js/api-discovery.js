/* Soulighting AI Workflow Center · js/api-discovery.js — 真实联网找客户、一键入库与官网产品开发信预览 UI */
'use strict';
(function(){
const SAPI=window.__slApi;if(!SAPI)return;
const {B,VIEWS,api,refreshData,renderReal}=SAPI;
let pollId=null,draftPreview=null;

const PRESETS=[
  ['Vietnam|Ho Chi Minh City|7','越南 · 胡志明市'],
  ['Thailand|Bangkok|7','泰国 · 曼谷'],
  ['Singapore|Singapore|8','新加坡'],
  ['Malaysia|Kuala Lumpur|8','马来西亚 · 吉隆坡'],
  ['Indonesia|Jakarta|7','印尼 · 雅加达'],
  ['Philippines|Manila|8','菲律宾 · 马尼拉']
];

function startPolling(){
  if(pollId)return;
  pollId=setInterval(async ()=>{
    if(!B.tok||S.modal!=='real'){clearInterval(pollId);pollId=null;return;}
    await refreshData();renderReal();
    if(!B.runs.some(r=>r.status==='running')&&!B.leads.some(l=>l.research_status==='running')){clearInterval(pollId);pollId=null;}
  },3000);
}

function renderEmailHtml(raw){
  let s=esc(raw||'');
  const tokens=[];
  s=s.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,(_,txt,u)=>{
    const i=tokens.length;tokens.push(`<a href="${u}" target="_blank" rel="noopener" style="color:#2b44b5;text-decoration:underline">${txt}</a>`);
    return `\x00L${i}\x00`;
  });
  s=s.replace(/(https?:\/\/[^\s<]+)/g,u=>`<a href="${u}" target="_blank" rel="noopener" style="color:#2b44b5;text-decoration:underline">${u}</a>`);
  s=s.replace(/\x00L(\d+)\x00/g,(_,i)=>tokens[+i]);
  return s.replace(/\n/g,'<br>');
}

function fmtUtcLocal(iso,tz){
  if(!iso)return '未排程';
  const d=new Date(iso);if(isNaN(d))return esc(iso);
  const loc=new Date(d.getTime()+(+tz||0)*36e5);
  return `${loc.getUTCFullYear()}-${p2(loc.getUTCMonth()+1)}-${p2(loc.getUTCDate())} ${p2(loc.getUTCHours())}:${p2(loc.getUTCMinutes())} (当地 UTC${(+tz>=0?'+':'')+(+tz||0)})`;
}

SAPI.setDraftPreview=function(leadId,res,leadObj){
  const t0=(res.touches||[])[0]||{};
  const ld=leadObj||B.leads.find(x=>x.id===+leadId)||{};
  draftPreview={
    lead_id:+leadId,name:ld.name||`客户 #${leadId}`,email:ld.email||'',tz:ld.tz_offset??7,
    generated_by:res.generated_by||'saved',matched:res.matched_products||[],projects:res.matched_projects||[],
    subject:t0.subject||'',body:t0.body||'',html_body:t0.html_body||'',status:t0.status||'pending_approval',
    scheduled:t0.scheduled_utc||'',editing:false
  };
};

function renderDraftBox(){
  if(!draftPreview)return '';
  const d=draftPreview;
  const matchedLinks=(d.matched||[]).map(m=>`<a href="${esc(m.url)}" target="_blank" rel="noopener" style="margin-right:10px">${esc(m.name)}</a>`).join('');
  const recp=d.email?`${esc(d.name)} &lt;${esc(d.email)}&gt;`:`${esc(d.name)} ${tag('u','未查到邮箱')}`;
  const stTag=tag(d.status==='scheduled'?'f':'i',d.status==='scheduled'?'已批准排程':'待审批（未发送）');
  const headInfo=`<div class="sheet" style="margin-top:6px;padding:10px 12px"><div style="font-size:12px;color:#52586a">
      <div><b>发件人：</b>Artdon Lighting Sales Team &lt;sales@artdonlighting.com&gt; &nbsp;|&nbsp; <b>收件人：</b>${recp}</div>
      <div><b>计划发送：</b>${esc(fmtUtcLocal(d.scheduled,d.tz))} &nbsp; ${stTag}</div>
      <div style="margin-top:4px;font-size:14px;color:#11131a"><b>主题：${esc(d.subject)}</b></div>
    </div></div>`;
  const bodyPart=d.editing
    ?`<div style="margin:6px 0"><input id="dp-sub" value="${esc(d.subject)}" placeholder="邮件主题"></div><textarea id="dp-body" rows="8">${esc(d.body)}</textarea>`
    :d.html_body
      ?`${headInfo}<iframe id="dp-frame" sandbox="allow-popups allow-popups-to-escape-sandbox" srcdoc="${esc(d.html_body)}" style="width:100%;height:700px;border:1px solid #cbd5e1;border-radius:8px;background:#eef2f7;margin-top:6px"></iframe>`
      :`${headInfo}<div class="sheet" style="margin-top:4px;font-size:13.5px;line-height:1.6;color:#1a1d26">${renderEmailHtml(d.body)}</div>`;
  return `<div class="warnbox"><b>图文开发信预览（${esc(d.generated_by)} · ${esc(d.name)}）</b>
    ${matchedLinks?`<div class="note" style="margin:4px 0">匹配官网产品：${matchedLinks}</div>`:''}
    ${bodyPart}
    <div style="margin-top:8px;display:flex;gap:6px;flex-wrap:wrap">
      ${d.html_body&&!d.editing?btn('全屏打开邮件效果','discPopEmail'):''}
      ${btn(d.editing?'预览图文效果':'编辑正文文案','discToggleEdit')}
      ${btn(d.editing?'保存并批准排程':'批准并按客户时区排程',d.editing?'discApproveEdited':'discApproveOut',d.lead_id,1)}
      ${btn('重新 AI 生成图文邮件','discDraft',d.lead_id)}
      ${btn('关闭预览','discCloseDraft')}
    </div></div>`;
}

VIEWS.discover=function(){
  if(!B.tok)return '<div class="warnbox">请先在「状态与登录」登录真实后端。</div>';
  const latest=B.runs[0];
  const runBanner=latest?(latest.status==='running'
    ?`<div class="warnbox">正在执行搜客 #${latest.id}：${esc(latest.country)} ${esc(latest.city)}（${esc(latest.keywords)}）… 完成后自动刷新</div>`
    :`<div class="note">最近搜客 #${latest.id}（${esc(latest.country)}）：<b>${esc(latest.status)}</b> · 候选 ${latest.found_raw} · 官网核验 ${latest.verified_sites} · 新增 ${latest.created_leads} · 去重 ${latest.skipped_duplicates}${latest.error?' · 错误: '+esc(latest.error):''}</div>`):'';

  const presetOpts=PRESETS.map(([v,l])=>`<option value="${v}">${l}</option>`).join('');
  const campRows=B.campaigns.map(c=>`<tr><td><b>${esc(c.name)}</b></td><td>${esc(c.country)} ${esc(c.city)}</td><td>${esc(c.keywords)}</td><td>每日 ${(c.schedule_hour_utc+8)%24}:00 BJT</td><td>${tag(c.enabled?'f':'u',c.enabled?'每日自动':'已暂停')}</td><td>${btn(c.enabled?'暂停':'启用','discCampToggle',`${c.id}:${c.enabled?0:1}`)} ${btn('立即运行','discCampRun',c.id,1)}</td></tr>`).join('');

  const pendCnt=B.leads.filter(l=>l.status==='pending_confirm').length;
  const needResCnt=B.leads.filter(l=>l.status!=='dropped'&&(l.research_status==='pending'||l.research_status==='failed'||!l.research_status)).length;
  const draftLeads=B.leads.filter(l=>l.touch_count>0);
  const leadRows=B.leads.slice(0,15).map(l=>{
    const p=l.profile_json||{},rj=l.research_json||{};
    const grade=rj.fit_grade||(p.fit_grade&&p.fit_grade.v)||'';
    const gTag=grade?tag(grade==='A'?'f':grade==='B'?'i':'u',grade+'级'):'';
    const site=l.domain?`<a href="https://${esc(l.domain)}" target="_blank" rel="noopener">${esc(l.domain)}</a>`:'<span class="mut">未知</span>';
    const mail=l.email?esc(l.email):tag('u','未查到');
    const ph=l.phone?esc(l.phone):tag('u','未知');
    const rst=l.research_status||'pending';
    const pCnt=(rj.website_products||[]).length,cCnt=(rj.project_cases||[]).length;
    const resCell=rst==='done'
      ?`${tag('f',`已背调 ${pCnt}产/${cCnt}案`)}<div style="margin-top:4px;display:flex;gap:4px;flex-wrap:wrap">${btn('审阅背调','discViewResearch',l.id,1)} ${btn('PDF','discOpenPdf',l.id)}</div>`
      :rst==='running'?tag('m','深度背调中…')
      :rst==='failed'?`${tag('x','失败')} ${btn('重试背调','discResearch',l.id)}`:`${tag('u','待背调')} ${btn('开始背调','discResearch',l.id,1)}`;
    let ops='';
    if(l.status==='pending_confirm'){
      ops=rst==='done'
        ?`${btn('入库+AI写信','discOnboardDraft',l.id,1)} ${btn('仅入库','realLeadOk',l.id)} ${btn('不跟进','discDrop',l.id)}`
        :`${btn('执行深度背调','discResearch',l.id,1)} ${btn('不跟进','discDrop',l.id)}`;
    }else if(l.touch_count>0)ops=btn('预览开发信','discPreview',l.id,1)+' '+btn('重写','discDraft',l.id);
    else if(l.in_crm)ops=btn('AI 写开发信','discDraft',l.id,1);
    return `<tr><td>${gTag} <b>${esc(l.name)}</b><div class="note" style="margin:0">${esc(rj.executive_summary||(p.fit&&p.fit.v)||l.ai_note||'')}</div></td><td>${site}</td><td>${mail}<br><small class="mut">${ph}</small></td><td>${resCell}</td><td>${esc(l.draft_status||l.status)}</td><td>${ops}</td></tr>`;
  }).join('');

  return `<div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:8px">
      <span>官网产品库（artdonlighting.com）：<b>${B.catalog.length}</b> 款</span>
      ${btn('同步官网产品库','discSyncCatalog',null,!B.catalog.length)}
      ${needResCnt?btn(`一键背调待查客户 (${needResCnt})`,'discResearchAll',null,1):''}
      ${pendCnt?btn(`全部一键入库 (${pendCnt})`,'discBulkOk'):''}
      ${draftLeads.length?btn(`预览已起草邮件 (${draftLeads.length})`,'discPreview',draftLeads[0].id):''}
    </div>
    <h5>立即联网找客户（Gemini Google Search + 官网核验 → 第2步自动生成背调 PDF）</h5>
    <div class="grid3" style="margin-bottom:6px">
      <select id="ds-preset">${presetOpts}</select>
      <input id="ds-kw" value="commercial lighting distributor track spotlight" placeholder="英文关键词">
      <div style="display:flex;gap:6px"><input id="ds-num" type="number" min="1" max="10" value="5" style="max-width:70px">${btn('立即联网找客户','discRun',null,1)}</div>
    </div>
    ${runBanner}${SAPI.renderResearchBox?SAPI.renderResearchBox():''}${renderDraftBox()}
    <h5>第 2 步背调与入库队列（先查看背调 PDF 确认无误，再入库 CRM）</h5>
    <table class="t"><tr><th>客户与背调摘要</th><th>核验官网</th><th>邮箱 / 电话</th><th>第2步 · 背调与PDF</th><th>状态</th><th>第3/4步操作</th></tr>${leadRows||'<tr><td colspan="6" class="mut">暂无线索，点击上方「立即联网找客户」开始挖掘</td></tr>'}</table>
    <h5>每日自动搜客计划（东南亚默认已启用）</h5>
    <table class="t"><tr><th>计划</th><th>市场</th><th>关键词</th><th>执行时间</th><th>状态</th><th>操作</th></tr>${campRows}</table>
    <h5>CSV / 表格批量导入（格式：公司名称,国家,官网,邮箱,电话,联系人）</h5>
    <div style="display:flex;gap:8px;align-items:flex-start"><textarea id="ds-csv" rows="2" placeholder="Lumina Co.,Vietnam,lumina.vn,sales@lumina.vn,+84901234567,Minh"></textarea>${btn('批量导入去重','discImportCsv')}</div>`;
};

Object.assign(A,{
  async discPreview(id){
    try{const r=await api(`/leads/${id}`);SAPI.setDraftPreview(id,{generated_by:'已保存图文草稿',touches:r.touches},r.lead);
      B.tab='discover';await refreshData();renderReal();const mb=$('#modal .mb');if(mb)mb.scrollTop=0;}catch(e){toast(e.message);}
  },
  discPopEmail(){
    if(!draftPreview||!draftPreview.html_body)return;
    const u=URL.createObjectURL(new Blob([draftPreview.html_body],{type:'text/html'}));
    window.open(u,'_blank');
  },
  discToggleEdit(){
    if(!draftPreview)return;
    if(draftPreview.editing){draftPreview.subject=$('#dp-sub').value.trim();draftPreview.body=$('#dp-body').value.trim();}
    draftPreview.editing=!draftPreview.editing;renderReal();
  },
  async discSyncCatalog(){
    toast('正在从 artdonlighting.com 同步产品库…');
    try{const r=await api('/catalog/sync',{method:'POST'});await refreshData();renderReal();toast(`已同步 ${r.synced} 款 Artdon 产品`);}catch(e){toast(e.message);}
  },
  async discBulkOk(){
    try{const r=await api('/leads/bulk-confirm',{method:'POST',json:{}});await refreshData();renderReal();toast(`已批量入库 ${r.confirmed} 家客户`);}catch(e){toast(e.message);}
  },
  async discOnboardDraft(id){
    toast('正在入库并生成含官网大图、产品参数与案例的图文开发信…');
    try{const r=await api(`/leads/${id}/onboard-and-draft`,{method:'POST',json:{max_touches:3}});
      SAPI.setDraftPreview(id,r,r.lead);B.tab='discover';await refreshData();renderReal();const mb=$('#modal .mb');if(mb)mb.scrollTop=0;toast(`已入库并起草（${r.generated_by}）`);}catch(e){toast(e.message);}
  },
  async discRun(){
    const [country,city,tz]=$('#ds-preset').value.split('|');
    const kw=$('#ds-kw').value.trim(),num=+$('#ds-num').value||5;
    try{await api('/discovery/run',{method:'POST',json:{country,city,tz_offset:+tz,keywords:kw,max_results:num}});
      await refreshData();renderReal();startPolling();toast('已启动联网搜客任务');}catch(e){toast(e.message);}
  },
  async discCampRun(id){
    try{await api('/discovery/run',{method:'POST',json:{campaign_id:+id}});
      await refreshData();renderReal();startPolling();toast('已触发该计划立即搜客');}catch(e){toast(e.message);}
  },
  async discCampToggle(v){
    const [id,en]=v.split(':');
    try{await api(`/discovery/campaigns/${id}`,{method:'PATCH',json:{enabled:en==='1'}});await refreshData();renderReal();}catch(e){toast(e.message);}
  },
  async discDrop(id){
    try{await api(`/leads/${id}/drop`,{method:'POST'});await refreshData();renderReal();toast('已标记不跟进');}catch(e){toast(e.message);}
  },
  async discDraft(id){
    toast('正在生成含官网产品图、参数表与工程案例的图文开发信…');
    try{const r=await api(`/leads/${id}/outreach/draft`,{method:'POST',json:{max_touches:3}});
      SAPI.setDraftPreview(id,r);B.tab='discover';await refreshData();renderReal();const mb=$('#modal .mb');if(mb)mb.scrollTop=0;toast(`开发信已起草（${r.generated_by}）`);}catch(e){toast(e.message);}
  },
  async discApproveEdited(id){
    try{const sub=$('#dp-sub').value.trim(),body=$('#dp-body').value.trim();
      await api(`/leads/${id}/outreach/draft`,{method:'POST',json:{subject:sub,body,max_touches:3}});
      const r=await api(`/leads/${id}/outreach/approve`,{method:'POST'});draftPreview=null;
      await refreshData();renderReal();toast(`已批准并按客户时区排程 ${r.scheduled} 次触达`);}catch(e){toast(e.message);}
  },
  async discApproveOut(id){
    try{const r=await api(`/leads/${id}/outreach/approve`,{method:'POST'});draftPreview=null;
      await refreshData();renderReal();toast(`已批准并按客户时区排程 ${r.scheduled} 次触达`);}catch(e){toast(e.message);}
  },
  discCloseDraft(){draftPreview=null;renderReal();},
  async discImportCsv(){
    const txt=$('#ds-csv').value.trim();if(!txt)return toast('请先粘贴 CSV 行');
    try{const r=await api('/leads/import-csv',{method:'POST',json:{csv_text:txt}});
      await refreshData();renderReal();toast(`导入新增 ${r.created} 条，去重跳过 ${r.skipped_duplicates} 条`);}catch(e){toast(e.message);}
  }
});
})();
