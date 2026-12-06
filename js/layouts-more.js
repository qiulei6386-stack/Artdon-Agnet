/* Soulighting AI Workflow Center · js/layouts-more.js — 更多造型布局：波浪交错 / 阶梯下行 / 时间轴 / 销售漏斗 / 鱼骨主干 / 进度看板 / 环形轨道 / 螺旋星系 / 蜂巢（接在 js/layouts.js 的预设表后面） */
'use strict';
(function(){
const LY=window.LY;if(!LY||!LY.h)return;
const {placeRes,hit,perRow,GX,GY,ROW_GAP}=LY.h;
/* 按执行顺序排好的 AGENT（同层按原顺序）；没有任何连线的独立 AGENT（如 GPT / PPT）排在最后，不打断主流程的阅读顺序 */
const ordOf=(sc,g)=>{const linked=new Set(g.ed.flatMap(e=>[e.a,e.b])),lone=id=>linked.has(id)?0:1;
  return g.ids.slice().sort((a,b)=>lone(a)-lone(b)||g.lv[a]-g.lv[b]||sc.order.indexOf(a)-sc.order.indexOf(b));};
const boxes=(sc,g,out)=>g.ids.map(id=>({id,x:out[id].x,y:out[id].y,w:sc.lay[id].w,h:sc.lay[id].h}));
const clash=(sc,g,out,m)=>{const b=boxes(sc,g,out);for(let i=0;i<b.length;i++)for(let j=i+1;j<b.length;j++)if(hit(b[i],b[j],m))return true;return false;};
/* 造型类布局：从紧凑的尺寸开始，卡片有重叠就整体放大一档，直到互不遮挡 */
function grow(sc,g,make,m){let u=1,out=make(u);for(let i=0;i<24&&clash(sc,g,out,m==null?18:m);i++){u*=1.1;out=make(u);}return out;}
/* 兜底：还有重叠的卡片，把靠后的那张往右推开 */
function separate(sc,g,out){
  for(let n=0;n<40;n++){const b=boxes(sc,g,out);let moved=false;
    for(let i=0;i<b.length&&!moved;i++)for(let j=i+1;j<b.length;j++)if(hit(b[i],b[j],16)){out[b[j].id].x=b[i].x+b[i].w+34;moved=true;break;}
    if(!moved)break;}
  return out;
}
const round=out=>{for(const k in out){out[k].x=Math.round(out[k].x);out[k].y=Math.round(out[k].y);}return out;};
const fin=(sc,g,out,side)=>{round(out);placeRes(sc,g,out,side||'above');return out;};

LY.presets.push(
  {k:'w',grp:'flow',name:'波浪交错',desc:'相邻步骤一上一下错开，横向更紧凑',
   run(sc,g){const out={},step=g.W*.62,amp=g.H*.6;
     g.cols.forEach((c,l)=>c.forEach((id,i)=>out[id]={x:l*step,y:l%2?amp+i*(g.H+GY):-amp-g.H-i*(g.H+GY)}));
     return fin(sc,g,separate(sc,g,out));}},
  {k:'d',grp:'flow',name:'阶梯下行',desc:'每一步向右下迈一级，像台阶一样读下去',
   run(sc,g){const out={},dx=g.W*.55,dy=g.H+28,per=6;
     g.cols.forEach((c,l)=>{const r=Math.floor(l/per),j=l%per;c.forEach((id,i)=>out[id]={x:r*((per-1)*dx+g.W*2+GX)+j*dx+i*(g.W+26),y:j*dy});});
     return fin(sc,g,separate(sc,g,out),'left');}},
  {k:'z',grp:'flow',name:'时间轴',desc:'沿一条竖轴左右交替排开，适合窄屏和长流程',
   run(sc,g){const out={},dy=g.H*.64;
     ordOf(sc,g).forEach((id,i)=>out[id]={x:i%2?46:-g.W-46,y:i*dy});
     return fin(sc,g,out,'left');}},
  {k:'f',grp:'struct',name:'销售漏斗',desc:'上宽下窄逐层收拢，从线索一路收敛到订单',
   run(sc,g){const out={},ord=ordOf(sc,g),n=ord.length;let top=1;while(top*(top+1)/2<n)top++;
     const rows=[];let rem=n;for(let s=top;s>0&&rem>0;s--){const k=Math.min(s,rem);rows.push(k);rem-=k;}
     const full=rows[0]*(g.W+GX)-GX;let p=0;
     rows.forEach((k,r)=>{const off=(full-(k*(g.W+GX)-GX))/2;for(let i=0;i<k;i++)out[ord[p++]]={x:off+i*(g.W+GX),y:r*(g.H+ROW_GAP)};});
     return fin(sc,g,out);}},
  {k:'b',grp:'struct',name:'鱼骨主干',desc:'最长的主线拉成一条直线，分支挂在上下两侧',
   run(sc,g){const out={},ups=id=>g.ed.filter(e=>e.b===id).map(e=>e.a),main=[];
     let cur=g.ids.slice().sort((a,b)=>g.lv[b]-g.lv[a])[0];
     while(cur){main.unshift(cur);cur=ups(cur).sort((a,b)=>g.lv[b]-g.lv[a])[0];}
     /* 主线太长时每行最多 6 步折行；行距留出上下两侧分支的位置 */
     const per=perRow(main.length,6),rowH=g.H*3+250,at=i=>({x:(i%per)*(g.W+GX),y:Math.floor(i/per)*rowH});
     main.forEach((id,i)=>out[id]=at(i));
     const used={};let k=0;
     g.ids.filter(id=>!main.includes(id)).forEach(id=>{const l=Math.min(g.lv[id],main.length-1),up=k++%2===0,key=l+(up?'u':'d'),n=used[key]=(used[key]||0)+1,m=at(l);
       out[id]={x:m.x-(g.W+GX)/2,y:m.y+(up?-1:1)*n*(g.H+84)};});
     return fin(sc,g,separate(sc,g,out));}},
  {k:'k',grp:'struct',name:'进度看板',desc:'按当前客户的进度分栏：待你处理 / 进行中 / 未开始 / 已完成',
   run(sc,g){const out={},f=typeof F==='function'?F():null,col={rev:0,fail:0,run:1,wait:1,idle:2,done:3},cols=[[],[],[],[]];
     ordOf(sc,g).forEach(id=>{let c=2;try{c=col[vw(sc,f,id).cls];}catch(_){}cols[c==null?2:c].push(id);});
     let x=0;cols.forEach(list=>{if(!list.length)return;const sub=Math.ceil(list.length/5);
       list.forEach((id,i)=>out[id]={x:x+Math.floor(i/5)*(g.W+40),y:(i%5)*(g.H+GY)});x+=sub*(g.W+40)-40+GX+70;});
     return fin(sc,g,out);}},
  {k:'o',grp:'shape',name:'环形轨道',desc:'流程绕成一圈顺时针运转，独立的 AGENT 放在圆心',
   run(sc,g){const linked=new Set(g.ed.flatMap(e=>[e.a,e.b])),ring=ordOf(sc,g).filter(id=>linked.has(id)),core=g.ids.filter(id=>!linked.has(id)),n=ring.length||1;
     const make=u=>{const out={},R=u*Math.max(260,n*(g.H+46)/(2*Math.PI)),rx=R*1.85;
       ring.forEach((id,i)=>{const t=Math.PI+i*2*Math.PI/n;out[id]={x:rx*Math.cos(t)-g.W/2,y:R*Math.sin(t)-g.H/2};});
       core.forEach((id,i)=>out[id]={x:-g.W/2,y:(i-(core.length-1)/2)*(g.H+30)-g.H/2});return out;};
     return fin(sc,g,grow(sc,g,make,22));}},
  {k:'c',grp:'shape',name:'中枢环绕',desc:'所有 AGENT 环绕中心圆台排开，中间留出大圆形中枢位',
   run(sc,g){const ring=ordOf(sc,g),n=ring.length||1;
     const make=u=>{const out={},R=u*Math.max(330,n*(g.H+52)/(2*Math.PI)),rx=R*1.48;
       ring.forEach((id,i)=>{const t=-Math.PI/2+i*2*Math.PI/n;out[id]={x:rx*Math.cos(t)-g.W/2,y:R*Math.sin(t)-g.H/2};});
       return out;};
     return fin(sc,g,grow(sc,g,make,24));}},
  {k:'p',grp:'shape',name:'螺旋星系',desc:'从中心的第一步向外一圈圈展开',
   run(sc,g){const ord=ordOf(sc,g),kx=(g.W+70)/(g.H+44);
     /* 从 0.9 圈处起步：最里面一圈有足够半径，卡片不会挤在圆心 */
     const make=u=>{const out={},d=(g.H+40)*1.5*u,b=(g.H+40)*1.06*u/(2*Math.PI);let t=Math.PI*1.8;
       ord.forEach((id,i)=>{const r=b*t;out[id]={x:r*Math.cos(t)*kx-g.W/2,y:r*Math.sin(t)-g.H/2};t+=d/Math.max(r,d*.42);});return out;};
     return fin(sc,g,grow(sc,g,make,14));}},
  {k:'x',grp:'shape',name:'蜂巢',desc:'隔行错开半格的蜂窝排列，密而不乱',
   run(sc,g){const out={},ord=ordOf(sc,g),n=ord.length,asp=Math.max(1,stage.clientWidth/Math.max(1,stage.clientHeight));
     const cols=Math.max(2,Math.min(n,Math.round(Math.sqrt(n*asp*(g.H+90)/(g.W+60))))),sx=g.W+60,sy=g.H+ROW_GAP*.72;
     ord.forEach((id,i)=>{const r=Math.floor(i/cols);out[id]={x:(i%cols+(r%2?.5:0))*sx,y:r*sy};});
     return fin(sc,g,out);}}
);
if(LY.refresh)LY.refresh();
})();
