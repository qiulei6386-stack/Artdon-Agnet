/* Soulighting AI Workflow Center · js/panel.js — 右侧统一工作区（顶部客户切换与抽屉 + 各 AGENT 固定/可调宽属性面板） */
'use strict';
function frontier(sc,f){
  let last=null;
  for(const id of sc.order){const d=sc.defs[id];if(d.kind==='res'||d.agg)continue;const w=vw(sc,f,id);last={id,w};if(w.n.status!=='done')return last;}
  return last;
}
const needsMe=(sc,f)=>sc.order.some(id=>{const n=f.nodes[id];return n&&(n.status==='review'||n.status==='failed');});
const stepNo=(sc,id)=>sc.order.filter(x=>sc.defs[x].kind!=='res').indexOf(id)+1;
function setSecs(el,secs){
  const keys=secs.map(s=>s[0]).join('|');
  if(el._k!==keys){el._k=keys;el.innerHTML=secs.map(()=>'<div></div>').join('');el._c=[...el.children];}
  secs.forEach((s,i)=>setHTML(el._c[i],s[1]));
}

function renderSide(sc,f){
  const pc=$('#pCust'),pl=$('#pCustList'),real=sc.flows.filter(x=>!(x.realLead&&x.realLead.id===0)&&x.id!=='loading');
  const show=sc.id==='lead'||real.length>1;
  pc.hidden=!show;
  if(!show){pl.hidden=true;return;}
  const rl=f&&f.realLead&&f.realLead.id?f.realLead:null,rj=(rl&&rl.research_json)||{},fr=f?frontier(sc,f):null;
  const hideEx=typeof getHideExisting==='function'&&getHideExisting();
  const visReal=hideEx?real.filter(x=>!isSystemExistingLead(x.realLead)):real,navReal=visReal.length?visReal:real;
  const gl=(rl&&rl.customer_level)||'',g=gl||(rj.fit_grade||((rl&&rl.profile_json&&rl.profile_json.fit_grade&&rl.profile_json.fit_grade.v)||'')),score=rj.fit_score||((rl&&rl.profile_json&&rl.profile_json.fit_score&&rl.profile_json.fit_score.v)||'');
  const crmCode=rl&&rl.gz_customer_code?(rl.gz_sync_status==='linked_existing'?` · CRM已有 ${rl.gz_customer_code}`:` · ${rl.gz_customer_code}`):'';
  const sub=rl?`${rl.country||'—'}${score?' · '+score+'分':''}${crmCode} · ${fr?sc.lay[fr.id].name:''}`:'暂无真实客户';
  setHTML(pc,`<button class="sm" data-act="pickRel" data-v="-1" title="上一家"${navReal.length<2?' disabled':''}>‹</button>`
    +`<button class="cust-pill" data-act="custToggle" title="展开/收起全部客户名单">`
    +`<span class="g ${gl?'pl-'+gl:'g-'+g}" data-notr>${esc(gl?gzLevelShort(gl):(g||'·'))}</span>`
    +`<span class="meta-t"><b data-notr>${esc(rl?rl.name:'暂无客户')}</b><small>${esc(sub)}</small></span>`
    +`<span class="dim">${S.custOpen?'▲':'▼'}</span></button>`
    +`<button class="sm" data-act="pickRel" data-v="1" title="下一家"${navReal.length<2?' disabled':''}>›</button>`
    +`<button class="sm" data-act="custToggle">${S.custOpen?'收起':`名单(${visReal.length})`}</button>`
    +`<button class="pri sm" data-act="findOpen" title="打开找客户">＋找</button>`);

  pl.hidden=!S.custOpen;
  if(!S.custOpen)return;
  if(!pl._init){
    pl._init=true;
    pl.innerHTML='<div class="cl-tools"><input id="custQ" type="search" placeholder="筛选：公司名 / 国家 / 编号"><button class="ghost sm" data-act="realRefresh" title="刷新">↻</button></div><div class="cl-tabs" id="custTabs"></div><div id="custRows" style="display:flex;flex-direction:column;gap:4px"></div>';
  }
  const rows=real.map(x=>({x,i:sc.flows.indexOf(x),fr:frontier(sc,x),need:needsMe(sc,x),crm:!!(x.realLead&&x.realLead.in_crm),sysEx:isSystemExistingLead(x.realLead)}));
  const fMode=S.custF||'all',q=(S.custQ||'').trim().toLowerCase();
  const exCnt=rows.filter(r=>r.sysEx).length,visRows=hideEx?rows.filter(r=>!r.sysEx):rows;
  const nTodo=visRows.filter(r=>r.need).length,nCrm=rows.filter(r=>r.crm).length;
  setHTML($('#custTabs'),[['all',`全部 ${visRows.length}`],['todo',`待处理 ${nTodo}`],['crm',`已入库 ${nCrm}`]].map(([k,t])=>`<button class="${fMode===k?'on':''}" data-act="custF" data-v="${k}">${t}</button>`).join('')
    +`<button class="rv-hide-btn${hideEx?' on':''}" data-act="custHideEx" title="隐藏系统已有客户">${hideEx?'👁 已隐藏':'🙈 隐藏已有'}${exCnt?`(${exCnt})`:''}</button>`);
  const filtered=rows.filter(r=>{
    if(hideEx&&fMode!=='crm'&&r.sysEx)return false;
    if(fMode==='todo'&&!r.need)return false;
    if(fMode==='crm'&&!r.crm)return false;
    if(!q)return true;
    const lead=r.x.realLead||{};
    return `${r.x.label} ${lead.country||''} ${lead.domain||''} ${lead.gz_customer_code||''}`.toLowerCase().includes(q);
  });
  const listHtml=!real.length?'<div class="sd-empty">暂无客户，点击「＋找」开始搜索。</div>'
    :!filtered.length?`<div class="sd-empty">${hideEx&&exCnt?'系统已有客户已隐藏，可点上方取消隐藏':'没有符合条件的客户'}</div>`
    :filtered.map(r=>{const x=r.x,lead=x.realLead||{},jr=lead.research_json||{},gl=lead.customer_level||'',gr=gl||jr.fit_grade||'',scTxt=jr.fit_score||((lead.profile_json&&lead.profile_json.fit_score&&lead.profile_json.fit_score.v)||'');
      const gzTag=lead.gz_customer_code?(lead.gz_sync_status==='linked_existing'?` · CRM已有 ${esc(lead.gz_customer_code)}`:` · ${esc(lead.gz_customer_code)}`):lead.in_crm?' · CRM':'';
      return `<button class="sd-it${r.i===sc.fi?' on':''}${r.need?' need':''}" data-act="pick" data-v="${r.i}"><span class="g ${gl?'pl-'+gl:'g-'+gr}" data-notr>${esc(gl?gzLevelShort(gl):(gr||'·'))}</span><span class="nm" data-notr>${esc(lead.name||x.label)}</span><small>${esc((lead.country||'')+(scTxt?' '+scTxt+'分':''))}</small><span class="st s-${r.fr.w.cls}">${esc(sc.lay[r.fr.id].name)} · ${esc(r.fr.w.txt)}${gzTag}</span></button>`;}).join('');
  setHTML($('#custRows'),listHtml);
}

