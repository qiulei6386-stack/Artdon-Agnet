/* Soulighting AI Workflow Center · js/api-discovery.js — 真实联网找客户、每日计划与开发信闭环 UI */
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
    if(!B.runs.some(r=>r.status==='running')){clearInterval(pollId);pollId=null;}
  },3000);
}

VIEWS.discover=function(){
  if(!B.tok)return '<div class="warnbox">请先在「状态与登录」登录真实后端。</div>';
  const latest=B.runs[0];
  const runBanner=latest?(latest.status==='running'
    ?`<div class="warnbox">正在执行搜客 #${latest.id}：${esc(latest.country)} ${esc(latest.city)}（${esc(latest.keywords)}）… 完成后自动刷新</div>`
    :`<div class="note">最近一次搜客 #${latest.id}（${esc(latest.country)}）：状态 <b>${esc(latest.status)}</b> · 候选 ${latest.found_raw} · 官网核验 ${latest.verified_sites} · 新增客户 ${latest.created_leads} · 去重跳过 ${latest.skipped_duplicates}${latest.error?' · 错误: '+esc(latest.error):''}</div>`):'';

  const presetOpts=PRESETS.map(([v,l])=>`<option value="${v}">${l}</option>`).join('');
  const campRows=B.campaigns.map(c=>`<tr><td><b>${esc(c.name)}</b></td><td>${esc(c.country)} ${esc(c.city)}</td><td>${esc(c.keywords)}</td><td>每日 ${(c.schedule_hour_utc+8)%24}:00 BJT</td><td>${tag(c.enabled?'f':'u',c.enabled?'每日自动':'已暂停')}</td><td>${btn(c.enabled?'暂停':'启用','discCampToggle',`${c.id}:${c.enabled?0:1}`)} ${btn('立即运行','discCampRun',c.id,1)}</td></tr>`).join('');

  const leadRows=B.leads.slice(0,15).map(l=>{
    const p=l.profile_json||{};
    const grade=(p.fit_grade&&p.fit_grade.v)||'';
    const gTag=grade?tag(grade==='A'?'f':grade==='B'?'i':'u',grade+'级'):'';
    const site=l.domain?`<a href="https://${esc(l.domain)}" target="_blank" rel="noopener">${esc(l.domain)}</a>`:'<span class="mut">未知</span>';
    const mail=l.email?esc(l.email):tag('u','未查到');
    const ph=l.phone?esc(l.phone):tag('u','未知');
    let ops='';
    if(l.status==='pending_confirm')ops=btn('确认入库 CRM','realLeadOk',l.id,1)+' '+btn('不跟进','discDrop',l.id);
    else if(l.in_crm)ops=btn('AI 起草开发信','discDraft',l.id,1)+' '+btn('批准排程','discApproveOut',l.id);
    return `<tr><td>${gTag} <b>${esc(l.name)}</b><div class="note" style="margin:0">${esc((p.fit&&p.fit.v)||l.ai_note||'')}</div></td><td>${site}</td><td>${mail}<br><small class="mut">${ph}</small></td><td>${esc(l.status)}</td><td>${ops}</td></tr>`;
  }).join('');

  const draftBox=draftPreview?`<div class="warnbox"><b>开发信草稿（${esc(draftPreview.generated_by)} · 客户 #${draftPreview.lead_id}）</b>
    <div style="margin:4px 0">主题：<b>${esc(draftPreview.subject)}</b></div>
    <pre class="js">${esc(draftPreview.body)}</pre>
    <div style="margin-top:6px">${btn('批准并按客户时区排程','discApproveOut',draftPreview.lead_id,1)} ${btn('关闭草稿','discCloseDraft')}</div></div>`:'';

  return `<h5>立即联网找客户（Gemini Google Search + 官网实时抓取核验）</h5>
    <div class="grid3" style="margin-bottom:6px">
      <select id="ds-preset">${presetOpts}</select>
      <input id="ds-kw" value="commercial lighting distributor track spotlight" placeholder="英文关键词">
      <div style="display:flex;gap:6px"><input id="ds-num" type="number" min="1" max="10" value="5" style="max-width:70px">${btn('立即联网找客户','discRun',null,1)}</div>
    </div>
    ${runBanner}${draftBox}
    <h5>发现的真实客户（待确认 → 入库 CRM → AI 开发信）</h5>
    <table class="t"><tr><th>客户与评级</th><th>核验官网</th><th>已抓到邮箱 / 电话</th><th>状态</th><th>操作</th></tr>${leadRows||'<tr><td colspan="5" class="mut">暂无线索，点击上方「立即联网找客户」开始挖掘</td></tr>'}</table>
    <h5>每日自动搜客计划（东南亚默认已启用）</h5>
    <table class="t"><tr><th>计划</th><th>市场</th><th>关键词</th><th>执行时间</th><th>状态</th><th>操作</th></tr>${campRows}</table>
    <h5>CSV / 表格批量导入（格式：公司名称,国家,官网,邮箱,电话,联系人）</h5>
    <div style="display:flex;gap:8px;align-items:flex-start"><textarea id="ds-csv" rows="2" placeholder="Lumina Co.,Vietnam,lumina.vn,sales@lumina.vn,+84901234567,Minh"></textarea>${btn('批量导入去重','discImportCsv')}</div>`;
};

Object.assign(A,{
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
    try{const r=await api(`/leads/${id}/outreach/draft`,{method:'POST',json:{max_touches:3}});
      const t0=(r.touches||[])[0]||{};
      draftPreview={lead_id:+id,generated_by:r.generated_by||'ai',subject:t0.subject||'',body:t0.body||''};
      await refreshData();renderReal();toast(`开发信已起草（${r.generated_by}）`);}catch(e){toast(e.message);}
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
