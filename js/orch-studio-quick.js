/* Soulighting AI Workflow Center · js/orch-studio-quick.js — 快速报价工作流（多截图+文字解析→改价→广州审核→出PDF/Excel+写信发送） */
'use strict';
(function(W){
const {B,api}=W.__slApi||{};
const ST_ZH={draft:'草稿调整中',pending_review:'已送广州审核',approved:'已出PDF/Excel',rejected:'已退回',superseded:'已被新版替代'};
const EM_ZH={draft:'邮件草稿',approved:'邮件已审',sent:'已发送客户',queued:'队列待发',failed:'发送失败',unknown:'待核实'};
const QQ={
  loaded:false,loading:false,files:[],quotes:[],selId:null,q:null,draft:null,emails:[],selEmailId:null,
  emailDraft:null,gzCheck:null,compHits:[],compTarget:null,
  form:{instruction:'',customer_code:'',currency:'USD',customer_level:'P3',qty:'200'},
  fin:{email_language:'en',to_email:'',account_id:'legacy-1',email_brief:'',force_confirm:true},
};

function syncDraft(q){
  if(!q){QQ.draft=null;return;}
  QQ.draft={
    customer_code:q.customer_code||'',customer_name:q.customer_name||'',customer_level:q.customer_level||'P3',
    currency:q.currency||'USD',pricing_mode:q.pricing_mode||'level',multiplier:+(q.multiplier||1.8),
    packaging_fee:+(q.packaging_fee||0),freight_fee:+(q.freight_fee||0),other_fee:+(q.other_fee||0),
    payment_terms:q.payment_terms||'',delivery_terms:q.delivery_terms||'',trade_terms:q.trade_terms||'EXWORK',
    lines:(q.lines_json||[]).map(l=>({...l,specs:{...(l.specs||{})},cost_breakdown:{...(l.cost_breakdown||{kit_rmb:l.purchase_price||0,chip_rmb:0,driver_rmb:0,misc_rmb:0})}})),
  };
}

function syncEmailDraft(em){
  QQ.selEmailId=em?em.id:null;
  QQ.emailDraft=em?{to_email:em.to_email||'',cc_emails:em.cc_emails||'',subject:em.subject||'',body_text:em.body_text||''}:null;
}

async function load(st,render,opts){
  const o=opts||{};
  if(QQ.loading&&!o.force)return;
  QQ.loading=true;if(render)render();
  try{
    const r=await api('/quick-quote/list');
    QQ.quotes=r.quotes||[];QQ.loaded=true;
    const pick=o.selectId||(QQ.selId&&QQ.quotes.some(x=>x.id===QQ.selId)?QQ.selId:(QQ.quotes[0]&&QQ.quotes[0].id));
    if(pick){
      QQ.selId=pick;
      const d=await api(`/quick-quote/${pick}`);
      QQ.q=d.quote||null;QQ.emails=d.emails||[];syncDraft(QQ.q);
      const pickEm=(o.emailId&&QQ.emails.find(x=>x.id===o.emailId))||QQ.emails[0]||null;
      syncEmailDraft(pickEm);
    }else{QQ.selId=null;QQ.q=null;QQ.emails=[];syncDraft(null);syncEmailDraft(null);}
  }catch(e){toast(e.message);}
  finally{QQ.loading=false;if(render)render();}
}

const isImgFile=f=>!!(f&&((f.type&&f.type.startsWith('image/'))||/\.(png|jpe?g|webp|gif|bmp)$/i.test(f.name||'')));
function extractImages(dt){
  if(!dt)return [];
  const out=[],seen=new Set();
  const push=f=>{if(!isImgFile(f))return;const k=`${f.name}|${f.size}|${f.lastModified||0}`;if(!seen.has(k)){seen.add(k);out.push(f);}};
  for(const it of (dt.items||[])){if(it.kind==='file')push(it.getAsFile());}
  for(const f of (dt.files||[]))push(f);
  return out;
}

function addFiles(fileList,render){
  for(const f of (fileList||[])){
    if(!isImgFile(f))continue;
    if(QQ.files.length>=8){toast('最多支持 8 张截图');break;}
    const url=URL.createObjectURL(f);
    QQ.files.push({file:f,url,name:f.name||'screenshot.png'});
  }
  if(render)render();
}

function onPaste(e,render){
  const imgs=extractImages(e&&e.clipboardData);
  if(imgs.length){e.preventDefault();addFiles(imgs,render);toast(`已粘贴 ${imgs.length} 张截图`);}
}

function onDrop(e,render){
  const imgs=extractImages(e&&e.dataTransfer);
  if(imgs.length){e.preventDefault();addFiles(imgs,render);toast(`已拖入 ${imgs.length} 张截图`);}
}

function ingestFiles(fileList,note,render){
  if(note&&!QQ.form.instruction)QQ.form.instruction=note;
  addFiles(fileList,render);
}

async function downloadFile(qid,kind){
  try{
    const resp=await fetch(`${(B&&B.base)||'/api/v1'}/wf-quotes/${qid}/${kind}`,{headers:{authorization:`Bearer ${B.tok}`}});
    if(!resp.ok)throw new Error('下载失败');
    const blob=await resp.blob(),a=document.createElement('a');
    a.href=URL.createObjectURL(blob);a.download=`${QQ.q.quote_number||QQ.q.quote_uid}.${kind==='pdf'?'pdf':'xlsx'}`;
    document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),3000);
  }catch(e){toast(e.message);}
}

