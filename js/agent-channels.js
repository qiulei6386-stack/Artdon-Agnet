/* Soulighting AI Workflow Center · js/agent-channels.js — 视图 2：渠道（实际搜索方式、可用状态、所需配置、最近执行结果）与「导入」「收到线索」入口 */
'use strict';
(function(){
const SAPI=window.__slApi,AG=window.AG;if(!SAPI||!AG)return;
const {api}=SAPI;
const GROUPS=[['web','网页与企业官网'],['google_maps','Google Maps · 背调街景与商家图'],['linkedin','LinkedIn'],['instagram','Instagram · 公开商业主页'],['youtube','YouTube'],['contacts','决策人直连邮箱 API（Apollo / Hunter · 可选）']];
const EXT=[['行业展会','部分可用','目前通过「网页」渠道的「展会名录」来源词检索公开参展商名单；展会方提供的名单请用 CSV 导入'],
  ['行业协会','部分可用','同上，通过「网页」渠道的「行业协会」来源词检索'],
  ['经销商名录','部分可用','同上，通过「网页」渠道的「经销商名录」来源词检索；指定公开名录可另行接入']];

function methodRow(c){
  const last=c.last,q=c.quota;
  const qBadge=q?` ${tag(q.remaining>5?'f':'i',`剩余 ${q.remaining}/${q.available} credits`)}${q.reset_date?` <small class="mut">(${esc(q.plan||'Free')} · ${esc(q.reset_date)} 重置)</small>`:''}`:'';
  return `<div class="ag-ch"><div class="ag-chh"><b>${esc(c.label)}</b>${AG.st(c.state)}${qBadge}</div>
    <dl class="kvg"><dt>实际方式</dt><dd>${esc(c.label)}</dd><dt>所需配置</dt><dd>${esc(c.needs)}</dd>
    <dt>最近执行</dt><dd>${last?`${AG.st(last.status)} 命中 ${last.hit_count} 条 · ${esc(AG.fmtIn(last.finished_at))} · <a href="#" data-act="agRun" data-v="${last.run_id}">运行 #${last.run_id}</a>${last.sample?' <span class="tag tg-u">本地样例</span>':''}${last.error?`<br><span class="bad">${esc(last.error)}</span>`:''}`:'<span class="mut">还没有执行记录</span>'}</dd></dl></div>`;
}
AG.views=AG.views||{};
AG.views.channels=()=>{
  const chs=AG.data.channels;
  const groups=GROUPS.map(([k,l])=>`<div class="ag-card"><div class="ag-h"><b>${l}</b></div>${chs.filter(c=>c.channel===k).map(methodRow).join('')||'<div class="note">加载中…</div>'}
    ${k==='linkedin'?'<div class="note">只处理公开企业资料或获授权的数据。网页检索命中、人工导入和授权接口分别计数；限制性查询没有结果时如实显示为「成功 · 零结果」。</div>':''}
    ${k==='google_maps'?`<div class="note">用于深度背调时自动抓取客户门头街景（Street View）与 Google 商家展厅实拍图，并嵌入 A4 背调 PDF 报告。</div>
      <div class="frow"><input id="ag-gm-key" type="password" placeholder="粘贴 Google Maps API Key（只保存在服务器）" style="max-width:340px">${btn('保存','agGmKey',null,1)}</div>`:''}
    ${k==='instagram'?'<div class="note">无需 Meta 官方审核：通过公开搜索检索商业照明展厅、工程商、设计师 Instagram 主页，并核验其关联企业官网。</div>':''}
    ${k==='contacts'?`<div class="note">用于对已找到官网域名反查老板 / 采购总监实名邮箱与领英链接；Apollo 与 Hunter 均支持免费套餐，只保存在服务器。</div>
      <div class="frow"><input id="ag-apollo-key" type="password" placeholder="粘贴 Apollo.io API Key（可选）" style="max-width:300px">${btn('保存 Apollo','agApolloKey',null,1)}
        <input id="ag-hunter-key" type="password" placeholder="粘贴 Hunter.io API Key（可选）" style="max-width:300px">${btn('保存 Hunter','agHunterKey',null,1)}</div>`:''}
    ${k==='youtube'?`<div class="note">视频能在某地观看、标题带某个地名，都不能证明公司在那里；归属某家公司需要频道简介写明官网或官网链接到该频道。</div>
      <div class="frow"><input id="ag-yt-key" type="password" placeholder="粘贴 YouTube Data API Key（只保存在服务器）" style="max-width:340px">${btn('保存','agYtKey',null,1)}</div>`:''}</div>`).join('');
  const imp=`<div class="ag-card"><div class="ag-h"><b>导入</b><small class="mut">销售手里已有的线索</small></div>
    <div class="ag-sub">LinkedIn 企业页链接（标为「人工导入」，同样走官网核验与去重）</div>
    <div class="fgrid"><label>国家<input id="ag-imp-country" value="Vietnam"></label><label>时区<input id="ag-imp-tz" value="Asia/Ho_Chi_Minh"></label>
      <label class="full">每行一条：链接, 公司名, 官网（后两项可空）<textarea id="ag-imp-links" rows="3" placeholder="https://www.linkedin.com/company/xxx, XXX Lighting, https://xxx.com"></textarea></label></div>
    <div class="frow">${btn('导入并核验','agImport',null,1)}</div>
    <div class="note">CSV 名单、展会名单：画布「客户搜寻」工作区 → 批量导入名单（CSV）。</div></div>`;
  const inbound=`<div class="ag-card"><div class="ag-h"><b>收到线索</b><small class="mut">客户主动来找</small></div>
    <div class="cl"><div class="ci"><b>官网询盘</b><small>表单 Webhook · 规划中（系统集成里已登记）</small></div><div class="ci"><b>邮件</b><small>收件箱解析 · 规划中</small></div>
    <div class="ci"><b>WhatsApp</b><small>Meta WhatsApp Cloud API · <a href="#" data-act="work" data-v="wa">点击配置 Webhook 与 Token</a></small></div></div></div>`;
  const ext=`<div class="ag-card"><div class="ag-h"><b>扩展渠道</b></div><div class="cl">${EXT.map(([n,s,d])=>`<div class="ci"><b>${n}</b><small>${d}</small><span class="ops">${tag(s==='规划中'?'u':'i',s)}</span></div>`).join('')}</div></div>`;
  return [['g',groups],['imp',imp],['in',inbound],['ext',ext]];
};
Object.assign(A,{
  async agGmKey(){const el=$('#ag-gm-key'),k=el.value.trim();try{await api('/discovery/channels/google_maps/credential',{method:'PUT',json:{api_key:k}});el.value='';toast(k?'Google Maps Key 已保存到服务器':'已清除 Google Maps Key');AG.load(['channels']);}catch(e){toast(e.message);}},
  async agYtKey(){const el=$('#ag-yt-key'),k=el.value.trim();try{await api('/discovery/channels/youtube/credential',{method:'PUT',json:{api_key:k}});el.value='';toast(k?'YouTube Key 已保存到服务器':'已清除 YouTube Key');AG.load(['channels']);}catch(e){toast(e.message);}},
  async agApolloKey(){const el=$('#ag-apollo-key'),k=el.value.trim();try{await api('/discovery/channels/apollo/credential',{method:'PUT',json:{api_key:k}});el.value='';toast(k?'Apollo Key 已保存到服务器':'已清除 Apollo Key');AG.load(['channels']);}catch(e){toast(e.message);}},
  async agHunterKey(){const el=$('#ag-hunter-key'),k=el.value.trim();try{await api('/discovery/channels/hunter/credential',{method:'PUT',json:{api_key:k}});el.value='';toast(k?'Hunter Key 已保存到服务器':'已清除 Hunter Key');AG.load(['channels']);}catch(e){toast(e.message);}},
  async agImport(){
    const items=$('#ag-imp-links').value.split('\n').map(l=>l.split(',').map(s=>s.trim())).filter(a=>a[0]).map(([url,name,website])=>({url,name:name||'',website:website||''}));
    if(!items.length)return toast('请粘贴至少一条 LinkedIn 企业页链接');
    try{const r=await api('/discovery/imports',{method:'POST',json:{kind:'linkedin',country:$('#ag-imp-country').value.trim(),timezone:$('#ag-imp-tz').value.trim(),items,client_token:'i'+Date.now()}});
      toast('已导入，正在核验');AG.openAt('run',r.run_id);}catch(e){toast('没有成功：'+e.message);}}
});
})();
