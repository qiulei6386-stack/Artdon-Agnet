/* Soulighting AI Workflow Center · js/gz-quote.js — AI 文本/识图拆解 + 广州 ERP 同款三栏工作台控制 */
'use strict';
(function(){
const SAPI=window.__slApi,UI=window.__qzUI;if(!SAPI||!UI)return;
const {B,api}=SAPI,{liveSpecLines,renderShell,gzStTag}=UI;
const sm=(t,a,v,p)=>`<button type="button" class="sm${p?' pri':''}" data-act="${a}"${v!=null?` data-v="${v}"`:''}>${t}</button>`;
const defValid=()=>{const d=new Date(Date.now()+15*864e5);return d.toISOString().slice(0,10);};

const GZQ=window.GZ_QUOTE={
  open:false,tab:'work',status:null,quotes:[],stdConfigs:[],res:null,
  customer:'',gzCustUuid:'',gzCustCode:'',leadId:null,
  headerId:1,termsId:3,bankId:3,finish:'Matt Black',custCode:'',notes:'',validUntil:defValid(),
  qty:100,currency:'USD',level:'P3',mode:'level',margin:35,multiplier:'',manualPrice:'',discountPct:'',
  model:'',ledCode:'',drvCode:'',opticCode:'',connCode:'',exclDrv:false,
  specs:{},dimensions:'',moq:100,cmdText:'',uncertainties:[],img:{busy:false,preview:'',name:'',error:''},
  showBom:false,busy:false,at:0,extDraft:null,_dirtyLocal:false,
  bomSearch:[],thirdPartySearch:[],ledSearch:[],drvSearch:[],opticSearch:[],connSearch:[],custSearch:[]
};
let modal=null,_recalcT=0,_custT=0;

const isImgF=f=>!!(f&&((f.type&&f.type.startsWith('image/'))||/\.(png|jpe?g|webp|gif|bmp)$/i.test(f.name||'')));
function extractImgs(dt){
  if(!dt)return [];
  const out=[],seen=new Set();
  const push=f=>{if(!isImgF(f))return;const k=`${f.name}|${f.size}|${f.lastModified||0}`;if(!seen.has(k)){seen.add(k);out.push(f);}};
  for(const it of (dt.items||[])){if(it.kind==='file')push(it.getAsFile());}
  for(const f of (dt.files||[]))push(f);
  return out;
}
function handleIncomingImages(imgs,note){
  if(!imgs||!imgs.length)return;
  if(imgs.length>1&&window.ORCH&&window.ORCH.openQuickWithFiles){
    window.ORCH.openQuickWithFiles(imgs,note);
    return toast(`已将 ${imgs.length} 张截图导入「⚡ 快速报价」`);
  }
  return runParseImage(imgs[0],note);
}

function ensureModal(){
  if(modal)return modal;
  modal=document.createElement('div');modal.id='qzModal';modal.hidden=true;
  modal.innerHTML='<div id="qzBox" role="dialog" aria-label="智能报价工作台"></div>';
  document.body.appendChild(modal);
  modal.addEventListener('click',e=>{if(e.target===modal)closeModal();else onModalClick(e);});
  modal.addEventListener('input',onModalInput);
  modal.addEventListener('change',onModalChange);
  modal.addEventListener('dragover',e=>{if(e.dataTransfer&&[...e.dataTransfer.types].includes('Files')){e.preventDefault();const z=modal.querySelector('[data-qz-drop]');if(z)z.classList.add('over');}});
  modal.addEventListener('dragleave',e=>{const z=modal.querySelector('[data-qz-drop]');if(z&&!modal.contains(e.relatedTarget))z.classList.remove('over');});
  modal.addEventListener('drop',e=>{const imgs=extractImgs(e.dataTransfer);if(!imgs.length)return;e.preventDefault();const z=modal.querySelector('[data-qz-drop]');if(z)z.classList.remove('over');handleIncomingImages(imgs,GZQ.cmdText);});
  return modal;
}

function renderModal(){if(!modal||!GZQ.open)return;const box=$('#qzBox');if(box)setHTML(box,renderShell(GZQ));}
function openModal(tab){ensureModal();GZQ.open=true;if(tab)GZQ.tab=tab;modal.hidden=false;renderModal();loadMeta(!GZQ.status);}
function closeModal(){if(modal)modal.hidden=true;GZQ.open=false;}

function syncQuoteNodes(){
  const sc=S&&S.scenes&&S.scenes.quote;if(!sc||!sc.flows||!sc.flows[0]||!B.tok||!GZQ.status||!GZQ.status.bom_count)return;
  const N=sc.flows[0].nodes,r=GZQ.res,last=GZQ.quotes&&GZQ.quotes[0];
  if(GZQ.busy||GZQ.img.busy){Object.assign(N.cmd,{status:'running',label:'AI 拆解产品与 BOM 中',progress:.6});return;}
  if(r&&r.bom&&r.calc){
    Object.assign(N.cmd,{status:'done',label:r.bom.model,progress:1});
    Object.assign(N.cfg,{status:'done',label:(r.led?'芯片已配':'待选芯片')+(GZQ.exclDrv?'·空壳':r.driver?'·电源':'')+(GZQ.opticCode?'·光学':''),progress:1});
    Object.assign(N.cost,{status:'done',label:`成本 ¥${r.calc.unit_cost_cny}`,progress:1});
    Object.assign(N.quo,{status:'review',label:`${r.calc.currency} ${r.calc.net_unit_price}`,progress:1});
    const stLbl=last&&last.gz_status==='approved'?'✅广州已批':last&&last.gz_status==='review'?'🔍广州审中':last&&last.gz_quote_number?last.gz_quote_number:'待推广州';
    Object.assign(N.appr,{status:last&&last.gz_status==='approved'?'done':'review',label:stLbl,progress:1});
  }else if(N.cmd){
    const sb=(GZQ.status&&GZQ.status.supplier_bridge)||{};
    const supTag=sb.supplier_products?` · 第三方 ${sb.supplier_products} 款`:(sb.supplier_docs?` · 资料 ${sb.supplier_docs} 份`:'');
    Object.assign(N.cmd,{status:'review',label:`已同步 ${GZQ.status.bom_count} BOM${supTag}`,progress:1});
  }
}

async function loadMeta(force){
  if(!B.tok||(!force&&Date.now()-GZQ.at<5000))return;GZQ.at=Date.now();
  try{
    const [st,qs,sc]=await Promise.all([api('/gz-quotes/status'),api('/gz-quotes'),GZQ.stdConfigs.length?Promise.resolve({items:GZQ.stdConfigs}):api('/gz-quotes/std-configs').catch(()=>({items:[]}))]);
    GZQ.status=st;GZQ.quotes=qs||[];GZQ.stdConfigs=(sc&&sc.items)||[];
    const dp=(st&&st.doc_profiles)||{};
    if(dp.headers&&dp.headers[0]&&!dp.headers.some(x=>x.id===GZQ.headerId))GZQ.headerId=dp.headers[0].id;
    if(dp.terms&&dp.terms[0]&&!dp.terms.some(x=>x.id===GZQ.termsId))GZQ.termsId=dp.terms[0].id;
    if(dp.banks&&dp.banks[0]&&!dp.banks.some(x=>x.id===GZQ.bankId))GZQ.bankId=dp.banks[0].id;
    if($('#cmd'))$('#cmd').placeholder='输入型号或产品描述，或直接 ⌘V 粘贴 / 拖入图片报价';
    syncQuoteNodes();if(typeof renderDock==='function')renderDock();renderDockReal();renderModal();
  }catch(_){}
}
setTimeout(()=>loadMeta(true),1200);
setInterval(()=>{if(B.tok&&GZQ.quotes&&GZQ.quotes.some(q=>['queued_draft','queued_submit'].includes(q.gz_sync_status)||['draft','review'].includes(q.gz_status)))loadMeta(true);},8000);

function calcPayload(resetSpecs){
  return {
    model:GZQ.model,led_code:GZQ.ledCode,driver_code:GZQ.drvCode,optic_code:GZQ.opticCode,connector_code:GZQ.connCode,
    exclude_driver:GZQ.exclDrv,qty:+GZQ.qty||100,currency:GZQ.currency,customer_level:GZQ.level,pricing_mode:GZQ.mode,
    multiplier:GZQ.multiplier!==''?+GZQ.multiplier:null,margin_pct:+GZQ.margin||35,
    manual_price:GZQ.manualPrice!==''?+GZQ.manualPrice:null,discount_pct:GZQ.discountPct!==''?+GZQ.discountPct:null,
    finish_color:(GZQ.specs&&GZQ.specs.finish)||GZQ.finish||'Matt Black',
    dimensions:GZQ.dimensions,moq:+GZQ.moq||100,specs:resetSpecs?null:GZQ.specs,notes:GZQ.notes,
  };
}

async function recalc(resetSpecs,quiet){
  if(!GZQ.model)return;
  if(!quiet){GZQ.busy=true;syncQuoteNodes();renderModal();}
  try{
    const calc=await api('/gz-quotes/calculate',{method:'POST',json:calcPayload(resetSpecs)});
    if(!GZQ.res)GZQ.res={};
    GZQ.res.calc=calc;GZQ.specs=calc.specs||GZQ.specs;GZQ.finish=GZQ.specs.finish||GZQ.finish;
    if(calc.dimensions!=null)GZQ.dimensions=calc.dimensions;
    GZQ.moq=calc.moq||GZQ.moq;GZQ._dirtyLocal=false;
  }catch(e){toast(e.message);}finally{GZQ.busy=false;syncQuoteNodes();renderDockReal();renderModal();}
}

async function applyParseResult(res,cmdText){
  GZQ.res=res;if(cmdText!=null)GZQ.cmdText=cmdText;
  const p=res.parsed||{},fLead=S.scenes.lead&&S.scenes.lead.flows[S.scenes.lead.fi]&&S.scenes.lead.flows[S.scenes.lead.fi].realLead;
  GZQ.customer=p.customer||(fLead&&fLead.id?fLead.name:'')||GZQ.customer||'';
  GZQ.leadId=(fLead&&fLead.id)||null;GZQ.gzCustUuid=(fLead&&fLead.gz_customer_uuid)||'';GZQ.gzCustCode=(fLead&&fLead.gz_customer_code)||'';
  if(!GZQ.gzCustUuid&&GZQ.customer){try{const cs=await api('/gz-quotes/search?kind=customer&q='+encodeURIComponent(GZQ.customer));if(cs.items&&cs.items.length===1){GZQ.gzCustUuid=cs.items[0].public_id;GZQ.gzCustCode=cs.items[0].code;GZQ.customer=cs.items[0].name;}}catch(_){}}
  GZQ.qty=p.qty||100;GZQ.currency=p.currency||'USD';GZQ.level=p.level||'P3';
  GZQ.mode='level';GZQ.multiplier='';GZQ.manualPrice='';GZQ.discountPct='';
  GZQ.finish=(res.specs&&res.specs.finish)||p.finish_color||'Matt Black';
  GZQ.exclDrv=!!p.exclude_driver;GZQ.model=(res.bom&&res.bom.model)||'';
  GZQ.ledCode=(res.led&&res.led.item_code)||'';GZQ.drvCode=(res.driver&&res.driver.item_code)||'';
  GZQ.opticCode=(res.optic&&res.optic.item_code)||'';GZQ.connCode=(res.connector&&res.connector.item_code)||'';
  GZQ.specs=Object.assign({},res.specs||{});GZQ.dimensions=res.dimensions||(res.bom&&res.bom.dimensions)||'';
  GZQ.moq=res.moq||100;GZQ.uncertainties=res.uncertainties||[];GZQ._dirtyLocal=false;
  if(p.notes)GZQ.notes=p.notes;
  if(S.scenes.quote&&S.scenes.quote.flows[0])S.scenes.quote.flows[0].data.submitted=false;
  if(S.scene!=='quote'){S.scene='quote';S.sel=null;build();}
  S.dockOpen=true;if(typeof renderDock==='function')renderDock();
  openModal('work');
  const tp=res.third_party_hits||[];
  const miSrc=res.match_info&&res.match_info.source;
  const tpHit=(miSrc==='third_party_exact'||miSrc==='third_party_visual')&&res.bom;
  toast(tpHit?`✅ 广州第三方资料库${miSrc==='third_party_visual'?'视觉':'精确'}命中 ${res.bom.model}（采购价 ¥${res.bom.base_cost_cny}）并算出报价`:(res.bom?`AI 已匹配广州 BOM ${res.bom.model} 并算出报价`:(tp.length?`在广州第三方资料库找到 ${tp.length} 款（如 ${tp[0].supplier_model} ¥${tp[0].min_price??'待核'}），可一键选用核价`:'未匹配到自有 BOM，请在左栏搜索广州 BOM 或第三方型号')));
}

async function runParse(text){
  const cmd=(text||'').trim();if(!cmd)return toast('请先输入报价要求');
  GZQ.busy=true;GZQ.bomSearch=[];GZQ.thirdPartySearch=[];GZQ.ledSearch=[];GZQ.drvSearch=[];GZQ.opticSearch=[];GZQ.connSearch=[];GZQ.custSearch=[];
  syncQuoteNodes();renderDockReal();renderModal();
  try{
    const res=await api('/gz-quotes/parse',{method:'POST',json:{command:cmd}});
    await applyParseResult(res,cmd);
  }catch(e){toast(e.message);}finally{GZQ.busy=false;syncQuoteNodes();renderDockReal();renderModal();}
}

async function runParseImage(file,note){
  if(!file||!file.type.startsWith('image/'))return toast('请上传 PNG / JPG / WebP / GIF 图片');
  if(file.size>10*1024*1024)return toast('图片大小不能超过 10MB');
  if(GZQ.img&&GZQ.img.preview)URL.revokeObjectURL(GZQ.img.preview);
  const preview=URL.createObjectURL(file);
  GZQ.img={busy:true,preview,name:file.name||'image.png',error:''};
  openModal('work');syncQuoteNodes();
  try{
    const fd=new FormData();fd.append('file',file,file.name||'quote.png');fd.append('note',note||GZQ.cmdText||'');
    const res=await api('/gz-quotes/parse-image',{method:'POST',body:fd});
    GZQ.img={busy:false,preview,name:file.name||'image.png',error:''};
    await applyParseResult(res,null);
  }catch(e){GZQ.img={busy:false,preview,name:file.name||'image.png',error:e.message};toast(e.message);renderModal();}
  finally{syncQuoteNodes();renderDockReal();}
}

async function applyStdConfig(id){
  const s=(GZQ.stdConfigs||[]).find(x=>x.id===id);if(!s)return;
  const comps=s.components_json||[],led=comps.find(x=>x.slot==='led'),drv=comps.find(x=>x.slot==='driver'),opt=comps.find(x=>x.slot==='optic');
  if(led)GZQ.ledCode=led.code||'';
  if(drv){GZQ.drvCode=drv.code||'';GZQ.exclDrv=false;}
  if(opt)GZQ.opticCode=opt.code||'';
  Object.assign(GZQ.specs,s.specs_json||{});
  if(!GZQ.model){await runParse(s.name||'SPECTRUM');return;}
  await recalc(false);toast(`已套用广州标准配置「${s.name}」`);
}

async function saveGz(submitReview){
  if(!GZQ.model)return;
  GZQ.busy=true;renderModal();
  try{
    const r=await api('/gz-quotes',{method:'POST',json:Object.assign(calcPayload(false),{
      customer:GZQ.customer||'待定客户',gz_customer_uuid:GZQ.gzCustUuid,lead_id:GZQ.leadId,
      header_id:+GZQ.headerId||1,terms_id:+GZQ.termsId||3,bank_id:+GZQ.bankId||3,
      customer_code:GZQ.custCode,valid_until:GZQ.validUntil,source_command:GZQ.cmdText||($('#cmd')&&$('#cmd').value)||'',
      auto_push_gz:true,submit_gz_review:!!submitReview
    })});
    GZQ.tab='hist';await loadMeta(true);toast(`已生成广州格式报价 ${r.qid}，正在同步广州 ERP`);
  }catch(e){toast(e.message);}finally{GZQ.busy=false;renderModal();}
}

async function onModalClick(e){
  const b=e.target.closest('[data-qz],[data-act]');if(!b)return;
  if(b.dataset.act){e.stopPropagation();if(A[b.dataset.act])A[b.dataset.act](b.dataset.v);return;}
  const act=b.dataset.qz,v=b.dataset.v;
  if(act==='close')return closeModal();
  if(act==='openSupBridge'){closeModal();if(window.ORCH)window.ORCH.open('bridge');return;}
  if(act&&act.startsWith('tab:')){GZQ.tab=act.slice(4);return renderModal();}
  if(act==='refresh'){await loadMeta(true);return toast('已刷新广州 BOM 与易飞物料库');}
  if(act==='parseCmd')return runParse(($('#qzCmd')&&$('#qzCmd').value)||GZQ.cmdText);
  if(act==='ex1'){const t='SPECTRUM 55大 四线轨道灯 配F90 V10A芯片 伊戈尔电源 15W 黑色 200套';GZQ.cmdText=t;return runParse(t);}
  if(act==='ex2'){const t='52.08516 20W 3000K CRI90 36° CREE 1820 芯片 DALI 200套';GZQ.cmdText=t;return runParse(t);}
  if(act==='clearImg'){if(GZQ.img&&GZQ.img.preview)URL.revokeObjectURL(GZQ.img.preview);GZQ.img={busy:false,preview:'',name:'',error:''};GZQ.uncertainties=[];return renderModal();}
  if(act==='toggleBom'){GZQ.showBom=!GZQ.showBom;return renderModal();}
  if(act==='searchBom'){const r=await api('/gz-quotes/search?kind=bom&q='+encodeURIComponent(($('#qzBomQ')||{}).value||''));GZQ.bomSearch=r.items||[];GZQ.thirdPartySearch=r.third_party_hits||[];return renderModal();}
  if(act==='quoteThirdParty'){closeModal();if(window.ORCH&&window.ORCH.openSourcingFor)return window.ORCH.openSourcingFor(`找第三方灯具 ${v} 并准备报价（参考输入：${GZQ.cmdText||v}）`,GZQ.customer);return;}
  if(act==='pickBom'){const prevCands=(GZQ.res&&GZQ.res.bom_candidates)||[];GZQ.model=v;GZQ.bomSearch=[];const r=await api('/gz-quotes/parse',{method:'POST',json:{command:v}});GZQ.res=Object.assign(GZQ.res||{},{bom:r.bom,bom_candidates:prevCands.some(x=>x.model===v)?prevCands:r.bom_candidates});return recalc(true);}
  if(act==='pickThirdParty'){
    const list=[...(GZQ.thirdPartySearch||[]),...((GZQ.res&&GZQ.res.third_party_hits)||[])];
    const tp=list.find(x=>x.supplier_model===v);
    GZQ.model=v;GZQ.ledCode='';GZQ.drvCode='';GZQ.opticCode='';GZQ.connCode='';GZQ._dirtyLocal=false;
    if(tp){
      GZQ.dimensions=tp.outer_size||'';
      Object.assign(GZQ.specs,{
        ...(tp.power_label?{power:tp.power_label}:{}),
        ...(tp.cutout_mm?{cutout:`Ø${tp.cutout_mm} mm`}:{}),
        ...(tp.beam_deg?{beam:tp.beam_deg}:{}),
        ...(tp.cct?{cct:tp.cct}:{}),
        ...(tp.cri?{cri:tp.cri}:{}),
        ...(tp.ip_rating?{ip:tp.ip_rating}:{}),
      });
      GZQ.res=Object.assign(GZQ.res||{},{
        bom:{model:v,name:tp.product_name||v,dimensions:tp.outer_size||'',cutout:tp.cutout_mm!=null?String(tp.cutout_mm):'',base_cost_cny:tp.min_price||0,image_url:tp.image_url||'',is_third_party:true,supplier_name:tp.supplier_name,source_loc_label:tp.source_loc_label,rows:[{name:`第三方整灯采购价（${tp.supplier_name||'供应商'}）`,spec:`${tp.source_doc_title||''} ${tp.source_loc_label||''}`.trim(),subtotal:tp.min_price||0}]},
        match_info:{source:'third_party_exact',label:`广州第三方资料库精确命中（${tp.supplier_name||'供应商'} · ${v}）`,detail:`采购价 ¥${tp.min_price??'待核'} ${tp.currency||'CNY'} · 来源：${tp.source_loc_label||''}`},
      });
    }
    return recalc(false);
  }
  if(act==='searchLed'){const r=await api('/gz-quotes/search?kind=led&q='+encodeURIComponent(($('#qzLedQ')||{}).value||''));GZQ.ledSearch=r.items||[];if(r.items&&r.items[0])GZQ.ledCode=r.items[0].item_code;return recalc(true);}
  if(act==='searchDrv'){const r=await api('/gz-quotes/search?kind=driver&q='+encodeURIComponent(($('#qzDrvQ')||{}).value||''));GZQ.drvSearch=r.items||[];if(r.items&&r.items[0]){GZQ.drvCode=r.items[0].item_code;GZQ.exclDrv=false;}return recalc(true);}
  if(act==='searchOpt'){const r=await api('/gz-quotes/search?kind=optic&q='+encodeURIComponent(($('#qzOptQ')||{}).value||''));GZQ.opticSearch=r.items||[];if(r.items&&r.items[0])GZQ.opticCode=r.items[0].item_code;return recalc(true);}
  if(act==='searchConn'){const r=await api('/gz-quotes/search?kind=connector&q='+encodeURIComponent(($('#qzConnQ')||{}).value||''));GZQ.connSearch=r.items||[];if(r.items&&r.items[0])GZQ.connCode=r.items[0].item_code;return recalc(false);}
  if(act==='searchCust'){const r=await api('/gz-quotes/search?kind=customer&q='+encodeURIComponent(($('#qzCustQ')||{}).value||GZQ.customer||''));GZQ.custSearch=r.items||[];return renderModal();}
  if(act==='pickCust'){const c=(GZQ.custSearch||[]).find(x=>x.public_id===v);if(!c)return;GZQ.gzCustUuid=c.public_id;GZQ.gzCustCode=c.code||'';GZQ.customer=c.name||c.name_en;GZQ.custSearch=[];return renderModal();}
  if(act==='resetSpecs')return recalc(true);
  if(act==='pickQty'){GZQ.qty=+v||100;return recalc(false);}
  if(act==='saveDraft')return saveGz(false);
  if(act==='saveSubmit')return saveGz(true);
  if(act==='clear'){GZQ.res=null;GZQ.model='';GZQ.specs={};GZQ.uncertainties=[];GZQ.thirdPartySearch=[];syncQuoteNodes();renderDockReal();renderModal();}
}

function onModalInput(e){
  const t=e.target;if(!t)return;
  if(t.id==='qzCmd'){GZQ.cmdText=t.value;return;}
  if(t.id==='qzCustQ'){
    GZQ.customer=t.value;GZQ.gzCustUuid='';GZQ.gzCustCode='';clearTimeout(_custT);
    const q=GZQ.customer.trim(),box=$('#qzCustList');if(!q){GZQ.custSearch=[];if(box)setHTML(box,'');return;}
    _custT=setTimeout(async()=>{try{const r=await api('/gz-quotes/search?kind=customer&q='+encodeURIComponent(q));GZQ.custSearch=r.items||[];if($('#qzCustList'))setHTML($('#qzCustList'),GZQ.custSearch.map(x=>`<button type="button" class="sm" data-qz="pickCust" data-v="${esc(x.public_id)}">${esc((x.code?x.code+' · ':'')+x.name)}</button>`).join(''));}catch(_){}},260);
    return;
  }
  const sp=t.dataset.qzSpec,fk=t.dataset.qzF;
  if(sp){
    GZQ.specs[sp]=t.value;if(sp==='finish')GZQ.finish=t.value;GZQ._dirtyLocal=true;
    const prev=$('#qzPrevSpec');if(prev)prev.textContent=liveSpecLines(GZQ).map((v,i)=>`${i+1}. ${v}`).join('\n');
    clearTimeout(_recalcT);_recalcT=setTimeout(()=>recalc(false,true),550);return;
  }
  if(fk&&t.tagName!=='SELECT'&&t.type!=='checkbox'&&t.type!=='date'){
    GZQ[fk]=t.value;
    if(['notes','dimensions'].includes(fk)){GZQ._dirtyLocal=true;const prev=$('#qzPrevSpec');if(prev)prev.textContent=liveSpecLines(GZQ).map((v,i)=>`${i+1}. ${v}`).join('\n');}
    clearTimeout(_recalcT);_recalcT=setTimeout(()=>recalc(false,true),500);
  }
}

function onModalChange(e){
  const t=e.target;if(!t)return;
  if(t.id==='qzImgIn'){const f=t.files&&t.files[0];if(f)runParseImage(f);t.value='';return;}
  const fk=t.dataset.qzF;if(!fk)return;
  const v=t.type==='checkbox'?t.checked:t.value;
  if(fk==='stdCfg'){t.value='';return applyStdConfig(v);}
  if(fk==='exclDrv'){GZQ.exclDrv=!!v;return recalc(true);}
  if(['ledCode','drvCode','opticCode'].includes(fk)){GZQ[fk]=v;return recalc(true);}
  if(fk==='connCode'){GZQ.connCode=v;return recalc(false);}
  GZQ[fk]=['headerId','termsId','bankId'].includes(fk)?(+v||1):v;
  if(['currency','level','mode','qty','margin','multiplier','manualPrice','discountPct','validUntil'].includes(fk))recalc(false);
}

function renderDockReal(){
  const dk=$('#dkBody');if(!dk)return;let host=$('#dkGzReal');
  if(!host){host=document.createElement('div');host.id='dkGzReal';dk.appendChild(host);}
  const hb=$('#dkHistBtn');if(hb)hb.textContent=`历史 (${(GZQ.quotes||[]).length})`;
  if(!B.tok||!GZQ.status||!GZQ.status.bom_count){host.innerHTML='';return;}
  const r=GZQ.res,c=r&&r.calc,b=r&&r.bom,sp=GZQ.specs||{};
  setHTML(host,b&&c?`<div class="qz-docksum"><b data-notr>${esc(b.model)}</b><span>${esc([sp.power,sp.cct,sp.dimming,sp.finish].filter(Boolean).join(' · '))}</span><span class="sp"></span><b>${esc(c.currency)} ${c.net_unit_price.toFixed(2)}</b><small class="mut">×${c.qty}=${c.net_total.toLocaleString()} (${c.gross_margin_pct}%)</small><button type="button" class="sm pri" data-act="qzOpen">在工作台微调 →</button></div>`:'');
}

SAPI.gzQuotePanel=function(){
  if(!B.tok)return null;loadMeta();
  const body=`<div class="qz-card"><div style="margin-bottom:6px">广州 ERP <b>676 款 BOM</b> · 一句话与图片识图报价已升级至三栏同款工作台。</div>
    <div class="frow">${sm('🖥️ 打开智能报价工作台','qzOpen',null,1)}${sm(`📋 已保存 (${GZQ.quotes.length})`,'qzOpenHist')}</div></div>
    <div class="frow" style="margin:6px 0"><input id="gzqPanelCmd" value="${esc(($('#cmd')&&$('#cmd').value)||GZQ.cmdText||'')}" placeholder="如：SPECTRUM 55大 四线轨道灯 15W 黑色"><button class="sm pri" data-act="gzqPanelRun">AI 报价</button></div>`;
  const hist=GZQ.quotes.slice(0,5).map(q=>`<tr><td><b>${esc(q.gz_quote_number||q.qid)}</b></td><td>${esc(q.customer)}</td><td>${esc(q.currency)} ${(+q.net_unit_price||0).toFixed(2)}</td><td>${gzStTag(q)}</td><td>${sm('PDF','gzqPdf',q.id)}</td></tr>`).join('');
  return [['gzq-main',body],['gzq-hist',`<div class="ps"><h4>最近报价单 (${GZQ.quotes.length})</h4>${hist?`<table class="t">${hist}</table>`:'<div class="note">暂无记录</div>'}</div>`]];
};

const origPanel=SAPI.panel;
SAPI.panel=function(id,c,w){if(B.tok&&GZQ.status&&GZQ.status.bom_count&&['cmd','cfg','cost','quo','appr'].includes(id)&&S.scene==='quote')return SAPI.gzQuotePanel(id);return origPanel?origPanel(id,c,w):null;};
const origSendCmd=A.sendCmd;
A.sendCmd=function(){if(B.tok&&GZQ.status&&GZQ.status.bom_count)return runParse($('#cmd').value);return origSendCmd();};

document.addEventListener('change',e=>{if(e.target&&e.target.id==='dkGzImg'){const fs=[...(e.target.files||[])];if(fs.length)handleIncomingImages(fs,($('#cmd')&&$('#cmd').value)||'');e.target.value='';}});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&GZQ.open)closeModal();});
document.addEventListener('paste',e=>{
  const om=$('#orchModal');if(om&&!om.hidden)return;
  const imgs=extractImgs(e.clipboardData);if(!imgs.length)return;
  if(GZQ.open){e.preventDefault();return handleIncomingImages(imgs,GZQ.cmdText);}
  const dk=$('#dock');
  const busyModal=['#modal','#gaModal','#searchModal','#admModal'].some(sel=>{const m=$(sel);return m&&!m.hidden;});
  if(dk&&!dk.hidden&&!busyModal){e.preventDefault();return handleIncomingImages(imgs,($('#cmd')&&$('#cmd').value)||'');}
});
(()=>{
  const dk=$('#dock');if(!dk)return;
  dk.addEventListener('dragover',e=>{if(e.dataTransfer&&[...e.dataTransfer.types].includes('Files')){e.preventDefault();dk.classList.add('qz-dock-over');}});
  dk.addEventListener('dragleave',e=>{if(!dk.contains(e.relatedTarget))dk.classList.remove('qz-dock-over');});
  dk.addEventListener('drop',e=>{const imgs=extractImgs(e.dataTransfer);if(!imgs.length)return;e.preventDefault();dk.classList.remove('qz-dock-over');handleIncomingImages(imgs,($('#cmd')&&$('#cmd').value)||'');});
})();