function render(st,renderFn){
  if(!QQ.loaded&&!QQ.loading)setTimeout(()=>load(st,renderFn),10);
  const q=QQ.q,d=QQ.draft,em=QQ.emails.find(x=>x.id===QQ.selEmailId)||null,ed=QQ.emailDraft;
  const shotsHtml=QQ.files.map((x,i)=>`<div class="qq-shot"><img src="${x.url}" alt=""><button type="button" data-qq="rmImg:${i}">✕</button></div>`).join('');
  const listHtml=QQ.quotes.map(x=>`<button class="em-item${x.id===QQ.selId?' on':''}" data-qq="sel:${x.id}">
    <div class="or-it-top"><b>${esc(x.gz_quote_number||x.quote_number||x.quote_uid)}</b>
      <span class="or-st ${x.status==='approved'?'st-done':x.status==='pending_review'?'st-waiting_approval':'st-queued'}">${esc(ST_ZH[x.status]||x.status)}</span></div>
    <div class="or-it-sub"><span>${esc(x.customer_name||x.customer_code||'未指定客户')}</span><span>${esc(x.currency)} ${(+x.grand_total||0).toFixed(2)}</span></div>
  </button>`).join('')||'<div class="mut" style="padding:8px;font-size:11.5px">暂无快速报价记录</div>';

  const leftCol=`<div class="em-col">
    <div class="or-card">
      <div class="or-card-hd"><span>⚡ 快速报价：截图 + 配置文字</span></div>
      <div style="font-size:11px;color:var(--mut);margin-bottom:6px">支持 Ctrl/⌘+V 直接粘贴、拖拽多张截图到此处或点击选图（最多 8 张），再附带芯片/电源/数量要求：</div>
      <div class="qq-shots" data-qq-drop="1">${shotsHtml}<label class="qq-add">+ 选图<input id="qqFileInp" type="file" accept="image/*" multiple hidden></label></div>
      <div class="qt-grid" style="margin-top:6px">
        <label>客户编码/名称<input class="qt-inp" data-qqf="customer_code" value="${esc(QQ.form.customer_code)}" placeholder="如 LEGACY-1411"></label>
        <label>币种<select class="qt-inp" data-qqf="currency"><option value="USD"${QQ.form.currency==='USD'?' selected':''}>USD</option><option value="EUR"${QQ.form.currency==='EUR'?' selected':''}>EUR</option><option value="CNY"${QQ.form.currency==='CNY'?' selected':''}>CNY</option></select></label>
        <label>等级<select class="qt-inp" data-qqf="customer_level">${['P0','P1','P2','P3','P4'].map(lv=>`<option value="${lv}"${QQ.form.customer_level===lv?' selected':''}>${lv}</option>`).join('')}</select></label>
        <label>默认数量<input class="qt-inp" type="number" data-qqf="qty" value="${esc(QQ.form.qty)}"></label>
      </div>
      <label style="display:flex;flex-direction:column;gap:3px;font-size:11px;color:var(--mut);margin-top:6px">配什么芯片 / 电源 / 客户说明
        <textarea class="qt-inp" rows="3" data-qqf="instruction" style="width:100%" placeholder="例：配普瑞3000K COB芯片，伊戈尔无频闪驱动，数量200套，美元报价">${esc(QQ.form.instruction)}</textarea>
      </label>
      <button class="pri sm" style="width:100%;margin-top:8px" data-qq="parse"${QQ.loading||!QQ.files.length?' disabled':''}>⚡ AI 解析截图与文字 → 生成报价单</button>
    </div>
    <div class="or-card" style="flex:1;min-height:0;display:flex;flex-direction:column">
      <div class="or-card-hd"><span>快速报价列表 (${QQ.quotes.length})</span><span class="sp"></span>
        <button class="sm" data-qq="reload"${QQ.loading?' disabled':''}>↻</button></div>
      <div class="em-list">${listHtml}</div>
    </div>
  </div>`;

  let rightCol='<div class="em-col"><div class="or-card"><div class="mut">请在左侧粘贴/上传资料中心截图并点击解析，或选择已有快速报价单。</div></div></div>';
  if(q&&d){
    const locked=q.status==='approved',dis=locked?' disabled':'';
    const meta=(q.rules_snapshot_json&&q.rules_snapshot_json.quick_quote_meta)||{};
    const s1=true,s2=!!q.id,s3=q.gz_sync_status==='acked',s4=locked&&!!q.pdf_path,s5=em&&em.status==='sent';
    const pipe=`<div class="qq-pipe">${[['① 传图解析',s1],['② 调整报价',s2],['③ 广州审核',s3],['④ PDF/Excel+写信',s4],['⑤ 发给客户',s5]].map(([t,on])=>`<span class="or-st ${on?'st-done':'st-queued'}">${t}</span>`).join('')}</div>`;
    const rowsHtml=(q.lines_json||[]).map((l,i)=>{
      const dl=d.lines[i]||l,cb=dl.cost_breakdown||{},im=(l.images||[])[0];
      const thumb=im&&im.url?`<img class="src-img sm" src="${esc(im.url)}">`:'无图';
      return `<tr>
        <td>${thumb}</td>
        <td><b>${esc(dl.supplier_model||'')}</b><div class="mut" style="font-size:10.5px">${esc(dl.supplier_name||'')}</div>
          <input class="qt-inp" style="width:130px" data-qql="${i}:product_name" value="${esc(dl.product_name||'')}"${dis}></td>
        <td><div style="display:flex;gap:3px;flex-wrap:wrap;font-size:11px">
          <span>套¥<input class="qt-inp" type="number" step="0.1" style="width:48px" data-qqcb="${i}:kit_rmb" value="${cb.kit_rmb||0}"${dis}></span>
          <span>芯¥<input class="qt-inp" type="number" step="0.1" style="width:46px" data-qqcb="${i}:chip_rmb" value="${cb.chip_rmb||0}"${dis}></span>
          <span>驱¥<input class="qt-inp" type="number" step="0.1" style="width:46px" data-qqcb="${i}:driver_rmb" value="${cb.driver_rmb||0}"${dis}></span>
          <span>杂¥<input class="qt-inp" type="number" step="0.1" style="width:42px" data-qqcb="${i}:misc_rmb" value="${cb.misc_rmb||0}"${dis}></span>
        </div>
        <div class="mut" style="font-size:10.5px">芯:${esc(cb.chip_name||'未匹配')} | 驱:${esc(cb.driver_name||'未匹配')}
          ${!locked?`<button class="sm" data-qq="pickComp:${i}:led">换芯</button><button class="sm" data-qq="pickComp:${i}:driver">换驱</button>`:''}</div></td>
        <td><input class="qt-inp" type="number" style="width:56px" data-qql="${i}:qty" value="${dl.qty||100}"${dis}></td>
        <td><b>${(+l.net_unit_price||0).toFixed(2)}</b><div class="mut" style="font-size:10px">${(+l.net_margin_pct||0).toFixed(1)}%</div></td>
        <td><b>${(+l.line_total||0).toFixed(2)}</b>${!locked?`<button class="sm" data-qq="delLine:${i}">✕</button>`:''}</td>
      </tr>`;
    }).join('');

    const compPicker=QQ.compTarget?`<div class="or-card"><div class="or-card-hd"><span>🔍 易飞物料库替换（第 ${QQ.compTarget.idx+1} 行 · ${QQ.compTarget.slot}）</span><span class="sp"></span><button class="sm" data-qq="closeComp">关闭</button></div>
      <div style="display:flex;gap:6px;margin-bottom:6px"><input id="qqCompQ" class="qt-inp" style="flex:1" placeholder="输入型号或关键词搜索"><button class="sm" data-qq="searchComp">搜索</button></div>
      <div style="max-height:140px;overflow:auto;font-size:11.5px">${QQ.compHits.map((c,ci)=>`<div style="display:flex;gap:8px;padding:4px 0;border-bottom:1px solid var(--line);align-items:center"><span style="flex:1"><b>${esc(c.item_name)}</b> · ${esc(c.spec)}</span><b>¥${esc(c.unit_cost_cny||0)}</b><button class="sm" data-qq="applyComp:${ci}">选用</button></div>`).join('')||'<div class="mut">请输入关键词搜索易飞物料</div>'}</div></div>`:'';

    const emTabs=QQ.emails.map((x,ei)=>`<button class="sm${x.id===QQ.selEmailId?' pri':''}" data-qq="selEmail:${x.id}">邮件#${ei+1} (${esc(EM_ZH[x.status]||x.status)})</button>`).join('');
    rightCol=`<div class="em-col">
      <div class="or-card">
        <div class="or-card-hd"><span>📋 ${esc(q.gz_quote_number||q.quote_number||q.quote_uid)}</span>
          <span class="or-st ${locked?'st-done':'st-waiting_approval'}">${esc(ST_ZH[q.status]||q.status)}</span>
          <span class="sp"></span><b>总额：${esc(q.currency)} ${(+q.grand_total||0).toFixed(2)} · 均毛利 ${(+q.avg_margin_pct||0).toFixed(1)}%</b>
        </div>
        ${pipe}
        ${meta.ai_summary?`<div class="mut" style="font-size:11.5px;margin-top:6px">AI 解析：${esc(meta.ai_summary)}</div>`:''}
        <div class="qt-grid" style="margin-top:6px">
          <label>客户编码<input class="qt-inp" data-qqh="customer_code" value="${esc(d.customer_code)}"${dis}></label>
          <label>客户名称<input class="qt-inp" data-qqh="customer_name" value="${esc(d.customer_name)}"${dis}></label>
          <label>币种<select class="qt-inp" data-qqh="currency"${dis}><option value="USD"${d.currency==='USD'?' selected':''}>USD</option><option value="EUR"${d.currency==='EUR'?' selected':''}>EUR</option><option value="CNY"${d.currency==='CNY'?' selected':''}>CNY</option></select></label>
          <label>等级<select class="qt-inp" data-qqh="customer_level"${dis}>${['P0','P1','P2','P3','P4'].map(lv=>`<option value="${lv}"${d.customer_level===lv?' selected':''}>${lv}</option>`).join('')}</select></label>
          <label>倍率<input class="qt-inp" type="number" step="0.05" data-qqh="multiplier" value="${d.multiplier}"${dis}></label>
        </div>
        <div style="overflow:auto;margin-top:8px"><table class="or-tbl">
          <tr><th>图</th><th>型号与产品名</th><th>采购拆分(RMB=套+芯+驱+杂)</th><th>数量</th><th>单价/毛利</th><th>小计</th></tr>
          ${rowsHtml}
        </table></div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px">
          ${!locked?`<button class="sm" data-qq="addLine">➕ 添加一行</button><button class="pri sm" data-qq="saveQuote"${QQ.loading?' disabled':''}>💾 重算并保存修改</button>`:''}
          <button class="sm" data-qq="submitGz"${QQ.loading||locked?' disabled':''}>📤 确认并发回广州审核</button>
          <button class="sm" data-qq="checkGz"${QQ.loading||!q.gz_quote_id?' disabled':''}>🔍 查广州审核实态</button>
        </div>
        ${QQ.gzCheck?`<div class="note" style="margin-top:6px;font-size:11.5px">广州实库：<b>${esc(QQ.gzCheck.gz_quote_number||'—')}</b> · 审核状态 <b>${esc(QQ.gzCheck.gz_status||'—')}</b> · 总额 ${esc(QQ.gzCheck.currency)} ${QQ.gzCheck.total} (${QQ.gzCheck.line_count}行)</div>`:''}
      </div>
      ${compPicker}
      <div class="or-card">
        <div class="or-card-hd"><span>📄 广州审核后出正式 PDF / Excel + 生成可重写客户邮件</span></div>
        <div class="qt-grid">
          <label>邮件语种<select class="qt-inp" data-qqm="email_language">${[['en','English'],['zh','简体中文'],['vi','Tiếng Việt'],['fr','Français'],['es','Español']].map(([k,v])=>`<option value="${k}"${QQ.fin.email_language===k?' selected':''}>${v}</option>`).join('')}</select></label>
          <label>收件邮箱<input class="qt-inp" data-qqm="to_email" value="${esc(QQ.fin.to_email)}" placeholder="客户邮箱或 tech@artdon.cn"></label>
          <label style="grid-column:1/-1">写信参考文字（生成/重写邮件均参考此要求）<input class="qt-inp" data-qqm="email_brief" value="${esc(QQ.fin.email_brief)}" placeholder="例：强调配普瑞3000K与伊戈尔驱动，LZ5001现货可寄样，LZ5003/5004交期35天"></label>
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px;align-items:center">
          <label style="font-size:11.5px;display:inline-flex;gap:4px;align-items:center"><input type="checkbox" data-qqm="force_confirm"${QQ.fin.force_confirm?' checked':''}>我已核实广州审核通过</label>
          ${!locked?`<button class="pri sm" data-qq="finalize"${QQ.loading?' disabled':''}>📄 生成正式 PDF/Excel + AI 写信</button>`:''}
          ${q.pdf_path?`<button class="sm" data-qq="dlPdf">⬇ 下载报价 PDF</button>`:''}
          ${q.excel_path?`<button class="sm" data-qq="dlExcel">⬇ 下载报价 Excel</button>`:''}
          <button class="sm" data-qq="regenEmail"${QQ.loading||!locked?' disabled':''}>✨ 按参考文字重新生成邮件</button>
        </div>
      </div>
      ${em&&ed?`<div class="or-card">
        <div class="or-card-hd"><span>📧 邮件编辑与授权发送</span><div style="display:flex;gap:4px">${emTabs}</div><span class="sp"></span>
          <span class="or-st ${em.status==='sent'?'st-done':'st-waiting_approval'}">${esc(EM_ZH[em.status]||em.status)}</span></div>
        <div class="qt-grid">
          <label>收件人<input class="qt-inp" data-qqe="to_email" value="${esc(ed.to_email)}"></label>
          <label>主题<input class="qt-inp" data-qqe="subject" value="${esc(ed.subject)}"></label>
        </div>
        <textarea class="qt-inp" rows="6" data-qqe="body_text" style="width:100%;margin-top:6px">${esc(ed.body_text)}</textarea>
        <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px">
          <button class="sm" data-qq="saveEmail"${QQ.loading||em.status==='sent'?' disabled':''}>💾 保存并审核通过邮件</button>
          <button class="pri sm" data-qq="sendEmail"${QQ.loading||em.status==='sent'?' disabled':''}>🚀 发送给客户并回传广州</button>
        </div>
        ${em.status==='sent'?`<div class="qt-ok" style="margin-top:6px">已通过 ${esc(em.sender_email)} 发送！CRM跟进 #${esc(em.gz_customer_followup_id||'')} · 报价跟进 #${esc(em.gz_quote_followup_id||'')}</div>`:''}
      </div>`:''}
    </div>`;
  }
  return `<div class="em-2col">${leftCol}${rightCol}</div>`;
}

