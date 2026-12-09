/* Soulighting AI Workflow Center · js/adm-funnel.js — 系统后台「转化漏斗」：同一批客户从找到到成交走到了哪一步、按国家 / 渠道 / 搜索计划拆分、每周趋势 */
'use strict';
(function(){
const SAPI=window.__slApi,ADM=window.ADM;if(!SAPI||!ADM)return;
const {api}=SAPI;
const FN=window.FN={days:90,country:'',by:'country',data:null,key:'',loading:false,err:''};
const RANGES=[[30,'近 30 天'],[90,'近 90 天'],[0,'全部']];
const BY=[['country','国家'],['channel','搜索渠道'],['plan','搜索计划']];
const WK=[['leads','新增线索'],['researched','完成背调'],['sent','发出开发信'],['replies','客户回复']];
const pct=v=>v==null?'—':v+'%';
const fmt=n=>Number(n||0).toLocaleString('en-US');
async function load(){const k=FN.days+'|'+FN.country;if(FN.loading||FN.key===k&&FN.data)return;FN.loading=true;FN.err='';
  try{FN.data=await api(`/funnel?days=${FN.days}&country=${encodeURIComponent(FN.country)}`);FN.key=k;}catch(e){FN.err=e.message;}
  FN.loading=false;if(ADM.open&&ADM.view==='funnel')ADM.render();}
function funnel(st){
  const max=Math.max(1,...st.map(s=>s.n));
  return `<div class="fn-funnel" role="table" aria-label="转化漏斗">${st.map((s,i)=>{const w=s.n?Math.max(.6,s.n/max*100):0;
    return `<div class="fn-row" role="row"><span class="fn-lab" role="rowheader">${esc(s.label)}</span>
      <span class="fn-track"><i class="fn-bar" style="width:${w}%" data-tip="${esc(s.label)}：${fmt(s.n)} 家${s.from_top!=null?` · 占全部线索 ${s.from_top}%`:''}"></i><b class="fn-val">${fmt(s.n)}</b></span>
      <span class="fn-conv">${i&&s.from_prev!=null?`<small>上一步的</small> ${pct(s.from_prev)}`:i?'—':''}${s.skipped?`<small class="fn-skip">另有 ${fmt(s.skipped)} 家跳过上一步</small>`:''}</span></div>`;}).join('')}</div>`;
}
function mini(key,label,weeks,vals){
  const max=Math.max(1,...vals),W=240,H=64,n=vals.length,bw=Math.min(14,(W-(n-1)*2)/n),gap=(W-n*bw)/Math.max(1,n-1),sum=vals.reduce((a,b)=>a+b,0);
  const bars=vals.map((v,i)=>{const h=v?Math.max(2,v/max*(H-4)):0,x=i*(bw+gap),y=H-h,r=Math.min(4,h/2,bw/2);
    const d=h?`M${x},${H}V${y+r}Q${x},${y} ${x+r},${y}H${x+bw-r}Q${x+bw},${y} ${x+bw},${y+r}V${H}Z`:'';
    return `<g data-tip="${esc(label)} · ${weeks[i].slice(5)} 那周：${fmt(v)}"><rect class="fn-hit" x="${x-gap/2}" y="0" width="${bw+gap}" height="${H}"/>${d?`<path class="fn-col" d="${d}"/>`:''}</g>`;}).join('');
  return `<div class="fn-mini"><div class="fn-mini-h"><b>${esc(label)}</b><small>12 周共 ${fmt(sum)} · 最高一周 ${fmt(max===1&&!vals.some(v=>v)?0:max)}</small></div>
    <svg viewBox="0 0 ${W} ${H+1}" preserveAspectRatio="none" role="img" aria-label="${esc(label)}每周数量"><line class="fn-base" x1="0" y1="${H+.5}" x2="${W}" y2="${H+.5}"/>${bars}</svg>
    <div class="fn-mini-x"><span>${weeks[0]?weeks[0].slice(5):''}</span><span>本周</span></div></div>`;
}
function table(rows){
  if(!rows.length)return ADM.empty('这段时间没有线索');
  const best=Math.max(...rows.filter(r=>r.sent>=3).map(r=>r.reply_rate||0),0);
  return `<table class="adm-t fn-t"><thead><tr><th>${BY.find(b=>b[0]===FN.by)[1]}</th><th class="num">线索</th><th class="num">背调</th><th class="num">入库</th><th class="num">发信</th><th class="num">回复</th><th class="num">报价</th><th class="num">成交</th><th class="num">入库率</th><th class="num">回复率</th></tr></thead>
    <tbody>${rows.map(r=>`<tr><td data-notr>${esc(r.name)}</td>${['found','researched','onboarded','sent','replied','quoted','won'].map(k=>`<td class="num">${fmt(r[k])}</td>`).join('')}
      <td class="num">${pct(r.onboard_rate)}</td><td class="num">${r.reply_rate!=null&&best&&r.reply_rate===best?`<b>${pct(r.reply_rate)}</b> ${tag('f','最高')}`:pct(r.reply_rate)}</td></tr>`).join('')}</tbody></table>
    <small class="mut">回复率 = 回复 ÷ 已发信；发信少于 3 家的不参与「最高」比较。</small>`;
}
ADM.views.funnel=()=>{
  const k=FN.days+'|'+FN.country;if(FN.key!==k||!FN.data)load();
  const d=FN.data,filt=`<div class="adm-bar fn-filters"><div class="adm-chips">${RANGES.map(([v,t])=>`<button class="${FN.days===v?'on':''}" data-act="fnDays" data-v="${v}">${t}</button>`).join('')}</div>
    <select id="fn-country" aria-label="国家"><option value="">全部国家</option>${((d&&d.countries)||[]).map(c=>`<option${c===FN.country?' selected':''} data-notr>${esc(c)}</option>`).join('')}</select>${FN.loading?'<small class="mut">正在计算…</small>':''}</div>`;
  if(!d)return [['f',filt],['b',FN.err?`<div class="adm-warn">读取失败：${esc(FN.err)}</div>`:'<div class="adm-card"><div class="note">正在计算…</div></div>']];
  const s=d.side,st=d.stages,top=st[0].n,rr=s.reply_rate;
  const tiles=[['开发信等审批',s.pend_mail,s.pend_mail?'发出后才会有回复':'没有待审批','hot'],['背调完成待入库',s.awaiting,'等你决定是否入库',''],['退信',s.bounced,'邮箱无效',''],['退订',s.optout,'不再联系',''],['不跟进',s.dropped,'人工标记','']]
    .map(([l,n,sub,cls])=>`<div class="adm-kpi ${n&&cls?cls:''}"><b>${fmt(n)}</b><span>${l}</span><small>${sub}</small></div>`).join('');
  const scope=`${RANGES.find(r=>r[0]===FN.days)[1]}${FN.country?' · '+esc(FN.country):''}找到的 ${fmt(top)} 家客户`;
  return [['f',filt],
    ['h',`<div class="adm-card fn-card"><h4>转化漏斗 <small class="mut">${scope}，现在各走到了哪一步</small><span class="sp"></span><span class="fn-hero"><b>${pct(rr)}</b><small>客户回复率（回复 ÷ 已发信）</small></span></h4>${funnel(st)}
      <small class="mut">每一行是同一批客户里走到这一步的数量；右侧是相对上一步的转化率。</small></div>`],
    ['k',`<div class="adm-kpis fn-side">${tiles}</div>`],
    ['w',`<div class="adm-card fn-card"><h4>每周趋势 <small class="mut">最近 12 周，按事情发生的那周统计；四张图各用自己的刻度</small></h4><div class="fn-minis">${WK.map(([k,l])=>mini(k,l,d.weekly.weeks,d.weekly[k])).join('')}</div></div>`],
    ['t',`<div class="adm-card"><h4>拆开看 <span class="sp"></span><div class="adm-chips">${BY.map(([k,l])=>`<button class="${FN.by===k?'on':''}" data-act="fnBy" data-v="${k}">${l}</button>`).join('')}</div></h4>${table(d.by[FN.by]||[])}</div>`]];
};
Object.assign(A,{fnDays(v){FN.days=+v;ADM.render();},fnBy(v){FN.by=v;ADM.render();}});
document.addEventListener('change',e=>{if(e.target.id==='fn-country'){FN.country=e.target.value;ADM.render();}});
/* 悬停提示：所有带 data-tip 的柱子共用一个浮层 */
let tip;const tipEl=()=>tip||(tip=Object.assign(document.createElement('div'),{className:'fn-tip'}),document.body.append(tip),tip);
document.addEventListener('mouseover',e=>{const t=e.target.closest&&e.target.closest('.fn-card [data-tip]');const el=tipEl();if(!t){el.hidden=true;return;}el.textContent=t.dataset.tip;el.hidden=false;});
document.addEventListener('mousemove',e=>{if(tip&&!tip.hidden){tip.style.left=Math.min(innerWidth-tip.offsetWidth-8,e.clientX+12)+'px';tip.style.top=(e.clientY+14)+'px';}});
})();
