const paths={cloud:'M6 19a5 5 0 0 1-1-10 7 7 0 0 1 13 2 4 4 0 0 1 0 8Z',office:'M3 21h18M5 21V4h10v17m0-12h5v12M8 8h3m-3 4h3m-3 4h3',hub:'M9 3h6v6H9zM2 16h6v6H2zm14 0h6v6h-6zM12 9v4m-7 3v-3h14v3',server:'M3 3h18v7H3zm0 11h18v7H3zM7 6.5h1M7 17.5h1',disk:'M3 6c0-5 18-5 18 0s-18 5-18 0v12c0 5 18 5 18 0V6M3 12c0 5 18 5 18 0',check:'m5 12 4 4L20 5',code:'m8 6-6 6 6 6m8-12 6 6-6 6M14 3l-4 18',guard:'M12 2 3 6v5q0 7 9 11 9-4 9-11V6Z M8 12l3 3 5-6',box:'M12 2 3 7v10l9 5 9-5V7ZM3 7l9 5 9-5m-9 5v10',net:'M12 3v5m-8 4V8h16v4M2 13h5v7H2zm15 0h5v7h-5z',clock:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M12 6v6l4 2'}
const icon=(key,n=18)=>'<svg aria-hidden="true" width="'+n+'" height="'+n+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="'+paths[key]+'"/></svg>'
const sections=[
 ['ACM 管理域',['fleet','多云拓扑','hub'],['groups','分组管理','box'],['snapshot','ACM 快照','guard'],['clusters','集群注册','server']],
 ['工程交付',['deploy','安装向导','server'],['runs','执行中心','clock'],['reports','验收报告','guard'],['repository','应用交付','box'],['jobs','作业与发布','net'],['queue','执行队列','clock']],
 ['平台管理',['planning','安装评估','guard'],['management','环境就绪中心','server'],['media','版本与介质','disk'],['platform','集成中心','hub'],['backups','备份管理','disk'],['overview','项目概览','box'],['quick','快速开始','code']]
]
const labels=Object.fromEntries(sections.flatMap(s=>s.slice(1)))
function navigation(){
 return '<div class="brand">'+icon('box',34)+'<div><b>AEVP</b><small>ENGINEERING</small></div></div><nav>'+
 sections.map(([name,...items])=>'<div class="cap">'+name+'</div>'+items.map(([id,label,path])=>
 '<button class="'+(tab===id?'on':'')+'" data-tab="'+id+'">'+icon(path)+label+'</button>').join('')).join('')+'</nav>'
}
let axis,isolated,chosen,filters
function resetFleet(){
 axis=0; isolated=false; chosen=null; filters=['','','']
}
resetFleet()
const dims=['云平台','ACM 集群集','环境','业务线','我的分组']
function attrs(c){
 return [['阿里云公有云','Apsara 专有云','AWS'][c.cloud],c.set,['生产','预发布','开发'][c.env],['零售','支付','平台'][c.team],model.fleetGroups[c.uid]?.label||'未分组']
}
function topology(){
 const hubs=readTopology(model.demoFleet,isolated),rows=hubs.flatMap(h=>h.rows)
 const candidates=rows.filter(c=>!c.reasons.length&&filters.every((v,i)=>!v||attrs(c)[i+1]===v))
 if(!chosen)chosen=new Set(candidates.map(c=>c.uid))
 const picks=candidates.filter(c=>chosen.has(c.uid))
 return {hubs,rows,candidates,picks}
}
function fleet(){
 const {hubs,rows,candidates,picks}=topology()
 const can=model.permissions.includes('plan-deployment')
 function card(c){
   const pick=picks.includes(c),ok=candidates.includes(c),v=attrs(c)
   return '<div class="cluster '+(pick?'chosen':'')+'"><div class="space"><label class="row"><input type="checkbox" data-pick="'+esc(c.uid)+'" '+(pick?'checked ':'')+(ok?'':'disabled')+'><b>'+esc(c.name)+'</b></label>'+
   '<span class="chip '+['ok','err','hold'][c.state]+'"><i class="dot"></i>'+['可用','离线','数据过期'][c.state]+'</span></div><div class="meta">'+esc(v[axis?0:1])+' · '+v[2]+' · '+(c.workers??'—')+' Worker</div>'+
   '<div class="hint '+(pick?'yes':'no')+'">'+(pick?'✓ 已选为向导目标':esc(c.reasons[0]||(ok?'可选目标':'不符合筛选')))+icon('server',14)+'</div></div>'
 }
 function domain(h){
   const groups=[...new Set(h.rows.map(c=>attrs(c)[axis]))]
   return '<div class="domain"><div class="hub">'+icon('hub',24)+'<div><b>ACM · '+esc(h.id)+'</b><small>'+h.rows.length+' 个集群 · 模拟管理域</small></div></div><div class="trunk"></div><div class="branches" style="--n:'+Math.min(3,groups.length)+'">'+groups.map((g,i)=>{
     const items=h.rows.filter(c=>attrs(c)[axis]===g)
     return '<div class="branch"><div class="bucket" style="--tone:'+['#2262b6','#097c72','#8156ab'][i%3]+'"><div class="space group"><b>'+icon(g.includes('Apsara')?'office':'cloud')+' '+esc(g)+'</b><span class="n">'+items.length+'</span></div>'+items.map(card).join('')+'</div></div>'
   }).join('')+'</div></div>'
 }
 return '<div class="panel flush"><div class="space linebar"><div class="seg">'+dims.map((d,i)=>'<button data-axis="'+i+'" aria-pressed="'+(axis===i)+'">'+d+'</button>').join('')+'</div><select id="hubMode" aria-label="样例管理域"><option>共享 Hub</option><option '+(isolated?'selected':'')+'>独立 Hub</option></select></div>'+
 '<div class="board">'+hubs.map(domain).join('')+'</div><div class="linebar"><div class="space"><b>目标选择 · retail-demo</b><button class="link" data-all>选中全部候选</button></div><div class="filters">'+filters.map((v,i)=>'<label>'+dims[i+1]+'<select data-filter="'+i+'"><option value="">全部</option>'+[...new Set(rows.map(c=>attrs(c)[i+1]))].map(t=>'<option '+(v===t?'selected':'')+'>'+esc(t)+'</option>').join('')+'</select></label>').join('')+'</div><div class="space"><small>'+picks.length+' 个已选 / '+candidates.length+' 个候选</small><button class="link" data-tab="groups">管理分组 →</button></div></div></div>'+
 '<p class="note topgap">样例仅预填模拟环境。AWS 仅展示。安装权限、库存、预算和版本由服务端复核。</p>'+
 '<section class="panel space topgap"><b>本项目已注册 '+model.registry.clusters.length+' 个集群</b><button data-tab="clusters">查看只读身份 →</button></section>'
}
function groups(){
 return '<section class="panel"><div class="space"><b>自定义视图 · 当前租户共享</b><button data-axis="4">按我的分组查看 →</button></div><p>为集群填写组名后逐行保存，清空后保存可移除分组，不修改 ACM 绑定或权限。</p>'+
 topology().rows.map(c=>'<label class="entry">'+esc(c.name)+' · '+esc(c.set)+'<input data-group="'+esc(c.uid)+'" maxlength="24" '+(model.permissions.includes('save-group')?'':'disabled')+' placeholder="未分组"  value="'+esc(model.fleetGroups[c.uid]?.label||'')+'">'+button('save-group','保存分组',c.uid)+'</label>').join('')+'</section>'
}
function snapshot(){
 return '<section class="panel"><h2>ACM 样例 · '+demoScope.asOf+'</h2>'+topology().rows.map(c=>'<div class="entry"><b>'+esc(c.name)+'</b>'+esc(c.hub+' / '+c.set+' · '+c.compliance+' · '+(c.reasons.join('、')||'决策匹配'))+'</div>').join('')+'</section>'
}
function runs(){
 const p=model.planning
 if(p.deployments.some(d=>['Running','Queued','Cancelling'].includes(d.phase)))setTimeout(()=>{if(tab==='runs'&&model?.planning===p&&!document.querySelector('article details[open]'))request()},2000)
 return '<section class="panel"><div class="space"><h2>六阶段安装进度</h2><button data-tab="queue">任务日志 →</button><button data-tab="reports">验收报告 →</button></div>'+(p.deployments.map(d=>runCard(d,p)).join('')||'暂无批次')+'</section>'
}
function reports(){
 const p=model.planning
 return '<section class="panel"><h2>安装回执 · 仅模拟验证</h2>'+(p.receipts.filter(r=>r.receipt.deployment).map(({receipt:r,digest,proof})=>'<div class="entry"><div><b>'+esc(r.execution)+' · 第 '+r.attempt+' 次</b><p>'+esc(r.outcome)+' · '+esc(r.verdict)+' · '+esc(r.finished)+'</p></div>'+(proof?'<button data-download="receipt" data-id="'+esc(digest)+'">下载签名回执</button>':'无签名')+'</div>').join('')||'暂无安装回执')+'</section>'+receiptsPanel()
}
function fleetHeader(){
 const {rows,picks}=topology()
 return '<div class="space title"><div><h1>多云集群拓扑</h1><p>ACM 资源样例 · '+rows.length+' 个集群，'+rows.filter(c=>!c.state).length+' 个可用</p></div><div class="row"><button data-tab="snapshot">查看 ACM 快照</button>'+
 (model.permissions.includes('plan-deployment')?'<button class="primary" data-config '+(!picks.length?'disabled':'')+'>配置安装计划 ('+picks.length+') →</button>':'<button data-tab="deploy">查看安装计划 →</button>')+'</div></div>'
}
document.addEventListener('change',({target:t})=>{
 if(!model||busy)return
 if(t.id==='hubMode'){isolated=!!t.selectedIndex;chosen=null}
 else if(t.dataset.filter!==undefined){filters[t.dataset.filter]=t.value;chosen=null}
 else if(t.dataset.pick){chosen[t.checked?'add':'delete'](t.dataset.pick)}
 else return
 render()
})
function fleetClick(b){
 if(b.dataset.axis!==undefined){axis=Number(b.dataset.axis);tab='fleet'}
 else if(b.hasAttribute('data-all'))chosen=null
 else if(b.hasAttribute('data-config')){
   const {picks}=topology()
   if(!picks.length||!model.permissions.includes('plan-deployment'))return true
   const targets=picks.map(c=>model.planning.wizard.defaults.find(x=>x.slot===c.name))
   if(targets.some(x=>!x)){notify('没有匹配的模拟环境');return true}
   if(editing&&!confirm('替换未提交的安装草稿？'))return true
   clearDeployment();newDraft({hubMode:'isolated',clusters:targets});tab='deploy'
 }else return false
 render();return true
}
