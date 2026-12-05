/* Soulighting AI Workflow Center · js/modals.js — HTML 片段与全部弹窗内容（WORK） */
'use strict';
/* ================= 片段 HTML ================= */
const tag=(k,t)=>`<span class="tag tg-${k}">${t}</span>`;
function rulesHTML(p){return '<span class="sec">规则检查</span><table class="t">'+cfgCheck(p).map(r=>`<tr><td class="${r.ok?'ok':'bad'}">${r.ok?'✓':'✗'}</td><td>${esc(r.t)}</td></tr>`).join('')+'</table>';}
function costHTML(D,st){const it=costItems(D);if(!it.length)return '';
  return '<span class="sec">物料成本（USD / 套 · 示例）</span><table class="t"><tr><th>物料编码</th><th>名称</th><th>状态</th><th style="text-align:right">成本</th></tr>'+it.map(i=>{
    const s=st==='running'?tag('u','查询中'):i.cost==null?tag('x','成本缺失'):i.src==='人工补录'?tag('m','人工补录'):tag('f','已查到');
    return `<tr><td class="c">${i.code}</td><td>${esc(i.name)}</td><td>${s}</td><td class="n">${st==='running'||i.cost==null?'—':i.cost.toFixed(2)}</td></tr>`;}).join('')+'</table><div class="note">数据来源：易飞 ERP 物料成本（模拟）、工时标准（示例）。缺失的成本不按 0 计算。</div>';}
function touchHTML(D){const tz=D.c.tz;return `<span class="sec">触达计划（按客户当地工作时间 · ${utc(tz)}）</span><table class="t"><tr><th>#</th><th>内容</th><th>客户当地</th><th>北京时间</th><th>状态</th></tr>`+D.touches.map(t=>`<tr><td>${t.k}</td><td>${t.name}</td><td>${fmtAt(t.at,tz)}</td><td>${fmtAt(t.at,8)}</td><td>${tag(t.st==='已发送'?'f':t.st==='已排程'?'m':t.st==='待审批'?'i':'u',esc(t.st))}</td></tr>`).join('')+'</table>';}
function matchHTML(D){const p=D.p,e=D.ext,df=[];
  if(!e.beam)df.push('光束角客户未指定，按标准 24° 起草，需与客户确认');
  if(!e.target)df.push('客户未给目标价，按标准利润率起草');
  if(p.acc!=='无')df.push(`配件「${p.acc}」需单独确认成本与交期`);
  return `<span class="sec">推荐理由</span><div class="note" style="margin-top:0">${esc(model(p))} 系列功率档、安装方式（${esc(PRODUCTS[p.product].install)}）与客户需求一致；${esc(p.chip)} / ${esc(p.driver)} 为可选标准配置。</div><span class="sec">仍需确认的差异</span><div class="note" style="margin-top:0">${df.length?df.map(esc).join('；'):'无'}</div>`;}
function reqRows(D){const p=D.p,e=D.ext,r=[['产品类型',p.product],['使用场景',e.scene],['安装方式',e.install],['功率',p.power+'W'],['色温',e.cct],['光束角',e.beam],['芯片',p.chip],['电源',p.driver],['配件',p.acc==='无'?'未要求':p.acc],['数量',p.qty+' 套'],['币种',p.currency],['目标价',e.target],['项目国家 / 交付',e.dest]];
  return '<table class="t">'+r.map(([k,v])=>`<tr><td class="mut" style="width:96px">${k}</td><td>${v?esc(v):'<span class="bad">未提供</span>'}</td><td style="text-align:right">${v?tag('f','客户已提供'):tag('x','待追问')}</td></tr>`).join('')+'</table>';}
