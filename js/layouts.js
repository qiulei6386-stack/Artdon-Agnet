/* Soulighting AI Workflow Center · js/layouts.js — 画布一键排布：基础 5 种预设布局（横向流水 / 纵向瀑布 / 蛇形折返 / 泳道分组 / 紧凑网格，更多造型见 js/layouts-more.js）+ 实时缩略图面板+ 我的布局（按账号云端保存）+ 恢复默认 */
'use strict';
(function(){
const SAPI=window.__slApi;
const B=SAPI?SAPI.B:{};
const LY=window.LY={open:false,raf:0,local:{}};
const GX=90,GY=60,ROW_GAP=150;

/* —— 图结构：AGENT 节点、上下游、分层（最长路径），资源胶囊单独摆放 —— */
function graph(sc){
  const ids=sc.order.filter(id=>sc.defs[id].kind!=='res'),res=sc.order.filter(id=>sc.defs[id].kind==='res');
  const ed=sc.edges.filter(e=>!e.res&&ids.includes(e.a)&&ids.includes(e.b)),lv={};
  const ups=id=>ed.filter(e=>e.b===id).map(e=>e.a);
  const visit=(id,seen)=>{if(lv[id]!=null)return lv[id];if(seen.has(id))return 0;seen.add(id);const u=ups(id);lv[id]=u.length?Math.max(...u.map(x=>visit(x,seen)+1)):0;return lv[id];};
  ids.forEach(id=>visit(id,new Set()));
  const cols=[];ids.forEach(id=>(cols[lv[id]]=cols[lv[id]]||[]).push(id));
  const W=Math.max(...ids.map(id=>sc.lay[id].w)),H=Math.max(...ids.map(id=>sc.lay[id].h));
  return {ids,res,ed,lv,cols:cols.filter(Boolean),W,H};
}
const box=(sc,id,p)=>({x:p.x,y:p.y,w:sc.lay[id].w,h:sc.lay[id].h});
const hit=(a,b,m)=>a.x<b.x+b.w+m&&b.x<a.x+a.w+m&&a.y<b.y+b.h+m&&b.y<a.y+a.h+m;
/* 资源胶囊（CRM / ERP / 产品库等）贴在它服务的 AGENT 旁边：横向类布局放上方，纵向布局放左侧；撞到别的卡片就继续外移 */
function placeRes(sc,g,out,side){
  const placed=g.ids.map(id=>box(sc,id,out[id]));
  for(const r of g.res){
    const t=sc.edges.find(e=>e.res&&e.a===r),tp=t&&out[t.b];const rw=sc.lay[r].w,rh=sc.lay[r].h;
    if(!tp){out[r]={x:sc.lay[r].x,y:sc.lay[r].y};continue;}
    const tw=sc.lay[t.b].w,th=sc.lay[t.b].h;
    let p=side==='left'?{x:tp.x-rw-56,y:tp.y+(th-rh)/2}:{x:tp.x+(tw-rw)/2,y:tp.y-rh-34};
    for(let i=0;i<30&&placed.some(b=>hit({x:p.x,y:p.y,w:rw,h:rh},b,14));i++){if(side==='left')p.x-=rw*.6;else p={x:p.x+(i%2?-1:1)*(i+1)*(rw*.55),y:p.y};}
    out[r]={x:Math.round(p.x),y:Math.round(p.y)};placed.push({x:p.x,y:p.y,w:rw,h:rh});
  }
}
/* 每行放几层：总层数少就一行排完，多了就均匀折成几行 */
const perRow=(L,max)=>L<=max?L:Math.ceil(L/Math.ceil(L/max));

const PRESETS=[
  {k:'h',grp:'flow',name:'横向流水',desc:'从左到右分层，长流程自动折行',
   run(sc,g){const out={},per=perRow(g.cols.length,5);let y=0;
     for(let r=0;r*per<g.cols.length;r++){const row=g.cols.slice(r*per,(r+1)*per),tall=Math.max(...row.map(c=>c.length));let x=0;
       row.forEach(c=>{const off=(tall-c.length)*(g.H+GY)/2;c.forEach((id,i)=>out[id]={x,y:Math.round(y+off+i*(g.H+GY))});x+=g.W+GX;});y+=tall*(g.H+GY)-GY+ROW_GAP;}
     placeRes(sc,g,out,'above');return out;}},
  {k:'v',grp:'flow',name:'纵向瀑布',desc:'从上到下分层，同层左右并排',
   run(sc,g){const out={},wide=Math.max(...g.cols.map(c=>c.length)),SX=g.W+230;
     g.cols.forEach((c,l)=>{const off=(wide-c.length)*SX/2;c.forEach((id,i)=>out[id]={x:Math.round(off+i*SX),y:l*(g.H+GY+20)});});
     placeRes(sc,g,out,'left');return out;}},
  {k:'s',grp:'flow',name:'蛇形折返',desc:'逐行往返排列，很长的流程也能一屏看完',
   run(sc,g){const out={},per=perRow(g.cols.length,4);let y=0;
     for(let r=0;r*per<g.cols.length;r++){const row=g.cols.slice(r*per,(r+1)*per),tall=Math.max(...row.map(c=>c.length));
       row.forEach((c,j)=>{const col=r%2?per-1-j:j,off=(tall-c.length)*(g.H+GY)/2;c.forEach((id,i)=>out[id]={x:col*(g.W+GX+40),y:Math.round(y+off+i*(g.H+GY))});});y+=tall*(g.H+GY)-GY+ROW_GAP;}
     placeRes(sc,g,out,'above');return out;}},
  {k:'l',grp:'struct',name:'泳道分组',desc:'按职能分成几条泳道，每条从左到右排列',
   run(sc,g){const out={},cat=(B.wfCatalog&&B.wfCatalog.agents)||[],grp=id=>(cat.find(a=>a.id===id)||{}).group||'其他',lanes=[];
     g.ids.slice().sort((a,b)=>g.lv[a]-g.lv[b]).forEach(id=>{const k=grp(id);if(!lanes.includes(k))lanes.push(k);});
     /* 每条泳道只按自己用到的层从左到右紧凑排列（不按全局层对齐，避免出现大片空白的阶梯） */
     let y=0;lanes.forEach(k=>{const mem=g.ids.filter(id=>grp(id)===k),lvls=[...new Set(mem.map(id=>g.lv[id]))].sort((a,b)=>a-b),used={};let rows=1;
       mem.forEach(id=>{const c=lvls.indexOf(g.lv[id]),i=used[c]=(used[c]||0)+1;rows=Math.max(rows,i);out[id]={x:c*(g.W+GX),y:y+(i-1)*(g.H+GY)};});
       y+=rows*(g.H+GY)-GY+ROW_GAP;});
     placeRes(sc,g,out,'above');return out;}},
  {k:'g',grp:'shape',name:'紧凑网格',desc:'按执行顺序排成方阵，适合总览',
   run(sc,g){const out={},ord=g.ids.slice().sort((a,b)=>g.lv[a]-g.lv[b]||sc.order.indexOf(a)-sc.order.indexOf(b)),n=ord.length;
     const asp=Math.max(1,stage.clientWidth/Math.max(1,stage.clientHeight)),cols=Math.max(2,Math.min(n,Math.round(Math.sqrt(n*asp*(g.H+ROW_GAP)/(g.W+GX)))));
     ord.forEach((id,i)=>out[id]={x:(i%cols)*(g.W+GX),y:Math.floor(i/cols)*(g.H+ROW_GAP)});
     placeRes(sc,g,out,'above');return out;}}
];
LY.presets=PRESETS;
LY.h={graph,placeRes,hit,perRow,GX,GY,ROW_GAP}; /* 给 js/layouts-more.js 复用 */
LY.compute=(k,sc)=>{const p=PRESETS.find(x=>x.k===k);sc=sc||cur();return p&&sc?p.run(sc,graph(sc)):null;};

/* —— 平滑移动到目标位置（连线随每帧重绘一起移动），结束后适配视图并保存到账号 —— */
function tween(target,done){
  const sc=cur(),from={},t0=performance.now(),ms=(typeof FXS!=='undefined'&&FXS.rm)||document.hidden?0:520;
  cancelAnimationFrame(LY.raf);clearTimeout(LY.tm);let fin=false;
  for(const id in target){const l=sc.lay[id];if(l)from[id]=[l.x,l.y];}
  const set=e=>{for(const id in from){const l=sc.lay[id];l.x=from[id][0]+(target[id].x-from[id][0])*e;l.y=from[id][1]+(target[id].y-from[id][1])*e;}};
  /* 结束只执行一次：页面在后台时 requestAnimationFrame 会被暂停，用定时器兜底，保证布局一定落到目标位置并保存 */
  const finish=()=>{if(fin)return;fin=true;cancelAnimationFrame(LY.raf);clearTimeout(LY.tm);
    for(const id in from){const l=sc.lay[id];l.x=Math.round(target[id].x);l.y=Math.round(target[id].y);}
    sc.touched=false;const keep=S.sel;S.sel=null;refit();S.sel=keep; /* 排布后先看全貌，不按选中节点放大 */
    if(window.WF)WF.saveLayout(true);if(done)done();};
  const step=now=>{const p=ms?Math.min(1,(now-t0)/ms):1;if(p>=1)return finish();set(1-Math.pow(1-p,3));LY.raf=requestAnimationFrame(step);};
  if(!ms)return finish();
  LY.raf=requestAnimationFrame(step);LY.tm=setTimeout(finish,ms+200);
}
const snapNow=sc=>{const o={};sc.order.forEach(id=>{const l=sc.lay[id];o[id]={x:Math.round(l.x),y:Math.round(l.y)};});return o;};
const sameAs=(a,b)=>!!b&&Object.keys(b).every(id=>!a[id]||(Math.abs(a[id].x-b[id].x)<2&&Math.abs(a[id].y-b[id].y)<2));
/* 我的布局：服务器返回的 views_json.mine；本机刚保存/删除的以本机为准 */
function mine(k){if(k in LY.local)return LY.local[k];const w=(B.workflows||[]).find(x=>x.wf_key===k);return w&&w.views_json&&w.views_json.mine||null;}

/* 缩略图：直接用这条工作流在该布局下算出的真实位置画（卡片 = 小方块，连线 = 细线），所见即所得 */
function thumb(sc,g,out,on){
  let x0=1e9,y0=1e9,x1=-1e9,y1=-1e9;const b={};
  g.ids.forEach(id=>{const p=out[id],l=sc.lay[id];if(!p)return;b[id]=[p.x,p.y,l.w,l.h];x0=Math.min(x0,p.x);y0=Math.min(y0,p.y);x1=Math.max(x1,p.x+l.w);y1=Math.max(y1,p.y+l.h);});
  const pad=40,W=x1-x0+pad*2,H=y1-y0+pad*2,sw=Math.max(W/96,H/58)*1.1;
  const ln=g.ed.map(e=>{const a=b[e.a],c=b[e.b];return a&&c?`<line x1="${a[0]+a[2]/2}" y1="${a[1]+a[3]/2}" x2="${c[0]+c[2]/2}" y2="${c[1]+c[3]/2}"/>`:'';}).join('');
  const rc=Object.values(b).map(r=>`<rect x="${r[0]}" y="${r[1]}" width="${r[2]}" height="${r[3]}" rx="${r[3]*.18}"/>`).join('');
  return `<svg class="ly-th" viewBox="${x0-pad} ${y0-pad} ${W} ${H}" preserveAspectRatio="xMidYMid meet" style="stroke-width:${sw.toFixed(1)}">${ln}${rc}</svg>`;
}
const GROUPS=[['flow','按流程走向'],['struct','按业务结构'],['shape','造型']];
function panel(){
  let p=document.getElementById('lyPanel');
  if(!p){p=document.createElement('div');p.id='lyPanel';p.className='ui card';stage.append(p);}
  const sc=cur(),g=graph(sc),now=snapNow(sc),m=mine(S.scene),login=!!B.tok,outs={};
  PRESETS.forEach(x=>{try{outs[x.k]=x.run(sc,g);}catch(_){}});
  const curP=PRESETS.find(x=>sameAs(now,outs[x.k]));
  const when=m&&m.saved_at?new Date(m.saved_at).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'}):'';
  const tile=x=>{const on=curP&&curP.k===x.k;return outs[x.k]?`<button class="ly-tile${on?' on':''}" data-act="lyApply" data-v="${x.k}" data-d="${esc(x.desc)}">${thumb(sc,g,outs[x.k],on)}<b>${x.name}</b>${on?'<em>当前</em>':''}</button>`:'';};
  p.innerHTML=`<h6>一键排布<small>${PRESETS.length} 种布局 · ${esc(sc.def.title||'')}</small></h6>
    ${GROUPS.map(([k,t])=>`<div class="ly-grp">${t}</div><div class="ly-grid">${PRESETS.filter(x=>x.grp===k).map(tile).join('')}</div>`).join('')}
    <div class="ly-desc" id="lyDesc">${curP?`<b>${curP.name}</b>${curP.desc}`:'把鼠标移到某个布局上看说明，点击即可切换；缩略图就是这条流程排出来的样子。'}</div>
    <h6>我的布局${m?`<small>保存于 ${esc(when)}</small>`:''}</h6>
    <div class="ly-mine">${login?`<button class="${m?'':'pri'}" data-act="lySave">${m?'用当前位置覆盖':'保存当前为我的布局'}</button>
      <button class="${m?'pri':''}" data-act="lyMine"${m?'':' disabled'}>${m&&sameAs(now,m.layout)?'✓ 正在使用':'应用我的布局'}</button>${m?'<button class="ly-del" data-act="lyDel" title="删除我的布局">删除</button>':''}`:'<div class="note">登录后可以保存自己的布局，换电脑也能用。</div>'}</div>
    <button class="ly-reset" data-act="lyReset">↺ 恢复默认布局与大小</button>
    <div class="ly-tip">排布后可以继续拖动微调，位置会自动保存到你的账号。</div>`;
  p._def=document.getElementById('lyDesc').innerHTML;
  if(!p._hov){p._hov=1;
    p.addEventListener('pointerover',e=>{const t=e.target.closest('.ly-tile'),d=document.getElementById('lyDesc');if(t&&d)d.innerHTML=`<b>${t.querySelector('b').textContent}</b>${esc(t.dataset.d)}`;});
    p.addEventListener('pointerleave',()=>{const d=document.getElementById('lyDesc');if(d)d.innerHTML=p._def;});}
  p.hidden=false;
}
function close(){LY.open=false;const p=document.getElementById('lyPanel');if(p)p.hidden=true;const b=document.querySelector('#toolbar [data-act="lyOpen"]');if(b)b.classList.remove('on');}
LY.refresh=()=>{if(LY.open)panel();};

Object.assign(A,{
  lyOpen(){if(LY.open)return close();LY.open=true;const b=document.querySelector('#toolbar [data-act="lyOpen"]');if(b)b.classList.add('on');panel();},
  lyApply(k){const t=LY.compute(k);if(!t)return;const p=PRESETS.find(x=>x.k===k);tween(t,()=>{LY.refresh();toast('已切换为「'+p.name+'」布局');});},
  async lySave(){
    if(!B.tok)return toast('请先登录');const sc=cur(),k=S.scene,lay={};sc.order.forEach(id=>{const l=sc.lay[id];lay[id]={x:Math.round(l.x),y:Math.round(l.y),s:l.s||1};});
    try{const r=await SAPI.api(`/workflows/${encodeURIComponent(k)}/views`,{method:'PUT',json:{name:'mine',layout:lay}});LY.local[k]=r.views.mine||null;LY.refresh();toast('已保存为我的布局');}
    catch(e){toast('没有保存成功：'+e.message);}
  },
  lyMine(){const m=mine(S.scene);if(!m)return;const sc=cur(),t={};for(const id in m.layout)if(sc.lay[id])t[id]=m.layout[id];
    for(const id in t){const d=sc.defs[id],s=t[id].s;if(d.kind!=='res'&&typeof s==='number'){const l=sc.lay[id];l.s=Math.max(.75,Math.min(1.85,s));l.w=Math.round(d.w*l.s);l.h=Math.round(d.h*l.s);}}
    tween(t,()=>{LY.refresh();toast('已应用我的布局');});},
  async lyDel(){const k=S.scene;if(!confirm('删除保存的「我的布局」？当前画布位置不受影响。'))return;
    try{await SAPI.api(`/workflows/${encodeURIComponent(k)}/views`,{method:'PUT',json:{name:'mine',layout:null}});LY.local[k]=null;LY.refresh();toast('已删除我的布局');}
    catch(e){toast('没有删除成功：'+e.message);}},
  lyReset(){const sc=cur(),t={};for(const id of sc.order){const l=sc.lay[id],d=sc.defs[id];t[id]={x:d.x,y:d.y};if(d.kind!=='res'){l.s=1;l.w=d.w;l.h=d.h;saveNodeScale(sc.id,id,1);}}
    tween(t,()=>{LY.refresh();toast('已恢复默认布局与大小');});}
});
A.layout=A.lyReset;
{const sc0=A.scene;if(sc0)A.scene=function(){const r=sc0.apply(this,arguments);LY.refresh();return r;};}
document.addEventListener('pointerdown',e=>{if(LY.open&&!e.target.closest('#lyPanel,#toolbar'))close();},true);
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&LY.open)close();});
})();
