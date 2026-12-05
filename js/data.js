/* Soulighting AI Workflow Center · js/data.js — 通用工具、产品库 / 规则 / 价格表、时区排程、示例客户 */
'use strict';
/* ================= 工具 ================= */
const $=s=>document.querySelector(s);
const esc=s=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function setHTML(el,h){if(el._h!==h){el._h=h;el.innerHTML=h;}}
function setText(el,t){if(el._t!==t){el._t=t;el.textContent=t;}}
const p2=n=>String(n).padStart(2,'0');
const mmss=t=>{t=Math.max(0,Math.floor(t));return p2(Math.floor(t/60))+':'+p2(t%60);};
const money=(v,c)=>({USD:'$',CNY:'¥',EUR:'€'}[c]||'')+v.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});
const T=(v,c)=>typeof v==='function'?v(c):(v||'');

/* ================= 示例产品库 / 规则 / 价格表（全部为假设数据） ================= */
const PRODUCTS={'导轨射灯':{code:'TL',body:[3.10,0.085],pw:[10,50],install:'导轨安装'},'嵌入式筒灯':{code:'DL',body:[2.60,0.070],pw:[7,40],install:'嵌入式安装'},'磁吸轨道灯':{code:'MG',body:[4.40,0.095],pw:[6,30],install:'磁吸轨道 DC48V'}};
const CHIPS={CREE:0.085,Osram:0.078,Bridgelux:0.060,'三安':0.042};
const DRIVERS={Tridonic:{c:[4.80,0.060],pw:[10,50],v48:false},Philips:{c:[4.40,0.055],pw:[10,60],v48:false},Lifud:{c:[2.60,0.040],pw:[6,40],v48:true},Inventronics:{c:[3.40,0.050],pw:[20,100],v48:true}};
const ACCS={'无':{code:'',c:0},'防眩罩':{code:'ACC-AG-01',c:0.45},'蜂窝防眩网':{code:'ACC-HC-02',c:null}}; /* ACC-HC-02 故意缺成本，用来演示「成本缺失」 */
const FX={USD:1,CNY:7.10,EUR:0.92};
const KEYS=[['customer','客户名称'],['product','产品'],['power','功率'],['chip','芯片'],['driver','电源'],['qty','数量'],['currency','币种']];
function missing(p){if(!p)return KEYS.map(k=>k[1]);return KEYS.filter(([k])=>{const v=p[k];return v===''||v==null||((k==='qty'||k==='power')&&!(+v>0));}).map(k=>k[1]);}
const model=p=>p&&PRODUCTS[p.product]&&+p.power>0?`${PRODUCTS[p.product].code}-${+p.power}`:'—';
const cfgS=p=>p?`${p.power||'?'}W ${p.product||'灯具'} · ${p.chip||'?'} 芯片 · ${p.driver||'?'} 电源${p.acc&&p.acc!=='无'?' · '+p.acc:''}`:'尚无配置';
/* 配置规则（示例规则，规则引擎，不调用 AI） */
function cfgCheck(p){
  if(missing(p).length)return [];
  const P=PRODUCTS[p.product],d=DRIVERS[p.driver],W=+p.power,r=[];
  r.push({ok:W>=P.pw[0]&&W<=P.pw[1],t:`${p.product} 功率范围 ${P.pw[0]}–${P.pw[1]}W（当前 ${W}W）`});
  r.push({ok:W>=d.pw[0]&&W<=d.pw[1],t:`${p.driver} 电源适配 ${d.pw[0]}–${d.pw[1]}W`});
  r.push({ok:p.product!=='磁吸轨道灯'||d.v48,t:p.product==='磁吸轨道灯'?`磁吸轨道灯需 DC48V 电源（${p.driver}${d.v48?' 支持':' 不支持'}）`:'电源输入方式与安装方式匹配'});
  r.push({ok:p.chip!=='三安'||W<=30,t:p.chip==='三安'?'三安 COB 单颗上限 30W':`${p.chip} 芯片在该功率档可用`});
  r.push({ok:!(p.acc==='蜂窝防眩网'&&p.product==='嵌入式筒灯'),t:p.acc&&p.acc!=='无'?`配件「${p.acc}」与${p.product}的适配`:'未选配件，无需校验'});
  return r;
}
/* 成本查询：逐个物料编码返回成本；缺失成本为 null，绝不当作 0 */
function costItems(D){
  const p=D.p;if(missing(p).length)return [];
  const P=PRODUCTS[p.product],d=DRIVERS[p.driver],W=+p.power,a=ACCS[p.acc||'无']||ACCS['无'],man=D.manual||{};
  const it=[{code:`LB-${P.code}-${W}`,name:'灯体结构件',cost:P.body[0]+P.body[1]*W},
    {code:`LED-${p.chip==='三安'?'SANAN':p.chip.toUpperCase()}-COB`,name:p.chip+' 芯片',cost:CHIPS[p.chip]*W},
    {code:`DRV-${p.driver.slice(0,3).toUpperCase()}-${W}`,name:p.driver+' 电源',cost:d.c[0]+d.c[1]*W}];
  if(a.code)it.push({code:a.code,name:p.acc,cost:a.c});
  it.push({code:'PK-STD-01',name:'包装辅料',cost:0.65},{code:'LAB-ASM-01',name:'组装测试工时',cost:1.20,src:'工时标准（示例）'});
  for(const i of it){i.src=i.src||'易飞 ERP 物料成本（模拟）';if(i.cost==null&&+man[i.code]>0){i.cost=+man[i.code];i.src='人工补录';}}
  return it;
}
/* 报价计算：同一套确定性规则；相同参数永远得到相同结果 */
function calc(D){
  const it=costItems(D);if(!it.length||it.some(i=>i.cost==null))return null;
  const p=D.p,q=Math.round(+p.qty),sum=it.reduce((s,i)=>s+i.cost,0);
  const tier=q<100?1.08:q<500?1:q<1000?0.96:0.93,cost=sum*tier,margin=D.margin;
  const unit=Math.round(cost/(1-margin)*FX[p.currency]*100)/100;
  return {it,sum,tier,cost,margin,unit,total:unit*q,qty:q,cur:p.currency,lead:q<500?20:q<2000?25:35};
}
const quoteLine=D=>{const q=calc(D);return q?`${D.qid} v${D.ver} · ${money(q.unit,q.cur)}/套 × ${q.qty.toLocaleString()} = ${money(q.total,q.cur)}`:'—';};
/* 前端规则解析器：不调用 AI */
function parseCmd(t){
  const p={customer:'',product:'',power:'',chip:'',driver:'',acc:'无',qty:'',currency:''};
  let m=t.match(/(?:给|为)\s*(?:示例)?(?:客户)?\s*([A-Za-z][A-Za-z0-9 &.\-]*[A-Za-z0-9.])\s*(?=做|出|报|发|写|准备|生成|[，,：:]|$)/)||t.match(/(?:for|cho)\s+(?:khách hàng\s+)?(?:mẫu\s+)?([A-Z][A-Za-z0-9 &.\-]*[A-Za-z0-9.])\s*[:：,]/);
  if(m)p.customer=m[1].trim();
  m=t.match(/(\d[\d,]*)\s*(?:套|个|只|台|件|pcs|sets?|bộ)/i); if(m)p.qty=+m[1].replace(/,/g,'');
  if(/美元|美金|USD|\$/i.test(t))p.currency='USD';else if(/人民币|RMB|CNY|[￥¥]/i.test(t))p.currency='CNY';else if(/欧元|EUR|€/i.test(t))p.currency='EUR';
  m=t.match(/(\d+(?:\.\d+)?)\s*(?:W\b|瓦)/i); if(m)p.power=+m[1];
  if(/磁吸|magnetic|nam châm/i.test(t))p.product='磁吸轨道灯';else if(/导轨|轨道射灯|track|rọi ray/i.test(t))p.product='导轨射灯';else if(/筒灯|downlight|âm trần/i.test(t))p.product='嵌入式筒灯';
  for(const [k,r] of [['CREE',/cree|科锐/i],['Osram',/osram|欧司朗/i],['Bridgelux',/bridgelux|普瑞/i],['三安',/三安|sanan/i]])if(r.test(t)){p.chip=k;break;}
  for(const [k,r] of [['Tridonic',/tridonic|锐高/i],['Philips',/philips|飞利浦/i],['Inventronics',/inventronics|英飞特/i],['Lifud',/lifud|莱福德/i]])if(r.test(t)){p.driver=k;break;}
  if(/蜂窝/.test(t))p.acc='蜂窝防眩网';else if(/防眩罩/.test(t))p.acc='防眩罩';
  return p;
}