function sheetHTML(D,stText){const q=calc(D),p=D.p;if(!q)return '<div class="note">报价尚未生成。</div>';
  return `<div class="sheet"><div class="wm">演示数据</div><h4>报价单 QUOTATION</h4><div>编号 ${D.qid||'（草稿）'} · 版本 v${D.ver} · 状态：${esc(stText)}</div>
  <table><tr><th>客户</th><td>${esc(p.customer)}</td><th>币种</th><td>${q.cur}</td></tr><tr><th>产品</th><td>${esc(model(p))} ${esc(p.product)}</td><th>数量</th><td>${q.qty.toLocaleString()} 套</td></tr><tr><th>配置</th><td colspan="3">${esc(cfgS(p))}</td></tr></table>
  <table><tr><th>成本依据（USD / 套）</th><th class="r">金额</th><th>来源</th></tr>${q.it.map(i=>`<tr><td>${esc(i.name)} <span style="color:#7a8196">${i.code}</span></td><td class="r">${i.cost.toFixed(2)}</td><td>${esc(i.src)}</td></tr>`).join('')}
  <tr><td>数量阶梯系数</td><td class="r">× ${q.tier.toFixed(2)}</td><td>阶梯规则（示例）</td></tr><tr><th>单套成本</th><th class="r">${q.cost.toFixed(2)}</th><th></th></tr></table>
  <table><tr><th>售价依据</th><td>成本 ÷（1 − 目标利润率 ${Math.round(q.margin*100)}%）${q.cur!=='USD'?` × 示例汇率 ${FX[q.cur]}`:''}</td></tr><tr><th>单价</th><td><b>${money(q.unit,q.cur)}</b> / 套</td></tr><tr><th>合计</th><td><b>${money(q.total,q.cur)}</b></td></tr><tr><th>交期</th><td>${q.lead} 天（示例规则）</td></tr></table>
  <div style="color:#b0364a">演示数据：价格、成本、交期均为示例，未发送给任何真实客户。</div></div>`;}

/* ================= 处理窗口（弹窗） ================= */
function showModal(key,title,body,foot,wide){S.modal=key;const m=$('#modal');m.classList.toggle('in',m.hidden); /* 只有从关闭到打开才播放入场动画，弹窗内刷新不重播 */
  m.innerHTML=`<div class="box card${wide?' wide':''}"><header><b>${title}</b>${key==='cfg'?'<span class="tag tg-m">真实设置</span>':'<span class="demo">演示数据</span>'}<span class="sp"></span><button class="ghost" data-act="modalClose" aria-label="关闭">✕</button></header><div class="mb">${body}</div><footer>${foot||''}<button data-act="modalClose">关闭</button></footer></div>`;m.hidden=false;}
