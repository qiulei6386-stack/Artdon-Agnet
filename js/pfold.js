/* Soulighting AI Workflow Center · js/pfold.js — 右侧工作区的可折叠分区：标题行 + 一句话摘要，点开才渲染内容；每个分区的展开/收起记在本机 */
'use strict';
const PFOLD=(function(){
  let st={};try{st=JSON.parse(localStorage.getItem('sl_pf')||'{}')||{};}catch(_){}
  const DEF={};
  const isOpen=(k,def)=>{if(def!=null)DEF[k]=!!def;return k in st?!!st[k]:!!DEF[k];};
  /* fold(键, 标题, 摘要, 内容, 默认展开?)：内容可以是函数，收起时不执行（图片等不会被提前加载） */
  function fold(k,title,sum,body,def){
    const o=isOpen(k,def);
    return `<section class="pf${o?' open':''}"><button class="pf-h" data-act="pfToggle" data-v="${k}" aria-expanded="${o}"><i class="pf-ar"></i><b>${title}</b>${sum?`<small class="pf-sum">${sum}</small>`:''}</button>`
      +(o?`<div class="pf-b">${typeof body==='function'?body():body}</div>`:'')+'</section>';
  }
  return {fold,isOpen,ver:0,toggle(k){st[k]=!isOpen(k);PFOLD.ver++;try{localStorage.setItem('sl_pf',JSON.stringify(st));}catch(_){}}};
})();
A.pfToggle=k=>PFOLD.toggle(k);
