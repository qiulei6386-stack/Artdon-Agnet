/* Soulighting AI Workflow Center · js/i18n.js — 中英文翻译引擎、MutationObserver、语言与深浅色主题切换 */
'use strict';
/* ================= 中英文切换与浅色 / 深色界面 ================= */
/* 界面以中文书写；英文模式下在显示层按词典翻译（文本节点与 title / placeholder 等属性），切回中文时还原原文。业务数据与逻辑不受影响 */
const DICT_RAW=(window.DICT_PARTS||[]).join('\n'); /* 词典分片见 js/i18n-dict-1.js ~ js/i18n-dict-5.js */
const I18N=new Map();for(const l of DICT_RAW.split('\n')){const i=l.indexOf('|');if(i>0)I18N.set(l.slice(0,i),l.slice(i+1));}
const IMAX=Math.max(...[...I18N.keys()].map(k=>k.length)),CJK=/[一-鿿]/,TRC=new Map();
const WD={日:'Sun',一:'Mon',二:'Tue',三:'Wed',四:'Thu',五:'Fri',六:'Sat'};
const RULES=[[/\s*\/\s*套/g,'/set '],[/不按\s*0\s*处理/g,' not treated as 0 '],[/周([日一二三四五六])/g,(m,a)=>' '+WD[a]+' '],[/第\s*(\d+)\s*次执行/g,' attempt $1 '],[/第\s*(\d+)\s*次触达/g,' touch #$1 '],[/第\s*(\d+)\s*版/g,' v$1 '],[/第\s*(\d+)\s*次/g,' #$1 '],
 [/(\d[\d,.]*)\s*套/g,'$1 sets '],[/(\d+)\s*天/g,'$1 days '],[/(\d+(?:\.\d+)?)\s*秒/g,'$1 s '],[/(\d+)\s*个月/g,'$1 months '],[/(\d+)\s*小时/g,'$1 hours '],[/(\d+)\s*项/g,'$1 items '],[/(\d+)\s*次/g,'$1 times '],[/(\d+)\s*条/g,'$1 items '],[/(\d+)\s*(?:个|张|份)/g,'$1 ']];
const PUN={'：':': ','，':', ','、':', ','；':'; ','。':'. ','（':' (','）':') ','「':' “','」':'” ','？':'? ','！':'! ','《':' “','》':'” ','～':'~'};
function trRun(r){if(I18N.has(r))return I18N.get(r);const o=[];let i=0;
  while(i<r.length){let L=Math.min(IMAX,r.length-i);for(;L>0;L--){const k=r.substr(i,L);if(I18N.has(k)){o.push(I18N.get(k));break;}}if(L>0)i+=L;else o.push(r[i++]);}
  return o.join(' ');}
function tr(s){
  if(!s||!CJK.test(s))return s;if(TRC.has(s))return TRC.get(s);
  const lead=s.match(/^\s*/)[0],trail=s.match(/\s*$/)[0],endP=/[：，、；]$/.test(s.trim());
  let t=s;for(const [re,to] of RULES)t=t.replace(re,to);
  t=t.replace(/[一-鿿]+/g,r=>' '+trRun(r)+' ').replace(/[：，、；。（）「」？！《》～]/g,c=>PUN[c]);
  t=t.replace(/[ \t]+/g,' ').replace(/ *\n */g,'\n').replace(/ +([,.;:!?)\]%”])/g,'$1').replace(/([(\[“]) +/g,'$1').replace(/^ +| +$/g,'');
  t=lead+t+(endP&&!trail?' ':trail);
  if(TRC.size>6000)TRC.clear();TRC.set(s,t);return t;}
const trv=s=>S.lang==='en'?tr(s):s;
const SKIP='textarea,script,style,[data-notr],[data-notr] *',TATTR=['title','placeholder','data-tip','aria-label'];
function trText(n){const p=n.parentElement;if(!p||p.closest('textarea,script,style,[data-notr]'))return;const v=n.nodeValue;if(n.__t===v||!CJK.test(v))return;const t=tr(v);if(t===v)return;
  if(p.tagName==='OPTION'&&!p.hasAttribute('value'))p.setAttribute('value',v.trim());n.__o=v;n.__t=t;n.nodeValue=t;}
function trAttr(el,a){const v=el.getAttribute(a);if(!v||(el.__ta&&el.__ta[a]===v)||!CJK.test(v))return;const t=tr(v);if(t===v)return;(el.__oa=el.__oa||{})[a]=v;(el.__ta=el.__ta||{})[a]=t;el.setAttribute(a,t);}
function walk(root,fe,ft){if(root.nodeType===3)return ft(root);if(root.nodeType!==1)return;fe(root);const w=document.createTreeWalker(root,5);let n;while((n=w.nextNode()))n.nodeType===3?ft(n):fe(n);}
const trTree=root=>walk(root,el=>{for(const a of TATTR)if(el.hasAttribute(a))trAttr(el,a);},trText);
const unTree=root=>walk(root,el=>{if(el.__oa){for(const a in el.__oa)if(el.getAttribute(a)===el.__ta[a])el.setAttribute(a,el.__oa[a]);el.__oa=el.__ta=null;}},n=>{if(n.__o!=null){if(n.nodeValue===n.__t)n.nodeValue=n.__o;n.__o=n.__t=null;}});
new MutationObserver(rs=>{if(S.lang!=='en')return;for(const r of rs){if(r.type==='childList')r.addedNodes.forEach(trTree);else if(r.type==='characterData')trText(r.target);else trAttr(r.target,r.attributeName);}})
  .observe(document.documentElement,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:TATTR});
const CMD_ZH=$('#cmd').value,CMD_EN='Quote for Mestar Lighting: 20W track spotlight, CREE chip, Tridonic driver, 500 sets, USD.';
function setLang(l){S.lang=l;try{localStorage.setItem('sl_lang',l);}catch(_){}
  document.documentElement.lang=l==='en'?'en':'zh-CN';document.title='Soulighting AI Workflow Center · '+(l==='en'?'Demo prototype':'演示原型');
  const cm=$('#cmd');if(l==='en'&&cm.value===CMD_ZH)cm.value=CMD_EN;else if(l==='zh'&&cm.value===CMD_EN)cm.value=CMD_ZH;
  if(l==='en')trTree(document.body);else unTree(document.body);$('#bLang').textContent=l==='en'?'中文':'EN';}
function setTheme(t){S.theme=t;document.documentElement.dataset.theme=t;try{localStorage.setItem('sl_theme',t);}catch(_){}$('#bTheme').textContent=t==='light'?'☾ 深色':'☀ 浅色';}