Object.assign(A,{
  qzOpen(){openModal('work');},
  qzOpenHist(){openModal('hist');},
  qzClose(){closeModal();},
  gzqSampleAi(){const t='SPECTRUM 55大 四线轨道灯 配F90 V10A芯片 伊戈尔电源 15W 黑色 200套';if($('#cmd'))$('#cmd').value=t;runParse(t);},
  gzqSampleCmd(){const t='52.08516这个产品，加上CREE 1820芯片 做一份报价';if($('#cmd'))$('#cmd').value=t;runParse(t);},
  gzqPanelRun(){runParse(($('#gzqPanelCmd')||{}).value||'');},
  async gzqPush(id){try{await api(`/gz-quotes/${id}/push-gz`,{method:'POST'});await loadMeta(true);toast('已加入推往广州草稿队列');}catch(e){toast(e.message);}},
  async gzqSubmitGz(id){try{await api(`/gz-quotes/${id}/submit-gz`,{method:'POST'});await loadMeta(true);toast('已发起广州审批');}catch(e){toast(e.message);}},
  async gzqSendExt(id){try{GZQ.extDraft=await api(`/gz-quotes/${id}/send-external`,{method:'POST'});await loadMeta(true);toast('已解锁正式外发：'+GZQ.extDraft.gz_quote_number);}catch(e){toast(e.message);}},
  gzqCopyExt(){if(GZQ.extDraft&&navigator.clipboard){navigator.clipboard.writeText(GZQ.extDraft.email_subject+'\n\n'+GZQ.extDraft.email_body);toast('已复制外发邮件内容');}},
  gzqCloseExt(){GZQ.extDraft=null;renderModal();},
  async gzqPdf(id){try{const r=await fetch(`${SAPI.API}/gz-quotes/${id}/pdf`,{headers:{Authorization:'Bearer '+B.tok}});if(!r.ok)throw new Error('PDF 打开失败');window.open(URL.createObjectURL(await r.blob()),'_blank');}catch(e){toast(e.message);}}
});
})();
