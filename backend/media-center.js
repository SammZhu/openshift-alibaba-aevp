const mediaLabStyle='\n*{box-sizing:border-box}:host{display:block;background:#f3f6fb;color:#142f4e;margin:0;font:15px/1.55 -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif}main{width:100%;margin:26px auto}h1,h2,h3,p{margin:0}h1{font-size:27px;letter-spacing:.3px}h2{font-size:21px}h3{font-size:17px}small,p{color:#56718f;font-size:14px}p{margin:7px 0}.row,header,nav,.line{display:flex;align-items:center;gap:12px;flex-wrap:wrap}header,.line,.between{justify-content:space-between}button,a,input{font:inherit;font-weight:550;border:1px solid #c7d7ed;background:white;border-radius:9px;padding:10px 16px;color:#18395f;cursor:pointer;text-decoration:none}button:hover,a:hover{box-shadow:0 0 0 2px #dae8ff;color:#145ed2}.primary{background:#155bd9;color:white;border-color:#155bd9}.primary:hover{background:#104ebc;color:white}button:disabled{opacity:.45;pointer-events:none}.grid{display:grid;gap:16px;grid-template-columns:repeat(auto-fit,minmax(min(100%,390px),1fr))}.stats{grid-template-columns:repeat(5,1fr);margin:24px 0 12px}article,.stat{background:white;border:1px solid #d7e3f2;border-radius:16px;padding:22px}.stat{padding:18px 20px}.stat b{display:block;font-size:30px;line-height:1.5}.stat:first-child{background:linear-gradient(120deg,#102d50,#096978);color:white}.stat:first-child small{color:#d9f8ff}nav{border-bottom:1px solid #cbdcef;margin-bottom:21px;gap:4px}nav button{background:none;border:none;border-bottom:3px solid transparent;border-radius:0;padding:16px 19px;font-weight:650}nav .on{color:#125cea;border-color:currentColor}.pill{display:inline-block;background:#e9f1ff;color:#265995;font-size:13px;font-weight:600;padding:4px 10px;border-radius:7px}.good{background:#dcf7ef;color:#00765f}.warn{background:#fff1da;color:#a04b00}.line{padding:13px 0;border-top:1px solid #e0e9f4}.note{padding:13px 17px;background:#e7f1ff;color:#224d85;border-radius:9px;margin:16px 0}.space{margin:16px 0}.domain{border-top:4px solid var(--accent)}.domain h2{color:var(--accent)}.icon{display:grid;place-items:center;background:#eef5ff;border-radius:12px;width:45px;height:45px;color:var(--accent)}.bar{height:8px;border-radius:10px;background:#e6edf6;overflow:hidden;margin:10px 0 17px}.bar i{display:block;height:100%;background:var(--accent,#079884)}.blocks{display:grid;grid-template-columns:repeat(7,1fr);gap:6px;margin:10px 0 16px}.blocks i{height:10px;background:#e5ecf5;border-radius:3px}.blocks .ok{background:#09a28a}.blocks .bad{background:#f1a248}code{overflow-wrap:anywhere;font-size:13px}dialog{width:min(610px,94%);border:none;border-radius:18px;padding:26px;color:inherit}dialog::backdrop{background:#0c294b66}.drill{grid-template-columns:1fr 2fr}.choice{display:flex;justify-content:space-between;width:100%;margin-top:10px}.active{background:#edf5ff;border-color:#1966de}.muted{color:#57718c}footer{margin:20px 0;color:#617795;font-size:13px}.big{font-size:26px}#toast{position:fixed;bottom:20px;left:50%;transform:translateX(-50%);background:#163453;color:white;border-radius:10px;padding:12px 22px;z-index:4} @media(max-width:850px){.stats{grid-template-columns:repeat(2,1fr)}.drill{grid-template-columns:1fr}nav button{padding:10px}.stat{padding:13px}.stat b{font-size:23px}h1{font-size:22px}}\n'
async function mountMediaLab(){
 const host=document.querySelector('#mediaV2,#media06')
 if(!host)return
 const root=host.attachShadow({mode:'open'}),wizard=host.id==='media06'
 let p=model.planning,storage=p.mediaStorage,w=p.wizard
 const edit=model.role==='engineer',D=['public','apsara'],names=['public-lab','apsara-lab']
 let s,page=!wizard&&document.getElementById("rawMedia")?.open?6:0,scene=0,mode='manual',locked=false
 const q=x=>root.querySelector(x),btn=(t,a,primary=false,off=false)=>'<button data-c="'+a+'" class="'+(primary?'primary':'')+'" '+(off?'disabled':'')+'>'+esc(t)+'</button>'
 const line=(a,b)=>'<div class=line><span>'+esc(a)+'</span><strong>'+esc(String(b))+'</strong></div>'
 const tag=(t,c='')=>'<span class="pill '+c+'">'+esc(t)+'</span>'
 const note=t=>'<div class=note>'+esc(t)+'</div>'
 const done=k=>s[k].filter(x=>x===6).length
 const valid=()=>s.status==='已验签'&&s.manifest.body.expires*1000>Date.now()
 const rows=()=>valid()?s.audit:null
 const gaps=()=>D.reduce((n,d)=>n+rows()[d].missing,0)
 const state=d=>!rows()?'待核实':rows()[d].missing?'缺 '+rows()[d].missing+' 项':'完整'
 const actual=d=>mediaNeed(p,{version:'4.20.50',targetArch:'amd64'},d)
 async function call(op,path='media-lab'){
  const response=await fetch('/api/v1/'+path,{method:op?'POST':'GET',cache:'no-store',headers:{...(sso?{}:{Authorization:'Bearer '+key}),'Content-Type':'application/json'},body:op?JSON.stringify({op,rev:s.rev,scene,step:s.manual[scene],confirm:op==='manual'&&s.manual[scene]===3}):undefined})
  if(!response.ok)throw Error(response.status===409?'修订冲突、清单超时或维护中，请刷新数据。':'请求失败，请检查登录和权限。')
  if(path.endsWith('.zip')){
   const a=document.createElement('a')
   a.href=URL.createObjectURL(await response.blob());a.download=model.account+'-'+path.replace('.zip','')+'-'+Date.now()+'.zip';a.click()
   setTimeout(()=>URL.revokeObjectURL(a.href),30000);return
  }
  s=await response.json()
 }
 function cards(){
  return '<div class=grid>'+D.map((d,i)=>{
   const r=rows()?.[d]
   return '<article class=domain style="--accent:'+(i?'#008576':'#185fd4')+'"><div class="row between"><div><h2>'+names[i]+'</h2><small>'+(i?'Apsara 专有云 · Agent-based':'阿里云公有云 · Assisted')+'</small></div>'+tag(state(d),r&&!r.missing?'good':'warn')+'</div><div class="row between space">教学对象完整度<b>'+(r?7-r.missing+' / 7':'未知')+'</b></div><div class=blocks>'+Object.values(r?.rows||Array(7).fill('')).map(v=>'<i class="'+(!v?'':v==='匹配'?'ok':'bad')+'"></i>').join('')+'</div>'+line('目标版本','4.20.50 · amd64')+line('教学网络域','10.'+i+'.0.0/16')+line('需补充 / 暂存',r?r.bytes+' B / '+r.scratch+' B':'待核实')+line('教学可用 / 不足',r?'1024 B / '+r.shortfall+' B':'待核实')+'<p>正式域 · '+actual(d)+'</p></article>'
  }).join('')+'</div>'
 }
 function drills(){
  const n=s[mode][scene],manual=mode==='manual',events=s.events.filter(e=>e.mode===mode&&e.scene===scene).reverse()
  return '<div class="row between space"><h2>离线演练 · 独立副本</h2><div class=row>'+btn('人工实操 '+done('manual')+'/8','manualTab',manual)+btn('自动验收 '+done('auto')+'/8','autoTab',!manual)+'</div></div><div class="grid drill"><article><h3>故障场景</h3>'+s.scenes.map((x,i)=>'<button class="choice '+(scene===i?'active':'')+'" data-c="s'+i+'">0'+(i+1)+'　'+esc(x)+tag(s[mode][i]+'/6',s[mode][i]===6?'good':'')+'</button>').join('')+'</article><article><div class="row between"><h2>'+esc(s.scenes[scene])+'</h2>'+tag(['未开始','故障中','已诊断','待恢复','已恢复','已核验','验证通过'][n],n===6?'good':'warn')+'</div><div class=bar><i style="width:'+n*100/6+'%"></i></div><div class="row space">'+s.steps.map((t,i)=>tag((i<n?'✓ ':i+1+' ')+t,i<n?'good':i===n?'warn':'')).join('')+'</div>'+line('基线 / 当前','正常 / '+(events[0]?.value||'正常'))+note(n>=2?s.faults[scene]+' · '+['恢复已签名索引','还原可信清单','模拟重新签发','恢复 amd64','补齐 installer','恢复 CSI 文件','恢复暂存容量','撤回清理请求'][scene]:'仅操作独立样例，不改变正式库存和教学对账结果。')+(manual?(n===6?btn('下一场景 →','s'+(scene+1)%8):btn(s.steps[n],'manual',true,!edit)):btn('运行八项自动验收','auto',true,!edit))+'<h3 class=space>最近操作</h3>'+events.slice(0,6).map(e=>line((manual?'人工实操':'自动验收')+' · 第 '+e.round+' 轮 · '+e.step,new Date(e.at*1000).toLocaleString())).join('')+'</article></div>'
 }
 function paint(){
  const issue=btn(s.manifest?'重新签发':'生成教学清单','generate',true,!edit),audit=btn('执行双域对账','audit',true,!edit||!valid())
  const start=!valid()?issue:!rows()?audit:gaps()?btn('查看缺口 →','p3',true):btn('查看向导 06 →','wizard',true)
  const verify=btn('打开独立验签','verify')+btn('下载验签工具','offline')
  let out=''
  if(wizard){
   out='<article><h3>正式镜像与教学副本</h3>'+draft.clusters.map(x=>{
    const d=privateSlot(x)?'apsara':'public'
    return '<div class=line><b>'+esc(x.name)+'</b>'+tag('教学 · '+(x.slot===d+'-lab'&&x.version==='4.20.50'&&x.targetArch==='amd64'?state(d):'无匹配样例'))+'</div><p>正式域 · '+mediaNeed(p,x,d)+'</p>'
   }).join('')+note('教学结果不授予安装权限，不替代正式介质验证。')+btn('查看双域镜像 →','center')+'</article>'
  }else{
   const stats=[['教学域就绪',D.filter(d=>state(d)==='完整').length+' / 2','public · apsara'],['安装工具',cacheLabel[w.releases['4.20.50']]||'待核对','4.20.50 · '+w.gate.environment.arch],['教学缺口',rows()?gaps()+' 项':'待核实','双域共 14 项'],['本身份人工实操',done('manual')+' / 8','自动验收 '+done('auto')+' / 8'],['正式载荷',w.gate.reports.payload.status,'文件索引 '+storage.preflight.status]]
   const top='<header><div>'+tag('独立教学副本')+'　'+esc(model.account)+' · 修订 '+s.rev+'</div><div class=row>'+btn('独立验签 ↗','verify')+btn('安装向导 06 →','wizard',true)+'</div></header><div class="grid stats">'+stats.map(([a,b,c])=>'<div class=stat>'+a+'<b>'+esc(b)+'</b><small>'+esc(c)+'</small></div>').join('')+'</div><nav>'+['介质总览','签名清单','双域对账','缺口与补齐','离线演练','验收报告','正式库存与矩阵'].map((t,i)=>btn(t,'p'+i).replace('class=""','class="'+(page===i?'on':'')+'"')).join('')+'</nav>'
   const pin='<p>项目公钥指纹 · SHA-256 / SPKI</p><code>'+esc(s.fingerprint)+'</code>'
   if(page===0)out='<div class="row between space"><h2>双域教学镜像</h2><div class=row>'+btn('查看签名清单','p1')+start+'</div></div>'+cards()+note('正式镜像报告 '+w.gate.reports.images.status+' · '+storage.plans+' 个冻结计划保护 '+storage.protected+' 个摘要 · 教学补齐不会修改正式介质。')+'<article><h3>正式库存 · 已核验 / 总量</h3><div class="row between space">'+Object.entries(storage.stores).map(([k,v])=>tag(k+'　'+v.ready+' / '+v.total)).join('')+btn('查看共享容量 →','p6')+'</div></article>'
   if(page===1)out='<article><div class="row between"><h2>教学清单 · Ed25519</h2>'+issue+'</div>'+note('首次生成时在 apsara 教学副本预留一个 installer 缺件。清单有效期 1 小时，正式签名报告需管理员通过 Ansible 准备。')+line('双域 4.20.50 · amd64',valid()?s.status:s.manifest?'过期或无效':'待生成')+(s.manifest?line('截止时间',new Date(s.manifest.body.expires*1000).toLocaleString()):'')+pin+'<div class="row space">'+btn('下载签名清单 ZIP','manifest',false,!valid())+verify+audit+'</div></article>'
   if(page===2)out='<article><div class="row between"><h2>教学对账 · SHA-256</h2><div class=row>'+(valid()?audit:issue)+btn('缺口分析 →','p3')+'</div></div>'+note(rows()?'最近核验 '+new Date(s.checked*1000).toLocaleString()+' · 各域按自己的清单检查。':'先生成教学清单并对账。')+(rows()?Object.keys(rows().public.rows).map(k=>'<div class=line><b>'+esc(k)+'</b><div class=row>'+D.map(d=>tag(d+' · '+rows()[d].rows[k],rows()[d].rows[k]==='匹配'?'good':'warn')).join('')+'</div></div>').join(''):'')+'</article>'
   if(page===3)out=cards()+'<article class=space><h2>缺口分析与模拟补齐</h2>'+note(rows()?gaps()?D.flatMap(d=>Object.entries(rows()[d].rows).filter(x=>x[1]!=='匹配').map(x=>d+' / '+x[0]+' '+x[1])).join('，'):'教学副本完整，复验通过。':'请先完成签发和对账。')+(rows()?gaps()?btn('预览补齐','repair',true,!edit):btn('再次模拟专有域缺件','gap',false,!edit):start)+'</article>'
   if(page===4)out=drills()
   if(page===5)out='<article><div class="row between"><h2>签名验收报告</h2>'+btn('下载签名验收包','report',true)+'</div>'+note('六份文件包含正式库存快照、教学清单、双域结果、独立演练记录及 HTML 报告。允许导出未完成进度。现场 NOT_TESTED。')+line('人工实操',done('manual')+' / 8')+line('自动验收',done('auto')+' / 8 · 第 '+s.round+' 轮')+pin+'<div class="row space">'+verify+'</div></article>'
   if(page===6)out=note('下方展示 Portal 实际库存、共享水位、双域回执及兼容性矩阵。')
   document.getElementById('rawMedia').open=page===6
   out=top+out+'<footer>独立副本仅用于离线练习 · 现场未实测</footer>'
  }
  root.innerHTML='<style>'+mediaLabStyle+'</style><main>'+out+'</main><dialog></dialog>'
 }
 function ask(a,t){
  const m=q('dialog')
  m.innerHTML='<h2>影响预览</h2>'+note(t)+'<div class="row between">'+btn('取消','cancel')+btn('确认继续','ok',true)+'</div>'
  m.dataset.action=a;m.showModal()
 }
 root.addEventListener('click',async e=>{
  const b=e.target.closest('button')
  if(!b||locked)return
  let a=b.dataset.c
  if(a==='verify'||a==='offline')return launchVerifier(a==='verify'?'open':'download')
  if(a==='wizard'||a==='center'){
   if(a==='wizard'&&!editing&&hasDraft())restoreDraft()
   tab=a==='wizard'?'deploy':'media'
   if(a==='wizard'&&editing&&step>=3&&step<=5&&!siteMode&&draft.clusters.every(x=>x.version))step=5
   render();return
  }
  if(a==='cancel')return q('dialog').close()
  if(a==='ok'){a=q('dialog').dataset.action;q('dialog').close()}
  else if(a==='generate'||a==='repair'||a==='gap'||a==='manual'&&s.manual[scene]===3)
   return ask(a,a==='generate'?'签发教学清单，重置教学对账状态，保留演练进度。':a==='manual'?'恢复当前独立模拟副本，保留操作记录。':a==='gap'?'仅从专有域教学副本移走 installer。':'补齐 '+gaps()+' 项并复验，仅改变教学副本。')
  locked=true
  try{
   if(/^p\d$/.test(a))page=+a[1]
   else if(/^s\d$/.test(a))scene=+a[1]
   else if(a.endsWith('Tab'))mode=a.slice(0,-3)
   else if(a==='manifest'||a==='report')return await call(null,a==='manifest'?'media-manifest.zip':'media-lab.zip')
   else {await call(a);if(a==='generate')page=1;if(a==='audit')page=2}
   if(host.isConnected)paint()
  }catch(err){notify(err.message)}finally{locked=false}
 })
 host.liveRead=async signal=>{
  if(locked)return false
  const before=JSON.stringify(s)
  await call()
  if(signal.aborted||locked||!host.isConnected)return false
  const changed=JSON.stringify(p)!==JSON.stringify(model.planning)
  p=model.planning;storage=p.mediaStorage;w=p.wizard
  if(changed||before!==JSON.stringify(s))paint()
 }
 await call()
 if(host.isConnected)paint()
}
