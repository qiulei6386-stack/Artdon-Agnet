/* Soulighting AI Workflow Center · js/api-research.js — 第 2 步深度背调报告预览、PDF 下载与人工审阅入库 */
'use strict';
(function(){
const SAPI=window.__slApi;if(!SAPI)return;
const {API,B,api,refreshData,renderReal}=SAPI;
let resPreview=null,resPoll=null;

function startResPoll(){
  if(resPoll)return;
  resPoll=setInterval(async ()=>{
    if(!B.tok||S.modal!=='real'){clearInterval(resPoll);resPoll=null;return;}
    await refreshData();
    if(resPreview){
      const cur=B.leads.find(x=>x.id===resPreview.id);
      if(cur&&cur.research_status==='done')resPreview=cur;
    }
    renderReal();
    if(!B.leads.some(l=>l.research_status==='running')&&!B.runs.some(r=>r.status==='running')){clearInterval(resPoll);resPoll=null;}
  },3000);
}
SAPI.startResPoll=startResPoll;

function extLink(u,txt){
  if(!u)return '<span class="mut">未查到（待核实）</span>';
  const href=/^https?:\/\//i.test(u)?u:'https://'+u;
  return `<a href="${esc(href)}" target="_blank" rel="noopener">${esc(txt||u)}</a>`;
}

function kvVal(v){return v?esc(v):'<span class="mut">未查到（待核实）</span>';}

SAPI.renderResearchBox=function(){
  if(!resPreview)return '';
  const ld=B.leads.find(x=>x.id===resPreview.id)||resPreview;
  const rj=ld.research_json||{};
  if(ld.research_status==='running'){
    return `<div class="warnbox"><b>正在对 ${esc(ld.name)} 执行深度背调…</b> 正在抓取官网产品页/案例页、调用 Gemini 联网检索并排版 A4 PDF，请稍候 10–25 秒。 ${btn('关闭','discCloseResearch')}</div>`;
  }
  if(!rj.executive_summary){
    return `<div class="warnbox"><b>${esc(ld.name)} 尚未完成深度背调</b> ${btn('立即执行深度背调','discResearch',ld.id,1)} ${btn('关闭','discCloseResearch')}</div>`;
  }
  const grade=rj.fit_grade||'B';
  const cp=rj.company_profile||{};
  const cv=rj.contacts_verified||{};
  const opp=rj.artdon_opportunity||{};
  const ext=rj.external_intel||{};
  const prods=rj.website_products||[];
  const cases=rj.project_cases||[];
  const matched=opp.matched_artdon_products||[];
  const unknowns=opp.risks_and_unknowns||[];
  const socials=(cv.socials||[]).map(s=>`${esc(s.platform)}: ${extLink(s.url)}`).join(' · ')||'<span class="mut">未查到</span>';

  const prodRows=prods.map(p=>`<tr><td><b>${esc(p.name)}</b></td><td>${esc(p.category||'')}</td><td>${esc(p.highlights||'')}</td><td>${extLink(p.url,'官网页面')}</td></tr>`).join('')
    ||'<tr><td colspan="4" class="mut">官网未直接列出产品页，请参考下方全网检索发现</td></tr>';
  const caseRows=cases.map(c=>`<tr><td><b>${esc(c.name)}</b></td><td>${esc(c.sector||'')}</td><td>${esc(c.details||'')}</td><td>${extLink(c.url,'案例链接')}</td></tr>`).join('')
    ||'<tr><td colspan="4" class="mut">官网未公开单独案例页，请参考全网检索或后续核实</td></tr>';
  const artRows=matched.map(m=>`<tr><td><b>${esc(m.name)}</b></td><td>${esc(m.reason||'')}</td><td>${extLink(m.url)}</td></tr>`).join('')
    ||'<tr><td colspan="3" class="mut">暂无匹配记录</td></tr>';
  const findList=(ext.key_findings||[]).map(x=>`<li>${esc(x)}</li>`).join('')||'<li class="mut">暂无额外公开情报</li>';
  const srcList=(ext.web_sources||[]).slice(0,6).map(s=>extLink(s.url,s.title||s.url)).join(' · ');

  const decisionBtns=ld.in_crm
    ?`${tag('f','已审阅并入库 CRM')} ${btn(ld.touch_count>0?'预览开发信':'AI 写开发信',ld.touch_count>0?'discPreview':'discDraft',ld.id,1)}`
    :`${btn('审阅无误 · 确认入库 CRM','realLeadOk',ld.id,1)} ${btn('确认入库 + AI 写开发信','discOnboardDraft',ld.id,1)} ${btn('不跟进（淘汰）','discDrop',ld.id)}`;

  return `<div class="pv" style="border-color:#4a5296;background:#191d2b;margin-bottom:12px">
    <div class="hd">
      ${tag(grade==='A'?'f':grade==='B'?'i':'u',`${grade}级 · 匹配 ${rj.fit_score||75}分`)}
      <b style="font-size:14.5px">${esc(ld.name)} · 深度背调报告</b>
      <span class="sp"></span>
      ${btn('打开 / 下载 A4 PDF','discOpenPdf',ld.id,1)}
      ${btn('重新背调','discResearch',ld.id)}
      ${btn('收起报告','discCloseResearch')}
    </div>
    <div class="note" style="color:#d6dcf0;margin:6px 0"><b>核心结论：</b>${esc(rj.executive_summary)}<br><b>Artdon 切入建议：</b>${esc(opp.pitch_angle||'')}</div>
    <table class="t">
      <tr><th>官网</th><td>${extLink(cv.website||ld.domain)}</td><th>客户类型</th><td>${kvVal(cp.business_type)}</td></tr>
      <tr><th>邮箱</th><td>${kvVal((cv.emails||[]).join(', '))}</td><th>电话 / WA</th><td>${kvVal((cv.phones||[]).concat(cv.whatsapp||[]).join(', '))}</td></tr>
      <tr><th>地址 / 规模</th><td>${kvVal([cp.headquarters_address,cp.scale_and_showrooms].filter(Boolean).join(' · '))}</td><th>合作品牌/决策人</th><td>${kvVal([cp.brands_carried,cp.decision_makers].filter(Boolean).join(' · '))}</td></tr>
      <tr><th>社媒账号</th><td colspan="3">${socials}</td></tr>
    </table>
    <h5>客户官网主营产品（${prods.length} 项）</h5>
    <table class="t"><tr><th>产品/系列</th><th>分类</th><th>摘要</th><th>链接</th></tr>${prodRows}</table>
    <h5>客户项目案例（${cases.length} 项）</h5>
    <table class="t"><tr><th>案例名称</th><th>场景</th><th>详情</th><th>链接</th></tr>${caseRows}</table>
    <h5>全网公开情报（Gemini Google Search）</h5>
    <ul style="margin:4px 0 6px 18px;padding:0;font-size:12.5px">${findList}</ul>
    ${srcList?`<div class="note">检索引用来源：${srcList}</div>`:''}
    <h5>Artdon 官网产品匹配与待核实清单</h5>
    <table class="t"><tr><th>Artdon 产品</th><th>推荐理由</th><th>链接</th></tr>${artRows}</table>
    ${unknowns.length?`<div class="note"><b>待人工核实：</b>${unknowns.map(esc).join('；')}</div>`:''}
    <div class="acts" style="margin-top:10px;padding-top:8px;border-top:1px dashed var(--line)">${decisionBtns}</div>
  </div>`;
};

async function openPdf(leadId){
  try{
    const r=await fetch(`${API}/leads/${leadId}/dossier.pdf`,{headers:{Authorization:'Bearer '+B.tok}});
    if(!r.ok){const j=await r.json().catch(()=>({}));return toast(j.detail||'PDF 获取失败');}
    const url=URL.createObjectURL(await r.blob());
    const w=window.open(url,'_blank');
    if(!w){const a=document.createElement('a');a.href=url;a.download=`artdon_dossier_lead_${leadId}.pdf`;a.click();}
  }catch(e){toast(e.message);}
}

Object.assign(A,{
  async discResearch(id){
    toast('已启动深度背调（抓取官网产品/案例 + 联网检索 + PDF 生成）…');
    try{
      await api(`/leads/${id}/research`,{method:'POST'});
      const ld=B.leads.find(x=>x.id===+id)||{id:+id,name:`客户 #${id}`};
      resPreview=Object.assign({},ld,{research_status:'running'});
      B.tab='discover';await refreshData();renderReal();startResPoll();
    }catch(e){toast(e.message);}
  },
  async discResearchAll(){
    toast('正在批量启动未背调客户深度调查与 PDF 生成…');
    try{
      const r=await api('/leads/research-pending',{method:'POST'});
      await refreshData();renderReal();if(r.queued>0)startResPoll();
      toast(r.queued?`已加入背调队列：${r.queued} 家客户`:'当前没有待背调客户');
    }catch(e){toast(e.message);}
  },
  async discViewResearch(id){
    try{
      const r=await api(`/leads/${id}/research`);
      resPreview=r;B.tab='discover';await refreshData();renderReal();
      const mb=document.querySelector('#modal .mb');if(mb)mb.scrollTop=0;
      if(r.research_status==='running')startResPoll();
    }catch(e){toast(e.message);}
  },
  discOpenPdf(id){openPdf(id);},
  discCloseResearch(){resPreview=null;renderReal();}
});
})();
