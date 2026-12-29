const paths={cloud:'M6 19a5 5 0 0 1-1-10 7 7 0 0 1 13 2 4 4 0 0 1 0 8Z',office:'M3 21h18M5 21V4h10v17m0-12h5v12M8 8h3m-3 4h3m-3 4h3',hub:'M9 3h6v6H9zM2 16h6v6H2zm14 0h6v6h-6zM12 9v4m-7 3v-3h14v3',server:'M3 3h18v7H3zm0 11h18v7H3zM7 6.5h1M7 17.5h1',disk:'M3 6c0-5 18-5 18 0s-18 5-18 0v12c0 5 18 5 18 0V6M3 12c0 5 18 5 18 0',check:'m5 12 4 4L20 5',code:'m8 6-6 6 6 6m8-12 6 6-6 6M14 3l-4 18',guard:'M12 2 3 6v5q0 7 9 11 9-4 9-11V6Z M8 12l3 3 5-6',box:'M12 2 3 7v10l9 5 9-5V7ZM3 7l9 5 9-5m-9 5v10',net:'M12 3v5m-8 4V8h16v4M2 13h5v7H2zm15 0h5v7h-5z',clock:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M12 6v6l4 2'}
const icon=(key,n=18)=>'<svg aria-hidden="true" width="'+n+'" height="'+n+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="'+paths[key]+'"/></svg>'
const sections=[
 ['日常运维中心',['diskGuard','磁盘容量','disk'],['overview','运维总览','box'],['health','平台健康','server'],['scanCenter','集群健康','hub'],['performanceCenter','性能分析','box'],['alertCenter','监控告警','guard'],['queue','任务与执行','clock']],
 ['ACM 管理中心',['fleet','多云拓扑','hub'],['groups','分组与交付范围','box'],['snapshot','快照与诊断','guard'],['clusters','集群注册与身份','server']],
 ['工程交付中心',['deploy','安装向导','server'],['runs','部署执行','clock'],['installState','安装状态','disk'],['reports','工程验收','guard'],['multi','应用交付','box'],['jobs','作业与发布','net']],
 ['平台管理中心',['cloudPage','云环境管理','cloud'],['security','身份安全','guard'],['baoDesk','安全保管','guard'],['planning','安装评估','guard'],['management','环境就绪','server'],['media','介质与双域镜像','disk'],['automation','自动化集成','code'],['platform','平台集成','hub'],['backups','备份与恢复','disk'],['quick','快速开始','code']]
]
const labels=Object.fromEntries(sections.flatMap(s=>s.slice(1)))
function navigation(){
 return '<div class="brand">'+icon('box',34)+'<div><b>AEVP</b><small>ENGINEERING</small></div></div><nav>'+
 sections.map(([name,...items])=>'<div class="cap">'+name+'</div>'+items.filter(([id])=>id==="diskGuard"?!!model.planning.diskGuard:['automation','installState','cloudPage'].includes(id)?model.role==='engineer':id==='baoDesk'?!!model.security&&!model.security.manage&&model.role==='engineer':id==='security'?!!model.security:!['alertCenter','performanceCenter'].includes(id)||(model.account==='north'&&model.role==='engineer')).map(([id,label,path])=>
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
   if(axis===4)groups.sort(groupOrder)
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
 return '<section id="groupCenter"></section><button class="link" data-axis="4">按我的分组查看 →</button>'
}
function verdict(c){
 return !c.reasons.length?0:c.cloud===2&&c.state===0&&c.compliance==='Compliant'?2:1
}
const dimensions=['集群可用性','策略合规性','交付就绪度','数据可信度','资源充足度','安全成熟度']
function evidence(c){
 return [
  c.state===2?null:c.state===0,
  c.compliance==='Unknown'?null:c.compliance==='Compliant',
  !c.reasons.includes('缺少有效绑定')&&!c.reasons.includes('无匹配决策'),
  c.state!==2,null,null
 ]
}
function radarPanel(rows,a,b,focus=2){
 const both=[rows[a],rows[b]].filter(Boolean)
 const values=both.map(evidence)
 const colors=['#1765da','#be570a']
 const point=(i,r)=>[235+Math.sin(i*Math.PI/3)*r,149-Math.cos(i*Math.PI/3)*r].map(Math.round)
 const axes=dimensions.map((_,i)=>i)
 const rings=[32,56,80,104].map(r=>'<polygon points="'+axes.map(i=>point(i,r)).join(' ')+'" fill="none" stroke="#d8e4f3"/>').join('')
 const spokes=axes.map(i=>'<line x1="235" y1="149" x2="'+point(i,104)[0]+'" y2="'+point(i,104)[1]+'" stroke="#c3d3e6"/>').join('')
 const plots=values.map((v,j)=>{
  // Keep unknown dimensions open. Only join adjacent, observed checks.
  const nodes=v.map((x,i)=>x===null?null:point(i,x?104:32))
  const path=nodes.map((p,i)=>p?((nodes[i-1]?'L':'M')+p):'').join('')
  return '<g stroke="'+colors[j]+'" stroke-width="'+(j?2.6:3.5)+'"><path d="'+path+'" fill="none" '+(j?'stroke-dasharray="6 4"':'')+'/>'+
   nodes.map(p=>!p?'':j?'<rect x="'+(p[0]-4)+'" y="'+(p[1]-4)+'" width="8" height="8" fill="white"/>':'<circle cx="'+p[0]+'" cy="'+p[1]+'" r="7" fill="white"/>').join('')+'</g>'
 }).join('')
 const field=axes.map(i=>{
  const [x,y]=point(i,132), side=i%3===0?'middle':i<3?'start':'end'
  return '<text x="'+x+'" y="'+(y+4)+'" text-anchor="'+side+'" font-size="14" font-weight="600" fill="'+(i===focus?'#165bc3':'#314761')+'">'+dimensions[i]+
    (values.every(v=>v[i]===null)?'<tspan x="'+x+'" dy="18" fill="#73849b" font-size="12">未评估</tspan>':'')+'</text>'
 }).join('')
 const picker=(name,index,other)=>'<label>'+name+'<select aria-label="'+name+'" data-compare="'+(name==='当前集群'?0:1)+'">'+
  (name==='对比集群'?'<option value="-1">不对比</option>':'')+rows.map((c,i)=>'<option value="'+i+'" '+(i===index?'selected':'')+(i===other?' disabled':'')+'>'+esc(c.name)+'</option>').join('')+'</select></label>'
 const advice=['数据有效后核对集群连接与可用条件。','核对 baseline 策略结果与违规项。','检查命名空间绑定和 storefront 决策。','核对集群 UID 和最近 5 分钟的观测。','缺少 CPU、内存与存储可用量和需求。','缺少权限审计、漏洞与加固检查记录。']
 const status=v=>v===null?'未评估':v?'通过':'未通过'
 return '<div class="space linebar"><b>六维能力对比</b><div class="comparePick">'+picker('当前集群',a,b)+picker('对比集群',b,a)+'</div></div>'+
 '<div class="compareBody"><div class="polar"><div>'+both.map((c,j)=>'<b class="series'+j+'">'+(j?'□ ':'● ')+esc(c.name)+'</b>').join('')+'</div>'+
 '<svg viewBox="0 0 470 302" role="img" aria-label="六维雷达图，检查结果见右侧维度列表">'+rings+spokes+plots+field+'</svg>'+
 '<small>外圈通过 · 内圈未通过 · 缺少证据时留空</small></div>'+
 '<div class="assessment"><b>工程评估结论</b>'+both.map((c,j)=>'<div class="finding"><b class="series'+j+'">'+esc(c.name)+'</b> · '+['模拟候选','排除','仅展示'][verdict(c)]+'　'+esc(c.reasons.join('、')||'符合本次模拟筛选条件')+'</div>').join('')+
 '<div class="dimensionList">'+dimensions.map((d,i)=>'<button data-dimension="'+i+'" aria-pressed="'+(i===focus)+'">'+d+values.map((v,j)=>'<span class="series'+j+'">'+status(v[i])+'</span>').join('')+'</button>').join('')+'</div>'+
 '<small aria-live="polite">'+dimensions[focus]+' · '+advice[focus]+'</small></div></div>'
}
function updateRadar(root,a,b,focus){
 const box=root.querySelector('.radarBox')
 box.innerHTML=radarPanel(topology().rows,a,b,focus)
 root.querySelectorAll('[data-index]').forEach(row=>{
  row.classList.toggle('primaryRow',+row.dataset.index===a)
  row.classList.toggle('compareRow',+row.dataset.index===b)
 })
}
function snapshot(){
 return '<div id="acmCenter">正在读取项目快照…</div><details><summary>原版快照评审</summary>'+legacySnapshot()+'</details>'
}
function legacySnapshot(){
 const {rows}=topology()
 const a=0,b=rows.findIndex((c,i)=>i!==a&&c.compliance==='NonCompliant')
 if(!rows.length)return '<div class="panel">暂无可评估的集群</div>'
 const labels=['候选','排除','仅展示']
 const mark=(ok,yes,no)=>'<span class="check '+(ok==null?'unknown':ok?'pass':'fail')+'"><i aria-hidden="true">'+(ok==null?'?':ok?'✓':'×')+'</i>'+(ok?yes:no)+'</span>'
 const totals=labels.map((_,i)=>rows.filter(c=>verdict(c)===i).length)
 const counts=[['集群总数',rows.length],['策略合规',rows.filter(c=>c.compliance==='Compliant').length],
  ['数据有效',rows.filter(c=>c.state!==2).length],['集群可用',rows.filter(c=>c.state===0).length]]
 function review(c){
  const v=verdict(c), stale=c.state===2, matched=!c.reasons.includes('无匹配决策')
  const age=(Date.parse(demoScope.asOf)-Date.parse(c.observedAt))/1000
  const freshness=!c.observedAt?'身份待核':age>demoScope.ttl?'已过期':'需复核'
  const hint=stale?'核对 Search 身份与观测时间':c.state===1?'检查集群连接':c.compliance!=='Compliant'?'核对基线策略':v===2?'AWS 仅供展示':v?'核对集群集与决策':'进入后续评估'
  const index=rows.indexOf(c)
  return '<tbody data-index="'+index+'" class="'+(index===a?'primaryRow':index===b?'compareRow':'')+'" data-verdict="'+v+'"><tr><th scope="row"><div class="clusterId"><span class="provider p'+c.cloud+'">'+icon(c.cloud===1?'office':'cloud',21)+'</span><div><button class="pickRadar" data-radar="'+index+'">'+esc(c.name)+'</button><small>'+esc(attrs(c)[0]+' · '+c.set)+'</small></div></div></th>'+
   '<td>'+mark(c.compliance==='Unknown'?null:c.compliance==='Compliant','合规',c.compliance==='Unknown'?'未知':'不合规')+'</td>'+
   '<td>'+mark(!stale,'有效',freshness)+'</td>'+
   '<td>'+mark(stale?null:c.state===0,'可用',stale?'未确认':'不可用')+'</td>'+
   '<td>'+mark(matched,'匹配','未匹配')+'</td>'+
   '<td><button class="verdict v'+v+'" data-review aria-expanded="false" aria-label="'+esc(c.name)+' · '+labels[v]+' · 评审详情">'+labels[v]+' <span aria-hidden="true">⌄</span></button></td></tr>'+
   '<tr hidden><td colspan="6" class="reviewMore"><b>'+esc(hint)+'</b> · '+esc(c.reasons.join('、')||'模拟条件匹配，仍需复核授权、容量和预算')+
   '<small>'+esc(c.hub+' · '+c.policy+' / '+c.compliance+' · Hub 采集 '+c.capturedAt+' · Search 观测 '+(c.observedAt||'未确认'))+'</small></td></tr></tbody>'
 }
 const overview='<div class="outcome"><div class="space"><b>交付候选</b><span>'+esc(demoScope.placement)+'</span></div>'+
  '<strong>'+totals[0]+'</strong> / '+rows.length+' 个集群<div class="segments" aria-hidden="true">'+
  rows.map(verdict).sort().map(i=>'<span class="tone'+i+'"></span>').join('')+'</div>'+
  labels.map((l,i)=>'<span class="legend"><i class="tone'+i+'"></i>'+l+' '+totals[i]+'</span>').join('')+'</div>'
 return '<section class="acmReview"><div class="metrics">'+overview+counts.map(([k,n],i)=>
  '<div class="stat"><div class="space">'+k+icon(['hub','guard','clock','server'][i],20)+'</div><strong>'+n+'</strong>'+
  '<small>'+(i?['', '未通过或未知','需复核','不可用或未确认'][i]+' '+(rows.length-n):'管理域 '+(isolated?'独立 Hub':'共享 Hub'))+'</small></div>').join('')+'</div>'+
  '<section class="panel flush radarBox">'+radarPanel(rows,a,b)+'</section>'+
  '<div class="panel flush"><div class="space linebar"><div><b>集群交付评审</b><small>离线样例 · '+esc(demoScope.asOf.replace('T',' ').replace('Z',' UTC'))+' · 有效窗口 '+demoScope.ttl/60+' 分钟</small></div>'+
  '<div class="seg">'+['全部',...labels].map((l,i)=>'<button data-review-filter="'+(i-1)+'" aria-pressed="'+(i===0)+'">'+l+' '+(i?totals[i-1]:rows.length)+'</button>').join('')+'</div></div>'+
  '<div class="tablewrap"><table aria-label="集群交付评审"><thead><tr>'+['集群','策略合规','数据有效','集群可用','决策匹配','评审意见'].map(t=>'<th scope="col">'+t+'</th>').join('')+'</tr></thead>'+
  rows.slice().sort((a,b)=>verdict(a)-verdict(b)).map(review).join('')+'</table></div>'+
  '<div class="linebar">点击评审意见查看原因与采集时间。候选仅用于模拟评估，不代表现场授权。</div></div></section>'
}
function runs(){
 const p=model.planning
 return '<section class="panel"><div class="space"><h2>六阶段安装进度</h2><button data-tab="installState">Pipeline 与状态 →</button><button data-tab="queue">任务日志 →</button><button data-tab="reports">工程验收 →</button></div>'+(p.deployments.map(d=>runCard(d,p)).join('')||'暂无批次')+'</section>'
}
function fleetHeader(){
 const {rows,picks}=topology()
 return '<div class="space title"><div><h1>多云拓扑</h1><p>ACM 资源样例 · '+rows.length+' 个集群，'+rows.filter(c=>!c.state).length+' 个可用</p></div><div class="row"><button data-tab="snapshot">查看快照与诊断</button>'+
 (model.permissions.includes('plan-deployment')?'<button class="primary" data-config '+(picks.length!==1?'disabled':'')+'>'+(picks.length===1?'配置单集群 →':'请选择一个安装目标')+'</button>':'<button data-tab="deploy">查看安装计划 →</button>')+'</div></div>'
}
document.addEventListener('change',({target:t})=>{
 if(!model||busy)return
 if(t.hasAttribute('data-compare')){
  const root=t.closest('.acmReview')
  updateRadar(root,...Array.from(root.querySelectorAll('[data-compare]'),s=>+s.value))
  root.querySelector('[data-compare="'+t.dataset.compare+'"]').focus({preventScroll:true})
  return
 }
 if(t.id==='hubMode'){isolated=!!t.selectedIndex;chosen=null}
 else if(t.dataset.filter!==undefined){filters[t.dataset.filter]=t.value;chosen=null}
 else if(t.dataset.pick){chosen[t.checked?'add':'delete'](t.dataset.pick)}
 else return
 render()
})
function fleetClick(b){
 if(b.matches('[data-radar],[data-dimension]')){
  const root=b.closest('.acmReview')
  const [a,other]=Array.from(root.querySelectorAll('[data-compare]'),s=>+s.value)
  if(b.hasAttribute('data-radar')){
   const i=+b.dataset.radar
   updateRadar(root,i,i===other?a:other)
   root.querySelector('.radarBox').scrollIntoView({block:'nearest'})
  }else{
   updateRadar(root,a,other,+b.dataset.dimension)
   root.querySelector('[data-dimension="'+b.dataset.dimension+'"]').focus({preventScroll:true})
  }
  return true
 }
 if(b.hasAttribute('data-review')){
  const detail=b.closest('tr').nextElementSibling
  detail.hidden=!detail.hidden
  b.setAttribute('aria-expanded',String(!detail.hidden))
  return true
 }
 if(b.hasAttribute('data-review-filter')){
  const root=b.closest('.acmReview'), value=b.dataset.reviewFilter
  root.querySelectorAll('[data-review-filter]').forEach(x=>x.setAttribute('aria-pressed',String(x===b)))
  root.querySelectorAll('tbody').forEach(x=>x.hidden=value!=='-1'&&x.dataset.verdict!==value)
  return true
 }
 if(b.dataset.axis!==undefined){axis=Number(b.dataset.axis);tab='fleet'}
 else if(b.hasAttribute('data-all'))chosen=null
 else if(b.hasAttribute('data-config')){
   const {picks}=topology()
   if(picks.length!==1||!model.permissions.includes('plan-deployment'))return true
   const targets=picks.map(c=>model.planning.wizard.defaults.find(x=>x.slot===c.name))
   if(targets.some(x=>!x)){notify('没有匹配的模拟环境');return true}
   if((editing||hasDraft())&&!confirm('替换未提交的安装草稿？'))return true
   clearDeployment();newDraft({hubMode:'isolated',clusters:targets});tab='deploy'
 }else return false
 render();return true
}

// Acceptance center. Only signed simulation records belong in this view.
const acceptanceChecks=[
 ['节点与 Operator','平台','节点清单、版本与 Operator 状态','核对 3 个控制节点和计划中的 Worker，确认节点就绪、Operator 可用。'],
 ['DNS、入口与身份','平台','域名解析、Route 访问与登录记录','从客户网络验证 API 与应用入口，并检查身份和授权范围。'],
 ['Worker 扩缩容','计算','扩容、就绪及缩容记录','核对扩容后的节点状态，缩容后对照初始数量和资源清单。'],
 ['外部 ECS 保护','计算','受保护实例前后摘要','比对集群管理范围之外的实例，操作前后的摘要应一致。'],
 ['CSI 云盘读写','存储','卷绑定、挂载与读写记录','验证动态供应和挂载，重新挂载后读取已写入的数据。'],
 ['快照恢复校验','存储','原始、改写与恢复数据校验和','恢复值应等于快照时的值，并与改写后的值不同。'],
 ['停用与卸载保护','治理','驱动保护与清理记录','核对保护规则和卸载结果，确认受保护数据未被误删。'],
 ['用量与资源残留','治理','账单、资源清单及残留报告','比对实际费用、资产归属及临时资源清理结果。'],
 ['双签释放','治理','独立复核与释放凭据','核实两方签名、末次检查点和用量释放记录。']
]
const acceptanceNotes=['核对授权、资源与工作目录','核对工具缓存和镜像准备流程','检查控制面安装任务编排','核对 CCM 与 CSI 配置','检查 Worker 接入计划','完成演练流程，现场证据仍待采集']
function reports(){
 const rows=model.planning.receipts.filter(x=>x.receipt.deployment?.length)
 return verifierTools()+'<div class="ac">'+(rows.length?'<select aria-label="部署批次" class="acpick" '+(rows.length===1?'hidden':'')+'>'+rows.map((x,i)=>'<option value="'+i+'">'+esc(x.receipt.execution)+' · 第 '+esc(x.receipt.attempt)+' 次</option>').join('')+'</select><div class="acbody">'+acceptanceView(rows[0],0)+'</div>':'<section class="panel">暂无安装回执，请先完成离线演练。</section>')+'<details class="acpanel"><summary>预检回执与关联证据 · 原向导</summary>'+receiptsPanel()+'</details></div>'
}
function acceptanceView(entry,index){
 const r=entry.receipt,t=r.deployment[index],p=model.planning
 const d=p.deployments.find(x=>x.id===r.execution&&x.frozen===r.frozen)
 const v=r.handoff?.find(x=>x.name===t.name)?.variables||{}
 const logs=(d?.logs||[]).filter(s=>s.includes(t.name+' · '))
 const metric=(i,k,n,sub)=>'<div><span>'+icon(i)+k+'</span><strong>'+esc(n)+'</strong><small>'+esc(sub)+'</small></div>'
 const money='¥'+(r.monthlyFen/100).toLocaleString('en-US',{minimumFractionDigits:2})
 const id=esc(r.execution)
 return `<section class="achero">
 <div class="acline"><div><div class="acover">OPENSHIFT　 /　离线演练</div><h2>${esc(t.name)}</h2>
 ${esc([v.region,v.openshift_version&&'OpenShift '+v.openshift_version,t.provider].filter(Boolean).join('　·　'))}</div>
 <div class="acactions"><button data-ac="trace">${icon('net')} 冻结计划</button><button data-ac="verify">${icon('guard')} 单独验签回执</button>
 ${entry.proof?`<button class="acprimary" data-download="receipt" data-id="${esc(entry.digest)}">↓　下载签名回执</button>`:''}</div></div>
 ${r.deployment.length>1?'<select aria-label="目标集群" class="actarget">'+r.deployment.map((x,i)=>'<option '+(index===i?'selected':'')+' value="'+i+'">'+esc(x.name)+'</option>').join('')+'</select>':''}
 <div class="acmetrics">${metric('check','部署阶段',t.completed+' / 6',t.state==='Succeeded'?'模拟通过':t.state)}
 ${metric('guard','本页签名验证',entry.proof?'待验签':'无签名','浏览器本地核对')}
 ${metric('server','现场验收','0 / 9','未实测 · NOT_TESTED')}
 ${metric('disk','批次模拟预算',money,'720 小时估算')}</div></section>
 ${acSummary(entry,index,p)}
 <section class="acpanel"><div class="acline"><h2>部署时间线</h2><small>第 ${esc(r.attempt)} 次　·　${esc(r.finished.slice(0,19).replace('T',' '))} UTC</small></div>
 <div class="acsteps">${p.wizard.stages.map((s,i)=>`<button data-ac="stage" data-index="${i}" aria-pressed="${i===0}"><i>${i<t.completed?'✓':i+1}</i>${esc(s)}<small>${esc(logs.find(l=>l.endsWith((i+1)+'/6'))?.slice(0,8)||'—')}</small></button>`).join('')}</div>
 <div class="acnote" aria-live="polite">01　${acceptanceNotes[0]}</div></section>
 <section class="acpanel"><div class="acline"><h2>工程验收矩阵</h2><div class="acfilters">${['全部','平台','计算','存储','治理'].map((s,i)=>`<button data-ac="filter" aria-pressed="${!i}">${s}</button>`).join('')}</div></div>
 <p>九项现场证据待核对。展开项目查看验收要求。</p>
 <div class="acrow acheading"><span>验收项目</span><span>所需证据</span><span>现场结论</span></div>
 ${acceptanceChecks.map(([name,group,proof,help],i)=>`<details data-group="${group}"><summary class="acrow"><b><em>0${i+1}</em>${name}</b><span>${proof}</span><span>○　未实测</span></summary><div class="acnote">${help}</div></details>`).join('')}</section>
 <dialog class="acdialog"><form method="dialog"><button>关闭</button></form><h2>独立验签</h2>
 <p>选择原始回执与从可信渠道取得的同租户 Ed25519 公钥。文件仅在本机浏览器读取。</p>
 <label>签名回执 JSON<input type="file" accept=".json"></label><label>可信公钥 PEM<input type="file" accept=".pem"></label>
 <button class="primary" data-ac="check">验证签名与批次</button><p role="status"></p>
 <small>本页核对签名、摘要、批次与尝试次数。独立审计仍需用 Ansible 对照审批记录。验签不会改变现场结论。</small></dialog>`
}
function acCanonical(v){
 if(Array.isArray(v))return '['+v.map(acCanonical).join(',')+']'
 if(v&&typeof v==='object')return '{'+Object.keys(v).sort().map(k=>acCanonical(k)+':'+acCanonical(v[k])).join(',')+'}'
 return JSON.stringify(v).replace(/[\u007f-\uffff]/g,c=>'\\u'+c.charCodeAt(0).toString(16).padStart(4,'0'))
}
async function acVerify(box,entry){
 const [a,b]=Array.from(box.querySelectorAll('input'),e=>e.files[0])
 const status=box.querySelector('[role=status]'),metric=box.closest('.acbody').querySelectorAll('.acmetrics strong')[1]
 if(!a||!b){status.textContent='请选择两个文件';return}
 const decode=s=>Uint8Array.from(atob(s),x=>x.charCodeAt(0))
 try{
  if(a.size>524288||b.size>4096||!crypto.subtle)throw Error()
  const x=JSON.parse(await a.text()),r=x.receipt,e=entry.receipt
  const data=new TextEncoder().encode(acCanonical(r))
  const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',data)),v=>v.toString(16).padStart(2,'0')).join('')
  const key=await crypto.subtle.importKey('spki',decode((await b.text()).replace(/-----[^-]+-----|\s/g,'')),'Ed25519',false,['verify'])
  if(hash!==entry.digest||x.digest!==hash||r.execution!==e.execution||r.frozen!==e.frozen||r.attempt!==e.attempt||!await crypto.subtle.verify('Ed25519',key,decode(x.proof),data))throw Error()
  status.textContent='✓ 签名有效，回执摘要、冻结摘要、批次和次数一致。'
  metric.textContent='验证通过'
 }catch{metric.textContent='未通过';status.textContent='未通过。请核对原件、公钥、批次和浏览器 Ed25519 支持，或使用 Ansible 复核。'}
}
function acEntry(root){
 return model.planning.receipts.filter(x=>x.receipt.deployment?.length)[root.querySelector('.acpick').selectedIndex]
}
document.addEventListener('change',e=>{
 const root=e.target.closest('.ac')
 if(!root)return
 if(e.target.matches('.acpick,.actarget'))root.querySelector('.acbody').innerHTML=acceptanceView(acEntry(root),e.target.matches('.actarget')?+e.target.value:0)
 if(e.target.matches('.acdialog input[type=file]')){e.target.closest('dialog').querySelector('[role=status]').textContent='';root.querySelectorAll('.acmetrics strong')[1].textContent='待验签'}
})
document.addEventListener('click',e=>{
 const b=e.target.closest('[data-ac]')
 if(!b)return
 const root=b.closest('.ac'),action=b.dataset.ac
 if(action==='trace'){
  const detail=root.querySelector('.cmpdetail')
  detail.open=true;detail.scrollIntoView({block:'start'})
 }
 if(action==='archive')return acArchive(root)
 if(action==='verify')root.querySelector('dialog').showModal()
 if(action==='check')return acVerify(b.closest('dialog'),acEntry(root))
 if(action==='stage'||action==='filter'){
  for(const el of b.parentNode.children)el.setAttribute('aria-pressed',String(el===b))
  if(action==='stage')root.querySelector('.acnote').textContent='0'+(+b.dataset.index+1)+'　'+acceptanceNotes[b.dataset.index]
  else root.querySelectorAll('[data-group]').forEach(d=>d.hidden=b.textContent!=='全部'&&d.dataset.group!==b.textContent)
 }
})

function acCompare(entry,index,p){
 const r=entry.receipt,t=r.deployment[index]
 const unique=(list,match)=>{const found=(list||[]).filter(match);return found.length===1?found[0]:null}
 const review=unique(p.reviews,x=>x.digest===r.frozen&&x.state==='Approved')
 const doc=review?.manifest
 const plan=unique(doc?.result?.deployment?.items,x=>x.name===t.name)
 const run=unique(p.deployments,x=>x.id===r.execution&&x.frozen===r.frozen)
 const actual=unique(run?.targets,x=>x.name===t.name)
 const v=unique(r.handoff,x=>x.name===t.name)?.variables
 const workers=Number.isInteger(v?.worker_zone_count)&&Number.isInteger(v?.replicas_per_zone)?v.worker_zone_count*v.replicas_per_zone:null
 const fields=[
 ['执行器',plan?.route?.executor,actual?.provider,'执行记录'],
 ['部署对象',plan?.name,actual?.name,'执行记录'],
 ['OpenShift',plan?.version,v?.openshift_version],
 ['地域',plan?.region,v?.region],
 ['安装方式',plan?.method,v?.installation_method],
 ['Worker 数量',plan?.workers,workers],
 ['VPC 网段',plan?.vpc,v?.vpc_cidr],
 ['CCM',plan?.ccm,v?.ccm_enabled],
 ['CSI 云盘',plan?.driver?.spec?.disk?.enabled,v?.csi_disk_enabled],
 ['NAS',plan?.driver?.spec?.nas?.enabled,v?.csi_nas_enabled],
 ['批次预算',doc?.result?.monthlyFen,run?.monthlyFen,'执行记录']]
 const rows=fields.map(([field,a,b,source='回执参数'])=>({field,a:a??null,b:b??null,source,result:a==null||b==null?'未核实':a===b?'一致':'差异'}))
 const linked=!!(plan&&actual&&t.intent&&actual.intent===t.intent&&actual.completed===t.completed&&actual.provider===t.provider&&actual.state===t.state)
 return {rows,linked,review,run,actual}
}
function acSummary(entry,index,p){
 const {rows,linked,review}=acCompare(entry,index,p),r=entry.receipt
 const same=rows.filter(x=>x.result==='一致').length,diff=rows.filter(x=>x.result==='差异').length,unknown=rows.length-same-diff
 const val=(v,field)=>field==='批次预算'&&Number.isInteger(v)?'¥'+(v/100).toLocaleString('en-US',{minimumFractionDigits:2}):v==null?'—':typeof v==='boolean'?v?'启用':'停用':esc(v)
 return `<section class="acpanel compare09">
 <div class="acline"><h2>配置一致性 <small>　冻结计划与执行记录</small></h2><button data-ac="archive" class="primary">${icon('box')} 导出工程交付归档包</button></div>
 <div class="cmpstats"><b>✓　${same} 项一致</b><b>≠　${diff} 项差异</b><b>？　${unknown} 项未核实</b><span>${linked?'✓　批次与执行目标匹配':'⚠　批次或目标待复核'}</span></div>
 <div class="cmpbar">${rows.map(x=>'<i class="s'+x.result+'"></i>').join('')}</div>
 <p>执行记录提供对象、执行器和预算。其余参数来自回执中的交付配置，未采集现场值。</p>
 <details class="cmpdetail"><summary>逐项核对配置　·　${rows.length} 项</summary>
 <div class="acline"><small>Worker 数量按可用区数 × 每区副本数计算</small><label><input type="checkbox" class="onlydiff"> 只看差异与未核实</label></div>
 <div class="cmptable"><table><thead><tr><th>配置项</th><th>冻结计划</th><th>执行侧记录</th><th>来源</th><th>结论</th></tr></thead><tbody>
 ${rows.map(x=>`<tr class="s${x.result}"><td>${esc(x.field)}</td><td>${val(x.a,x.field)}</td><td>${val(x.b,x.field)}</td><td>${x.source}</td><td><b>${x.result}</b></td></tr>`).join('')}
 </tbody></table></div>${same===rows.length?'<p class="cmpempty">没有差异或未核实项。</p>':''}</details>
 <details class="cmpaudit"><summary>高级审计信息</summary><p>执行批次 ${esc(r.execution)} · 第 ${esc(r.attempt)} 次 · ${review?"已批准":"未找到审批记录"}</p>冻结摘要<code>${esc(r.frozen)}</code>回执摘要<code>${esc(entry.digest)}</code>执行目标摘要<code>${val(r.deployment[index].intent)}</code>Ed25519 · SHA-256</details>
 <small>${typeof entry.proof==="string"?"六份文件均受签名清单保护，含冻结配置，请限制分发。":"预览包仅含样例，不含签名原件。"}</small><p class="packstatus" role="status"></p></section>`
}
// Store UTF-8 JSON entries in a ZIP without compression. No external library or network.
function acZip(files){
 const enc=new TextEncoder(),parts=[],directory=[]
 const word=(n,len=2)=>Array.from({length:len},(_,i)=>n>>>(i*8)&255)
 let offset=0
 for(const [name,obj] of Object.entries(files)){
  const path=enc.encode(name),data=enc.encode(JSON.stringify(obj,null,2))
  let crc=-1
  for(const byte of data){crc^=byte;for(let i=0;i<8;i++)crc=(crc>>>1)^((crc&1)?0xedb88320:0)}
  const common=[20,0,0,0,0,0,0,0,33,0,...word(~crc,4),...word(data.length,4),...word(data.length,4),...word(path.length),0,0]
  const header=new Uint8Array([80,75,3,4,...common,...path])
  parts.push(header,data)
  directory.push(new Uint8Array([80,75,1,2,20,0,...common,...Array(10).fill(0),...word(offset,4),...path]))
  offset+=header.length+data.length
 }
 const count=word(directory.length)
 return new Blob([...parts,...directory,new Uint8Array([80,75,5,6,0,0,0,0,...count,...count,...word(directory.reduce((n,d)=>n+d.length,0),4),...word(offset,4),0,0])],{type:'application/zip'})
}
async function acArchive(root){
 const entry=acEntry(root),r=entry.receipt,index=root.querySelector('.actarget')?.selectedIndex||0
 const {rows,linked,review,actual}=acCompare(entry,index,model.planning)
 const preview=!entry.proof||typeof entry.proof!=='string'
 if(!preview){
  const status=root.querySelector('.packstatus')
  status.textContent='正在核对原始回执并签署文件清单…'
  try{
   const response=await fetch('/api/v1/engineering/'+encodeURIComponent(r.execution)+'/'+r.attempt+'/'+index+'.zip',{headers:sso?{}:{Authorization:'Bearer '+key}})
   if(!response.ok||!response.headers.get('content-type')?.startsWith('application/zip'))throw Error()
   const a=document.createElement('a')
   a.href=URL.createObjectURL(await response.blob())
   a.download='AEVP-'+r.execution+'-'+r.attempt+'-'+index+'-v2.zip'
   a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000)
   status.textContent='已请求下载签名归档，请使用新版验签工具核对六份文件。'
  }catch{status.textContent='签名归档导出失败。请检查登录、原始回执及审批记录。未生成替代包。'}
  return
 }
 const files={'summary.json':{scope:'预览样例，未包含原件',verdict:'NOT_TESTED',execution:r.execution,attempt:r.attempt,target:r.deployment[index].name,linked,verification:root.querySelectorAll('.acmetrics strong')[1].textContent,generated:new Date().toISOString(),note:'未签名预览，不能作为验签证据。'},
 'comparison.json':rows,'checks.json':acceptanceChecks.map(([name,group,evidence,requirement])=>({name,group,evidence,requirement,state:'NOT_TESTED'})),
 'execution.json':actual??null,'frozen.json':review?{manifest:review.manifest,author:review.author,digest:review.digest,state:review.state,decided:review.decided}:null}
 const a=document.createElement('a')
 a.href=URL.createObjectURL(acZip(files));a.download='PREVIEW-'+r.execution+'-'+r.attempt+'-'+index+'.zip'
 a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000)
 root.querySelector('.packstatus').textContent='已导出预览包，含样例配置，不含签名原件。'
}

function mountACM(){
 const host=document.getElementById('acmCenter')
 if(!host)return
 const root=host.attachShadow({mode:'open'}),mode=isolated?'isolated':'shared',account=model.account
 const url='/api/v1/acm-review/'+mode
 let saving=false,pack,db,base,names,target,sel,a,b,page=0,filter=-1,diff=false,hist=0
 async function api(data,zip=false){
  const res=await fetch(url+(zip?'.zip':''),{method:data?'POST':'GET',cache:'no-store',headers:{...(sso?{}:{Authorization:'Bearer '+key}),'Content-Type':'application/json'},body:data?JSON.stringify(data):undefined})
  if(!res.ok)throw Error(res.status===409?'状态已变化或维护中，请刷新核对。':res.status===401?'请核对登录会话。':'服务不可用，请刷新确认。')
  return zip?res.blob():res.json()
 }
 async function advance(){
  if(saving||model.role!=='engineer')return
  const n=db.n%6+1
  if(n===4&&!root.querySelector('#confirm')?.checked)return
  saving=true
  root.querySelector('#next').disabled=true
  try{
   db=await api({revision:db.revision,scene:db.scene,n,confirmed:n===4})
   hist=0;render()
  }catch(e){notify('演练进度未确认，请刷新后核对。'+e.message)}
  finally{saving=false}
 }
 async function downloadSigned(){
  try{
   const blob=await api(null,true)
   if(!host.isConnected)return
   const link=document.createElement('a')
   link.href=URL.createObjectURL(blob)
   link.download=account+'-ACM-'+mode+'-signed.zip'
   link.click();setTimeout(()=>URL.revokeObjectURL(link.href),60000)
  }catch(e){notify(e.message)}
 }
 function assess(f=-1){return pack.cases[f+1]}
 root.addEventListener('click',e=>{
  const act=e.target.closest('[data-act]')?.dataset.act
  if(!act||saving)return
  const i=Number(act.match(/-?\d+/)?.[0])
  if(act.startsWith('go('))return go(i)
  if(act.startsWith('openRow('))return openRow(act.includes('target')?target:i,Number(act.at(-2)))
  if(act.startsWith('filter='))filter=i
  if(act.startsWith('sel='))sel=i
  if(act.startsWith('hist='))hist=i
  if(act.startsWith('diff='))diff=!diff
  if(act.startsWith('db.scene=')){db.scene=i;db.n=0}
  if(act==='exitDrill()')return exitDrill()
  if(act==='advance()')return advance()
  if(act==='signed')return downloadSigned()
  if(act==='verify')return launchVerifier('open')
  if(act.startsWith('download('))return download(act.includes('json')?'json':'html')
  render()
 })
 root.addEventListener('change',e=>{
  const el=e.target
  if(el.id==='confirm'){root.querySelector('#next').disabled=!el.checked||model.role!=='engineer';return}
  if(el.dataset.pick==='a')a=+el.value
  if(el.dataset.pick==='b')b=+el.value
  if(el.dataset.pick==='sel')sel=+el.value
  render()
 })
const tabs=['评审总览','异常诊断','调度决策','能力对比','快照历史','离线演练','评审报告'], faults=['集群离线','Search 数据过期','UID 不匹配','策略违规','绑定缺失','标签不匹配','Hub 失联'],steps=['注入故障','查看诊断','核对影响','模拟恢复','重新评审','验证结果'],dims=['集群可用性','策略合规性','交付就绪度','数据可信度','资源充足度','安全成熟度']
const tag=(s,k='')=>'<span class="tag '+k+'">'+s+'</span>',btn=(s,act,cl='',extra='')=>'<button class="'+cl+'" data-act="'+act+'" '+extra+'>'+s+'</button>',card=s=>'<section>'+s+'</section>',line=(x,y)=>'<div class="line row"><b>'+x+'</b>'+y+'</div>',table=(heads,rows)=>'<table><thead><tr>'+heads.map(x=>'<th>'+x+'</th>').join('')+'</tr></thead><tbody>'+rows.map(x=>'<tr>'+x.map(v=>'<td>'+v+'</td>').join('')+'</tr>').join('')+'</tbody></table>',pick=(id,i)=>'<select aria-label="'+id+'" data-pick="'+id+'">'+names.map((x,j)=>'<option value="'+j+'" '+(i===j?'selected':'')+'>'+x+'</option>').join('')+'</select>',pass=x=>x==null?tag('未评估'):x?tag('通过','g'):tag('未通过','r')
const vnames=['候选','排除','仅展示'],ver=x=>tag(vnames[x.verdict],['g','r',''][x.verdict]),health=x=>x.ev[0]==null?tag('未确认','w'):x.ev[0]?tag('可用','g'):tag('不可用','r'),ageTag=x=>x.down?tag('失联'):!x.uid?tag('身份异常','r'):tag(x.age/60+' 分钟',x.age>300?'w':'g')
let rows
function snapshot(r){return r.map(x=>({cluster:x.name,hub:x.hub,sourceObserved:x.observedAt,uidMatch:x.uid,ageSeconds:x.age,policy:x.down?'未知':x.compliance,chain:x.down?null:x.chain,dimensions:Object.fromEntries(dims.map((d,i)=>[d,x.ev[i]])),result:vnames[x.verdict],reasons:x.reasons}))}
function matrix(r){
 return table(['集群 / 集群集','可用性','策略','观测年龄','绑定','调度匹配','评审','详情'],r.map(x=>[btn(x.name,'openRow('+names.indexOf(x.name)+',1)','link')+'<small>'+x.set+'</small>',health(x),pass(x.ev[1]),ageTag(x),pass(x.down?null:x.bound),pass(x.down?null:x.chain.slice(1).every(t=>t[2])),ver(x),btn('追溯 →','openRow('+names.indexOf(x.name)+',2)','link')]))
}
function openRow(i,j){sel=i;go(j)}
let paused=true;function exitDrill(){paused=true;go(0)} function go(i){if(i===5)paused=false;if(i===0)paused=true;page=i;render()}
function overview(){
 return card('<div class=line><h2>集群交付评审</h2><div class=chips>'+['全部',...vnames].map((v,i)=>btn(v+' '+rows.filter(x=>!i||x.verdict===i-1).length,'filter='+(i-1)+';render()',filter===i-1?'on':'')).join('')+'</div></div>'+matrix(rows.filter(x=>filter===-1||x.verdict===filter))+'<small>点击集群名查看诊断 · 观测有效窗口 5 分钟 · 候选仍需核对权限、容量和预算</small>')
}
function advice(x){
 return x.down?'先恢复 Hub 通信，重新采集所有集群，复核缓存决策。':!x.uid?'按 ManagedCluster UID 重新关联 Search，禁止复用旧身份。':x.age>300?'先检查 Search 采集与更新时间。恢复后还需复核绑定和调度范围。':x.state===1?'检查 Available 条件、Agent 心跳、Hub 通信与证书，现有样例无法确定离线根因。':!x.ev[1]?'核查 baseline 违规项。inform 只报告，整改后重新评估策略和调度。':x.cloud===2?'AWS 在本项目中仅展示，不执行交付。':!x.bound?'核对 retail-demo 的集群集绑定及 Bound 条件。':!x.ev[2]?'核对标签与 Placement 约束，重新获取决策。':'模拟筛选通过，资源与安全证据仍缺失。'
}
function diagnostic(x){
 return '<h2>'+x.name+'　'+ver(x)+'</h2><div class=note>'+advice(x)+'</div>'+line('Hub 采集',x.down?'失联 · 缓存不可用':x.capturedAt)+line('Search 时间',x.observedAt||'身份未匹配')+line('观测年龄 / 窗口',x.down||!x.uid?'无法确认':x.age+' / 300 秒')+line('UID 一致',pass(x.down?null:x.uid))+line('集群状态',health(x))+line('baseline · inform',x.down?'未知':x.compliance)+'<p>'+x.reasons.join(' · ')+'</p>'
}
function inspect(){
 return '<div class=split>'+card('<h2>诊断对象</h2>'+rows.map((x,i)=>line(btn(x.name,'sel='+i+';render()',sel===i?'on':'link'),'<span>'+health(x)+'　'+ageTag(x)+'　'+ver(x)+'</span>')).join(''))+card(diagnostic(rows[sel])+btn('查看调度决策','go(2)','on'))+'</div>'
}
function placement(){
 const x=rows[sel]
 return card('<div class=line><h2>retail-demo / storefront</h2>'+pick('sel',sel)+'</div><p>管理域 · '+x.hub+'　'+ver(x)+'</p>'+table(['检查项','实际值 / 要求或决策记录','核对结果'],x.chain.map(t=>[t[0],t[1],pass(x.down?null:t[2])]))+'<div class=note>'+(x.down?'仅显示失联前缓存。':x.reasons.join(' · ')||'绑定、标签、决策及评审条件通过。')+'</div><small>样例保留原决策记录。模拟变更后会重新核对条件，不调用调度控制器。</small>')
}
function compare(){
 const x=rows[a],y=rows[b],same=x.ev.every((v,i)=>v===y.ev[i]),point=(i,r)=>[210+Math.sin(i*Math.PI/3)*r,165-Math.cos(i*Math.PI/3)*r]
 const poly=(r)=>'<polygon points="'+dims.map((_,i)=>point(i,r)).join(' ')+'" fill="none" stroke="#cfdeee"/>'
 let svg='<svg viewBox="0 0 420 340">'+[36,72,109].map(poly).join('')
 dims.forEach((d,i)=>{let [u,v]=point(i,144);svg+='<line x1="210" y1="165" x2="'+u+'" y2="'+v+'" stroke="#dbe6f3"/><text x="'+u+'" y="'+v+'" text-anchor="middle" fill="#34516b" font-size="13">'+d+'</text>'})
 ;[x,y].forEach((z,j)=>{let color=j?'#c55d08':'#175bd8',prev
 z.ev.forEach((v,i)=>{if(v==null){prev=null;return}let [u,w]=point(i,v?109:36);if(prev)svg+='<line x1="'+prev[0]+'" y1="'+prev[1]+'" x2="'+u+'" y2="'+w+'" stroke="'+color+'" stroke-width="3" stroke-dasharray="'+(j?'5 4':'none')+'"/>';svg+='<circle cx="'+u+'" cy="'+w+'" r="'+(j?4:8)+'" fill="white" stroke="'+color+'" stroke-width="3"/>';prev=[u,w]})})
 return card('<div class=line><h2>六维能力对比</h2><div>当前 '+pick('a',a)+'　对比 '+pick('b',b)+' '+btn('仅看差异','diff=!diff;render()',diff?'on':'')+'</div></div><div class=split><div>'+svg+'</svg><center>'+tag(x.name,'b')+' '+tag(y.name,'w')+'　外圈通过 · 内圈未通过 · 缺证留空</center></div><div>'+table(['维度',... [x,y].map(z=>z.name+' '+z.ev.filter(v=>v!=null).length+'/6')],dims.flatMap((d,i)=>diff&&x.ev[i]===y.ev[i]?[]:[[d,...[x,y].map(z=>i===0?health(z):pass(z.ev[i]))]]))+'<div class=note>'+(same?'维度结果相同。':'存在差异，请对照诊断证据。')+'资源充足度与安全成熟度缺少证据。</div></div></div>')
}
const current=()=>!paused&&db.n>0&&db.n<4?db.scene:-1
function impact(i){
 const r=assess(i)
 return r.filter((x,k)=>JSON.stringify(x.ev)!==JSON.stringify(base[k].ev)).map(x=>x.name).join('、')
}
function drill(){
 const i=db.scene,n=db.n,locked=n>0&&n<6
 return card('<div class=line><h2>故障演练　'+tag(n+'/6',n===6?'g':'b')+'</h2>'+btn('退出演练','exitDrill()')+'</div><div class=chips>'+faults.map((x,k)=>btn('0'+(k+1)+' '+x,'db.scene='+k+';db.n=0;render()',i===k?'on':'',locked?'disabled':'')).join('')+'</div><div class=note>只修改离线副本 · 目标 '+(i===6?'hub-main':i===4?'commerce 绑定':'public-lab')+' · 诊断、调度、对比联动 · 总览保持基线 · 服务端保存进度</div><div class=line>'+steps.map((s,k)=>'<div class="step '+(k<n?'done':k===n?'now':'')+'">'+(k<n?'✓ ':k+1+' ')+s+'</div>').join('')+'</div>')+
 '<div class=split>'+card('<h2>'+faults[i]+'</h2>'+line('本轮状态',!n?'未注入':n<4?'故障已注入':n===6?'已验证恢复':'已恢复样例，待复核')+(n>=2?'<p>'+advice(assess(i)[target])+'</p>':'')+(n>=3?line('影响范围',impact(i)):'')+(n>=5?'<div class=note>复算后候选 '+rows.filter(x=>!x.verdict).length+' / 6 · '+(n===6?'六个集群均与原快照一致':'等待逐项核对')+'</div>':'')+(n===3?'<p><label><input type=checkbox id=confirm> 已核对影响，确认恢复模拟副本</label></p>':'')+'<p>'+btn(steps[n]||'新一轮演练','advance()','on','id=next '+(n===3||model.role!=='engineer'?'disabled':''))+'</p>'+btn('追溯目标决策','openRow(target,2)','link')+'　'+btn('查看演练历史','go(4)','link'))+card(diagnostic(rows[target]))+'</div>'
}
function history(){
 const list=[...db.events,null],e=list[hist],r=assess(e?.f??-1)
 return '<div class=split>'+card('<h2>服务端快照历史</h2><small>项目离线演练记录 · 时间为本机时间</small><div style="max-height:420px;overflow:auto">'+list.map((v,k)=>line(btn(v?faults[v.scene]+' · '+steps[v.n-1]:'原始快照','hist='+k+';render()',k===hist?'on':'link'),v?new Date(v.time).toLocaleString():'固定回放')).join('')+'</div>')+card('<h2>与原始快照对比</h2><p>'+(e?faults[e.scene]+' / '+steps[e.n-1]:'原始快照')+'</p>'+r.map((x,i)=>line(x.hub+' / '+x.name,ver(base[i])+' → '+ver(x))).join('')+'<p>'+(e?.f>=0?'维度变化 · '+impact(e.f):'与基线一致')+'</p>')+'</div>'
}
function report(){
 return {project:account,domain:mode,mode:'offline',scope:demoScope,exportedAt:new Date().toISOString(),baseline:snapshot(base),history:db.events.map(e=>({...e,scenario:faults[e.scene],step:steps[e.n-1],review:snapshot(assess(e.f))}))}
}
function download(ext){
 const d=report(),json=JSON.stringify(d,null,2),a=document.createElement('a')
 let body=ext==='json'?json:'<!doctype html><meta charset=utf-8><title>'+esc(account)+' ACM 离线评审</title><style>body{font:16px/1.6 system-ui;margin:5%;color:#123}td,th{padding:8px;border-bottom:1px solid #ddd;text-align:left}</style><h1>'+esc(account)+' · ACM 离线评审</h1><p>storefront · '+demoScope.asOf+' · 未签名 · 现场未实测</p>'+table(['集群','结论','依据'],base.map(x=>[x.name,vnames[x.verdict],x.reasons.join('、')||'模拟筛选通过']))+'<h2>演练事件</h2>'+table(['UTC','情景','阶段','候选数'],d.history.map(e=>[e.time,e.scenario,e.step,e.review.filter(x=>x.result==='候选').length]))+'<details><summary>完整数据</summary><pre>'+json.replaceAll('&','&amp;').replaceAll('<','&lt;')+'</pre></details>'
 a.href=URL.createObjectURL(new Blob([body],{type:ext==='json'?'application/json':'text/html'}));a.download=account+'-ACM-V2.'+ext;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000)
}
function reports(){return card('<h2>' +esc(account)+' · storefront 离线评审</h2><p>原始快照 6 个集群 · '+db.events.length+' 条服务端演练事件 · 包含每步判定、调度条件和排除原因</p><p>ZIP 由项目密钥签名。单独 JSON / HTML 未签名。现场未实测。报告不受列表筛选影响。</p>'+btn('下载签名评审包','signed','on')+' '+btn('打开验签工具','verify')+' '+btn('导出 JSON',"download('json')",'on')+' '+btn('导出 HTML',"download('html')"))+overview()}
function render(){
 if(!host.isConnected)return

 rows=[1,2,3,5].includes(page)?assess(current()):base
 const count=i=>rows.filter(x=>x.verdict===i).length,metric=i=>rows.filter(x=>x.ev[i]).length
 const stats=[['交付候选 · storefront',count(0)+' / 6','候选 '+count(0)+'　排除 '+count(1)+'　仅展示 '+count(2)],['集群总数',6,'' + (mode==='shared'?'管理域 · hub-main':'独立 Hub · 2 个管理域')+''],['策略合规',metric(1),'baseline · inform'],['数据有效',metric(3),'有效窗口 5 分钟'],['集群可用',metric(0),'不可用或未确认 '+(6-metric(0))]]
 root.querySelector('#app').innerHTML='<header><div><strong>快照回放</strong><span class=sub>' +esc(account)+'　/　retail-demo　·　固定回放 2026-10-20 10:00 UTC</span></div><div>'+tag([1,2,3,5].includes(page)&&current()>=0?'模拟故障中':'离线样例 · 现场未实测','w')+'　'+btn('导出报告 ↗','go(6)','on')+'</div></header><div class=stats>'+stats.map(([k,v,t],i)=>'<div class=card><b>'+k+'</b><strong>'+v+'</strong>'+(!i?'<div class=bar>'+['#46ddbd','#ff9386','#aec4dd'].map((c,j)=>'<i style="background:'+c+';flex:'+count(j)+'"></i>').join('')+'</div>':'')+'<small>'+t+'</small></div>').join('')+'</div><nav>'+tabs.map((t,i)=>btn(t,'go('+i+')',page===i?'active':'')).join('')+'</nav>'+[overview,inspect,placement,compare,history,drill,reports][page]()
}

 root.innerHTML='<style>*{box-sizing:border-box}:host{display:block;margin:0;background:#f3f6fa;color:#142e49;font:15px/1.65 system-ui,sans-serif}main{max-width:1350px;margin:auto;padding:10px 0}header,nav,.line{display:flex;align-items:center;gap:12px;flex-wrap:wrap}header,.line{justify-content:space-between}h1,h2,h3,p{margin:0 0 8px}h1{font-size:27px}h2{font-size:19px}h3{font-size:16px}small,.sub{color:#516d89;font-size:13px}button,select{font:inherit;color:inherit;background:white;border:1px solid #cad9ec;border-radius:8px;padding:8px 14px;cursor:pointer;font-weight:550}button:hover{border-color:#225bd6;color:#1252cb}.on,.on:hover{background:#1559d8;color:white;border-color:#1559d8}button:disabled{opacity:.45;cursor:default}nav{border-bottom:1px solid #d4dfef;gap:5px;margin:14px 0 20px}nav button{background:none;border:none;border-radius:0;padding:13px 15px;border-bottom:3px solid transparent}nav button.active{border-color:#1559d8;color:#1559d8}.stats,.split{display:grid;grid-template-columns:1.5fr repeat(4,1fr);gap:14px;margin-top:22px}.split{grid-template-columns:1.55fr 1fr;margin:0 0 16px}.card,section{background:white;border:1px solid #d5e0ee;border-radius:15px;padding:20px;min-width:0;overflow:auto}section{margin-bottom:16px}.split section{margin:0}.card strong{display:block;font-size:31px;line-height:1.5}.card:first-child{background:linear-gradient(120deg,#102c50,#11657c);color:white}.card:first-child small{color:#e2f6ff}.bar{height:7px;border-radius:8px;overflow:hidden;display:flex;margin:8px 0}.bar i{display:block}table{width:100%;border-collapse:collapse;margin:14px 0 5px;text-align:left;white-space:nowrap}td,th{padding:13px 11px;border-bottom:1px solid #e0e8f3}th{font-size:13px;color:#516882;background:#f3f7fc}td small{display:block}tr.sel{background:#f0f6ff}tr:hover td{background:#f6faff}.tag{display:inline-block;padding:3px 10px;font-weight:600;font-size:13px;border-radius:6px;white-space:nowrap;background:#eaf0f7;color:#516782}.g{color:#007360;background:#dff6ef}.r{color:#b8312c;background:#ffebe9}.w{color:#995000;background:#fff1d9}.b,.note{background:#e8f2ff;color:#174f98}.note{padding:13px 16px;border-radius:9px;margin:12px 0}.link{padding:2px;border:none;color:#1559d8;background:none}.row{border-bottom:1px solid #e3eaf4;padding:13px 0}.chips{display:flex;gap:6px;flex-wrap:wrap}.chips button{padding:6px 11px;font-size:14px}.step{flex:1;min-width:90px;border-top:4px solid #dbe4f0;padding:9px 2px;color:#667d96}.done{border-color:#009779;color:#007360}.now{border-color:#1559d8;color:#1559d8}svg{width:100%;max-height:335px}input{accent-color:#1559d8}details{padding:8px}summary{cursor:pointer} @media(max-width:900px){.stats{grid-template-columns:1fr 1fr}.card:first-child{grid-column:span 2}.split{grid-template-columns:100%}main{padding:14px}.card,section{padding:14px}nav button{padding:9px}}</style><main id="app">正在读取项目快照…</main>'
 host.liveRead=async signal=>{
  if(saving)return false
  const latest=await api()
  if(signal.aborted||saving||!host.isConnected)return false
  db=latest;pack=db.pack;delete db.pack;base=assess();render()
 }
 api().then(data=>{
  db=data;pack=db.pack;delete db.pack
  base=assess();names=base.map(x=>x.name);target=names.indexOf('public-lab')
  a=target;b=names.indexOf('apsara-lab');sel=names.indexOf('apsara-dev')
  render()
 }).catch(()=>{root.querySelector('#app').textContent='快照加载失败，请刷新后核对。'})
}

