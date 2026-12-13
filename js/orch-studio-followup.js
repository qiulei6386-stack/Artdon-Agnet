/* Soulighting AI Workflow Center · js/orch-studio-followup.js — 阶段7 客户回复解析与广州4表跟进回传 */
'use strict';
(function(W){
const {api}=W.__slApi||{};
const TYPE_ZH={
  general_inquiry:'普通咨询',spec_question:'参数问题',price_inquiry:'价格询问',price_negotiation:'议价',
  sample_request:'样品需求',lead_time_inquiry:'交期询问',product_change:'产品变更',qty_change:'数量变更',
  quote_accepted:'报价接受',order_confirmed:'订单确认',deferred:'暂不采购',rejected:'拒绝',
};
const STAGE_ZH={unsent:'未发送',sent:'已报价',talking:'跟进中',hold:'暂缓',won:'已成交',lost:'已流失'};
const FS={
  loaded:false,loading:false,followups:[],inbox:[],quotes:[],replyTypes:{},
  selId:null,detail:null,gzVerify:null,accountId:'legacy-1',inboxQ:'',
  form:{quote_id:'',from_email:'',reply_subject:'',reply_body:''},
  actForm:{override_discount_pct:'',new_qty:'',note:''},
};

async function load(st,render,opts){
  const o=opts||{};
  if(FS.loading&&!o.force)return;
  FS.loading=true;if(render)render();
  try{
    const [fuRes,inRes]=await Promise.all([
      api('/wf-followups'),
      api(`/wf-followups/inbox?account_id=${encodeURIComponent(FS.accountId)}&q=${encodeURIComponent(FS.inboxQ||'')}&limit=12`).catch(()=>({items:[]})),
    ]);
    FS.followups=fuRes.followups||[];
    FS.replyTypes=fuRes.reply_types||{};
    FS.quotes=fuRes.approved_quotes||[];
    FS.inbox=inRes.items||[];
    FS.loaded=true;
    if(!FS.form.quote_id&&FS.quotes[0])FS.form.quote_id=String(FS.quotes[0].id);
    const pick=o.selectId||(FS.selId&&FS.followups.some(x=>x.id===FS.selId)?FS.selId:(FS.followups[0]&&FS.followups[0].id));
    if(pick){
      FS.selId=pick;
      const d=await api(`/wf-followups/${pick}`);
      FS.detail=d.followup||null;
    }else{FS.selId=null;FS.detail=null;}
  }catch(e){toast(e.message);}
  finally{FS.loading=false;if(render)render();}
}

function render(st,renderFn){
  if(!FS.loaded&&!FS.loading)setTimeout(()=>load(st,renderFn),10);
  const f=FS.detail;
  const qOpts=FS.quotes.map(q=>`<option value="${q.id}"${String(q.id)===String(FS.form.quote_id)?' selected':''}>${esc(q.gz_quote_number||q.quote_number||q.quote_uid)} · ${esc(q.customer_name||q.customer_code||'客户')}</option>`).join('');

  const inboxHtml=FS.inbox.slice(0,8).map((m,i)=>`<div style="padding:7px 8px;border:1px solid var(--line);border-radius:8px;font-size:11.5px;margin-bottom:5px">
    <div style="display:flex;gap:6px;align-items:center"><b style="flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(m.subject||'(无主题)')}</b>
      ${m.already_analyzed?`<span class="or-st st-done">${esc(TYPE_ZH[m.reply_type]||m.reply_type)}</span>`:`<button class="sm" data-fu="analyzeInbox:${i}"${FS.loading?' disabled':''}>🤖 解析</button>`}
    </div>
    <div class="mut" style="font-size:11px">${esc(m.from_address)} · ${esc(String(m.internal_at||'').slice(0,16))}</div>
  </div>`).join('')||'<div class="mut" style="font-size:11.5px">暂无可读取的授权收件箱邮件</div>';

  const listHtml=FS.followups.map(x=>`<button class="em-item${x.id===FS.selId?' on':''}" data-fu="sel:${x.id}">
    <div class="or-it-top"><b>${esc(x.followup_uid)} · ${esc(TYPE_ZH[x.reply_type]||x.reply_type)}</b>
      <span class="or-st ${x.quote_stage==='won'?'st-done':x.quote_stage==='lost'?'st-failed':'st-waiting_approval'}">${esc(STAGE_ZH[x.quote_stage]||x.quote_stage)}</span></div>
    <div style="font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(x.summary||x.reply_subject||'')}</div>
    <div class="or-it-sub"><span>${esc(x.gz_quote_number||'未关联报价')}</span><span>${x.gz_sync_status==='acked'?'广州4表已回传':esc(x.gz_sync_status||'未同步')}</span></div>
  </button>`).join('')||'<div class="mut" style="padding:10px;font-size:12px">暂无客户回复分析记录</div>';

  const leftCol=`<div class="em-col">
    <div class="or-card">
      <div class="or-card-hd"><span>📥 广州授权收件箱</span><span class="sp"></span>
        <button class="sm" data-fu="reload"${FS.loading?' disabled':''}>↻ 拉取</button></div>
      <div style="max-height:175px;overflow:auto">${inboxHtml}</div>
    </div>
    <div class="or-card">
      <div class="or-card-hd"><span>💬 客户回复意图解析并同步广州</span></div>
      <div class="qt-grid" style="grid-template-columns:1fr">
        <label>关联报价单<select class="qt-inp" data-fuf="quote_id">${qOpts||'<option value="">自动按编号匹配</option>'}</select></label>
        <label>客户邮箱<input class="qt-inp" data-fuf="from_email" value="${esc(FS.form.from_email)}" placeholder="buyer@client.com"></label>
        <label>回复主题<input class="qt-inp" data-fuf="reply_subject" value="${esc(FS.form.reply_subject)}" placeholder="Re: Quotation AT-..."></label>
        <label>客户回复正文<textarea class="qt-inp" rows="3" data-fuf="reply_body" style="width:100%">${esc(FS.form.reply_body)}</textarea></label>
        <button class="pri sm" data-fu="analyzeManual"${FS.loading?' disabled':''}>🤖 AI 识别意图 + 回传广州</button>
      </div>
    </div>
    <div class="or-card" style="flex:1;min-height:0;display:flex;flex-direction:column">
      <div class="or-card-hd"><span>跟进记录 (${FS.followups.length})</span></div>
      <div class="em-list">${listHtml}</div>
    </div>
  </div>`;

  let rightCol='<div class="em-col"><div class="or-card"><div class="mut">请在左侧选择或解析一封客户回复。</div></div></div>';
  if(f){
    const ana=f.analysis_json||{},pe=f.pricing_eval_json||{},inj=ana.injection_warnings||[];
    const gv=FS.gzVerify;
    rightCol=`<div class="em-col">
      <div class="or-card">
        <div class="or-card-hd"><span>🧠 ${esc(f.followup_uid)} · ${esc(TYPE_ZH[f.reply_type]||f.reply_type)}</span>
          <span class="or-st st-done">置信度 ${Math.round((+f.confidence||0)*100)}%</span>
          <span class="or-st ${f.quote_stage==='won'?'st-done':f.quote_stage==='lost'?'st-failed':'st-waiting_approval'}">广州阶段：${esc(STAGE_ZH[f.quote_stage]||f.quote_stage)}</span>
        </div>
        ${inj.length?`<div class="qt-warn">${inj.map(w=>`<div>🛡 ${esc(w)}</div>`).join('')}</div>`:''}
        <div style="font-size:12px;line-height:1.55">
          <div><b>总结：</b>${esc(f.summary)}</div>
          <div><b>关联：</b>报价 <b>${esc(f.gz_quote_number||'—')}</b> · 客户 <b>${esc(f.customer_name||f.customer_code||'—')}</b> · 发件 <b>${esc(f.from_email||'—')}</b></div>
          <div><b>跟进计划：</b>${esc(f.followup_plan||'—')} · 下次跟进：<b>${esc(String(f.next_followup_at||'').slice(0,16)||'—')}</b></div>
        </div>
        <div class="or-pre" style="margin-top:8px;max-height:120px;overflow:auto;padding:8px;border-radius:8px;font-size:11.5px">${esc(f.reply_body||'')}</div>
      </div>

      <div class="or-card">
        <div class="or-card-hd"><span>⚖ 议价校验、换型与修订报价联动</span>
          <span class="or-st ${pe.within_authority?'st-done':pe.needs_human_approval?'st-failed':'st-queued'}">${pe.needs_human_approval?'需主管人工审批':pe.within_authority?'规则授权内':'一般跟进'}</span>
        </div>
        ${pe.evaluated?`<div style="font-size:11.5px;margin-bottom:8px">当前总价 <b>${esc(pe.currency)} ${pe.current_subtotal}</b> · 申请折扣 <b>${pe.requested_discount_pct}%</b> · 预计毛利率 <b>${pe.projected_margin_pct}%</b>（最低线 <b>${pe.min_margin_pct}%</b>，授权上限 <b>${pe.max_allowed_discount_pct}%</b>）</div>`:''}
        <div class="qt-grid">
          <label>审批批准折扣%（可选）<input class="qt-inp" data-fua="override_discount_pct" value="${esc(FS.actForm.override_discount_pct)}" placeholder="如 5"></label>
          <label>调整数量（可选）<input class="qt-inp" data-fua="new_qty" value="${esc(FS.actForm.new_qty)}" placeholder="如 800"></label>
          <label>处理备注<input class="qt-inp" data-fua="note" value="${esc(FS.actForm.note)}" placeholder="主管批注"></label>
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px">
          <button class="sm" data-fu="act:approve_followup"${FS.loading?' disabled':''}>✅ 主管审批通过</button>
          <button class="pri sm" data-fu="act:generate_revision_quote"${FS.loading||!f.quote_id?' disabled':''}>📝 生成修订报价 (v+1)</button>
          <button class="sm" data-fu="act:trigger_resourcing"${FS.loading?' disabled':''}>🎯 触发重选型任务</button>
        </div>
        ${f.child_quote_id?`<div class="qt-ok" style="margin-top:6px">已派生修订报价单 ID: <b>#${f.child_quote_id}</b>（可在「💰 报价与校验」查看）</div>`:''}
        ${f.child_task_id?`<div class="qt-ok" style="margin-top:6px">已触发重选型任务 ID: <b>#${f.child_task_id}</b>（可在「🧩 任务与节点流」查看）</div>`:''}
      </div>

      <div class="or-card">
        <div class="or-card-hd"><span>🌉 广州 CRM / 报价跟进 / 派工待办回传实态</span>
          <span class="or-st ${f.gz_sync_status==='acked'?'st-done':'st-failed'}">${esc(f.gz_sync_status)}</span>
        </div>
        <div style="font-size:11.5px;line-height:1.6">
          <div>CRM 跟进 ID：<b>${esc(f.gz_customer_followup_id||'—')}</b> · 报价跟进流水 ID：<b>${esc(f.gz_quote_followup_id||'—')}</b></div>
          <div>广州派工任务 ID：<b style="word-break:break-all">${esc(f.gz_crm_task_id||'—')}</b></div>
          ${f.gz_sync_error?`<div style="color:#fca5a5">回传异常：${esc(f.gz_sync_error)}</div>`:''}
        </div>
        <div style="display:flex;gap:6px;margin-top:8px">
          <button class="sm" data-fu="syncGz"${FS.loading?' disabled':''}>🔄 幂等重同步广州</button>
          <button class="sm" data-fu="verifyGz"${FS.loading||!f.gz_quote_id?' disabled':''}>🔍 核验广州 4 表实库</button>
        </div>
        ${gv?`<div class="note" style="margin-top:6px;font-size:11px">广州实库：quote_follow 阶段 <b>${esc((gv.quote_follow&&gv.quote_follow.stage)||'—')}</b> · quote_followups ${((gv.quote_followups||[]).length)}条 · customer_followups ${((gv.customer_followups||[]).length)}条 · crm_tasks ${((gv.crm_tasks||[]).length)}条</div>`:''}
      </div>
    </div>`;
  }
  return `<div class="em-2col">${leftCol}${rightCol}</div>`;
}

function onInput(t){
  if(t.dataset&&t.dataset.fuf)FS.form[t.dataset.fuf]=t.value;
  else if(t.dataset&&t.dataset.fua)FS.actForm[t.dataset.fua]=t.value;
}

async function onClick(cmd,render){
  if(cmd==='reload')return load(null,render,{force:true});
  if(cmd.startsWith('sel:')){FS.selId=+cmd.slice(4);FS.gzVerify=null;return load(null,render,{force:true,selectId:FS.selId});}
  FS.loading=true;render();
  try{
    if(cmd.startsWith('analyzeInbox:')){
      const m=FS.inbox[+cmd.slice(13)];if(!m)throw new Error('邮件不存在');
      const r=await api('/wf-followups/analyze',{method:'POST',json:{source_channel:'gz_inbox',source_message_ref:m.reference_hash,account_id:m.account_id,from_email:m.from_address,reply_subject:m.subject,reply_body:m.body_text,received_at:m.internal_at,auto_sync_gz:true}});
      toast('已解析邮件并回传广州跟进与派工');await load(null,render,{force:true,selectId:r.followup&&r.followup.id});
    }else if(cmd==='analyzeManual'){
      const r=await api('/wf-followups/analyze',{method:'POST',json:{quote_id:FS.form.quote_id?+FS.form.quote_id:null,source_channel:'manual_sim',from_email:FS.form.from_email,reply_subject:FS.form.reply_subject,reply_body:FS.form.reply_body,auto_sync_gz:true}});
      toast('客户回复已解析并同步广州');await load(null,render,{force:true,selectId:r.followup&&r.followup.id});
    }else if(cmd.startsWith('act:')&&FS.selId){
      const action=cmd.slice(4);
      const r=await api(`/wf-followups/${FS.selId}/action`,{method:'POST',json:{action,override_discount_pct:FS.actForm.override_discount_pct!==''?+FS.actForm.override_discount_pct:null,new_qty:FS.actForm.new_qty!==''?+FS.actForm.new_qty:null,note:FS.actForm.note,auto_start:true}});
      toast(r.child_quote?`已创建修订报价 v${r.child_quote.version}`:r.child_task?`已触发重选型任务 #${r.child_task.id}`:'操作已执行并同步广州');
      await load(null,render,{force:true,selectId:FS.selId});
    }else if(cmd==='syncGz'&&FS.selId){
      await api(`/wf-followups/${FS.selId}/sync-gz`,{method:'POST'});toast('已幂等重同步广州4表');
      await load(null,render,{force:true,selectId:FS.selId});
    }else if(cmd==='verifyGz'&&FS.detail&&FS.detail.gz_quote_id){
      FS.gzVerify=await api(`/wf-followups/quote/${encodeURIComponent(FS.detail.gz_quote_id)}/gz-verify`);toast('已完成广州4表实库核验');
    }
  }catch(e){toast(e.message);}
  finally{FS.loading=false;render();}
}

W.__orchFollowup={render,load,onInput,onChange:onInput,onClick};
})(window);
