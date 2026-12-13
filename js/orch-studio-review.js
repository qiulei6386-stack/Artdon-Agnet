/* Soulighting AI Workflow Center · js/orch-studio-review.js — 三栏报价审核左右栏（询盘/版本与校验/审批/广州回传） */
'use strict';
(function(W){
const ACT_ZH={
  edited:'编辑报价',submitted:'提交审核',rejected:'退回修改',approved:'审核锁定',
  sync_acked:'广州已确认(ACK)',sync_failed:'回传失败',new_version:'创建修订版',revised_child:'派生子版本',
};
const SYNC_ZH={not_synced:'未回传',pending:'待回传',acked:'广州已确认(ACK)',failed:'回传失败'};
const SYNC_CLS={not_synced:'st-queued',pending:'st-waiting_approval',acked:'st-done',failed:'st-failed'};

function renderLeftColumn(meta,q,quotes){
  const tk=(meta&&meta.task)||{},req=(meta&&meta.requirements)||{},items=(req.items&&req.items[0])||{},crm=(meta&&meta.crm_candidates)||[],c0=crm[0];
  const verList=(quotes||[]).map(v=>`<button class="or-it${q&&v.id===q.id?' on':''}" data-qt="selVer:${v.id}">
    <div class="or-it-top"><b>${esc(v.quote_number||v.quote_uid)} (v${v.version})</b>
      <span class="or-st ${v.status==='approved'?'st-done':v.status==='rejected'?'st-failed':'st-waiting_approval'}">${esc(v.status)}</span></div>
    <div class="or-it-sub"><span>${esc(v.currency)} ${(+v.grand_total||0).toFixed(2)}</span>
      <span>${esc(SYNC_ZH[v.gz_sync_status]||v.gz_sync_status||'未回传')}</span></div>
  </button>`).join('');

  return `<div class="qt-col">
    <div class="or-card"><div class="or-card-hd"><span>客户原始询盘与需求</span></div>
      ${c0?`<div style="margin-bottom:6px"><span class="or-pill">${esc(c0.code)} · ${esc(c0.name)} (${esc(c0.level||c0.grade||'—')})</span></div>`:''}
      <div class="mut" style="font-size:11.5px;line-height:1.5;margin-bottom:6px">${esc(tk.input_text||'暂无原始询盘文本')}</div>
      <div style="display:flex;gap:4px;flex-wrap:wrap;font-size:11px">
        ${items.category?`<span class="or-pill">${esc(items.category)}</span>`:''}
        ${items.cutout_mm!=null?`<span class="or-pill">开孔 ${esc(items.cutout_mm)}mm</span>`:''}
        ${items.power_w!=null?`<span class="or-pill">${esc(items.power_w)}W</span>`:''}
        ${items.cct?`<span class="or-pill">${esc(items.cct)}</span>`:''}
        ${items.beam_angle?`<span class="or-pill">${esc(items.beam_angle)}</span>`:''}
        ${items.qty!=null?`<span class="or-pill">数量 ${esc(items.qty)}</span>`:''}
      </div>
    </div>
    <div class="or-card"><div class="or-card-hd"><span>报价版本历史 (${(quotes||[]).length})</span></div>
      <div style="display:flex;flex-direction:column;gap:6px">${verList||'<div class="mut">暂无版本</div>'}</div>
    </div>
  </div>`;
}

function renderRightColumn(q,val,auditLogs,gzCheck,loading,showChecks,revNote,rejReason){
  const blk=(val&&val.blocking_issues)||[],wrn=(val&&val.warnings)||[],chks=(val&&val.checks)||[];
  const approved=q.status==='approved';
  const syncSt=q.gz_sync_status||'not_synced';

  const valCard=`<div class="or-card">
    <div class="or-card-hd"><span>12 项校验结果</span>
      <span class="or-st ${val.passed?'st-done':'st-failed'}">${val.passed?'✓ 校验通过':'✕ 阻断中'}</span>
      <span class="sp"></span><button class="sm" data-qt="toggleChecks">${showChecks?'收起':'明细'}</button>
    </div>
    ${blk.length?`<div class="qt-err">${blk.map(x=>`<div>✕ ${esc(x)}</div>`).join('')}</div>`:''}
    ${wrn.length?`<div class="qt-warn">${wrn.map(x=>`<div>⚠ ${esc(x)}</div>`).join('')}</div>`:''}
    ${!blk.length&&!wrn.length?'<div class="qt-ok">✓ 全部规则与防泄露检查通过</div>':''}
    ${val.ai_review&&val.ai_review.summary?`<div class="mut" style="font-size:11px;margin-top:5px">${esc(val.ai_review.summary)}</div>`:''}
    ${showChecks?`<table class="or-tbl" style="margin-top:6px"><tr><th>项</th><th>态</th><th>说明</th></tr>
      ${chks.map(c=>`<tr><td>${esc(c.label)}</td><td><span class="or-st ${c.status==='pass'?'st-done':c.status==='fail'?'st-failed':'st-waiting_approval'}">${esc(c.status)}</span></td><td>${esc(c.message)}</td></tr>`).join('')}
    </table>`:''}
  </div>`;

  const reviewCard=`<div class="or-card">
    <div class="or-card-hd"><span>审核操作</span>
      <span class="or-st ${approved?'st-done':q.status==='rejected'?'st-failed':'st-waiting_approval'}">${approved?'不可变已批准快照':esc(q.status)}</span>
    </div>
    ${approved?`<div class="qt-ok" style="margin-bottom:8px">已由 <b>${esc(q.approved_by||'admin')}</b> 批准并锁定，如需修改请新建修订版。</div>
      <button class="pri sm" style="width:100%;margin-bottom:6px" data-or="goto-email:${q.id}">📧 去撰写并发送报价邮件</button>
      <input id="qtRevNote" class="qt-inp" style="width:100%;margin-bottom:6px" value="${esc(revNote||'')}" placeholder="修订原因（如：客户要求调整数量）">
      <button class="pri sm" style="width:100%" data-qt="newVer"${loading?' disabled':''}>📑 基于 v${q.version} 新建修订版 (v${q.version+1})</button>`:`
      <input id="qtRevNote" class="qt-inp" style="width:100%;margin-bottom:6px" value="${esc(revNote||'')}" placeholder="审核备注（可选）">
      <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:6px">
        <button class="sm" data-qt="submit"${loading||!val.passed?' disabled':''}>📤 提交审核</button>
        <button class="pri sm" data-qt="approve"${loading||!val.passed?' disabled':''}>✓ 审核通过并回传广州</button>
      </div>
      <div style="display:flex;gap:6px">
        <input id="qtRejReason" class="qt-inp" style="flex:1" value="${esc(rejReason||'')}" placeholder="退回原因">
        <button class="warn sm" data-qt="reject"${loading?' disabled':''}>↩ 退回</button>
      </div>`}
  </div>`;

  const gzInfo=gzCheck?`<div class="note" style="margin-top:6px;font-size:11.5px">${gzCheck.exists?`广州实库核验：<b>${esc(gzCheck.gz_quote_number)}</b> · 状态 ${esc(gzCheck.gz_status)} · 总额 ${esc(gzCheck.currency)} ${gzCheck.total} (${gzCheck.line_count}行)`:`广州未查到记录：${esc(gzCheck.detail||'')}`}</div>`:'';
  const syncCard=`<div class="or-card">
    <div class="or-card-hd"><span>广州业务回传（Outbox + ACK）</span>
      <span class="or-st ${SYNC_CLS[syncSt]||'st-queued'}">${esc(SYNC_ZH[syncSt]||syncSt)}</span>
    </div>
    <div style="font-size:11.5px;line-height:1.55">
      <div>日本审批状态：<b>${esc(q.status)}</b></div>
      <div>广州确认编号：<b>${esc(q.gz_quote_number||'待回传')}</b></div>
      ${q.gz_quote_id?`<div class="mut" style="word-break:break-all">广州 ID：${esc(q.gz_quote_id)}</div>`:''}
      ${q.gz_sync_error?`<div style="color:#fca5a5">异常：${esc(q.gz_sync_error)}</div>`:''}
    </div>
    <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px">
      <button class="sm" data-qt="syncGz"${loading||!approved?' disabled':''}>↻ ${syncSt==='acked'?'幂等复核回传':'立即回传广州'}</button>
      <button class="sm" data-qt="checkGz"${loading?' disabled':''}>🔍 核验广州实库</button>
    </div>${gzInfo}
  </div>`;

  const logsHtml=(auditLogs||[]).slice(0,12).map(l=>`<div style="padding:4px 0;border-bottom:1px solid var(--line);font-size:11px">
    <b>${esc(ACT_ZH[l.action]||l.action)}</b> · <span class="mut">${esc(l.actor)} · ${esc(String(l.created_at||'').replace('T',' ').slice(0,19))}</span>
    ${l.note?`<div class="mut">${esc(l.note)}</div>`:''}
  </div>`).join('')||'<div class="mut" style="font-size:11px">暂无审核日志</div>';

  return `<div class="qt-col">${valCard}${reviewCard}${syncCard}
    <div class="or-card"><div class="or-card-hd"><span>审核与修改留痕</span></div>
      <div style="max-height:190px;overflow:auto">${logsHtml}</div>
    </div></div>`;
}

W.__orchReview={renderLeftColumn,renderRightColumn};
})(window);