const groupStyles = `
.tools{display:flex;gap:8px;flex-wrap:wrap}.tools button{padding:7px 12px}.group{display:flex;flex-direction:column;overflow-wrap:anywhere}.group .tools{margin-top:auto;border-top:1px solid #e2eaf4;padding-top:14px}.group .tools button{font-size:14px;color:#1859ae}.tools .danger{color:#b53030!important}.empty{text-align:center;background:#f7fafe;padding:24px;border:1px dashed #c9daee;border-radius:10px;margin-bottom:16px}dialog input[type=text]{width:100%;margin:8px 0}dialog h2{overflow-wrap:anywhere}dialog .tools{justify-content:flex-end;margin-top:18px}
*{box-sizing:border-box}:host{display:block;margin:0;background:#f3f6fa;color:#132e49;font:15px/1.6 system-ui}main{max-width:1340px;margin:auto;padding:8px 0}header,section,.row,nav{display:flex;align-items:center;gap:12px;flex-wrap:wrap}header,.row{justify-content:space-between}h1,h2,h3,p{margin:0}h1{font-size:27px}h2{font-size:20px}small,p{color:#61758e;font-size:14px}button,select,input{font:inherit;color:inherit;background:white;border:1px solid #cedaeb;border-radius:8px;padding:9px 15px}button,select,input[type=checkbox]{cursor:pointer}button{font-weight:600}button:hover{border-color:#1661da;color:#1457cb}button:disabled{opacity:.42;cursor:default}.primary,.primary:hover{background:#165cce;color:white;border-color:#165cce}article{background:white;border:1px solid #dae3ee;border-radius:14px;padding:20px;min-width:0}section{margin:22px 0;align-items:stretch}section>article{flex:1 1 155px}strong{font-size:30px;display:block}.hero{background:linear-gradient(118deg,#112e51,#125e79);color:white;flex-grow:1.65}.hero small{color:#d0e8fa}nav{gap:6px;border-bottom:1px solid #d5e1ed;margin-bottom:22px}nav button{background:none;border:0;border-radius:0;padding:12px 17px;border-bottom:3px solid transparent}.active{color:#105bd7;border-color:#105bd7}i{font:600 13px system-ui;display:inline-block;padding:5px 9px;border-radius:6px;background:#e8effa;color:#416187}.ok{background:#dcf6ef;color:#007960}.warn{background:#fff0da;color:#995100}.bad{background:#ffebe8;color:#b6382d}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,330px),1fr));gap:16px;margin:16px 0}.group{border-top:4px solid var(--c)}.group h2{color:var(--c)}.group p{margin:8px 0 15px}.cell{border-top:1px solid #e3ebf5;padding:14px 0}.cell b{font-size:16px}.note{background:#e6f0ff;color:#275280;border-radius:9px;padding:13px 16px;margin:14px 0}.columns{display:grid;grid-template-columns:32% 1fr;gap:16px}.list button{width:100%;text-align:left;margin:4px 0;display:flex;justify-content:space-between}.list .on{background:#eaf2ff;border-color:#3573db;color:#165acc}.bar{height:7px;border-radius:6px;background:#e5ecf6;margin:12px 0;overflow:hidden}.bar div{height:100%;background:#0da28b}label{cursor:pointer}input[type=checkbox]{width:17px;height:17px;vertical-align:middle;accent-color:#165cce}dialog{width:min(640px,96%);border:0;border-radius:16px;color:inherit;padding:26px}dialog::backdrop{background:#102a4670}footer{margin-top:20px;color:#697e96;font-size:13px}#msg{color:#00695d;overflow-wrap:anywhere} @media(max-width:760px){.columns{display:block}main{padding:12px}nav button{padding:8px}article{padding:14px}}
`
const initialGroups=['跨云零售','支付业务','开发验证']
function groupOrder(a,b){
 const rank=x=>initialGroups.includes(x)?initialGroups.indexOf(x):3
 return rank(a)-rank(b)||a.localeCompare(b,'zh')
}
async function mountGroupCenter(){
 const host=document.getElementById('groupCenter')
 if(!host)return
 const root=host.attachShadow({mode:'open'}),project=model.account,edit=model.permissions.includes('save-group')
 const q=s=>root.querySelector(s),api='/api/v1/group-review'
 let data,locked=false,page=0,selected=new Set(),destination='',filters=['','','',''],scene=0,mode=0,detail=1
 const tag=(v,c='')=>'<i class="'+c+'">'+esc(v)+'</i>'
 const row=(a,b)=>'<div class="row cell"><div>'+a+'</div><div>'+b+'</div></div>'
 const note=t=>'<div class=note>'+esc(t)+'</div>'
 const title=(a,b='')=>'<div class=row><h2>'+esc(a)+'</h2>'+b+'</div>'
 const bar=(a,b)=>'<div class=bar><div style="width:'+100*a/(b||1)+'%"></div></div>'
 const btn=(v,a,i=0,cls='',disabled=false)=>'<button data-act="'+a+'" data-i="'+i+'" class="'+cls+'" '+(disabled?'disabled':'')+'>'+v+'</button>'
 const opts=(list,v)=>list.map(x=>'<option value="'+esc(x)+'" '+(x===v?'selected':'')+'>'+esc(x||'未分组')+'</option>').join('')
 const tabs=['分组总览','批量管理','交付范围','版本历史','离线演练','验收报告']
 root.innerHTML='<style>'+groupStyles+'</style><main><div id=stats>正在读取分组…</div><nav></nav><div id=body></div><footer>租户共享视图 · 共享 Hub 离线样例 · 分组不修改 ACM 绑定和授权</footer></main><dialog></dialog>'
 async function call(body,zip=false){
  const r=await fetch(api+(zip?'.zip':''),{method:body?'POST':'GET',cache:'no-store',headers:{...(sso?{}:{Authorization:'Bearer '+key}),'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined})
  if(!r.ok)throw Error(r.status===409?'版本冲突或维护中，请刷新后重新核对。':'操作未确认，请检查会话及输入。')
  return zip?r.blob():r.json()
 }
 const labels=()=>data.history.at(-1).labels
 const members=(g,v=labels())=>data.cases.filter((c,i)=>v[data.uids[i]]===g)
 const catalog=h=>h.groups||[...new Set(Object.values(h.labels).filter(Boolean))]
 const names=(v=labels(),list=catalog(data.history.at(-1)))=>[...new Set([...list,...Object.values(v)])].sort(groupOrder)
 const tools=(...actions)=>'<div class=tools>'+actions.join('')+'</div>'
 const createButton=()=>btn('＋ 新建分组','create',0,'primary',!edit)
 const group=(i,v=labels())=>v[data.uids[i]]
 const values=(c,i,v)=>[group(i,v)||'未分组',c.set,['prod','stage','dev'][c.env],['retail','pay','platform'][c.team]]
 const candidates=(v=labels())=>data.cases.filter((c,i)=>!c.verdict&&filters.every((x,j)=>!x||x===values(c,i,v)[j]))
 const log=(t,i)=>data.events.filter(x=>x.mode===t&&x.scene===i&&x.actor===data.actor)
 const progress=(t,i)=>log(t,i).at(-1)?.step||0
 const done=t=>data.scenes.filter((_,i)=>progress(t,i)===6).length
 const time=x=>esc(new Date(x).toLocaleString())
 const reason=c=>c.verdict===2?'仅展示':c.reasons.join(' · ')||'候选'
 function update(d){
  data=d;model.fleetGroups=d.rows
  if(!names().includes(destination))destination=names()[0]
  draw()
 }
 function draw(){
  const all=data.cases,el=all.filter(c=>!c.verdict),gs=names(),rev=data.history.length
  q('#stats').innerHTML='<section>'+[['交付候选',el.length+' / '+all.length,el.map(c=>c.name).join(' · ')],['业务分组',gs.filter(Boolean).length,'成员　'+gs.map(g=>members(g).length).join(' / ')],['集群可用',all.filter(c=>!c.state).length,'共享 Hub · hub-main'],['本身份人工实操',done(0)+' / 8','自动验收　'+done(1)+' / 8'],['分组版本','R'+rev,'服务端修订 '+data.revision]].map(([a,b,c],i)=>'<article class="'+(i?'':'hero')+'">'+a+'<strong>'+b+'</strong><small>'+esc(c)+'</small></article>').join('')+'</section>'
  q('nav').innerHTML=tabs.map((x,i)=>btn(x,'page',i,page===i?'active':'')).join('')
  let html=''
  if(page===0){
   html=title('业务分组',tools(btn('批量调整','page',1),createButton()))+'<div class=grid>'+gs.map((g,j)=>{
    const l=members(g),n=l.filter(c=>!c.verdict).length
    return '<article class=group style="--c:'+(['#1b60ce','#008477','#8551bd'][initialGroups.indexOf(g)]||'#446082')+'">'+title(g||'未分组',tag(l.length+' 个集群'))+bar(n,l.length)+'<p>'+new Set(l.map(c=>c.cloud)).size+' 个云平台　'+l.filter(c=>!c.state).length+' 可用　'+n+' 个候选</p>'+l.map(c=>row('<b>'+esc(c.name)+'</b><p>'+['阿里云','Apsara','AWS'][c.cloud]+' · '+esc(c.set)+' · '+['生产','预发布','开发'][c.env]+'</p>',tag(c.state?['','离线','数据过期'][c.state]:!c.verdict?'✓ 候选':c.verdict===2?'仅展示':'未匹配',c.verdict?'warn':'ok'))).join('')+(l.length?'':'<div class=empty>暂无成员<p>点击「管理成员」添加集群</p></div>')+
     tools(btn('交付范围','scope',j),btn('管理成员','manage',j,'',!edit),g?btn('重命名','rename',j,'',!edit)+btn('删除','delete',j,'danger',!edit):'')+'</article>'
   }).join('')+'</div>'+note('共享 Hub · retail-demo / storefront · AWS 仅展示。仅修改分组不会改变全局候选。')
  }
  if(page===1){
   html='<article>'+title('批量移动成员',tools(btn('全选 / 清空','all'),createButton()))+'<p>移出全部成员后保留空组。选择「未分组」可解除成员关联。</p>'+all.map((c,i)=>row('<label><input type=checkbox data-member="'+i+'" '+(selected.has(i)?'checked':'')+'>　<b>'+esc(c.name)+'</b>　'+tag(group(i)||'未分组')+'</label>',esc(c.set)+'　'+tag(reason(c),c.verdict?'':'ok'))).join('')+'<div class="row note"><b id=num>已选 '+selected.size+' 个</b><label>移至　<select id=dest>'+opts([...new Set([...gs,''])],destination)+'</select></label><input maxlength=24 id=new placeholder="或输入新组名">'+btn('预览变更 →','preview',0,'primary',!edit)+'</div></article>'
  }
  if(page===2){
   const l=candidates(),c=all[detail]
   html='<article>'+title('交付范围 · '+l.length+' 个候选',btn('清除筛选','clear'))+'<section>'+filters.map((x,j)=>'<label>'+['业务分组','ACM 集群集','环境','业务线'][j]+'　<select data-f="'+j+'"><option value="">全部</option>'+opts(j?[...new Set(all.map((a,i)=>values(a,i)[j]))]:gs.map(g=>g||'未分组'),x)+'</select></label>').join('')+'</section>'+all.map((a,i)=>row('<b>'+esc(a.name)+'</b>　'+esc(group(i)||'未分组')+' · '+esc(a.set),tag(l.includes(a)?'候选':a.verdict?reason(a):'不符合筛选',l.includes(a)?'ok':'')+'　'+btn('决策','detail',i))).join('')+note(c.name+'　'+c.chain.map(x=>x[0]+' '+x[1]+(x[2]?' ✓':' ×')).join('　')+'　'+reason(c))+'</article>'
  }
  if(page===3){
   html='<article>'+title('版本历史',tag('当前租户 · '+project))+data.history.map((a,i)=>{
    const diff=all.flatMap((c,j)=>{const x=group(j,a.labels),y=i?group(j,data.history[i-1].labels):null;return x===y?[]:[c.name+' '+(i?(y||'未分组')+' → ':'')+(x||'未分组')]})
    return row('<b>R'+(i+1)+'　'+esc(a.why)+'</b>　'+time(a.at)+' · '+esc(a.actor)+'<p>'+esc(diff.join('，'))+'</p>',i===rev-1?tag('当前版本','ok'):btn('预览恢复','preview',i+1,'',!edit))
   }).reverse().join('')+'</article>'
  }
  if(page===4){
   const n=progress(mode,scene),s=data.scenes[scene],e=log(mode,scene),steps=['注入故障','查看诊断','核对影响','模拟恢复','重新核验','验证结果']
   html=title('离线演练 · 独立样例',btn('人工实操 '+done(0)+'/8','mode',0,mode?'':'primary')+btn('自动验收 '+done(1)+'/8','mode',1,mode?'primary':''))+'<div class=columns style="margin-top:16px"><article class=list>'+data.scenes.map((x,i)=>btn('0'+(i+1)+'　'+esc(x[0])+tag(progress(mode,i)+'/6',progress(mode,i)===6?'ok':''),'scene',i,scene===i?'on':'')).join('')+'</article><article>'+title(s[0],tag(n===6?'验证通过':n>=4?'已恢复':n?'故障中':'待注入',n===6?'ok':'warn'))+bar(n,6)+'<p>'+steps.map((x,j)=>(j<n?'✓ ':'')+x).join('　')+'</p>'+row(esc(s[1])+' · 基线 / 当前',esc(s[2]+' / '+(e.at(-1)?.value||s[2])))+note(n>=2?s[4]+(n>=3?'　·　'+s[5]:''):'独立样例，不改动项目分组与候选。')+(mode?btn('运行八项自动验收','auto',0,'primary',!edit):(n===3?'<label><input type=checkbox id=confirm> 确认恢复模拟副本</label> ':'')+btn(steps[n]||'新一轮演练','manual',0,'primary',!edit||n===3))+'<h3>最近操作</h3>'+e.slice(-6).reverse().map(x=>row(x.source+' · 第 '+x.round+' 轮 · '+x.action,time(x.at))).join('')+'</article></div>'
  }
  if(page===5)html='<article>'+title('分组验收 · '+project,tag('NOT_TESTED','warn'))+row('分组版本','R'+rev)+row('项目人工事件',data.events.filter(e=>!e.mode).length)+row('项目自动事件',data.events.filter(e=>e.mode).length)+note('Ed25519 / SHA-256 · 六份文件，含项目成员、决策、历史版本及演练记录。现场未实测。')+btn('下载签名验收包','zip',0,'primary')+' '+btn('打开验签工具','verify')+'</article>'
  q('#body').innerHTML=html
 }
 let draft
 function editor(op,i){
  const source=names()[i],d=q('dialog'),count=members(source).length
  const heading={create:'新建分组',rename:'重命名分组',delete:'删除分组',manage:'管理成员'}[op]
  const blocked=op==='delete'&&count
  let body
  if(op==='manage'){
   body='<p>勾选加入本组，取消勾选移至未分组。其他成员保持原组。</p>'+data.cases.map((c,k)=>row('<label><input type=checkbox data-pick="'+k+'" '+(group(k)===source?'checked':'')+'>　'+esc(c.name)+'</label>',tag(group(k)||'未分组'))).join('')
  }else if(op==='delete'){
   body=note(blocked?'仍有 '+count+' 个成员。请先通过「管理成员」移出全部集群。':'将删除此空组，历史版本仍可恢复。')
  }else{
   body='<label>分组名称<input type=text maxlength=24 placeholder="例如：海外零售"></label><p>最多 24 个字符，租户内名称唯一。</p>'+note(op==='create'?'此操作将创建空分组。保存后可在「管理成员」中添加集群。':'保留本组全部 '+count+' 个成员。')
  }
  d.innerHTML=title(heading+(op==='create'?'':' · '+source),tag('租户共享'))+body+'<p role=alert style="color:#b53030"></p>'+tools(btn('取消','cancel'),blocked?btn('管理成员','manage',i,'primary'):btn('预览变更 →','review',i,'primary'))
  d.dataset.op=op
  if(!d.open)d.showModal()
  d.querySelector('input')?.focus()
 }
 function preview(version,op,i){
  const modal=q('dialog'),source=names()[i],name=modal.querySelector('input[type=text]')?.value.trim()
  let list=catalog(version?data.history[version-1]:data.history.at(-1)).slice()
  let heading=version?'恢复 R'+version:'批量移动'
  const v={...labels()},changes={},raw=q('#new')?.value.trim()
  if(version)Object.assign(v,data.history[version-1].labels)
  else if(op){
   if(op==='create'||op==='rename'){
    if(!name||[...names(),'全部','未分组'].includes(name))return modal.querySelector('[role=alert]').textContent='请填写不重复的有效名称，不能使用「全部」或「未分组」。'
    list.push(name)
   }
   if(op==='rename'||op==='delete')list=list.filter(g=>g!==source)
   if(op==='rename')for(const u of data.uids)if(v[u]===source)v[u]=name
   if(op==='manage')for(const t of modal.querySelectorAll('[data-pick]')){
    const u=data.uids[+t.dataset.pick]
    if(t.checked)v[u]=source
    else if(v[u]===source)v[u]=''
   }
   heading={create:'新建分组',rename:'重命名',delete:'删除空组',manage:'管理成员'}[op]
  }
  else{
   if(raw&&[...names(),'未分组','全部'].includes(raw))return notify('组名已存在或为保留名称，请选择已有组或更换名称。')
   for(const i of selected)v[data.uids[i]]=raw||destination
  }
  const diffs=data.uids.flatMap((u,i)=>{
   if(v[u]===labels()[u])return []
   changes[u]=v[u]
   return [row(esc(data.cases[i].name+'　'+(labels()[u]||'未分组')+' → '+(v[u]||'未分组')),tag(reason(data.cases[i])))]
  })
  const next=names(v,list),previous=names()
  for(const g of next)if(g&&!previous.includes(g))diffs.push(row('新增分组',tag(g,'ok')))
  for(const g of previous)if(g&&!next.includes(g))diffs.push(row('移除组名',tag(g,'warn')))
  draft=op&&op!=='manage'?{op,source,name}:version?{op:'restore',version}:{op:'move',changes}
  const d=q('dialog'),total=data.cases.filter(c=>!c.verdict).length
  d.innerHTML=title(heading+' · 影响预览',tag(diffs.length+' 项变化'))+diffs.join('')+[...new Set([...previous,...next])].map(g=>row(esc(g||'未分组'),members(g).length+' → '+members(g,v).length)).join('')+row('全局候选',tag(total+' → '+total+' · 成员不变','ok'))+row('当前筛选内候选',candidates().length+' → '+candidates(v).length)+note('仅调整租户共享视图，不修改 ACM 绑定、标签或权限。')+title('',btn('取消','cancel')+' '+btn('确认并保存','commit',0,'primary',!diffs.length))
  if(!d.open)d.showModal()
 }
 root.addEventListener('change',e=>{
  const t=e.target
  if(t.dataset.member!==undefined){selected[t.checked?'add':'delete'](+t.dataset.member);q('#num').textContent='已选 '+selected.size+' 个'}
  if(t.id==='dest')destination=t.value
  if(t.id==='confirm')q('[data-act=manual]').disabled=!edit||!t.checked
  if(t.dataset.f!==undefined){filters[+t.dataset.f]=t.value;draw()}
 })
 root.addEventListener('click',async e=>{
  const b=e.target.closest('[data-act]')
  if(!b||locked||busy)return
  const a=b.dataset.act,i=+b.dataset.i
  if(a==='page')page=i
  if(['create','rename','delete','manage'].includes(a)&&edit)return editor(a,i)
  if(a==='review'&&edit)return preview(0,q('dialog').dataset.op,i)
  if(a==='scope'){filters=[names()[i]||'未分组','','',''];page=2}
  if(a==='clear')filters=['','','','']
  if(a==='detail')detail=i
  if(a==='all'){
   const all=selected.size!==data.uids.length
   root.querySelectorAll('[data-member]').forEach(t=>{t.checked=all;t.dispatchEvent(new Event('change',{bubbles:true}))})
   return
  }
  if(a==='scene')scene=i
  if(a==='mode')mode=i
  if(a==='preview')return preview(i)
  if(a==='cancel')return q('dialog').close()
  if(a==='verify')return launchVerifier('open')
  if(!['manual','auto','commit','zip'].includes(a))return draw()
  locked=true
  try{
   if(a==='zip'){
    const file=await call(null,true),link=document.createElement('a')
    link.href=URL.createObjectURL(file);link.download=project+'-groups-signed.zip';link.click()
    setTimeout(()=>URL.revokeObjectURL(link.href),60000);return
   }
   const d=await call({revision:data.revision,base:data.rows,...(a==='commit'?draft:{op:a,scene,step:progress(0,scene)%6+1,confirmed:!!q('#confirm')?.checked})})
   if(!host.isConnected)return
   if(a==='commit'){q('dialog').close();page=3;selected.clear();filters=['','','','']}
   update(d)
  }catch(err){q('dialog').close();notify(err.message)}finally{locked=false}
 })
 host.liveRead=async signal=>{
  if(locked||selected.size)return false
  const d=await call()
  if(signal.aborted||!host.isConnected||locked||selected.size||root.querySelector('dialog[open]'))return false
  if(JSON.stringify(d)!==JSON.stringify(data))update(d)
 }
 const d=await call()
 if(host.isConnected)update(d)
}
