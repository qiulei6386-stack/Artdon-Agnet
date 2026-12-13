/* Soulighting AI Workflow Center · js/orch-studio-email.js — 阶段6 报价邮件撰写、审核、发送队列与广州回传 */
'use strict';
(function(W){
const {api}=W.__slApi||{};
const ST_ZH={
  draft:'草稿',pending_review:'待审',approved:'已审核',queued:'队列待发',
  sending:'发送中',sent:'已发送',failed:'发送失败',unknown:'状态待核对',cancelled:'已取消',
};
const ST_CLS={
  draft:'st-queued',pending_review:'st-waiting_approval',approved:'st-done',queued:'st-waiting_approval',
  sending:'st-running',sent:'st-done',failed:'st-failed',unknown:'st-waiting_approval',cancelled:'st-cancelled',
};
const GZ_ZH={not_synced:'未回传',pending:'待回传',acked:'广州已入档',failed:'回传异常'};
const ES={
  loaded:false,loading:false,emails:[],accounts:[],quotes:[],
  selId:null,detail:null,previewHtml:false,
  draftForm:{quote_id:'',language:'en',account_id:'legacy-1',to_email:'',note:''},
  edit:{},
};

function syncEditFromDetail(d){
  if(!d){ES.edit={};return;}
  ES.edit={
    account_id:d.account_id||'legacy-1',language:d.language||'en',to_email:d.to_email||'',
    cc_emails:d.cc_emails||'',subject:d.subject||'',body_text:d.body_text||'',
    followup_suggestion:d.followup_suggestion||'',delivery_mode:d.delivery_mode||'immediate',
    scheduled_at:d.scheduled_at?String(d.scheduled_at).slice(0,16):'',customer_timezone:d.customer_timezone||'UTC',
  };
}

async function load(st,render,opts){
  const o=opts||{};
  if(ES.loading&&!o.force)return;
  ES.loading=true;if(render)render();
  try{
    const [accRes,listRes]=await Promise.all([api('/wf-emails/accounts'),api('/wf-emails')]);
    ES.accounts=accRes.accounts||[];
    ES.quotes=listRes.approved_quotes||accRes.approved_quotes||[];
    ES.emails=listRes.emails||[];
    ES.loaded=true;
    if(!ES.draftForm.quote_id&&ES.quotes[0])ES.draftForm.quote_id=String(ES.quotes[0].id);
    if(ES.accounts[0]&&!ES.accounts.some(a=>a.id===ES.draftForm.account_id))ES.draftForm.account_id=ES.accounts[0].id;
    const pick=o.selectId||(ES.selId&&ES.emails.some(x=>x.id===ES.selId)?ES.selId:(ES.emails[0]&&ES.emails[0].id));
    if(pick){
      ES.selId=pick;
      const d=await api(`/wf-emails/${pick}`);
      ES.detail=d.email||null;
      syncEditFromDetail(ES.detail);
    }else{ES.selId=null;ES.detail=null;syncEditFromDetail(null);}
  }catch(e){toast(e.message);}
  finally{ES.loading=false;if(render)render();}
}

async function openForQuote(quoteId,st,render){
  ES.draftForm.quote_id=String(quoteId||'');
  await load(st,render,{force:true});
}

function render(st,renderFn){
  if(!ES.loaded&&!ES.loading)setTimeout(()=>load(st,renderFn),10);
  const d=ES.detail,ed=ES.edit;
  const qOpts=ES.quotes.map(q=>`<option value="${q.id}"${String(q.id)===String(ES.draftForm.quote_id)?' selected':''}>${esc(q.gz_quote_number||q.quote_number||q.quote_uid)} · ${esc(q.customer_name||q.customer_code||'客户')} (${esc(q.currency)} ${(+q.grand_total||0).toFixed(0)})</option>`).join('');
  const aOpts=(ES.accounts.length?ES.accounts:[{id:'legacy-1',address:'tech@artdon.cn',name:'qiulei',canSend:true}]).map(a=>`<option value="${esc(a.id)}"${a.id===(d?ed.account_id:ES.draftForm.account_id)?' selected':''}>${esc(a.id)} · ${esc(a.address)} ${a.canSend?'':'(仅读)'}</option>`).join('');
  const langOpts=[['en','English'],['zh','简体中文'],['vi','Tiếng Việt'],['fr','Français'],['es','Español'],['ar','العربية'],['de','Deutsch']];

  const listHtml=ES.emails.map(x=>`<button class="em-item${x.id===ES.selId?' on':''}" data-em="sel:${x.id}">
    <div class="or-it-top"><b>${esc(x.gz_quote_number||x.email_uid)}</b>
      <span class="or-st ${ST_CLS[x.status]||'st-queued'}">${esc(ST_ZH[x.status]||x.status)}</span></div>
    <div style="font-size:12px;margin:2px 0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(x.subject||'(未命名)')}</div>
    <div class="or-it-sub"><span>${esc(x.to_email||'未填收件人')}</span><span>${esc(GZ_ZH[x.gz_sync_status]||x.gz_sync_status||'未回传')}</span></div>
  </button>`).join('')||'<div class="mut" style="padding:12px;font-size:12px">暂无报价邮件任务，可在上方基于已批准报价由 AI 起草。</div>';

  const leftCol=`<div class="em-col">
    <div class="or-card">
      <div class="or-card-hd"><span>✨ 基于已批准报价 AI 撰写邮件</span></div>
      <div class="qt-grid" style="grid-template-columns:1fr">
        <label>选择已批准报价单<select id="emDraftQuote" class="qt-inp">${qOpts||'<option value="">暂无已批准报价单</option>'}</select></label>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:6px">
          <label>邮件语种<select id="emDraftLang" class="qt-inp">${langOpts.map(([k,v])=>`<option value="${k}"${k===ES.draftForm.language?' selected':''}>${v}</option>`).join('')}</select></label>
          <label>广州授权发件箱<select id="emDraftAcc" class="qt-inp">${aOpts}</select></label>
        </div>
        <label>收件人邮箱（留空则取客户档案）<input id="emDraftTo" class="qt-inp" value="${esc(ES.draftForm.to_email)}" placeholder="例如 tech@artdon.cn"></label>
        <label>写信要求补充（可选）<input id="emDraftNote" class="qt-inp" value="${esc(ES.draftForm.note)}" placeholder="如：重点强调 3000K 与 25 天交期"></label>
        <button class="pri sm" data-em="draft"${ES.loading||!ES.quotes.length?' disabled':''}>✨ 调用 Email Agent 生成邮件</button>
      </div>
    </div>
    <div class="or-card" style="flex:1;min-height:0;display:flex;flex-direction:column">
      <div class="or-card-hd"><span>报价邮件队列 (${ES.emails.length})</span><span class="sp"></span>
        <button class="sm" data-em="reload"${ES.loading?' disabled':''}>↻</button></div>
      <div class="em-list">${listHtml}</div>
    </div>
  </div>`;

  let rightCol='<div class="em-col"><div class="or-card"><div class="mut">请在左侧选择或起草一封报价邮件。</div></div></div>';
  if(d){
    const locked=['sent','sending','unknown','cancelled'].includes(d.status);
    const approved=!!(d.approved_by&&String(d.approved_by).trim());
    const sf=d.safety_check_json||{};
    const atts=d.attachments_json||[];
    rightCol=`<div class="em-col">
      <div class="or-card">
        <div class="or-card-hd"><span>📧 ${esc(d.email_uid)} · ${esc(d.gz_quote_number||'')}</span>
          <span class="or-st ${ST_CLS[d.status]||'st-queued'}">${esc(ST_ZH[d.status]||d.status)}</span>
          <span class="or-st ${d.gz_sync_status==='acked'?'st-done':d.gz_sync_status==='failed'?'st-failed':'st-queued'}">${esc(GZ_ZH[d.gz_sync_status]||d.gz_sync_status||'未回传')}</span>
          <span class="sp"></span>
          <button class="sm" data-em="togglePreview">${ES.previewHtml?'切换文本编辑':'预览 HTML 排版'}</button>
        </div>
        <div class="qt-grid">
          <label>广州授权发件箱<select class="qt-inp" data-emf="account_id"${locked?' disabled':''}>${aOpts}</select></label>
          <label>语言<select class="qt-inp" data-emf="language"${locked?' disabled':''}>${langOpts.map(([k,v])=>`<option value="${k}"${k===ed.language?' selected':''}>${v}</option>`).join('')}</select></label>
          <label>收件人 (To)<input class="qt-inp" data-emf="to_email" value="${esc(ed.to_email)}"${locked?' disabled':''}></label>
          <label>抄送 (Cc)<input class="qt-inp" data-emf="cc_emails" value="${esc(ed.cc_emails)}"${locked?' disabled':''}></label>
        </div>
        <label style="display:flex;flex-direction:column;gap:3px;font-size:11px;color:var(--mut);margin-top:8px">邮件主题 (Subject)
          <input class="qt-inp" data-emf="subject" value="${esc(ed.subject)}"${locked?' disabled':''}>
        </label>
        ${ES.previewHtml?`<div class="em-preview" style="margin-top:8px">${d.body_html||'<div class="mut">暂无 HTML 正文</div>'}</div>`:`
          <label style="display:flex;flex-direction:column;gap:3px;font-size:11px;color:var(--mut);margin-top:8px">邮件正文 (客户可见文本)
            <textarea class="qt-inp" rows="9" data-emf="body_text" style="width:100%;font-family:inherit;line-height:1.5"${locked?' disabled':''}>${esc(ed.body_text)}</textarea>
          </label>`}
        <div style="margin-top:8px;display:flex;gap:6px;flex-wrap:wrap">
          ${atts.map(a=>`<span class="em-att">📎 ${esc(a.name)} · ${Math.max(1,Math.round((+a.size_bytes||0)/1024))}KB · SHA:${esc(String(a.sha256||'').slice(0,8))}</span>`).join('')||'<span class="mut" style="font-size:11.5px">无附件</span>'}
        </div>
      </div>

      <div class="or-card">
        <div class="or-card-hd"><span>🛡 安全防泄露校验 & 投递控制</span>
          <span class="or-st ${sf.passed?'st-done':'st-failed'}">${sf.passed?'✓ 安全校验通过':'✕ 已拦截'}</span>
        </div>
        ${(sf.blocking_issues||[]).length?`<div class="qt-err">${sf.blocking_issues.map(x=>`<div>✕ ${esc(x)}</div>`).join('')}</div>`:''}
        ${(sf.warnings||[]).length?`<div class="qt-warn">${sf.warnings.map(x=>`<div>⚠ ${esc(x)}</div>`).join('')}</div>`:''}
        <div class="qt-grid">
          <label>发送方式<select class="qt-inp" data-emf="delivery_mode"${locked?' disabled':''}>
            <option value="immediate"${ed.delivery_mode==='immediate'?' selected':''}>立即经广州授权邮箱发送</option>
            <option value="scheduled"${ed.delivery_mode==='scheduled'?' selected':''}>指定时间队列发送</option>
            <option value="local_work_hours"${ed.delivery_mode==='local_work_hours'?' selected':''}>按客户当地时间工作日发送 (${esc(ed.customer_timezone||'UTC')})</option>
          </select></label>
          <label>计划时间 (UTC ISO / 本地选择)<input class="qt-inp" data-emf="scheduled_at" value="${esc(ed.scheduled_at)}" placeholder="YYYY-MM-DDTHH:MM"${locked||ed.delivery_mode==='immediate'?' disabled':''}></label>
        </div>
        <label style="display:flex;flex-direction:column;gap:3px;font-size:11px;color:var(--mut);margin-top:6px">后续跟进建议（随邮件回传广州 CRM）
          <input class="qt-inp" data-emf="followup_suggestion" value="${esc(ed.followup_suggestion)}"${locked?' disabled':''}>
        </label>
        <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:10px">
          <button class="sm" data-em="save"${ES.loading||locked?' disabled':''}>💾 保存修改</button>
          <button class="sm" data-em="approve"${ES.loading||locked||!sf.passed?' disabled':''}>✅ 人工审核通过</button>
          <button class="pri sm" data-em="send"${ES.loading||locked||!approved||!sf.passed?' disabled':''}>🚀 确认发送 / 入队</button>
          <button class="sm" data-em="status"${ES.loading||!d.gz_intent_id?' disabled':''}>🔍 查广州实态</button>
          <button class="sm" data-em="syncGz"${ES.loading?' disabled':''}>🔄 回传/复核广州记录</button>
          <button class="warn sm" data-em="cancel"${ES.loading||locked?' disabled':''}>✕ 取消</button>
        </div>
      </div>

      <div class="or-card">
        <div class="or-card-hd"><span>🌉 广州发送凭证与 CRM / 报价回传回执</span></div>
        <div style="font-size:11.5px;line-height:1.6">
          <div>审核人：<b>${esc(d.approved_by||'未审核')}</b> · 广州发送邮箱：<b>${esc(d.sender_email||ed.account_id)}</b></div>
          <div>广州 Intent ID：<b style="word-break:break-all">${esc(d.gz_intent_id||'尚未提交发送')}</b></div>
          <div>Message-ID：<b style="word-break:break-all">${esc(d.provider_message_id||'—')}</b> · 发件箱副本：<b>${esc(d.sent_copy_state||'—')}</b></div>
          <div>广州跟进回传：CRM 跟进 ID <b>${esc(d.gz_customer_followup_id||'—')}</b> · 报价跟进 ID <b>${esc(d.gz_quote_followup_id||'—')}</b></div>
          ${d.last_error?`<div style="color:#fca5a5">发送说明：${esc(d.last_error)}</div>`:''}
          ${d.gz_sync_error?`<div style="color:#fca5a5">回传说明：${esc(d.gz_sync_error)}</div>`:''}
        </div>
      </div>
    </div>`;
  }
  return `<div class="em-2col">${leftCol}${rightCol}</div>`;
}

function onInput(t){
  if(t.id==='emDraftQuote')ES.draftForm.quote_id=t.value;
  else if(t.id==='emDraftLang')ES.draftForm.language=t.value;
  else if(t.id==='emDraftAcc')ES.draftForm.account_id=t.value;
  else if(t.id==='emDraftTo')ES.draftForm.to_email=t.value;
  else if(t.id==='emDraftNote')ES.draftForm.note=t.value;
  else if(t.dataset&&t.dataset.emf){ES.edit[t.dataset.emf]=t.value;}
}

async function onClick(cmd,render){
  if(cmd==='togglePreview'){ES.previewHtml=!ES.previewHtml;return render();}
  if(cmd==='reload')return load(null,render,{force:true});
  if(cmd.startsWith('sel:')){ES.selId=+cmd.slice(4);return load(null,render,{force:true,selectId:ES.selId});}
  ES.loading=true;render();
  try{
    if(cmd==='draft'){
      if(!ES.draftForm.quote_id)throw new Error('请先选择已批准的报价单');
      const r=await api('/wf-emails/draft',{method:'POST',json:{quote_id:+ES.draftForm.quote_id,language:ES.draftForm.language,account_id:ES.draftForm.account_id,to_email:ES.draftForm.to_email,custom_note:ES.draftForm.note}});
      toast('AI 报价邮件已生成（待人工审核）');await load(null,render,{force:true,selectId:r.email&&r.email.id});
    }else if(ES.selId){
      const id=ES.selId;
      if(cmd==='save'){
        const r=await api(`/wf-emails/${id}`,{method:'PATCH',json:ES.edit});
        ES.detail=r.email;syncEditFromDetail(ES.detail);toast('修改已保存（如之前已审核需重新审核）');
      }else if(cmd==='approve'){
        await api(`/wf-emails/${id}`,{method:'PATCH',json:ES.edit});
        const r=await api(`/wf-emails/${id}/approve`,{method:'POST',json:{delivery_mode:ES.edit.delivery_mode,scheduled_at:ES.edit.scheduled_at,customer_timezone:ES.edit.customer_timezone}});
        ES.detail=r.email;syncEditFromDetail(ES.detail);toast('邮件已审核通过，可执行发送');
      }else if(cmd==='send'){
        const r=await api(`/wf-emails/${id}/send`,{method:'POST',json:{}});
        ES.detail=r.email;syncEditFromDetail(ES.detail);
        toast(r.queued?'已进入定时/工作时间发送队列':r.ok?'已通过广州授权邮箱发送并回传记录':'发送未确认，请先查实状态');
      }else if(cmd==='status'){
        const r=await api(`/wf-emails/${id}/status`);
        ES.detail=r.email;syncEditFromDetail(ES.detail);toast('已从广州核对最新发送状态');
      }else if(cmd==='syncGz'){
        const r=await api(`/wf-emails/${id}/sync-gz`,{method:'POST'});
        ES.detail=r.email;syncEditFromDetail(ES.detail);toast(r.ok?'邮件记录已回传广州 CRM/报价':'回传失败：'+(r.error||''));
      }else if(cmd==='cancel'){
        const r=await api(`/wf-emails/${id}/cancel`,{method:'POST'});
        ES.detail=r.email;syncEditFromDetail(ES.detail);toast('邮件任务已取消');
      }
      await load(null,render,{force:true,selectId:id});
    }
  }catch(e){toast(e.message);}
  finally{ES.loading=false;render();}
}

W.__orchEmail={render,load,openForQuote,onInput,onChange:onInput,onClick};
})(window);