function onInput(t){
  if(t.id==='qqFileInp'){addFiles(t.files,null);return;}
  if(t.dataset&&t.dataset.qqf)QQ.form[t.dataset.qqf]=t.value;
  else if(t.dataset&&t.dataset.qqm)QQ.fin[t.dataset.qqm]=t.type==='checkbox'?t.checked:t.value;
  else if(t.dataset&&t.dataset.qqh&&QQ.draft)QQ.draft[t.dataset.qqh]=t.value;
  else if(t.dataset&&t.dataset.qqe&&QQ.emailDraft)QQ.emailDraft[t.dataset.qqe]=t.value;
  else if(t.dataset&&t.dataset.qql&&QQ.draft){const[i,k]=t.dataset.qql.split(':');if(QQ.draft.lines[+i])QQ.draft.lines[+i][k]=t.type==='number'?+t.value:t.value;}
  else if(t.dataset&&t.dataset.qqcb&&QQ.draft){const[i,k]=t.dataset.qqcb.split(':');if(QQ.draft.lines[+i])QQ.draft.lines[+i].cost_breakdown[k]=+t.value;}
}

async function onClick(cmd,render){
  if(cmd.startsWith('rmImg:')){QQ.files.splice(+cmd.slice(6),1);return render();}
  if(cmd==='reload')return load(null,render,{force:true});
  if(cmd.startsWith('sel:')){QQ.selId=+cmd.slice(4);QQ.gzCheck=null;return load(null,render,{force:true,selectId:QQ.selId});}
  if(cmd.startsWith('selEmail:')){syncEmailDraft(QQ.emails.find(x=>x.id===+cmd.slice(9))||null);return render();}
  if(cmd==='addLine'&&QQ.draft){QQ.draft.lines.push({supplier_model:'NEW-ITEM',product_name:'新增产品',qty:100,cost_breakdown:{kit_rmb:0,chip_rmb:0,driver_rmb:0,misc_rmb:0}});return render();}
  if(cmd.startsWith('delLine:')&&QQ.draft){QQ.draft.lines.splice(+cmd.slice(8),1);return render();}
  if(cmd.startsWith('pickComp:')){const[,i,s]=cmd.split(':');QQ.compTarget={idx:+i,slot:s};QQ.compHits=[];return render();}
  if(cmd==='closeComp'){QQ.compTarget=null;return render();}
  if(cmd.startsWith('applyComp:')&&QQ.compTarget&&QQ.draft){
    const c=QQ.compHits[+cmd.slice(10)],ln=QQ.draft.lines[QQ.compTarget.idx];
    if(c&&ln){const p=QQ.compTarget.slot==='led'?'chip':'driver';ln.cost_breakdown[`${p}_code`]=c.item_code;ln.cost_breakdown[`${p}_name`]=c.item_name;ln.cost_breakdown[`${p}_rmb`]=+(c.unit_cost_cny||0);}
    QQ.compTarget=null;return render();
  }
  if(cmd==='dlPdf'&&QQ.q)return downloadFile(QQ.q.id,'pdf');
  if(cmd==='dlExcel'&&QQ.q)return downloadFile(QQ.q.id,'excel');
  QQ.loading=true;render();
  try{
    if(cmd==='parse'){
      const fd=new FormData();
      QQ.files.forEach(x=>fd.append('files',x.file,x.name));
      Object.entries(QQ.form).forEach(([k,v])=>{if(v!==''&&v!=null)fd.append(k,String(v));});
      const resp=await fetch(`${(B&&B.base)||'/api/v1'}/quick-quote/parse`,{method:'POST',headers:{authorization:`Bearer ${B.tok}`},body:fd});
      const r=await resp.json();if(!resp.ok)throw new Error(r.detail||'解析失败');
      QQ.files=[];toast(`快速报价生成成功（${r.model}）`);await load(null,render,{force:true,selectId:r.quote&&r.quote.id});
    }else if(cmd==='searchComp'){
      const kw=(document.getElementById('qqCompQ')&&document.getElementById('qqCompQ').value)||'';
      const r=await api(`/quick-quote/components?slot=${QQ.compTarget.slot}&q=${encodeURIComponent(kw)}`);
      QQ.compHits=r.items||[];
    }else if(QQ.selId){
      const id=QQ.selId;
      if(cmd==='saveQuote'){await api(`/quick-quote/${id}`,{method:'PATCH',json:QQ.draft});toast('已按拆分采购价与规则重算保存');}
      else if(cmd==='submitGz'){await api(`/quick-quote/${id}`,{method:'PATCH',json:QQ.draft});const r=await api(`/quick-quote/${id}/submit-gz`,{method:'POST',json:{}});toast(r.ok?'已送回广州进入待审核':'送审失败');}
      else if(cmd==='checkGz'){QQ.gzCheck=await api(`/quick-quote/${id}/gz-review-status`);toast('已获取广州审核状态');}
      else if(cmd==='finalize'){
        const r=await api(`/quick-quote/${id}/finalize`,{method:'POST',json:QQ.fin});
        toast('正式 PDF/Excel 与客户邮件已生成');await load(null,render,{force:true,selectId:id,emailId:r.email&&r.email.id});return;
      }else if(cmd==='regenEmail'){
        const r=await api(`/quick-quote/${id}/regen-email`,{method:'POST',json:{language:QQ.fin.email_language,to_email:QQ.fin.to_email,account_id:QQ.fin.account_id,email_brief:QQ.fin.email_brief}});
        toast('已按参考文字重新生成邮件');await load(null,render,{force:true,selectId:id,emailId:r.email&&r.email.id});return;
      }else if(cmd==='saveEmail'&&QQ.selEmailId){
        await api(`/wf-emails/${QQ.selEmailId}`,{method:'PATCH',json:QQ.emailDraft});
        await api(`/wf-emails/${QQ.selEmailId}/approve`,{method:'POST',json:{delivery_mode:'immediate'}});
        toast('邮件已保存并审核通过');
      }else if(cmd==='sendEmail'&&QQ.selEmailId){
        await api(`/wf-emails/${QQ.selEmailId}/send`,{method:'POST',json:{}});
        toast('邮件已发出并回传广州 CRM/报价跟进');
      }
      await load(null,render,{force:true,selectId:id,emailId:QQ.selEmailId});
    }
  }catch(e){toast(e.message);}
  finally{QQ.loading=false;render();}
}

W.__orchQuick={render,load,onInput,onChange:(t,r)=>{if(t.id==='qqFileInp')addFiles(t.files,r);else onInput(t);},onClick,onPaste,onDrop,ingestFiles};
})(window);
