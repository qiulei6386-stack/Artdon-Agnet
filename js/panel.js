/* Soulighting AI Workflow Center · js/panel.js — 左侧客户列表与右侧节点工作区（每个节点各自一块内容，不共用弹窗） */
'use strict';
/* 某位客户当前停在哪一步：第一个尚未完成的节点 */
function frontier(sc,f){
  let last=null;
  for(const id of sc.order){const d=sc.defs[id];if(d.kind==='res'||d.agg)continue;const w=vw(sc,f,id);last={id,w};if(w.n.status!=='done')return last;}
  return last;
}
const needsMe=(sc,f)=>sc.order.some(id=>{const n=f.nodes[id];return n&&(n.status==='review'||n.status==='failed');});
const stepNo=(sc,id)=>sc.order.filter(x=>sc.defs[x].kind!=='res').indexOf(id)+1;
/* 把若干带 key 的内容块写进容器：只有内容变了的那一块才会重写，输入框、iframe 不会因为别处刷新而被重置 */
function setSecs(el,secs){
  const keys=secs.map(s=>s[0]).join('|');
  if(el._k!==keys){el._k=keys;el.innerHTML=secs.map(()=>'<div></div>').join('');el._c=[...el.children];}
  secs.forEach((s,i)=>setHTML(el._c[i],s[1]));
}
function renderSide(sc,f){
  const sd=$('#side'),show=sc.id==='lead'||sc.flows.length>1;sd.hidden=!show;if(!show)return;
  const q=($('#sdQ').value||'').trim().toLowerCase(),real=sc.flows.filter(x=>!(x.realLead&&x.realLead.id===0)&&x.id!=='loading');
  const rows=real.map(x=>({x,i:sc.flows.indexOf(x),fr:frontier(sc,x),need:needsMe(sc,x)}));
  const nTodo=rows.filter(r=>r.need).length;
  setText($('#sdTitle'),sc.id==='lead'?'客户':sc.def.flowLabel.replace('当前',''));setText($('#sdCnt'),real.length?String(real.length):'');
  setHTML($('#sdF'),[['all','全部 '+real.length],['todo','待我处理 '+nTodo]].map(([k,t])=>`<button class="${(S.sideF||'all')===k?'on':''}" data-act="sideF" data-v="${k}">${t}</button>`).join(''));
  const list=rows.filter(r=>(S.sideF!=='todo'||r.need)&&(!q||(r.x.label+' '+((r.x.data.c&&r.x.data.c.country)||'')).toLowerCase().includes(q)));
  let h;
  if(!real.length)h=`<div class="sd-empty">${isLive()?'还没有客户。<br>点击上方「＋ 找客户」开始联网搜客。':'登录后显示真实客户。'}</div>`;
  else if(!list.length)h='<div class="sd-empty">没有符合条件的客户</div>';
  else h=list.map(r=>{const x=r.x,rl=x.realLead,rj=(rl&&rl.research_json)||{},g=rj.fit_grade||'',c=x.data.c;
    return `<button class="sd-it${r.i===sc.fi?' on':''}${r.need?' need':''}" data-act="pick" data-v="${r.i}" title="${esc(x.label)}"><span class="g g-${g}" data-notr>${esc(g||'·')}</span><span class="nm" data-notr>${esc(rl?rl.name:x.label)}</span><small>${esc(c&&c.country&&c.country!=='—'?c.country:'')}</small><span class="st s-${r.fr.w.cls}">${esc(sc.lay[r.fr.id].name)} · ${esc(r.fr.w.txt)}</span></button>`;}).join('');
  setHTML($('#sdList'),h);
}
const POP_WIDE={enr:1,out:1,crm:0,src:0};
function renderPop(sc,f,vs){
  const id=S.sel,d=id&&sc.defs[id];
  if(!d){pop.hidden=true;return;}
  pop.hidden=false;const l=sc.lay[id],H=$('#pHead'),P=$('#pProg'),LV=$('#pLive'),Bd=$('#pBody'),X=$('#pX'),AC=$('#pAct'),E=$('#pEv'),ED=$('#pEdit');
  const api=window.__slApi,w=vs[id],live=d.kind!=='res'&&sc.id==='lead'&&isLive()&&api.panel?api.panel(id,w.c,w):null;
  const wk=sc.id+'|'+id,wide=S.wide&&S.wide[wk]!=null?S.wide[wk]:!!(live&&POP_WIDE[id]);
  pop.classList.toggle('wide',wide);
  const gh=window.GA&&GA.HAND&&GA.HAND[id]&&isLive()?`<button class="ghost ga-handb" data-act="gaHand" data-v="${id}" title="把这个节点的记录交给 GPT Agent">交给 GPT</button>`:'';
  const tools=gh+`<button class="ghost" data-act="popWide" title="${wide?'收窄工作区':'加宽工作区'}" aria-label="切换工作区宽度">${wide?'⇥':'⇤'}</button><button class="ghost" data-act="close" aria-label="关闭工作区">✕</button>`;
  if(d.kind==='res'){
    setHTML(H,`<h3><span class="t">${esc(l.name)}</span>${tools}</h3><div class="meta">关联资源 · 不参与任务执行</div>`);
    setHTML(P,'');setSecs(LV,[]);setHTML(Bd,`<div class="kv"><div>${esc(d.desc)}</div></div>`);setHTML(X,'');setHTML(AC,'');setHTML(E,'');
  }else{
    const n=w.n,c=w.c,pc=Math.round(n.progress*100),why=whyLine(w);
    const nav=sc.order.filter(x=>sc.defs[x].kind!=='res').map(x=>`<button class="s-${vs[x].cls}${x===id?' on':''}" data-act="sel" data-v="${x}">${stepNo(sc,x)} ${esc(sc.lay[x].name)}</button>`).join('');
    setHTML(H,`<h3><span class="rbw st-${w.cls}${w.held?' held':''}">${robotSVG(sc.id,id)}</span><span class="t">${stepNo(sc,id)} · ${esc(l.name)}</span><span class="badge s-${w.cls}">${esc(w.txt)}</span>${tools}</h3>
      <div class="meta">机器人：${robotMood(w)} · ${TYPE[d.type][1]}${d.agg?'':' · <b data-notr>'+esc(f.label)+'</b>'}${n.attempt>1?' · 第 '+n.attempt+' 次执行':''}</div><div class="nav">${nav}</div>`);
    if(H._nav!==id){H._nav=id;const on=H.querySelector('.nav .on');if(on&&on.scrollIntoView)on.scrollIntoView({block:'nearest',inline:'center'});}
    if(live){setHTML(P,'');setSecs(LV,live);setHTML(Bd,'');setHTML(X,'');setHTML(AC,'');}
    else{
      setSecs(LV,[]);
      setHTML(P,n.status==='running'&&!w.held?`<div class="pg"><i style="width:${pc}%"></i></div><div class="pgt">进度 ${pc}%${n.pending?' · 等待模型返回':''}</div>`:n.status==='queued'?`<div class="pgt">排队中，预计 ${Math.ceil(n.timer)} 秒后开始（模拟）</div>`:'');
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