function renderResR1(){
  const B=window.__slApi&&window.__slApi.B;
  if(!B||!B.tok)return '<div class="note">登录后显示已同步到广州 CRM（SUKIE）的正式客户。</div>';
  const list=B.leads.filter(l=>l.in_crm);
  if(!list.length)return '<div class="note">暂无已入库客户。请在「审阅入库」节点确认后自动同步至广州 CRM（SUKIE）。</div>';
  return `<div class="ps"><h4>已入库正式 CRM 客户 · 共 ${list.length} 家（归属 SUKIE）</h4><div class="cl">`
    +list.map(l=>{
      const st=l.gz_sync_status==='synced'?tag('f',`广州 ${l.gz_customer_code}`):l.gz_sync_status==='linked_existing'?tag('m',`已关联 ${l.gz_customer_code}`):l.gz_sync_status==='failed'?tag('x','同步失败'):tag('i','待同步广州');
      return `<div class="ci"><b>${esc(l.name)}</b><small>${esc(l.country||'')} · ${esc(l.domain||l.email||'')} · ${esc(l.gz_owner_name||'SUKIE')}</small><span class="ops">${st}<button class="sm" data-act="discReview" data-v="${l.id}">查看</button></span></div>`;
    }).join('')+'</div></div>';
}

function renderPop(sc,f,vs){
  const id=S.sel,d=id&&sc.defs[id],rz=$('#popResize'),ro=$('#popOpenBtn');
  if(!d){pop.hidden=true;if(rz)rz.hidden=true;if(ro)ro.hidden=false;return;}
  pop.hidden=false;if(rz)rz.hidden=false;if(ro)ro.hidden=true;
  const l=sc.lay[id],H=$('#pHead'),P=$('#pProg'),LV=$('#pLive'),Bd=$('#pBody'),X=$('#pX'),AC=$('#pAct'),E=$('#pEv'),ED=$('#pEdit');
  const api=window.__slApi,w=vs[id],live=d.kind!=='res'&&(sc.id==='lead'||id==='ppt'||id==='gpt'||!['doc'].includes(sc.id))&&isLive()&&api.panel?api.panel(id,w.c,w):null;
  const gh=window.GA&&GA.HAND&&GA.HAND[id]&&isLive()?`<button class="ghost ga-handb" data-act="gaHand" data-v="${id}" title="把这个节点的记录交给 GPT Agent">交给 GPT</button>`:'';
  const sz=d.kind!=='res'?`<span class="nsz" title="调整该 AGENT 节点大小"><button class="ghost" data-act="nodeScale" data-v="-0.15" title="缩小 15%">−</button><button class="ghost nsz-v" data-act="nodeScale" data-v="0" title="恢复 100%">${Math.round((l.s||1)*100)}%</button><button class="ghost" data-act="nodeScale" data-v="0.15" title="放大 15%">＋</button></span>`:'';
  const tools=sz+gh+`<button class="ghost" data-act="popWide" title="快速切换宽/窄（也可拖动左边缘任意调宽）">↔</button><button class="ghost" data-act="close" aria-label="关闭工作区">✕</button>`;
  if(d.kind==='res'){
    setHTML(H,`<h3><span class="t">${esc(l.name)}</span>${tools}</h3><div class="meta">关联系统资源 · 点击下方可切换</div>`);
    setHTML(P,'');setSecs(LV,[]);
    setHTML(Bd,`<div class="kv"><div>${esc(d.desc)}</div></div>`+(id==='r1'?renderResR1():''));
    setHTML(X,'');setHTML(AC,'');setHTML(E,'');
  }else{
    const n=w.n,c=w.c,pc=Math.round(n.progress*100),why=whyLine(w),mi=window.AGENT_RECS?window.AGENT_RECS.modelInfo(id,d):null;
    const nav=sc.order.filter(x=>sc.defs[x].kind!=='res').map(x=>`<button class="s-${vs[x].cls}${x===id?' on':''}" data-act="sel" data-v="${x}">${stepNo(sc,x)} ${esc(sc.lay[x].name)}</button>`).join('');
    setHTML(H,`<h3><span class="rbw st-${w.cls}${w.held?' held':''}">${robotSVG(sc.id,id,'p')}</span><span class="t">${stepNo(sc,id)} · ${esc(l.name)}</span><span class="badge s-${w.cls}">${esc(w.txt)}</span>${tools}</h3>
      <div class="meta">${mi?`<span class="mtag m-${mi.cls}" title="${esc(mi.full)}">${esc(mi.label)}</span> · `:''}机器人：${robotMood(w)}${d.agg?'':' · <b data-notr>'+esc(f.label)+'</b>'}${n.attempt>1?' · 第 '+n.attempt+' 次执行':''}</div><div class="nav">${nav}</div>`);
    if(H._nav!==id){H._nav=id;const on=H.querySelector('.nav .on');if(on&&on.scrollIntoView)on.scrollIntoView({block:'nearest',inline:'center'});}
    const rec=(w.cls!=='run'&&window.AGENT_RECS)?window.AGENT_RECS.renderBox(sc,f,id,w):'';
    if(live){setHTML(P,rec);setSecs(LV,live);setHTML(Bd,'');setHTML(X,'');setHTML(AC,'');}
    else{
      setSecs(LV,[]);
      const prog=n.status==='running'&&!w.held?`<div class="pg"><i style="width:${pc}%"></i></div><div class="pgt">进度 ${pc}%${n.pending?' · 等待模型返回':''}</div>`:n.status==='queued'?`<div class="pgt">排队中，预计 ${Math.ceil(n.timer)} 秒后开始（模拟）</div>`:'';
      setHTML(P,rec+prog);
      const acts=(d.acts?d.acts(c):[]).slice();if(n.status==='failed'){acts.unshift(B('重试','retry',id,1));if(n.aiErr)acts.push(B('改用演示输出','useDemo',id),B('模型设置','work','cfg'));}
      else if(d.ai&&T(d.ai,c))acts.push(B('模型设置','work','cfg'));
      setHTML(AC,acts.length?`<div class="hero h-${w.cls}"><div class="ht">${esc(taskLine(w))}</div>${why?`<div class="hd">${esc(why)}</div>`:''}<div class="acts">${acts.map(a=>btn(esc(a.t),a.a,a.v,a.p)).join('')}</div></div>`:'');
      setHTML(Bd,`${acts.length?'':`<div class="kv"><label>当前任务</label><div>${esc(taskLine(w))}</div></div>`}
        <div class="kv"><label>输入</label><div>${esc(T(d.inp,c))}</div></div>
        <div class="kv"><label>处理内容</label><div>${esc(d.proc||'')}</div></div>
        ${aiLine(c)?`<div class="kv"><label>模型</label><div>${esc(aiLine(c))}</div></div>`:''}
        <div class="kv"><label>输出</label><div>${n.status==='done'||d.agg?esc(T(d.out,c)):'<span class="dim">尚未产生</span>'}</div></div>
        ${why&&!acts.length?`<div class="kv"><label>等待原因</label><div>${esc(why)}</div></div>`:''}`);
      let x=d.extra?d.extra(c):'';
      if(d.preview){const ready=n.status==='done'||n.status==='review';x+='<span class="sec">示例预览</span>'+(ready?'<div class="thumbs">'+d.preview.map(k=>`<button class="thumb" data-act="preview" data-v="${k}">${ART[k].svg()}<span>${ART[k].tag}</span></button>`).join('')+'</div>':'<div class="note">节点完成后可预览。</div>');}
      setHTML(X,x);
    }
    const lg=S.log.filter(e=>e.sc===sc.id&&e.id===id&&(d.agg||!e.f||e.f===f.id)).slice(-4).reverse();
    setHTML(E,lg.length?`<span class="sec" style="margin-top:10px">最近事件</span><ul class="evs">${evHTML(lg)}</ul>`:'');
  }
  const ek=S.mode==='edit'?sc.id+id:'';
  if(pop._edit!==ek){pop._edit=ek;
    ED.innerHTML=!ek?'':`<div class="fm"><span class="sec">编辑节点（示例参数）</span>
      <label>节点名称<input data-ed="name" value="${esc(trv(l.name))}"></label>
      ${d.kind!=='res'&&!d.durOf?`<label>处理时长（秒）<input data-ed="dur" type="number" min="1" max="60" value="${l.dur}"></label>`:''}
      ${l.params.map((p,i)=>`<label>${esc(p.label)}<input data-ed="p${i}" value="${esc(trv(p.v))}"></label>`).join('')}
      <div class="note">修改立即生效；增删节点与连线是规划中的功能。</div></div>`;}
}