/* ================= 演示时间与排程（按客户时区与工作时间） ================= */
const BASE=Date.UTC(2026,11,7,7,0); /* 演示基准时刻：北京时间 2026-12-07 周一 15:00 */
function slots(tz,hm,gap,n){
  const [h,mi]=hm.split(':').map(Number),out=[],loc=new Date(BASE+tz*36e5);
  const wk=t=>{while([0,6].includes(new Date(t).getUTCDay()))t+=864e5;return t;};
  let day=Date.UTC(loc.getUTCFullYear(),loc.getUTCMonth(),loc.getUTCDate(),h,mi);
  if(day<=loc.getTime())day+=864e5;
  day=wk(day);
  for(let i=0;i<n;i++){out.push(day-tz*36e5);day=wk(day+gap*864e5);}
  return out;
}
function fmtAt(ms,tz){const d=new Date(ms+tz*36e5);return `${d.getUTCMonth()+1}/${d.getUTCDate()} 周${'日一二三四五六'[d.getUTCDay()]} ${p2(d.getUTCHours())}:${p2(d.getUTCMinutes())}`;}
const utc=tz=>'UTC'+(tz>=0?'+':'')+tz;

/* ================= 示例客户（全部虚构） ================= */
const CUST=[
 {id:'au',name:'Aurora Lighting',country:'德国',city:'汉堡',lang:'英语（可用德语）',mlang:'英语',tz:1,type:'工程照明方案商',site:'aurora-lighting.example',email:'lena@aurora-lighting.example',phone:'+49 40 5550 0117',contact:'Lena Hoffmann（项目采购）',src:'官网询盘',
  biz:'零售与展厅照明方案设计、供货',need:'导轨射灯稳定供货，关注芯片与电源品牌',fit:'询盘点名 CREE + Tridonic 组合，与我们导轨射灯主力配置一致',cert:{type:'i',need:'f',fit:'i'},unk:['年采购额','现有供应商'],
  dup:'官网询盘、邮件、WhatsApp 三条来源按域名 / 邮箱 / 电话关联为同一客户，未新建重复记录',
  ids:[['域名','aurora-lighting.example'],['邮箱','lena@aurora-lighting.example'],['WhatsApp','+49 40 5550 0117']],
  hook:'designs lighting for retail and showroom projects',
  pre:[{ch:'web',dir:'in',text:'[官网询盘表单] Company: Aurora Lighting · Message: Looking for a track spotlight supplier for showroom projects. Please contact us.'}],
  msg:{id:'M-AU-0412',ch:'email',text:'Hello,\nWe need track spotlights for a showroom project: 20W, CREE COB, Tridonic driver, 500 sets.\nPlease quote in USD. Delivery to Hamburg.\nRegards, Lena',att:'showroom-plan.pdf（示例附件：模拟读取出安装方式「导轨安装」）'},
  post:[{ch:'wa',dir:'in',text:'Hi, this is Lena from Aurora Lighting. Did you receive our email? Sharing a photo of the existing track. [图片：现有导轨照片（示例）]'}],
  req:{product:'导轨射灯',power:20,chip:'CREE',driver:'Tridonic',acc:'无',qty:500,currency:'USD'},ext:{scene:'展厅',install:'导轨安装（来自附件）',cct:'',beam:'',target:'',dest:'德国 汉堡'},miss:['色温','光束角'],supp:{cct:'3000K',beam:'24°'},suppText:'3000K please, beam angle 24°. Thanks!'},
 {id:'vl',name:'Viet Lumen Co.',country:'越南',city:'胡志明市',lang:'英语（可用越南语）',mlang:'英语',tz:7,type:'照明经销商',site:'vietlumen.example',email:'purchasing@vietlumen.example',phone:'',contact:'Nguyen Minh（采购）',src:'网络搜索',
  biz:'商业照明批发与工程配套，覆盖零售店铺与酒店项目',need:'导轨射灯、嵌入式筒灯的稳定供货与贴牌',fit:'主营品类与我们的导轨射灯、筒灯产品线重合，以项目配套为主',cert:{contact:'i',phone:'u',need:'i',fit:'i'},unk:['电话','年采购额','决策人'],
  dup:'',ids:[['域名','vietlumen.example'],['邮箱','purchasing@vietlumen.example']],
  hook:'supplies commercial lighting to retail and hotel projects in Vietnam',pre:[],
  msg:{id:'M-VL-0388',ch:'email',text:'Hello, thanks for your introduction.\nWe need track spotlights for a retail chain project: 20W, CREE COB, Tridonic driver, anti-glare cover, 3000K, 24 degree, about 800 sets.\nPlease quote in USD, delivery to Ho Chi Minh City.',att:''},post:[],
  req:{product:'导轨射灯',power:20,chip:'CREE',driver:'Tridonic',acc:'防眩罩',qty:800,currency:'USD'},ext:{scene:'连锁零售店铺',install:'导轨安装',cct:'3000K',beam:'24°',target:'',dest:'越南 胡志明市'},miss:[],supp:{}},
 {id:'nd',name:'Nordlys Retail AS',country:'挪威',city:'奥斯陆',lang:'英语',mlang:'英语',tz:1,type:'连锁零售商（自有门店）',site:'nordlys-retail.example',email:'ole@nordlys-retail.example',phone:'+47 22 55 01 39',contact:'Ole Berg（门店工程）',src:'线下收集（展会名片）',
  biz:'家居连锁零售，门店翻新时自行采购灯具',need:'门店翻新用嵌入式筒灯',fit:'展会现场询问过筒灯与显色指数，属于自有门店项目型客户',cert:{need:'i',fit:'i'},unk:['翻新门店数量','采购周期'],
  dup:'',ids:[['域名','nordlys-retail.example'],['邮箱','ole@nordlys-retail.example'],['电话','+47 22 55 01 39']],
  hook:'is refurbishing its stores',pre:[],
  msg:{id:'M-ND-0127',ch:'email',text:'Hi, good to hear from you after the fair.\nWe are looking at recessed downlights, 12W, Osram chips, Philips driver, 4000K, 36 degree, 1200 pcs. Quote in EUR please, delivery to Oslo.',att:''},post:[],
  req:{product:'嵌入式筒灯',power:12,chip:'Osram',driver:'Philips',acc:'无',qty:1200,currency:'EUR'},ext:{scene:'家居零售门店',install:'嵌入式安装',cct:'4000K',beam:'36°',target:'',dest:'挪威 奥斯陆'},miss:[],supp:{}},
 {id:'sg',name:'Saigon Decor JSC',country:'越南',city:'胡志明市',lang:'越南语',mlang:'越南语',tz:7,type:'室内装饰工程公司',site:'saigondecor.example',email:'',phone:'+84 90 555 0163',contact:'Tran Thu（设计师）',src:'WhatsApp 新线索',
  biz:'商业空间室内设计与施工',need:'磁吸轨道灯，用于精品店项目',fit:'通过 WhatsApp 直接询问磁吸轨道灯与防眩配件',cert:{email:'u',biz:'i',fit:'f'},unk:['邮箱','项目规模'],
  dup:'',ids:[['WhatsApp','+84 90 555 0163'],['域名','saigondecor.example']],
  hook:'designs boutique retail interiors',pre:[],
  msg:{id:'M-SG-0093',ch:'wa',text:'Xin chào, bên mình cần đèn ray nam châm 12W, chip Bridgelux, nguồn Lifud, có lưới tổ ong chống chói, 3000K, 300 bộ. Báo giá USD giúp mình nhé.',att:''},post:[],
  req:{product:'磁吸轨道灯',power:12,chip:'Bridgelux',driver:'Lifud',acc:'蜂窝防眩网',qty:300,currency:'USD'},ext:{scene:'精品店',install:'磁吸轨道 DC48V',cct:'3000K',beam:'',target:'',dest:'越南 胡志明市'},miss:[],supp:{}}
];
const PF=[['name','公司名称'],['site','网站'],['country','国家 / 城市'],['lang','语言'],['biz','主营业务'],['type','客户类型'],['contact','联系人'],['email','邮箱'],['phone','电话'],['need','潜在需求'],['fit','匹配理由']];
const CERT={f:['f','已查到'],i:['i','推测'],u:['u','未知'],m:['m','人工确认']};
const CH={email:'邮件',wa:'WhatsApp',web:'官网询盘'};
function mkProf(c){const o={};for(const [k] of PF){const ce=(c.cert&&c.cert[k])||'f';o[k]={v:ce==='u'?'':(k==='country'?`${c.country} · ${c.city}`:c[k]),c:ce};}return o;}
const certCount=D=>{const r={f:0,i:0,u:0,m:0};for(const [k] of PF)r[D.prof[k].c]++;return r;};
function draftLetter(D){const c=D.c;return `Subject: Commercial lighting for ${c.name} projects\n\nDear ${c.contact.split('（')[0]},\n\nI'm writing from Soulighting, a manufacturer of commercial lighting: track spotlights, recessed downlights and magnetic track systems.\nWe noticed that ${c.name} ${c.hook}. Our ${D.p.product==='嵌入式筒灯'?'recessed downlight':D.p.product==='磁吸轨道灯'?'magnetic track':'track spotlight'} range is built with branded LED chips and drivers and can be configured per project.\n\nWould it be useful if I sent a short product summary and data sheets?\n\nBest regards,\nSoulighting Sales (demo signature)`;}
function draftReply(D){const c=D.c,who=c.contact.split('（')[0];
  if(D.miss.length){const q={'色温':'the colour temperature you need (e.g. 3000K / 4000K)','光束角':'the beam angle (e.g. 24° / 36°)'};
    return `Dear ${who},\n\nThank you for your inquiry. We can offer the ${D.p.power}W configuration with ${D.p.chip} chip and ${D.p.driver} driver.\nTo prepare an accurate quotation, could you please confirm:\n${D.miss.map((m,i)=>`${i+1}) ${q[m]||m}`).join('\n')}\n\nBest regards,\nSoulighting Sales (demo signature)`;}
  return `Dear ${who},\n\nThank you for the details. We have everything we need and are preparing the quotation for ${D.p.qty} sets. You will receive it shortly.\n\nBest regards,\nSoulighting Sales (demo signature)`;}
function mkTouches(D){const pl=D.plan,at=slots(D.c.tz,pl.time,Math.max(1,+pl.gap||3),Math.max(1,Math.min(4,+pl.max||3)));D.touches=at.map((ms,i)=>({k:i+1,name:i?`跟进 ${i}`:'开发信',at:ms,st:'待审批'}));}
const MACH=[{name:'办公室 M4 Max · 64GB',queue:4,dur:9,note:'办公室工作站，前面排 1 个任务（模拟）'},{name:'Windows 渲染机',queue:6,dur:6,note:'可选资源名称，前面排 2 个任务（模拟）'}];