const btn=(t,a,v,p)=>`<button${p?' class="pri"':''} data-act="${a}"${v!=null?` data-v="${v}"`:''}>${t}</button>`;
const WORK={
 crm(){const c=cx('crm'),D=c.D,cu=D.c,ed=c.n.status==='review';
  const rows=PF.map(([k,l])=>{const x=D.prof[k];return `<tr><td class="mut" style="width:92px">${l}</td><td><input id="pf-${k}" value="${esc(trv(x.v))}" placeholder="未知 · 待核实"${ed?'':' disabled'}></td><td style="width:74px;text-align:right">${tag(CERT[x.c][0],CERT[x.c][1])}</td></tr>`;}).join('');
  showModal('crm',`客户档案 · ${esc(cu.name)}`,`<div class="cols"><div><h5>AI 补全的档案（可修改）</h5><table class="t">${rows}</table></div>
   <div><h5>信息可信度</h5><div class="note">${tag('f','已查到')} 有明确来源；${tag('i','推测')} 由 AI 根据上下文推断，需核实；${tag('u','未知')} 未找到，不填猜测值。</div>
   <h5>已知来源</h5><div class="note">线索来源：${esc(cu.src)}；公司官网、公开网页、来往消息（均为示例）。</div>
   <h5>待核实内容</h5><div class="note">${esc(cu.unk.join('、'))}</div>
   <h5>去重与渠道身份</h5><div class="note">${esc(cu.dup||'按域名、邮箱、电话比对：未发现重复记录。')}</div><table class="t">${cu.ids.map(i=>`<tr><td class="mut" style="width:92px">${i[0]}</td><td>${esc(i[1])}</td></tr>`).join('')}</table>
   ${D.aiNote?`<h5>模型分析摘要（真实调用 · 需核实）</h5><pre class="js" data-notr>${esc(D.aiNote)}</pre>`:''}
   <div class="warnbox">${D.inCRM?'该客户已在 CRM 潜在客户名单中（模拟）。':'尚未写入 CRM：只有点击「确认入库」后才会进入潜在客户名单。'}</div></div></div>`,
   ed?btn('确认入库','crmOk',null,1)+btn('退回重新补全','crmBack')+btn('标记不跟进','crmDrop'):'',true);},
 out(){const c=cx('out'),D=c.D,cu=D.c,ed=c.n.status==='review',pl=D.plan,dis=ed?'':' disabled';
  const sel=(k,opts)=>`<select data-plan="${k}"${dis}>${opts.map(o=>`<option${String(pl[k])===String(o)?' selected':''}>${o}</option>`).join('')}</select>`;
  showModal('out',`开发信与营销计划 · ${esc(cu.name)}`,`<div class="cols"><div><h5>个性化开发信（${D.letterAI?'真实模型起草':'演示草稿'}，可修改）</h5><textarea id="letter" rows="14"${dis}>${esc(D.letter)}</textarea>
   <h5>推荐产品摘要</h5><div class="note">${esc(model(D.p))} ${esc(D.p.product)}：${esc(D.p.chip)} 芯片 + ${esc(D.p.driver)} 电源，${esc(PRODUCTS[D.p.product].install)}（示例）。</div>
   <h5>建议附带的资料</h5><div class="note">${esc(model(D.p))} Data Sheet、产品目录节选、认证清单（示例文件名，未真实发送）。</div></div>
   <div><h5>营销计划（可配置）</h5><div class="grid2"><label class="fl">目标客户 / 国家<input value="${esc(cu.name)} · ${esc(cu.country)}" disabled></label><label class="fl">沟通语言${sel('lang',['英语','越南语','德语','中文'])}</label>
   <label class="fl">发送时间（客户当地）${sel('time',['09:30','10:30','14:30'])}</label><label class="fl">跟进间隔（工作日，天）${sel('gap',[2,3,5,7])}</label><label class="fl">最多触达次数${sel('max',[1,2,3,4])}</label><label class="fl">客户时区<input value="${utc(cu.tz)} · 工作日 09:00–18:00" disabled></label></div>
   <h5>停止条件</h5><div class="note">客户回复、客户拒收、已成交、转人工处理 —— 任一发生，未发送的触达会被取消或挂起。</div>
   ${touchHTML(D)}<div class="note">排程按客户所在时区计算，不使用服务器时区。演示中等待时间已压缩。真实运行时的发送对象、频率与授权规则需另行确定。</div></div></div>`,
   ed?btn('批准并排程','outOk',null,1)+btn('退回重写','outBack'):'',true);},
 rep(){const c=cx('rep'),D=c.D,cu=D.c,ed=c.n.status==='review',th=D.thread.filter(m=>m.ch===S.tab);
  const tabs=Object.keys(CH).map(k=>`<button class="${S.tab===k?'on':''}" data-act="tab" data-v="${k}">${CH[k]}（${D.thread.filter(m=>m.ch===k).length}）</button>`).join('');
  showModal('rep',`客户对话与需求 · ${esc(cu.name)}`,`<div class="cols"><div><h5>客户原始内容（同一客户档案下的全部渠道）</h5><div class="tabs">${tabs}</div>
   ${S.tab==='wa'?'<div class="warnbox">模拟界面：尚未接入真实 WhatsApp。真实接入前需确认账号类型，见「WhatsApp 接入说明」。</div>':''}
   ${th.length?th.map(m=>`<div class="msg ${m.dir==='out'?'out':''}"><small>${m.dir==='out'?'我方（模拟发送）':esc(cu.contact)} · ${CH[m.ch]}</small>${esc(m.text)}${m.att?`\n<span class="mut">附件：${esc(m.att)}</span>`:''}</div>`).join(''):'<div class="note">该渠道暂无消息。</div>'}</div>
   <div><h5>提取的需求（AI 提取；未提供的不猜测）</h5>${D.thread.some(m=>m.dir==='in'&&m.text===cu.msg.text)?reqRows(D):'<div class="note">客户尚未回复需求。</div>'}
   ${D.aiX?`<h5>模型提取结果（真实调用 · 仅供对照，流程仍按上表与规则执行）</h5><pre class="js" data-notr>${esc(JSON.stringify({extracted:D.aiX.extracted,missing:D.aiX.missing},null,1))}</pre>`:''}
   <h5>${D.miss.length?'AI 建议的追问':'AI 建议的回复'}（可修改）</h5><textarea id="reply" rows="9"${ed?'':' disabled'}>${esc(D.reply||'')}</textarea>
   <div class="warnbox">${ed?`状态：待审批。批准前不会发送；批准后经「${CH[cu.msg.ch]}」模拟发送。`:c.n.status==='wait'?'追问已模拟发送，等待客户补充。':'当前没有待审批的回复。'}</div></div></div>`,
   ed?btn('批准并模拟发送','repOk',null,1)+btn('退回重写','repBack'):c.n.status==='wait'?btn('模拟客户补充信息','custSupp',null,1):'',true);},
 quote(){const sc=cur(),f=F(),D=f.data,q=f.nodes.quo.status,a=f.nodes.appr.status,cf=f.nodes.conf.status,o=f.nodes.ord.status;
  const st=o==='done'?`已生成模拟订单 ${D.oid}`:cf==='done'?'客户已确认':cf==='wait'?'已审批并发出 · 等待客户确认（尚未成交）':a==='review'?'待审批':a==='done'?'已审批':q==='review'?(D.returned?'被退回 · 待修改':'草稿 · 待提交审批'):q==='done'?'已提交审批':'生成中';
  let x='',ft='';
  if(q==='review'){x=`<h5>修改草稿</h5><div class="grid4"><label class="fl">目标利润率（%）<input id="mg" type="number" min="5" max="60" value="${Math.round(D.margin*100)}"></label></div>${D.returned?`<div class="warnbox">退回原因：${esc(D.rej||'未填写')}</div>`:''}<div class="note">数量与配置在${sc.id==='quote'?'下方指令卡':'「修改配置」'}中调整；调整后会重新校验配置并重新查询成本。</div>`;
    ft=btn('应用利润率','quoMargin')+(sc.id==='lead'?btn('修改配置','work','params'):'')+btn(D.returned?'重新提交审批':'提交审批','quoSubmit',null,1);}
  else if(a==='review'){x='<h5>审批意见</h5><input id="rj" placeholder="退回时填写原因，例如：利润率偏低，请调整">';ft=btn('通过审批','apprOk',null,1)+btn('退回修改','apprBack');}
  else if(cf==='wait'){x='<div class="warnbox">报价已审批并模拟发送，尚未成交。客户确认后才会创建模拟订单。</div>';ft=btn('模拟客户确认','custOk',null,1);}
  showModal('quote',`报价单 · ${esc(D.p.customer)}`,sheetHTML(D,st)+x,ft);},
 cost(){const c=cx('cost'),D=c.D,m=costItems(D).filter(i=>i.cost==null);
  showModal('cost','补录缺失成本',costHTML(D,c.n.status)+(m.length?`<h5>补录</h5>${m.map(i=>`<label class="fl" style="max-width:260px">${i.code} ${esc(i.name)}（USD / 套）<input class="mc" data-code="${i.code}" type="number" min="0.01" step="0.01" placeholder="请填写核实后的成本"></label>`).join('')}<div class="warnbox">成本缺失时流程停在这里：不会把缺失成本当作 0，也不会生成报价草稿。</div>`:''),
   m.length?btn('补录并继续','costFill',null,1)+btn('转人工处理','take'):'');},
 params(){const f=F(),p=f.data.p,o=(k,list)=>`<select id="m-${k}">${list.map(x=>`<option${p[k]===x?' selected':''}>${x}</option>`).join('')}</select>`;
  showModal('params',`修改配置 · ${esc(p.customer)}`,`<div class="grid4"><label class="fl">产品${o('product',Object.keys(PRODUCTS))}</label><label class="fl">功率（W）<input id="m-power" type="number" min="1" value="${p.power}"></label><label class="fl">芯片${o('chip',Object.keys(CHIPS))}</label><label class="fl">电源${o('driver',Object.keys(DRIVERS))}</label>
   <label class="fl">配件${o('acc',Object.keys(ACCS))}</label><label class="fl">数量（套）<input id="m-qty" type="number" min="1" value="${p.qty}"></label><label class="fl">币种${o('currency',Object.keys(FX))}</label></div><div class="note">保存后会重新执行配置校验与成本查询，并生成新版本的报价草稿。</div>`,btn('保存并重新校验','paramsSave',null,1));},
 cfg(){const tab=CFG.tab,mb=$('#modal .mb'),sy=S.modal==='cfg'&&mb?mb.scrollTop:0;
  const tabs=[['prov','模型接入'],['task','任务分配'],['sys','业务系统接口'],['use','调用记录']].map(([k,l])=>`<button class="${tab===k?'on':''}" data-act="cfgTab" data-v="${k}">${l}</button>`).join('');
  let h='';
  if(tab==='prov')h=`<div class="warnbox">这里是真实设置：填入密钥后，「任务分配」里设为「真实调用」的步骤会从本浏览器直接请求模型接口，并产生费用。密钥只保存在本浏览器，不会上传到本站服务器；客户与业务数据仍是示例。正式上线时应改由服务器（n8n 凭据）代为调用，密钥不放在浏览器。</div>`+
    Object.keys(PROV).map(k=>{const P=PROV[k],p=CFG.prov[k],st=p.st||'',ls=p.list.length?p.list:P.models;
     return `<div class="pv"><div class="hd"><b>${P.name}</b>${p.key?tag('f','已填密钥'):tag('u','未配置')}${st?tag(st.startsWith('ok:')?'f':st.startsWith('err:')?'x':'i',esc(st.replace(/^(ok|err):/,''))):''}</div>
      <div class="note" style="margin:0">${P.good}</div>
      <div class="grid3"><label class="fl">API Key<input type="password" autocomplete="off" data-cfg="prov.${k}.key" value="${esc(p.key)}" placeholder="粘贴密钥"></label>
       <label class="fl">Base URL<input data-cfg="prov.${k}.base" value="${esc(p.base)}" placeholder="${k==='compat'?'https://example.com/v1':esc(P.base)}"></label>
       <label class="fl">默认模型<input data-cfg="prov.${k}.model" value="${esc(p.model)}" list="ml-${k}" placeholder="模型名"><datalist id="ml-${k}">${ls.map(m=>`<option value="${esc(m)}">`).join('')}</datalist></label>
       <button data-act="provTest" data-v="${k}">测试并拉取模型</button></div>
      <div class="note" style="margin-bottom:0">官方模型列表：${P.doc}${p.list.length?` · 已拉取 ${p.list.length} 个模型，可在「默认模型」里选择`:' · 默认模型名是建议值，请以拉取到的列表为准'}</div></div>`;}).join('')+
    `<label style="display:flex;gap:7px;align-items:center;margin-top:6px"><input type="checkbox" style="width:auto" data-cfg="remember"${CFG.remember?' checked':''}>在本浏览器记住密钥（不勾选则关闭页面后清除）</label>`;
  else if(tab==='task')h=`<div class="note">每个 AI 步骤可以单独指定用哪家模型。「演示输出」不调用任何接口；「真实调用」需要先在「模型接入」填好对应密钥。</div><table class="t"><tr><th>任务</th><th style="width:110px">方式</th><th style="width:180px">提供方</th><th style="width:190px">模型（留空用默认）</th></tr>`+
    AITASK.map(t=>{if(t.lock)return `<tr><td><b>${t.name}</b><div class="note" style="margin:0">${t.why}</div></td><td colspan="3">${tag('u','不使用模型')} 规则引擎 + 业务系统数据</td></tr>`;
     const c=CFG.tasks[t.k],nk=c.mode==='real'&&!CFG.prov[c.prov].key,ls=CFG.prov[c.prov].list.length?CFG.prov[c.prov].list:PROV[c.prov].models;
     return `<tr><td><b>${t.name}</b> ${nk?tag('x','未配置密钥，暂用演示输出'):''}<div class="note" style="margin:0">建议：${PROV[t.rec].name}。${t.why}</div></td>
      <td><select data-cfg="tasks.${t.k}.mode"><option value="demo"${c.mode==='demo'?' selected':''}>演示输出</option><option value="real"${c.mode==='real'?' selected':''}>真实调用</option></select></td>
      <td><select data-cfg="tasks.${t.k}.prov">${Object.keys(PROV).map(k=>`<option value="${k}"${c.prov===k?' selected':''}>${PROV[k].name}</option>`).join('')}</select></td>
      <td><input data-cfg="tasks.${t.k}.model" value="${esc(c.model)}" list="tl-${t.k}" placeholder="${esc(CFG.prov[c.prov].model||'模型名')}"><datalist id="tl-${t.k}">${ls.map(m=>`<option value="${esc(m)}">`).join('')}</datalist></td></tr>`;}).join('')+'</table><div class="note">价格、成本、折扣、库存、交期不会交给模型生成。模型输出的开发信与回复仍然要经过人工审批才会（模拟）发送。</div>';
  else if(tab==='sys')h=`<div class="warnbox">规划中：这里只保存接口地址，方便下一阶段对接；本阶段不会向这些地址发起任何请求，流程里的业务数据仍是示例。</div><table class="t"><tr><th style="width:170px">系统</th><th>管理的数据</th><th style="width:330px">接口地址</th><th style="width:80px">状态</th></tr>`+
    SYS.map(([k,n,d])=>`<tr><td><b>${n}</b></td><td>${d}</td><td><input data-cfg="sys.${k}" value="${esc(CFG.sys[k]||'')}" placeholder="https://…（规划中）"></td><td>${CFG.sys[k]?tag('i','已记录'):tag('u','未连接')}</td></tr>`).join('')+'</table>';
  else{const u=CFG.usage,ok=u.filter(x=>x.ok);h=`<div class="note">本次打开页面以来的真实调用：${u.length} 次，成功 ${ok.length} 次，输入 ${ok.reduce((s,x)=>s+x.tin,0)} / 输出 ${ok.reduce((s,x)=>s+x.tout,0)} tokens。费用以各提供方账单为准。</div>`+
    (u.length?'<table class="t"><tr><th>时间</th><th>任务</th><th>提供方 · 模型</th><th>耗时</th><th>tokens</th><th>结果</th></tr>'+u.slice().reverse().map(x=>`<tr><td class="c">${mmss(x.t)}</td><td>${(AITASK.find(t=>t.k===x.task)||{name:x.task}).name}</td><td>${PROV[x.prov].name} · ${esc(x.model)}</td><td class="n">${x.ms} ms</td><td class="n">${x.tin} / ${x.tout}</td><td>${x.ok?tag('f','成功'):tag('x',esc(x.err))}</td></tr>`).join('')+'</table>':'<div class="note">还没有真实调用。</div>');}
  showModal('cfg','模型与接口设置',`<div class="tabs">${tabs}</div>${h}`,tab==='prov'?btn('清除全部密钥','cfgClear'):tab==='use'&&CFG.usage.length?btn('清空记录','useClear'):'',true);
  const nb=$('#modal .mb');if(nb)nb.scrollTop=sy;},
 lead(){showModal('lead','手动录入线索',`<div class="grid2"><label class="fl">公司名称 *<input id="ld-name" placeholder="例如 Lumina Projects Ltd"></label><label class="fl">国家<select id="ld-country">${Object.keys(CTRY).map(k=>`<option>${k}</option>`).join('')}</select></label>
   <label class="fl">网站<input id="ld-site" placeholder="example.com"></label><label class="fl">邮箱<input id="ld-email" placeholder="name@example.com"></label>
   <label class="fl">电话 / WhatsApp<input id="ld-phone" placeholder="+84 …"></label><label class="fl">联系人<input id="ld-contact" placeholder="可留空"></label>
   <label class="fl">感兴趣的产品<select id="ld-product">${Object.keys(PRODUCTS).map(k=>`<option>${k}</option>`).join('')}</select></label></div>
   <div class="note">保存前会按域名、邮箱、电话、公司名称与已有客户比对：命中则关联到已有客户，不新建。新线索从「资料补全与分析」开始，仍需负责人确认后才进入 CRM。可以试着填 aurora-lighting.example 看去重效果。</div>`,btn('比对并保存','leadAdd',null,1));},
 guide(){showModal('guide','三个场景的体验指引',`<h5>① 获客到订单</h5><div class="note">左上角切换客户：四位示例客户各自停在不同阶段。「客户搜寻」是汇总任务，其余节点是所选客户自己的流程；节点右下角的小圆点表示还有其他客户停在这个节点。<br>• Aurora Lighting：点「回复与需求解析」→ 审阅回复草稿 → 批准并模拟发送 → 模拟客户补充信息，之后流程自动走到报价审批。<br>• Viet Lumen Co.：点「负责人确认入库」→ 确认后才写入 CRM，随后自动起草开发信等待审批。<br>• Nordlys Retail AS：开发信已发出，在「营销触达」里模拟客户回复或拒收，观察未发送的跟进被取消。<br>• Saigon Decor JSC：成本查询会发现配件 ACC-HC-02 成本缺失，流程停下等待补录。</div>
   <h5>② 一句话报价</h5><div class="note">在底部输入框发送指令 → 核对解析卡片（可改客户、数量、币种、配置）→ 确认并开始 → 配置校验与成本查询并行 → 报价草稿 → 提交审批 → 通过 / 退回 → 模拟客户确认 → 模拟订单。改数量或配置，成本与报价会按同一套规则重新计算。</div>
   <h5>③ 技术资料</h5><div class="note">渲染分支与 CAD 分支并行，两边都完成后才合成 Data Sheet；点「3D 渲染」可切换渲染机；资料审批通过后才同步入库，也可以退回任一分支重做。</div>
   <h5>界面语言与配色</h5><div class="note">顶栏右侧「EN / 中文」切换界面语言，「浅色 / 深色」切换配色；选择会保存在本浏览器。英文界面下，发给模型的提示词与客户数据保持原样。</div>
   <h5>模型与接口设置（齿轮图标）</h5><div class="note">在「模型接入」填入 OpenAI、Gemini、Claude 或兼容接口的密钥并测试；在「任务分配」把某个 AI 步骤从「演示输出」改为「真实调用」。之后该步骤会真的请求模型，结果仍需人工审批。「客户搜寻」里可以手动录入线索并触发去重。</div>
   <h5>机器人</h5><div class="note">每个流程一组机器人：获客到订单是圆头，一句话报价是方头，技术资料是六角头；手里的工具代表岗位。演示暂停或人工接管时机器人会停住。</div>${robotLegend()}
   <h5>顶栏</h5><div class="note">暂停 / 继续会同时停住任务进度和连线流动；「模拟接口故障」让当前流程里一个运行中的调用失败，可在节点上重试；「模拟重复事件」把最近一条外部事件再投递一次，系统应识别为重复而不重复执行。「待我处理」列出所有需要人工处理的事项。</div>`);},
 wa(){showModal('wa','WhatsApp 接入说明（真实接入前需确认）',`<div class="warnbox">本原型没有接入真实 WhatsApp，界面中的 WhatsApp 消息与回复草稿都是模拟。以下内容按 Meta 官方文档整理（2026-12 查阅），接入时须按最新文档与价目表复核。</div>
   <table class="t"><tr><th style="width:120px">账号类型</th><th>能做什么</th></tr>
   <tr><td>普通 WhatsApp</td><td>没有官方接口。不能由系统读取消息或自动回复，只能人工在手机上操作。</td></tr>
   <tr><td>WhatsApp Business App</td><td>手机 App，有问候语、离开消息、快捷回复等内置功能，本身没有可供系统调用的接口。可以通过服务商的 Embedded Signup「共存（Coexistence）」把同一号码同时接到 Cloud API。</td></tr>
   <tr><td>Business Platform（Cloud API）</td><td>官方接口。通过 Webhook 接收新消息，通过 API 发送回复，可以接入本工作流。</td></tr></table>
   <h5>可读取的消息类型</h5><div class="note">Cloud API 通过 Webhook 推送客户发来的文本、图片、音视频、文档等富媒体与交互消息；个别不支持的类型会以「unsupported」形式通知。</div>
   <h5>历史聊天记录</h5><div class="note">Cloud API 不能读取手机里的既有聊天记录。只有走 Business App 共存接入时，客户在接入流程中同意共享后，可同步最近 6 个月的聊天记录，且须在接入后 24 小时内完成同步。因此不能默认承诺读取全部历史记录。</div>
   <h5>接收与回复</h5><div class="note">新消息由 Webhook 推到我们的服务器；客户最近一次来信后的 24 小时「客户服务窗口」内可以自由格式回复。共存模式下，从手机 App 发出的消息会通过 smb_message_echoes 回传。</div>
   <h5>主动发消息的条件</h5><div class="note">窗口之外只能发送经 Meta 审核通过的模板消息（营销 / 实用 / 验证三类），并且必须事先取得客户的 opt-in。发送量受消息限额约束，企业认证后才能扩大规模。</div>
   <h5>需要的账号、权限与服务</h5><div class="note">Meta 商务管理平台（Business Portfolio）、WhatsApp Business 账号、一个注册到平台的业务号码、Meta 开发者应用与访问令牌、可公网访问的 HTTPS Webhook 地址；做大规模主动触达需企业认证。共存接入需要通过服务商（Solution Partner / Tech Provider）。</div>
   <h5>费用</h5><div class="note">按消息计费、按类别与收件人国家定价，只对企业发给用户的消息收费，客户发来的消息不收费。营销与验证模板按条收费。服务消息与窗口内的实用消息是否收费，Meta 官方页面目前有两种说法：较新的页面写明自 2026-10-01 起按条收费，旧页面仍写免费 —— 接入时以官方价目表为准。Business App 内发出的消息不收费。</div>
   <h5>接入前要先确认</h5><div class="note">① 现在用的是普通账号、Business App 还是 Business Platform；② 是否保留手机 App 同时使用（共存）；③ 号码所在国家是否支持共存；④ 自动回复的范围 —— 演示中一律为「草稿 + 待审批」。</div>`,'',true);}
};
function openArt(k){const a=ART[k];showModal('art',a.tag,a.svg().replace('<svg ','<svg class="art" ')+`<div class="note" style="margin-top:8px">${esc(a.cap)}</div>`);}
