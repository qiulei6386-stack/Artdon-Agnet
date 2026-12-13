/* Soulighting AI Workflow Center · js/orch-studio-order.js — 阶段8 日本留存订单包与广州一键导入 */
'use strict';
(function(W){
const {api}=W.__slApi||{};
const ST_ZH={
  retained_jp:'🇯🇵 仅留存日本（未下单）',
  confirmed_ready_import:'✅ 订单已确认·待广州一键导入',
  imported_by_gz:'🇨🇳 广州已一键导入命名队列',
  cancelled:'已取消',
};
const ST_CLS={retained_jp:'st-queued',confirmed_ready_import:'st-waiting_approval',imported_by_gz:'st-done',cancelled:'st-cancelled'};
const OS={
  loaded:false,loading:false,handoffs:[],quotes:[],orderFollowups:[],
  selId:null,detail:null,gzVerify:null,
  prepForm:{quote_id:'',followup_id:'',po_number:'',confirmation_summary:''},
  confForm:{po_number:'',confirmation_summary:''},
};

function syncForms(h){
  if(!h){OS.confForm={po_number:'',confirmation_summary:''};return;}
  OS.confForm={po_number:h.po_number||'',confirmation_summary:h.confirmation_summary||''};
}

async function load(st,render,opts){
  const o=opts||{};
  if(OS.loading&&!o.force)return;
  OS.loading=true;if(render)render();
  try{
    const r=await api('/wf-orders');
    OS.handoffs=r.handoffs||[];OS.quotes=r.approved_quotes||[];OS.orderFollowups=r.order_followups||[];
    OS.loaded=true;
    if(!OS.prepForm.quote_id&&OS.quotes[0])OS.prepForm.quote_id=String(OS.quotes[0].id);
    if(!OS.prepForm.followup_id&&OS.orderFollowups[0])OS.prepForm.followup_id=String(OS.orderFollowups[0].id);
    const pick=o.selectId||(OS.selId&&OS.handoffs.some(x=>x.id===OS.selId)?OS.selId:(OS.handoffs[0]&&OS.handoffs[0].id));
    if(pick){
      OS.selId=pick;
      const d=await api(`/wf-orders/${pick}`);
      OS.detail=d.handoff||null;syncForms(OS.detail);
    }else{OS.selId=null;OS.detail=null;syncForms(null);}
  }catch(e){toast(e.message);}
  finally{OS.loading=false;if(render)render();}
}

function render(st,renderFn){
  if(!OS.loaded&&!OS.loading)setTimeout(()=>load(st,renderFn),10);
  const h=OS.detail;
  const qOpts=OS.quotes.map(q=>`<option value="${q.id}"${String(q.id)===String(OS.prepForm.quote_id)?' selected':''}>${esc(q.gz_quote_number||q.quote_number||q.quote_uid)} · ${esc(q.customer_name||q.customer_code||'')}</option>`).join('');
  const fuOpts='<option value="">不关联跟进确认记录</option>'+OS.orderFollowups.map(f=>`<option value="${f.id}"${String(f.id)===String(OS.prepForm.followup_id)?' selected':''}>${esc(f.followup_uid)} · ${esc(f.summary||'')}</option>`).join('');

  const listHtml=OS.handoffs.map(x=>`<button class="em-item${x.id===OS.selId?' on':''}" data-od="sel:${x.id}">
    <div class="or-it-top"><b>${esc(x.handoff_uid)}</b>
      <span class="or-st ${ST_CLS[x.status]||'st-queued'}">${esc(ST_ZH[x.status]||x.status)}</span></div>
    <div style="font-size:12px;margin:2px 0">${esc(x.gz_quote_number||'')} · ${esc(x.customer_name||x.customer_code||'')}</div>
    <div class="or-it-sub"><span>PO: ${esc(x.po_number||'待确认')}</span><span>${x.status==='imported_by_gz'?'广州已入命名队列':'资料留存日本'}</span></div>
  </button>`).join('')||'<div class="mut" style="padding:10px;font-size:12px">暂无订单资料包。未下单前产品资料均留存日本，确认后由广州一键导入。</div>';

  const leftCol=`<div class="em-col">
    <div class="or-card">
      <div class="or-card-hd"><span>🇯🇵 生成日本留存订单资料包</span></div>
      <div class="qt-grid" style="grid-template-columns:1fr">
        <label>已批准报价单<select class="qt-inp" data-odp="quote_id">${qOpts||'<option value="">暂无已批准报价</option>'}</select></label>
        <label>关联客户下单确认回复<select class="qt-inp" data-odp="followup_id">${fuOpts}</select></label>
        <label>客户 PO 编号（可选）<input class="qt-inp" data-odp="po_number" value="${esc(OS.prepForm.po_number)}" placeholder="如 PO-2026-889"></label>
        <button class="pri sm" data-od="prepare"${OS.loading||!OS.quotes.length?' disabled':''}>📦 生成留存资料包（不推广州）</button>
      </div>
    </div>
    <div class="or-card" style="flex:1;min-height:0;display:flex;flex-direction:column">
      <div class="or-card-hd"><span>订单资料包列表 (${OS.handoffs.length})</span><span class="sp"></span>
        <button class="sm" data-od="reload"${OS.loading?' disabled':''}>↻</button></div>
      <div class="em-list">${listHtml}</div>
    </div>
  </div>`;

  let rightCol='<div class="em-col"><div class="or-card"><div class="mut">请在左侧选择或生成日本留存订单资料包。</div></div></div>';
  if(h){
    const pkg=h.package_json||{},lines=pkg.lines||[],res=h.gz_import_result_json||{},gv=OS.gzVerify;
    const confirmed=h.status==='confirmed_ready_import'||h.status==='imported_by_gz';
    const imported=h.status==='imported_by_gz';
    rightCol=`<div class="em-col">
      <div class="or-card">
        <div class="or-card-hd"><span>📦 ${esc(h.handoff_uid)} · ${esc(h.gz_quote_number||'')}</span>
          <span class="or-st ${ST_CLS[h.status]||'st-queued'}">${esc(ST_ZH[h.status]||h.status)}</span>
        </div>
        <div class="qt-warn" style="margin-bottom:8px">业务原则：未确认下单前产品规格、供应商成本与命名资料仅留存日本；确认后由广州这边一键导入命名中心，不自动绕过审批建立正式 BOM 或生产工单。</div>
        <div style="font-size:12px;line-height:1.6">
          <div>客户：<b>${esc(h.customer_name||h.customer_code||'—')}</b> · 金额：<b>${esc(pkg.currency||'USD')} ${(+pkg.grand_total||0).toFixed(2)}</b> · 产品数：<b>${lines.length}</b> 款</div>
          <div>PDF SHA：<b>${esc(String(pkg.pdf_sha256||'').slice(0,12)||'—')}</b> · Excel SHA：<b>${esc(String(pkg.excel_sha256||'').slice(0,12)||'—')}</b></div>
        </div>
        <table class="or-tbl" style="margin-top:8px">
          <tr><th>行</th><th>供应商型号</th><th>产品名称</th><th>采购单价</th><th>销售单价</th><th>数量</th></tr>
          ${lines.map(l=>`<tr><td>${esc(l.line_no)}</td><td>${esc(l.supplier_model||l.model_code||'—')}</td><td>${esc(l.product_name||'')}</td><td>${esc(l.price_currency||'CNY')} ${esc(l.purchase_price||'—')}</td><td>${esc(pkg.currency||'USD')} ${esc(l.net_unit_price||'—')}</td><td>${esc(l.qty||0)}</td></tr>`).join('')}
        </table>
      </div>

      <div class="or-card">
        <div class="or-card-hd"><span>1️⃣ 人工确认正式订单有效</span></div>
        <div class="qt-grid">
          <label>客户正式 PO 号<input class="qt-inp" data-odc="po_number" value="${esc(OS.confForm.po_number)}" placeholder="PO-2026-889"${imported?' disabled':''}></label>
          <label>确认凭证说明<input class="qt-inp" data-odc="confirmation_summary" value="${esc(OS.confForm.confirmation_summary)}" placeholder="客户邮件/PI 确认定金到位"${imported?' disabled':''}></label>
        </div>
        <div style="margin-top:8px;display:flex;gap:6px;flex-wrap:wrap">
          <button class="sm" data-od="confirm"${OS.loading||imported?' disabled':''}>✅ 确认正式订单有效</button>
          <span class="mut" style="font-size:11.5px;align-self:center">${confirmed?`已由 ${esc(h.confirmed_by||'admin')} 确认`:'未确认前禁止导入广州'}</span>
        </div>
      </div>

      <div class="or-card">
        <div class="or-card-hd"><span>2️⃣ 广州一键导入（编码检查 → 命名中心待建档队列）</span></div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px">
          <button class="pri sm" data-od="gzImport"${OS.loading||!confirmed?' disabled':''}>📥 ${imported?'幂等复核一键导入':'广州操作员一键导入'}</button>
          <button class="sm" data-od="gzVerify"${OS.loading?' disabled':''}>🔍 核验广州实库（产品/命名/派工）</button>
        </div>
        ${res&&res.ok?`<div class="qt-ok" style="font-size:11.5px">已导入广州：已有正式编码 ${((res.existing_models||[]).length)} 款 · 新建临时定制产品 ${((res.created_custom_products||[]).length)} 款 · 命名待审核 ${((res.created_naming_handoffs||[]).length)} 条 (pending) · 派工 ID <b>${esc(res.crm_task_id||'—')}</b> · 自动建BOM: 否</div>`:''}
        ${gv?`<div class="note" style="margin-top:6px;font-size:11px">广州实库核验：custom_products ${((gv.custom_products||[]).length)} 条 · naming_handoffs ${((gv.naming_handoffs||[]).length)} 条 (${esc((gv.naming_handoffs&&gv.naming_handoffs[0]&&gv.naming_handoffs[0].status)||'—')}) · crm_tasks ${gv.crm_task?esc(gv.crm_task.id):'无'}</div>`:''}
      </div>
    </div>`;
  }
  return `<div class="em-2col">${leftCol}${rightCol}</div>`;
}

function onInput(t){
  if(t.dataset&&t.dataset.odp)OS.prepForm[t.dataset.odp]=t.value;
  else if(t.dataset&&t.dataset.odc)OS.confForm[t.dataset.odc]=t.value;
}

async function onClick(cmd,render){
  if(cmd==='reload')return load(null,render,{force:true});
  if(cmd.startsWith('sel:')){OS.selId=+cmd.slice(4);OS.gzVerify=null;return load(null,render,{force:true,selectId:OS.selId});}
  OS.loading=true;render();
  try{
    if(cmd==='prepare'){
      if(!OS.prepForm.quote_id)throw new Error('请先选择已批准报价单');
      const r=await api('/wf-orders/prepare',{method:'POST',json:{quote_id:+OS.prepForm.quote_id,followup_id:OS.prepForm.followup_id?+OS.prepForm.followup_id:null,po_number:OS.prepForm.po_number,confirmation_summary:OS.prepForm.confirmation_summary}});
      toast('已生成日本留存订单资料包（未推送广州）');await load(null,render,{force:true,selectId:r.handoff&&r.handoff.id});
    }else if(OS.selId){
      const id=OS.selId;
      if(cmd==='confirm'){
        await api(`/wf-orders/${id}/confirm`,{method:'POST',json:OS.confForm});
        toast('已确认正式订单有效，可由广州操作一键导入');
      }else if(cmd==='gzImport'){
        const r=await api(`/wf-orders/${id}/gz-import`,{method:'POST',json:{gz_operator_confirmed:true}});
        toast(`广州一键导入完成：命名待审 ${((r.gz_result&&r.gz_result.created_naming_handoffs)||[]).length} 条`);
      }else if(cmd==='gzVerify'){
        OS.gzVerify=await api(`/wf-orders/${id}/gz-verify`);toast('已完成广州命名/产品实库核验');
      }
      await load(null,render,{force:true,selectId:id});
    }
  }catch(e){toast(e.message);}
  finally{OS.loading=false;render();}
}

W.__orchOrder={render,load,onInput,onChange:onInput,onClick};
})(window);
