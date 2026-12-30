'use strict'
let key='', model=null, tab='overview', busy=false, timer
const $=id=>document.getElementById(id)
const esc=v=>String(v).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const tabs=labels
const roles={maintainer:'应用维护员',viewer:'观察员',engineer:'工程师',reviewer:'复核员'}
const states={Ready:'可申请',Requested:'待复核',Rejected:'已驳回',Verifying:'验证中',Verified:'已验证',Failed:'恢复失败'}
function notify(message){
  clearTimeout(timer)
  $('notice').textContent=message
  timer=setTimeout(()=>$('notice').textContent='',4500)
}
let sso=false,pendingLogout=false
$('authorize').onclick=()=>location.assign('/sso/start')
fetch('/auth-mode').then(r=>r.json()).then(mode=>{
  if(mode.otp){
    $('methods').hidden=false
    setMethod(true)
    // A bookmark selects the form only. Authentication remains server-side.
    const preset=location.hash.slice(1)
    if(['engineer','reviewer'].includes(preset))selectLoginRole(preset)
  }
  if(!mode.sso)return
  sso=true
  $('bearer').hidden=true
  $('sso').hidden=false
  request('workspace',undefined,undefined,true)
}).catch(()=>notify('无法读取登录模式。'))
let sessionEnd=0,lastTouch=0,returnView=null,checking=false
const reminder=document.createElement('div')
reminder.id='sessionReminder'
reminder.setAttribute('role','alert')
reminder.style.cssText='position:fixed;top:12px;left:50%;transform:translateX(-50%);background:#fff1cd;color:#633600;padding:12px;z-index:9999;border-radius:8px'
reminder.hidden=true
document.body.append(reminder)
function expireView(){
 if(!model)return
 returnView={account:model.account,role:model.role,tab,monitorScope,monitorIndex,monitorPage,monitorFilter}
 saveDraft()
 clearLogin()
 notify('会话已到期，请用原身份重新登录，演练进度已在服务端保存。')
}
let renewal=null,activityDue=0,sessionSequence=0,leaseLimit=0
function showLease(seconds,limit){
 reminder.hidden=seconds>300
 if(!reminder.hidden)reminder.textContent='会话约 '+Math.ceil(seconds/60)+' 分钟后到期。'+(limit<=300?'即将达到 8 小时上限，请准备重新登录。':'点击此处或继续操作即可续期。')
}
async function contactSession(op){
 const current=key
 if(!current||!sessionEnd)return
 const call=act=>fetch('/api/v1/browser-session',{method:'POST',cache:'no-store',keepalive:true,
  headers:{Authorization:'Bearer '+current,'X-Portal-Session':act},signal:AbortSignal.timeout(12000)})
 if(op==='logout')return call(op)
 if(renewal)return renewal
 const seq=++sessionSequence
 checking=true
 renewal=(async()=>{
  let rejected=0
  for(let attempt=0;attempt<3;attempt++){
   if(current!==key||seq!==sessionSequence)return
   try{
    const started=performance.now()
    const res=await call(rejected?'status':op)
    if(current!==key||seq!==sessionSequence)return
    if(res.status===401){
     if(++rejected===2)return expireView()
     continue
    }
    if(!res.ok)continue
    const info=await res.json()
    if(current!==key||seq!==sessionSequence)return
    if(!Number.isFinite(info.remaining)||!Number.isFinite(info.limit))continue
    sessionEnd=started+info.remaining*1000
    leaseLimit=started+info.limit*1000
    if(op==='activity'&&!rejected){lastTouch=started;activityDue=false}
    $('console').hidden=false
    showLease(info.remaining,info.limit)
    return true
   }catch{ /* Retry only this idempotent session check. */ }
  }
  if(current!==key||seq!==sessionSequence)return
  reminder.hidden=false
  reminder.textContent='暂时无法核对会话，正在重新连接。请勿重复提交。'
  return false
 })()
 try{return await renewal}
 finally{if(seq===sessionSequence){checking=false;renewal=null}}
}
function renewSession(){
 if(performance.now()-activityDue>60000)activityDue=0
 if(sessionEnd&&activityDue&&!checking&&performance.now()-lastTouch>30000)
  return contactSession('activity')
}
for(const ev of ['pointerdown','keydown','wheel','touchstart','pointermove','input','click']){
 document.addEventListener(ev,e=>{
  if(e.isTrusted&&document.visibilityState==='visible'&&sessionEnd){
   activityDue=performance.now()
   renewSession()
  }
 },{capture:true,passive:true})
}
function checkLease(){
 if(!sessionEnd)return
 const now=performance.now()
 if(now>=sessionEnd){
  $('console').hidden=true
  if(!checking)return contactSession('status')
  return
 }
 if(checking)return
 if(activityDue)return renewSession()
 if(sessionEnd-now<=300000){
  if(reminder.hidden)return contactSession('status')
  showLease((sessionEnd-now)/1000,(leaseLimit-now)/1000)
 }
}
setInterval(checkLease,5000)
document.addEventListener('visibilitychange',()=>{
 if(!document.hidden&&sessionEnd)contactSession('status')
})
window.addEventListener('online',()=>sessionEnd&&contactSession('status'))
async function logout(){
  if(!$('methods').hidden)setMethod(true)
  else selectLoginRole('')
  returnView=null
  if(sessionEnd)contactSession('logout').catch(()=>{})
  if(draftKey())sessionStorage.removeItem(draftKey()+".beforeCloud")
  forgetDraft()
  if(sso){
    try {
      const response=await fetch('/api/logout',{method:'POST'})
      if(!response.ok)return notify('退出失败，请重试。')
    }catch{return notify('退出失败，请检查连接并重试。')}
  }
  clearLogin()
}
function clearLogin(){
  lockSeat()
  resetLive()
  window.portalLists?.reset()
  custodyView=false;cuRecords=[];cuSelected='';cuStep=0
  identityPage=0;identityName='';identityScene=null;reviewFocus='';tvPage=tvScene=0;tvQuery=tvTarget=tvId=''
  sessionSequence++;renewal=null;checking=false;activityDue=false
  sessionEnd=0
  reminder.hidden=true
  monitorReset()
  scanUI.drill=null;scanUI.scope="all"
  transferEpoch++;transferBusy=false;transferState=null;transferOpen=false;transferNotices=[];dlMessage='';browserRate=512;transferError=''
  if(drTransfer){drTransfer.cancel=true;drTransfer.ctrl?.abort();if(!drTransfer.running)dlFinish(drTransfer)}
  mvReplica=false;mvKey='';mvTab=0
  resetFleet()
  clearDeployment()
  model=null
  key=''
  tab='overview'
  clearInterval(qrTimer)
  $('console').replaceChildren()
  $('console').hidden=true
  $('key').value=''
  $('signin').hidden=false
}
function button(action,label,extra='',primary=false){
  if(!model.permissions.includes(action==='lite'?'discover':action))return ''
  return '<button data-action="'+action+'" data-value="'+esc(extra)+'" class="'+(primary?'primary':'')+'">'+label+'</button>'
}
function badge(label,ok){
  return '<span class="chip '+(ok?'ok':'hold')+'">'+esc(label)+'</span>'
}
function workspaceActions(w){
  if(!w)return ''
  const row=w.history[0], state={Ready:'目录和权限已核对',Permissions:'收紧部署目录权限至 0700',Missing:'创建私有部署目录',Blocked:'目录类型或归属异常，请人工核对'}
  const phases={Requested:'待复核',Approved:'已批准',Rejected:'已拒绝',Failed:'未完成',Applied:'已修复',Expired:'已失效'}
  let controls=''
  if(w.state==='Missing'||w.state==='Permissions'){
    if(!row?.valid)controls=button('request-repair','提交修复申请',w.digest)
    else if(row.phase==='Requested')controls=button('approve-repair','批准修复',row.ticket)+button('reject-repair','拒绝',row.ticket)
    else controls=button('apply-repair','执行已批准的修复',row.ticket,true)
  }
  return '<section class="panel depResult"><div class="space"><h2>部署目录 · '+esc(state[w.state])+'</h2>'+badge(w.state==='Ready'?'就绪':'需核对',w.state==='Ready')+'</div>'+
    '<p>仅限本项目的 deployments 目录。工程师申请，复核员批准后由原申请人执行。十分钟内有效，不改宿主机系统和云资源。</p>'+
    '<div class="row">'+controls+'</div>'+w.history.map(r=>'<div class="history">'+esc(state[r.issue])+' · '+esc(!r.valid&&['Approved','Requested'].includes(r.phase)?'已失效':phases[r.phase])+
    '<small>申请 '+esc(r.ticket.slice(0,10))+' · 截止 '+esc(new Date(r.expires).toLocaleString())+'</small></div>').join('')+'</section>'
}
function management(){
  const m=model.management, w=model.planning.wizard, env=w.gate.environment, host=m.host
  const item=(name,detail,status,ok=false)=>'<div class="entry"><div><b>'+esc(name)+'</b><small>'+esc(detail)+'</small></div>'+badge(status,ok)+'</div>'
  const panel=(title,body)=>'<section class="panel"><h2>'+title+'</h2>'+body+'</section>'
  const connected=!!m.engine, pod=m.mode==='Podman'
  const stamp=m.observed?new Date(m.observed*1000).toLocaleString():'开发模式'
  const pilot=model.planning.mediaStorage?.pool?.service?.continuity?.operations?.pilot
  const demo=model.planning.mediaStorage?.pool?.service?.continuity?.operations?.demo
  const proof=model.planning.mediaStorage?.pool?.service?.continuity?.operations?.evidence
  const issues={revision:'源码版本',arch:'架构',lock:'交付锁',database:'数据库',engine:'引擎与 EE',workspace:'工作目录',podman:'Podman',space:'可用空间'}
  const evidence=proof?panel('重建验收 · 签名记录',proof.rejected?'<p>来源或验收记录无法核实，暂停接管。</p>':
    item('来源已验签 · '+proof.arch,esc(proof.revision.slice(0,12)),({Baseline:'基线已登记',Consistent:'记录一致',Review:'需要复核',Blocked:'验收阻断'})[proof.status]||'待登记基线')+
    '<p>签名绑定清单 <code>'+esc(proof.kit)+'</code></p>'+
    (proof.delta?'<p>重建后变化 · '+proof.delta.cpus+' vCPU · 内存 '+proof.delta.memoryMiB+' MiB · 可用空间 '+proof.delta.workspaceMiB+' MiB</p>'+
     '<p>两次采集间隔 '+proof.elapsed+' 秒 · 检查异常 '+(proof.blockers.map(k=>issues[k]).join('、')||'无')+' · 版本变化 '+(proof.versions.map(k=>k==='postgres'?'PostgreSQL':'Podman').join('、')||'无')+'</p>':'')+
    '<p>仅复核已签记录。现场接管与数据库恢复须另行验收。</p>'):''
  const rebuild=demo?panel('RH Demo · 管理平台重建准备',demo.rejected?'<p>准备报告缺失、失效或无效。</p>':
    item('Lite · '+demo.arch,{plan:'部署规划',stage:'交付包已暂存',verify:'交付包已复核'}[demo.action],'离线记录')+
    '<p>仅检查交付材料。尚未验证首启、数据库恢复或云端接入。</p>'+
    (demo.kit?'<p>交付清单摘要 <code>'+esc(demo.kit)+'</code></p>':'')):''
  const reasons={QuotaOrNetwork:'容量或网络',Budget:'预算',Window:'有效窗口',Space:'可用空间',DemoSizing:'管理机演练配置',Version:'版本状态'}
  const rehearsal=pilot?panel('RH Demo → 乌兰察布 · 首次试点',
    pilot.rejected?'<p>报告缺失、过期或复算不符，请重新生成。</p>':
    item('Standalone · Local',pilot.method+' · OCP '+pilot.version+' · '+pilot.arch,'仅离线复算')+
    item('模拟峰值',pilot.demand.map((n,i)=>n+' '+['ECS','vCPU','GiB 内存','GiB 磁盘','负载均衡','快照'][i]).join(' · '),'合成库存')+
    item('模拟月费',(pilot.monthlyFen/100).toFixed(2)+' 元 · 未取真实报价',pilot.blockers.length?'阻断 · '+pilot.blockers.map(k=>reasons[k]).join('、'):'待现场只读核验')+
    '<p>先核对 RH Demo 到期与外置备份，再独立授权云端只读发现。尚未授权创建、变更或清理。</p>'):''
  const healthy=connected&&w.gate.rehearsal&&m.workspace?.state==='Ready'
  return '<section class="panel deployHero"><div class="space"><h2>Lite · '+(pod?'一体化容器':'开发环境')+'</h2>'+badge(healthy?'离线演练就绪':'未确认容器就绪',healthy)+'</div>'+
    '<p>'+esc(stamp)+' · 数据来自当前 Portal、数据库与执行链路，未连接云端。</p>'+
    '<button data-host-report>导出就绪报告</button></section>'+evidence+rebuild+rehearsal+'<div class="splitview">'+
    panel('01　管理机初始化',
      (pod?item('专用暂存区','管理员按随包指南运行独立的容器化 Ansible，初始化 media、cache 和 work。Portal 无宿主机挂载。','本机核对'):'')+
      item('管理机概要',host?host.arch+' · '+host.cpus+' vCPU · '+host.memoryMiB+' MiB · Podman '+host.version:'使用交付指南中的 podman info 命令提交最小摘要。',host?'操作员提供':'待提供')+
      (pod?item('工作目录',m.workspaceMiB+' MiB 可用 · 当前文件系统，未核对镜像缓存容量','已读取',true):'')+
      item('PostgreSQL',Math.floor(m.postgres/10000)+' · 项目数据库查询成功','已连接',true)+
      item('介质与宿主机权限','按安装方式检查磁盘、KVM、代理和工具，未修改宿主机。','待现场核对'))+
    panel('02　自动化与工程内容',
      item('自动化引擎 → 执行环境',connected?'Ansible '+env.core+' · '+env.arch+' · 任务摘要一致':pod?'检查 engine 和 ee 状态，恢复后刷新。':'源码或双容器模式使用原有执行路径。',connected?'可达':pod?'不可用':'未接入',connected)+
      (connected?item('基础工具 · '+m.engine.toolchain.arch,Object.entries(m.engine.toolchain.versions).map(([k,v])=>k+' '+v).join(' / '),'摘要与版本已核对',true)+
      Object.entries(w.releases).map(([v,s])=>item('OpenShift '+esc(v),'oc、kubectl、openshift-install · '+esc(m.engine.toolchain.arch),cacheLabel[s],s==='Ready')).join('')+
      item('执行容器工具清单','已检测到 '+Object.keys(m.engine.tools).filter(k=>m.engine.tools[k]).join('、'),'仅检查路径',true)+
      item('宿主机与专有云工具另行核对','未检测到 '+(Object.keys(m.engine.tools).filter(k=>!m.engine.tools[k]&&!['oc','kubectl','openshift-install'].includes(k)).join('、')||'无')+'。版本和授权需另行核对。','现场复核'):'')+
      item('三仓交付包',connected?m.engine.index.files+' 个文件 · 内容与版本锁一致，未验签':'查看下方目标版本，未确认包内容。',connected?'已核对':'待检查',connected)+
      item('安装工程 / CAPI / CSI',w.pins.source.slice(0,8)+' / '+w.pins.capa.tag+' / '+w.pins.csi.tag,'目标版本')+
      item('现场执行','云凭据、网络、配额、介质和现场授权尚未验证。','已锁定'))+
    '</div>'+workspaceActions(m.workspace)+'<section class="panel depResult"><div class="space"><h2>03　下一步</h2><div class="row"><button data-tab="quick">初始化 Lite</button><button data-tab="planning">凭据与库存演练</button><button data-tab="platform">可选集成</button>'+
    (w.gate.rehearsal?'<button class="primary" data-tab="deploy">安装向导 →</button>':'')+'</div></div>'+
    '<p>现场结论为 NOT_TESTED。ACM、GitOps 与 AAP 均可选。刷新数据会重新探测执行链路。</p></section>'
}

function originalOverview(){
  const fields=[['Git 主分支',model.repository.head.slice(0,8)],['发布作业',model.jobs.length],
    ['备份数',model.backups.length],['等待恢复复核',model.backups.filter(b=>b.state==='Requested').length]]
  return welcome()+
    '<section class="panel space"><div><h2>部署 OpenShift 集群</h2><small>公有云与 Apsara · 六阶段离线演练</small></div><button class="primary" data-tab="deploy">进入安装向导 →</button></section>'+'<div class="panel numbers">'+fields.map(([k,v])=>'<div class="metric"><small>'+k+'</small><b>'+v+'</b></div>').join('')+
    '</div><div class="splitview"><section class="panel"><h2>近期作业事件</h2>'+
    (model.events.map(([e,p,t])=>'<div class="history"><b>'+esc(e)+' · '+esc(p)+'</b><small>'+esc(t)+'</small></div>').join('')||
    '<p>在「作业与发布」中选择目标，演练当前 Git 版本。</p>')+
    '</section><section class="panel"><h2>当前项目</h2><p>按应用交付矩阵核对当前目标</p>'+
    '<p>在平台集成查看集群来源和交付能力。配置由本地 Git 复核，作业与元数据保存在 PostgreSQL。</p>'+
    '<div class="feedback">本地演练使用独立租户数据库和 Git 仓库。只读复核不会连接云端。实机结论为 NOT_TESTED。</div></section></div>'
}
let dcTarget='public-lab',dcStep=0
const dcSteps=['配置漂移','自动自愈','镜像故障','集群失联','版本恢复']
function repository(){
  const r=model.repository,l=model.deliveryLab, names=Object.keys(r.targets), rows=l.targets
  const edit=model.permissions.includes('propose'),lock=!edit||r.proposal?'disabled':''
  const row=rows[dcTarget], old=r.previous[dcTarget], n=r.targets[dcTarget]
  const count=f=>names.filter(t=>f(rows[t],t)).length
  const controls=(op,label,disabled=false)=>edit?'<button data-dc="'+op+'" '+(disabled?'disabled':'')+'>'+esc(label)+'</button>':''
  const actions=[
    controls('drift','模拟扩容')+controls('sync','手动纠正'),
    controls('drift','制造漂移')+controls('heal',row.heal?'关闭自愈':'开启自愈',!row.auto),
    controls('broken',row.broken?'恢复镜像拉取':'注入镜像故障'),
    controls('online',row.online?'模拟失联':'重新连接'),
    controls('change','拟议新版本',!!r.proposal)+controls('restore','恢复上一版'+(old?' · '+old+' 副本':''),!old||!!r.proposal)
  ]
  const tips=['模拟手工扩容，比较期望副本与模拟配置。自愈开启时立即纠正。','先开启自动同步，制造漂移后开启自愈。','观察配置一致但就绪数为零，恢复后核对健康。','失联时停止观测，重连后按策略复核。','仅回退所选目标的副本配置。预览后生成真实离线 Git 提案，由复核员批准。']
  const labels={auto:'自动同步',heal:'自愈',broken:'镜像故障',online:'连接',sync:'手动纠正',merge:'合并',drift:'模拟扩容',reset:'重置',blocked:'入队失败，请检查作业与发布'}
  return `<div class="dc"><div class="dcHero">
    <div>storefront / main<strong>${r.head.slice(0,12)}</strong></div>
    <div>配置一致<strong>${count((a,t)=>a.online&&a.live===r.targets[t])} / 2</strong></div>
    <div>模拟健康<strong>${count(a=>a.online&&!a.broken)} / 2</strong></div>
    <div>漂移目标<strong>${count((a,t)=>a.online&&a.live!==r.targets[t])}</strong></div>
    <div>观测中断<strong>${count(a=>!a.online)}</strong></div></div>
    <section class="panel"><div class="space"><h2>目标集群</h2>${badge('离线演练 · 现场未观测',false)}</div>
    <p>勾选本次提案范围。策略即时保存，自动同步在合并变更时更新模拟配置，在线 Lite 目标同时尝试加入 Local 发布队列。作业结果单独核对。</p>
    <div class="dcTable"><table><thead><tr>${['集群','Git 期望','模拟配置','就绪','同步状态','健康','策略','拟议副本','操作'].map(h=>'<th>'+h+'</th>').join('')}</tr></thead><tbody>
    ${names.map((t,i)=>{
      const a=rows[t],v=r.targets[t],same=a.live===v
      return `<tr data-target="${t}"><td><label><input type="checkbox" class="dcPick" ${t===dcTarget?'checked':''} ${lock}> ${t}</label><small>${i?'Apsara 专有云':'阿里云公有云'}</small></td>
      <td>${v}</td><td>${a.online?a.live:'—'}</td><td>${a.online?(a.broken?0:a.live)+' / '+a.live:'—'}</td>
      <td>${badge(!a.online?'未知':same?'已同步':'存在差异',a.online&&same)}</td><td>${badge(!a.online?'未知':a.broken?'异常':'健康',a.online&&!a.broken)}</td>
      <td>${['auto','heal'].map(k=>'<label><input type="checkbox" data-policy="'+k+'" '+(a[k]?'checked ':'')+(!edit||!a.online||k==='heal'&&!a.auto?'disabled':'')+'> '+labels[k]+'</label>').join('')}</td>
      <td><select aria-label="${t} 拟议副本" ${t!==dcTarget?'disabled':lock}>${Array.from({length:10},(_,j)=>'<option '+(v===j+1?'selected':'')+'>'+(j+1)+'</option>').join('')}</select></td>
      <td>${controls('sync','同步',same||!a.online)}</td></tr>`
    }).join('')}</tbody></table></div>
    ${r.proposal?'<h3>待复核 · '+r.proposal.slice(0,12)+'</h3><pre>'+esc(r.diff)+'</pre><div class="row">'+button('approve','批准并合并','',true)+button('reject','驳回提案')+'</div>':
      '<div class="space"><p>当前没有待复核的变更。</p>'+controls('preview','预览 Git Diff')+'</div>'}
    <div id="dcDiff"></div></section>
    <div class="dcGrid"><section class="panel"><div class="space"><h2>故障演练</h2><select id="dcTarget" aria-label="演练目标">${names.map(t=>'<option '+(t===dcTarget?'selected':'')+'>'+t+'</option>').join('')}</select></div>
    <div class="row">${dcSteps.map((s,i)=>'<button data-dc="'+i+'" class="'+(dcStep===i?'primary':'')+'">0'+(i+1)+' '+s+'</button>').join('')}</div>
    <p>${tips[dcStep]}</p><div class="note">${dcTarget} · ${!row.online?'观测中断':row.broken?'ImagePullBackOff':row.live===n?'配置一致':'存在差异'}<br>Git ${n} → 模拟配置 ${row.online?row.live:'—'} → 就绪 ${row.online?row.broken?0:row.live:'—'}</div>
    <div class="row">${row.online||dcStep===3?actions[dcStep]:actions[3]}${controls('reset','重置本目标演练')}</div><small>重置仅恢复模拟状态并关闭策略，保留 Git 历史和作业。</small></section>
    <section class="panel"><h2>演练记录</h2><div class="dcLog">${l.events.map(([time,t,op,v,a])=>'<div>'+new Date(time*1000).toLocaleTimeString()+' · '+esc(t)+' · '+esc(labels[op])+(typeof a[op]==='boolean'?(a[op]?'开':'关'):'')+'<small>Git '+v+' · 模拟 '+(a.online?a.live:'未知')+'</small></div>').join('')||'暂无事件'}</div></section></div>
    <section class="panel"><h2>最近提交</h2>${r.history.map(h=>'<div class="entry"><code>'+esc(h.slice(0,12))+'</code>'+esc(h.slice(41))+'</div>').join('')}</section></div>`
}
function dcEvent(op,sample=dcTarget){
  return request('delivery-lab',{head:model.repository.head,version:model.deliveryLab.version,sample,op})
}
document.addEventListener('change',e=>{
  const b=e.target, tr=b.closest('tr[data-target]')
  if(b.id==='dcTarget'){dcTarget=b.value;render();return}
  if(!tr)return
  $('dcDiff').replaceChildren()
  if(b.matches('.dcPick'))tr.querySelector('select').disabled=!b.checked
  if(b.dataset.policy)dcEvent(b.dataset.policy,tr.dataset.target)
})
function dcChanges(){
  const changes={}
  for(const tr of document.querySelectorAll('.dc tr[data-target]')){
    const t=tr.dataset.target,n=Number(tr.querySelector('select').value)
    if(tr.querySelector('.dcPick').checked&&n!==model.repository.targets[t])changes[t]=n
  }
  return changes
}
function dcClick(b){
  const op=b.dataset.dc,r=model.repository
  if(/^\d$/.test(op)){dcStep=Number(op);return render()}
  if(op==='change'||op==='restore'){
    for(const tr of document.querySelectorAll('.dc tr[data-target]')){
      const yes=tr.dataset.target===dcTarget,sel=tr.querySelector('select')
      tr.querySelector('input').checked=yes;sel.disabled=!yes
      if(yes)sel.value=op==='restore'?r.previous[dcTarget]:r.targets[dcTarget]===3?2:3
    }
  }
  if(['preview','change','restore'].includes(op)){
    const changes=dcChanges()
    if(!Object.keys(changes).length)return notify('请勾选目标并调整拟议副本数。')
    $('dcDiff').innerHTML='<pre>'+Object.entries(changes).map(([t,n])=>'overlays/'+t+'/kustomization.yaml\n- count: '+r.targets[t]+'\n+ count: '+n).join('\n')+'</pre>'+button('propose','生成配置提案','',true)
    $('dcDiff').scrollIntoView({block:'nearest'})
    return
  }
  return dcEvent(op,b.closest('tr')?.dataset.target||dcTarget)
}

let identityPage=0, identityName='', identityScene=null
function clusters(){
 const p=model.registry.profiles
 return '<section id="identityCenter"></section>'+(model.permissions.includes('register')?'<section class="panel topgap"><h2>原生集群注册</h2><div class="row"><label>连接别名 '+selectBox('cluster',p,p[0])+'</label>'+button('register','注册或复查','',true)+'</div><small>样例不连接集群。真实连接只读取版本及 kube-system 身份。登记不会授予交付权限。</small></section>':'')
}
// A name match provides a timeline only, never a cross-system identity binding.
function identityTimeline(cluster,review,receipts=[]){
 const delivery=receipts.map(e=>e.receipt).filter(r=>r?.mode==='Simulation'&&r.outcome==='Succeeded'&&
   r.deployment?.some(t=>t.name===cluster.name&&t.state==='Succeeded'&&t.completed===6)&&Number.isFinite(Date.parse(r.finished)))
   .sort((a,b)=>Date.parse(b.finished)-Date.parse(a.finished))[0]
 if(!delivery)return null
 const same=review?.target===cluster.name&&review.uid===cluster.uid&&review.source===cluster.source
 const after=Date.parse(review?.created)>Date.parse(delivery.finished)
 const passed=same&&after&&review.phase==='Succeeded'
 const label=passed?'交付后检查通过':!review?'尚未检查':!same?'身份不一致':!after?'需在交付后复查':
   ['Queued','Running'].includes(review.phase)?'检查进行中':'检查未通过'
 return {delivery,label,passed}
}
async function mountIdentity(){
 const host=$('identityCenter')
 if(!host)return
 const root=host.attachShadow({mode:'open'}),account=model.account,engineer=model.role==='engineer'
 const labels=['注册总览','身份核验','ACM 关联','检查历史','离线演练','验收报告']
 const tag=(v,w=false)=>'<em class="'+(w?'warn':'')+'">'+esc(v)+'</em>'
 const row=(a,b)=>'<div class="row line"><span>'+a+'</span><b>'+b+'</b></div>'
 const btn=(a,k,i=0,cls='',disabled=false)=>'<button class="'+cls+'" data-idact="'+k+'" data-idx="'+i+'" '+(disabled?'disabled':'')+'>'+a+'</button>'
 const note=t=>'<div class=note>'+t+'</div>',time=t=>esc(new Date(t).toLocaleString())
 let data,locked=false,filter=-1,detail=-1
 async function call(body,zip=false){
  const r=await fetch('/api/v1/identity-review'+(zip?'.zip':''),{method:body?'POST':'GET',headers:{...(sso?{}:{Authorization:'Bearer '+key}),'Content-Type':'application/json'},cache:'no-store',body:body?JSON.stringify(body):undefined})
  if(!r.ok)throw Error(r.status===409?'记录已变化或正在维护，请刷新后核对。':'操作未确认，请刷新并检查登录状态。')
  return zip?r.blob():r.json()
 }
 function draw(){
  const {clusters:cs,history,links,drills:d,scenes,steps}=data
  const sel=Math.max(0,cs.findIndex(x=>x.name===identityName)),c=cs[sel],p=identityPage
  const latest=x=>history.find(t=>t.target===x.name)
  const ok=x=>{const t=latest(x);return t?.phase==='Succeeded'&&t.uid===x.uid&&t.source===x.source}
  const nav=labels.map((x,i)=>btn(x,'page',i,p===i?'active':'')).join('')
  const stats=[['已注册集群',cs.length,'项目 '+account],['登记身份一致',cs.filter(ok).length,'最近检查通过且 UID、来源一致'],['ACM 待核实',links.length,'共享样例 · 仅按名称对应'],['演练已验证',d.progress.filter(n=>n===6).length+' / 8','服务端修订 '+d.revision]]
  let body=''
  if(p<3&&c){
   const t=latest(c),l=links.find(x=>x.name===c.name)
   const view=t?btn(esc(t.id.slice(0,12))+' ↗','detail',history.indexOf(t)):'暂无检查'
   const action=engineer?btn('加入检查队列 →','queue',sel,'on'):''
   const left='<article><h2>项目集群</h2><p>选择记录查看身份与检查证据</p>'+cs.map((x,i)=>btn('<div class=line>'+esc(x.name)+tag(ok(x)?'登记一致':'待核实',!ok(x))+'</div><small>'+esc(x.source==='Fixture'?'离线样例':'只读 API')+'</small>','select',i,'pick '+(i===sel?'sel':''))).join('')+note('注册身份、当前健康和交付资格分别核对。')+'</article>'
   const timeline=identityTimeline(c,t,model.planning?.receipts)
   const evidence=timeline&&p<2?'<section class="note">'+
    '<div class="line"><b>最近同名模拟交付</b>'+tag(timeline.label,!timeline.passed)+'</div>'+
    row('批次',esc(timeline.delivery.execution))+row('交付完成',time(timeline.delivery.finished))+
    row('最近检查入队',t?time(t.created):'暂无记录')+
    '<small>仅按名称对照时间。集群身份与 ACM 关联仍需分别核实。</small></section>':''
   const content=p===0?row('注册 UID',esc(c.uid))+row('Kubernetes 版本',c.source==='Fixture'?'未实测 · offline':esc(c.version))+row('最近成功读取',time(c.checked))+row('最近任务',view)+note('历史读取成功仅说明当时的身份检查结果。')+btn('核对身份','page',1)+' '+action:
    p===1?row('当前登记 UID',esc(c.uid))+row('最近入队 UID',esc(t?.uid||'—'))+row('来源 · 入队 / 当前',esc((t?.source||'—')+' / '+c.source))+row('最近结果',esc(t?.phase||'未检查'))+row('执行证据',view)+note('复查时重新读取 UID 与来源，出现差异时停止检查。')+action:
    l?row('共享 Hub / 集群集',esc(l.hub+' / '+l.clusterSet))+row('注册 UID',esc(c.uid))+row('PlacementDecision',esc(l.decision||'未选中'))+row('storefront 固定样例',l.candidate?'模拟候选':'非候选')+note('仅名称对应。ManagedCluster 与原生登记属于不同身份来源，尚未证实跨系统映射。'):note('缺少可核实的样例映射。')
   body='<div class=grid>'+left+'<article><h2>'+esc(c.name)+' · '+labels[p]+'</h2>'+evidence+content+'</article></div>'
  }else if(p<3)body=note('暂无登记，请先选择下方预置连接。')
  if(p===3){
   const t=history[detail]
   body='<article><div class=line><h2>只读检查历史 · 最近 200 条</h2><div class=chips>'+btn('全部','filter',-1,filter<0?'on':'')+cs.map((x,i)=>btn(esc(x.name),'filter',i,filter===i?'on':'')).join('')+'</div></div>'
   if(t)body+=note(esc(t.target+' · '+t.id+' · '+t.phase))+row('入队身份',esc(t.uid+' / '+t.source))+'<pre style="white-space:pre-wrap">'+esc(t.logs.join('\n'))+'</pre>'+(model.queue.some(x=>x.id===t.id)?btn('定位执行任务','locate',detail,'on'):'')+btn('返回列表','filter',filter)
   else body+=history.map((x,i)=>filter>=0&&cs[filter]?.name!==x.target?'':row(esc(x.target)+'　'+tag(x.phase,x.phase!=='Succeeded')+'　'+time(x.created),btn(esc(x.id.slice(0,12))+' ↗','detail',i))).join('')||note('暂无检查')
   body+='</article>'
  }
  if(p===4){
   const i=identityScene??d.events.at(-1)?.scene??0,n=d.progress[i],v=scenes[i]
   body='<div class=grid><article><h2>故障场景</h2>'+scenes.map((x,j)=>btn('<div class=line>0'+(j+1)+'　'+esc(x[0])+tag(d.progress[j]+'/6')+'</div>','scene',j,'pick '+(i===j?'sel':''))).join('')+'</article><article><div class=line><h2>'+esc(v[0])+'</h2>'+tag(n===6?'验证通过':n===0?'待注入':n<4?'故障已注入':'已恢复',n>0&&n<4)+'</div><p>public-lab · 独立样例，不修改登记与任务</p><div class=steps>'+steps.map((x,j)=>'<span class="'+(j<n?'done':j===n?'now':'')+'">'+(j+1)+' '+x+'</span>').join('')+'</div>'+row(esc(v[1])+' · 基线 / 当前',esc(String(data.base[v[1]])+' / '+d.samples[i][v[1]]))+(n>=2?note('故障诊断 · '+esc(v[3])):'')+(n>=3?row('恢复措施',esc(v[4])):'')+(n===3?'<p><label><input type=checkbox> 已核对影响，确认模拟恢复</label></p>':'')+(n>=5?note('服务端已核对样例与原始基线一致。'):'')+(engineer?btn(steps[n]||'新一轮演练','step',i,'on',n===3):'')+'<h3 style="margin-top:20px">最近操作</h3>'+d.events.filter(e=>e.scene===i).slice(-6).reverse().map(e=>row(esc(e.step),time(e.at))).join('')+'</article></div>'
  }
  if(p===5)body='<article><h2>注册身份验收　'+tag('NOT_TESTED',true)+'</h2>'+note('项目密钥签署六份文件的摘要清单。报告包含当前登记、最近 200 条只读任务、共享样例关联和离线演练。现场未实测。')+row('检查记录',history.length+' 条 Review')+row('演练事件',d.events.length+' 条')+row('签名算法','Ed25519 / SHA-256')+btn('下载签名验收包','zip',0,'on')+' '+btn('打开验签工具','verify')+'</article>'
  root.innerHTML='<style>*{box-sizing:border-box}:host{display:block;margin:0;background:#f3f6fa;color:#142d49;font:15px/1.6 system-ui}main{max-width:1250px;margin:auto;padding:28px}header,.line,nav,.chips{display:flex;align-items:center;gap:10px;flex-wrap:wrap}header,.line{justify-content:space-between}h1,h2,h3,p{margin:0 0 8px}h1{font-size:27px}h2{font-size:20px}small,p{color:#526d88;font-size:14px}button,input{font:inherit}button{background:white;border:1px solid #cbd9e9;color:#173c64;border-radius:8px;padding:9px 15px;cursor:pointer;font-weight:550}button:hover{box-shadow:0 0 0 2px #95baff}button.on{background:#155cd4;color:white;border-color:#155cd4}button:disabled{opacity:.45;cursor:default}article,.stat{border:1px solid #d9e4ef;border-radius:14px;background:white;padding:22px;min-width:0;overflow-wrap:anywhere}.stats,.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:15px;margin:20px 0}.stat:first-child{background:linear-gradient(125deg,#102b50,#096879);color:white}.stat:first-child small{color:#cdf6ff}.stat b{display:block;font-size:32px}.stat{padding:16px 22px}.grid{grid-template-columns:1fr 2fr}nav{border-bottom:1px solid #cedbeb}nav button{border:0;background:none;border-radius:0;padding:12px 16px}nav .active{color:#125dda;border-bottom:3px solid}em{font-style:normal;font-size:13px;color:#08735f;background:#dff6ee;padding:4px 9px;border-radius:6px}.warn{color:#994613;background:#fff0d8}.row{border-top:1px solid #e2eaf1;padding:13px 0}.pick{display:block;text-align:left;width:100%;padding:16px;margin:12px 0}.sel{background:#eff6ff;border-color:#1967e6}.note{background:#ecf4ff;color:#224f85;padding:14px;border-radius:9px;margin:15px 0}code{font-size:14px}section{margin-top:20px}.steps{display:flex;gap:6px;margin:20px 0}.steps span{flex:1;border-top:4px solid #ccd9e9;padding-top:7px;font-size:14px}.steps .done{border-color:#05967d;color:#007563}.steps .now{border-color:#1763db;color:#1763db}#msg{color:#006856;margin:12px 0}input{max-width:100%} @media(max-width:760px){.stats{grid-template-columns:1fr 1fr}.grid{grid-template-columns:1fr}main{padding:12px}.steps{flex-wrap:wrap}.steps span{min-width:26%}h1{font-size:22px}}</style><div class=line><p>注册身份核验　/　项目 '+esc(account)+'</p><div class=chips>'+btn('导出追溯 JSON','trace')+btn('签名验收报告 ↗','page',5,'on')+'</div></div><div class=stats>'+stats.map(x=>'<div class=stat>'+x[0]+'<b>'+x[1]+'</b><small>'+esc(x[2])+'</small></div>').join('')+'</div><nav>'+nav+'</nav><section>'+body+'</section>'
 }
 root.addEventListener('change',e=>{if(e.target.type==='checkbox'&&engineer)root.querySelector('[data-idact=step]').disabled=!e.target.checked})
 root.addEventListener('click',async e=>{
  const b=e.target.closest('button')
  if(!b||locked||busy)return
  const a=b.dataset.idact,i=Number(b.dataset.idx)
  if(a==='page'){identityPage=i;detail=filter=-1}
  if(a==='select')identityName=data.clusters[i].name
  if(a==='scene')identityScene=i
  if(a==='filter'){filter=i;detail=-1}
  if(a==='detail'){identityPage=3;detail=i}
  if(a==='locate'){reviewFocus=data.history[i].id;opsFilter=0;tvPage=3;tab='queue';return render()}
  if(a==='queue'){
   identityName=data.clusters[i].name
   return request('review-cluster',{name:identityName,key:crypto.randomUUID().replaceAll('-','').slice(0,24)},'queue')
  }
  if(a==='trace')return tvAction({tv:'export'})
  if(a==='verify')return launchVerifier('open')
  locked=true
  try{
   if(a==='step'){
    const d=data.drills,n=d.progress[i]%6+1
    data.drills=await call({scene:i,n,revision:d.revision,confirmed:n===4&&!!root.querySelector('input:checked')})
   }
   if(a==='zip'){
    const file=await call(null,true)
    if(!host.isConnected)return
    const link=document.createElement('a')
    link.href=URL.createObjectURL(file);link.download=account+'-identity-signed.zip'
    link.click();setTimeout(()=>URL.revokeObjectURL(link.href),60000)
   }
   draw()
  }catch(err){notify(err.message)}finally{locked=false}
 })
 root.textContent='正在读取登记和检查证据…'
 host.liveRead=async signal=>{
  const latest=await call()
  if(signal.aborted||!host.isConnected||root.querySelector('dialog[open],input:checked'))return false
  if(JSON.stringify(latest)!==JSON.stringify(data)){data=latest;draw()}
 }
 try{data=await call();draw()}catch(err){root.textContent=err.message}
}
// Operations views share the authenticated workspace and existing transfer monitor.
let opsPage=0,opsFilter=0
const opsTitles=['主机资源','容器与服务','数据库','Git 仓库','恢复与传输','Ansible 巡检']
const opsTime=t=>new Date(t*1000).toLocaleString()
const opsCard=(title,body)=>'<section class="panel opCard"><h2>'+title+'</h2>'+body+'</section>'
const opsRow=(title,desc,value)=>'<div class="entry"><div><b>'+esc(title)+'</b><small>'+esc(desc)+'</small></div>'+value+'</div>'
const opsLink=(title,i)=>'<button data-ops="'+i+'">'+title+'</button>'
const opsMeter=(title,n,desc)=>'<div class="space"><b>'+title+'</b><small>'+esc(desc)+'</small><b>'+Number(n).toFixed(1)+'%</b></div><progress max="100" value="'+Number(n)+'"></progress>'
const opsActive=q=>q.filter(t=>['Running','Queued','Cancelling'].includes(t.phase))
function opsFlags(t,now){
 const age=now-Date.parse(t.updated||t.created)/1000
 const last=t.logs.at(-1)||''
 if(t.phase==='Queued'&&age>300)return '排队超过 5 分钟 · 检查同租户前序任务与领取状态'
 if(t.phase==='Running'&&age>(t.kind==='Release'?75:300))return '进展待核对 · 检查执行器和子进程，勿重复提交'
 if(t.phase==='Cancelling'&&age>60)return '取消等待超过 1 分钟 · 检查进程退出状态'
 if(t.phase!=='Failed')return ''
 if(last.includes('Timed out'))return '执行超时 · 检查执行环境及资源'
 if(last.includes('Interrupted on restart'))return '重启中断 · 重试前核对已完成操作'
 if(last.includes('Identity or plan changed'))return '身份或计划变化 · 重新核对目标及审批版本'
 return '执行失败 · 核对原始日志和执行环境'
}
function opsWorker(clock,active){
 if(!clock?.alive)return '执行线程不可用'
 if(!clock.poll||clock.now-clock.poll>30)return active?'正在处理 · 核对任务进展':'轮询延迟 · 检查执行线程及数据库'
 return '轮询正常'
}
function opsEngine(){
 const c=model.opsClock, status=opsWorker(c,opsActive(model.queue).length)
 const ver=model.ops?.nodes[0].probe
 return opsCard('执行器健康',opsRow('租户执行线程',c?.poll?'最近轮询 '+opsTime(c.poll):'暂无轮询记录',badge(status,status==='轮询正常'))+
 (model.ops?opsRow('Engine → EE','最近巡检 · 身份、工具链及通信',badge(ver?'Ansible '+ver:'探测失败',!!ver)):'')+
 '<small>任务运行期间轮询可能延后。只读探测未执行发布。</small>')
}
function opsStamp(){
 const o=model.ops
 if(!o)return '<p class="note">暂无平台采样。仅 north 工程师可查节点数据。</p>'
 const age=model.opsClock.now-o.at
 return '<div class="space note">节点采样 · '+opsTime(o.at)+'　Ansible 每 '+(model.opsPolicy?.minutes||15)+' 分钟'+badge(age<0||age>60*((model.opsPolicy?.minutes||15)+3)?'采样过期或时钟异常':'采样在有效期内',age>=0&&age<=60*((model.opsPolicy?.minutes||15)+3))+'</div>'
}
function opsHost(h){
 return opsCard('主机资源 · RHEL '+esc(h.os),opsMeter('CPU',h.cpu,h.cores+' vCPU · 单秒')+opsMeter('内存',100*(1-h.available/h.total),'可用 '+(h.available/1024).toFixed(2)+' GiB')+opsMeter('磁盘',h.disk,'/home 可用 '+h.free+' GiB')+
 '<small>负载 '+h.load.join(' / ')+'　Swap '+h.swap+' MiB</small>')
}
function opsVault(){
 const v=transferState
 if(!v?.fresh)return '等待节点 EE 更新'
 return Object.entries(v.stores).map(([id,r])=>opsRow(vNames[id],r.online?r.free+' GiB 可用':'',badge(r.online?'在线':r.configured?'离线':'未配置',r.online))).join('')
}
function opsFind(o){
 const a=[],h=o.host
 if(model.podRuntime?.stale)a.push("容器状态待核实")
 else if(model.podRuntime?.count)a.push("容器异常 "+model.podRuntime.count+" 项")
 if(h.cpu>=85||100*h.available/h.total<=15||h.disk>=80)a.push('主机资源达到关注阈值')
 if(!h.active||!h.enabled||!h.dr)a.push('服务状态或自启项异常')
 for(const n of o.nodes){
  if(n.http!==200||n.issues.length||(!model.podRuntime&&(n.containers.length!==4||n.containers.some(c=>c[1]!=='running'||c[3]==='true'))))a.push(n.port+' 接口、容器或探测异常 '+n.issues.join(' '))
  if(n.db?.blocked)a.push(n.port+' 数据库存在阻塞')
  if(Object.values(n.git).filter(Boolean).length!==4)a.push(n.port+' Git 完整性待核对')
  if(Object.keys(n.tables).length<3||Object.values(n.tables).some(v=>!v))a.push(n.port+' 数据库覆盖待核对')
 }
 return a
}
function overview(){
 const o=model.ops,q=model.queue
 const card=(title,n,d,attr)=>'<button class="opTile" '+attr+'>'+title+' ↗<strong>'+esc(n)+'</strong><small>'+esc(d)+'</small></button>'
 const a=o?opsFind(o):[]
 return opsStamp()+'<div class="opTiles">'+
 (o?card('平台实例',o.nodes.filter(n=>n.http===200).length+' / '+o.nodes.length,'认证接口可达','data-ops="1"'):'')+
 card('执行队列',opsActive(q).length+' 活动',q.filter(t=>t.phase==='Failed').length+' 失败 · 近期 '+q.length+' 条','data-tab="queue"')+
 (o?card('Git 完整性',o.nodes.flatMap(n=>Object.values(n.git)).filter(Boolean).length+' / '+o.nodes.length*4,'主实例及隔离副本','data-ops="3"'):'')+
 card('租户备份',model.backups.length,model.backups.filter(b=>b.state==='Requested').length+' 等待恢复复核','data-tab="backups"')+
 '</div><div class="opGrid">'+(o?opsHost(o.host):'')+opsEngine()+
 (o?opsCard('Ansible 自动巡检',a.map(x=>'<p>'+esc(x)+'</p>').join('')||'<p>本次采样未触发平台异常规则</p>')+
 opsCard('节点备份仓库','<div id="opsVault">'+opsVault()+'</div>'):'')+
 opsCard('近期任务',q.slice(0,3).map(t=>opsRow(t.target,new Date(t.created).toLocaleString(),badge(opsFlags(t,model.opsClock.now)||({Succeeded:'完成',Queued:'排队中',Running:'执行中',Cancelled:'已取消',Cancelling:'取消中'})[t.phase]||t.phase,t.phase==='Succeeded'))).join('')+'<button data-tab="queue">中文时间线 →</button>')+
 opsCard('项目与交付',opsRow('Git 主分支',model.repository.head.slice(0,8),model.jobs.length+' 条发布记录')+opsRow('应用交付',Object.keys(model.multi?.apps||{}).length+' 个应用',Object.keys(model.multi?.cells||{}).length+' 个实例')+'<button data-tab="deploy">安装向导</button> <button data-tab="multi">应用交付</button>')+'</div>'+
 (o?'<div class="row">'+opsLink('巡检计划',5)+opsLink('恢复与传输',4)+'</div>':'')+
 '<details class=panel><summary>快速开始与历史作业事件</summary>'+originalOverview()+'</details>'
}
function runtimePanel(rt){
 if(!rt)return ''
 if(rt.stale)return '<section class="card"><h2>Pod 与容器运行状态</h2>采样缺失或超过 45 秒 · 待核实，已有告警不会自动解除</section>'
 const chip=(text,bg,fg)=>'<span style="padding:4px 9px;border-radius:6px;background:'+bg+';color:'+fg+';font-weight:600">'+esc(text)+'</span>'
 const good=t=>chip(t,'#dbf6ef','#006759'),bad=t=>chip(t,'#ffebe5','#a23312')
 return '<section class="card" data-runtime style="margin:14px 0;padding:18px;background:white;border:1px solid #d4e1ed;border-radius:14px">'+
 '<div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap"><strong style="font-size:17px">Pod 与容器运行状态</strong>'+
 (rt.count?bad(rt.count+' 项异常'):good('业务正常'))+'<span style="margin-left:auto;color:#496380">核心组件 '+rt.ready+' / '+rt.total+'　·　'+new Date(rt.at*1000).toLocaleTimeString('zh-CN',{hour12:false,timeZone:'Asia/Shanghai'})+' 北京时间</span></div>'+
 rt.rows.map(r=>'<div style="border-top:1px solid #deE7f2;margin-top:12px;padding-top:12px;display:flex;align-items:center;gap:12px;flex-wrap:wrap">'+
 '<b style="min-width:80px">'+esc(r.label)+'</b>'+chip('Podman · '+r.raw,'#edf2f8','#425976')+
 (r.trial?'':(r.ready.length===4?good:bad)(r.ready.length+'/4 运行')+'<span>'+esc(r.ready.join(' · '))+'</span>')+
 (r.stopped?chip((r.trial?'预演已停':'回滚保留 · 主动停止')+' × '+r.stopped,'#eaf2ff','#184f9a'):'')+
 r.faults.map(bad).join('')+'</div>').join('')+
 '<div style="margin-top:14px;color:#516886;font-size:13px">仅排除已登记且按计划停止的容器。组件缺失、异常退出和健康检查失败进入「容器异常」规则。</div></section>'
}
function health(){
 const status=runtimePanel(model.podRuntime)
 const o=model.ops
 if(!o)return status+opsStamp()
 const h=o.host, cfg=model.opsPolicy||{},mins=cfg.minutes||15
 const names=o.nodes.map(n=>n.port===58769?'主实例':'隔离 '+String.fromCharCode(65+n.port-61269))
 const each=fn=>o.nodes.map((n,i)=>opsCard(names[i]+' · '+n.port,fn(n))).join('')
 const view=[
 ()=>opsHost(h)+opsCard('用户服务',opsRow('Portal','aevp-current',badge(h.active?'运行中':'未运行',h.active))+opsRow('开机自启','当前服务',badge(h.enabled?'已启用':'未启用',h.enabled))+opsRow('灾备服务','aevp-dr',badge(h.dr?'运行中':'未运行',h.dr)))+opsEngine(),
 ()=>each(n=>opsRow('认证接口','按原 Host 探测',badge(n.http||'未响应',n.http===200))+n.containers.map(([name,state,restarts,oom,date,time,zone])=>opsRow(name,date+' '+time.slice(0,8)+' '+zone+' · 重启 '+restarts,badge(oom==='true'?'OOM':state==='running'?'运行中':state,state==='running'&&oom!=='true'))).join('')),
 ()=>each(n=>(n.db?opsRow('PostgreSQL '+n.db.version,'连接 '+n.db.used+' / '+n.db.limit+'（含巡检）',badge(n.db.blocked+' 阻塞',!n.db.blocked)):'查询失败')+Object.entries(n.tables).map(([k,v])=>opsRow(k==='aevp_a1'?'north':k==='aevp_b2'?'south':'验证库','public 表数',String(v))).join('')+'<small>未复算数据指纹</small>'),
 ()=>each(n=>Object.entries(n.git).map(([k,v])=>opsRow(k,v?.slice(0,12)||'无摘要',badge(!v?'未通过':v===o.nodes[0].git[k]?'与主实例一致':'版本不同',!!v&&v===o.nodes[0].git[k]))).join('')||'采集失败'),
 ()=>opsCard('隔离恢复',o.nodes.slice(1).map((n,i)=>opsRow(names[i+1],n.port+' · 仅节点本地',badge(n.http===200?'接口可达':'待检查',n.http===200))).join('')+'<button data-tab="backups">备份与恢复</button>')+opsCard('节点备份仓库','<div id="opsVault">'+opsVault()+'</div>'),
 ()=>opsCard('定时巡检 · Ansible','<p>节点每分钟检查调度。只读采集，不执行修复。</p><div class=row>'+[5,15,60].map(m=>'<button data-period="'+m+'" class="'+(m===mins?'primary':'')+'">每 '+m+' 分钟</button>').join('')+'</div><p>点击周期即保存。策略随主容器重建恢复默认 15 分钟。</p>'+(cfg.requested>o.at?'<p>已申请，稍后刷新核对采集时间</p>':'<button data-sample>申请立即巡检</button>'))+opsCard('规则与结果','<p>CPU ≥ 85% · 可用内存 ≤ 15% · 磁盘 ≥ 80% · 阻塞、接口、容器、Git 与执行器探测</p>'+ (opsFind(o).map(x=>'<div class=note>'+esc(x)+'</div>').join('')||badge('采样未触发异常',true)))
 ]
 return status+opsStamp()+'<div class="row opTabs">'+opsTitles.map((t,i)=>'<button class="'+(opsPage===i?'primary':'')+'" data-ops="'+i+'">'+t+'</button>').join('')+'</div><div class=opGrid>'+view[opsPage]()+'</div>'
}
function opsLine(line,date){
 const msg=line.replace(/^\d\d:\d\d:\d\d UTC /,'')
 const zh={'Queued':'任务已入队','Explicit retry':'已明确申请重试','Identity verified. Starting fixed Ansible check':'身份与计划核对通过，启动 Ansible 检查','Ansible checks passed. No cluster writes':'检查通过，未写入集群','Timed out':'执行超时','Playbook failed':'剧本执行失败','Interrupted on restart':'重启时任务中断','Local execution error':'本地执行异常','Identity or plan changed':'身份或计划已变化','Starting approved offline deployment':'启动已批准的离线部署','Simulation completed. NOT_TESTED':'演练完成，现场未实测','Stopped before commit':'提交前停止','Cancelled':'已取消'}
 return '<div class=opStep><small>'+esc(scanLineTime(line,date))+'</small>'+esc(zh[msg]||msg.replace('Claimed by ','执行器已领取 · ').replace(/ · (\d)\/6$/,' · 部署阶段 $1/6'))+'</div>'
}
const tvFaults=[['排队积压','排队 8 分钟，超过 5 分钟提示线','核对前序任务与领取状态','模拟前序任务结束','等待原任务领取'],['执行超时','Ansible 校验超时','核对资源、执行环境和已完成操作','模拟恢复执行环境','模拟重试'],['重启中断','执行器重启，任务中断','核对原任务结果与目标版本，避免重复写入','模拟核实无副作用','模拟重试'],['心跳过期','空闲时已 300 秒未轮询','核对执行线程和数据库连接','模拟恢复轮询','复查心跳']]
const tvScenes=['queue','timeout','restart','heartbeat'],tvSteps=['inject','diagnose','assess','repair','retry','verify']
let reviewFocus=''
let tvPage=0,tvScene=0,tvQuery='',tvTarget='',tvId=''
function tvRows(){
 return model.queue.filter(t=>t.kind==='Release'&&(!tvTarget||t.target===tvTarget)&&[t.target,t.id,t.release?.job,t.release?.revision,t.phase].join(' ').toLowerCase().includes(tvQuery.trim().toLowerCase()))
}
function tvList(){
 const rows=tvRows(),t=rows.find(x=>x.id===tvId)||rows[0]
 if(!t)return '<p>近期队列没有匹配的发布校验。可清除筛选或查看历史作业。</p>'
 const r=t.release||{}
 const same=r.revision?model.queue.filter(x=>x.kind==='Release'&&x.release?.revision===r.revision):[]
 const head=model.repository?.head
 const relation=!head||!r.revision?'提交待核实':head===r.revision?'与当前主分支一致':'与当前主分支不同'
 const summary='<div class="note" style="margin-top:16px;overflow-wrap:anywhere"><b>'+esc(t.target)+' · '+esc(t.phase)+'</b>　'+relation+
  '<br>所选提交 '+esc(r.revision?.slice(0,12)||'未知')+'　当前主分支 '+esc(head?.slice(0,12)||'未知')+
  (same.length?'<br>近期同提交任务 '+same.length+' 条 · '+new Set(same.map(x=>x.target)).size+' 个目标　当前筛选 '+rows.length+' 条':'')+'</div>'
 return summary+'<div class=tvGrid><div>'+rows.map(x=>'<button class="tvItem '+(x===t?'primary':'')+'" data-tv=select data-id="'+esc(x.id)+'">'+esc(x.target)+' · '+esc(x.phase)+'<br>Git '+esc(x.release?.revision?.slice(0,12)||'未知')+' · '+esc(x.release?.replicas??'—')+' 副本</button>').join('')+'</div><div><h2>执行证据</h2><p>作业 '+esc(r.job||'未关联')+'</p><p>提交 '+esc(r.revision||'未记录')+'</p><p>'+esc([r.delivery,r.automation].filter(Boolean).join(' · '))+' · 校验成功不代表已写入集群</p><button data-tv=commit '+(!r.revision?'disabled':'')+'>查看同提交作业</button> <button data-tv=clock>切换 '+(scanUI.utc?'本地时间':'UTC')+'</button>'+opsQueueRows([t])+'</div></div>'
}
function tvDrill(){
 const state=model.taskDrills
 if(!state)return '<p>需要工程师权限</p>'
 const f=tvFaults[tvScene],runs=state.runs.filter(x=>x.scene===tvScenes[tvScene]),run=runs[0],n=run?.events.length||0
 const labels=['注入模拟故障','查看诊断','核对影响',f[3],f[4],'验证恢复']
 const result=['原任务已领取，无重复入队','重试校验通过','新尝试完成，原记录保留','轮询恢复，未补发任务'][tvScene]
 return '<div class=row>'+tvFaults.map((x,i)=>'<button class="'+(tvScene===i?'primary':'')+'" data-tv=scene data-i="'+i+'">'+x[0]+'</button>').join('')+'</div><p class=note>独立模拟 · 进度按项目保存，不操作真实队列</p><div class=tvGrid><div><h2>'+f[0]+' · '+n+'/6</h2>'+
 (n?'<p>'+f[1]+'</p>':'')+(n>=2?'<p>'+f[2]+'</p>':'')+(n>=3?'<p>'+['后续任务等待，保留原队列','超时结果待核实，先排除仍在执行','确认原执行器已退出并核对目标状态','失去观测，不能据此判断作业失败'][tvScene]+'</p>':'')+
 (n===4?'<p><label><input id=tvConfirm type=checkbox> 已核对原任务状态和影响，确认模拟操作</label></p>':'')+
 (n===6?'<p class=note>模拟恢复通过 · '+result+'</p>':'')+
 '<button class=primary data-tv=step '+(n===4?'disabled':'')+'>'+(labels[n]||'新一轮演练')+'</button> <button data-tv=exit>退出模拟</button></div><div><h2>演练记录</h2>'+runs.map((x,i)=>'<details '+(!i?'open':'')+'><summary>#'+x.id+' · '+x.events.length+'/6</summary>'+x.events.map((ev,k)=>'<p>'+opsTime(ev.at)+' · '+labels[k]+'</p>').join('')+'</details>').join('')+'</div></div>'
}
function queue(){
 const filters='<div class=row>'+['全部','活动','需检查'].map((s,i)=>'<button class="'+(opsFilter===i?'primary':'')+'" data-opsfilter="'+i+'">'+s+'</button>').join('')+'</div>'
 const q=model.queue,now=model.opsClock.now
 return '<div class=opGrid>'+opsEngine()+opsCard('任务诊断',opsRow('租户串行执行','近期 '+q.length+' 条 · '+q.filter(t=>t.phase==='Failed').length+' 失败',badge('活动 '+opsActive(q).length,!opsActive(q).length))+'<p>数据截至 '+opsTime(now)+'</p><button data-tv=export>导出近期执行任务 JSON</button><small style="display:block;margin-top:8px">含全部近期任务（最多 60 条）及演练记录，不受筛选影响</small>')+'</div><section class=panel><div class=row>'+['发布追溯','自动巡检','异常演练','执行任务'].map((x,i)=>'<button class="'+(tvPage===i?'primary':'')+'" data-tv=page data-i="'+i+'">'+x+'</button>').join('')+'</div><hr>'+
 [()=>'<div class=row><input id=tvQuery placeholder="目标、Git、作业或任务 ID" value="'+esc(tvQuery)+'"><select id=tvTarget><option value="">全部目标</option>'+[...new Set(q.filter(t=>t.kind==='Release').map(t=>t.target))].map(x=>'<option '+(x===tvTarget?'selected':'')+'>'+esc(x)+'</option>').join('')+'</select><button data-tv=clear>清除筛选</button><button data-tab=jobs>历史作业</button></div><div id=tvList>'+tvList()+'</div>',()=>filters+(scanHistory()||'<p>当前身份暂无巡检视图</p>'),tvDrill,()=>filters+(reviewFocus?'<p class=note>本次只读检查 · '+esc(reviewFocus)+' <button data-tv=unfocus>显示全部任务</button> <button data-tab="clusters">返回注册记录</button></p>'+opsQueueRows(q.filter(t=>t.kind==='Review'&&t.id===reviewFocus)):opsQueueRows(q.filter(t=>!opsFilter||(opsFilter===1?opsActive([t]).length:opsFlags(t,now)))))][tvPage]()+'</section>'
}
document.addEventListener('input',e=>{
 if(e.target.id==='tvConfirm')document.querySelector('[data-tv=step]').disabled=!e.target.checked
 if(['tvQuery','tvTarget'].includes(e.target.id)){
 tvQuery=$('tvQuery').value;tvTarget=$('tvTarget').value;tvId='';$('tvList').innerHTML=tvList()
 }
})
function tvAction(d){
 switch(d.tv){
 case 'step':{
 const state=model.taskDrills,scene=tvScenes[tvScene],n=(state.runs.find(x=>x.scene===scene)?.events.length||0)%6
 if(n===4&&!$('tvConfirm')?.checked)return
 return request('task-drill',{scene,step:tvSteps[n],revision:state.revision,confirmed:n===4})}
 case 'export':{
 const a=document.createElement('a')
 a.href=URL.createObjectURL(new Blob([JSON.stringify({at:model.opsClock.now,scope:"近期执行队列（最多60条，不受筛选影响）",count:model.queue.length,releaseTasks:model.queue.filter(t=>t.kind==="Release"),reviewTasks:model.queue.filter(t=>t.kind==="Review"),installationTasks:model.queue.filter(t=>t.kind==="Installation"),simulations:model.taskDrills},null,2)],{type:'application/json'}))
 a.download='task-trace.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000);return}
 case 'scene':tvScene=+d.i;break
 case 'unfocus':reviewFocus='';break
 case 'page':reviewFocus='';tvPage=+d.i;break
 case 'exit':tvPage=0;break
 case 'select':tvId=d.id;break
 case 'clock':scanUI.utc=!scanUI.utc;break
 case 'commit':{
  const rows=tvRows(),selected=rows.find(x=>x.id===tvId)||rows[0]
  if(!selected?.release?.revision)return
  tvId=selected.id
  tvQuery=selected.release.revision
  tvTarget=''
  break
 }
 case 'job':tab='queue';tvPage=0;tvQuery=d.id;tvTarget=tvId='';break
 case 'clear':tvTarget=tvQuery=tvId='';break
 }
 render()
}
function opsQueueRows(rows){
  const labels={Queued:'排队中',Running:'执行中',Cancelling:'正在取消',Cancelled:'已取消',Failed:'失败',Succeeded:'完成'}
  return '<section class="panel"><div class="space"><h2>执行任务</h2>'+
    badge('活动 '+model.queue.filter(t=>['Running','Queued','Cancelling'].includes(t.phase)).length,true)+'</div>'+
    '<p>每个租户串行执行。显示活动任务和近期记录，活动时自动刷新。</p>'+
    (rows.map((t,i)=>'<div class="entry"><div><b>'+esc(t.target)+' · '+(t.kind==='Review'?'只读检查':t.kind==='Installation'?(model.planning.deployments.some(d=>d.id===t.id)?'部署演练':'安装预检'):'发布校验')+
      '</b><small>'+new Date(t.created).toLocaleString()+' · '+esc(t.id)+' · 总历时 '+Math.max(0,((new Date(t.updated)-new Date(t.created))/1000)).toFixed(1)+' s</small></div><div class="row">'+badge(labels[t.phase],t.phase==='Succeeded')+
      (['Queued','Running'].includes(t.phase)?button('cancel','取消任务',t.id):
      ['Cancelled','Failed'].includes(t.phase)?(model.planning.deployments.some(d=>d.id===t.id)?'<button data-tab="deploy">查看部署确认</button>':button('retry','重试',t.id)):'')+'</div>'+
      (opsFlags(t,model.opsClock.now)?'<div class=note>'+esc(opsFlags(t,model.opsClock.now))+'</div>':'')+
      '<details '+(!i?'open':'')+'><summary>中文时间线 · '+(scanUI.utc?'UTC':'本地时间')+'</summary>'+t.logs.map(l=>opsLine(l,t.created)).join('')+'</details><details><summary>执行日志 · 原文</summary><pre>'+esc(t.logs.join('\n'))+'</pre></details></div>').join('')||
    '<p>当前筛选无匹配任务。</p>')+'</section>'
}
function jobs(){
  return '<div class="panel"><div class="space"><h2>发布演练 · '+model.repository.head.slice(0,12)+'</h2><div class="row">'+
    (model.platform.deliveryEnabled?
      button('run','公有云演练','public-lab',true)+button('run','专有云演练','apsara-lab'):
      '<span class="issue">请完成平台初始化，核对目标来源与交付能力。</span>')+'</div></div>'+
    '<p>同一计划、主分支提交与目标复用作业。Local 异步执行，请到「任务与执行」查看进度，完成后刷新此页。</p>'+
    model.jobs.map(j=>'<div class="entry"><span><b>'+esc(j.sample)+'</b><small>'+esc(j.hub)+' · Git '+esc(j.revision?.slice(0,12)??'待观测')+
    '</small></span><span>'+(j.route.delivery==='Manual'?'手动交付 · '+esc(j.route.replicas)+' 副本':esc(j.gitops?.sync??'等待')+' / '+esc(j.gitops?.health??'未知'))+
    '<small>'+esc([j.route.fleet,j.route.delivery,j.route.automation].filter(Boolean).join(' · '))+'</small>'+
    '<small>作业 '+esc(j.job.slice(0,16))+'</small></span>'+(model.queue.some(t=>t.release?.job===j.job)?'<button data-tv=job data-id="'+esc(j.job)+'">追溯任务</button>':'')+badge(j.phase,j.phase==='Succeeded')+'</div>').join('')+'</div>'
}
let rcId='',rcTab=0,rcData=null,rcPage=0
const rcTime=t=>t?new Date(t*1000).toLocaleString():'未记录'
const rcSize=n=>n>=1048576?(n/1048576).toFixed(2)+' MiB':(n/1024).toFixed(2)+' KiB'
function drKeyPanel(s,m){
 if(!/^dr-[a-f0-9]{24}$/.test(s.batch)||!m.fp)return ''
 return `<section class=panel><div class=space><h2>恢复密钥管理</h2><button class=primary data-keytool="save">下载独立灾备验签与解密工具</button></div>
 <p>批次 ${esc(s.batch)} · 节点单独保管口令 · 异地保管待核实</p>
 <details><summary>核对签名公钥与口令保管位置</summary>
 <p>请通过独立渠道核对节点签名公钥指纹。口令应与恢复包分别保管。</p><code style="overflow-wrap:anywhere">${esc(m.fp)}</code>
 <p>节点文件 ~/aevp-archive/dr-center/exports/${esc(s.batch)}/passphrase</p></details>
 <details><summary>异地保管检查 · 本页人工自查</summary>
 <p>口令不在 Portal 中输入。刷新后清空勾选，在离线工具内可导出自查记录。</p>
 ${['口令与恢复包在不同位置保管','已从独立保管位置取回对应批次口令','已由第二人复核取用权限与批次'].map(t=>'<p><label><input type=checkbox data-custody> '+t+'</label></p>').join('')}
 <strong id=drCount>人工确认 0 / 3</strong> · 解密结果以离线工具为准</details>
 <div class=hint>在 Chrome 中打开下载的 HTML，选择 portable.zip，先验签，再用口令执行解密预检。不会导入镜像或切换服务。</div></section>`
}
async function downloadDrTool(){
 const {batch,portable:m}=drState
 if(!/^dr-[a-f0-9]{24}$/.test(batch)||!m||!/^[a-f0-9]{64}$/.test(m.fp))return
 try{
 const raw=Uint8Array.from(atob(DR_TOOL),x=>x.charCodeAt(0))
 const html=(await new Response(new Blob([raw]).stream().pipeThrough(new DecompressionStream('gzip'))).text())
 .replaceAll('__AEVP_BATCH__',batch).replaceAll('__AEVP_SPKI__',m.fp)
 const a=document.createElement('a')
 a.href=URL.createObjectURL(new Blob([html],{type:'text/html;charset=utf-8'}))
 a.download=batch+'-verify.html';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),60000)
 }catch{alert('下载失败，请使用支持解压的新版 Chrome。')}
}
document.addEventListener('change',e=>{
 if(e.target.matches('[data-custody]'))$('drCount').textContent='人工确认 '+document.querySelectorAll('[data-custody]:checked').length+' / 3'
})

let rdTab=0,rdFilter=0,rdLimits=[60,30,24,2]
function rdPanel(s){
 const host=$('rdHost')
 if(!host)return
 const o=s.observed,events=s.events||[]
 const stamp=t=>new Date(t).toLocaleString('zh-CN',{hour12:false,timeZone:'Asia/Shanghai'})
 const save=events.find(e=>e.step==='save'&&e.end)
 const start=Date.parse(save?.start)
 const runs=[]
 events.forEach((e,i)=>{
  if(e.step==='test'&&e.end&&events[i-1]?.step==='recover'){
   const n=(Date.parse(e.end)-Date.parse(events[i-1].start))/1000
   if(n>=0)runs.push(n)
  }
 })
 const now=s.serverTime*1000,age=(now-start)/1000
 const fresh=o&&s.online&&s.status==='已验证'&&now>=o.at*1000&&now-o.at*1000<600000
 const [rpo,rto,ttl,lead]=rdLimits,left=ttl*3600-age
 const known=age>=0&&s.status==='已验证',loss=known&&age>rpo*60
 const packed=s.portable?.batch===s.batch&&s.portable?.fp&&s.portable?.digest===s.digest
 const expiry=!known||!packed?'待核验':left<=0?'已过期':left<=lead*3600?'即将到期':'有效'
 const duration=n=>Math.floor(n/3600)+' 小时 '+Math.floor(n%3600/60)+' 分'
 const all=o?.checks||[],rows=[]
 function add(tab,name,state,text,info,extra=''){rows.push({tab,name,state,text,info,extra})}
 function compare(group,name,num,tip){
  const checks=all.filter(x=>x.group===group)
  const changes=checks.filter(x=>x.live!==x.old)
  const good=fresh&&checks.length===num&&(group!=='db'||s.copy)
  const extra=checks.map(x=>{
   const db=o.tables?.[x.name]
   return '<p><b>'+esc(x.name)+' · '+(x.live===x.old?'一致':'有差异')+'</b><br>基准　'+esc(x.old)+'<br>运行　'+esc(x.live)+(db?'<br>表数 '+db.before+' → '+db.count+' · 差异表 '+esc(db.changed.join('、')||'无'):'')+'</p>'
  }).join('')
  const diff=group==='code'?o?.changed?.join('、'):changes.map(x=>x.name).join('、')
  const sample=checks[0]
  const summary=group==='code'&&sample?'版本 '+sample.old.slice(0,12)+' → '+sample.live.slice(0,12):
   group==='records'&&sample?sample.old.split(' ·')[0]+' → '+sample.live.split(' ·')[0]:
   group==='db'&&o?.tables?Object.values(o.tables).reduce((n,t)=>n+t.count,0)+' 张表 · '+changes.length+' 个库有差异':
   (checks.length-changes.length)+' / '+num+' 一致'
  add(1,name,!good?'待核验':changes.length?'有差异':'一致',good?summary:'缺少有效对照或采集已过期',tip+(good&&diff?' · '+diff:''),extra)
 }
 add(2,'恢复包时效',expiry,known?stamp(start)+' 起算':'缺少归档时间',known?'策略到期 '+stamp(start+ttl*3600000)+' · 到期不删除文件':'需已验证批次')
 add(2,'RPO 数据窗口',!known?'待核验':loss?'超出目标':'窗口内',known?duration(age):'未知','按本批归档开始时间估算，非实际损失量')
 add(2,'RTO 业务恢复','待实测','目标 '+rto+' 分钟 · 异机未实测','同机恢复及检查 '+(runs.length?runs.join(' 秒、')+' 秒':'暂无')+'，不计入异机达标')
 compare('code','运行版本',1,'归档与运行代码清单 SHA-256 · JS / Python / HTML / CSS')
 compare('db','数据库指纹',3,'本批隔离副本与运行库 · public 表行内容，非原始转储指纹')
 compare('git','Git 主分支',4,'两租户应用仓库 main 提交，不含未提交修改')
 compare('images','容器镜像',4,'备份镜像 ID 与运行容器实际镜像 ID')
 compare('records','保管记录',1,'north 独立文件 · 条数与内容摘要')
 add(3,'恢复包归档',packed&&s.online?'已签名':'待核验',packed?'已关联本批次':'缺少本批次签名信息','签名状态来自归档记录，交付前另行独立验签')
 add(3,'异地保管',s.custodyApproved?'已复核':'待补证',s.custodyApproved?'已有真实复核记录':'未找到本批次真实批准记录','演练副本不计入，实物保管需独立确认')
 add(3,'异机接管','待实测','暂无目标机业务验收证据','外部业务卷与宿主系统单独保护')
 const pass=x=>['一致','有效','窗口内','已签名','已复核'].includes(x.state)
 const gaps=rows.filter(x=>!pass(x)).length
 const tabNames=['准备度总览','版本与数据','恢复目标','保管与接管']
 const buttons=(names,k,selected)=>names.map((v,i)=>'<button type="button" data-'+k+'="'+i+'" class="'+(i===selected?'primary':'')+'">'+v+'</button>').join('')
 const head=expiry==='已过期'?'恢复包已过期':expiry==='即将到期'?'恢复包即将到期':!fresh?'运行数据待更新':rows.some(x=>x.state==='有差异')?'当前批次未覆盖最新变更':'异机接管待验证'
 const cards=[['备份年龄',known?duration(age):'待核验'],['恢复包 · '+ttl+' 小时',expiry],['RPO · '+rpo+' 分钟',!known?'未知':loss?'超出 '+Math.ceil(age/60-rpo)+' 分钟':'窗口内'],['RTO · '+rto+' 分钟','异机未实测']]
 const entries=rows.filter(x=>(!rdTab||x.tab===rdTab)&&(!rdFilter||pass(x)===(rdFilter===2))).map(x=>{
  const color=pass(x)?'#087456':x.state==='超出目标'||x.state==='已过期'?'#aa2626':'#985008'
  return '<div style="border-top:1px solid #dae4ef;padding:13px 0;overflow-wrap:anywhere"><div class=space><b>'+x.name+'</b><strong style="color:'+color+'">'+x.state+'</strong></div><div>'+esc(x.text)+'</div><small>'+esc(x.info)+'</small>'+(x.extra?'<details><summary>查看比对依据</summary>'+x.extra+'</details>':'')+'</div>'
 }).join('')
 host.innerHTML=`<section class=panel><div class=space><h2>灾备准备度</h2><div class=row><button id=rdReload>刷新评估</button><button id=rdPolicy>评估策略</button></div></div>
 <p>北京时间 · 评估 ${stamp(now)} · 采集 ${o?stamp(o.at*1000):'暂无'} · 节点每 5 分钟采集，超过 10 分钟需重查</p>
 <div class=row>${buttons(tabNames,'rtab',rdTab)}</div>
 <div id=rdHero style="background:linear-gradient(115deg,#102b4d,#105771);color:white;padding:22px;margin:14px 0;border-radius:14px">
 ${esc(s.batch)}<div class=space><strong style="font-size:22px">${head}</strong><b>${gaps} / ${rows.length} 项需处理</b></div>
 <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(155px,1fr));gap:12px;margin-top:16px">${cards.map(([k,v])=>'<div>'+k+'<br><strong style="font-size:20px">'+v+'</strong></div>').join('')}</div></div>
 <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(365px,100%),1fr));gap:22px">
 <div style="min-width:0"><div class=space><h2>${rdTab?tabNames[rdTab]:'检查明细'}</h2><div class=row>${buttons(['全部','需处理','已通过'],'rfilter',rdFilter)}</div></div><div id=rdItems>${entries||'该分类暂无匹配项'}</div></div>
 <div><h2>证据时间线</h2>${events.filter(e=>['save','recover','test'].includes(e.step)&&e.end).map(e=>'<p style="border-left:3px solid #86b8f7;padding-left:12px">'+stamp(Date.parse(e.start))+' · '+({save:'归档数据',recover:'恢复隔离副本',test:'一致性检查'})[e.step]+'</p>').join('')}
 <div class=hint>${!fresh?'等待节点更新，当前不能确认运行数据。':loss||expiry==='已过期'||rows.some(x=>x.state==='有差异')?'安排维护窗口更新备份和加密包。现有隔离副本保留期间请勿直接回收。':'按策略定期复验。'}<br>保管与异机业务接管需要独立证据。刷新评估只读取最新采集结果。</div></div></div></section>
 <dialog id=rdDialog style="border:1px solid #ccd9e8;border-radius:14px;color:inherit;max-width:min(490px,95vw)"><form id=rdForm><h2>评估策略</h2><p>教学默认值 · 调整仅在本页有效，不修改文件或系统时间。</p>
 ${['RPO（分钟）','RTO（分钟）','恢复包有效期（小时）','提前提醒（小时）'].map((n,i)=>'<p><label class=space>'+n+'<input type=number required min="'+(i===3?0:1)+'" max="'+(i<2?10080:8760)+'" value="'+rdLimits[i]+'"></label></p>').join('')}
 <div class=row><button type=button id=rdCancel>取消</button><button type=submit class=primary>应用并重新评估</button></div></form></dialog>`
 host.onclick=e=>{
  e.stopPropagation()
  const b=e.target.closest('button')
  if(!b)return
  if(b.id==='rdPolicy')return $('rdDialog').showModal()
  if(b.id==='rdCancel')return $('rdDialog').close()
  if(b.id==='rdReload')return drCall()
  if(b.dataset.rtab){rdTab=Number(b.dataset.rtab);rdFilter=0}
  else if(b.dataset.rfilter)rdFilter=Number(b.dataset.rfilter)
  else return
  rdPanel(s)
 }
 const inputs=[...host.querySelectorAll('input')]
 $('rdForm').oninput=()=>inputs[3].setCustomValidity('')
 $('rdForm').onsubmit=e=>{
  e.preventDefault()
  const v=inputs.map(x=>Number(x.value))
  if(v[3]>=v[2]){inputs[3].setCustomValidity('提前提醒需小于有效期');inputs[3].reportValidity();return}
  rdLimits=v
  $('rdDialog').close()
  rdPanel(s)
 }
}

let drView=false,drState
let drTransfer=null
let mbTab=0,mbOnly=false,mbBase=0,mbNext=-1
function mbPairs(a,b){
 // 与 observe.py 的 13 个采集对象对应。两边同时缺一项也不能判为一致。
 const groups={code:['运行代码',1],records:['保管文件',1],git:['Git 主分支',4],db:['数据库指纹',3],images:['容器镜像',4]}
 return Object.entries(groups).map(([k,[label,count]])=>{
  const rows=x=>(Array.isArray(x?.baseline)?x.baseline:[]).filter(t=>t?.group===k).sort((u,v)=>String(u.name).localeCompare(String(v.name)))
  const aa=rows(a),bb=rows(b)
  const valid=v=>v.length===count&&new Set(v.map(t=>t.name)).size===count&&v.every(t=>t.name&&typeof t.old==='string'&&t.old.trim())
  const ok=valid(aa)&&valid(bb)&&aa.every((t,i)=>t.name===bb[i].name)
  return {label,aa,bb,ok,diff:ok&&aa.some((t,i)=>t.old!==bb[i].old)}
 })
}
function mbSummary(v){
 const same=v.filter(x=>x.ok&&!x.diff).length,diff=v.filter(x=>x.diff).length
 return '<div class=row>'+badge(same+' 类一致',true)+badge(diff+' 类有差异',!diff)+badge((v.length-same-diff)+' 类待采集',same+diff===v.length)+'</div>'
}
function mbFresh(s){
 const at=s.observed?.at
 return !!s.online&&Array.isArray(s.observed?.checks)&&Number.isFinite(at)&&Number.isFinite(s.serverTime)&&at>0&&s.serverTime>=at&&s.serverTime-at<=600
}
function mbProtection(x,rank,c,now){
 const age=now-Date.parse(x.at)/1000
 return [x.pinned?'固定保护':x.locked?'保护锁':'',rank<=c.keep&&'最近批次保护',
  !Number.isFinite(age)||age<0?'归档时间待核对':age<c.days*86400&&'保留期内',
  x.power==='Running'?'副本运行中':!['Exited','Stopped'].includes(x.power)&&'副本状态待核对'].filter(Boolean).join(' · ')||'需人工复核'
}
function mbDraw(){
 const c=drState.catalog,h=$('mbHost')
 if(!c?.rows?.length||!h)return
 const r=c.rows,s=drState,n=r.length,letter=i=>String.fromCharCode(65+i)
 const busy=s.pending||!s.online||s.status!=='已验证'||s.portable?.phase?.endsWith('中')
 const cmd=(i,k,t,off=false)=>'<button data-mb="'+k+'" data-i="'+i+'" '+(off||busy?'disabled':'')+'>'+t+'</button>'
 const when=x=>x.at?new Date(x.at).toLocaleString('zh-CN'):'等待归档'
 const power=x=>({Running:'运行中',Exited:'已停止',Stopped:'已停止'}[x.power]||x.power||'待核对')
 const panel=(i,body)=>'<section class=panel style="overflow-wrap:anywhere"><div class=space><h3>批次 '+letter(i)+' · '+esc(when(r[i]))+'</h3>'+badge(r[i].pinned?'固定保护':r[i].locked?'已锁定':'未锁定',r[i].locked)+'</div><code>'+esc(r[i].batch)+'</code>'+body+'</section>'
 const kit=(x,i)=>x.portable?.fp?cmd(i,'get','前往下载管理'):'尚未签名'
 let body=''
 if(mbTab===0)body=r.map((x,i)=>panel(i,'<p>'+esc(x.status||'待检查')+' · '+(x.size?rcSize(x.size):'待统计')+' · 副本'+esc(power(x))+'</p><div class=row>'+kit(x,i)+(x.pinned?'':cmd(i,x.locked?'unlock':'lock',x.locked?'解除保护':'锁定批次'))+'</div>')).join('')+
 '<div class=hint>按历史规模估算新增约 4.11 GiB，含归档、隔离卷、镜像临时件、加密载荷和 ZIP。磁盘低于 15 GiB 阻止创建。短暂停服，保留原批次。</div>'+cmd(n-1,'backup','新建整机备份并隔离恢复',c.free<15||!s.portable?.fp)
 if(mbTab===1){
  const j=mbNext<0?n-1:mbNext
  const select=(id,v)=>'<select id="'+id+'">'+r.map((x,i)=>'<option value="'+i+'" '+(i===v?'selected':'')+'>批次 '+letter(i)+'</option>').join('')+'</select>'
  body='<div class=row>'+select('mbA',mbBase)+' → '+select('mbB',j)+'<button data-mdiff>'+ (mbOnly?'显示全部':'仅看差异')+'</button></div>'
  const col=arr=>arr.map(v=>esc(v.name)+'<br><code>'+esc(v.old)+'</code>').join('<br>')
  if(mbBase===j)body+='<p>请选择两个不同批次。</p>'
  else{
   const items=mbPairs(r[mbBase],r[j]),shown=items.filter(v=>!mbOnly||v.diff)
   body+='<div class=hint><b>批次 '+letter(mbBase)+' 与批次 '+letter(j)+' · 归档对比</b>'+mbSummary(items)+'</div>'
   body+=shown.map(v=>'<details style="margin:14px 0"><summary>'+v.label+' · '+(!v.ok?'待采集':v.diff?'有差异':'一致')+'</summary><div style="display:grid;grid-template-columns:1fr 1fr;gap:12px;overflow-wrap:anywhere"><div>批次 '+letter(mbBase)+'<br>'+col(v.aa)+'</div><div>批次 '+letter(j)+'<br>'+col(v.bb)+'</div></div></details>').join('')||'<p>没有已确认的差异。</p>'
  }
  body+='<small>数据库基准取对应隔离副本首次采集，其他项取归档。展开查看摘要。</small>'
 }
 if(mbTab===2)body=r.map((x,i)=>panel(i,'<p>'+esc(x.clone)+' · 127.0.0.1:'+x.port+' · '+esc(power(x))+'</p>'+cmd(i,x.power==='Running'?'stop':'start',x.power==='Running'?'停止副本':'启动副本',x.locked||!['Running','Exited','Stopped'].includes(x.power))+'　独立卷 · 不回收原数据')).join('')
 if(mbTab===3)body=r.map((x,i)=>panel(i,'<p>'+esc(x.portable?.phase||'未打包')+' · '+(x.portable?.size?rcSize(x.portable.size):'—')+'</p><p>签名公钥指纹 '+esc(x.portable?.fp||'待生成')+'</p>'+kit(x,i))).join('')
 if(mbTab===4){
  const o=s.observed,fresh=mbFresh(s)
  body='<div class=hint><b>各批次与运行端对比 · '+(fresh?'采集于 '+new Date(o.at*1000).toLocaleString('zh-CN'):'等待有效采集')+'</b><br>只比较最近 10 分钟内的采集结果。匹配度不能证明恢复耗时达标或异机接管成功。</div>'
  body+=r.map((x,i)=>{
   if(!fresh)return panel(i,'<p>采集缺失、时间异常或已离线，暂不计算匹配度。</p>')
   const v=mbPairs(x,{baseline:o.checks.map(t=>({...t,old:t?.live}))})
   return panel(i,mbSummary(v)+'<div class=row>'+v.map(q=>badge(q.label+' · '+(!q.ok?'待采集':q.diff?'有差异':'一致'),q.ok&&!q.diff)).join('')+'</div>')
  }).join('')
 }
 if(mbTab===5)body='<div class=row>至少保留最近 <input type=number min=1 max=99 id=mbKeep style="width:90px" value="'+c.keep+'"> 批，至少 <input type=number min=1 max=3650 id=mbDays style="width:100px" value="'+c.days+'"> 天 '+cmd(n-1,'policy','保存保留策略')+'</div><p>自动删除关闭 · 仅列出候选</p>'+r.map((x,i)=>'<div class=entry>批次 '+letter(i)+' · '+mbProtection(x,n-i,c,s.serverTime)+'</div>').join('')
 h.innerHTML='<section class=panel><div class=space style="background:linear-gradient(115deg,#102b4d,#105771);color:white;padding:22px;border-radius:12px"><h2 style="color:white">整机备份 · '+n+' 批</h2><b>运行副本 '+r.filter(x=>x.power==='Running').length+'</b><b>可用 '+c.free+' GiB</b></div><p class=row>'+['备份批次','版本与数据差异','隔离副本','加密恢复包','准备度趋势','保留策略'].map((x,i)=>'<button class="'+(i===mbTab?'primary':'')+'" data-mtab="'+i+'">'+x+'</button>').join('')+'</p>'+body+'<div id=mbProgress role=status></div></section>'
 h.onchange=e=>{if(['mbA','mbB'].includes(e.target.id)){mbBase=+$('mbA').value;mbNext=+$('mbB').value;mbDraw()}}
 h.onclick=e=>{
  e.stopPropagation()
  if(drTransfer)return
  const d=e.target.dataset
  if(d.mtab){mbTab=+d.mtab;mbDraw()}
  if(d.mdiff!==undefined){mbOnly=!mbOnly;mbDraw()}
  if(!d.mb)return
  const x=r[+d.i]
  if(d.mb==='get'){vaultMode=4;vaultDraw();$('vaultBody').scrollIntoView();return}
  if(d.mb==='backup')return drCall('backup')
  if(!confirm('确认操作批次 '+letter(+d.i)+' · '+e.target.textContent+'？'))return
  const args={target:x.batch}
  if(d.mb==='policy')Object.assign(args,{keep:+$('mbKeep').value,days:+$('mbDays').value})
  drCall(d.mb,args)
 }
}
let vaultKey='lab',vaultMode=0,vaultRows=[],vaultState,dlMessage=''
const vNames={lab:'同机验证仓库',nas:'NAS · NFS / SMB',usb:'外接移动硬盘 · UUID',linux:'Linux 备份服务器 · SSHFS'}
function vButton(t,op,id='',off=false){
 return '<button type=button data-vop="'+op+'" data-ref="'+esc(id)+'" '+(off?'disabled':'')+'>'+t+'</button>'
}
async function vaultLoad(payload,signal){
 const h=$('vaultBody')
 if(!h)return
 try{
 const resp=await fetch('/api/v1/vault',{signal,cache:'no-store',method:payload?'POST':'GET',headers:{...(sso?{}:{Authorization:'Bearer '+key}),'Content-Type':'application/json'},body:payload?JSON.stringify(payload):undefined})
 if(h!==$('vaultBody'))return
 if(!resp.ok)throw Error(resp.status===409?'已有请求排队，请稍候刷新。':'仓库服务暂不可用，请确认工程师登录和节点状态。')
 if(payload){notify('请求已提交 · 节点约每 20 秒调度');return vaultLoad()}
 const state=await resp.json()
 if(!h.isConnected||signal?.aborted||signal&&vaultMode===3)return
 vaultState=state
 vaultDraw()
 }catch(e){if(signal)throw e;notify(e.message)}
}
function vaultEvidence(r,v){
 const lab=v.stores.lab,j=lab?.items?.[r.batch],m=v.mac?.[r.batch],size=r.portable?.size
 const digest=d=>typeof d==='string'&&/^[0-9a-f]{64}$/.test(d)
 const signed=r.portable?.phase==='已签名'&&size>0
 const archived=!!(signed&&v.fresh&&lab?.online&&j?.state==='校验通过'&&!j.bad?.length&&j.done===size&&j.total===size&&digest(j.digest))
 const verified=!!(signed&&m?.phase==='verified'&&m.done===size&&digest(m.digest))
 const match=archived&&verified&&m.digest===j.digest
 const node=!v.fresh?'采集过期':!lab?.online?'仓库离线':archived?'回读通过':j?.state==='校验通过'?'归档待核对':j?.state||'尚无归档'
 const mac=verified?'验签已回报':m?.phase==='pull'?(v.at-m.at>=180?'等待更新':m.done===size?'等待验签':'拉取中'):({absent:'本地无副本',verified:'回报不完整',paused:'已暂停',failed:'任务异常',cancelled:'已取消'})[m?.phase]||'等待回报'
 const result=!signed?'源包待签名':!archived?'待核对归档':!verified?'无历史验签':match?'摘要一致':'摘要不一致'
 return {node,mac,result,match,verified,archived}
}
function vaultOverview(rows,v){
 const items=rows.map(r=>({...r,...vaultEvidence(r,v)}))
 const metrics=[['同机回读通过','archived'],['历史验签回报','verified'],['两端摘要一致','match']]
 return '<div class=space><h3>按批次对账</h3>'+vButton('查看历史回报','tab',5)+'</div><div class=numbers>'+metrics.map(([title,key])=>'<div class=metric><small>'+title+'</small><b>'+items.filter(x=>x[key]).length+' / '+items.length+'</b></div>').join('')+'</div>'+
 items.map(r=>'<div class=entry style="flex-wrap:wrap;gap:10px"><b>'+r.label+' · '+esc(r.batch.slice(-8))+'</b>'+badge('同机 · '+r.node,r.archived)+badge('Mac · '+r.mac,r.verified)+badge(r.result,r.match)+'</div>').join('')+
 '<p><small>按相同批次核对整包 SHA-256。Mac 显示最近一次客户端回报，无法证明当前文件仍在。</small></p><h3>仓库与挂载</h3>'
}
function vaultDraw(){
 const h=$('vaultBody'),v=vaultState
 if(!h||!v)return
 if(!v.stores?.lab){h.textContent='暂无节点仓库状态，请检查 EE 调度';return}
 const k=vaultKey,x=v.stores[k],disabled=v.pending||!v.fresh
 const tabs=['仓库总览','归档任务','完整性验证','仓库保留策略','下载管理','历史回报','验签记录']
 const targets=Object.entries(v.stores)
 let content=''
 if(!vaultMode)content=targets.map(([key,r])=>'<div class=entry><div><b>'+vNames[key]+'</b><br><small>'+(!r.configured?'需管理员登记挂载身份':r.online?'可用 '+r.free+' GiB · '+(r.auto?'自动归档':'手动归档'):'等待原设备重新挂载')+'</small></div>'+badge(r.online?'在线':r.configured?'离线':'未接入',r.online)+vButton('管理','select',key)+'</div>').join('')+
 '<div class=hint>节点直接传输密文，不经浏览器。只复制签名恢复包，不复制口令。同机仓库用于验证流程，不计入异地副本。</div>'
 if(vaultMode>0&&vaultMode<4){
 content='<p class=row>'+targets.map(([id,r])=>vButton(vNames[id],'target',id,k===id)).join('')+'</p><h3>'+vNames[k]+' · '+(x.online?'在线':'未连接')+'</h3>'
 if(!x.configured)content+='<div class=hint>节点管理员需在 mounts/'+k+' 挂载设备并登记'+(k==='usb'?'卷 UUID':'挂载来源')+'，身份不符禁止写入。</div>'
 if(vaultMode===3)content+='<p class=row><label><input type=checkbox id=vAuto '+(x.auto?'checked':'')+'> 签名就绪自动归档</label>最近 <input id=vKeep type=number min=1 max=99 value="'+x.keep+'" style="width:90px"> 批 · 至少 <input id=vDays type=number min=1 max=3650 value="'+x.days+'" style="width:100px"> 天 '+vButton('保存策略','policy','',disabled)+'</p><small>只标记候选，禁止自动删除。固定保护、运行副本与最近有效归档优先保留。</small>'
 const newest=[...vaultRows].reverse().find(z=>x.items[z.batch]?.state==='校验通过')
 content+=vaultRows.map((r,i)=>{
 const j=x.items[r.batch]||{},active=['copy','repair','verify'].includes(j.op),ok=j.state==='校验通过',off=disabled||!x.online||active||!r.portable?.fp
 const reason=r.locked?'保护锁':r.power==='Running'?'副本运行中':!ok?'尚未通过':r===newest?'最近有效归档':vaultRows.length-i<=x.keep?'数量保护':(v.at-j.at)<86400*x.days?'保留期内':'可人工复核'
 let ops=vaultMode===3?badge(reason,true):vaultMode===2?vButton('重新回读','verify',r.batch,off)+vButton('修复差异块','repair',r.batch,off||!j.bad?.length):
 active||j.op==='pause'?vButton(active?'暂停':'继续',active?'pause':'copy',r.batch,disabled)+vButton('取消任务','cancel',r.batch,disabled):vButton('归档 / 补传','copy',r.batch,off)
 return '<section class=panel style="overflow-wrap:anywhere"><div class=space><b>批次 '+String.fromCharCode(65+i)+' · '+esc(r.batch)+'</b>'+badge(esc(j.state||'尚无归档'),ok&&x.online&&v.fresh)+'</div>'+
 (j.total?'<progress style="width:100%" value="'+j.done+'" max="'+j.total+'"></progress><small>检查 '+rcSize(j.done)+' / '+rcSize(j.total)+' · 本轮写入 '+rcSize(j.written)+' · 分块 4 MiB</small>':'')+
 (j.bad?.length?'<p>异常块 '+j.bad.join('、')+'</p>':'')+
 (ok?'<p>上次回读 '+new Date(j.at*1000).toLocaleString()+' · 签名与四项摘要通过</p><code>'+esc(j.digest)+'</code>':'')+'<p class=row>'+ops+'</p></section>'
 }).join('')
 }
 const rows=vaultRows.map((r,i)=>({...r,label:'批次 '+String.fromCharCode(65+i)})).reverse()
 if(!vaultMode)content=vaultOverview(rows,v)+content
 if(vaultMode>=5){
 content='<h3>'+(vaultMode===5?'历史 Mac 仓库 · 只读':'独立验签 · Mac 客户端回报')+'</h3><div class=hint>仅保留迁移前的证据。回报仅代表上次检查，不代表异机恢复通过。</div>'
 content+=rows.map(r=>{
 const m=v.mac?.[r.batch],e=vaultEvidence(r,v),ok=e.verified,total=r.portable?.size||0
 return '<section class=panel><div class=space><b>'+r.label+' · '+esc(r.batch)+'</b>'+badge(e.mac,ok)+badge(e.result,e.match)+'</div>'+
 (m?'<p>上次回报 '+new Date(m.at*1000).toLocaleString()+' · '+rcSize(m.done)+' / '+rcSize(total)+(total&&m.done<total?' · 剩余 '+rcSize(total-m.done):'')+'</p><progress style="width:100%" max="'+total+'" value="'+m.done+'"></progress>':'')+
 (ok&&vaultMode===6?'<p>整包 SHA-256 ✓　指纹 ✓　签名 ✓　摘要 4/4 ✓　批次 ✓</p><code style="overflow-wrap:anywhere">'+esc(m.digest)+'</code><p style="overflow-wrap:anywhere">同机摘要 · '+esc(e.archived?v.stores.lab.items[r.batch].digest:'待核对')+'</p>':'')+'</section>'
 }).join('')+vButton(vaultMode===5?'查看验签记录':'查看拉取任务','tab',vaultMode===5?6:5)
 }
 if(vaultMode===4)content='<div class=hint>浏览器下载 · 选择保存位置后点击「存储」。每 128 KiB 校验一次，可切换菜单、暂停和继续。刷新会中止，跨次续传请使用节点归档。</div>'+rows.map(r=>'<section class=panel><div class=space><div><b>'+r.label+' · '+(r.locked?'固定保护':'未锁定')+'</b><br><code>'+esc(r.batch)+'</code></div><b>'+rcSize(r.portable?.size||0)+'</b>'+vButton('开始下载','download',r.batch,!!drTransfer||!r.portable?.fp)+'</div>'+(drTransfer?.batch===r.batch||(!drTransfer&&dlBatch===r.batch)?'<div id=inlineDl></div>':'')+'</section>').join('')
 h.innerHTML='<div class=space style="background:linear-gradient(110deg,#10294b,#136477);padding:18px;color:white;border-radius:12px"><h2 style="color:white">异地备份仓库</h2><b>已挂载目标 '+targets.filter(([k,r])=>k!=='lab'&&r.online&&v.fresh).length+' / 3</b>'+vButton('刷新仓库','refresh')+'</div><p class=row>'+tabs.map((t,i)=>'<button data-vop=tab data-ref="'+i+'" class="'+(vaultMode===i?'primary':'')+'">'+t+'</button>').join('')+'</p><p role=status>'+(!v.fresh?'节点数据已过期':v.pending?'请求等待调度…':'采集 '+new Date(v.at*1000).toLocaleString())+'</p>'+content
 h.querySelector('[data-vop=refresh]').style.color='#14375b'
 dlDraw()
 h.onclick=e=>{
 e.stopPropagation()
 const {vop:a,ref:b}=e.target.dataset
 if(!a)return
 if(a==='refresh')return vaultLoad()
 if(a==='tab'){vaultMode=+b;return vaultDraw()}
 if(a==='select'||a==='target'){vaultKey=b;if(a==='select')vaultMode=1;return vaultDraw()}
 if(a==='download')return drDownload(vaultRows.find(z=>z.batch===b))
 if(a==='policy'){
 if(!$('vDays').reportValidity()||!$('vKeep').reportValidity())return
 return vaultLoad({store:k,op:a,keep:+$('vKeep').value,days:+$('vDays').value,auto:$('vAuto').checked})
 }
 if(a==='cancel'&&!confirm('取消本次归档并清除未完成分块？源包及已完成归档保留。'))return
 vaultLoad({store:k,op:a,batch:b})
 }
}
let dlBatch=''
let transferState=null,transferOpen=false,transferBusy=false,transferEpoch=0,transferNotices=[],browserRate=512,transferError=''
function transferNotice(text){
 if(!model)return
 transferNotices.unshift(new Date().toLocaleTimeString()+' · '+text)
 transferNotices.length=Math.min(8,transferNotices.length)
 notify(text)
 let toast=$('globalToast')
 if(toast){toast.hidden=false;toast.textContent=text;setTimeout(()=>{toast.hidden=true},6000)}
}
function transferMount(){
 if(model.account!=='north'||model.role!=='engineer')return

 $('logout').insertAdjacentHTML('beforebegin','<button id="globalDownloads" style="color:#1558b7;background:white">↓ 下载任务</button><div id="transferPanel" hidden style="position:fixed;z-index:999;top:76px;right:2%;width:min(510px,96vw);max-height:80vh;overflow:auto;background:#f2f6fa;color:#162e49;box-shadow:0 12px 48px #09274d40;border-radius:16px;padding:17px;text-align:left"></div><div hidden role=status id="globalToast" style="position:fixed;bottom:24px;right:24px;padding:16px;background:#096451;color:white;border-radius:12px;z-index:1001"></div>')
 $('globalDownloads').onclick=e=>{e.stopPropagation();transferOpen=!transferOpen;transferPaint();if(transferOpen&&downloadBar.dataset.mode==='auto')downloadBar.querySelector('[data-now]').click()}
 const el=$('transferPanel')
 downloadBar=liveBar('transfers','下载进度',5,async signal=>{if(transferBusy)return false;await transferPoll(null,signal);if(transferError)throw Error()})
 el.onclick=e=>{
 e.stopPropagation()
 const b=e.target.closest('button')
 if(!b)return
 let {cmd,batch}=b.dataset
 if(cmd==='close'){transferOpen=false;transferPaint()}
 if(cmd==='report')drDownload({batch:'签名灾备报告',report:true,portable:{size:0}})
 if(cmd==='refresh')downloadBar.querySelector('[data-now]').click()
 if(cmd==='clear-browser'&&!drTransfer){dlMessage='';dlDraw();transferPaint()}
 if(cmd==='clear-notices'){transferNotices=[];transferPaint()}
 if(cmd==='get')drDownload({batch,portable:{size:transferState.sizes[batch]}})
 if(cmd==='browser')dlControl(b.dataset.op)
 if(cmd==='store'){selectedStore=batch;transferPaint()}
 if(cmd==='archive'&&!transferBusy)transferPoll({batch,store:selectedStore,op:b.dataset.op})
 }
 el.onchange=e=>{if(e.target.matches('select[data-batch]'))browserRate=+e.target.value}
 transferPaint()
 if(!transferState)transferPoll()
}
async function transferPoll(cmd,signal){
 if(!$('globalDownloads')||transferBusy&&!cmd)return
 const id=++transferEpoch
 transferBusy=true
 try{
 const r=await fetch('/api/v1/transfer',{signal,method:cmd?'POST':'GET',cache:'no-store',headers:{...(sso?{}:{Authorization:'Bearer '+key}),'Content-Type':'application/json'},body:cmd?JSON.stringify(cmd):undefined})
 if(!r.ok)throw Error()
 const v=await r.json()
 if(id!==transferEpoch)return
 transferState=v;transferError='';if($('opsVault'))$('opsVault').innerHTML=opsVault()
 }catch{if(!signal?.aborted&&id===transferEpoch)transferError='未能确认最新状态，请刷新任务。'}
 finally{if(id===transferEpoch){transferBusy=false;transferPaint()}}
}
function archiveVerified(v,store,k){
 const t=v?.stores?.[store],j=t?.items?.[k],size=v?.sizes?.[k]
 return !!(v?.fresh&&t?.online&&j?.state==='校验通过'&&size>0&&j.done===size&&j.total===size&&!j.bad?.length&&/^[a-f0-9]{64}$/.test(j.digest||''))
}
let selectedStore='lab'
function transferPaint(){
 const head=$('globalDownloads'),el=$('transferPanel'),d=drTransfer,v=transferState
 if(!head)return
 const rates=(rate,k='')=>'<label>限速 <select style="width:auto;padding:5px" data-batch="'+esc(k)+'">'+[128,512,1024,2048].map(x=>'<option value="'+x+'" '+(x===rate?'selected':'')+'>'+(x<1024?x+' KiB/s':x/1024+' MiB/s')+'</option>').join('')+'</select></label>'
 const progress=(n,t)=>t?'<progress style="width:100%" value="'+n+'" max="'+t+'"></progress><div>'+rcSize(n)+' / '+rcSize(t)+' · '+(100*n/t).toFixed(2)+'%'+(t>n?' · 剩余 '+rcSize(t-n):'')+'</div>':'<p>等待文件大小</p>'
 const btn=(cmd,t,k='',extra='')=>'<button data-cmd="'+cmd+'" data-batch="'+esc(k)+'" '+extra+'>'+t+'</button>'
 const all=Object.keys(v?.sizes||{}).reverse(),stores=v?.stores||{},target=stores[selectedStore]
 head.textContent='↓ 下载与副本'+(d?' · '+(100*d.pos/(d.size||1)).toFixed(1)+'%':'')+(v?.pending?' · 已排队':'')
 el.hidden=!transferOpen
 if(!transferOpen||el.querySelector('input:focus,select:focus'))return
 const scroll=el.scrollTop
 const expanded=new Set(Array.from(el.querySelectorAll('details[open][data-digest]'),x=>x.dataset.digest))
 const verified=all.filter(k=>archiveVerified(v,selectedStore,k))
 const disabled=!v?.fresh||v.pending||!target?.online||transferError
 const action=(op,title,k)=>btn('archive',title,k,'data-op="'+op+'" '+(disabled?'disabled':''))
 el.innerHTML='<div class=space><b>下载与副本管理</b>'+btn('refresh','刷新任务')+btn('close','收起')+'</div>'+esc(transferError)+
 '<section style="background:linear-gradient(115deg,#102b4d,#105771);padding:16px;color:white;border-radius:12px;margin:12px 0"><div class=space><b>节点归档 · 容器化 EE</b>'+(!v?.fresh?'等待节点更新':v.pending?'等待调度':'节点在线')+'</div><p>关闭浏览器后继续执行 · 刷新设置仅控制本面板</p><strong style="font-size:20px">'+verified.length+' / '+all.length+' 已验签　'+(target?.online?target.free+' GiB 可用':'容量未知')+'</strong></section>'+
 '<div class=row>'+Object.keys(stores).map(id=>btn('store',vNames[id],id,id===selectedStore?'class=primary':'')).join('')+'</div><p>'+(!target?.configured?'尚未登记挂载身份':!target.online?'等待原设备重新挂载':selectedStore==='lab'?'同机演练 · 不计入异地副本':'已核对挂载身份')+'</p>'+
 all.map(k=>{
 const j=target?.items[k]||{}
 return '<section class=panel><div class=space><b>批次 '+esc(k.slice(-8))+'</b>'+badge(esc(j.state==='校验通过'&&!verified.includes(k)?'历史通过 · 待刷新':j.state||'待归档'),verified.includes(k))+'</div><small>'+esc(k)+'</small>'+progress(j.done||0,v.sizes[k])+
 (j.digest?'<details data-digest="'+esc(k)+'" '+(expanded.has(k)?'open':'')+'><summary>整包 SHA-256 · 上次通过</summary><code style="overflow-wrap:anywhere">'+esc(j.digest)+'</code></details>':'')+
 '<div class=row>'+(j.op&&j.op!=='pause'?action('pause','暂停归档',k):action('copy',j.state==='已暂停'?'继续归档':j.digest?'重新归档':'归档并验签',k))+action('verify','回读验签',k)+(!d&&v.downloadable.includes(k)?btn('get','浏览器另存',k):'')+'</div></section>'
 }).join('')+
 '<section class=panel><div class=space><h3>浏览器下载</h3>'+badge(!d?'空闲':d.finish?'正在保存':d.paused?'已暂停':'下载中',!!d&&!d.paused)+'</div><small>切换菜单继续，刷新、退出或关页会丢失本页断点。</small><p role=status style="color:#974400">'+esc(d?.error||'')+'</p>'+
 (d?esc(d.batch)+progress(d.pos,d.size)+'<div class=row>'+rates(browserRate)+(d.finish?'正在保存':btn('browser',d.paused?'继续':'暂停','','data-op="'+(d.paused?'resume':'pause')+'" '+(d.paused&&d.running?'disabled':''))+btn('browser','取消下载','','data-op="cancel"'))+'</div>':'<p>'+esc(dlMessage)+'</p>'+(dlMessage?btn('clear-browser','清除本页提示'):'')+'<div class=row>'+rates(browserRate)+btn('report','下载签名灾备报告')+'</div>')+'</section>'
 el.firstElementChild.after(downloadBar)
 el.scrollTop=scroll
}

function dlControl(op){
 const d=drTransfer
 if(!d||d.finish||d.cancel)return
 if(op==='pause'){d.paused=true;d.ctrl?.abort();dlDraw()}
 if(op==='resume'&&!d.running){d.error='';d.paused=false;dlPump(d)}
 if(op==='cancel'&&confirm('取消浏览器下载并释放本页断点？源包和节点仓库不受影响。')){
 d.cancel=true;d.ctrl?.abort()
 if(!d.running)dlFinish(d)
 }
}
function dlDraw(){
 transferPaint()
 const h=$('inlineDl')||$('dlControls'),d=drTransfer
 if($('inlineDl')&&$('dlControls'))$('dlControls').replaceChildren()
 if(!h)return
 h.onclick=e=>{
 e.stopPropagation()
 dlControl(e.target.dataset.vop)
 }
 h.innerHTML=d?'<div class=hint role=status><b>'+esc(d.batch)+' · '+(d.cancel?'正在取消':d.paused?'已暂停':d.finish?'正在保存':'正在下载')+'</b><progress style="width:100%" value="'+d.pos+'" max="'+d.size+'"></progress>'+rcSize(d.pos)+' / '+rcSize(d.size)+' · '+(d.stream?'分段写入临时文件':'内存缓存')+'<div class=row>'+vButton(d.paused?'继续':'暂停',d.paused?'resume':'pause','',d.finish||d.cancel||(d.paused&&d.running))+vButton('取消下载','cancel','',d.finish||d.cancel)+'</div></div>':esc(dlMessage)
}
async function dlFinish(d){
 if(d.stream)await d.stream.abort().catch(()=>{})
 d.blocks.length=0
 if(drTransfer===d){drTransfer=null;dlMessage='下载已取消，未提交新文件。';dlDraw();vaultDraw()}
}
async function drDownload(row){
 if(drTransfer)return
 row=row||drState
 if(!row.report&&!confirm('从 Portal 重新传输整包 '+rcSize(row.portable.size)+'？\n'+row.batch+'\n如已有验签副本，可直接使用本地 ZIP。另存请选择新位置，避免覆盖已有备份。'))return
 dlBatch=row.batch;dlMessage=''
 const d=drTransfer={report:row.report,batch:row.batch,size:row.portable.size,pos:0,blocks:[],running:true}
 try{
 if(window.showSaveFilePicker){
 const file=await showSaveFilePicker({suggestedName:d.report?'platform-dr.zip':d.batch+'-portable.zip'})
 d.stream=await file.createWritable()
 }
 }catch{drTransfer=null;notify('未开始下载，请检查保存位置或权限。');return}
 d.running=false
 if(d.cancel)return dlFinish(d)
 vaultDraw();($('inlineDl')||$('dlControls'))?.scrollIntoView({block:'center'});dlPump(d)
}
async function dlPump(d){
 d.running=true;dlDraw()
 try{
 if(d.report&&!d.source){
 d.ctrl=new AbortController()
 const r=await fetch('/api/v1/platform-dr.zip',{signal:d.ctrl.signal,headers:sso?{}:{Authorization:'Bearer '+key}})
 if(!r.ok)throw Error('报告暂不可用')
 d.source=await r.arrayBuffer();d.size=d.source.byteLength
 }
 while(!d.paused&&!d.cancel&&d.pos<d.size){
 const tick=performance.now()
 let chunk
 if(d.report){
 chunk=d.source.slice(d.pos,d.pos+1024)
 }else{
 const end=Math.min(d.pos+131072,d.size)-1
 d.ctrl=new AbortController()
 const res=await fetch('/api/v1/platform-dr/portable/'+d.batch,{signal:d.ctrl.signal,cache:'no-store',headers:{...(sso?{}:{Authorization:'Bearer '+key}),Range:'bytes='+d.pos+'-'+end,...(d.tag?{'If-Range':d.tag}:{})}})
 const et=res.headers.get('ETag')
 if(res.status!==206||!et||(d.tag&&et!==d.tag)||res.headers.get('Content-Range')!=='bytes '+d.pos+'-'+end+'/'+d.size)throw Error('连接或文件版本变化，请核对后重试')
 chunk=await res.arrayBuffer()
 if(chunk.byteLength!==end+1-d.pos||await cuHash(chunk)!==res.headers.get('X-Chunk-SHA256'))throw Error('分段校验失败')
 if(d.paused||d.cancel)break
 d.tag=et
 }
 await new Promise(f=>setTimeout(f,Math.max(0,chunk.byteLength*1000/(browserRate*1024)-(performance.now()-tick))))
 if(d.cancel||d.paused)break
 if(d.stream)await d.stream.write({type:'write',position:d.pos,data:chunk})
 else d.blocks.push(chunk)
 d.pos+=chunk.byteLength;dlDraw()
 }
 if(d.pos===d.size&&!d.cancel&&!d.paused){
 d.finish=true;dlDraw()
 if(d.stream)await d.stream.close()
 else{
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob(d.blocks));a.download=d.report?'platform-dr.zip':d.batch+'-portable.zip';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),120000)
 }
 drTransfer=null;dlMessage='接收完成，已请求保存。请独立验签。';transferNotice(d.batch+' · '+dlMessage);vaultDraw()
 }
 }catch(e){if(!d.cancel&&!d.paused){d.finish=false;d.paused=true;d.error=e.message+' · 已保留本页断点。若文件版本已变化，请取消后重新下载。';notify('下载暂停 · '+e.message)}}
 finally{d.running=false;if(d.cancel)await dlFinish(d);else dlDraw()}
}
async function drCall(op,args={},signal){
 if(drTransfer&&op)return
 if(op==='zip')return drDownload({batch:'签名灾备报告',report:true,portable:{size:0}})
 if(op==='download')return drDownload()
 const el=$('drBody')
 if(!el)return
 const zip=op==='zip'
 if(op&&!args.target&&!zip&&!confirm(({scan:'只读检查备份清单、磁盘与四个镜像？',pack:'归档四个镜像和双租户备份并加密签名？请单独保管口令文件。',backup:'将短暂停止整个平台，重启后可能需要重新登录。确认备份并隔离恢复？',restore:'从当前备份再建隔离副本？',recycle:'仅回收本批隔离副本及副本卷，保留备份和原库。确认？'})[op]))return drCall()
 try{
 const res=await fetch('/api/v1/platform-dr'+(zip?'.zip':''),{signal,cache:'no-store',headers:{...(sso?{}:{Authorization:'Bearer '+key}),'Content-Type':'application/json'},...(op&&!zip?{method:'POST',body:JSON.stringify({op,batch:drState.batch,...args})}:{})})
 if(signal&&(!res.ok||!el.isConnected))throw Error()
 if(!res.ok){el.textContent=res.status===401?'服务已重启，请重新登录查看任务。':'节点服务未接入或操作被拒绝，请刷新核对。';return}

 if(op)return drCall()
 const s=await res.json()
 if(!el.isConnected||signal?.aborted||signal&&(drTransfer||vaultMode===3||mbTab===5||el.querySelector('dialog[open],input:focus')))return false
 drState=s
 const m=s.portable||{},busy=s.pending||s.status==='运行中'||m.phase?.endsWith('中'),ok=s.status==='已验证'
 const names={check:'检查活动任务',stage:'保存配置和工具卷',stop:'停止原服务',save:'归档数据库与平台数据',start:'启动原服务',recover:'恢复到隔离副本',test:'比对计数、租户访问和 Git', 'purge-test':'核对身份并回收副本'}
 const btn=(id,label)=>'<button data-dr="'+id+'" '+(busy||!s.online?'disabled':'')+'>'+label+'</button>'
 patchLive(el,`<section class=panel><div id=dlControls></div><div id=vaultBody></div></section><div id=mbHost></div><div id=rdHost></div>${ok?drKeyPanel(s,m):""}${ok?`<section class=panel><div class=space><h2>异机恢复准备度 · ${esc(m.phase||'待检查')}</h2><div class=row>${btn('scan','实时检查')}${m.fp?'':btn('pack','归档镜像并签名')}</div></div>
 <p>备份批次 ${esc(s.batch)} · 同机恢复已验证 · 异地副本及目标机未验证</p>
 <div class=hint>${m.at?new Date(m.at*1000).toLocaleString()+' · 源机剩余 '+rcSize(m.free)+' · 镜像可读 '+m.images.filter(x=>x.available).length+' / 4':'核对备份完整性、空间与镜像。'} ${busy?'任务由节点执行，请等待…':''}</div>
 ${(m.images||[]).map(x=>`<div class=entry><b>${esc(x.role)}</b><code>${esc(x.id.slice(0,16))}</code><span>${esc(x.arch||'缺失')} · ${rcSize(x.size)}</span>${badge(x.archived?'OCI '+rcSize(x.archived):x.available?'源机可读':'缺失',x.available)}</div>`).join('')}
 ${m.fp?`<h3>可迁移恢复包 · ${rcSize(m.size)}</h3>${btn('download','下载加密签名恢复包')}<div id=drProgress></div><p>单独保管节点 ~/aevp-archive/dr-center/exports/${esc(s.batch)}/passphrase 。恢复包对应备份时版本。</p>
 <details open><summary>独立 Ansible 预检 · 仅验证，不接管</summary><p>独立核对公钥指纹，在可信工程目录设置 AEVP_PROBE_IMAGE，替换解压和口令路径后执行。</p><code style="overflow-wrap:anywhere">python3 ansible/dr/ee.py preflight /解压目录 ${esc(m.fp)} /安全目录/passphrase</code></details>`:''}</section>`:''}<section class=panel><div class=space><h2>平台整机保护 · Ansible</h2></div>
 <p>覆盖全部租户。备份期间短暂停服，请暂停其他操作。重启后如会话失效，请重新登录。</p>
 <div style="background:linear-gradient(115deg,#122e50,#146078);color:white;padding:24px;border-radius:12px" class=space>
 <b>${s.online?'节点在线':'节点失联'}</b><b>${s.pending?'等待接单':esc(s.status)}</b><b>${s.size?rcSize(s.size):'暂无容量记录'}</b><b>异机待验证</b></div>
 <p>最近批次　${esc(s.batch||'尚未启动')}</p>
 ${s.events.map(e=>'<div class=space style="padding:9px;border-bottom:1px solid #dde6ef"><span>'+esc(names[e.step])+'</span><small>'+esc(e.start)+'</small>'+badge(e.end?'完成':busy?'执行中':'未完成',!!e.end)+'</div>').join('')}
 </section><section class=panel><div class=space><h2>隔离副本 · 最近任务记录</h2></div>
 <p>${ok?s.copy?'已保留 · 独立 Pod 和数据卷，仅本机访问':'已回收 · 备份仍保留':'等待验证结果'}。原库与租户验证库均保留。</p>
 <h2>异机恢复准备度</h2><p>本机归档范围包括后端、Pod 清单、数据库、Portal 数据、工具和发行卷。异机仍需核对镜像、系统环境、容量及备份异地副本。外部业务卷另行保护。</p>
 ${ok?btn('zip','导出签名灾备报告'):''}</section>`)
 vaultRows=s.catalog?.rows||[];dlDraw();mbDraw();rdPanel(s);await vaultLoad(null,signal)
 }catch(e){if(signal)throw e;el.textContent='服务暂不可用，正在等待节点恢复…'}
}
let custodyView=false,cuRecords=[],cuSelected='',cuStep=0,cuBusy=false
const cuHash=async data=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',data)),x=>x.toString(16).padStart(2,'0')).join('')
async function cuEvidence(demo){
 if(demo)return cuHash(new TextEncoder().encode(($('cuSample')?.value||cuRecords.find(x=>x.id===cuSelected).versions.at(-1).plan.ref)+' simulated evidence'))
 const f=$('cuProof').files[0]
 if(!f||f.size===0||f.size>10485760)throw Error('请选择 10 MiB 以内的保管凭据原件。')
 return cuHash(await f.arrayBuffer())
}
async function cuCall(action='list',signal){
 if(cuBusy)return
 if($('cuNotice'))$('cuNotice').textContent=''
 cuBusy=true
 try{
 const r=cuRecords.find(x=>x.id===cuSelected),v=r?.versions.at(-1)
 let url='/api/v1/custody',body
 if(action==='import'){
  const f=$('cuFile').files[0]
  if(!f||f.size>4096)throw Error('请选择本批次自查 JSON，最大 4 KiB。')
  body={op:action,raw:await f.text(),demo:$('cuDemo').checked}
 }else if(action==='export')url+='/'+r.id
 else if(action!=='list'){
  body={note:$('cuNote')?.value.trim()||'',op:action,id:r.id,version:r.events.length,confirmed:$('cuConfirm').checked}
  if((action==='return'||(action==='submit'&&r.state==='returned'))&&(body.note.match(/[一-龥A-Za-z0-9]/g)||[]).length<3)throw Error('请填写至少三个字的退回原因或补证说明。')
  if(!body.confirmed)throw Error('请先核对并勾选确认。')
  if(action==='submit'){
   const sites=[$('siteA').value,$('siteB').value]
   if(!sites[0]||!sites[1]||sites[0]===sites[1])throw Error('送审受阻 · 请选择两个不同地点。')
   Object.assign(body,{sites,ref:$('cuSample')?.value||$('cuRef').value,evidence:await cuEvidence(r.demo)})
   if(r.versions.some(x=>x.plan.evidence===body.evidence))throw Error('阻止重送 · 凭据内容与历史版本相同，请补交新凭据。')
  }else{
   if(action==='approve'&&await cuEvidence(r.demo)!==v.plan.evidence)throw Error('凭据摘要不一致，不能批准。')
   if(action==='approve')body.evidence=v.plan.evidence
   body.digest=v.digest
  }
 }
 const res=await fetch(url,{cache:'no-store',method:body?'POST':'GET',headers:{...(sso?{}:{Authorization:'Bearer '+key}),'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined})
 if(!res.ok)throw Error(({401:'请重新登录',403:'角色或审批身份不允许',409:'记录已变化或正在维护，请刷新'})[res.status]||'操作被拒绝，请检查批次、指纹、凭据编号与自查结果。')
 const data=await res.json()
 if(action==='export'){
  const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}))
  $('cuNotice').textContent='正在生成报告…'
  a.download='custody-'+(r.demo?'drill-':'')+r.id+'.json';a.click();$('cuNotice').textContent='已请求下载 '+a.download+' · 在浏览器下载列表查看，未收到可再次下载。';setTimeout(()=>URL.revokeObjectURL(a.href),30000);return
 }
 if(signal&&(signal.aborted||cuStep===1||cuStep===2||$('cuFile')?.files.length))return false
 cuRecords=data
 if(action==='import'){
  const h=await cuHash(new TextEncoder().encode(body.raw))
  cuSelected=data.find(x=>x.sha===h&&x.demo===body.demo)?.id;cuStep=0
 }else if(action!=='list')cuStep=action==='approve'?3:action==='return'?1:2
 cuDraw()
 }catch(e){if(signal)throw e;if($('cuNotice'))$('cuNotice').textContent=e.message}
 finally{cuBusy=false}
}
function custodyLink(previous,plan){
 if(!plan.previousDigest)return '历史版本未记录前版摘要'
 return previous.digest===plan.previousDigest?'前版摘要引用一致':'前版摘要引用不符，需复核'
}
function cuDraw(){
 const root=$('cuRoot');if(!root)return
 const eng=model.role==='engineer',r=cuRecords.find(x=>x.id===cuSelected)||cuRecords[0]
 cuSelected=r?.id
 const states={draft:'待补证',pending:'待复核',returned:'退回补证',approved:'已批准'}
 const button=(a,t)=>`<button class=primary data-cu="${a}">${t}</button>`
 let head=`<section class=panel><div class=space><h2>灾备材料保管与复核</h2>${eng?`<div class=row><input type=file id=cuFile accept=".json"><label><input type=checkbox id=cuDemo> 演练副本</label>${button('import','导入自查 JSON')}</div>`:''}</div>
 <p>仅导入本批次自查记录。请勿上传口令或私钥。演练审批不计入真实保管结果。</p>
 ${r?`<select id=cuPick>${cuRecords.map(x=>`<option value="${x.id}" ${x.id===r.id?'selected':''}>${x.demo?'演练':'自查'} · ${x.source.batch} · ${x.id} · ${states[x.state]}</option>`).join('')}</select>`:'暂无保管记录'}</section>`
 if(!r){root.innerHTML=head;return}
 const d=r.source,v=r.versions.at(-1),items=[['保管方式',d.method],['异地分存',d.separate],['独立取回',d.retrieved],['第二人复核',d.reviewed],['恢复包校验',d.actualPackageVerified],['真实解密',d.actualDecryption]]
 const n=items.filter(x=>x[1]).length,phase=(r.demo?'模拟 · ':'')+states[r.state]
 const proof=r.demo?(eng?'<label>演练凭据 <select id=cuSample><option>DR-07</option><option>DR-08</option><option>DR-09</option></select></label>':'<p>核对模拟凭据 '+esc(v?.plan.ref)+' · 无真实分存效力</p>'):'<p>选择本地保管凭据，仅计算 SHA-256，原件另行交接。</p><input type=file id=cuProof>'
 const plan=v?`<p>第 ${v.plan.revision} 版 · 恢复包地点 ${v.plan.sites[0]} / 口令地点 ${v.plan.sites[1]} · 凭据 ${esc(v.plan.ref)}</p><small>凭据 SHA-256　${v.plan.evidence}</small><p>冻结摘要　${v.digest}</p>`:'尚未冻结分存方案'
 let main=''
 if(cuStep===0)main=items.map(([k,x])=>`<div class=entry><b>${k}</b>${badge(x?typeof x==='string'?esc(x):'已声明':'待补充',!!x)}</div>`).join('')+`<p>自查时间 ${esc(d.checkedAt)} · 原始 JSON 未签名</p><details><summary>导入摘要与公钥指纹</summary>${r.sha}<br>${d.trusted}</details>`
 if(cuStep===0){
  const pending=items.filter(([,value])=>!value).map(([label])=>label)
  main='<div class="note">'+(pending.length?'未声明 · '+pending.join('、'):'六项均已声明，原件仍需单独核对')+'</div>'+main
 }
 if(cuStep===1){
 const site=(id,t)=>`<label>${t}<select id="${id}"><option value="">选择异地位置</option><option>A</option><option>B</option><option>C</option></select></label>`
 main=eng&&['draft','returned'].includes(r.state)?`<p>使用保管登记中的地点代号。同机存放不符合分存要求。</p><div class=row>${site('siteA','恢复包')}${site('siteB','口令')}</div>
 <label ${r.demo?"hidden":""}>凭据编号 <input id=cuRef value="${r.demo?'DR-07':''}" maxlength=40 placeholder="字母、数字、短横线或下划线"></label>${proof}
 <label><input type=checkbox id=cuConfirm> ${r.demo?'确认仅测试审批流程':'已核实分存地点、批次及取回记录'}</label> ${button('submit','冻结方案并送审')}`:plan
 }
 if(cuStep===1&&eng&&r.state==='returned')main='<div class=hint>退回原因 · '+esc(r.events.at(-1).note||'请补交新凭据')+'</div><label>补证说明 <input id=cuNote maxlength=200 placeholder="说明新增证据，不含口令"></label>'+main
 if(cuStep===2)main=plan+(r.state==='pending'?!eng?`${proof}<label>复核意见（退回必填）<input id=cuNote maxlength=200 placeholder='请勿填写口令或私钥'></label><label><input type=checkbox id=cuConfirm> 已核对批次和权限，确认复核决定</label><div class=row>${button('return','退回补证')}${button('approve',r.demo?'批准演练':'批准复核')}</div>`:'<div class=hint>等待独立复核员，工程师不能自批。</div>':'')
 if(cuStep===3)main=r.state==='approved'?`${plan}<div class=hint>${r.demo?'仅为流程演练，不证明真实异地保管。':'签名记录审批结论，不证明异机接管。'}</div>${button('export','导出签名报告 JSON')}`:'审批通过后开放签名导出。'
 if(cuStep===1)main='<div class=hint><b>源节点 → 恢复包 · '+(v?.plan.sites[0]||'待登记')+'</b><br>└→ 解密口令 · '+(v?.plan.sites[1]||'待登记')+'<br>独立渠道 → 可信公钥指纹 · 地点代号仅代表登记</div>'+main
 if(cuStep===4)main=r.versions.length<2?'至少需要两版冻结方案。':r.versions.slice(1).map(({plan:b},i)=>{
  const a=r.versions[i].plan
  return '<h3>V'+a.revision+' → V'+b.revision+' · '+(a.evidence===b.evidence?'凭据未变化':'已更新凭据')+'</h3><p>'+badge(custodyLink(r.versions[i],b),!!b.previousDigest&&b.previousDigest===r.versions[i].digest)+'</p>'+[['恢复包',a.sites[0],b.sites[0]],['口令',a.sites[1],b.sites[1]],['编号',a.ref,b.ref],['凭据摘要',a.evidence,b.evidence]].map(([k,x,y])=>'<div class=entry><b>'+k+'</b><span>'+esc(x)+(x===y?' · 未变化':' → '+esc(y))+'</span></div>').join('')+'<p>退回原因 · '+esc(b.returnReason||'历史未登记')+'</p>补证说明 · '+esc(b.explanation||'历史未登记')
 }).join('')
 if(cuStep===5)main=plan+'<p>原件留在本机，仅比对内容摘要。请勿选择密钥。</p><label>原始自查 JSON <input type=file id=cuSource></label><p id=cuMatch></p>'+(v?'<label>保管凭据 <input type=file id=cuCheck></label><p id=cuResult></p>':'')
 if(cuStep===0&&r.state==='approved')main+='<p>'+button('export','下载签名报告 JSON')+'</p>'
 root.innerHTML=head+`<section class=panel style="background:linear-gradient(115deg,#112d50,#155972);color:white"><div class=space><b>自查声明　${n} / ${items.length}</b><b>方案版本　${r.versions.length}</b><b>${phase}</b></div></section>
 <div class="note" style="margin:12px 0">${r.demo?'演练记录仅用于验证审批流程，不证明正式分存或异机接管。':'自查为人工声明，审批状态与实际异机接管结果分别核对。'}</div>
 <div class=row>${['保管总览','分存拓扑与补证','双人复核','签名报告','版本差异','保管证据'].map((t,i)=>`<button data-custep="${i}" class="${cuStep===i?'primary':''}">${t}</button>`).join('')}</div>
 <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(380px,100%),1fr));gap:16px"><section class=panel style="overflow-wrap:anywhere"><h2>${r.demo?'演练副本 · ':''}${['保管证据清单','分存登记','复核申请','保管复核报告','版本差异','保管证据核对'][cuStep]}</h2>${main}</section>
 <section class=panel><h2>操作时间线</h2>${r.events.slice().reverse().map(e=>`<div class=entry><b>${e.revision?"V"+e.revision+" · ":""}${esc(e.action)}<br><small>${esc(e.note||"")}</small></b><small>${e.role==='engineer'?'工程师':'复核员'} · ${new Date(e.at).toLocaleString()}</small></div>`).join('')}<details><summary>方案版本与凭据历史</summary>${r.versions.map(x=>`<p>v${x.plan.revision} · ${x.plan.sites.join(' / ')} · ${esc(x.plan.ref)}</p>`).join('')}</details></section></div>`
 root.insertAdjacentHTML('beforeend',verifierTools())
 for(const [id,out,h] of [['cuSource','cuMatch',r.sha],['cuCheck','cuResult',v?.plan.evidence]]){
  const input=$(id),target=$(out)
  if(input)input.onchange=async()=>{
   const file=input.files[0]
   target.textContent='正在核对…'
   try{const ok=file&&file.size<=10485760&&await cuHash(await file.arrayBuffer())===h
   if(input.files[0]===file)target.textContent=ok?'✓ 文件摘要一致':'未匹配 · 请核对文件及大小（上限 10 MiB）'}catch{target.textContent='读取失败'}
  }
 }
 $('cuPick').onchange=e=>{cuSelected=e.target.value;cuStep=0;cuDraw()}
}
function backups(){
 if(model.account==='north'&&['engineer','reviewer'].includes(model.role)&&custodyView){
  queueMicrotask(()=>cuCall())
  return '<div class=row><button data-dr="tenant">租户级备份</button>'+(model.role==='engineer'?'<button data-dr="platform">平台级备份</button>':'')+'<button class=primary>保管与复核</button></div><div id=cuNotice role=status style="color:#a3420b"></div><div id=cuRoot>读取记录…</div>'
 }

 const tabs=model.account==='north'&&model.role==='engineer'?'<div class=row><button data-dr="tenant" class="'+(!drView?'primary':'')+'">租户级备份</button><button data-dr="platform" class="'+(drView?'primary':'')+'">平台级备份</button><button data-cuopen>保管与复核</button></div>':model.account==='north'&&model.role==='reviewer'?'<button data-cuopen>保管与复核</button>':''
 if(tabs&&drView&&model.role==="engineer"){queueMicrotask(()=>drCall());return tabs+'<div id=drBody>读取节点状态…</div>'+verifierTools()}

 const list=model.backups.slice().sort((a,b)=>b.created-a.created)
 const item=list.find(x=>x.id===rcId)||list[0]
 rcId=item?.id||''
 if(!livePainting)rcData=null
 const m=model.maintenance
 const history=list.map(b=>'<div class="entry"><div><b>'+esc(b.id)+'</b><small>'+rcTime(b.created)+' · '+rcSize(b.bytes)+' · SHA-256 '+esc(b.sha256.slice(0,16))+'</small></div>'+badge(states[b.state],b.state==='Verified')+
 '<div class="row">'+(!m.enabled&&['Ready','Rejected'].includes(b.state)?button('request-restore','申请恢复验证',b.id):
 !m.enabled&&b.state==='Requested'?button('verify-restore','批准并验证',b.id,true)+button('reject-restore','驳回',b.id):'')+'</div></div>').join('')
 if(!livePainting)queueMicrotask(()=>rcLoad(item))
 return tabs+`<div class="rc"><style>
 .rc .stat{display:grid;grid-template-columns:repeat(4,1fr);padding:24px 10px;background:linear-gradient(110deg,#102b4a,#115974);border-radius:15px;color:white;margin:16px 0}
 .rc .stat div{padding:0 18px;border-right:1px solid #ffffff30}.rc .stat strong{display:block;font-size:26px}.rc .stat small{color:#c5dfef}
 .rc .panel{margin:12px 0;padding:20px;min-width:0}.rc .cols{display:grid;grid-template-columns:1.6fr 1fr;gap:16px}
 .rc .path{display:flex;flex-wrap:wrap;gap:12px;justify-content:space-between;align-items:center;padding:17px;background:#f1f7ff;border-radius:10px;margin:20px 0}
 .rc .path b,.rc small{display:block}.rc .step{border-left:3px solid #a9ddcd;padding:4px 12px 12px}
 .rc .ln{display:flex;gap:10px;flex-wrap:wrap;align-items:center;justify-content:space-between;border-top:1px solid #e1e8ef;padding:13px 0}
 .rc .hint{padding:12px;background:#edf5ff;color:#224d78;margin:14px 0;border-radius:8px}.rc .warn{background:#fff3da;color:#844500}.rc code{overflow-wrap:anywhere}.rc select,.rc input{width:auto;max-width:100%}.rc summary{cursor:pointer;color:#1359b4}.rc .rcscroll{overflow:auto}.rc td,.rc th{white-space:nowrap;padding:10px}
 @media(max-width:1050px){.rc .cols{grid-template-columns:1fr}.rc .stat{grid-template-columns:1fr 1fr;gap:14px}}
 </style><div class="space"><div class=row>备份记录 ${list.length?'<select id=rcPick aria-label="选择备份">'+list.map(x=>'<option value="'+esc(x.id)+'" '+(x===item?'selected':'')+'>'+rcTime(x.created)+' · '+states[x.state]+' · '+esc(x.id.slice(-6))+'</option>').join('')+'</select>':'暂无记录'}</div>
 <button data-rc="zip" class=primary id=rcZip disabled>↓ 导出签名报告</button></div>
 <div id=rcStats></div><div class=row id=rcTabs></div><div id=rcBody>读取备份信息…</div>
 <section class=panel><div class=space><h2>维护模式 · ${esc(model.account)}</h2>${badge(m.enabled?'维护中':'维护关闭',!m.enabled)}${badge(m.blockers.length?'等待释放 · '+m.blockers.join(' / '):'当前空闲',!m.blockers.length)}${button(m.enabled?'maintenance-off':'maintenance-on',m.enabled?'退出维护':'进入维护')}</div>
 <small>维护期间暂停新任务与恢复复核。无阻塞即可备份当前租户，整机备份需要分别维护两个租户。</small></section>
 <section class=panel><div class=space><h2>租户元数据备份</h2>${m.blockers.length?'等待任务排空':button('backup','创建备份','',true)}</div><p>仅包含本租户 PostgreSQL。批准后在独立新库验证，原库继续运行。</p>${history||'本项目还没有备份。'}</section>${verifierTools()}</div>`
}
async function rcFetch(id,zip=false){
 const res=await fetch('/api/v1/recovery/'+id+(zip?'.zip':''),{cache:'no-store',headers:sso?{}:{Authorization:'Bearer '+key}})
 if(!res.ok)throw Error(res.status)
 return zip?res.blob():res.json()
}
async function rcLoad(item){
 const root=$('rcBody')
 if(!root)return
 const can=['engineer','reviewer'].includes(model.role)
 let msg=can?'完成恢复验证后可查看逐表结果。':'请以工程师或复核员身份查看验证明细。'
 if(item?.state==='Verified'&&can){
  root.textContent='正在检查文件、源库和验证库…'
  try{
   const data=await rcFetch(item.id)
   if(root!==$('rcBody'))return
   rcData=data
  }catch{msg='无法完成核对，请检查备份文件、历史库关联、数据库连接及登录状态。'}
 }
 if(root!==$('rcBody'))return
 if(!rcData){
  root.innerHTML='<div class=hint>'+msg+' Git、介质和业务卷需单独保护。</div>'
  return
 }
 $('rcZip').disabled=false
 rcDraw()
}
function rcDifference(x){
 if(x.source==null)return '仅验证库有表'
 if(x.restored==null)return '仅源库有表'
 if(x.source!==x.restored)return '行数不同'
 return x.equal?'一致':'行数相同，内容不同'
}
function rcDraw(){
 const {backup:b,lifecycle:l,tables:t,timeline,scope}=rcData
 const good=t.filter(x=>x.equal).length
 const ln=(k,v)=>'<div class=ln><span>'+k+'</span>'+v+'</div>'
 const stage=n=>timeline.slice(-n).map(([s,a])=>'<div class=step>✓ '+esc(s)+'<small>'+rcTime(a)+'</small></div>').join('')
 const path=`<div class=path><div>原库<b>${esc(b.source)}</b></div>→<div>备份文件<b>${rcSize(b.bytes)}</b></div>→<div>${l.legacy?'历史候选库':'验证库'}<b>${esc(l.database)}</b></div></div>`
 const flags=badge(b.verdict,b.verdict==='三方一致')
 const diff=t.length-good
 const verdict=!b.restored?'验证库指纹与备份不符，请复核恢复记录':diff?
  '验证库指纹与备份一致，当前源库与验证库有 '+diff+' 张表不同':
  b.sourceFP===b.reference?'备份与验证库指纹一致，当前源库逐表一致':'逐表一致，但源库指纹仍需复核'
 const filters=['仅源库有表','仅验证库有表','行数不同','行数相同，内容不同']
 const shortcuts=filters.map((label,i)=>{
  const n=t.filter(x=>rcDifference(x)===label).length
  return n?'<button data-rc="diff'+i+'">'+label+' · '+n+' →</button>':''
 }).join('')
 $('rcStats').innerHTML='<div class=stat>'+[
 ['租户备份',model.backups.length+' 份','当前选择 '+rcSize(b.bytes)],
 ['恢复已验证',model.backups.filter(x=>x.state==='Verified').length+' / '+model.backups.length,'历史验证记录'],
 ['逐表一致',good+' / '+t.length,t.reduce((n,x)=>n+x.restored,0)+' 行 · '+(t.length-good)+' 张差异表'],
 ['当前验证库',rcSize(l.size),l.connections+' 个其他连接']].map(([k,v,n])=>'<div>'+k+'<strong>'+v+'</strong><small>'+n+'</small></div>').join('')+'</div>'
 $('rcTabs').innerHTML=['备份总览','保护范围','恢复验证','逐表比对','验证库管理'].map((s,i)=>'<button data-rc="'+i+'" class="'+(rcTab===i?'primary':'')+'">'+s+'</button>').join('')
 const steps='<small>按执行流程重建，未记录的时间不作估算。</small>'
 const root=$('rcBody')
 if(rcTab===0)root.innerHTML=`<section class="panel"><h2>${verdict}</h2><p>逐表比对使用当前源库。备份后的写入或表结构变化可能产生差异，需结合变更记录判断。</p><div class="row">${shortcuts}</div></section><div class=cols><section class=panel><div class=space><h2>所选备份</h2>${flags}</div><small>${esc(b.id)} · ${rcTime(b.created)}</small>${path}
 ${ln('备份文件与清单',badge('SHA-256 一致',true))}${ln('恢复库与备份时指纹',badge(b.restored?'一致':'差异',b.restored))}${ln('逐表行内容','<button data-rc="3">查看 '+t.length+' 张表 →</button>')}
 <small>核对时间 ${rcTime(b.checked)} · 源库数据可随业务变化</small></section><section class=panel><div class=space><h2>恢复验证进度</h2><button data-rc="2">完整时间线 →</button></div>${stage(4)}${steps}</section></div>`
 if(rcTab===1)root.innerHTML='<section class=panel><h2>租户备份保护范围</h2><div class=hint>'+esc(scope.join('。'))+'</div>'+['PostgreSQL · 冻结计划、执行记录、审批及库存','Git 仓库 · 应用配置及提交','安装介质、工具缓存及文件密钥','Portal 容器、配置和服务','OpenShift etcd、业务库、PVC 及 NAS'].map((s,i)=>ln(s,badge(i?'单独保护':'已覆盖',!i))).join('')+'</section>'
 if(rcTab===2)root.innerHTML='<div class=cols><section class=panel><h2>恢复验证时间线</h2>'+stage(6)+steps+'</section><section class=panel><h2>验证依据</h2>'+path+flags+'<details><summary>高级审计信息</summary>'+[['备份 SHA-256',b.sha256],['备份时指纹',b.reference],['当前源库',b.sourceFP],['验证库',b.restoredFP]].map(([n,v])=>ln(n,'<code>'+esc(v)+'</code>')).join('')+'</details><div class=hint>同实例新库验证，未切换原库。未验证异机接管或业务卷。</div><button data-rc="3">逐表检查 →</button></section></div>'
 if(rcTab===3){
  root.innerHTML=`<section class=panel><div class=space><h2>逐表一致性比对</h2><input id=rcQuery placeholder="搜索表名"><select id=rcFilter aria-label="筛选"><option>全部</option><option>仅差异</option><option>非空表</option><option>空表</option>${filters.map(x=>'<option>'+x+'</option>').join('')}</select></div><div class=hint>按当前源库与验证库的表名、行数及排序后的行内容摘要比较。源库后续写入可能产生差异。workspace_repairs 由逐表检查额外覆盖。</div><div id=rcRows></div></section>`
  $('rcFilter').onchange=$('rcQuery').oninput=()=>{rcPage=0;rcRows()}
  rcPage=0;rcRows()
 }
 if(rcTab===4){
  const due=l.until&&l.until*1000<=Date.now()
  const eligible=due&&!l.legacy&&!l.connections&&!model.maintenance.enabled
  root.innerHTML=`<section class=panel><div class=space><h2>验证库生命周期</h2>${badge(l.review,l.review==='保留')}</div>${path}
  <div class="hint ${l.legacy?'warn':''}">${l.legacy?'历史记录未登记库名，按受控候选和备份指纹核对。永久禁止通过此入口清理历史库。':'到期后需人工复核。批准仅登记处理意见，不会自动删除数据库。'}</div>
  ${ln('其他连接',String(l.connections))}${ln('复核到期日',l.until?rcTime(l.until):'长期保留')}
  <div class=row>${model.permissions.includes('retain-db')&&!model.maintenance.enabled?'<select id=rcDays>'+[0,1,7,30].map(n=>'<option value="'+n+'" '+(n===l.days?'selected':'')+'>'+(n?'从保存起 '+n+' 天':'长期保留')+'</option>').join('')+'</select><button data-rc="policy">保存保留策略</button>':''}
  <button data-rc="check">清理前检查</button>
  ${eligible&&l.review==='保留'?button('request-retirement','申请清理复核',b.id):''}
  ${l.review==='待复核'?(eligible?button('approve-retirement','批准转交运维',b.id):'')+button('reject-retirement','驳回',b.id):''}</div><div id=rcGuard role=status></div></section>`
 }
}
function rcRows(){
 const list=rcData.tables.filter(x=>x.name.toLowerCase().includes($('rcQuery').value.toLowerCase())&&($('rcFilter').selectedIndex>=4?rcDifference(x)===$('rcFilter').value:[true,!x.equal,!!(x.source||x.restored),x.source===0&&x.restored===0][$('rcFilter').selectedIndex]))
 $('rcRows').innerHTML='<div class=rcscroll><table><thead><tr><th>表名</th><th>原库行数</th><th>恢复行数</th><th>行内容</th></tr></thead><tbody>'+list.slice(rcPage*8,rcPage*8+8).map(x=>'<tr><td>'+esc(x.name)+'</td><td>'+(x.source??'缺表')+'</td><td>'+(x.restored??'缺表')+'</td><td>'+badge(rcDifference(x),x.equal)+'</td></tr>').join('')+'</tbody></table></div><div class=space>共 '+list.length+' 张表 · 第 '+(rcPage+1)+' 页<button data-rc="prev" '+(!rcPage?'disabled':'')+'>上一页</button><button data-rc="next" '+((rcPage+1)*8>=list.length?'disabled':'')+'>下一页</button></div>'
}
document.addEventListener('change',e=>{if(e.target.id==='rcPick'){rcId=e.target.value;rcTab=0;render()}})
async function rcAction(op){
 if(/^diff[0-3]$/.test(op)){
  rcTab=3;rcDraw()
  $('rcFilter').selectedIndex=4+Number(op.slice(-1))
  rcRows()
  return
 }
 const id=rcId
 if(op==='policy'){
  if(confirm('保存后从现在起重新计算复核期限，取消既有清理申请；不会删除数据。'))return request('retain-db',{id,days:+$('rcDays').value})
  return
 }
 if(op==='check'){
  const node=$('rcGuard')
  try{
   const {lifecycle:l}=await rcFetch(id)
   node.textContent=[l.legacy?'历史关联未确认':'已登记',l.connections+' 个其他连接',!l.until?'长期保留':l.until*1000>Date.now()?'尚未到期':'已到期','未执行删除'].join(' · ')
  }catch{node.textContent='无法核实，禁止清理。'}
  return
 }
 if(op==='zip'){
  try{
   const file=await rcFetch(id,true)
   if(file.type!=='application/zip')throw Error()
   const a=document.createElement('a')
   a.href=URL.createObjectURL(file);a.download='recovery-'+id+'.zip';a.click()
   setTimeout(()=>URL.revokeObjectURL(a.href),30000)
  }catch{notify('导出失败，请重新检查登录、备份和验证库。')}
  return
 }
 if(op==='prev'||op==='next'){rcPage+=op==='next'?1:-1;return rcRows()}
 rcTab=+op;rcDraw()
}
function consumption(){
  const {reserved:r,inventory:i,budget:b}=model.planning
  const money=fen=>'¥'+(fen/100).toFixed(2)
  return '<section class="panel"><div class="space"><h2>项目并发预留</h2>'+badge(r.active+' 份活动计划',true)+'</div>'+
    '<div class="numbers">'+[['已预留',money(r.monthlyFen)],['可用预算',money(b.monthlyFen-r.monthlyFen)],['占用目标',r.targets.length]].map(([k,v])=>'<div class="metric"><small>'+k+'</small><b>'+v+'</b></div>').join('')+'</div>'+
    (r.targets.length?'<p>'+r.targets.map(esc).join(' / ')+'</p>':'')+
    (i?i.pools.map(pool=>{
      const used=r.pools[pool]||{demand:[0,0,0,0,0,0],workers:[0,0,0]}
      return '<details><summary>'+esc(pool)+' · 预留 / 可用总量</summary><p>'+i.available[pool].map((limit,n)=>['ECS','vCPU','内存 GiB','磁盘 GiB','负载均衡','快照'][n]+' '+used.demand[n]+' / '+limit).join('　')+'</p>'+
        '<p>'+i.zones[pool].map((limit,n)=>'区 '+(n+1)+' Worker '+used.workers[n]+' / '+limit).join('　')+'</p></details>'
    }).join(''):'')+'</section>'
}
function receiptsPanel(){
  return '<section class="panel"><h2>预检回执与关联证据</h2><p>将成功回执导入原向导的核对页，再由复核员上传已完成的 v3 报告。签名仅证明离线关联。</p>'+
    (model.planning.receipts.filter(x=>!x.receipt.deployment).map(({receipt:r,digest,bundle})=>{
      const download=(kind,label)=>'<button data-download="'+kind+'" data-id="'+digest+'">'+label+'</button>'
      return '<div class="history"><div class="space"><b>'+r.execution+' · 第 '+r.attempt+' 次</b>'+badge(r.outcome,r.outcome==='Succeeded')+'</div>'+
        '<small>冻结摘要 '+r.frozen+' · '+r.finished+'</small><div class="row">'+
        (r.outcome==='Succeeded'?download('receipt','下载成功回执')+(bundle?download('bundle','下载签名证据包'):
          model.permissions.includes('link-evidence')?'<input type="file" accept=".json" aria-label="选择关联报告" id="upload-'+digest+'">'+button('link-evidence','复核并签名',digest):''):'已释放预留')+'</div></div>'
    }).join('')||'<small>暂无预检回执</small>')+'</section>'
}
async function receiptAction(b){
  const entry=model.planning.receipts.find(x=>x.digest===(b.dataset.id||b.dataset.value))
  if(!entry)return
  if(b.dataset.download){
    const body=b.dataset.download==='bundle'?entry.bundle:{receipt:entry.receipt,digest:entry.digest,proof:entry.proof}
    const a=document.createElement('a')
    a.href=URL.createObjectURL(new Blob([JSON.stringify(body,null,2)],{type:'application/json'}))
    a.download=b.dataset.download+'-'+entry.receipt.execution+'.json'
    a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1500)
    return
  }
  const file=$('upload-'+entry.digest).files[0],previous=model
  if(!file||file.size>250000)return notify('请选择 250 KB 以内的 v3 报告。')
  try{
    const raw=await file.text()
    JSON.parse(raw)
    if(model===previous)return request('link-evidence','{"frozen":"'+entry.frozen+'","report":'+raw+'}')
  }catch{return notify('报告读取失败。')}
}
function reviewInstallations(budgetOnly=false){
  const {reviews,budget}=model.planning
  return '<section class="panel"><div class="space"><h2>项目并发预算（720 小时）</h2>'+badge(budget.version?'¥'+(budget.monthlyFen/100).toFixed(2)+' · v'+budget.version:'待设置',!!budget.version)+'</div>'+
    (model.permissions.includes('set-budget')?'<div class="row"><label>新上限（元）<input id="cap" type="number" min="0.01" step="0.01"></label>'+button('set-budget','保存预算')+'</div>':'')+
    '<p>仅受控采集的离线库存可送审。入队时合并核算所有活动计划，结束即释放。存在预留时不可调整预算或替换库存。</p></section>'+
    (budgetOnly?'':'<section class="panel"><h2>冻结与审批 · 最近 20 条</h2><p>审批窗口一小时。执行前动态核验模拟身份，只运行本地 Ansible 预检。</p>'+
    (reviews.filter(r=>!r.manifest.result.deployment).map(r=>{
      const m=r.manifest
      const actions=!r.current||r.job?'':r.state==='Pending'?button('approve-install','批准',r.digest,true)+button('reject-install','驳回',r.digest):
        r.state==='Approved'?button('run-install','加入安装预检队列',r.digest,true):''
      return '<div class="history"><div class="space"><b>'+r.digest.slice(0,12)+' · ¥'+(m.result.monthlyFen/100).toFixed(2)+'</b>'+
        badge(r.state+' · '+(r.current?'有效期内':'需重新评估'),r.state==='Approved'&&r.current)+'</div>'+
        '<p>'+Object.keys(m.identities).map(esc).join(' / ')+' · Git '+m.revision.slice(0,10)+' · 预算 v'+m.budget.version+' · '+esc(r.job||'未入队')+'</p>'+
        '<small>提交人 '+r.author.slice(0,10)+' · 复核人 '+(r.reviewer?.slice(0,10)||'—')+' · 截止 '+r.expires+'</small>'+
        '<details><summary>核对冻结清单与任务</summary><pre>'+esc(JSON.stringify(m,null,2))+'</pre></details><div class="row">'+actions+'</div></div>'
    }).join('')||'<small>尚无冻结版本</small>')+'</section>')
}
function planning(){
  const {inventory:i,references,history}=model.planning
  const upload=(id,label,action)=>model.permissions.includes(action)?
    '<div class="row"><input type="file" id="'+id+'" accept=".json" aria-label="'+label+'">'+button(action,label,'',true)+'</div>':''
  return '<section class="panel"><div class="space"><h2>资源库存</h2>'+button('collect-inventory','双云只读采集与询价','',true)+button('sample-inventory','生成当前样例库存')+'</div>'+
    (i?'<p>'+badge(i.fresh?'有效':'已失效',i.fresh)+' '+(i.collected?'受控离线采集':'仅估算')+' · '+i.digest.slice(0,12)+' · '+i.pools.join(' / ')+'</p><small>采集 '+i.capturedAt+' · 截止 '+i.expires+'</small>':'<p>请导入最近 24 小时的库存。</p>')+
    (i?'<details><summary>查看每小时单价（人民币分）</summary><p>ECS / vCPU / 内存 GiB / 磁盘 GiB / 负载均衡 / 快照</p>'+
      Object.entries(i.rates).map(([name,rates])=>'<p>'+esc(name)+'　'+esc(rates.join(' / '))+'</p>').join('')+'</details>':'')+
    upload('inventory','导入库存','import-inventory')+'</section>'+
    '<section class="panel"><h2>凭据授权 · Secret Store</h2><p>'+(model.planning.external?'外部元数据只读，仅支持估算，不可送审。':'复核员按目标及用途签发 8 小时样例授权。')+'轮换或撤销会使相关评估失效。</p>'+
    references.map(r=>'<div class="history"><div class="space"><b>'+esc(r.slot)+' · v'+r.version+'</b>'+badge(r.state,r.state==='Active')+'</div>'+
      '<div class="row"><small>'+(r.state==='Active'?'截止 '+r.expires:'')+'</small>'+(model.planning.external?'':button('issue-reference',r.version?'轮换授权':'签发授权',r.slot))+
      (!model.planning.external&&r.state==='Active'?button('revoke-reference','撤销',r.slot):'')+'</div></div>').join('')+'</section>'+
    (model.role==='reviewer'&&model.planning.site?.trusted?'<details class="panel"><summary>现场授权与双签验收</summary>'+sitePanel(model.planning)+'</details>':'')+
    consumption()+reviewInstallations()+receiptsPanel()+'<section class="panel"><h2>复算与历史 · 最近 20 条</h2><p>从单文件向导导出复算输入。仅提交样例 JSON，禁止上传密钥。费用按峰值 × 720 小时估算，仅供演练。</p>'+
    (!i?.fresh?'<p>需要有效库存。</p>':upload('plan','复算并保存','assess-plan'))+
    history.filter(h=>!h.deployment).map(h=>'<div class="history"><div class="space"><b>'+h.digest.slice(0,12)+' · ¥'+(h.monthlyFen/100).toFixed(2)+'</b>'+
      badge(!h.current?'需重新复算':h.blocked?'容量或网络阻塞':'离线可容纳',h.current&&!h.blocked)+'</div>'+
      '<small>'+h.recorded+' · 库存 '+h.inventory.slice(0,12)+' · NOT_TESTED</small>'+
      (h.targets.length>1?'<p>多目标估算仅供比较，请分别创建单集群计划。</p>':!model.planning.external&&h.current&&!h.blocked&&i?.collected?(model.planning.budget.monthlyFen>=h.monthlyFen?button('freeze-install','冻结并送审',h.digest):'<p class="issue">超预算或尚未设置上限</p>'):'')+
      h.targets.map(t=>'<p><b>'+esc(t.pool)+'</b> · '+esc(t.binding.slot)+' v'+t.binding.version+' · '+t.tasks.length+' 项任务 · Worker '+t.target+' → 峰值 '+t.peak+' · ¥'+(t.hourlyFen/100).toFixed(2)+'/小时</p>'+
        '<small>'+t.demand.map((n,j)=>n+' '+['ECS','vCPU','GiB 内存','GiB 磁盘','负载均衡','快照'][j]).join(' / ')+'</small>'+
        '<details><summary>复核任务顺序</summary><ol>'+t.tasks.map(task=>'<li>'+esc(['设置安装范围','准备镜像','创建集群','配置云组件','接入 Worker','验证平台'][task.stage])+' · '+esc(task.kind)+'</li>').join('')+'</ol></details>'+
        [...t.errors,...t.warnings].map(x=>'<div class="feedback">'+esc(x)+'</div>').join('')).join('')+'</div>').join('')+'</section>'
}
async function uploadPlan(action){
  const plan=action==='assess-plan', file=$(plan?'plan':'inventory').files[0], previous=model
  if(!file||file.size>15000)return notify('请选择 15 KB 以内的 JSON 文件。')
  try {
    const raw=await file.text()
    if(model!==previous)return
    JSON.parse(raw)
    return request(action,plan?'{"inventory":"'+model.planning.inventory.digest+'","plan":'+raw+'}':raw)
  }catch{return notify('无法读取 JSON 文件。')}
}
function pageContent(){
 const reviewing=model.role==="reviewer"
 return evidenceLink(tab)+(reviewing&&deskPages[tab]?deskPages[tab]():({diskGuard,cloudPage,automation,installState,security,baoDesk,alertCenter,performanceCenter,scanCenter,fleet,groups,snapshot,runs,reports,multi,overview,health,quick,management,media,deploy,planning,platform,clusters,queue,repository,jobs,backups})[tab]())
}
function render(){
  lockSeat()
  resetLive()
  const reviewing=model.role==='reviewer'
  if(reviewing&&!reviewMenu().some(g=>g.slice(1).some(x=>x[0]===tab)))tab='overview'
  const title=reviewing?reviewMenu().flatMap(g=>g.slice(1)).find(x=>x[0]===tab)[1]:tabs[tab]
  document.title=(title||'项目控制台')+' · AEVP'
  $('signin').hidden=true
  $('console').hidden=false
  $('console').innerHTML='<div class="shell'+(reviewing?' reviewShell':'')+'"><aside>'+(reviewing?reviewNav():navigation())+
    '<div class="navend">OpenShift · 按集群选择<br>离线演练 · Hub 未连接</div></aside><main><header class="space"><b>OpenShift on Alibaba Cloud　/　工程验证门户</b>'+
    '<div class="row">'+badge(tab==='cloudPage'&&readMode==='history'?'只读快照 · Hub 未连接':'离线演练 · Hub 未连接',false)+badge(model.account+' / '+roles[model.role]+(model.identity?' · '+model.identity.provider+' '+model.identity.subjectHash.slice(0,10):''),true)+'<button id="logout">退出</button></div></header>'+
    '<article>'+(model.maintenance.enabled?'<div class="note space">维护中 · 暂停新任务<button data-tab="backups">查看维护状态</button></div>':'')+(tab==='fleet'?fleetHeader():'<div class="space title"><div><h1>'+title+'</h1><p>项目 '+esc(model.account)+' · '+model.platform.runtime+' / '+model.platform.profile+(tab==='cloudPage'&&readMode==='history'?' · 历史数据 · 未连接云端':' · 现场未实测')+'</p></div>'+
    '</div>')+'<div id=liveContent>'+pageContent()+'</div>'+'</article></main></div>'
  window.portalLists?.mount()
  mountMediaLab().catch(e=>notify(e.message))
  mountIdentity()
  mountGroupCenter().catch(e=>notify(e.message))
  mountACM()
  perfMount()
  diskGuardMount()
  monitorMount()
  automationMount()
  transferMount()
  mountLive()
}
async function request(action='workspace',data,nextTab,probe=false){
  if(busy)return
  busy=true
  $('console').setAttribute('aria-busy','true')
  $('notice').textContent='正在处理…'
  clearTimeout(timer)
  try {
    const before=key
    const expected=!model&&!sso?loginRole:''
    const load=()=>fetch('/api/v1/'+action,{method:data?'POST':'GET',cache:'no-store',
      headers:{...(expected?{'X-Portal-Expected-Role':expected}:{}),...(sso?{}:{Authorization:'Bearer '+key}),...(!model&&!sso?{'X-Portal-Session':'login'}:{}),'Content-Type':'application/json'},body:typeof data==='string'?data:JSON.stringify(data)})
    let response
    try{response=await load()}catch(err){
      if(data||action!=='workspace'||key!==before)throw err
      response=await load()
    }
    if(before!==key)return
    if(expected&&response.status===403){
      key=''
      if((await response.json()).error==='role_mismatch')return notify('令牌与所选身份不符，请重新获取'+roles[expected]+'令牌。')
      return notify('访问被拒绝，请核对项目及身份。')
    }
    if(response.status===401&&sessionEnd){
      const ok=await contactSession('status')
      if(before!==key)return
      if(!ok||data||action!=='workspace')return notify('请求未确认，请刷新数据核对。未重复提交。')
      response=await load()
      if(before!==key)return
      if(response.status===401)return notify('工作区请求被拒绝，请核对当前身份。')
    }
    if(response.status===401){const saved=saveDraft()||hasDraft();clearLogin();if(probe){$('notice').textContent='';return}return notify(saved?'会话已过期，草稿已保留。请在本标签页以原身份重新登录。':'令牌无效或已过期，请重新登录。')}
    if(response.status===409&&action.endsWith('-storage'))return notify('回收未执行。请刷新预览，核对申请人、宽限期、引用和文件身份。')
    if(response.status===409&&action.endsWith('-media'))return notify('请刷新批次，核对审批身份、签名时效、活动预留和可用空间。')
    if(response.status===409&&action.endsWith('-repair'))return notify('请检查工单时效、当前目录归属、审批和活动作业后刷新。')
    if(response.status===409&&action.startsWith('site-'))return notify('请核对角色、公钥、签名、授权窗口、事件顺序和生成配置摘要。')
    if(response.status===409&&action==='link-evidence')return notify('报告与回执不匹配、身份冲突或已经签名。')
    if(response.status===409&&action==='plan-deployment')return notify('请核对工具缓存、目标介质版本和架构、采集时间与实验授权。')
    if(response.status===400&&action==='plan-deployment')return notify('请核对名称、区域、网络与组件组合。')
    if(response.status===409&&['run-install','run-deployment','confirm-deployment','retry'].includes(action))return notify('请刷新并核对审批、最终确认有效期与项目预留。')
    if(response.status===409&&action?.endsWith('-install'))return notify('计划、身份或预算已变化，请重新采集、复算并送审。')
    if(response.status===409&&action==='assess-plan')return notify('请刷新库存，并核对该项目每个目标与用途的有效授权。')
    if(!response.ok)return notify(response.status===409?'状态已改变、配置相同或校验未通过，请刷新核对。':'请求被拒绝或服务不可用。')
    const signingIn=!model
    const nextModel=await response.json()
    if(before!==key)return
    if(expected&&nextModel.role!==expected){
      key=''
      return notify('令牌与所选身份不符，请重新获取对应令牌。')
    }
    if((!nextModel.security&&tab==='security')||(tab==='baoDesk'&&(!nextModel.security||nextModel.security.manage)))tab='overview'
    model=nextModel
    const lease=response.headers.get('X-Portal-Session')
    if(signingIn&&(lease||otpSession||response.headers.get('X-Portal-Leased')==='1')){
      key=lease||key
      otpSession=false
      lastTouch=performance.now()
      sessionEnd=lastTouch+1800000
      leaseLimit=lastTouch+28800000
      if(!lease)contactSession("status")
    }
    if(signingIn)cloudReset()
    if(signingIn&&model.role==='reviewer')tab='overview'
    const resumed=signingIn&&model.role!=='reviewer'&&restoreDraft()
    const training=signingIn&&model.role!=='reviewer'&&!resumed&&openTrainingDraft()
    if(signingIn&&returnView){
      const v=returnView
      returnView=null
      if(v.account===model.account&&v.role===model.role){
        tab=v.tab
        monitorScope=v.monitorScope
        monitorPage=v.monitorPage
        monitorIndex=v.monitorIndex
        monitorFilter=v.monitorFilter
      }
    }
    if(action==='review-cluster'){
      tvPage=3;opsFilter=0;reviewFocus=model.reviewTaskId||''
    }
    if(nextTab)tab=nextTab
    render()
    $('notice').textContent=''
    if(training)notify('已载入课程样例，请核对参数。未提交计划。')
    if(resumed)notify('已恢复离线草稿，请核对授权、库存和介质。未重放任何操作。')
  }catch{notify('连接失败，请确认本机演练服务正在运行。')}
  finally{
    busy=false
    $('console').setAttribute('aria-busy','false')
    if(pendingLogout){
      pendingLogout=false
      if(model)logout()
    }
  }
}
let loginRole='',otpSession=false,qrTimer
function setMethod(otp){
  $('otpForm').hidden=!otp
  $('tokenForm').hidden=otp
  $('useOtp').setAttribute('aria-pressed',String(otp))
  $('useToken').setAttribute('aria-pressed',String(!otp))
  $('loginHint').textContent=otp?'项目 north　/　选择登录身份':'首次绑定或应急恢复时，请使用对应身份的令牌。'
  $('key').value=''
  selectLoginRole(loginRole||(otp?'engineer':''))
}
$('useOtp').onclick=()=>{if(!busy)setMethod(true)}
$('useToken').onclick=()=>{if(!busy)setMethod(false)}
$('otpCode').onkeydown=e=>{if(e.key==='Enter')$('otpEnter').click()}
$('otpEnter').onclick=async()=>{
  if(busy||model||!loginRole||$('otpForm').hidden)return
  const code=$('otpCode').value.trim()
  if(!/^[0-9]{6}$/.test(code))return $('otpError').textContent='请输入 6 位数字。'
  busy=true
  $('otpCode').value=''
  $('otpError').textContent=''
  try{
    const r=await fetch('/api/v1/otp-login',{method:'POST',cache:'no-store',headers:{'Content-Type':'application/json'},body:JSON.stringify({role:loginRole,code})})
    if(!r.ok){
      $('otpError').textContent=r.status===429?'尝试次数过多，请在 '+(await r.json()).wait+' 秒后重试或使用应急令牌。':r.status===401?'验证失败。请核对身份，使用下一组新验证码。':'当前无法登录，请稍后重试。'
      return
    }
    key=r.headers.get('X-Portal-Session')
    if(!key)throw Error()
    otpSession=true
  }catch{return $('otpError').textContent='未能连接登录服务。'}
  finally{busy=false}
  await request()
  otpSession=false
}

function selectLoginRole(role){
  loginRole=role
  $('otpCode').value=''
  $('otpError').textContent=''
  $('otpEnter').disabled=!role
  $('otpEnter').textContent='以'+roles[role]+'身份登录 →'
  for(const b of document.querySelectorAll('[data-login-role]'))b.setAttribute('aria-pressed',String(b.dataset.loginRole===role))
  $('key').placeholder=role?'粘贴'+roles[role]+'令牌':'粘贴访问令牌'
  $('login').textContent=role?'以'+roles[role]+'身份进入 →':'进入工作区 →'
}
for(const b of document.querySelectorAll('[data-login-role]'))b.onclick=()=>{
  if(busy||model||$('login').disabled)return
  selectLoginRole(b.dataset.loginRole)
  $($('otpForm').hidden?'key':'otpCode').focus()
}
$('key').onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)$('login').click()}
$('login').onclick=()=>{
  if(busy||model||!$('key').value.trim()||$('tokenForm').hidden)return
  key=$('key').value.trim()
  $('key').value=''
  request()
}
function verifierTools(){
 return '<section class="panel"><div class="row"><strong>交付包验签</strong><button data-verifier="open">打开验签工具 ↗</button><button data-verifier="save">下载离线工具</button></div><small>支持保管签名 JSON 及工程、应用、恢复验证、ACM 评审、灾备演练 ZIP，历史工程包仅验证回执签名。预置本项目公钥，请独立核对指纹。</small></section>'
}
async function launchVerifier(mode){
 const win=mode==='open'?window.open('about:blank','_blank'):null
 if(mode==='open'&&!win)return alert('请允许弹窗或下载离线工具。')
 if(win)win.opener=null
 try{
  const response=await fetch('/api/v1/verifier',{headers:sso?{}:{Authorization:'Bearer '+key}})
  if(!response.ok)throw Error()
  const url=URL.createObjectURL(new Blob([await response.arrayBuffer()],{type:'text/html;charset=utf-8'}))
  if(win)win.location.replace(url)
  else{
   const a=document.createElement('a')
   a.href=url;a.download='AEVP-Verify.html';a.click()
  }
  setTimeout(()=>URL.revokeObjectURL(url),120000)
 }catch{win?.close();alert('无法获取验签工具，请检查登录状态。')}
}
$('console').onclick=e=>{
  if(e.target.closest('[data-sc]'))return scanAction(e.target.closest('[data-sc]').dataset.sc)
  const opButton=e.target.closest('button')
  if(opButton&&!busy){
    const d=opButton.dataset
    if(model.role==='reviewer'&&d.case!==undefined)return openCase(+d.case)
    if(d.tv)return tvAction(d)
    if(d.ops!==undefined){opsPage=+d.ops;tab='health';return render()}
    if(d.period)return request('ops-policy',{minutes:+d.period})
    if(d.sample!==undefined)return request('ops-policy',{inspect:true})
    if(d.opsfilter!==undefined){reviewFocus='';opsFilter=+d.opsfilter;return render()}
    if(d.tab){reviewFocus='';opsFilter=0;if(d.tab==='queue')tvPage=opsActive(model.queue).length?3:0}
  }
  if(e.target.dataset.keytool)return downloadDrTool()
  if(e.target.hasAttribute('data-cuopen')){custodyView=true;render();return}
  if(e.target.dataset.cu)return cuCall(e.target.dataset.cu)
  if(e.target.dataset.custep){cuStep=Number(e.target.dataset.custep);$('cuNotice').textContent='';cuDraw();return}
  const dr=e.target.dataset.dr
  if(dr)custodyView=false
  if(dr){if(['tenant','platform'].includes(dr)){drView=dr==='platform';render();return}return drCall(dr)}
  const rc=e.target.closest('[data-rc]')
  if(rc)return busy?undefined:rcAction(rc.dataset.rc)
  const verifier=e.target.closest('[data-verifier]')
  if(verifier)return launchVerifier(verifier.dataset.verifier)
  const b=e.target.closest('button')
  if(busy){
    if(b?.id==='logout')pendingLogout=true
    return
  }
  if(!b)return
  if(b.dataset.cloud)return cloudClick(b)
  if(b.hasAttribute('data-host-report')){
    const report={format:'aevp-lite-readiness/v2',tenant:model.account,...model.management,workspace:model.management.workspace?.state,pins:model.planning.wizard.pins}
    const a=document.createElement('a')
    a.href=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:'application/json'}))
    a.download='aevp-lite-readiness.json'
    a.click()
    setTimeout(()=>URL.revokeObjectURL(a.href),1000)
    return
  }
  if(b.closest(".acdialog") || b.hasAttribute("data-ac"))return
  if(b.dataset.replica){
    mvReplica=b.dataset.replica!=='back'
    dcTarget=b.dataset.replica==='apsara-lab'?'apsara-lab':'public-lab'
    mvTab=0;mvKey='';render()
    return
  }
  if(b.dataset.tab==='multi'){mvReplica=false;mvTab=0;mvKey=''}
  if(b.dataset.dc!==undefined)return dcClick(b)
  if(b.closest(".mv"))return multiClick(b)
  if(fleetClick(b))return
  if(b.dataset.deploy)return deploymentAction(b)
  if(b.id==='logout')return logout()
  if(b.hasAttribute('data-refresh'))return document.querySelector('article .liveBar [data-now]')?.click()
  if(b.dataset.tab){tab=b.dataset.tab;return render()}
  if(!b.dataset.action&&!b.dataset.download)return
  const {action,value}=b.dataset, {head,proposal}=model.repository
  if(action==='maintenance-on'||action==='maintenance-off')return request(action,{})
  if(action==='save-group'){
    const input=b.closest('label').querySelector('input')
    return request(action,{uid:value,label:input.value.trim(),revision:model.fleetGroups[value]?.revision||0})
  }
  if(action==='redrive-alert'){
    if(!confirm('已核对网关与订阅目标，允许该队首按原幂等键开启下一轮有限重试？'))return
    return request(action,{id:value})
  }
  if(action?.endsWith('-storage')){
    if(action==='release-storage'&&!confirm('将复核并永久删除该申请对应的一份本地缓存，确认执行？'))return
    return request(action,action==='request-storage'?{revision:value}:{id:value})
  }
  if(action?.endsWith('-media'))return request(action,action==='request-media'?{revision:value}:{id:value})
  if(action?.endsWith('-repair'))return request(action,action==='request-repair'?{digest:value}:{ticket:value})
  if(b.dataset.download||action==='link-evidence')return receiptAction(b)
  if(['import-inventory','assess-plan'].includes(action))return uploadPlan(action)
  if(['issue-reference','revoke-reference'].includes(action)){
    const ref=model.planning.references.find(r=>r.slot===value)
    return request(action,{slot:value,version:ref.version})
  }
  if(['sample-inventory','collect-inventory'].includes(action))return request(action,{})
  if(action==='set-budget'){
    const raw=$('cap').value
    if(!/^[0-9]{1,11}(\.[0-9]{1,2})?$/.test(raw)||Number(raw)<=0)return notify('请输入正数，最多两位小数。')
    return request(action,{monthlyFen:Math.round(Number(raw)*100),version:model.planning.budget.version})
  }
  if(action==='confirm-deployment'){
    const r=model.planning.reviews.find(r=>r.digest===value)
    return request(action,{digest:value,preview:r.preview.digest})
  }
  if(['freeze-install','approve-install','reject-install','run-install','run-deployment'].includes(action))
    return request(action,{digest:value},tab==='deploy'?'deploy':action==='run-install'?'queue':'planning')
  if(action==='lite'){
    return request('discover',{profile:'Lite'},'platform')
  }
  if(action==='register')return request(action,{name:$('cluster').value})
  if(action==='review-cluster'){
    const key=Array.from(crypto.getRandomValues(new Uint8Array(12)),x=>x.toString(16).padStart(2,'0')).join('')
    return request(action,{name:value,key},'queue')
  }
  if(action==='discover')return request(action,wizardInput())
  if(['initialize','accept-plan','reject-plan'].includes(action))return request(action,{digest:value})
  if(action==='preset')return preset(value)
  const payload={propose:()=>({head,replicas:dcChanges()}),rollback:()=>({head}),
    approve:()=>({head,proposal}),reject:()=>({head,proposal}),run:()=>({head,sample:value}),backup:()=>({})}
  request(action,payload[action]?payload[action]():{id:value})
}

const DR_TOOL='H4sIAAAAAAAC/8y9fXsjx3Un+j8/RQ9sMcCwCQINgARBNmlqhhrRmuFMhiMpNsUZN4EC2R6wG+5uDIcicR85WdvxuzexncRxNnbixHlxpOwmG8vyS55n7ze5K1LyX/sV7vmdququboCcUeLkXtkDdldXnTp16rzV26nVa72wm5wMhXWYHA3WVvFrDbzgwH3zcP7G9trqkUg8q3voRbFI3FHSn2+rtMA7Eu4TXxwPwyixumGQiCBxS8d+Lzl0e+KJ3xXz/GL7gZ/43mA+7noD4dZLCsBhkgznxedG/hO3dEMWn98R3VHkJyfz98KB3z0pZXB7ou+NBsl8HHWt3wrCQPzWihV3I3+okkZB7PXFvB8MfPpm/daxFx/Nq0TxxBsge3IyENNyr6CaQHRN6IRl4icDsXbx+b84/9HXz9/54q//4K/ef/cbH/z1zz94719//Xdf+/Cdz68uyCwzqwx6beb66X74dD723/SDg85+GPVENE8p4/2wd3J65EUHftCprex73ccHUTgKep2P9Rv9xb630g0HYdT5WL3piOb+Sp8a3am3hk8X6tVFa94bDoH3SZyII7t0j2C/RB1k7dwo2bEXxPOxiPz++FB4VJ1djcJjO/CenPb8eDjwTjr9gXi64g38g2DeJwBxp0v0FNHKZ0dx4vdP5hWFO/HQox7bF8mxEMHKgTfs1J3h0xUUnz+O6BU/qpbTodfroY1A0mq9YDbp+JCqWUkbnyThUadOuWLq0Z71sZ4nHNEdH3l+cMrs0Vl2Xlg58p5KZunU68s1qlYRywF8b5SE48O6fejYhw17mBLSqlnt4VP6cgqCgeyi43CKY6TUlyklPvIGAyqq6NxqLdXa3oqRqUmZ9keEbEDsOhwldiwGxBCnsh1mA7qLvZZY1A2MvJ4/ijtUa9qHS83FpeVJimiSEToWyCZ72Q8OqfcSkwC12gsalXh0RI09OSWhiAn2MPS56xjvY+EfHCadxVpN5e4chk+oaxRiChunuVQjcleHkc+QTN6rL7b2u32Fd67bdFM4gwZPDOXtD0TvNCROIRntVJutFYWZks6xFyV+dyDMaiBhXjR/AEoRn5Xr9VZPHNgfq9edXqtGf1ut5SWnMg0NRVymliaf0yD6NRyDRYhdrNpKjt2v5u08S0tWX6T+V8hbzCyaVbq1Xl/0U/D7g7D7OM25b3IeITaG4BUr5+rihMpcLhXdbm9ZLKkmpd/bEqIlO0DzItSTyV7yPUexmmbGVn2xvZTxXh20SsFWicd1M9ELXa+AYEMjOI5JFnygMF3OCwLeIIIVurBpdiFejqidkuFr4+pB5PdShYWXFfzMk7qilESAH0dHAYGpLvYjq96PZKehIVXwlz3w9qktuU7KGr3EDKIQSsKhia1oif2+I6Gojs93ta+6GAqeSB1RFlNvEIlS3pDWZD5fexMUh0bLE2QRKYYsil7f6beNbltqE1bh45zAkpQtiq7OVKstNVpL4+qxF+U65mP9fr/eS23Kcru5XGuMq4ekOzK93Zysv9XXuuBjjXqLihVQXs5kDsWt2rgb9kSB6Dn90nB6zSUNU7TI0vVXchhAYfUH4bGURi84OSZtKKbo1ny9wyg8iEQcn2Yac8Xrwq6lmquxJJba44/1onCo5YZ0htXz4kNB3b6/RNkXM45EByXiaTLPhlKbyAIPG3YJ+sIqWPKl/n6/P+6HIRXVNgosaqXSuFhbWl5ujtnA7MLpcruHovuYPIS90wL+UhxV+0CBQ6nu+ZmoRvqHPCqJ7ZHf6w2ECXboxfExIb9nUGhsfeJI9HyvnJmadpOaVDmV4neJxPWj8XhmdUE5OKvS/q+RwxOFwcHa3aEIdg79fvK/33rLWsDP+Y++9P7Pf0mOkvSbUJJzrvb8J2urvtUdEG4ueHZNulLnP/2r8y/81HpSX13w1wiCTL34mx+e/+Kb1v/6qXXxRz/44Jf/9YOff//Dd3568d9/d3WBAS0oRGZW4UkwdAWa/B9V2WH9aueNvq+yyKtsF1/+2cVPfkgoPHq0sfnavUcvbjy48fKjR2jV//opt+1n/3T+zX/84L0fy0ZS27i0QklqaSsMuuS6PnZLJA8elGY1EoPQ65UrpbWLd7/wwd++d/H9n1A97//iex++82erC7KYAjKzqkyLaoKs4Pyb77z/rz/84B9+df6tr59/4SfUlrTq/bW6dfHfvkdgNBpGOdX6r31BFiUCnH/xC+dv/ywrbfk9N/YP1s5/9YVfv/Xli6/+7XRA59/8y/d//qMPf/yXoORf/JeLv3wrD6InumsX3/+7iy//+MMffu0SEL/43fPv/+P7//pnH7z9w0L9iZeM4gckfUDj4gfvnr/93wwYC5oiM6tktFIyy84mC5br44yc6q9ZLaF98eeTWT746k8++PuvElMQlYhEspVGv6DWGYPBICjUKmkRicsczT5/9q2L7/4JdfH5179DzOWsrQ6JKD+R/P3+u1//8J2fn3/zux9+5Xc/+N2fSYL+77d+9/1f/usH3/6b8y/T15++//NvSFwu3v3Brz//h6DEOz+T/X3xtS998N7PKP/qwjCHTInY3YLZKSlq76/JzpZMrrllX3fDZs9pterLECxZl8Inz1ULOWENH6+d//R/nP/pe+dvf08iAlHVDNujsZw/iKkC6ayuKbzf/trFd/7Z2nl5Y95pLVq6nM60CtuB3h9CehfwBogK1jNaKLtI0tBoG5FQtkl2N9p4/s2/O//+30iWvfijf3n/3X/GL9P8ksayZjr/5l8TI0tWlBx0/uV3qC9z7b4Kw/Ov/IAwTOXPQPLWvVuW/Crx+9oHP/7zi9//6cV3/vHi628/Q6Mk3n7ZITUiRdX69NY96//54h9MqJCFlDdzTPret2RfEyuSQiEKECn+zy++9uHv/fL8W39NnHn+p/9NkvT//OLPNf++/+5XSFVJXpJke/+9LxKki++/R58++N5/SRnZ5F9J//d/+fUPfvm2Aszko9okc0hNe/6zfzn//PdkZ178z69++M53FIMbtIXXsmZqPkbhGx/88O0P3/7RxZ/9FeGCyg2GkBkuvvyH5794S1IVYvbujz586wvnv//F89//e0Ltg299kXCR+SGZf/35X3/vm0zP999968P/+dP33/vR+z//Y8bG7AiJkhpK5bulTt1CFZ7/+Kumril0T9odEywEnWIdkh0XhV6bpr9U1/z8C8Tapi05/+qviDO4Ye9cfPmr51/5m/N3fnH+pfcoBY18+x/Pf/kd3V+fl71z8fvfff/dv3v/vfc+fO/vyaKlCob96TVV7Xd/RqaY7N+qHBNDao9EchiSFgyHwNR64g1Gwi2VIILajshPOovSstRLH/zg8wT313/yt+fv/eFELtlcaabf//lXP/znv5nM8s0/uvjGj8/f+/bFW3+lzYnOsiAxpAfZAN2QVfaNrJzLtWbp/v9GKqdgkF+8JaES1RQ3Ezdp2XlOwD/9HyQLk1KAqqi/JPN/7We//sLXIUFKszwn4A++/d8/+MlP3n/va9RpMDokT9/8LoT5z37v13/yrfM/+JoEn8ErKhFynEVyAyBjuCS//hLw+/BLf2eaRmuilHjiE292BYpIrpJFJFdN43GDi8Ex3IgHPF2mOFg58ewCdMNIWOSYui36qr9IPUCfk7AXmvpASeVwTXL8++++B2KQnf3Lf7z4428QE5Pav/j+lz/4/p+T/pb0UL7LW9/78F+/dEHW9u0fnn/hr5iQ3/71D2FYpZkmZ/Pin76jLCOZz1T9/8MfX3z7V0RdVPRf/zgnLc+hHVhpS4PMPKf071s//vcriFqdJFPCTr28i++Se/ovksyKhBgIwTBdfPW71HDpyKZsD83HJoocFi4qzebFP/zow7d/BV/33a9I58VsbtrAIf1W+bmc2iaw+fff03hcylWxR8MN5qkPf/lLwuviO39y/g9/ffGDn0qbqcgiRUE2XkpE3x8o56H72MLIaZi4peqb/rCkeUOOOlhVxQdWFA6E8jPJmHwZbqZCTY9OTG7c9yKl0WrMkzR6msaVZPXj1EnVXTKT7xyHOifvNjPro7gfUN2jrrZuqXN+8QPYW8mp59/6BqzYt3/FJuzrpOYhe1/4q19/5/vnv/dNUt7nX/wTJhvMHOlTzZH9MDpCHaMAg3KeQO2GIHUi3LDf1ySF5IluJJSe0aPGifwWjQm74jAc0IjLLX34qz+kOk2TW7L03CBYyGQSquEgLEhGmlfayzx5iqzCiGXAeuIoTAEYfMStqMpOQ557VCEpqh/+fcpUqbeoZQ00yvpSxKNBYuqY83/8Ho1o9GBA6RvVaOoVUjBsjc9/+QcXP/zLD/70bdKC0CLk9f7+tyiDHOlJUl388IvSBJNFIEWSukxTpUk7Ex/+67dhMaYOXCb0hJx0UDY2N6wmH5MchYtvv3Pxtc9ffPktSKc0P9/4c6L9xQ9+Qab9/JtfMQWPy7z7dTmYU0MbuAnfO//KD89//0sXX/8LEI8rnHT+MSFw79a96mdja7HaqDYA7NCLD+exHmM1q3WnWrPA02RR3ybT9Y4xJBiSDeB5BrfEk4vzPG3boWSeHyqt3dl6YN32uyKIxczMjXB4EmFOxCp3K5ZTc2rWTS/wrRf96P/+p5mZeyI68uMY3okfW5hW2j+xDiIvSETPtvqREFbY54WtA2FbSWh5wYk1FFGMztinVgU+6Q/P6lI1M5QzOSQwcdhPaIAgKDNJSRyHXd8jeFYv7I6ORJDweN+CdoqtcnIorNnPjcJkZUcVk28Vrq4nvMGMTwxOufR369gnt4oEk9gxiXzuY9vyiTVGmKZKPw/8I1/VheJMhXiGgI5iagswtq2jsOf38VdwA4ej/YEfH9oQHgJNnESJMRKZnDZatBBGFjlQgxmC4FMLuNUZdpwHqA9B2kQRK0bK8WF4lG+JH8/0R1Hg83QbmhsS8bjGz8KFpBRk74eDQXiMpnXDoOejRXFnZuYBffL2wyeC2yI7OQgTQlWigK4YZv2rPsWHNHSy9oUiGNVL5PWM5kSonqxAgNVIC8uWqK/YzCrV//KmtXP3pQevb9zftLZ2rHv37762dXPzpurOjR1KlI+29frWg5fvvvrAorz3N7YffMq6+5K1sf0p65Wt7Zu2tfk79+5v7uxYd+/PbN25d3trk9K2tm/cfvXm1vYt60Uqt32XeHqLOJvAP7hroWoFamtzB8DubN6/8TK9bry4dXvrwafsmZe2HmwD5kt371sb1r2N+w+2brx6e+O+de/V+/fu7mxS9TcJ7PbW9kv3qZbNO5vbD6pUK6VZm6/RCwblt2+jqpmNVwn7+8DPunH33qfub916+YH18t3bNzcp8cVNwmzjxdubsipq1I3bG1t3bOvmxp2NW5tc6i5BuT+DbBI76/WXN5GE+jbo/zcebN3dRjNu3N1+cJ9ebWrl/Qdp0de3djZta+P+1g4I8tL9u3fsGZCTStxlIFRue1NCAamtXN9QFry/urOZArRubm7cJlg7KIwm6szUr5tH+6IHxrhh+bBuqcjG1hEzGcmPFRIzRMSpJGMDLxqcpJxG7KikJa7OsAPNfLMvDvyAlYViJCn+/UiJxALWlHt+RGwfRieExc5QdMGAyaEXPLZOwpGWBjK7h2HEDBkS0/sBZbpBHHxAb8nhEUnGvLUxEE9JBkRk3RPx4MR7bM0OkpU4JFQ/EZLuPSaGr5Ltnj1IVmT2x7E4sV6JvCfkgQePQ84fQSVXvd6RH3zi4Ig0uFHkRjgguSH12fXJnlLCTiKGhKr1YkSKWnB5srak9z4Ryy/z+/zFgEFFiFr3BfmsjB5ePyF6R8di38zlHY3EwNqmj7HMF+DxEz3hV0fd6jDR+dA666aI/YOAGn5lg+9FISuYbe9k9NgHBe7fIZtB+kr06O1TXrAf0rvVoxYc9QcnTrueUcC2DsjH2Q8JdH2xgRSdn4re8aLH1kZvICIJJwClyEOambEm/7u1/ap1m4SU+PHW5vbm/Y3bJJ0v3t66QRJ1Y3N7Z3NaIfz3GilV6LSGbTnL1idHgSDTVluiSgx7d6PCidZLsGKpyn0J6xCetBlbQbfKhMImi7izsNCP+9UwOlhgMlmbT0R0EgZQ00qbJ1JNQ9+yjs3MhEV59wnskSX16IylraGShtT62ViohEkNDiAOZCIoEylnKOHwWPSI96nZD1D0iWqmEhkmF/nW1Lu3BPUxMf49tk3a3EOnhxGpbGI7snRUhNyPo5hRzUwHwGnIDRN2HujMbW304tFQqQFqPvkHLIU9CQ0mIrUxaGzMmQQ1pYp21KrEDWnWm6LP21woK3/diKFMeux4+NQh0lww2VTtMoVMfZ8wBu2nYi6pMjOdKsoip34GN/Xe7eeCfAlIRl4CgBW+7e9H5JtNQIRfRFCpgTRgeExiQy+BpmHWRnuGtSmrOsLV2iBy+3JVBObYI6Y+2vdR8HWA8WJyi/r8ntF5I9BmNyus8PFj9toYBaoiodHaYxFLLd5Hfbxdok9OpEWjN8xg9GZUL6uGSZYlb7N7qJmVMT72Cca+F/MgwyxQnZE9zb4huRM8YuDa5OAha0CuHgDvCeI0chvhmgm4lKOYwUxDs1BcEkLRIUczgxKSDgShN+pKCF3OyaYpwgT1Y1nfjNkN8ClzVUFCCRFedRlB8RZkVeWb4YKSckjO9yR5+9QZPVYw3iAmxUI6QJi8epvQoe5Q+k6mVaV+0FnuEO5HsIFhRA7xEGKObU/hKOpq6elP4aIj4cErPRQz0wpykQmEbUs81V42WCqWebEsMYMCRWcxXyN4D353EFPfRdLx9GGipDIm5TyT4yWD/lKEme80n4Eu2g4UKJJvkNmNNwjT56JJKB1wXn7RPn/W2JQ6ORSzEQhoQzbGmwHWo8Qf+MmJxTMjHmnjQAjwLmBEQjIiCk0STDtHM7lqIIpZN7BPznveFMsZQ5IcNKZRvWptPsU8EA+KQmtHjpALZuDebc78KfK5jjzIR/CEnKOCMhuxe6WG2DFBQFubqdXTA1A9GNsXwHYfxhcyF19VsVMl1FEnitzBCM3P+loajq0+u4Ry+KbGnwXRY55BryBnJLMqIsb0bYY0iewYU1/3R0FX6130IFJprMQW0JfqIq+gZ1ijki6NpVergZZNlQ4FTPx9wPbfwgQSqHgomJczRIhsfvAkJMbG4BefTya7IGvnkaLMjFI9HfaxvIrqmpyFyVQm4yvhPibeJqMUEi96UFOi38cm1SQEHCo2IndJCq0agZPfSfgXLFQvFNIkMJFYIaN8kZJ2nj4xScXAIteUfRUp3/SC6aYYxY+pXqouYhWLFvsJOWEjcm7I5EQC2xlillfikf5oYFM13Pz9rPkpU9lSfWMHmKbdJe5L2AcMk3KWJ5u6PxByAOIl3AnMhY2qdVcqCigWuJPK+2LGpQZEGMGwGGsL9zJvyLBewugnVVumtuFJSWmXTSqDCwzvjt4N6DOeJTd68KhKIgmfVZEub7cKYh2PyDRJBGYYAUU+dhzDvhSe7mFI5ChwEbGFhG3g1ZtJEVOOwkCOKkC8gPg/wo4cYOYdCcpIPc9iJid5ieFmBh7VmEifFXPWcRwiFxQwFn0J9W4UxmBJ3oym2UwW0Btz4plyIpj1+uJYsFUXEC5rIIKD5JDECxLQI9kmMU1HpHqaJRWkWxjNUptpAAjGVzMozEzCI7KZ0mj2IXeAkgPDtWFXF0YvUR6pzJVmQSLYHJ4ZrCGV1iq34DFWNa9vdDEDDXtTxIGxzCsMJQ7Z7JAamgCWHp0w5GY1bzvi6fYgb60u5xvJLTMJKRxYnQMh5w5I3cAKPBGkNKgrwCx6Ri+nrRX6M0XvQpMNO0g9xkOpqYK7TK2NoEqooQJjLkFMSPIJ+9sT+6MDHoaxGBRshC+NDHtmhCB3OWmIfz+vTPpFUu2I/1RuKfii/w5+sboVGldP+lOMs9r5GE/MUpKvP0JPsLV5Kroj040SjMHExKZ2vFIiHIUSACUSHRRgGyb3WJC2gOmVBh7LsmqCSftNI4yk5aySpJ45n3tZ4wst71Wsm6FlWJYCZ+C/WkX5M5zhKn/dsF2pIKFyDWliRHu1q8tTu2xRNIB45CdsyyhRQjHFlvtLznTYJoV0aSKe7F+LfVeMlYpusOYj7ZwY4yINZdJ/5+lyOSIzixbGHlK6NZQjL8A0V4xpwr5yzbRXuVjsRLBNV7uUGsK0DqimnVavWK9CsjKSxYcehGugWO9IYA7Hj48Yuh436oFi1mPa7m5kkLKixFfgHSZ8Ga4bHEl6jkbUWP8oBTPVwyXNFJHZx9CCmD9IB0fotdmPPXWWViB0R8MR9W7KAPJ8DHd9mVTCseGGoQ/oidTxJZ2ogRTQ0P5GOkCfZzWT+GirMXLmoWx+Bk/SW1QwIwnPgnyoOCEzL3lpKwDvGuOeMCDklFo+DkeDXjYPwSoOruHnRn4k/Q3lrUjd7mew8mOXlFtm1Iwke4ygD9emZp3FU5xSkE2dgCcFNBDwVpggoeXLdjAcqdzEdKnQNec1pzk/oaVOzVBIuVM6DCWfT/qmDZut8hZLJcjJ00FyYNjs1aT4X9YZ1tEoTuCdSWuijdeVmg2EuFRbSQL0RFUP7HLY1KW7xpXqPi2iBwgmhsoV+ChagkctpqKYriEqYNmW4SGl4+6cl8SbAVJlocY9vlBKlldH5UDanPOY0SKFKRLG1ddaHLNggwygdqNkj8vBpvo2M60yeFcGwZV/rT4U/IaZnJkxxwmemiwz1OAUt29GDxeUpD7Tz877JRNVTHFNYho+GOQDnPwMpE2IpYAkAAKfo5PRKba0/2io6F1mhCfcqStcvqntkOY1Hc8CSjYjOW0a1Vbqg3hJij8f/IB66fvSAWACauohh9FqPZLM0YuRX6xa98UTPzZmVZ57jSEdtF62rCK5Xy6kw/HmatQcWiCOtUqKZ557VUPOg5E1ZGVMf6vWDriRoOm5j1gaMkzVyBVJCE089CM/XUXXRlKVkAaFcJ0hVUn+IQrIfRo8E9Tr8T4nIEw9TIbsiJfGiUe6IlKTUJvw67WGpZ48IH6AqGJViPpiRARAl+gcNPzdFxGrOFPUyUWFkJCWF1QePn2qrrT8WlQnhjgKhGGQn5uGctYTPjqJAYbI6Yy1/DLD8xyCp8Hg/QGlQ++JVLRKE1Nl2VaE3OrSjLG6JHwWMsYM/C45wbRFkZzfKOAxk+VU0/qXcZgmoZUn4YxJwmxWimmJ4Wq+Hz7C8lE6C3cYYvYJmF+6MncJEEvOZT13C9Uc52Qjr+YTYtWnhKcHVu6S6ZghhcG90R9hciWVvedfUeTtIswcJ7bqUNSh3cuhzI1Ng7xAyD3LOw09jLdUP2cyMoPRhcfqUq7j+2+q3UDEFWqRX5GZK9Ml1bhvJl3pwU5D8yzE6gKfcNJnzHflPsi99NwdJv+u+UeYQ/CCZJwd1ZKn49dmFq5fs4xtWU/kvqx5bJlanK/X550avbAZgCXAoEINCHs832KTWyH0svUC5j6OxX7sJ8LSa8tYhh8eDD8b8wozt+gI+3kNR7JqXV+YeULKS+V19exWWVROS/CJ5PRIaQWrKKTZ3BJsFS+lla652AVIFCfx7IXH6/JPZ1qOg0G47w3W5Z+pOWIx6K/jp3M6XkmncqOysJPKaSSImchQVQlx6MByOcWTviazsyWgGRxk4Cjt2kYUeSdVP+a/lHF2Vs6dVh+Lk5jep0CLKqd+v6yDGhA4NyJAZdbVolI5BakCV4Ehf+jucXCPhzDJyU0hOzaMyokdVVZUJtlQnYmaE9kBSq4HnVPB85MYoHWu1WxK7KSIZG3ejfbG4wr9v0L/txVU7JN7U1AnjWW/BO7OydF+OCDUie1eJyNE1LgHRyEWpYrtT/t8X8Th4Ak+x9M/oyb66qVfMfajL1vUe09LlRW1xipHKr3YYjqfMkKYWyVCVE7jEbW7nOIdi4SwSkL00t1+Gdxth9WhTqrYSNkN9lyYQYV/ucxM4K6d8kd/zxUyW7znJqCJKlMlRxOdWUZWkGucslEX7KwIKmZnBTrgPs9fz87muYQompYaoRSxwzUUr5xqCeDSIBI3LHITHCQU5EzdxkHblFWNRJdRSqrdAamZnsbT6Gu0IqpiLZbYcmwnYzSpSmQU3pErMowOFUaMkKyp5AHv0gqlJlW0Cey0wyVnZ4spGaWpwWZHZOBIiTAwAb6fhCjkOJNULYSs8JkkrKRxLblaFEX1ERiHvsnZ4okvEgDp80pyiCNbm1FEvFPa9jBVa21jWkmSIlbjB2sQBgcYZI2GUK+i16HBD4iN0deIqKimjCM5fykLy+W218W+xNVWy/zUm1XrMzJL2pxqElLGzxCPS6pcK18TZ2fXDL5BU4lU8wP/sShlHdQ3GO1VP0jakrsuJ3tWdKD6tu66xGJq2UDz7G5tb2WA/eBubYW0VhnPET1HqzrrSjQ3J7mVwJLOqOSJCTfSSzKUOtZNrILwCJe3ZqqBkloKMpAnIiRzLkCqmpTKiVhGs3zEuYxiALQU2lM0LOgDNUAyHVTsYC5tK8vA2FAGGbHdSbX4JPR7Vo1IxcLv7c3OltWTW6vYp2CrjhefBF2IXtk79uCWSz1h64yysKp+/ZR3qXckYBuKkJTyuKOSuYwqODe3p77XoZhNBVZFxQ/CzaDncu2W2e4cFqlBFWUp7DDuug2VSqpHMgzdGimGXGWkTwJhEkfCFNwzYdoL0KdaR2KRV6lIUR2O4sNytVrFR7YuYmyPDPjHUHJTGmJoJwmD+DhXkBVdsWCuHKnxcqGQt0+yPKU2kxKqcLxHH4rYmgrX1K32hN5JUApTZ9CQ6rGqPVXVMSdMxNeF93hHJPZBagNh7KLAG7w4whiOhCMV4KES4JzutsXuQcqcB2S66Ef1NdF7imGRHF/OMwCrSTY0Xq9KY+0eCZutvxTMzNgGC0ssHnWhqQfqQ2VM2B3+B1T5DMuWs4Xo9UkECQI/6JoqY6ntrtVXDGxSgU7Ozk6qh15MbblMbstUuGarjyKT18vagI6rJNHJ6UmVhuLsWaExp2PDjegZ7Ag6rosOmCRvBMunHFOGHdOqCD43EiM4arYiUhmuXAZyAyB1bwAmG3LphUrLTj5oktflN7zgt5LUwu2k1o3VsHrFtI3Nu7usz6Q66TNW34/iJDVrlsjpcq0xyimdU8zukGe8ovSXVAtokk7QDavAH8radmx6XdU4PCJXTrhraCU5F8z7lXVT0jOuPPKG5R6cq/1y+TJFqtzDKrwmn0tQn6/dI+8bgKHPlD3SGSPp8JYrSsR9YjsuRrbIp9Zu0V88xzAZgRsYyvIIjjs3HB1tnw4j3plyAw3v+OgipaTnicWI5QNgkJI5qmo3Z0zodwxaXEEE2SPS0E+2YNLClgNuRDlyoxzigZ1MwVfk8Y3wkzB2eiiVeWnkfKyL6mdDPyiXSpUOHJVxvlMs0KdYTUTSa6uUDej2TmCk3GB57/iUNHZJTZwq3aQ4g/+QHjgVLqRuBZIJr5TUpyZRRFxJPod2h+AaJausX5VHlJBHJFlFdsCJrd8UB1Pe3WSPiFlQUDIb2Ud/KB6E5YmGFVpVbNI41R2yl8Zo19kZ9TekXXNf7P42y5BsBdqHlqysaPb2JM4y9ynrL2ErZ2Tsyjwx5ymz0oCsnZ3pskokV/Ypw+OxTpXtpiGGRBBlgqwMG2D2SXHEYXByGufpYnsFOmWivg9Q3AsY39roVRpVkvaWFDjV/H+FvgQuNNaxhyOSZ9Kd60m5AvaojW3JbNJCQDnGUO00QFH9BMtEA7mIG2afHvoHh69jng8nAzo1Uvlabrn219WLrp1p0plUMkTSOK93lWr1Y4XKQPRIlQamkvfX0fSOcjiLg9iAjSU5BaRv2TC6ATUWb/SH7CJ3WieQnSdNIfnInuSyqgAWOnVsUv8xpE9b/0g/BO4kKbSU6YHFE5Zb6jJDJ6IdsWv4A9K0ktLwZ2fT53j9uLzr2/FepZN9X/c7cVE1bDJymUkBhubbBJr150JT2R6JrJLrfzPKKbJZRekw+1TPsFxpIn0S40CKsc4vkXrVxDDh/jTQhciEK6Gb4Wjg6wHf2PZMfOP1uOMpPeYreQ4raYK2xKl46w+pbLORDjJPEBj4pqxal4soESXvMWrRZJkNlMxoMBoZdvcskdcdOYUnVZzUbZ501UKt4nyt4mI3VJ3flZ/K4XrUSSplj9VfSqFuxeSBTDq7nC18PvRMBSkFj2mX10QGedMUykPCmVMbrwYR9mOBnCXD89uSU5t5syf7I1oxee5B5AUxRuYT+jIifTnG7B7Mb5C6J+C3qX5TlDZFM4w9RVGRW0Lj8wf+kQhHCfsnY2M8Wg5SZ8aOzSozH0fauZVpriUElpwN00t8UdIh327tivmZhEl7uYJ6MPGOaQEe2xeN1BEXw+RCRLosNpE3at2ZnEmz1IBamtP8OKlgGLhUrpNN35uYAetA+1iuImg9mzcXKNg8f0aUKk2pBZ5Olcuk5CLfC8PGZLe+p4eP5KfJr7s30ZP42YPnpsvcAEGpHNkXKqXyWjdzk02vGK45GrMOenR4THPliEb3KfeP1IHoz7STAunU+HLAMOnU+Jc7NZGW+CDv1ABIklds2rGSIl7UfbKAFvsoLZNXmpEp48mEYJgKs7Jyg1tJj508GW9I3lWT2+QCYlNG+RnLAzRqrRqT5Mbst7EiUd4lI7QHwpaMvGpBgmSQabau/rrqrx49d3iFweXfdOx+xXoES3jWqptssWskP/WF2iX8vk0Mnp7VFTluxgB2za2RQ0a/UrDhEdaex74EV9iXWPKCZihMdZb91SgV3/hqg3OllTF5LnxOgGhYFwX8OU8NOdbchHqn694se/YdLzmk4eXTcjLv2zXSRvM+uXz+nKsz23lLFRuWamzwZvxs+xPk7M+k1wdrn6xSj5Sj1drZWeS63LOqb9zdPd01cCSh/09F2qD5ZJ1yiD3iKT3VV7F5aHmzfAx3JuHBI6rg6Vjq9lXd6xNgta8UwLMJbEGejWAKZtVFqYEmKvqwFfjDK2qB64NPtdoiWOFAcJjVsp7AlzNrMlK09fHTZIzfaFzhhXmDX7EV3O8i7vHgpPqZiv20nHl0N8uG56Zal06l8mSecI958FiVs+plIg/Gz32eEqrGo31PTojbitLrmpydiEf/cqoXGqXgK7/KknecV83GpDJkm5U0tGw+WRRh3cv5F/wgFJ9kelyPdNOxle6y5/ILyIwz1B420YcnmR1VCVA7zwcoMUYzTydnQS5xuqNs7Jwf2euBYaWSDvkv8YyjgmecZHj8tmEjeVdOTvXfKXzFYuF4WFgJmJwCV/PDzEfqQa/1KGinaqrSNhYeMGeMaK5wTCcmaaEmh8+eB0+rNSeo2beQH6bMjBYhq8nayybnH2VayC5S4jYZnUlqQEuA40kDsVq/JlY4UdIgUiQItJbmWjJFHcy5pZKdKgw9BUe6JdEjpnS4GFThMj692y+X3ghKlbn6iq8EOdFSHFQ5DElUrpH/yKPzXSIKJssCBZmXC6AE06x+phsYuVEg+wmLKrxAUaTDiyfJFDpcNcdTaLRQzU3da7h6K9NwuEkqps5COhWLeMpSi5a63b0VvcKYH6MxioFC0b+sX67sEV6oZiqSlx7NuVr32+QuiEwzHRvKqNCsCBO8Nv7WbMhtvn1DIR4/q30FtDm74UHn6sOyR74G9SWTA+ptkQrY2Vm62AP+MZdzZ2cxg0meeVH2Z2eRnHGZ/IikfULtbr9P+pKok+VZz7JMLMMahXmNyp4Kbt6AVsxxm1PnjByVVA8ZHC6qfX+AXRDQ6LytQmWuTFEA0xdFYesMppvCbBPDgwl54CnOFcVTUWarMR2opOR+uny3f/IawJG/iq08D1xc4fBEdE4DP07uOa3FTkk/lexh4Z2fGu2mSqMnylN456eWU1dp9ER5Cu+x6AL0Y0pMH0u2kBGAb4sDr3vSKeVe068T6Yx+rmAxxcwz7et+RKPpYRgO0MiIcCokmDmoifkcnGDmaNWdfA5OKI3t2HncOY3ZBevU7NgbYNtG3cYuGpzi7DRsLzoIA6fTtA+CUadeq2MqGHv9XhEnndMo9jaDbnQyTHYQWr1uZwkdBy+c3LDF4MA78gad+qLdi71OfckW3R5CteMvEpaJlPSgqOU4tifou9PAX/ruNO2nklROy37abLY7zmJKfIeg9TitTQ06OToS2BzXOfV7giDb9EKtI9+HMOp6cdIifPYH4XHfjw+pWZ6I6067s8QPy06njQew2LKdHIecqV4b29hajZ3AOF99ypur+ZVIVLPf9IdUz5sDf5+q2Kc3p9MY2wga1Dk96rXoW3zo1UEQfyiOQFR6RxVtPIBVl/FAfUJV8Ten2alzqcYj5Ks78plzNMf2sdh/maGXEDC6XiLQJRU6ukRA+Rl8T3D5mcqVuBUeNmCcCu8p4RR2ge5B9wj985TGnT4HeBrcunEHEfCpn73uY5F0TtP+Vj0rejuSEGABwpK62MOuUoJG1J+WqWGTzkCQwZ00b9OWUQjxuWWw1KJK3xntP6bXJTujNLbGgGS6h7EYktbGH5ftIxpb4YKNmj1gHh5weh1cMIoTEBKHorZuduoNVamqqN7kLxuJiuMDHjVbs0XjkwPctYSNQjRiVzUSB5uHRW+KRB4qwSEWcDUInsfRqdnpPQokTArNzum+H3jRSWe5beNmBUJ50R4l/TY9LNlH1DXUpuWxQWxdoKby29j/1fMwnQVGF1HCO3lJEAgSXu9xADoWPrze8OIRJLItP4axj31dwBnv98UTFY+/0ySSM41e9AN1IYltvrXw1mnU8cco1nBUMRMUIUtNIUyPhp3FJgxc1LvnRclJp10zGkd9opkvTbuBIFoEBAMUcJpO33w69KPsC/MyNvfuD8QNXPygu4Y4jnkgY8GWHYkDxGwhEFq0FykN6GJZagktKoBfto3gni8SjjTO7cU31DE3DmkA5hvyUdOIhEAz60YWl4y4MUppwjLk2H4cj0REL2DNRZvGxZKfNMdoeBB7A5RTzz7dyDSUmcNBK3YE2ZfoXnoANoZqTUu+ojOga1Xc0VelmFDvDvlusVfvb0HnEqyXBt5BDKUrA4zFOmebWuURh70URkaXO8t2XzC9406jlnXbA0SSTMA2QoWZyzqmoenxko8NhYRRQDkNhDc2N24abWw0DSr4w0MR7YxIrOgDSUyK8WmX2eGEWhsrtSXJawspoETAo1GQsYtK3knCyDsQ0DxD6t97kf+ETCP326KNzeukNX2D6fl0qJkLZsmLjsKIrMFokPg4+aMCrpD0pkm3vThReJFVcewjHCI8AEdn2pG7RwNuGdpgcTyV+qdBeJ+TqSKwAbb9xog602FxZZbh4T8qZFlNcGiS6pRqcisgN8+nd2ecdePpVI1HENm6OPaTFpMYGt4f9p6QSR3bcjk38zDVHEhJnsEw9oBhIOxmziQyqok+rCIJbAxIZ32SvZXc7KfC1sIGbhmSuFqqMGF6k1WL3fsYFOAP+bh2YbJY5CZ9EzviSV9k3o3k/uYcVvf3cojx6/Pgpj3hl9zT6SLeeVDl4IPSPbhKr1DO1DJWpQtztW6gAoZTUzV9Gu5JZegw5zHEfYYQutSUvdZEH2/EymG7Vr9EOKkSwKqSm8FAbxyOgsc7/psCgzsovieLzCwEQATQumQNsAH4tdYmSRWO5OETeakPiD/QROdxVTunSN7iZza4oyBhoOQ84csG+633EGCEWJZj7cSQJUoYDMTAj4+IQ48EiSV0fIijKCTQY/Ignsqid/LfSHlxYL5XA0PmRe+OlFJGc9p3OZWOr0d+cH9n40U/IeVZay7ZOn404iL66AIOkpnC2Qpi3O4obgomOX1/nQgKJUnk0TTL5XwNFxsqsUTe+0IeKElYw2f57yDKDcOQipHSmQu9gGf/7r1yY6ee1fqMzzt6s/c0S4cx8I5IyrsF3iSVaBeTlh17koMx03MQhJF4NUh3ld9jzyDG2Qz57Y43QEONL2AmSuqKW9T7ZM2QN4v0syHjK+rcJPzxYXisDkAyu9ErjAG6HTN+8ssOb8DqlIoxm0twUZFXZ5h60KcExpKmUo7jOyTPNSTeFJngKW7a4cvSFkhnB+FxsK2cAUY1kCo3Im7C6cJuajXj13xP50R7SYFvEmNRJ3Vfom7H3VtIjvj8SMGNMPqJtQ0NWmz1KIcs1A+yoELwo5a3MzVWT2Hd02ZtOqTU6lXV6NE202hUmAK6gdFzriyPp6vpMH6PrMBtV+6vxrS0OlTRE0/EIByi78gCuXrLsQieVLfv3tx8tLn9Wn5lEztVyxV72z31Y9Xbk7Oukzv1zs5y5zNkyTF1ZU/cl2EKOmrXjTrvMgWqlQPBuZDdODrQtxkpaJtDnFraxmlVJk1HLwknakvttZeqU9gjv5TIgUeZjjI4xeAkO9iRHkwY4aztyEf8hb5xaq6kthmQ+6FxiLOpooltk2pj5ORxgl4fy7zxsa8WB7o4TJLjDMwiTEuNvU667T7C2iXmLdHywmkWQ6/IxuZ24RYB88xDunsUUEtIQnMncOhN5uU0yqzOsXWehclY+i7b7CPleOI5Dp0kcy7x/vXr0XWxm20rnY+yWWnllU2At40dBZOHSXSVOFASrCYrAdUV4SyDWFtrXy8n88F8vTLrtFrZ9g5uBfnaojNt1ne7mjXSmO1FzShTrovGdRy/YmQvhcLruv1BiCVZUBumqlxZoMIpxO2q0d5yYjcrkEFcUUnqtgDYxXuVtG+5kq0nEbdj2pjEWS8gdnJYGjjMCa5aeZ937m1NRZqnnVdX22dil3TU3NLa2lojwxYlN596XcyFyKVLYTu2M5coqLlvuf6zI7WwKLt9NaoUfFFcZ8HFrCQMLbJ3kbn9PLdWSpUNRD+5p5xxE+5acjVcnAcr5Xcc5XjJDtxkPmNaLSvpMSTinFGa/0F4GRW3q1kucq+keVV79nnxO4/lp0UUWgTLwMxocSoq3Jld4Q/KyUIbe8eL+O+WF1tOuzabVIjxbWL4Wd60rHuveLQLK+sRDNEUZCdlm8VM7Z1OFyDQGDnqIZnjFZsph9Jq01qVLdqQiEapNqjMbVeDffJIyxHWP8b2oXj6IDRtyiU74I1mpcywVq9coo/ok1RJGDvxWGIroC7Wq3XR6mrddip2fbFi6Caz518WT6eiUqrVnUaztbjUXvb2u6RWS2qBrFSashUfWx2iOTfZJU3V3JtLduutWbEnD7jZ0mhf2vjilgmYku2q9gIm9uFMgfaMk33KaaisPIPMlSt1PggsqrimAxOQGwm2e6UkrVTyVJ3iwWSLPthmtNhoN4nvy2ICmUpFV6uxwU4ifzVY8edc0jZy1UdWUEXYjhsKpSpHEFBfbINDfdufi1aDdfrtBMYhjSQ94TDGhAyBePXBS+1LGRP3Ym5yNuqFUdKfb5tnwXBuHecfjKPrEialn8ZqpBaN08Wqx7wRi/1GAleyr9V4Ea0nnguPm+Ij4CFhPg8e+b7QOEl10zm2J46UDmzyMb1BPJWzlUZnXs518NlZMS0p8PhHOKlq2AzjUE5FO9VXsbQvz82iGI7PpkXUQ21sIwQO5s74/HuhaRngDOgaKpmfB+SEYdu8cq3Nj4I8Xx9jrpq4dMfri81nUnBa+3LkYhCWn5nIGAF9eCWhVFFqq17wrlKk2cmadfnMKCgRaC/uGrGJ9IzkHXWjo4/sJ7rJHKgwu9hqNVqX+UoO1o4xD3sTkTJzddyendWbvgbhQbm0awyQOa7mXskWueJMkctgyG11l0JhczWljXUSKNLra/VF3YSa2pVJAwCbnGGyLjJL2y58aasPzeKHpvrgFD846kO9+KHOuxJ64QjrBx/BeDK81CwXuCDi7k/Yx6YfspYP6e9cfW9tbWnFiEfBp8Hxtd5oXWfXkjIwQrw34D7fiD3BuEllUkgIhVRMAHRtzSVPcA1bFfF6hprm6/Bc5xNjvIRR5+ti/wamhsLOlAPQ6Yxpgj07PIUUZk8wBsmA3Gue/uURbE9IYOXKevVY7OfyTRvOIR5VioG1cW8rvVPjiecP5F7/PL5ZHdOifAARY5heLkkMYIxU2U9j1fd5SmJ52CgnDypPlixPltxXZ5rPzk7HlaosyHBe9qIeAgbdIJU/irCwc9LJb2qbFtIl8J74B14SZls6dUL1cBLg2Vl95dI2hTTSr3bJ1pe1P4A5iU1cELMhA2d1Clv0C05TQZ0vPNx9+Mbw9MaYfj49/sTq2htv7M19YkqamUQ/98Z7H18YVRMR85ZBu+sFIRZyMLDbvHt7irrIztWkLp086pCwME913wvuf72xV8FeWXJcG+yYZ9Kzty7POQvTB6/Z5HBXOly33pavNtdoNQ0J1Bvi6jUS0DlSaysJeVT1Bq8zRPPO3uxsoDfVsAgExagU2e666cpmLi3BZic27IMccQTmUc3TKcOJYDehRp6d1eyAT2r6PGaL7Lhix+T/6f1L/m5M2dx6A0/0t0Zf57RPI8vkgAYZAQl2BeB8va05WZ9Gf7V7DQ5QwHFJPmJvc8/RO/V6Xa7k1PbWP0rndyY944/CB1rJ5+hvnAPmvj/NsUVDscXZWTlT2NkBvGieOIfZMdpbr3dqFXA0TjYMT7AmQK40Th77HOPDn0/Gk2P+Go5KPS/VI3EUPhEPIpJ4uEq4gTCeOntZ5cVTuc1THu/WvZAULd+KPKdQLlklNeA9Oyu9kZgvkX6h5pGNys1cyL2iyVwdxyfU6AG1wk/yhkXfQzvASWXaPCvnXhedTbXXnz3ZiQzyBISoqhXbObfUsUpziX63sUV3FBOXFc7JCP2gwM8Vyp1ysQ6N3MZ2etyksHoxzck4HV8y+mWLWU28g8rUtUl2TjupW4o4clyLvKsHEWd2uTR5GnxOdmx7wYmazZ3W6fmDtok8kSSPIJhRAmRcAXUwTqgp+kTvFjf2hgd8sK5SMcOlRHzqlv9vy+usL/HSMSem1W52CCTd5Zo6YhNqM5hUk9Iv803v3OdwLvQz67QW58VZJB9bcwIqUcwGq7qus/o8XqPCvJdvSmCcb81EQ7RF1pXJmnj9YHNnqvyRvEwuwsmZzMmVuKnpVNV4bN8l25hzYdSRm5ftN7Px7a1M9eaJOaGGk6mmNoFqTeexsOplzu9qQi40W+iuZut6YMfuy5RuUNCvZDMlgrpLrAYrAqMoaTtjrSkWa9eFvVjjSF/8hXVF6vK4BlBsjM5mI7SG1Ft/qf7KHAp36KtxIuGzGS2yWams/cQb6abu1CsgzWdD49nQdDaA7hUbo7lHZCaaOHdXmBmT1Gr4lZX5OuzKSi7VFqQlKzQKHMspnMSc1Vnx2eH356PKC81rmN4hTYsN+xyWPy4nuz62TNMYIQ2d8Kbsg3S3foGMcmu+HWvavYk5BYNUrxkMS2SrRoI3W5UX5hcO7NJcqZKlPELKQo7QnzNOrLq35EkclXv3jeiNYA9Fsq5FQI4swxx/nTer2F3gtEe5NFdBMY/KPioGSYG6Wng4j/9e3Ly1tW3RONYq39nc2dm4tWnzHaTWG725Nxbo52wi+Wxn69b25k1LfdAZztSNiK9sfsp68fbdG6+c3bu/9drGg00jBSU3Hrx6f7PClX984Ui6iElx0YvXla2NnRtbWxZvTeKbo1PiLEzHdUF62Di/Wll/UOWC1YktTZOFry7H+54W8o2eWkLtjFq4Ko/eNLVQpNbU3NnGqoUJYk4vkO2+WkiJfSmycmuWdJYydvmUyaeZSiAJyXYh4EwguRF6TwJ7BbltCKxpEL3I2KugCumdC1wotzVBFRKTGYX6hGR6MLn70yZ3T5l3abRq9UWnccmhwsh9fT23NKdVd6VTM5ZUGo4eoqjDEcI4E4FDhnntF7HaSx6ywrMT95M4j52srTlNGMK9h5/EuewEk0H63eH3tn5t7O3KBRvDpDevR8UpN9JbVOghg+f8mHjZ29P6q+gbJzay21wxjh6ax79v4dzD3fXyyy4R5y7PifOxcjULT6N8LxaLTeqDN11hhHjSWe00g7lAak7PpudKTNIlxskRslkdWf9+Enplc9lMLwZg/CIR2K5OrmGUvSTc55OBSuN/0t2VH4g4FftZj0Ub5mKRmO2XGgasrtYXC3nasqfdBPNa5Xaj3V6stWeT9Xa7Vm81eHzDvSP23HJ9caleX1QrcvXFM7U8d1bmrqsA+vgSDJhhCIaClet0lXYp9sxcXLY+pWz9GWUbqqwzpawjy0pav35ZREG5lCh9Mae4fO695gsE/MJgeytI6otkmAk4Vg3wl7w8ZOQvegBL9Y/LxmLF70DYC+GczAmChYfl3YdvxJ29M/ln92Fn77p8rHSs6tzHlX7k4drZ2Xa1MBFc1qOQo/TakXTfmjJO8lIzVlQAUrGpTqUbz5QWO1M7k7ZunmFz0hkWnKjNHwkDbReL1WXK8OOZ4hPGOutALz/gIKNr+BjywH0usBdvcNWnjWs4x2yebhXiWeMnM5aNcjJ2H87vzWmLTx7xwsNd640++TzJG6Nazau9MXJqtdo8//Hw6/Tx26LfBn3Yu/7xBTnEUU3y9EnD0O7aI9ezD5Egv/Xdz5ZzYSYG2cHfExkLxAwHIHleDuVO0iOnZSM2DAbyeffkjh/L/Xyy93GHi3iaqGUk3i4yOedgeoumt4dJJA4e0D07i69hTGP6Emdn5UDPGq6XD91DPV0QsTXsYu7md8qjChGBBiEhVuw6h+rAfVbfw3lrgeuqrIgBLl/uZ1AR/0o3C8czcKm5tT/AVeZ8bd2R3Itp7YvkWODSAIPf9d0cR+rmRLTG14B51oJxC4Hl1OZVaBR9yqdDDm0A6PRtBbnj2XD4OuSKq1hkY0Z9pKMJyJYYzSjHLvxcMzyHGSYhyoJeH7h3yoNpUUYOniN02knuDOHzsUV65HauxDGSeaQTZSeLXUydFxPJ1Z/GnfLgPjVfD9YRHw7+vnAjGso/D/u9ESnWy2LJqsmvgJuFo6fTlwif0ULf/XgZx4pT3YF5xBVNW3nE3s/HljvIwqrk+sDWb5ecvz/IBVoxPkcqSU3BpHM2iEVSBY+BVeRTFmlLfqhwAMhM1SHUn60C03GkK9tzX5J9QnpnRc5AmOxMkEOiHGhCopnwjlIbQ0sGr4g0QqyuV7C5iJXWxN7BSwYtSqpLhUFbfihTmovmaNA5F8zJfKwkVMlP0WgabVSvcPdIbczOasBuyf40SWuaQULY3L75nPXIbl2Z3goeQj1/E/7jkb8SbTWOuwTf/EBwAtXu+mf46KP18dPu+I3gjeAznZL5PTT18sLBEQ3qLch6ivobwZQKeRz3GybLJNypfagGrFf33n9Mj12JWDY2vgS14gj7N4zjpeCnIpuNyy/Dtji+/02jeyn8y0RAzg5cIQX/OUw5LuxYLB9qQx4J90X/AFv1aLAQpC91Y2zgi0u24228eOPm5kv/xu14qqJS7WmNtIlhMmKR350sXkhSV3s1EuvRXNIxpi48UZz4nxfpdMtscBbN/l9BljsUxtZZhAiKig5I2BsNQiOO3JsiCqVbGvFASi8hpVTjPZqr0eSe81Dv9A7EgbxPQahzRiUdHjkhR16s+C+4kVp+MMgPtypYi8SKMRKcDQSlrREaK7HLLY+v+y/wmqzv+njUPW0E1uyaww2xRk1eF51542qLkUnx04NurxPZTxH6Jb+CJrvZ4JYMW6o9e46NPJ7LtZP/irBLlTSKpCCCkcMNusmWhvDczLZ6C6G6diFaiVx/XlyPqJYEgVup5pjesSCA95Cgey+EVJde6Tx92umuz/sd3z7pjNbn405so1XeeMwt4c68xp1ZXCLDycnsOinx1DdDdhNnBnNUo8GshznZyPa3cyA2+Vq9s/E7j3Y2Xtp8tLX9YPPW5v1CNDd5QRWucZLnL7w+7kiOE1wXNBoiuHirYWFDlLFiYdx6IcxresokZor4SYWYpcIcvl7r1I3LLnIooyPWVRFyNTuRXqmoE5VV35Qly1Wwp2cFKwlTgjqePAOqnXJOWzN/nZlf1uBTDZGqIMgqMCT3gBvqlvYF4g6p8Gkim1vDxmK9YPKC47oYgwekrcjDqhihiNTUpEO8U5hbi87OfDBstB4R69Tk2FhH4QlX/ZVKvBvOecbm5kA56c710KZ/c3J7sx2m+ANZuREKJ12ZucpYGpHoDEW2zKZ3QGVat5fXulP2+MhtSuvyT2cojN1TzH/rHM6PhpfhEQdeiS898WGE3ymWwaiiEH3QkicRrYiz6RvWDvhKsQSXzultWFUz5uqGyHajrRYFbzAgFWncFC8Pz3asI++pterSADowh4CZgid6knUiUp1g+DPX5nDqczq0/vFUc3Y0YTBUpkYNeuxYrK6qBDHP2my3bi/aLbtpN2zHrqd/L3s28zpyisVzqfW+7a+uHrMuJK1BmHuI/rjSC0+9OY0CcdgeMpTDOX58QV9AYpPUehVE+il7LpdVwKisn4dYGR8f+pT92j4SOIheGlnOiBou8svM5WvJ2dk0fS9wgENZo6KODlYCN3ohwL7GcaoSiGzHfArNJVpipHjt2rT9C5n91IsKogoROSmToV1jJ0AqBDnFXoBjpwCc7OxOiMh+XLuQtcuC+XKZELAiXEkQNCrbLFC3o4Vm+6yWjuxJyRDEFb39XcZKI62LkP8rFZ9kXS+MZrrXr+g9LjXeuqLDs7uEIXFCijnOv8S2SA3SsZATiYGci03c+kpCiidR1wtF6PnoOnYyc3jDY5HtrdP+iQzJNFbnRvw0gw5ed602ZspWtAP4WLi7S3a9btcbdp0elm2HeHfZbtTtxpLdJL5u2M0lu9WwW8v2IrH3kr1Ut5ca9tKy3W7Y7WV7mUrVqHyNANTwvEzg6Nmh5wbg4i+lNelfi95b9L5I3wlSfQmVUnqb0pfxj94Bb5nQIJwc4EJwHAdo0TPBcQgnp4V/lE5wnEVKI5ScJXonOE4b+DfsBuHSIBgNwqVBLWugRYRLo4l/1EBqUoPa1CA8GoRHg/BoUNkGNalBODSpTU1qS5NI0nRAB/wjYhAOTRCFYDQJhyYRpUl4NAlOk2A02/SX2tKkNrSIJi2C0aLyLWpLi3BvgZpUrkVlWoR7i3BvEe4tKtdaBpmJzlT3IuG/SLgv1vGX0qj+xSb+URrBWCT8F9En3Cn0TDAWCf9Fqnuphn/L1FP0j+i3RHgvEd5LVHaJaLdE9S9RuSWqfwl9SXUvUZvbVKZNNGs7+Ee9S2XbDjqa/lF9bSrXpjrbhHub6msTvdvgAiq/TPguU9llqnOZyiwTrZcJ32XCdZnKLhN9lqmty1RumcosE57LzDtgmBo4plbHk8O8xD9IA+vUwDs1ME9tkX/wYRFpbWY4pIF1aoDHjCi5EAxNwxX84BUA6i28AkB9Ca9t/kE+AHDAyA5zL8qC/+pgPgKCD2BlB7g4Lfws4RXsC56jHzwBFwdoNACqAVzAiSQJ9LWBtjVYMNAOsF4dvFdvAI3GMqQEiDdRbxP5mqgcbFdvsgw1kYZ2NNGOJtBooh3NNv8gDY1ptlng8LrMYge5A9AW2tFq4onlEVBagNICLuBF+sErQLXQDvBiHcxIP/QBLFkHP9YX0ZhFh6UZPyzXLNiL/IQswGCRoQANsGR9CcWWgAu4sr7UxCuatQRcloDLEgi7BAzAmPQDDQE0wJt1MGa9jXa0UawNSrZRZRvYt0FO8Cb9oBjKLqMs+JN0DBRMgzUNnkCDZZBzeYk1D17brH/wKjURqZcadSOxRh0/pGVqDv/gAxRSrYWvi/yDVyihGrQQuJN+kCYVWh0/9AHs6EA5OtCOTh0qjTqYfgCKyEs/hIvjoF6nBgWIYvQLlYhX1OugBKtCZxFpqNxZQhowcNqsN/FK7XAaNahQYNBgRQoADdQLfeg0AKUBjdqAKm1Al4InHWhEByqRamT9ywq4jh/KAj4lLPAEUOBOBzzpQBk6TeDSBCjoQQdK0AH/0Q9lARM6YEIEeMMP8qHRrWW8ojYwnAP954DXSNkjDXUssu5HRYtsAYAz9J8DBUg//ISvDAU4L4GIS0B8CZSEYnSW0AtLQAhMSD94RQcsAXswoQPWIwnHVxARTEg/DRiaZVgaPKH5bTSmjXZARTrgSQf850AzkmKgn2UUW0aLltGiZfDQMggB5Ug/eEVjltGNUJQOWK9RoyobYL0GtGOj5sCywYzVmkiDIYNOpB+kwYaB9RrgugaUIHU5fhw2hLCIizCHi/yED218aOOVWtkAw9EPfYD+a4DhGtB/DbAZ/eBrCx9gOGF1Gw6QhK5rsMFlawtd12gA0wbKSsvbxCtsLxtd6L8GeK3BtpeNbgMYNAGlCSjQeg1Y2QbMbAN2tgFD2wBz0Q8+cAlgAA1HP/Sh5fAPG3hY+AaeQCsY3gbYrAGF14Cua7Ta/MOeAP1AzTWg4RrgusYimgC724CGa8DyNhaly4A0IA6ua8DkNqDmGjC8Dai5BjisAdvbgJprwPo2YHIbS+xvAPsl9NbSMrselAa+asDyNqDhGmCuBjRcA3zVgPltwO42oNwasLyNNrsqwBmGtwG+asD8NpYBAEa4AV3XWAbisMMNGOHGMhVr1ti9oSrph50dPMHVgf1tQsM1wVxNWF36wesSssDDgcFtwuA2odea0GtNuHtN6DXquwZ+8NTCE8qSKaEfQrwJC9uEb9cEh9EPvCsUg4VtwrlrQq81wWtNsFnTgYMFXmtCuTVha5uwtU3otSasaRN+XRMqrQnPrglF1mzAJwNzNcFXTXbp2J9jZw6aqwml1YTSasKkNtmbY1cO1rQJa9qEDW22QKEWKAQOox94fgAAlmq22BEEkrChTXBTEzqsCfPZXASJob6a4CH6ocxgJPrBE+pdZC9SupD8gw8AsISysJdN2Msm9FUT3NSED9eEqWzCSjZhJZtQVU1wE/3ACwWd28C5DZxhL5tQS01YySZ4qAn2aUItNaGWmuCcJvilCdvYhP/WBOc0YSCbUFBNsE8TCqoJe9lcZlcXVZKq2kt3/Ovhc7aHaFNNdaTHthDYf8r0h70l3Cc0CHrC4R2wBiRic1LkRaGOGCHTlsj2qWZnOwthbo3xHgHtIr4gB7Yx5jwe06hRTlRXR8Oex/frXbL7K6r2/AOslvMtd8aVJoU560K0dBkiRTYnWwZ//hApt/p8gN3l2Rk1vXgtujzICRZNjQ0q6UmBqTdtySvfysK4NKliqxNcuCDCvCWlnF6fVFG0LFcmtztPkjEx6Iax6SZ1X3oYo0BjWcWm0EX4TsE0DH1aP69RS7xeES4xRumo18ImgB39aN+Q6YhHpD/ws60iqlbsm2kOcqaMPPxmv5p9bS2aXxGROI3FWrHvpfkQjzXLx1GJ0zitFftpmg+xWrN8eMtiuFbs35b5ZFQl8rp1ViPBvpPVOZ/HjqPJUo77Ro58fRxj1jyq/kCx78RCug70pGPcvCIn8Y2PHPRW334z8VXFwlXff3taaYS+1bc2T/uOyLnq+71p3xEuV31/OhW+k5a/ORX+IwODO9NzGHXc5xzPDO6DsqmglUxV8RKrsGdSur44SebLKevUriBrw7mCps32FQRdbF5BTad9JSmn1PooD3oqEfUxJSagp2OGcRhFKey3BR+o1OTcLq4W6l2LmBBbS+br9cL6nlyKnwxdE7jPc5S7kg/OH61m06GBiyn7+Yl9zLlTHDh/iP3M2CC4G83N7fFbdpHBuJzMR/ONKSeUsjPY/m59z3VsebYyQFAVdczSprI4TZkS564wZ3IdOzCCD2BdrbDJM5h1dfxNbBIPjPOGWC8xjg9Gc3UslcgziLW9WYcf6nuz/prbnr0WyJt000Xn4pmtsmfHah3OS2/8yYfSzIIPWhwswFxKeDmdu5bnzPhagzQyAwtY5XKmkhmNDVcFQt8W1CO5QCzyJJiZnp0G49TsTvE4vVNhLjE5cTWeK3Iigk0HPdyHw9FJepbaJaIQzAVt0ls2i+7IfEy8gqsABnIfdjiRI+WaEFxTt0NmFQ9cIx99m6DoFyLqfLptzQ7Ht9Gp7m6zTeM88hftumMv2m3yvO16o2kvyT8OZmGw3tGi/9Xspl1f3LOppKNKwgW1l+W6CCakeG3EWVSZnRpnbkzN3FhUCym5vG2ZF/5zGzUvUoHlxRQlno1uIHtasOFwwWVZcLH1zIKOKthsc8F6TZbEsOAZJRuq5GJTllT0az67zqZuparTee5mtvPNrDefG9t6LUNXcdmbU3z1W9N89c+ay2uFG5Bey+37sz07tLvsbbJ0rqXHxwvRZtjjs2L/TaF3YIinXUGy8VicWEfYmjGK+bPckZHMzl4zPNWkgm3AReQrWTBIdbVS0Q3OI6r1edf9tCib6fbIPQ28I9Ep3d/Z2NnZmOcoqfNP6o9aJXURAH8W47F9qLzpN2mMcgSf4BVxUi599vhxCbut7Wt1e7eE/UGlvcuOeqTlka08tUqb18YeyN20D6rqwgBbXp1lIJ7t7JzcFU9etN7PPNHDWjU/m1K39NAKkUozjA4lOqS/0uuP7W5V8OZbvZOzQORLqNGVZDhFFPqRLY8OdCQ9eY9zafi4G9dLY14sLGC5ckkzKqeJ6xu7Uny8sW0J7BPBxxazc4Q+FpjtA1EOsZIbEelt3oogM/KaGlXYnbhW7HM5QZDL379Zrq2kl3R+Uq5KprfcTmG+2H5uFmYefYJwwycGlxJMmTaVJT2mzJU8+R/AjdMowJwSX8EpZCtTrn1NtmiSb8OMb0PFt0a/hJoUnp1edZmttxr4rVyBOi/cSu5S7EhuGv3F9X7YE5O/BltvKZymIwv6UdNE8mxCtUUZz+JEiucys/vqPYsKVQwlViY5UiwuubjI5I8Kmwmsic5bv+yU/iflbXzk73KPBZf3WHqjxi11h6cXJHGVmPARc+Cjexs3b25t3xpfokGolNztqsKb42B0qi0q0yJr6u4Q+MvjDKUVbN1hYq0Yd1IPL57dPQpL2TtiqkaZdk3hp8SkFp4mLaRjQlOHTNfhuh9CqGEz3e7K/gh/A/1hYDGlT+SmXuXul7vcKVKUnjUeKGj6ZymWZxozPnnEm11TSdQdrSWSTQROt+NvDBHysS9nCiNw4DweZOIOjGop2/qIXYR2PP9ZAYeCX3x+OXRzW0Oo9j72i4xEGYaeGWRFoIC43rdTozVwmX1G0Hon8rmL7aAHvEvoevlkfoDjUTxsHboH1/25gWa9IbIMrzN0GikSJw5NDoTjMEEk48hwwbDpIYokVKgI1ZUE5Oq5tV07VK3lFw8vGqFD6KpDkIX+jir26ePkhC1VyQ46n0O/CPpD2PboD/XKkP5QHZ+jP1RlD69Uqod3gvI5n/4SJXA06lrNmIH5ZG7L5KWVTJR7PV8u6LxWFtUA+Q+ExAoJPeCFh88BMzwMqUUyxU9nMX7H9J1l0seFe1pyvPZis90VjV6tUavXlkodHedc34Vml5z9dr3WrNUcp/AVkTyzr43CVyy/pl9rXvY1jaCOz7XFGjLUe15zqdav1bNsudvPzKzLS60WPbXMzMW7zpDfaVKbGjWn1qbcubYVrj2bknl/Wma+AW1K5t60zHwZ2niFo9xYIjk1rnZWE+G5mD8C8uzH1dDvuQK/K5ljogK4cwDNiZiaDGpRRpyaEjeqtqcuJqnvmSdGnbz2kGe5cXCQA00g8ubNzfvpTAGhU4IyMGZkHGzT1PhKJyp9L5XG8p6VfGBnt25s2MVNlvmPc+kEjkGItD4aRFIG/KiPOjbc1IkXRngsfSnDSXh2CK4CdH1TKqXsUYMRM9iEVwgnXNZ5K2NYRw/BwtO9ix8XErgCsjc9cLw8Kywj5Id8e4zl93DvR98XUdWMM2iceUvSA8S2GfFFGLeFBqv1ZWe9zAEdydrUK51glcRlnXxBDuo4T59XV9uVOTDKHO7NSFyn0lGnuRHboRBS3eyZFt+g2iIFSlTrRHbIYQI65kW/fOwvPRPAyBRJzzdEr9WX67OzYrVNsjYZJmzZmcMm2WVnba1NehBPHHyh0nmevuWcdj4IqbCblT3DyvAyInMtbs8Wa41avodwr5jvDSwlMMPwWERpvFp93rbOZ2wbtUvDKuw6TnNOmPX6SeGIdqHdZ7nccWJahqmMzQDtCPvyzZKeUQ+uw+BQXFXjWjs7TczfkZelX35VXi7PMy65y/JO3Ga3Zy6zFv3RMMnNxdr+SnZ2PU7vuE4vhkXwAghafHamtzavOmdn18p1pz0bQzsWAurij9UbYYs/tofjHHXV4msr9HTpAk8ODaNw39sfnGSHNwgHjlSchJZnSTWkws2q0ANVY2JVI6qvpNV3zJNjdejO18kVQ9w6t2YvNmc9Er8+osD21w/dxcas1ykfumU8VBBGduTiKXXP+LAVAzshpwzXC6iZq4EM3slCW+II9rmID+FK4OKiayok9Xnu64PIC/gcsZxEkHlZkrDxngtxW/A29t2ofJp4B51Dfd3jwVgNtA+wmNILgUm/eEdvjhqU4QTHdxPoikrXTVJ7SKNUyP1sskpSRF/KSaq8JuFAlRklHafBBVstuRTt1ldXy436bAJn9lrNvjZQ7MBtpsGHeW+JiluHMUnW62oJDrzCikHyWIwFJK62q9ewTaxWV53m2bTk+uLU5PaUVOr7tZqsQy3ujdTiXq3TnUZR48RgfWqO6fWY5ZzOf2xzVF16oa6L+zCwfN9dq+XDTuP8P1kldeH8ZAiAqHhttTBCAESq7/m6DX2lcN4Mp9EKRcC30MiuL+k97LGrSq/7nVyIve68XGUK1jVq0geJK50DFSOugpDO6UXYxMzdyml6z3TZgEaw5vz0mmUdUWGsTlucVFaC9XKOALZ+U+fvK53ywbRIeAcVW29rmJBSY1Br3u6tIesD/Pa1miKZGPf9AJYg6w+fBh3s9XYxF4FFp1hSNucDy4u0Y1weKJ9tzlPtekO+rTMhnEjrdMXs7CUf2N2yu4ny0TCR6JqL4lyspJEZZch0k/8cTNiZkzE187gc/mfjUrjNLI9NvzA4gWchXVXvAN4i35voHd8IsYCYuEnRry5kGBdN9iCZugPBvNZI3rmcWfIpS0KZlVAnvwTPMm/KsrhGQS9x2NksclVys45TimvW5M1+kgJ80wkolJnCSRUAa6+qZE8Nl4gibKlkf0Xg7TDZyfOdLcZaQngGT2Mvb5LNZsgT45w5Jn6uyKcJpt3K041ipODXykH1KeLTCIHZgajaS2OrqLsxJxHlywWYCBLfRCtSpYX/DVds3RmM+XKbnij3eF+end33DJ0sz6pXibL3PD/iYGQ7hDFimaQt82UjgvH4kmuwspO7jJ2akdRXg5UnChAS2e3QiXH/KTVQABfq5LKBQCQRIH5+5u6bzd7NnY1s9wjmCgsycJJMLMu8hEmcVfrdkFsXc9Bfzm1H4Ym9Y9L/8CRlbXAmP5JIJZMiFblHfCmSuYaTTCzhRLYhZJPriKf3dzpTlxITtZKYFvao4Waon0vZUZjsKArsmPxb2TGaGhXWt4NcUyTW1Z4ghXpILBljTnx85U1sKFZ+XiasSKrEWJha+Q0w1oFkLOAQjf9/xV2BewzcruStoMhbE+t/uqReBDS4CWEI/r/iJiPApskuGs0Yq7OVq9nmI7CMgkoNxuLeb4Brhuko+iP1cjDZy77UIbymFsseT7IeDyZ63L9EmyCmwiVF4kuZxO7CxLQxgz9VBQWTKqhbKbBWMMlaIY3Cux+BtdJDsXneCv6tmipvLINLjGV01QpqcgX7pYbzI3Ag5UhvVn1WzaKSWsxsdTqLM/C83uDEvs5L7sFsLf2bJCILFPAREcrteX0GbrldrpehKed8MxSzvafHuM0xvWBVBi+bwCu/sHT3lXsluxs96WTs/DS/vvQRiGQfSQRkkMirUND6QSmAdN6z2nN56Sz4KNWuPPEiaz9xF65/7NGje6/e33z06PqCuku9HwnxpiifPno0jMIkfPSogykuW48JOoMEl9jc804GodfjK497MqV4E3pnI+Gr7jsnic2zdVRaXew9TGypEzoHybiyMrNw/ZrFJyrmu/7wEDEU5607Ww+s235XBNT95W7FcmpOw7pH3Wvd8QcDEVnlIb0c0XOEmdSKdX0h5bjHyWVX8GZydHZmhGCt+rEKuTo7WzIuQePxizF2Y3WUcfYmOoNGkeo2Cq62sOCQwjLvDTP2tyJa+7XEmJBNJySeBQfTJmpnaWkumSvZ1kGYqBS3NJcCytB9wrzjXqupZSOqL4nCE9Gb4rxommGLrbWPSfc0d7pVT1T7uM/6cBqAj+nzIQzAG/AEigSEeW1AyRDbUtPtm3wWJg0LUg1HyXCE2zZXrrgXVVa0FcBaKuLElixpyeDKBqU8UMgj8PkQVS9esTowPbq1yIVozs4NTQN0dZzsXKDtDOhC0wy7+EqiZi6uCOmLbd5y63DNKHmjiFEWX/g5Gib74iZUhfUJrStI1PgQ0GJbRSI2790otHnXaS81W82aU9urqPp4zdQ8BPaqXhOavIS7ItzC6Sad51qWZ8olnqa0Te/WcuHiyUp6qaQKAc5T9M8v1lL8SBI1VivCvZ0Y+1QMvXEvv7ykO4JDjMpHCFfWKatmdPA5Mzo47mEz8pmF5syezOp+mqRhexQaV9SVbzUWrAbiqRWS8h54Q4iVuhkRk7hS4vzcrH1ezH87ufLixdTLM09kXHat4hnfqvfQuFSRgxJHimPvZIbduL8zgrIOGIFN3LJqX7tZaOI2ptP8JCFTJIKe7wWWvl1Nt+xE5FqXhUSW7iqNf7XwZGdO1Fp88UYHzmwtWP4TK5KXs/EugCpZZxjWbXxe38QKY2eTj83lwI/1Jle+3ee2OpowO5tiE+D8xiyVxEO2fTDRZKBBhOH8ZLf8MX2caxMRnqVt1h1d6OUVxnM8VlG20ru7ToXanad7PiwAVVvqVK6KlRyT0bfIWTy0YjK2PDs4Z3HDM1nm6MlsLWyvHFdV6XTOn0ZKVbNevvw1h4Us64P1lVXx83j5aqODbDSi1yoT0rHiI48dkOSQ2CMlPZncbF8okFJV5pAy0RjrCD6W8ry8mAdTMhrQOFOP99X4TxvuNAL3ZQcuRaVwgkZMb5vqSYVg5ljwzRKsz+R1FProDJZ2yFt5KZm4VTYP0U4X7CkRUWOnBrp7kGT7tqHX08N1mfbHEZYX/QM0bbFZya4LM1LlJsdsx7cO/eUYYQubzjIOOjvLLfC82pgQra35szgnkybQ2woDl/arnMzVbATgsvOJTRq+BoZWeynnbBrK84Wm6xo3iNw282W9pS+VUOK8nbj1RfvuhMEtdDHC0r2cuORu3CXGejPB5Q+IFUjuJNZeecGQ39vqvb4o3+XlGrxGiFd594baRHXrsnWK/UHYfUxs7m4naruOdszSlLjm1tRTPX1y0qeGftIeI5aeIYQuG3++RVz7feyxqJCCEQbGivQ1+xoHpjTTmpwW59LanObl0uoOElf05tjd4t0OdUfeWRHKRcTTuNZ5E6G/7biOB+wQdfCAuxIbePD4KDTyBcjj43uMb97YPaU/5UM3Jio36mflvot9BGt1ZCmPXF8mH8qkeqfcdQOZNJJJtU4XDw8dp4V+nJ0v12f7VB2P2ngDg91PdyOUT9zk7Kxec5qVNdwFvLje7pys4X292XG4yAnbnt06n0hqG5s/BgUpPuADA5YW5mM/6NFHbG82lINjW00rjKw2L9FQj77uDlZ0DHki48LAHrr8QZaHJXOd69cHdm+S7AdM9LxPO5Th0ZQTYJPxpz6v2eZNbh49e6uDFU/FUbtWTohig3lvvj5br1QIm8QPRnoqEgQFoUfogEP0UX/shruD62LOI+fhodu1g4fuyPYfuvT1odsf9zIuiFAyQEkfJeOx2paXuL3xI3ks/kVIR6bLxENXSYSd6Me6HelHB5UpoVAIvk6wE+KejGDgIuTRMSvtLv0b0b/DdPtZ3y3XV8lqzUt/aaDIo+50IN9sV2G0V8nTvGnePpa4J1AS1wWrgSxje8EnwALXCQvEu0vHZJTbp9x9O2X9ExDnAMQZjt2YyOrNRXsr4UM3sLsP3RN79NA9sA8fukN7MOfWx2OtLsJUXXRTdTFK1cXhOI05cErjViRXDIWRhenfkfuw3Gn3FW3z2Qv9+sJ2Mv1GIlSZ68tkt0nMUduz5UNdPzj6oWGc8pqdJR1cvBY1ur6NHdeToF/GXQCkusklw6/Dv7iWlEZ4L+siYzXW1rsbT5OOUAyR9XFiycGPUr1K7yqlyxp3bAyNTTLK4TY/FnRyLROZBH0boW8D9K0v6ycxZIKn8TqpNS5lxalSyowjopQdhz99W4z1HEBup5NhxbaziSxGJIevxC2lBIFTy+mfzRb3p1msSSaJcmNIkUVuTZmoPit26629iZHHlFH2abb7M9lbwY8bQF2fRcSEpKmhy5fSMR+R56FLinx2ntz3cfm2REtuP+ATIq9gHGLwujaIurMm+Nzg5vwFiybXT71EcZIZ30zKKT/b6Ytjvvy/3L0JW9vI0ij8V4BnDleK24wXIMRG8BGynmwkJJnFx5kRtow1GMkjyQkE+79/VdW7FmOSzHnfe0/mYKnVe1dXV1XX0jRfUJtPWdCVwn1UBfdfEbx7oh0CfPnUVE9YfW4f/M8CsIYUQ5z9MTP9CYgAP2jzqAhl6S7lAxHKylMKLp5TQsc1jMsuTVgl+hnjgUkKLFGPLBPGbroPdEmUCUry78yDrjqCxcN2n3LGA9Yw9+Ev9YEX/YOI0N9uI0L/yAwhzu+2AvI+0C97baBdAgxnb9hqZKYHg4bhVvUA9dfhmAyI4CEzrd/NlZKs/S/lwqgqHNPa2XXN/QyrgE5Y8WoBtjOey7/jFiTpmZd0K/xEUC0Iod6DB6o27H+Cuo7dRFIsiBYgoQ4nYDT3IiCz4cTAqM59jB626USfAFls458d/LOLf+5/evBASYle0DbPFi7Ay6+Fkf6ScZ9MYu1+0VFByYztJ+IDAk3csyARKUBHbrfu7zUfNBp7jTlm2ZSR1+acT6DAayZToPXfE8U3wzwYVg42+fhLEkfna+lZfJV3yZAUQgbifIqhINHkHWCcrwjD7zGEcfzyU0ZOM9QzemKQz36hQqJ9TX8JuQ8D9UHGTOMfcqhegIUimYDm6s4odaZx/xjWcvdeVpt1/d4YgAYg51PUm/VZjK8hvqb4OsBXhCtaEEiR3uxxjjoBw58W0Kbvkcx8j2TmeyQz3wOZCWnNjg/v7U4sL6uSJA8OsDC/cFdXtK3anO+jiHy0xHNKbtGslhX+1SjcbPLS/KXNWUZ6eeCqqprbWFeY3GkHNks3YFPsP3v7KVmpJSBOyaLHvB3ILL8wwNzssha5SzAi3ea4Gz9INW+DUiXO2KTjeDYZorAC6lhrEW/TbilprisPFFqrZOElAK/IyBDbP59HIvaW99KkOEJxXGvvIQCyMNMDPPUD/q8MWLNaaw+NlMmPh3mKp3CKx1b0YD6bcS+oN4EM+VfqeY3DzPMdYCczvpLIRe65n8KkF/ycQq5OerC7uUlZtymenc+tAjGUIdaT9j9lC+IxuxoZcUlhbBg4JObxRytDjsy453zcvkrkJSYtpEm7AShPEcoRqjsxQvlg4UVJCanibav9hx66Q2BZQpT59oJaSOG660F9Gx67L/CANSrYxgrqOQYnwWijkQdTD1wW/wdnCg46pYiNUf+T34sOVJzRmF5kENIBvbW2+4tiiAROcWqdM0X0JYheOT41Ks56oYFoU4Vo+0Zkj8S0JFf1UShMERkz6QMq0T2ch/yRPvZ5tEwVBiQpmNSLJbHxCywPN45AFAgHcG9Qq/XxZBRPkXoK5ZPy9qBjw9ZbaiWQV0/3Z91Ur0MqCn6CLOg8RHYLuFr7A59NigRmf6BkJHBGuQ+h4Ly7AI4AijNY7DGcHCOFbRsdUQCmN9UtA3lopquGgWI001W7QESa6bJZgzQcrzrh0f/EhIfcY0BxwulT2YTTp7IJj7j18qoTLlouTLhouDDhot3ChPNmjQkfJVruQlckQJIyutrRrq4k1rzCi4/Ie4eOAiLXuA8B1HyKkj1cEux7jB0dYK9m2IXxwqON5CPj7iPf7iPb7iMzo2Qxp3SdNMHfKEdT1Lb3vZHmIAG53Ux6GfBS3oh+PsUM35v8vQmDpfcWf2/1P83ovc3f2/1PYxnQxTwfVKRSLbRJvKRGUXRTNP2bNxj+EhkKrCpgDW+v69xxvFJKfe39kd0zeM+RjhBNhkX7YZHnVzfCFJ+UkemnRxfvxjiuSc4X7IeIwxmCM7pTIxwO+DMllK+vVI1oMhNr6yEISFggK/93GNxFHEuhXvtErj2cxcf0O+BLCLvklMS+Yy/DaDst2ATK7xuXt8WGeJmud3Aur3Euz3EupziXw2WwY7ERCCUD2UCCUDLrJQgkA/r5dM3wvcnfAUjO6b3F3wFIpvTe5u8AJEMAxkmtiTcC3BWY6ukE++rcsbNyyo5yCz+wF/5of7Rk4a/ZOZuyYenCH5FlbbA/ooVPyBtbwJ3pwcInuYUPJRwWKNFXmXNDHDKJUYGkM65M4XXBHDt2iHU7bF4N62tUoJU4GOHNV5RX9Z1F4pKLFGTCyOcOIhX+4RRSivQhMS49IBWIekyAevQ59Zjg18TV9xMjJFZSfqpZtJiPtJh9s9oRzCBn0uRNp52KwT+lkP47pwzW6WahpWDr6EE3RavEE+49JH/vm5jufPhk3Jx18BiJZxmSgHlHLY+N6x9F5CvXfv/6I+NX6ZubuDhhnsYf/OwMzgb1YHDmdtZmEbo0gaWZTnwARLzEpYtl0WNI532G5RLkfJ6Ql9Iicn8oIs/+kdUBPVFeRDFRTQfLIeWKhLANxYiGkaYs7vDTAcebLBaOcCHE2UthDAI8ZY+DxQx6IYIAzrAvM9c6ZWauQD8j3KXX8AP79Bx+YKdO4afdZ0MpVhkiUvHlFLqTT57fG6JY+5o/YUn+hIX5E5Qn3DApiPZneAZPGG1iYhuG6O1yIh+u5cO5fJiSoZ7GByu440RxWILDROKCyxa1O0+YdwUPGnFAKvAM+wAWJOMkpKFFRk6iZZPb94Ywl5NPZLePcxD0+AwEPT5+dFr440a/sDbuGI4WrYZAm2I9p9nEdRKUfPePbN1rFFjYOoL3zwjeUpnAVFEQzCzOWJjSBQFt7FToU6APo+buhrvQBFLqEUMnolpl+oaUQ6MP0CjuRH2ERt/Vfm9O8bVLZ2uiz1YmUFtsozZ2xUet6Fi+J8b8mKXmR3B2wcJM4KeJoD3AZTmHn3bu2hDBeqbAWsHSCEBnAhTeNZz3592RN+vRHc6EHqhGfKA68aHd17JiH9c7xvUeiPUe43qP+Iq73THkhzX1P2VMPMafEvk4+BTJx+mn0F72GKhn67zhakCSs+uWebnNOwKHVf95Cou401kLLqfZtbngqDvjTybxF1Ky0FcTCUoFcPvte405MKGwsarq/EJiO40JtVqRYXdbz1O1wKijnIw8nyT1rE7eT6KVG1HnOBHjCzyf2PQHH+aSEDTIPWOWTwgeEXjR5iN3qAsNtylqEqbJgBTchmlO6cl0N5CqTRSrTTTwej5tohi2w0AEOsbtELtqlwxKCYDc7kDa83AM1DnxF7FwPuBNcLecw08TUf8Ed8sQflbZLeX3IzNk7wSRxmEe6E++iwTgN/tiMwnob/XFnhJboN0XW+tTSGcTbgo6nehhKh+G4mFRTlTO8kRl6t5UE6y6y3L6AqQuq6lPE5KPUL8AoDklYSR3ApwJkS4KpG2yk+/pAbpkrqbB1hsVZBg6W+CUmLbVSMqcHoaHUmrYaaDcUHrmh2zSFzFwq+Hmpi9vmkKDdKzwy1dy0obI82gK8z1yxg2mwo0iy05pe0wFgGBkauDs3VPc1N498vysuoJ6hfI51oeFr67BDII2xkNRwMAdN3+LKc07/GaqTKIRRp5m5f7/pK7fXhFPnQ8utXSYK2aqSwztvIYqUyRN6MH6/Z3hwgYk4cjJMjNTYIvszCeMm9zXyE97p3G0igWnkSPvNy1TDY0X3BETxG/QasjlJ82WZ6jRct/hmVBgljvCqADWlFSs9Lru3dM+orWaVOL9La8YYVXlmmaujgbRTcwre0BUib6vV5F7LwDJ+LNs/IK8QQ7iGRDiCWq8+Oev/PSiowfzG26PvNqoxFhQT6bqSVQ9qarHX3gwjUWP2fJorTXpGqiH2y1lvpLgD2wJPoP+0JKmsKixeQZq0wyFplFb07dzxUoSs6svy0UbM+mWe6YrYwqpxIaa6t1HTePyBW8ZaAIsx9AMcuc6TsrMTKOUsRjZgMBN1ITA8TZzxmzm3rJ/SJEMVWM3NO+ip3WQ42mRRlrYePFLssyAR6D05RY8ItNtJjyXiakTnFG833Vq3h7jHwIgSZthzR8MgmmWriVBOptwRZyrKRAJsEovHxvXnpyTEXLFoqIgiVsSPMYTPMQTPMKTnqFchN+8iL56IX1HiStqJ/jMUKU9W3UQAr5+6CDG3zcIEbQ08Qqa4spECtUH2zmHepqj1xd4kyBNuVb29vmZMYBURvBu7pqI8pKr4Nh4Ug1W+HfDkNbQcesCM6ULTPuiOPNatqaQ12JaGl/CY8xo+fmlAwVoCEj663YjmJYQ+IsgIWeXSI4MxEdvtgj4ZJIbf6BClL1PQcNdDrO+Vzp/RaZxyQT64kiSdf68V6cAtU0RoHbpPIZ8HtPiPPre7r2obCYx9QAnuQ6z6KP+YQrceeL4rmbZosJ0jrEfKDazpjNEfR4vLp/IkE9kakzkgj1ObtF72RMRGpq7sM8+30K47C3ojt1R4C2ZQDGX87l8+tdegeGXCFVDuyJKoI49E5qtcnt1VEPHW+7UZBHR7eTR49MXv7C1WRrwxxPCroE/3ChRl+M2Z6ZjKK33EmhptaUVl/S7XFwKe0BSiYuKOOWZrRkQVarbhVzdLhERLiISu0kq2QhV/TgxjGMvEsMKJEGjCrVL7D1CM68XYr+1vaIxiDFnJN/FVblIDDOPhJ+ZiXnm7qHPoYIBhfDhtzYYB4CbR344Me0mchVIaGVG+h7xFi57jqhUI/JOmjD1+igYQIoPKYJvmSWKUxmrVDoeOpfqE38/A/IjS44FBTKit3YLyLdFPlbEw6TU4Fv5NdwCgqHZ2uuUpj9olaZjIKKcpRaA9dqEnNGKhdlQkZ50UUjIdoo1wv78MgrTcfFL9iWu+JCEU1iTIBX2/Te87WNusfwtji5+F25TlJt61RgT6BajwyXcwWJUHR1OGGYZFt5KOfl21zrFwmYYvH9oJStnvRAsa5Ulq1hjvWCi1r3uirNhzcGLb52D2zq8ZKxV01cYUmu7+61z3G5903QcG6Q5epSnQ47miOlDj+BG6q09SgpeTfIY40NiiStUvdHCO5bEG4XYgCOLmBvDuK2wMZSpinbAEydK42vD7Zpu0PiefZSYTlES/8sGuvzhgTWgyfqLXzZE/IwviT+FTOgbJaounMjCz14dHYtAHCq+4MJwpdZH5l5VIyoXlQCVl+9DlTFzuLozlc1Np7VtmN3O53mnbdrvivLpU/S/v/EQvqSAOIYkL9F+OmNZGdoOBlvCqasSoX1OUIKgLgcL7mdP/quQQPQpwUN4Z0iYRRoW/tnZV75gvncRGJ99dQvlLkq3ghqZguawMAUrw/fSaEjQmOGGjxoLci4yq10KWosNFZBngzXlDVnTUNJNYB7WrkqlrwUPTL5XEv2G4NCv8Ppl3xPwy7dnLx492dBiWj7+tATYNignh7FhkISfg4dhlnJnTLKUTnfkQlAhWghgNH10DcTCaBTDxmEx27sXVgZikjo9b4FuvOKOeF4LXwgf3j/ZowUgJ8u/cnc3LrtCBzwVeeATOpjJzfSr5BYXQFff7qDyV9M/JZ8Y3JTMnrz/Vx1Vok321hUiv62rZX2XkQfI7TYVX5vGAAWr9f82d5gXOV+Y/33ng4brycRwPQnHRrZ1Fl9J716m/8kIup2UuB68uqPzy6tv8n15sZrjy+NHz5Y6mnuXrOBoLr+7bgIg6y7RI/2JnimWjv0kGJ7SMLRj59dCr0j6fn+TkEdLbHKJk7JQuQ7UAbRumWhnxZn+Ab7ScnP4Pkdz3HV2yDNfaYAEPDr7Sz09iqVRs1BkLJiigRJBAymSEQ4wy1kaS5m9QdnbRLSgl6t8eHjiTwOUEXRE2PCEQoll7q07pMh75LtczFExhp1mq3wM0OD3jOD799mTUlrB2BKZdPNaBgj4Mf1xgJBJYljG0Sa1zXKQ8KtBgq54v2d1s6rVva1juM5+1Trzbn3DkmlXGyuSG0s8IF6ZDhB3u98PQAKP3okISsqcvgrX8v9XE0GhGkWeuIlyxI2zJKOmllwigcJ/kgSSW/5rYntgTcrcqf5qeFM1XK8mJYS7zMp71PEX1siAcidgVqjPOoZy1FjssjLMmCfZcJq+n1JLfgClFrGc13KLUiO3LunAn/jJK2jRiQzR/jO6HCs7CEL7pE7/CQIvR2FqAg9vC7GiU6MLTmL3Oyzvd4HC+AGH1hvDPOYueCcs4p3UK1GoyXsrvco5KxV75U7OSvNj4lFKcb/JnSd3U3jbzqtGhIqVLtbhF3bvTOW9dfcOOLNtbdk8wz1z/8e2Xrh0Q4Wo1/YjiXRrF+QaQ03n7zrjqY5VriazOb+UhLnmTtOqhIQTSI0TWGN5LOjGvmoFiyqYL/cR/OtdXQTnB4z2uE+Tu3jqlfd5T/Qt3/tE++99pZ8fSywkooPBSF9BchL6k87rJO/m92XCkgBdQM6ywFzZzpsk79/3XbKQkq6/SmiYj0lJ8Pm/E++ml4+N2e9snJBMkfXygTHpE/zmP+20mvQJfjcW7I/E+5gcfiRXYASqqeN2en32G6XrBlXIzH7nj0TbkG+o9A330HjpcOsgVtJhqzgc5JcBJH+m8sZbeQU0rEL7FBVTts9fyovT0AvFIVUX5y+F4lYo0Fwdjx8Jud+heiyUz0cHzVXxq6rh14oKcgFDc+VzX7GifNKSGmnKKmtUs5tPWlIjhR6trJG+2jXyJFHjonOzYL+Xg/sN5Oj0dtke226xZnub3W+xVmOX7TZZmzXZ/T4DUgPjpnUsL+GDYepz4a/N/PH7u04JLxnB3uv8lhS7wL4EZ52/yz5MDWTQbklyBd+wqS9hEjyhMHwvAx+1/DHsWGd7UQbicpQ7bBtG1XrAtlmDtbfvMDiMjFsxuAet8sFhy6WDow/m4IAHNQaHTa04ONqA5YPbucPgkDsuHxxOdOngsOXSwdEHc3C7u+bgdgAUbh+cgR1LR9ds/GNwqZvOw9/t3c5hNdn1B9j1XdhN2/D/VnOP3W+y5g5rVoxhCGMQMY9L1on6C4TiSp3bNXtXxJmyg82G2cPmTpPtQfdYdRcHw/E3zPI39bqAqK1Zbe8CmmqzFuCv5j+KrvLduDtwFM6HZQNpNv8x3JTvRx4T3WUk4lxaOpL2P4aI8v2w0U41EpUxvP+d5GN4I0eqg+zlwnkfEqfNg0BD93jMPNEXFPvz2wcdbXSQ5eI/q2iTmfd70lPt9LlbUzFJXiafVKBqDEwQDvkrzhS84w9P4NMFSfxBxAiEmcIYcPDDEwBTwzv85a/GREGy8SbcYSp8jX521IuoqmxWsfKydNX65maeKj/kbk1xyBuQYaOjei7ymtS6mRmzyNy4TMgelWM4s1T+W3kNFgZHn0W6AuvThtQjAdbmhZQfSZGHKsRFH2J0AFpWmCJbdMLZPaX/TDn+smWuQgIAHNvp0QbDlyFxGHgEB/1FebxEJb/9qyjRTEyJppT3GTeJMqBVeVElNUURia6og1e0eDHrqPldAjeGaOLuSidSKozRFwYkJ7Z0T7JId4HfOgjQES2VmYcD48YNkJAvdn7DiTWcJRqrAWydGdUpr2ZsXxm61gSV5lWfHdeaO65hWgK9Ul2pE7AjfYv9KnFKZAXkxVNYYxnOSMlOotm6v4kPc0CYSa/d7G96re29IjSsEo+9ep3RBUffmgVxEZ7bVnJYFKjRGtkkc8riFP3zHQ0WuQvdNRuwCkLQX5K8w4F/cy8UeEom/MiL5DGHXkLVVTdB2Iu84gAv9raT6uEzLhqGsU6CUXbiD53UlOFbKN0ttKjFTL+aZk9wJhknXJ/OmPzYfjIEvFJ0W8ZWrpdKGtZLBQhmqkH4ry9l9wtxq5AkrSYa15cx6uvLeG607Uy5ZjSfGFLECntpX8cPgZR0yTFkeKgp24W8FuXSYL85h7247nm4K93NzXdlW9rUw2+6THnz91cKAUekV5pXbIjIFFN0Z71EucFnZgijwDyzbkzSK6mgvCI6tBDkA3RUuGTG5vOw6lA+TDqtewn5R4H5QT0kSyUzrTVteetzadGCItY1UiEjjwB5yM6sc2DVSQzsa5oFp94s3RuNmXKnQkJhA2yUqB0K5CiCj06wdYWnOT5ck6NSG6dJ8Kkpk+2m9nrAfQ5zQ92EYVADeoxYojMzwzw4KlhzB1yWT9DbZFFNBEHgCfDKWvci3SKXSj8+5kLpjKTRocuu4SfVQmntbjMqYhXVBTUIusyJ6M6Aw3pJ8Mo4Kkp687qBg8j2oih3jsLUFPwLiB+8BcL4I6j9e5oBWXCJLhPUZjaPf3MZw4VUu/C/hQq0pyGwqPPUw6mykpD442yEeZVt31aru2O/LBbnUrpSVE1HCM9Y1E2lkwIN2XLhP0s1cH0RwvN7W0UtGwwZq2+qk04s4LFBzvzUa8jC/f0mklU+TW+QuxCTRxHeg/lSa3oDlXtzagpF5Wnvu1TXcSIAGeUU189gpBfdZfRqHkheE9v0jod0cjaCAeCg+iwLJ+kG1xQTO4JbLhPlqsEVDboVZfsIPt8Q1sXDDpltuRZGiZSHkIkwIknsxZEgmU9xWdU6cQ7VReeynFNGh1RbQTR0tGV4Xp1AQMYF9oqN6Pzo4D3qBsN91MELheYGA7z7WKDxzkYYBEF92mzvtjfwwnFmbxgNGgPTnm2G0GGkzNjMApBQmZLEq5+nvoADFQ6a3UziL6ed9ebCANHzAIaZsI2zYANKWGRayj+mZR8LRObsViRGGMzw00EVoNtkvJREL/Sbm2PMkrDUoiVCwn+Rjfci112K02zdhhKkdgPNoGq43dklyCzV9+4lWMv/0VjLjEBcxkFQXBMRK08F3VKRhn8IMkM3lQB5AgbJZZt0SDCfwzn2vwRp8SGvgLZK/LBVAcJSBBaXIjB19g6AQ1wFf6kCMUdfKaKvmUZfH/lSFhHYTCAw9B1sIbBxNaR0jYN+pqAEEdugFLFNL8IliI2NC7rNS8BkYREYco9DPv45h0jGxnmyehhzTvxKjCfGV6qIuoVxKoBZor5qjEh6BqPoLnoGFNt3EOXv/ssoKNsLkSLqIilaXS8wj6mv2TmB6aICpisCdyTClYdeTi9aoK73ARmPGxaAkhQjKjTkiu2wFewQ5jP+0afPRcX2vEDip6RsdWgiAK+IyMezaFEghSe5U4QTvlpkAQTwE/TAs/8ksLV83QpDJG7zlsXx2hfABmsA6jwatHJddvPuFCkOPszrUpkOdKgB9Kt1JukZgjPUN89yCrxnJkFC4bS8LuAe5hdHm/7w0a7FS1CEWLzzqknAqYoXMBf2+ewXtvC5gnoVFFBJK5bItte1fyopcsi4yGFa0SWrH0B50yae3n0TTwqb+DySYHqNYKr9lVlcuem0MDtoaO446GXC/2CCQV0016p7nNWTMq5ZeDbgNu8lMg/Er0YgSA13WF9Or0qJGqTXQSMkfQHLrpVjS37UuCwvsUTBZKK+vt7iUYffx0aejaMojq4v41m6dgrHFBzd8D84PwHW8hDzxdj3GBgxhT9ct83HeQh52Gce9U4CyeYmabOhi0EMg9fNPAMeAChRCCbLZdo7uH/gNcyi9XquaIP5taY013UU2gzYKoLcBsN/GNEpYxTNxay3aOx7Gdk68SaGrxSxW2qySanGs2GdUyKrs/bNN0qsg0pxNQxbKFiYYnU6ryjucenlm3un66gSo4AC6R7w20Xpgqfq6uqZRR5TocUtRgQkaMozABG7rU7Spe2S9+uc9qoPG57SpRfaMjX58nql3m0Kh4gpcQ+Ma1KkWIs3ZqFpZ9DzWVzaK0yv5I99pFfzCCxyYlYBHGWwNjNgZbBYcGfdnLFIltzBAe58zoFiJfFEDnQsvUsMt2TcsQVE+rvdKHe7pj1w5+K9b0mVUK7mm5WNslAmfx2nJyEUk9DN0VRyuHkUchaV2WWV3SXuKe/R/9pjSaWXwEwcQZnpeyfgvi/RbzIrMPUy+rAx4NhaVgFZl0KGOfOOIqdwWRLwmBfKtmpMtlVSjwB9wPJa4KwQ+gYDhq74irMdl5rCKY2EEVKw+Wm8iKxgzJERO9oSfFQ57rZzCd/dEbOS65HyeRh52eIuSH/pXY0h8Q+MeVe2ebcdAcXLmx+Gs/NywYJRRVqOt8nxP0eG4VIR8Tfgb0UKLz8zBiUtx6u03Cd8OqjAp4O+9Hwf3hnLD1DCbKP2MVSTR+0+dADji5R1gOKOKJ+UBcuMIkR9dMZbQxNBjTiC4qF/VsLUn6Xb2BVFyZpeLmJrDIhXgq3p/shQWjB8Xuc9xVTja8MuK18mrxJhzEcq5iMqoGw97jy2eWzxucj7KZg0UWuMCJF+E+X4r4hWLygD8aRLUKtfjVq58/mc7942DydgmGKWol+GLhADhg54tTnuUNLNJwbaRXgxZIYjTxpEjvKz8znHP1qGZ3oCVpMLjbVYqMwuzcR8hWV6XqoGtWqDrPpCznTkUdCvmBZM4mjkhe6Hhe4j+/vwTuwvjeCXMBu/ef6o829gJqD/nW+wtXkcKVubsxUlYpWyorESFbnUn187T6ljqd8ZQTOojtw5y5ihl9yZRtq+5xduuJMEoyCByULhyNHkPO78qm1yTiNPOH5uuOyFekHHz6SIeRzlFTEDqXsHw/I98ubkD4XoO1BuWpuGaKDXIP7f+FhTYQ+MmowFZJgD/8iv0rtjKVOvtFFR0QxYe8GKL+PmS7WOjIb6MuQ0JPVdGW36UWEycFhSz4JuETKpy4POPrqGXqilEpos0EHqmv5MEGTmwISymd3fns/bSIqhXti8SU/AY9uqrcd+hNcCWHztxaMnHPY27Pja1CxFOzGbpbAn2/kZzM8Wmp+oSszyeqo+AKrK/AzWBCX6fOc4NwYxGjAlputkC41YqC0dtWVLFwHcmmypQjCjiZogHU4UfbrWhNquzpv8q3XIv/C9mtQxSSg/6gZe0wXD4yt/kJ1KWMQNmNUScmGarAJadtOH5fptqk2l5MHscn23s1pJCan6Q7+IvU8szmiJ+W9C9xyEvJZ8w+tkKYKJYCXJ+4O8e7sZCHL7jwCp/nKvIcHk3L/0J7KSKVRyDnuHm34rgXsFDZ15YUAxCfAXTYjxN9JsKby9RinVdcBDIafeUeD8CsXrv6qD+WbQpDtdjKSAQQtcNmhhQkppEaXdw2MFr54jwZGVjAMPCTEIVAYM2FsYxsVwJPB9CsMxDz/f5MdiefgR45rSjYK6Mrr5CJmPCQiOgaopdb3CbbUrzHRRECtuitE/Xj4ELre+o2gm6KiL+wce+NFaHE2u18QJhm6B19IgTYkvhBzqruCIVqrUej21eE45xvfcV1C4zHFLCgP+EG2ZGMNAEna1bv6qpdcvOnXL3aGsBPgE3Ms2hljuQSdYeCjr6oSwAXxUFr0ZAsM97QzY350ZmyFtqWD5t0BcG4mIh/zqaPmuABANECxhpqPle8KMEIvgjyrWuU3yJnA4eM8IwgO5a8gZsnuPopqSdsN1QDGaQjK3D1FhFdDuVXl/S6A/NaBfTQqBykeYmGN0zq0GQ7S/jxNCBy1sgbh0ly0HdAMgobULsedKwAv3EwZcpftGOAbg8Iw1xjX2ipGa2zW5/bAmDcb14UrOgTAOhIZWAr4qA3duhCJ8kFCVygBbX2RtWebubxXhyH3TN7o/BqOXfTdQPfnhwwPy1clzx5CaYABVDHwnj7JWV0sYq7Mn+ezh0uxhPntanV1SLTUVCrXWYjeYWTMfAkJvEGinwEv9Dbt4hgxsEfqQyL5lqy6bGt2b4NbeXKFKe+k+K+2D3n44ewgVCZojcS72rhOE+ZXKOokfq2asdJZMHqS0T+SdEJ70Beh6xQVopVcG4MzoJtdoa+OfHSwZO1SMtwIpBUPDS0ZCU4CymjLaEl2BRbXE7KOKEb+sQ+Fi8U1I8sd354L6YqO2vIHdnXDbq5ycASs7BQ6/V3brXSLNLawEy88FGV4JVh5JGvSCe+lPHSfyDhTgZhjvSxH5oeXO0D1MkPGBeTwMO6+3ZurT+xjBL3Q7obwNXriGR8ICqxAZt9DvohV8N/4IXF5JR/AoCJ4O+VUQcqtFERLad6dHp6dH9ZMXx6fN+ufmHzsb7DIeziazVATjCoS09vHVNI6CKEMCO3NNdTtyFNzcWCyUMdxX26VrUm47J2f1l8BRxZZ6BUM2hNQIclJUY1C39H1MfVcTqtTBbrie2PRikDY3lAYZ9mBhSLpWya4nAaFeyKodR4SNu3lqzQwJyjZgVdEnsyNiHEKu5BCdOXdQJw6gzwDAXwLyu7Mg1ziYuzuMbyIPEHFQd4KDgyZe1G9jHAlKgwTxHnrJvWjxZRxOAmeC9a6TgFMew05S/ytw7zkR/ijUsZ9sbnJtGg9dX8KmA0L5nDT1AgEGQ/wFahTVqGBi8Q1o0L/xF2/GxFcuK11Art2dnfZ96dbIkYwnQwusKWAmeYK7GGClcGbZecQyys+Sh8WYGd2K01fOIorxVR80yyesvpKq5vNNYklcZX6b+La6ceNY/Z4u0Lnx7b1ASmPF5gs2bd86IwYjgemPIuemUHXlrC09nMVIJtiSGskR3hjiLGXVE5jlO32EBFtpF5Yex9ITV5LvwEVF6xd3aXopwVrpbkprzY2EY3zt2hG15lblX+yDPe9e13QZt57N5/kAt69CYK6ic6ppiiMNsiBBscN/hcURmCASfGsISCMFpOED0ohvFUxpPU3BgjuCxQbkSEKp0OWoU2mzSrVTcea2iEgGlB/dc1IskBIfDmWUVF6XzfH36ib3CE5E5u/viyJGKNUJdurnNkrEBl58L7mXKQNHaHPACIEjTzyf03so30kSIK7nWOyWc0iGJO9v2KLnMHl4IYgTeYWCgOR2CYaKeUqz54sBxkKAMRBSPgxCuO+9iObz+MBLbUtPmLL6i4j52O3TyPoWB06MMRHx04sovwYzOcUwSRjXGgrM5BQ2dxouAOoZTixJj9stN19+zNeXjYy1lPEePZhCavwerM1of3+GXcRft0ZiID257oqC0ogLSmlq0xUEpoZgFHVpxcT6AnJw4va9XwNY9gMvzI8sNmYmdMX0y5lptNpufpaBnar/GnC4/dUAdq5IkLKZecckJk9NGkzgWMFu8z4PCdad7Y+6tLOgPEDmPeLYcF7N+me1mrAMmgjJ1jVuBqguxv7gr1bl5muSMgf76t67rk2EwIvv4m9iwSPvYdRTNgra3i9w+9zAPETxmEAt5o6ItuxbQqcSGAo89s1bAAg6OalewR3qqs8jEl6Xiq5XYWDRNX55zRTSLPoOcV0kxHVmpe+kkHjxbaeNdtGt1b0qPWUPcRcYjqIj6WbG0NG+3XMMCiWspl9Htzp3XgZMq1CAQjMCGFfToO4bqaAhUkHfRr+Qb9PlhEEwmYRTvAbEhdpQxntvSgyEn5UpuXyNvGfR4TNSExTh1bjXxqeRdxMOA7/zNTI872FKfTA6Q5d76ll679MRs6wy8KcOqW1ZznqXZXmYLqscJclC+kWWUCG/rEJnI1lCPMnsInKYlRnS6pAoS5ivZrEHrZJiD1pWMfFqFMO4YIVikGgWk6/SW6HW/v/L2GA61pfcYkCV0O5ihVjjvaQnJb91Cg6r3pr9fkFYIuwx8lTkx1KyoTR0XreM6d/cfBppLxFLDszyaHxckeqZ1L7iYBl+dqDSsM/Vn2TUSWBf0cN6bhJSHTYb/qd1yHhnZTwr95ZTHTK/iTY3xWVrhBahkpjH0jemlu4fUv/KFGopw/nDx6KfoYzGdTyeRRcUAttBu9RwaxRGAMsOdLcTmiG7RI8LNvi82d8iZ73B7JZ1W9MkHgRpuqQtaS83xYDRkRUrTE+aYV8rhEEUdNLlxKO/pcATSAalOSoUD+2FUfQIOsVHPZdZqY3QjAV9FUS7oP46k5qtXSFpES6Ju8HhTGnAxB353NVeC3w1vgEnfLgH45hcFw96Sd+bwZ9P6MGYZb2oVut7mNqdeTMt8o7VpFmGHJG7MIFyjHaLuV3196obAMH0WUSbKPxRm+hRMPiHt1HpBroFdps/EHaNSGt52E1LYdf3Ug27BEyxF7FBOczOFMyWG0kPlsLsoBpmBwpmgWIpwmyqYDbmMBt7lj2/j2cBQrHPHXBzsI0lHHcHZnZ/JdidMXSbTlpGf+QUsszIPfpUUvECpTM/qY0VfvaEV75pEnym0LbKcYpQq4mCKx7ztmDsIDKEXoM/qPZgkSjha5DEpUXt7O5CKErZ+PsW4vVNVAgXV4inzOgMH5wNhAt8sVIY/EPInABk1xsCdtebrkQJfySz6PjhsX0TQ/H+IHVDTeO7YOQZz/O5ULMvdk3mYkm+J13JO6myEp74BUHCws+dbD63Z3TBjHZZUOVeP7JszuT1qxxl7qhT+or2ukvyhC82d9dmmBoSssmV4K58eAEJJbXAiGCfAwA1xUrLr565/7IzscirVDZTLTPTqFKNt564fX7lV1FeAb9p2ot2vubQdXf7OgAYfZHQoq3df0cnG3KD6K2Viq2Vr5AlB43NzZJJNIZTR50UseESltItRqTmPtT6BDKTV76OVcvcjcqGZA/AZb9HdIeSH1hk4wxACV3tJEgNIVFItmSoYR5edERzUhXNE9I6qrM4xcW5QyohgQpwwOsM8oWxypscfst3ygByXku3fOZUFMNlM9eFmUMdcxZ4VvhyFbJ+YeqmDiaBn5wGURpm4ecAHWc4GCKiLDk3ChUM3W7fThaoS+vc4pFACrcWYjBxglMyxBX0ivOAHkhtzfCzW46bjC2EAetY9XxkUtX2t5JDkNQksSgcyTqigyejh+izMeT2D8bZ+JwMJGXIeNKv3Dq7zoI3oxEA6r+219Fo2Ik00Be2w78jdTpWHp9h9fEZLmiGnzw0F+DfEWcrK0z1kNOELIlrm27Utvc9icbgzduWx2raQPuJJkYIanVSlrZRIIcjF0uvDix7aL1GP5/SLKS0CiltOOeiXlBDV2/08wkWCB6a/L3Z/xTSe4u/t/qfUnpv8/d2/5Ofn2OnuLqHUQetIGhRAgZjV5sqEYCdI1r/nz/x9HYFYNJU/J2Pm/A7jpvI7oWdq3BgZCsfGFnhwMj+6QMjWDqUkhPjv4zUZYIhjP09p05E12GXYaTgTp9ACnMg8xPtJ13gVNygF/U9/PMJNYKE8PLfkWcwo+2WREXcBRVAoUaXzLh/4+lcveTnbcWM/VIiCv21TBT6U+Q1d7UELgjtoSng/ynKDQUSxFhqwHZZuk0yll1WMOb+KSq4pEnCoh/OKOR4+fXWMJ6dTaQ6DsBn6Lq0hUW6VivLy7Nyzo0ypyy6mPJ0oQy3YTq8hvL/wSeja/oWKrPohmHVjRoM9UBp2A14V1pWeBhtAGqOWKJij5nHdr25W7zhpgm5KVU1Kh9/Ttnt14JYkbi4jdrePTWKDc7UwYhDV8pAsiomCPquhKAVJsvSOdwvRc4tMKO9I/fHeB86ujuLPE/Hqkeo2rG5PF07cnuhbAPmf8GsqHEFFzGmTxFjf8EmUGENsyWx1TLpnq21TfbtvOGiXzaVVeqDZ3fxyxbLytAvW6b9slUChLy9I2ouZDfDMPVhE51w7zXooVXLQjN1qRKWmZWHJZjED0v8tsUhoBc2CL04ZLMCOojhoBmXpXbHYa+5A3tFWlKXZso7tyrBJIRdukVhnbaPzEpJ7gC1y0r8St15H+Z9k6XhSjsxw5CgjDwY+aG6t4j0vgT6GQ5bf+K4/SpADpfsUXuWwvCWLfr+3SpbtFJjwJgD1WDZXsVmBvEsytDU0dqv2TJ5zP+1e9IAw2se59vagHm3X6GOEUha7vkgNnCOlaQ/aJWmo5sz63L18dGva5cA0XIwKTfaQuMULkWXZlpcAbPE9wFsQADMa/zb1xZZQomq5MJJXrP1UuaXVpg4s5CiNTvjEHIbgW7Jtk1H2UycUcjiHJ+2PwjJxn7QC4BA8fFvCn+W6E73YnQfsVBW1+V9Ng1nB2G593GcTD5rGRCcG1omb7E9eNYzy0iZUnpkzrXKjDAaeIozM/Zm5cMf0/BpEmIcPurIvd7KQiBYz0/9UfC46PZ9nDdQmqFoNwsHPCRz5p+rWMcbOU+GKKRDu8LFiGPwFjsPOa6MBrZnUJPIlPdn9gAyzWTX3KS3VwuI0NRLmCywdmLu+AmNxwykhJ/FK5w98Ar9Fe8wJbzRKZ1Lw9Aifo/C8oifze66E2wirbm/7zXdrFZTRs+aKfgidueSQKF4N4EDSAxKWbsqE+XFF6xOCwClu/+zwjk4BSC4KKSi9Xb+eHxskvbqCiCRVwAcLOT9luVjP6m0ndHqnUK7M4U6hfVMZAosvYNzvLE6u4XsoCu82zLLO69AeLDRCxgLOVWq/X3IYfw8DeeN7nqV06roDJ3EcEbOvyph5Ki8W28aIBrVmgCkXkLgiejF4Fd6QR2XIPKSBamiKxdfZVjnLDSRQnOnrnh0WFpSc595u+3NAW6oLv3d9ACtay1BZ4A6bmVVjxnA1disfg9QhekU4YGL2GMCpdNxOMrehedjYJaMEjVndnDQdlnzvnhy2V7dub85cy3vGOy6DDTPC9dUksgZhnz5pmwoNtsUfqf7cXcK0wngP2F+D3bktNbEDp4TK4W7wrnEb2hcPXHZ0GWQds0wPEh4mHXOdZeGKGwxHQ9if4Y1bxqSyEXJUnhTW1eusjCEBLfLG4S2yIh1WMkFQq1dweeV9IGj+AZygJnFAVKvI+qQErHwFo48+BbiUCkPDNLf+gnGYvK2uFmVlFJgjLOwm/ebSUBblG/iRJSOQ8J2itaf+1k35SuR8JVI+Up8Qd41xJlBz/ouSt8Da5JNtxw0vYk5vVlZw9ydV4ATleVY5S9iBUSzmb4Djxaoy6yUEqmKI4SI80We4NdXy6FzhtItvVUBi/herw9DbBgbGG/Kt668AOfeyxbogXoJIaPJuNgJpXeVZVSELX/YH1ZQEW+OH5ZREVGeYugGRbpC4d4YTmQRWYO4gSUnf8RCu2LF1oSF6lcnEIAYePyjaID7ZTTAY5sGmIaYommAHXzVNMBQ7pPPJZzt8zLO9mEZZ3tKFMSLkF9hPz1+tZE/cI//WXodmryVXl/CqVbDc1JADrYOy/NqFjbTLOz54HJDQB3uzKOjR46hmvJQM7WhVrhhoWRqGQEMgtV7/3wJj5su22crD8TQE1p5KDykjuyhBF8lLz0N9fXbLcNWQUyMwq4xF8sGfxuHL4Vwn4scfiY4/BdhjpFHd35K6gaHh/85PPezONmaAct7dA77fIt2tvPzxyBBpwX/+bnZ/s/Wf4YO/nHvrQFu8ZPwZyAiVynrNNvz5rZrVvAqPgsnwX9+/s+pruwWfpJU7Aurjebhm5vrUe6oPELyEvkmRXgaGn9qwmwJxYsQxYghQ0oUW/QneK3QSZnCLFKyGFWtl18NrMu6L3sP5MVpWByCJIctr/OZHob8/sOGkeUiU1RGm7jTEWHXWSrDCSwZTrZMhvMd8S4sGU6Ql+EsRZuKDKDVSUzl0uAWRFVSVPM5C+Py6RGdKuS/u2AM4Af+cCvwr6Qq/XnYNb/EgzP55bH9BTCc/HJsf0FWLwkvYeX8CZw4HbKwq+QHoziqYwTdoZ8M1/7Mlf0TzqajRwbPOE3iz+EQioXR2p8At6PwHC/iuF85zHsks/7ZWQMEsvYn9PNPCtILXdOSB+hyhbmANkSkpvG4LLEf/BD+Ex59VrMK9A3PNX8HtKe1E4lkK9WnCAvI0mypodw5OR7JyCSZ3CRFDMNkYfSjlSwNyRSPm+zbjn6E5SA37/JRLM1N08iOLgaCet87xcB8B54/nyf8JYEXt8RvqbMRCvr20enRGk6JD3lgYZiyDyOTLLS3MsnOa7Kiw4AIwA+TEbfPbeo8wy5v9ZZCaoPHHUIHXZpLH3ODsBm2NMLnjJ7l9KXSoVdIHpfukR0eOj3G/3yMwAAMQ4N8MnHKOyy3uxoYCyctnmnJDC+lJcGtZCgoWFgTUhJYOVhnG3hid0H+odLV7L5kL9A3lOmGuqwX1xW98Iu9wHOvUWUCt6LBmOmu6jwTMNtYwQlSKld9uQ3xSViwuF1P5vP16EdaEv84nJGUuAWLlJ9d4SvvI8cnge0gbFUEQo1cWQhqmYlyzuy4waU7ot2u9Asm8UYeryS4zfDUQ5fVZO6pnShzVJDlUEHokh0z1yjnhpxkp/wi4nacqfDDF2OlwrLTd6HOLIxmQmUNVc2hsXsDEQSNNv6ohqaNgGKEWzN4uTemFIy85ZKL5YUZ322gXJxFrojqNjOTFogNlmKCMiv6Ux4rcA3garz2mOdYC1MiVQDgw4ifm0BUrQH5E508PVmTJy+Fo1kV3STCl5paZBEuk7uVuzviSIRZpwk3IuxQYwkuWhkLlNV/ndn1fxNCOP5RMortMhnFsS2jaO5iipZRtPBVyyhOQ+Ep9ypcC66yIBqmfBiWUubW1hbgG6BxAvHMKM/WwJ/i+E4zf3DxPvEHQDJXfCB1K3Yl9b2QZvY2jpLzOGq9mWVvRq+Cyzi55lT1gvTV3obslezcu9DWEfWe6OjAaRqkgEcQR04mwQQo/U7CLnl10vlNtMApbV3wBrmZMtdKQ3c23oZP6ULRP/UnmaFdm0lzi6m0tqBQv8HwlRctpEebUygjFb+o/DBwUL0m5+HVcmFL+SwFwKyGMtyshosm2uZuX2UHzDfVC5movLtKjFNwE/xeOHZ6j3PB1PhdqdaLPWKlflvlFNhN991ld5yBq/U2h7MB+UPSIskErz/4eryyFuug3TD8AV+Fzsb/ERR7RYH/A4A7gI2aEoqCTLDdJvEXwFpAkc2CtXi01m5saL1P2fuDyi7k2udZ1hIeRHC4xoFLtfrn8u79aUhTm/v7VheIj34bem/D+dyxL2GTII0nnzFIBDd2MSTMYsofXqP/lC2BgmCzeK+gmreho+8XeJWvQnSC5Nx85oKQDkaNQC9OLYa750ucDIGM4l368P7JHt2N+YTUJExolj0TW4tbJlm7TkCI3JEENgvN2h80G9t7O/d3gat+hSN2XOjyFufFyYLnZkEHrWbPBUstGWMoqJ4Nu98PEd7brWXx2jlmR57NB8wqVmnDnc/LSo38cAJLKUstz/xLcHYEg7o8m1xv8cXdwlJV2QGhIdDJOt1DCUjH8WzCRQAIoTDOoABU6LyGQ9GGy70pEgJ8H+aV5BEF5txE24ECNXrTFoyw65VSPl5YtS6eZ0IGcYzaMBjbJ4cE8yhOkJ8aefBwJ5g/GIpAhiFViq8WQtyDsw/t4LElDcbN3ZrT3OEKzQN3fx9e+fPBwXYRgZrN65GbeNHsVHg5nQQbHSNYhexnJQbeIwS81zXKlA2nvJScWuHG26jjPJpRBJaNp68/oNjIdrx3SjHXnFyl6Oum3HUDLNwajhPpL2i3jbit2WigP/Vm0K7x5peUhd4gVs4CoREAO5+q0ici5KgPZ5eX1xtiFMudJBodUlrT6jzCYev6pJo2rVOFh/Zmowk0FlAa5eHocA5djM3WvfNRV/BT3u9WQXQ18ARAN6aiBKa55dBSyMZESukRO0AD1zzE2Pcwrz+oiTYFicHwVgdXJetztxMbPcRaR4Q603p9EZgNWA9pdxvuZ12xZ2+b3sxbwRApJdujbtk+XrG4PstyFenlMpQ0Kuw2VHmudSKVJ9QFqNLqoNwa1VGc1vxtdFpDYljYnqQmpZ/WIqD1UafKi1h0z2u5GfRoeo3RPULuaz0QY1j8s6Bi0xHvgxzeRdXmiIM0KpAaZiVprbZY5jnUNsmRGsBPQtNhKnRkixPmjL/IpeobYTxfhvIwLMhFdHnT8cw7vNnvGllkrR0jDSbUfOXAZqUQ9Jr1vg/tYG95PKkFxKetFzTBttsdrVJ8Aw1gKGE0mibLlvUnIXlszfvAfw/krpJsSypUFP5TEL+CjxcUsZZkvwzJQI8CzbwJPb047Bl/a+7y16+h91xZibCnfIXehDJApv7XFP9a4l9b/NsW/3bEP5EfeI6/ipXJCmRBLLAL/+7Dvz349wD+NRv0X5P+a9F/bfyPV/pRVwpcVPM+a+7Blz0o/wDqgYI7WG4bi1EpKL2Nze5A2b/DHD+OexJniCu2PAuddtNl3Cql3ezWahEw4VHfQ45tfz/oRRgqFvPzPnwNnaTXbvT53gbqH4s1qJisOPWwgm66Dz81KFyrpW7YS/teWscP+/s7cyVsOwO+Fr1GLtgfofd36DwNWctlv4XeH8Dxs9/pN+n+FvZae32vtbMHST34gee9rmzv31TyrxD1X34JvX9jyV/pN2E/hWqUrfu7QNEEiM+DdJ9eoWtB6t5gJVnqOdvt3QeNTUg5OGjOnVZzb3sH3/b3m138vNvc3WtsOvi409pu7W1mmLM1d5rtZuM+vu3vt1xI2p477b2dHZ6yDX3oBTB6x9ndaUEFVGoP6pc59rA9Atok9fKKLnKQkVJLYvxUEsNC27/9CAYSukEv7G9uwmz38Ekumy8E4jwvVhfCouFhhmViyOnBH8gN5fAHR4usrHvjy3LI4blU2cBr7tQzUUtDtYw6Guh3RHZ25oUw8DmmsbGX1elhBO2IjtVq+/tjNvFGc6x7TIqB+94E6hq5fg/ma9Q/OBj0vRm3m+NRckVnSAzayA3a8XEcUNBoAqqAzlK/lAR2waJUbqXW3h6fDwkSze1tDhBRSgu2J7/iB/gODIj1/YH8jh/w+17D+n5ffd9r8O97ufppW6kOtVt2f9otnj3k2Xcoe5raAbSS1IlSQAMNNPEp/wTbOy5+ClPEWy4bVHyCUjM7UqdcXR4+iqFmr6GiW6slpKJ7kGEwKg8fdXSjBRsXQZuDdfbz3lzKkBw065sHhDb4vnBgX7mbyYKN0hwa4ygsVzrB0gkvTU8thOddWdGCTewhyYK1+y5WtGDXxW6KPMg3ApU/n2f7DZeGiF46eGqC13XqqhE+atM/Hpv6TWjzQRgNnJ2nXm9jpq9/H795ssHUnRvJO/mZqhOFYuKEzveJ8WEYcgkBJKXkO0cYk8LxyDaieE0kjv1oOAmSDUaJAzhBz/zBhVEPEML1vTWM/AGJwVWW+FBRMBlS2PZJHJ2jfgvy+HgAh9Fa4kfnwVrzwV6j3mo8eABfRyF00r8MzBJWl0JKkg1+Dae8uT6bVoEIJw1g6s/RAoGEXhjXdhh4wd1lthG04zLl4zbSRrhsWLL4+/seQE7XhFUCUi9hHE7hCdD5gh19e2F6afGX5u6CfUkrj+xeXxzVxr6LyCR2czPhVOtN2onYqINpC1ec3JqG1c50iAqTGjE3WedhyiadBqlENT0v5JPvS+SUwJbfQh1WhUt7PKnvNRmU9qFwc7GA2oEgdBy7/yoi/KiebY0WLsZ0lX2tN6GzrR1g9EVvYw8rZgP4afbZDA67MTQx8lrc/xYqmspi8daoNtgaQdMxUBGDRXe87sEZ1nWxjqQ362+NgAgZwc/hrFbrjFCegvXO1r0xzFd5hqQ3Rn9IlW1gHydeSoM3iKCQViKFWd9KDyaAAzAPvvBRXcvzawJzyM69yxSGgh722DVgYZz084MMTdMblH0Kwx565/WMHSEZNqSG0mWTe90Dvqtfv+4BoumjDE/OteobLegX0Stafee69wUQtsuv5brTmndUxxP5vI4fXIZ/vWxB6uUHB96wOz1odHk9l7Ke695lfz87nNZJEFzH11qt3uxAi1SwG1FI+2m3XhddONNFz/qAUmGu6nV8ZrXa1F2cQ4sKKAX0Xbsw/+dAJV5W4ed6E9WW0kPFrsIEwx7BLDjh9JaIN7eT0Sx5cK6cVZ5xcoNhxK6gV69n/a7bLRDPtRq5VGwAUUKnIlALzLfPGO5fK1gAIdbsxvseUl4xp5liGH+4uRmve5kLhBu36ad9ubmZHrR4f7rpQbO9101hhtt7ro+U7M62C6ktJHwc+No4TOvNJhLWrT0gYTtpvY0vzVa7sYN3wg2XE1LoVvigzWv18SK5Xk+hnl2sexdq3ms3zIp5LXutxp6ohPemXu+6WLqLY8Vhx/2FijOX2F7CWIQO7NlFNUZrCISWmQgtqZGF/z3TLh5VlatOiETTxhPgKWtASSHh5yGNHQF6DdGvR8RRbYg+PeDDJ6JK8b2t3pFd0WwMqvFHxL7gp7S2DRADfIzs0N49J6xtQ28X7HO+Y1ohiF/huzdD6BcDzILa+EC4Ahezq9saeV/QxXBzB21JRlsZu4a/E0ATkJxS8tQ7h2RACZB85J2lzsRlX7yjrQG7hL8RO8O0qcsuvDNIewx/I/ZZEfAPXPYchvN8/4ue5ecAcZ977ebml97zPu8Kz3NRkudC5aEortivz+y+y069h9CtF/B3wo695oPu8cE27JfT3sewd4z+Q2HbH3MM+Ih9YCfsir31ZrWd/f02e+Vd4KCj1K1d4DBDePDZO546EYlTSKs1t2vte8eY8JmdurXWvc/AB/chDX7v92v38XePbPMGhGze7nuv6O87KYx9TLNvuiYZsEFtxp1n86VhzZrzbv8VHE7jmtdi+HjzyANyeEIomn3wJuwE36dsiO9X3pTG9R7TTtkLROOipst6awcmRyz5Dntcb6o34NaP69vUSHPbmPVjmm6RqX3vOaM5fI4eWCErDF/N/hOv94Vd9NlLKPdyH5mEl3wfvPae9F6aK/naXEnK8saDxXwN1cquvu+96VNnTuGBvQGWCfa++Ib5Dg52Nput+5SFvzdbqFFJ+OSRl6YwL8BlnHhxCjMSpkbrsW72mRdhm+ik8gC2mntzxFt41HPeeM+gzr3NdhMWduc+78yH3ht6gQ7d1/2BjK02ZsQsT0PsOa3AVxzUs66o86T3lVdyBQ/s60EbKjhSFexs7jUf8Br+CjEnH4nqzzPZgWcSqelvuGXx6wd6WrDnOdZJyEd6uzs72w2GUoE98bOHP83GNmvttpr3UWSzvXcfXvF3r91irWZze2e3gb/3d9staOVhSd1wEALcnRq4hs9uAHhYX8TfTDvquy1AQPc7iMjnCl36UMpf99Kuzhdrhyx+rQVDQTmuT4vpu2HNwzhxPb/fjTwHo78AfnVrzZ17ToS0K/LmIjnkySElL8gDoxcCjd0pXPqSJMQJ/uVBwRaczvv7re25EJYEKB/hshInM3LszTOkuuFoeVGGel15iDqhd4OEKcu2hiFl8pNrl09b6pmJhumOEBUp2lcFKdMuwXyScaPGorC9SrWiqeezcOuLCm22qHB2yhW/OJGdbn1Fkk2sSiwbjgD3wRw2a7QkgyCcOP7P94O269ZIJys2wqqxWNo/cPUrQMhj4D6g88CdcgoTzt0xeiNFEhqS0RrROIGep70M6VE4gGDN2nAE4U7ZHMEphDRh4gI5PIVy0/ncFqkNIXGsEs+R3DrydI+Tn9t4VLXuHcFRVfSoAVRQho5HM+Laj+gJufYv7uY5kGdS6NjagWGzC3miofAGTjnVERcOuwaecewh9CaEEcPR1ICDKd36gi/HAOgPa619H8D4IZ/1R96l8xDROg7j/uZDwGHD3iNCUtPeh753wvDV+8Be7HuiyJXn1x9iBufzASzDfH560Nreub+LLP/VwXYLUtbhTLkZe5+B3oSTv8HO2AV7zACbs2P2sH4MlAB07LOHPT32Hqrpfwv9e7sP1Bv076170XvbF9dO/ANJWN+6jymdRIWv8IiCSt571+yJ96F+sknDwM5dIf32yMPh1Z+4Sij3Um/sCbvC1XytU6gwg+l4o9NQ3Hrldp/se683N+v195ubH9a9E64sGPQe1l71MdI1/Naf9DX+eAYdfrb/ZnMTPz0TWZ5BFhjBM+6n+OAV1fHKewZDeAJY+aVgQDgyVx2AT3VY2afWVHylmaDl+MuDAdbe8pGzj95f9Wnvr76YiI8HT2FVnnofYV3/whPrSc1zPngnbt058XCBXZ4R3WW/c2/OeqdIpbd297bbO4CL57+HvVcoPNqb/xr23nFZ6t940NAH9gc+8i/P6TD6u1+DA+UPZGIu4Hy4X/sbHx9jCpBHtVfw8pmfNaIpmBeeGR/6CyKuH+rrtofshdt9KAC2tEhXgdmsDMxm8zlufsAB4/mgN0bpQx/JrnHduw/oauwNGapfTRk6O3sIf794L/hpeMO7wrcO9qE2g83jEV7nM/8bjIheu78deD7hFN6AN2O/eT76UwCKa4DkjklzPWS/ue4C2/MlVrxOnRi2SVQDun2MaI0ifnBZGyC0z8HkcLcjnlT6ZXB5GG5NDjWSaW7t3FNTt8cUCAEeo+dJfK6tatFjeqvRabbIycilODIW7Lhc/N5NusjlIZ7yEgZo88DbW7BHuQPaONa0PzBlwrgh0zag/9fTIB6tBVxOCufFzULc5cYRisKkbl7sBfP5jfCrm+I5Blxmh5Au+yJ+v/JfkelMHhwPiJMT1ZgnnxSb5j8UTj+uN3EmrnIpzTCs512CdbQ/LBZK0oOaGDFduU5zrJ8xUucFwi9PoKsyXi+5bGBWHbN0XF3NfD5NnR3Vq8nmJrxvc9pQS2Jr4vNXut44EOOThtaUJp0iypOUT4XgMcXU8kT0Z8Ht1uU85TztQTvSXSGsyoKL4ezaVX+MqbYMkUNX16We7EqECqPoBVtvyjZL+yYGZOUxWoT2xJGuGlNGlcAlE8BZK78rX79wQOD4zay8ZAA1Q7QiFsxrbmbMkRkOZKU1JEDm84zE7dY4MUpZ09Wty16p7tU9ODgyWS4VAO/dqI3yMM2B2Ghiwxg35LkVyKoWoKpXLBD3jRKe0BgcCTKRB6kyAbjEs8pkYAhcOV+JdNAqdpGl3E9kHfYDaOMATe8/rI6o7oal5P5CB4Aak9hvFXgFsFkI2OyskxxK3NFpLCTaU/dhGhannmaAEuEpNObIyS1DOsGqKzm019HEB9oLg7VgVkaDJcj0lptKJZggV60cTLYwtsoUZYNm5wdW59WOEzqEQzwWYH27vFfi8xlLvGI4BY521H4jpgid04w2N9fhUJXSkYRT7zS9/JbRW08w2MF83lqH8zZk6Aom7KZ0tSWX5x7GHuO3wmZ/ebcSo83gIMshUXVUA8ZFNxgClyZkMQ2AO4PmRki3j+Fhig8jeDjDhwnSBcCcAO8GnAkc4MCUZFsRcCF79yh+Kg5y4t7MvDEeLmMmZupIvANF0ubmKjWvzdaPpFg86DmPPE6EbLv1bbxIfFRv40UisC2Pal+wyOUBcJYxQUxDKisB9TNwRrUveKeRw6eP2KXLRggLZ96o5n2Bh6k3hn5ewtPIm3WlPc2C37kcuRPPT2FsgxSG9gAGttOVctsWfhbiczEwITEBpkiODN3fQPdR/FcTaTuUrdnV4ias47NciMcoGBTPKCV8iHzS/gURnc9RAAV0pqy+fe8huy+kUZxWP/VmqfPcBQIXOcRT5CmOURqGdGiT85a8wsfi1uARsFvHPdH/F25frENzZ/MDg+n/gOqxeF/7GXgGoHcfcYE4ljwBnHclGIHmruc9OnSuvHZNToUQ2p14UBJ9B3Wa9/N5uAyrDZ/24BNybF6zKT9KEReM7wrl26IDJ4sF584+myj2zGWvzJQzt3uOM/EWxbTw+wqluDANb9k5I9c+8PyKTeGZ73oAnyYHwYNhAZ4kQJFSSUsz6O9ojs9xjt/T4xQfn3jjbhf+8Ol96QFvM+mNaEzu5rs+KqMQv8on+cQtaRA+nxBKhBPzJSo5uEkPL8K8l+o6AhI976V7Aw3ByJAKF2W51PFlvbVDzbw8aO1uS0Ej8EQP6dP9fve1hFns+BvouFv7DWELp/zNgrON16rf7/vsK0oFqc5n1De+wDCEZzD1v4RasveGi/HYq5oni8s2qHIoVzLm3BxjB57CFn2NDY5Q8MvZy0b9FbCVipl4xZ7y9firNtpvUI0oQdn/SIoreI/oRT341ucXJaP9p/oD/Km/Ai4PkJc3IUTwhOMFjgrYhEIbNeHt0jtHaRXw9YDWvKkrwjyvz7QnznWFXjc300NgodCYc+Taly8jYKVMA5dUHK/iCBa0AxVWZMaZPBXlUe/x7+Jr3SYPzyQfYdGiWMRqd2uKrKEqNd307q9G3ZNTE65H7BBHgOTMyerkjFBcP01lFIjPMMGPIAmdAZLtFmYr5VkqejQASg/69CjN5c1XyZYxQJxsMlkf3jlJrZp8GTC/nJDdlrxRV2Uu1YeRnLLX8LzksNFJ9ncPm50H+NLutOg0Rmqz2WqwoIeXYvv7u3Mnswg4FKfhx7nXbtYpP1enAbz6r3bTFqUKEgPnuBsiHWx+BI4aOtdi4dbQIUvORMKgXI8GDe4YgUxFnRNDHVAhi9BNCnNbpNqttaHP5uJIKLpaHYo+5AFG9j1H+B62Os0VYQlW4YPZzcDqoqhfk62SfNzfRbJNEG1dSUryHGrjO4K7nzLh5v4zYEJnb91DgxTUnnDnc/wB9Hpwfz4nhQpc3kQsr0t4bdfQ0JmEZ1xFx2UO5qIrIdfzautRZV70/gEE/CbmP9yIAtRFN3SdNtzaxpqeOqi5VRN1tze3XVfDB9eLZFFXMXNqNraX9bRidhqsDtUza/YHxuwrNPM29aC/wlR4Y12yQ++Dq+xRgLpHwIUULmiMr9wKLkU3JPDqPEzZDdeCIi+M2h5M2EK9Sm9EyKlzNDBAr01SseP91tQfXASws7nWF3qcWdiWoxSL3c8CHWDk0s+897LE1iwbCc4ddbfQYSPmmIRf0bm/xrLoJs0wEiUuT79KxS5vY2MBhC6OldTU7WbsLmRGxUGuVjSb4pWQOxZLzc5TxeZzIx6cSnWVSICqfi2mmcw4YHQ+xi14/OalsllAG7CUx6TTPcJRiA8Kwdv9pr4GuclZ6PqMjq+ZHcdysoNUx2sAsSiOwgFNOvbMsjwxxgWY9/CFLul21CN294lYA8UXqkUJsFvqs/bPbWYShjDS/EwEt4PROyLIjneQc4AUkJUdjtZxVVAhM7Fr98JaiHzu1FERPAQY4heCwGJWDMbALVIw9dIPYS8maAXqRC7FuuFFPpDXAH40ymXBcFALOG7IWOoZ1IgFlQFxceJl79GxYd6KSXlTLAl00zMgps8DK1CTNCI1THeZx2QkvQIKp5q3c6by1giY4PUV+JWEZgVY7bvSvvJdatlXCohBh/wp7mEJBiak8I+32fGhG1QpQ8QCUvorx6C6VWLnpku5iyx+FlyZ+c1m8dNtNQA/RU4YlU8nORYyqw3TX8LJcOAnQEeIaHVmkkzjY0btMXpahOlr2MqqWxvKuE9+1lWILD9/atR++hk2cCrkP2JgKozgpT/lAwoMXUiRSeYZJfHl80emD36y7EmVDjU3eH29NQ6urPnASJeZrOWL7puEJLsavsfy1nq4noG0WHqfeqfXl2fxxNn4HCThKMTzmj0BoEGbof8vijMyrgWqbBpE0/PpX/CUnG+wl6ll6SQdRZzOzsQBFqbpLEheBNfPH7ElGZ7AigcJ+SEqzxZcngXDYTBULonQaJJA/vUKx6iqcFGyO4Q5uXHsqexogWSko1my8rBlpCvvG2UfVWWP7LN1FmF1MCI5xhQ1fcUnMmEr+YKVBcNnUPAjmkWZzdjeHribxmFZPx5fTUNuK/0+vAzKcrwGfiKhbLBL1oXgGei4OMnQRt10KpHM0uwlsh/5xKNLtBk0UpPgfDbxsVqoNTfhSfA5HuSqvgiuK3sK36w+GkshvaGdSlegak3SQoNYM6zaMcJR1ceyJbUyGKBrZDHgXuxGUdT/8lpuJrWqanupywo1jGcmyJUO9Di+lDNamhH9lgcJTNYJlYCTsHzCXsh81ihOkvASqPUPaZDgSHSxGCD++sO753ZLTyb+eZoDKdheheIAnWkcPYmTd2oqsejyHPxUMsnTgMA1Ld26fgL44GSlncnzPqvY3SXZjK8FxFQGBB8LKKaA9sqWxPLoV7745IX1dBZmQR6CL8zd33uf9jkly0kAbmoqve5LplNiQrSiqfXZjjwFRTpdIAQRdy+foFevjzuPoyzMQjiXbTtR4YqS3EB83lkLRC404xQO6ofdNe7/WXsyrKj6z7VwtIbsJNl9Ql/Jl6XVr51Cym4uxe7fn2JB1n6yjoAFurtA5yva4xFHwNjvmTZ93fpTe2Gxzwoxc1WngvnZPkzEl6TmSejHg+GEo3+TEEsM/4YYNHjdRPflrtf0aCgbORMFfLqWqtN1o2Q8dFxZFCBe1dytf+pmNHdsWfmTWosqbrHdHMBpuohPT7fUbwXWkPGuLUrcfZsdusF+Y7RJOUjuQqmTLnLSGrkz/itO6tYkX/Tq5Ll5sZtoX+2JvkGvtcQwksIwblLuaqXMXd1S92ZLe2A2rbwlrNDhaIUOJ52ApZ2orNNFp2n/O3u5gh826Enr3pCCdYSiT4+v/EF2algHAvxGZr9k3OHqXr07RSPqxS0OTSp8tzkVKApdPAAqCPeVB2g75BH+kDQBEQtMbCrdrZBvx9RLOUfI+5iTSfAsyrMR4FrhJOrwyuHiCHSf9Cqq7JsR/ZfXhVpdS/KbOYtexXRMGdO/iYn+lKMTzZl/0FS7RH6unS2H69wCViNGtdp/CqI3JYHIVY3OV0o6JWfbZUosoFygYHe4coASGbIIGGdUmLYPfflkMxB5wWHiVtA2ufJFAifYInGVShASjSK9TBnp0dGO4Hulk2U1aR3FbClQWIdvn19KV50+gfdM3G5ZpbhNqiEBpNWxHEUFrrrLD9aNXKVb60R6wMAca8M44B4vxv7ngGgS5WGLF97Q9l0hLFH0CP2qXqK1LbDCihhNP4a+5DfocqEh+2EyIigOg9KOI1yeBwvYhxic5QnssNLOGh6sgytsEskM7LdkZQAtqOmDmSifQYE6rK5wG1HqxpOUkfMPwL7j2aUfvQO0gxRiB6B3ADWgaBWeF4DO0vyWeFayS29ju23SR22lVHu6l5Iev4AuOMih9VtsxmEfV+b0yZlOGXH0yDlFB9EN1tJBkBR2PAmd1QGbMAXm4wiCbtHCz75EGNAHKVGNYS0MoXvsHppIHVruOGYCLzYQm5eYC6BFFxUzrwChTLIDnIjwvJTkN9S3ELV4HHFYeENkqcx1LDKhIAHoZlaQ28rGMFwu9EFt13KpyeZmaSt2JqOd1zNgExNnWZVsO9+2lrjYzen04yDJwpGIEIDNlSJJnf+w2Wn0881oGY5S9Sr6zVR5CiIedLppdI6+KPyDfUryDRYkQfbwCp+ZFEEVvhQqFmKkfIUiuXKGVI7SCSpIouzqC58r1r2Yr7Diy6RXtDil0vFS2f2t9bn2ui3LitFOSlYxL0KrBp9i3mWStj6PZC0vOJLlQrcc/FnZVMfX80TGlhT5C8XSPDmzv2MvsinHhkoL1QnqUp4y9ukaJ4998g7Kz7VIHGth7lhL9anm4wl8kxSpnvSw2drrKN9T/a4M22fdcSEnwTtvw6FS22lpfwx2jrAkR6yeQmtlEnvm5dGPpyccLejvpAq8banmd0G2XVUVUNu5SuF5uUD1u/pYWmNVV0szl/a4TLL7Lf0sqyfXu7Isy2dRiZPtfVT8jtUUL2iL+fIt5WTT+WaMT9hCKVrKVVGK/JWgO9eATK7ovvxcsmYkI//GdaKyxbWh5NKz1hLAF6kW9al8GFaW4gFQKsOvHhkfyxbeeh6P/eQYlWSW1eTWlt8E5BF/IVvpjMhLg29ZAVk2twIyuXRH3HojQR0pZ29vLXv7RQacERrTV12tl1TgLkP1ufyl81y4GMkRsfnPisorfDEOVxsB5CQMSyYyf7z33QopRX/JqItX1aa44MDbWYIO7auc7zpN7KqqjhE71y0nnnGLVErE9eWMbG1tVRetPNGMPLIjhohWVJ1x4ahJjEgZZEGEdrjdaZWowoRaraZMTmcr2hQFAVuX/hSJNHIqH2hiLGNn8fC6kyBN9iYVZqIuj4mqxG0ENxbNf8fOJ6THY12scB2Xhr6OkJO2vu5gNExyuAez1mzdp2eycqzV0FTOqRojl6/QEEM9xIgPsfzaZOGylyRZoBAy4kok1P5pi9oapWx3JydXVJpg5a2a3o1vacVmqzrq1oi3IdajqpUlqg8NXLnl2hOZ4b+4vJcV3Honr1TRRH0kfs1128BtHruT18QwbxlNXYwVay9w2Z0K/Q0CudtrE6x1J6fpcYfxFjjnb1nioj5JVq5MQqt+67Iu45c7t6ui9DD8TGl3V51SweJ2qvRZTCio0GipzGKL7e272sbtG9NgjDFWwLZXuIvPcc9cKaFi9aSYuzqI4nOqag3qWnv+SF9rb9zeU5Nn1UBlole8WdxWntGrwQ1vsSlzS11Z3CGzb6vR5jJjcNvYWohaiMm19BYJup+TMGRC8hAbmH9hGE0rRaSe37d7FLvu6lvC5rY7SzWavmcjLOeZO6voSX1P82VMcada5+qHjFSxw50q7a1qQLrD0Wrxz51SXTC8SVoRfytuuJPTHfshfZX8b8dWQvue6bb43k6JJtsP6XgJx9pZqh1n4+sq/bgf0jfJ0nZsRbvvnVSDaezcrKiwZ456qcqegEaJxZ8Ezq1l8uSfoeJ3m0Y8Vzu6HSsW2NlOld4gMF2v0yoeeOkRudqBbJzqnYo7fGOqyy7wS5WqSqsCbviw/Jgvr9zt3CW34WJibyVsVsoUd5ZqW/6Yg8lgfTtLVDd7fRU3JfOSbqZ9PWc1jJtSWZKf9j10VMS4QzUVFkYrBpWplH8bI7hY5DX/iENFt0mSNy1jd1k15YQeY7nZT+pFPOpOuh/Vwq6uMbM8LKQm4KeowBWPRmmQsaJiol0srZE8wSX2naVC9Uuab6aLLD4VujI6gKWxunldwGTrLERDxo5hDEZB1tGo69CWpW5Juzdg5gHStT0PvHdFbVhMK7rl8mhpQc6mLBCxQZMtHst0EkdWOBdDiqObGgAj+hTDoYWDjpF0AgsWR76ZdOynM4AKM1OchmhqZ6YZ5xeJKgIWkT7p1owLjiOvuddgOCieoH0e85SjDLDr2SwLcspmsBGBrPfXeKm1OFmzckvl3IgHTYzXzgKKDzQJgSdAzeOByXCjkmvktRoPVEdURQtJ3itRY1E8I1Q/CEQSpDLQKjgvJ0O5YsV92rbLwr5erNkZVPEwjFCPrmMlGpMp0o2cq3WrmHhzgZwiQuxw4fYVIGAqLMPnOByuEduLKfYivKC4zVIJWikh4fRiM1oPY0sH5aFq+DQAgaK1ZST/ZzRvjNZUFcyNSO0RYNsBzi+nt4I41JIMT/wku7ajQ73GGAYY8+gyiMgoubti6FsZSgpWcDKYTfwseJ9g7MXEVhgW/bpwTkv1CR20tzR0VYH54jEjjShkooq8TrswXbP0iCCLgaEEQhI32ssycitbJzuMShURdwFJiS+BbZCIEuQluotSHa+1s4O6i0UDgvLC27pae/ckqCKhlRojsvEU+ldcpxEtANU5YUAOxbAq3y2op8adHxnRoqISFTChCJlfbzw++lK9cqy6QlqVpGNXVPjMa/7BclRoxBUiWnPoq9AJVBIQqRPY1d6dpFMAY7pQX0YGP7MVxRI5HrL+u1YjUiqjIaqMpmg0Qmg7T6tJm0xDc7NyLF98PgoqP1w7u6ahnMOZEq1xdTUMFm+YJBR13ZD11OHbcnqUqgqt8oznBgVJxfU1NrWa0Uu0zec9SuyiWxuG+p9Xtt9gY3rF7cWDLUj1uM3Ndd/lWCJiqRoZl84fpnmVwWDYcSJb2xCWI0SX/AXlQvL6pb980FECbb3CXqMP04YxLAxMYn5v8u/NfnHhAow2cw6oF36GesLMNTIVA40UrSAouncn/UWzopwuI0yjUOvB2qtgjRuz8gNmjcfKVeEA44JuM9d9j8V+FTcVB3FV5bY1TZjK6PKjGX7ekJXFB8qI2xZAO5VbBOoKSBotLJ6Qrv0LdrotO+PB9G5DIs+jNBhgpZhJwzV661ABdfFTyfy7AH0fptMgATIQe2t25RUPF7xajzY3e8V9w/Jbpq9jDxdPsKpRibDFP2h0FbySocFVuBwkTa0y8TSnIGRGA+soATUPa7lRC0hT6nbFsdJmNzfTLWpKl0PHCVdvRsAc7Ddu6ZWU+HZUN5br+OUjNwKkIrok4M+CaMjR7Bmqq5MJ4howTbAu0Zo/y8Yw718hCWm6tS/jEDDum2kQnTw92for1bhYmNkhsRWm/FJmaDk80Xc/eZ8m3RwvBmjX0u7dx6Rsv3I7LkoSLROW0nvCw+bPjY7sntUe8X1US60ZtO8tu0k0g2iqS+YSslDGKc0c6TwJo9tUUWVA4pG+oDsP+jpXYtNUqt1n6C+lGIDUiMbdUcGuu7mP7b1t+bG1nf+401SxS9ut/MdWa7uTr+yP5W39YVdYQcLrUKWEHJSjU+Ut4+sKrgOAnz6BvAo3m74bTrVJlryu16IDcmKvfDAkys5ml/xOSOHIbqeNTiRtI9KcsUCStxXNE2+lpqZlR2ySs7MxtVoTZViJ0YGTUvlfUQMm2RqRtD1D5TmW/E/4V7AdH1iG9yuZW4+UzXohSnvRMJris7d/sLkxwFh9igD5HXbHWaVhcbbcIpk+V9k+JTIEfGXE+IQixicryIwpFHyLsrdby70krCo0NjzqrlxVIeI9D3nftbwnEUgYU1e0Hvwmc7Qy6rawJqjVLTpTkKWubDhoBAqvEribZoRlquxLo7zTDPUN5twOv15gmlGYrpCrae752nLLliu25U+nk2vH4CoGcQIn7jQmcRjgX/QknONd9SItKUfsWYABWAyMtQVHAElK8jdWNtVzbNZV3LOX3EKJU+5BQQ5ThA3shQUZMpeViLlKOeEKMJrP14MyHj2/3u583i4ILKxDaj4vSjR212/JsP5aNGgCRpUKZRE6V69Swzg3j73LUuX4/0o8rAUrgeDPPYNXZzQRAHoCXAPmJ+czFDCmJlX3NFWeINczDGrKjxnyGogu9QS3IsziAuEw8EafJDPDrttkIIjEBtAVNLwtDREich07nXOpcLCgJ2q8c4BS2iMqtoOdW3w19+WYLkTzKczKwwUVdi6els+HZFM+H6YJh05/IfOLvES6RmssaTS+yZHuekj8o5AAPmGCtAgNYSB3S/WXIr84Jki3pPcTEf+DpZZ/vLL66GaqC5hoOAzJdeXkiM+juAFTTnmdlKuDcmRiZ3Kqy6Ma6Q2q1TL4k0p/+9xvpPdcOepDoNJy4th7iyqnA++V47sEQNhNVCJSJpwBd1vc7briSmaG6EgYbtI8XAvrzzhzYuZLh4A+NIIVYmbEh56BDy/95CJI5vPCB9IyLEmf4qijc+m+VOJl2AmUFWW02FZ0CB0CDC3mRHxMDZeZqNi6FUQwokHwNPEvoSdiowfd11uEMh4FZ7NzDvWwCYItad3LAQH2KFHsfF6NefJFRgygZeahjpk+ClVOFJbyjonN7GSmT4OBwkEoy/anvEvYizFQgsK7DVCC9slDvhqFhOpPlyaG6sgWcsn4sRwYbSu5t9n8DDhcmr99r/2ApV6ub8QR2/ldSANy/xyY6cBgmgR8YhgAM/84M7K/8ifoC1Fnnnm+WD5uHj+fp/N5PJ/P4DTKtzuf5/qWSxjDRIaHgZd15BT4ZxgLN+MqgZazu5EEGrWc3cK8FeEE0B5KPGYY+pT2PNA8Yu3E1qCVfx8/joYOfBMAPPbk12kQXPBL2haPrTyGcY5VDAkLtqmO74BoC5PJHUw3dzJpMIlRkEVuSkQr9swFNF4lzn7rGLhGowv6fDPEi+RA6AtmCzFkn28FTtocmqgKp09oOBBVCdMFCAFWK09gicjDC6xqEgBj/zIeXDil/jm0SkSjK6Q2SiuiplkUEgJnfQN0RtmhSMQWO/I51xPhLRm/yGtfGJaBG9DtqM/9O5YUdyWf2OvDWdFQap87zVZXkM5hRv5PxduFE/ELQLob59drLgv1bSALD7xUz4B2Qi/DWYXuz/T88nVr3mBtDIzite7dC5hhR9GLcKH72qxCX8sC16KZnyawbthxjEQj249MvQzMsJAXlIadQgbdMKtHAlxe6FuTp/loNQGnkMznICtegqYZefuW9Um/LJQcGfrAgi1xVegp0+sJd2Xx8Pq9fy6YDtO3JhwEwNJ6Bxn3b5EpEBMBiQ0QiwDEgLqMLwOHG3BjAOsCCCijJpFDTzb0JJIHWpB3zgu4wIE+FDYHkt0wfCHALY6hh/ZJ5LU6Kh0GwmFoDSPUw4icpBcuG0No9F6IyD5qYowwkeVelvcNTgzJ4DHKA2zclPShMhg9cHKDYHOz4gP3wP1RXllxX9MCHVKRDR6N4++0u256fA96wdbjy2l2La4hvEbf2zATNhhmOZn4IRG5bxLhiysYknOPJmSv+siLqqRTrjMMvFLqtbCVkg+8yKnSwDnKE3vUaBtK35JnY+H8DScm/MHYS9LF6R+lXn2RLA68v1NrIphYe3LQ9CYnuzxGM5Ag8RoLi9wirkRIfXXNQvybq78jE28ZSKfoOa3g0bxjfxkIBW1Rgf3RR59Z5irlvqfXl+rzcxjkOSD06xNgMOh+vLwAN8oAtujarlnsATxbHXumq0DG7eYqV7qeSlxHVXje7TOHcTdXWER1s4No7WPqbJDIpJTLRf4wnmVrb05OFSOb63Beyv0N/c51BxpbG8X4Gft0G9grxEMEzQrDr9VyI1ACkJL9uQRWjEzVy1625bXiEPHzh1vI0VtT8KdhoSJWAqj+BfLfVLOUBtPL4k9rCnIduG3qF3JXVgEodjLwSkVbeGz/NyDuTvtp8V+Y1Fs2c8W6VyK2/z4AficGXAGl/pcw5P868Pvxe/v29VwsFgajeOfzuHLnLwXmVU9zeRwsX6KD/BJJZ11Z1VKlG8SuEnX7Wy4+T7U0rfcqZV9T9jpVTuB/X+Em16YvcuFUngiiSkmN1PWgb16pLjMmE+qCqhV+pWjLF7Gd0hgcuaZKQnHka7diZJiuMdH6h+dyjKAYTmnUEl2fVHqSRQ0VgfK7Lt9w15SrS2lHGl2hKZZsjBJ2D/Q85mYbWdvAB7ab5CqJJdbPMJJQYJQ19UZIZ4qzdHxShPst3T0WiKuZS//qUaDTxZY6Db/iPU3z54ZmYCOPmPdEMO81FYyNZQfL6sn5rvOvwsvZpdF3QB9SgSmF7MBrDaSja6k4gCs4zg8BZXaDQiIwDiVBUiRI8w9/pVuGCD1iv2GAK1zgP1Deqlbf8Nm3wlJl3k8p4EhaKlsPKoClWrZQpgxH9lRJY/gqogyli0orNOaEj/LKIZEBDdMtbo7IuHf5t7h3EdGGUF0SlpG4ZXJ162Glh3RnLOxkhQTjRnhQzXySnZE4L9gKor9nwUzGr/kgBDxS9qaEs5BRyRgXbgf7f5h0hqh7E1rBy+SeeGvqL1V2ZopOy0RfuKCOS+gSRgK7SArqMkNQF7kmca36mhOv6fCtGY/7vuvCYs7n2b6KAY7Bz+TwE/sanReoGj+7GYfn41/gFEte+clFB8NhoTMx2B9yHOjkW9tdhFvTcBq8B0CanWN1ltx0Ay9NuXSAbiEpkI+QnS6kFO4t1u+T0CcjQIpRg3kGf5ZNslprX4Y8JnVvgBc98gyNsdHmiRz5isnEmhsYf9lYJh5KHtvtrscAvLP/n703bW/byBJGv99fQfHtKEQEydzFxZDGmxx3YsfxkqSjURIQLEpoU4ACgLYVifPb7zmndqBA0U66+5373J6JRQCFQtWpqrMvdyhXc1O5aq1Z6LLEY/r3aaHsT6FUvNbAWx+IH43EzMKoZiU/F2MULFAmhyeSNcMg83T5HuZ8UFywpNUy6uiJTh9dr40c2605VRvbhCUlC/BTjlqt1o1slWYTV0U2g/ryhYOVQGyA8Kk8o2I5GuPWdPnYJCeVTh1Psdu15/8tD27+iK8mFucCGOcn4H7gI+jLsJ+FH5regR6A/zj3fCxct+kt+42XVLo8DG4A1gqCE1qu4Ij5243ABIL/drsxWO98hHdm8K2u/RLup/VUba8ilN6LeFYd5cWpbFd8jjt52PeUYd28C6cOfoMYQ9na0VZyP+h3x/3x8LA7HnjUGFv2utCyjQjYuLHXh4+bNqIkUJ1N7VdloqGjI9Gi16V6bKXuZLNd0coYiqc2bxZ+Cv/6c5mFTcIt6hjdKeOZ7onfzdBRu3UjHCgA4aDIp/hV9CHGJeogEt3d7eIfr9aF8vWTZy8fN0RXBuHG45GEVTdH5ncD6hdt3+ZnA6zVsJ2fYESBri6nP7tH442LVfIOUQoyzfVOgkwC0XQyNDj/barmlX0DHSx7p+In2P1TfoK4BvWegd1qnnknFOtkCxumtRKIBeG6VgTvaoU/PF3lFbDkGIe4Up7W8R1yiZ3F3p67Y6KOWVW959Roz7zJdp8/8ypvik0l7khvE0luZ8s0ohFMEh/Th+CveB08QtsvD6ZVoWNxbSKcXHDZ6JKP8kRTRlY72WvoNWrlHrmu6OAhz+868/WUtxHzrVz35NlZ3SD88D8y75U3AP90HHJbUFM8aAJ4cguLy1qU/0x4IY0y+Ludjt9tnyHXZ2ZVyzHuVmVlf8Na2o+843/TCj30o9EvhH56JtQ15SH+wAspROWwXxBBhCVyp60FX3uR7RWkVT0Qy/ypq5nA3EV0qRohFsmMcSVjtZKxCqsH/hMLuldcfCUGK62siw44x6QEQIqsLi2jgAAuYyzsw+WNHortrRbndw7guAxgvkaPW99gKuL9bhu57cet1G/zi4tAsqZY0/f0batmqVdI2t+2Iu9Msq6ieibH5k73Qr/sUfg8neuIsjnjlNeIfbaHju4lCxjryg/3ugilx60FDRtrh34AFOILQfbC8yh2XJnPcTWzA/LZe5tg8AzW0IowqIQ3OMbKfBNT3F/btVY2Cf1ZiA5wJPRTGF17vbYFAVxH4SYnJdQ4YKZ3ThICNTO9RH0YUIwSYtWkXa9yJo0BvLWT1+44w9PRCMV8HIPsZSPyHDeS2ne424/JJ+hbOnWTNmwhhVwcT1foSYECnYmr9obeXgobLD/GpNsLwjm0sA9XiwUQrE5v78Lzl2VchGs8wCfXlSeefy5DmcIfYvYB71xV3x/4Izi+yIa2TjvjbtVP2deAZxUyVwZNaVZnwDITbpj7D/wPQdufBRXhzn8H95/wGIhYEilJmAp+csvf9fyb+L0AKGoiqkiaAKODVT9mLSu8yMdkI0R2Y7+gekhBbrqkAOs4N+/gNRYvWcKzuawlP/L8BzaI5wczWi5ogwVdv+P5QvjFtyK1CXmcIDcSvxeb7L30eapOFOULcdqeoV6Qu2gKzRJKPTQ81E4YJxokGcsX5U0WJjm6z0nlQ0Vsf3FAyYiy+YcQdexJtMowl9h1y/vKvVd9JBMT4E61a830ssV1QVQAIUG8UxAHgNeGtiRDuvkcQ2BRJWO5jlrqCc7IrfZSrxxDr0QCI8JCjmM/lbRr4V+SfsMuLWe0A3JxGcw54YcfB/kyjkxtFUN/ovujKdvb8y5P9arvsbNfgit0XUac8gHd5fmj4xaGdOYX8YIy+ibB+9PiDLDbpb/EiDiuWeJZGBBdP9GOSfvpXoSVT8LWOR5n/516O4O3r2vejgBPYGW+d2ZHcMRmkuigUsGTJEgLFKaHnfTNDZX7ov9k33CY8uSH4cVQeffB91uL29sncGvOcoybJP5id5d3NvMXnvqKVAJyZ7z4GCb5wDhD/t7eB2/CZ06/K06FYqAVCMinpsuh3Gd/TkIOt5CQKxRmk6TZ+TQx8w1dH7Dw42ZhM37/F4ua9QXap0J+L+oFSSU9Yn6rfTWcBmo3DWHSUswfSIvlv1d2VBjkscgSYFMx0ncKADsKzR9I2vPJIua/TaKM39dJhRWB4U4urp7frggHQBc0w1crh7qlPL4mFl2/e3XmmEthS3FQ5VZ1yqhby4qxiupNt0ATm5w1ttNNqR5K8Ybq/g/1r9SU/d0Y5aqG57zpekVD7Wa9WS0oWvKuOAqeFD5mGru+TFf5Kwa7Igb5A6tQaneVxHd8fxKv7RiclHj8HtcxDjfrGF9+8+T1N4aOUaZmM5SKQ6FUdAA6O+Y+6FogcUNctXOWI/R8e22z41ewG+PlPAI+rCWSt4kUN75z0QptGfXthfPdSxb7+X8q8phDfFOw8Z2Rwaicl+iqvCSiidTCZ/udaf1JKAXmJhSXm7hPlUovaSyVESns6t+bfOILdpJJI9TY3B7W5hBt9gL3l6qRxxtSHFmB2/oo/4kyxZO7Shjz43YTTerK5q6n1TK3y/PwMlx+diXjqINZTbr1n1y7ChdffHZFYDIRJjqZBt8C1pv+zQ8wpkdY77fy7Y811X4/WsV+XyTblPrVNX6nJsJ8m2i85xwdAwp9iT7UKlfuJIbh5neVAta5tRoa4W9bFtjcu8qxpLppSddTgpZIN3V3a4Chh7TCqX52Ic43gk14o30VS+fl4JHhpqIyyVtlapxN65RR0ZKFGXrZNdQXTTXop6UJ2BTob9VpcSCn4401hJ3oTGaLcWPUcq1hJwpVSQPKX8W6WRPn69smFHDlQfDvqu1ssrjuRAQlXtd0QZN7R3Vet6vRFa28KY/rNuWEGLAkGFhpXmpqH5sqkG4bIegukRwHUdiyZRE/K/OANczyy4RwTil9WuwnDtFD2wQ+LefeY6bwCXn9mI5dx5Wh162oC5zWXe9fBFyhjEw2YL+NdXRtuPsJ5he+MTjl3Mkph2uLmnNdu3T7/XOUvJZMbySmwBqbMJNuX2isiM1H5oNcVj16dMGid/nq0iRXEud8gUlWQso9CAsXw59dzDNIvztnfspzIh3f1B4nA5bFeuJsh2GMVjsj0hEYF3KD04qU3dRJUIIgcd23Wos5ldpKSi54KGMgL6DVEqiHWXPNNzv0zX4851bh8CGxxequ1JPesM5pAH3HqH6Qnqi/21vl26nJp7M7z5NeOun0jnP/iSxTBVz1C5+t787zdeXI/anZmrsQUIxh9y4GxC4c5kSN1RkLh+q7WwMcdFYnx6Zkx+Gk7qGfW0blumafY2tel/UOueFCGIX/YZRV0txZSbhLyYzp7JyeTahYWuKX8ZUR85wY+OrMm37OVm4kn79Lufpq9Yl+YDWKKx3SoFQIpHsT3mLHw0l/K83SEyUqbFZLbaM+lxwX3vfrahV69XrzvPuuqmbfVnXSr6hOBn+xMuX1ZmWKIy00RjE68qzpipLSh8uGZE3SNupQV1bU+hkFvG/jFleryDsOxYSurlAub6lVP3drgEu6jsDQzq9L3aKLubbVVVT3rqFts0kzrxZrBllFUDODYtTX65n8u78/5cmdrPgGBLjhfFWnWkt0dEkc9PaSPQFU5Z8fbIH2bNNF7DOXpQLd1LJ60wTJy4OK5PPpn3d9fOOnJ63P+Qp2eVaqQiv7xJPk7LLq4mdkzKiKSDqMKQusMr+bNsPx3U3qSfwG18CslBEcN9hVls5XEYMuYLiSpak5yaz+JPtFxcEO/VBWInFTNdvhpsm5l99RK6bGLSQveYSRvQfEqlDaAcn3YlqmZ9IULZevJKepzSd2ep1mqJxQ8HcMIqpKfRWnwI1cnUt3hTnaK7jNRIGdehT4r+MDteLbYgYrVsR/+8mYbkMFNOfwIm7J2ih4Ts6xAA7I8K/DZSFNz3/FUTMpiR6bJOQGCE+S+nWqpb01J9YyvTJNa6emw9H/vrNc1mWF8k4ZcuWzbJgHtiQijlWonsUNnsGIEZjLM1jy9RefYpYusfKqDEdR4eqLg/dDDOXWDL2usFxOj14OaC7bnrk6yzQhWynKf+gFokT7wmnAfqeSLltJsgH5ksVU50IyN+VF6CtLdOaLscPp06n8Y98cHewU+s4k9I1RTNJ1wHT5IQkcOP0KHLC3janHfmFPGvC5mEAIv8wJpn7hiOKWpreqtEEl9Kqlb3YK2DbodCdSAP4weJIUcRGz3JYymq+50EAllq5EusD3gwYTrVGymMc59jSfNrhWJmn8BjBdxOd1n/gNiBvVyZIVJco1eW9vB5U7Vf50qwre2R4W7cGyuZUAeqO8oCXjYGOJgrHTSWGvebL+lxo+Xc/pwedaGbcwgiaGEZSmnNlTviHHDDRCVlVq8zz8FwzNHFOp4LG7eVxunm8z8fyuiV/BxH8HDHAOJ/8azZrrP2N1/tcCQc0q3mZW5zCra+An3EZtc1ERF7CCj54bgT3/W7Qq/6VbLI3nMKrv3ZuMzWFE37LzMLqujAt9PipD88nA8iLEchek44xW2XsG/ZDWjPdUy3d+9+wxITzjqyqNw6dNFdsv2aJ4CUNL/F7P+6zJWz4Gf2Y1nBuK6HlibR+nqX/zwP1384W46d5T8xp9JZujwvJznRtqnRrI7cG1KjUTeUCw/6ucFkKXr4KIHh46CtEBGIHy0F+9bwO9b+lfY+ve3ta3tfe4vcn5zYburhGFCXrbzhgvS0bpu98PcY65UUOxypYhTS18K6n95dWqYIZN80Eyl75p2fqTlJfvrDqPturSlZuV3V0G0HApEEr3SoGcO5wCjBwzWpSRTgGhq5ACh5UNRZPVYK4yg4Uu0qmdIOo8CqyylgYzS5+ih8ovB1ch6PTHe5iglaHPWn/SnW5vuiCLRc1QUY97hhWShA2Oze0MP1jK6JEoUOYoZCTgv9bOjNZj4oQF17tpl92onOI1G1K6fr+rOMoasq1uYbjkLVyeeG0fveZkttm+W13vMLng7tZ+pdt/r9NF1wFvXQuKVsk4uKHoqUMNVxGmHJGLKDOzv2jOd3yqg1UH1k4viXL+Wvm41Nr0qTfLp3/NPrZk1S2Hz+0aRvAakKq5x/Jy1lwpYRmuH7u7jphN90FklVtU7UsJ+8+SRWos5s16ani7GNUZbGchw7nMwgMmMjpILA84cfNKoahjLIhX5FbB+YdxwTU4LdtvVbzMaZegUYHzuaZTMPc1ANgot4BzUYAIKo98644NtqD6TMx88eeCe5bbmT1rMhK6fPbvjLyRhsOyyakcHmI/3xDhveMO2BWZbkohruKujL2x3lBFR02FpIyW1iHerkCPUii1YdzeQz8efQ2cMtwRiGFToEnuL0JdINadvkBW3y2Fb5i2C5nMQA2Rx/GHdnB9WTuIYewqPly0SfzQmIZX0cmVgvmlAu46VKmst9fFvaaa3LY6jtIlU9Jr/FnVdfF33Oqu6/8V6i4BsfMtwOQopG4fw1A+zIFtrBjrKdBU23+nRlb/os4uPSV7csqjeEvfkOydSXxew8PkvOx+TzZWj1f/ot/rLUsQGB8zqhEwVZex1AgrByiLumI/cxrTm7RMt6z3PG8Ds4hFTkTVZbkqOzstBiyuGaZ/HnrCEckYNtauvDYSd1GyJlUkgPw89TCys7WnztDVp52hXOp+N+qz9VlSvOJzjIGOw6VVwu+J2yXkLU8A73IRUQSj5JRidcsFNPRBMQmF6eBp3EeJ7Xk6Z1miXqhVDhuMsUVxeXFyZeuf2hOpVSDDbb+utLh4mRpNRfkeEDaVHUo8v73tDvqum73yTZljXgFQDMvR1PRREc08x0Az5exSiFZl15SCtMa1rimZ6ZrSPE9W+/PV5eV10xjPAXIlwlfRtFuWRqpnZc956mxt7RD3/Ku68351obCQdc6wF7WRf+ij6eaB+ICH0N2prE5lEMJJxvayQQWMsvzK+XkHiv56zv2700FXC3dvpqHRKwfXlvtp67VTjiqlMkk2rEV5o6mouEywQdPFN8bhNwYkw0lNLLDTRn/W6kHh5oQqLrH0Qo7u7BH6O+UWIh2C03VHcOHG51S0SfWRKc+iE7Ur80zZTZFVJ2QEqGHWOou7BDA2IvEuViSU9dp13lBpZzERHSZ7/L6iXmEuBQueXUW27W/TH8KHaLp6/vJZLuVPG6tmVlZPViqiJYsh3dn1ukq4nSKgUd/btdu8DXoZAQH3i2da9sMcuMWmEp1ib2l1VoZMxp9H1pkReqNPvxtbm23pbE8tsJlOag4sLuoWKTcUcYPKv1gZiPQHDVy9U8LVqkOsgMeRh+e37jZFluieLmFT0aCpiqie726SeQoXPMYxtjDBcAnmrQouqVNCmhscOh64yIBDAVk+2YY+0qgvZDbx/NIYhxWg2Z/SARrlntzBU4VbubjTkd8xMCO0FKnelbVf9q65Qspk25Y7wH2WFLUTS7FWv+TnNR25vd2wsbz1ZfiO8Xe1K3Rlia0ZyhToGOP30lzIFiaQBdwv2An30DdxqW6OVrA9b7g7UrLymeGepGU3zdkeROYFTjMwQFBiiAF5lJlgw9cMTn6OmsVNPLCD1/Xcbl8Ssyr4yoqPiu5bgK6SKm15CJeUVqahxHnur7BTcll70EjSZJ9hJYQGlmy9usjQbAUdZEBKMfUNmRNtu9FBU7N427iDAXbe6pxP74RzjTanhK95nkfDS19y4XpNe4YQU9R40Cszo8XBTatLXcZObtau8p6y9seFTEFvVxRTSp25K/QPZiNZilLYLsUF5NU96RdaBxSXgOaH2vetyilTIpIJ/BtXfOIiR3ObNExcrIAYXpm5ONNWBXXSZZVIeViUu7PJ/xkD8yPhvFZzkCu8u1roT4U2R8WlP4Uzf0t1Qj8k5SWIXfTjNPOdJobM09lwlGGl5GBdh094JstNTFwdZtE217nEQxPTytl43f2mAQiD578hA3NTc4yfjL3URw6EF0Om5P26Q8O5wP5OhV9zCIViCA6m8VgyyirPk0BVhApxhKaeubEi77IwQd6bRViXpfiQ7mNevAauWNObyDrSdi86jVS1B4SkVC0RjAGjQsPnjwcCFlR2IfsTKCJxowgnZ+xymxX+7dLftPSdzJCSZOTGp2KJpBZLxKpAg+WV/q7CSLy38+NpLJGVqiE80CvK06+fa4GPlHmiwoi9b58lEdZGjwph+ZcklIqIq1emsqyC7VWrbAxl0Pl1k8GJM1vubWu5yYkoYk74XRY+08UDO/K2mxsGNSr51xZ8mUvwjV2Cr0OQZVap9k2ialXp0LmDQ7S0myXdpUu9WeHlBIZ9Hy7jeUhS8p/m1oTJSiE5A1PaNEp2zPUmVD9FrvXdThwuTksAmgHc1g6uUAwuTmi2TcmtSt5OpTgY1qRKD2tSk6A7GEgHG72DNneg3dpseP72iBMmOUTpCERuOcDgN75kUfQl9xGib1JKv4PGU9k+pD2uWutxfUn6FNgwv0lbYknVU3Gx5SvzyqX/cetvXL7jDr1aZ+0SqaREVi84gpDGc5Xh6chbju1wADz+k1DkwbypNjhlZyI9rC3BlRutVUqbGrW/rXb0KumS5yoeGpBG7od+6ok8sOdp0iUVtdB37JSztxP9fEDtiHTK4nV4fpRxmBvQ+Tlr5vHl1ZKZnVKMs6vf19RU9Sv9QRpik1W6t9P8RiSkJJhuWxItI+Ql8yOYJs/gzN3HseK3VKOtVLF0NxddVtQwBN2ZpwsoVwJHVuXAkQtkmLld6sGWlspnj10mSv4kaDbNKsTiAhNHLtVVlALGTQq4dmTU4/RYZPwli6OHWWixO1h38z4vWYQPqXvx9An+fjCf83pp/BE1El8tdyJuV4gfIT/0Lcwa3KsWeIGmHQr0IJyKowXQi8/RBMgslaSyLfPRS50hH7hf6CGJJ7+1AC/Ju2vvN2wj5iZb3McWdG99RM8F2LODf6Zx0mo2mnBzbZrR5HheUBmaOXv75mQkyiFIvd4R1RV6Sz1969BFvxVQ4PZW3PBFmjaWaXLeNCKlg6N7v5z+8t/5f53t/Zf4+7d7BwXLC+5wkR2Iityt5v0mejDA58O8eCZvHvGTuY+pWOPdXfqb7+7mR7FmQCmBCh9GK97r+FyHTi6zN8ZOY1MrGYt4AeRE7wB+XrZ4Amc1nBYNp7CH48FwaAyJOZbkuGXt4cLoP6EByS/oU1BYY0hkC2k04m3KR8Pj3GIjgVUS7SWB5XPMqh+qHjBBcuQmqeZsBRlE7gmjZdUq3kCbuOxHah85LhDY44O2al9tbdV2eYbUGrZljaDL7Z2kDN+oWWjV/2al7LCMZ+L+Z+50XCq55KzD7FKmh7Bd1kQ7KhXfohzi1Uz+L3L8IRJ5KuOXdrel7A74AV3g1ZCEYMXdmgf0OwR4Y8wN7DTyLc1rpnEZXonRAd+wYhk19qoU+V1oFDMTdYo+YCr3OS2PdlO3S35mltNfNUWYmQJL6DeyA81fYuTQw7jAFFHEiek2d/hql0b/xDH6q3/76H3aAov4/HOn8d5gi/TZyLkhFZgk5V4T6VTpnWl0FLSn0f4+FQds7YRAAk+jM+nZdBSEynsc0IoQ4rEBbMd4wYMRkA0TmytHdSQ+N8TmFEQ25Ftk0XI0kYRXkiNPV8s58UULQLNccAKuWydLUjsbJHGjom3Mo6aRymmv6oOCfF+99W/w+tUyjFirGbGsIP4dsEzTb+Zsudhveur5vdZpuP/Hmdc6fbD/85l379xviYJqwRFWPm3uwWlMvwVkkT0KMYc7esipHRHqJD3PBPQV5D0jiMOODc1U6DJSDb3v3vJ9OJXGFyZBfx9pS3I/U5VvOuW1f+ioIHKznsbIzAfomTgD6Cpylwc3CpJY3nFiwBlpELz0ENrDtltPOXLBtP5w92QZnufB6Rv1mx6iT+iZj/RmBqIX5sEXfQlG9puwFfunZyDabPis8U04WXTynOgLEOCkZixCT/YIqNoqERqa2+rz14Bh0SwMn4FHT6yo26M2pTuu3A8cbX1q9wL9u+gBw+I/emtYU0dfy82zKq/o6/J+AlYEOop1wmebYQ+DWFso0CFex5CnpZqSWLiHcdzOa2nwyobydOOBAvHxMsyuX8NpUauJoeKnBQ7Bq/lSfnt7ihk9/IhG/Ty8IpwjmDKUm1NP3yjwhlmUlBloFKdGjltUlYX5Ed4BbHIc4fDgx15n0pEaCkHvV0ERHLVJC8fR2+0tb1141k1ULeT+RdASBUTwFfgO+u3IZLDKSk/CDznotiIuGcPsQcoFsZko44oqQQAdz4pWSwDyBMO/90+weKnnnbYVf0/3jwL4k3vHbJLzRHkAqNdYeKYSoOjX6DR8R9iZX4k4O/MIYoZfqqfZYzu+d0NcL4+U3BiuKCb3E1afnX5qWJx4+QGuaF0uLx6bxpbL+ApZxZzzLcJqgAFppl6r4pqPUUGrVoicPAA+5PAXYg0gVbni4VQxaBe6Mi6toXjjuJiwtXS6wB6Pw8lFq3JuvykpJ/DQUjXciATWzFAEWvMUqimcHdcehA1lbUZSdyBMs9kmfaHg6aThwNIbKjd3OCe46V7kcpa2cLrCaKeVK4OwwfBAgwvz5AsMA0gLp44Tj7CTLPzwIi0IYwKqPjg4ADrBW64I9aObIbROqXUZko8UJDUOBPTXIq/NM5Jy4K/MZbUZxTXMItDIzXKMPW8lIPNjSSxp70RFAXXLOXPttWvKQhUVubA9SP8FZl9jFQzRK/fnwRveBG8ErLKBHpc3kJp8Ckc1ABzLlFFV6w6q00/qpi88VlGPZPH1Yl5ovTWZfcXG7JwSV5anyUmavWLvU05hESu+YgVC069t8BqFsxwzItS04TKiUKecgcgdLVdzhpoZR2sk595UkivBieYcaDxxZ+jDiUuBEEkPKnNKa0k2cBn8+LiFAcHv03fklhiZMpkbIqgrVa/c3gLR99WlN4mksqStmUPB2XFX5anp21NmIdChMlCMH1IvHk+412G9r4oqEwLo7VhuEGAsJ517xmdf0meBEdQ4njuy8D/otIR/pQQSiL94X4okQkgJ1C98qCWXKqOkHI8cD48d9yaOSaHnvrIjBZYaTt8HEmpcTQrjwueiW8D/4IiJ82KEcwL+B9fN53DgdK/Joqg54WXnOTg0N6IENBIzXQYoSaaoBeZx4m3rQvOpdF+pQdnKsbvbFO/wyuv0HG7qdsZ92JJ6FYljd353UvcxT0Dn2AzEkz3WTOK4jiWochB2eJ9t6+FVsYh1MOc2sUci5lTlLKpB9ZUOgdPYojvkRyq5Yo2uYNc3aydiJzkRr92ZnBTpNJmS0AzMPemkGk2f4o+qxLc6xJqnu/nsdCvORCefwwB+Ks9Hhk8llQHtFYF8wjb1jXhgczYv0oSZ0fMLbII8DogHkwaSqHjOMjI/IwMkM/S4Ov5Nxf0bwwB0sNPSl5g12yHlah5VCeJ6nb7/y9epNqXO5nS9n5Zr4n/hcrgEfW+rV4Tsv3Edn6t1/L8BNP+r9pJyG259+tHCBRTwfSa8m3TG8x9h4lphnSMH9m/cLRu3y6uS9vhOVTByINVgeO6OmjEUxV5WZK+chPnMFvcS3etek9uYw4ypLQb0Bc1vH4ASHeiNlP2VJMPYV6jKoND6+8XBZZy8ev0AWUTb/QJu8mHmF0j/MjgjIeVIMd5YN7CT2on85hkk+c9TKtziBuAfIbfAYZ0IZs+egZku7m83xgKs+cS4g570HRF9rM0scpjhRVjC3pQsTX5hm8g3VnfmbY7ZxHIh19HBd7+tmlqdoIL8EcsKVXcbI4n5oxRQWlbzLFPCmdIX6odYDhLTGRTrIuUmt2/j3MzmwS1qUpY1S9vwaQqHH2vUKr5XRrO4hlBpVJ1epYljmpjVIVoCYi+N+U141ygtAHh6hi4w14/xDMbohP6GMeM77lXZBDB4S6Zfod6uJS20Mg+I+RyoyHs/Dm44ECYGQHwLFBMHdN5hacO1n0toxgqU8TZwdO/JT1AFkVsbyJfCXaqsT3vBSj69eO6FApLr49iBM5tKUurozQXln8q+zBsoJWJXUYi5JJfXKjUV9Y3mqciajlLb5YGhoNfEsKXsuuKHLpfNrQ/sjFsqxEptsMEYtjJf0sKJaWERewJJ8K3LCLTWo7D/ZKTy8mVt69XVXCanot3lywzHcf6K61Gqxo8Tbdly70E568c46/K0tPLIR4+rSex/xnZd1+M6X5rfpAcoKaX0xmSVCdnTQb8S98kKP/9k5Wv/xtBcUSILPwoK04DBhP00b6We0lxpJwNuGxE6VlKttarHKzKPV6FqKKsUzqUNm/pKwaXtX/wwKaWa0McemBvC3MUIaofzkT46IjyJ3hWhuGWFodFd3SnASr7aRKdM2lVDtvPz0jXW54W5PXSFt/bHg+XSxl2kr1N7pIR2/TiooQ8yB0st/ZLLaa5abK5aHBy1bnjyE0vb6dMMJhx0yUF1W8d853tmafKdDum8PXuylseOGaVenY4r0PlF6sKOgDVXydwsgYaA+teQKfKszpUbRRhsHv5+Zxqic0UonCvkoah56zSk2OS8fAYy4wzkcjMiBEumnwps6g5ALg9AUrvtcVFVoNLGbe/+rLnxhcjU1t2gDz/vSqJ9QQ/+DayGsBpw2xKVta6uBFa4rrGbWNYWtg0gC7REZHj0hdpYi5CKIBqjcRzeJobbVBq6iBAN3ByypojJJorImYSymxjRbJVvBfcRfPwG1RmTInBbcZL0Fd31uRfjJEPf3eBmbZnwNCXPP38lgRaHkmnU/PdWzHfoJOBcBlBeG/mdDislGNaYqSZaHeBogSvruP1aQA/gVlqVHYzUkbshNPkouCnlypM6uVKdoUCAZsY9bhwi279KnlND+DzxrTLgOsnsJCx9r04Qc4Cg9mN/VqT6l3C33F+ryt/i6Cc2DD6Zf6042VpxelXUnAT08cz9cRmN916sTQW+MIBaTzQ/4aExQCLjMokUUSMSuDEVJXLRSOrQpovQ37PKXgH6V/sq454DOnlwrAKfCtuM+ZdCTwRzkvH+L4CjRYx4DluJk99WweGRe1l1gloQvx8e55OwQs4NXraSvrC6xRVLWJOh1Lkk/GONS1ZcpPNJw8iuR3FdfPLcF4bM+UZKWv7ZTXoyMy8h2my3esl0WZe++AbqNXDgtCQC0vonfP1jc/Er5L+y5jVMi51SL67uFTOtHp2tSgvMqedwEyn5hCuEKj2Ha3oSjwEu7gYBA16pM92W2bL3dm5qQbZluf4UJ1XBvvl/jpcivsiNesNPIYp/EYNUAc3/DSzSNrmP9SF3t9YNbm9Rsj9tShf0pt+0cy7zG5aph98ys4XDHcOnr3lmB1qeGDmAYWtp382aQUObFqkbBHL59tOiYPwXfK9In9RSrSS/mm4S3vnuU9/xnRjWd6JQFZnzdXhzpbhNyjQKc0DHZElo4PvCx4o7zxnexyF3NqYU6mbuswW88V1IFh8q0OXt7u6gE1YevDDvHr8IJ9+FBNIiTlYi9yoG55cJAcnwXLuRC59lT741FbmQyeIkntXV6BBpLnDVKUuA5yi/U4LzxL6vgD2R8eKa8FQCuSlZDlrcCkAGeeNytSxiDGYVdRIqPQShVLLo8At/p5QgXZizG/gBOBxl051pyJpUb2oZMJOSXujzc6yEQoGVMnfX5t5yAkc84iX0RNTMSekzgoHgH4rdH1JIbyIWKTyw8KJaMqeWYOJ8+BJmlyah++GjMF9pm33pxTSPi/g9I8+OzLt5cUCo6DGbrc5bzcdZenVFRkpLaaO6yFVM9FXGIkb5FCi6lU+1aZyB0MUWJN5x5tKJcerhTTKXflI+tYFbJ2tPMvjEBhIlkrjPY8xKUX1a9xHcCZ/1osWDENTjWqjztg3B+RgBTVWoi6ZVuLu4uLvnZsCvVgrcbqZGT1tNVn/pc+e7aaxr+N+/Ww1R3iEWRiKteoGWFfXOgT1Azyvhlu1ekZoOTMhhJzov5zjikyz1MNURuoUy+pSyOpARRiN5ERnAeXaZH4LCgwRD8p3VHhgB1eS7Dwm0uoKDe/2Y5VEWX8G4LOYJ7SGmRGXHNYhkJnKWN+upmZ7CfK8uS0WGWSrQx76U/aD2XYwqWFPe8JoGQUG5Kyh6lq9cixeztlkxuarSygYLu0NeyEakohSi0CTEi2N8Y3ancpyeGau2U6K3VicqA6UgXZZJyByw+lo17FdvCh34qz/HX+TR/+U3jZ1Pb0nvFPFDEnmanBU/JaIgcVSueGp7C+uwaqlwMayKTGQQMVUOJC2BiGSoibgUKeLb8D2u9rIkcUMlgXLoK1S53WH+03Gs/APoNYBfQAaKzCC29UfskBzYE5iPHT5WmFoGLi3vs+o9XHB9UzkiWU2N2C/SH4UGR5yRdsQjD4jb28y1rzxPW40yHfGb6CS2pq4xMwXOXOuoMoeCKt4gxFPVCR7s9BHf1tJqjkZfxUxzFrsSdOpmQWUzTYGapVBNGOmpozsRJuqwE1eG7L+yh5tgkLbaNCFavQwzoLEn6wIuxdaEidIaxe412t39iBuUgCNmJHYsEZnSCDZtXSMEOzciyWTGPe630twroyERde2HxsHUtYxFDv7//1j+f+ZYfu84lXrj/UdOwPd//QkwKiB+1iHYbOzR+sSSRq6Wa+d2nT9p0DEOmGWcgBNZVdBbinmnpYUorjC2lJyTmy/1SXNZXBJ/i+XnDgEVY0ypa22RwWxzmFNBF1G2kx5Ki0mZf/eTMtw5tJM1Tcz0bblZ8yqXxe4uzaLYenTrejuRUcjESIeZbHNClKnLjx2WmwQTFiUuy40fBkOZ6VRjJpWi7w54bd607q3K2TMnMEMts1XnAOJoFjwPiwv0Eqdjznjq3kYWxPfz43iSSz2/LDUmAnXLaTf0Arh326edCMwDp3eazLv+eTtM5IKr6E2wkJdzEyAbLo6Hww5pNdp+VrCFQOAoezm1p+F9g8kX9qJwb6/q1UQthCPTjkoSZXJsOi+9SHYmW9Glun97azQUqc1US7rWT6y2KlWaai3umE9Lkfc29idlV3ERYv4o2FQs5xciw5vyNEuV74pyXBHrGWlk4/Lz8uu9hVK+F2IuyN1Q3rFJSA4xk9yvbo5o7dleVaSOsb3n8ttb9zwlJ4S9N2U0da1/IHp1FtXZVCzxBAuDQjje0QQDfQQFONG+zNktOzeFNJkzVz+Bo3d5GtTQ9jM9yIy7esuz8ezxflK+g40ke5eoyq2Y8iS9whp7tBipczGCEHd4VIZJaoAjuota0jazyKVKNXSHbf3TjOcmkbJM5pernDJ3E3fVKFJpXxfhbCILheADlNs82sZNL3oaTctiqvmupEQs9i1ZXkTcFPXSSBumGHIZkl/Uzo7+58qoIcZv1Lam9BpWpm7tJmBU71FqQ9NbPZMig8CdwvfIFiXJuJxssCzHwRFakrdi+xL/ND4T28a03OIWsqzZ8MEy1TFcB+1wCENfI2pMKK/tOEjEY0N/JRU5OrmfZL+lAYdyZ1pmG9lW3bBf0YE8nvDqUd7ntbgoCY6SA8tZ1JMVilW1M7UkhfJTAyCa1qJCeGO7AGNpZF2gcSj3NmzKf8PELPuUnFqieQG9laxohBrXJDfnVmKfnfLG1nJMJtlVoZ4X5C7RcS71jKkj96E2M8cq8aGWS5pvLmKKvg1NM4Thp99EpxHJGYZXV8vrGoDVOjMJ/xTGs5e2XFVdE0xAEfrfYmlXVH8mwubeqloQVY7f2DYhUqKIGpBu5Gec1hdlZOEcg8OOV5JvS7j1lavTecq4nxVhUEEttKoiVqqKPyfxGjFFn6T6cQGiqgMqIfRNdrJYxy1hhxXO3HDrFLxcLHi5TUw9l9pVVRcVdNUSSsbUOc5U8N7xWRD6qTGqB8sldpvf5Y1X6k8gTEcsXVnfr/i1RGk1kgM7eNBCSZYiQgLLGJnDGdYIXtsWfop6H9tBD86IG2g/OVXRL4ZDgxn8kpuatkq0y1k5rmcroJckr9pcTmWYi+VVhCkMtptnpueZbDFPR1TPmUTXmMxLGXxaZVnoOHdYfkqe/Q63fmjIeKVkMSR2QH95MBFla/pL3K1c9Lrsd/V1ye+q5IdFDlbklvSHTmj8dSV3MHoDUWJir0QgjXz3G33tyyydesDPp7wSXABeq1qqdc5SVVcth1+W7YHliQKdhvHWmQcdETby0GRz4ZR53zTqrw0hQbtlFinPeGAb/1zJkz+TM9hgS9yQJFmEUzzV6/vHneu7Pcwd7nGmv5IL5luAnAP3Tpi3TZjb7hK+SFFtg6tsoSg8mU+iUlvpps4NTWdYDA90AfdvVPX2DDheycZyD5T1Bqct1du12ZtVDt7RoUzkISuIq4RLOPk/QszN96e3HQf25+87xbrr/CfcOcBtRashlbnU5YWEapRCLwva0+y+QzSfZtwFfEeWQRaPMW9hneeCKm9jtLU8OkSqyxtgZ5Qi6qmZ11Js09woGqai4edq/qY7kJkwthLr4hrHWjFTUoAxWn2WEex5WD9rP4QWqH80isSqZp5ti1pLXeInmcKosEm9H8jOc7R9pX7C8xSqRTj+02swMSYF6Aljw0uxuvoDL1LjVesjMmJXctjOyqdlhxSuAaIQZQ7mCVt7PDG96TXklQswMUs1VpvoQeiK5GsgLWp9kSikVlSdYM0NLgVoeyUN/xQtk4qzfoNlfP3ajD8TQTJ8nRtn0l4D2CgPlWMMSPYD44kwkhQO00XhqZIjulTV1K7orGDPI/O1b49r+p5Q2z1M0yULk7ugm2AVnH0rv23TGaPu/q4eM674hoJHDi+3yha6YeXCtMxZlbYSwMHDN9iW4RuFDN8oW4Lv3pzOLCQ0iNiorBK7dTefLtaWMpeXBLCNGdz/dLAH2xTsAbPJapPCK1E8nM85EwC7BjOfKg9COG4nPp45UWdhzTe2kVHUFV4WKTUCKsVVJcYLljG/cQX7JFe3Gx8u0qWhJVc5UzekxBItMCMWfge+ERYN7LUo58XyG+dpMYG7qtv1b3baA/uM35VpGuAkXW6L1Mg1bXrIbJFyuqZEnRRzM1eqs4RnoTXjqwQ36Uye5m1MWTb5azNg8gNCyT6nn58OnZLJ1mdDF42MbKfTjQnSdRrTu3OKKuciSo6eWJnnVDpfnqrt9rbfHg99kaYsSGQq2WY5O2zTZwElEzY8sjiaoMoveLQK//0Qce1Elfur8MpAvMgtpyhnNHqId4VaOHRKHyoyjSvesM4IYtGnITmA897+uX2g00XoX4f+Veh/CP0HoX8e+lQASOX0+yGUsZNWqQKxSYvtRR5DuHiKfU7rQncqUkg594nhgyQYqHLi8N+NGiCZgdakMwfTtZHNXMmJyxBSuBNmaYtszCtmEVtbnBn9TePq98hNT9t6leZfDT3nXXMgnBYcS5tJilD+8rwznXUxNOTWm/WUuSuC3JWvSrmX5yiYV+q1l251uqMzOCyq9sVr+VDhN4H2N7QAcgxdWFXHJQqnMeCTg/Po0hc/WfhR/kyjmfV5qww5SbryySOqq/x6BZgUq6cBn1I8F2xUoWINAMzsjBgoHR/hrurBRyaLjQw6Xd8uPaKver/aT3u/wnNr0FbPFFehBp1eXmExPljd8qcj/egANoC4olzy5qM/lvGsfCu+sj7v+giOYsGkdq19ZlzC1S3wd/Ly4DKdK43qY4bLRxZacz2BC69/P2fx1fx916stPcO2LD3DXKVnfHIAiWWRAZ8KVVZd4W5E/hTAvoBZc9vMVDYyTW0J9Rss8ECBv+V6NkYRMlXywczuxUeVAtaqIJtMKIlzJ9IpzJo3D7iuR9SApEr1SvUs88JEgVUw7RhmOQEUEW2YqBk2R2ItILFWVHYNwWKkghKJjwo5IvdVV+KOglbKoRV9ErTIhnuAhaa5KpqZ4ov1ZVb5ckEyjd4EsTIMkwZ9a1xvgV3j+lhaKW7yir5tUvi82WsnNB7i3mHkpbtxgo6OWU3Hd0xWu2rxraE85UqCTrpNdaqtZJuNkmC9ZAOi4V1Fr3ybpLtlVL8o2eQ4WXVT6g2CrmSuYmkc/XV73up57v+c+2HoJ6G/DP009Feh/0dOHJb/j+37WYXQ/ufPKuH4921LOJYDFXhgk+QrjMqsZlFEzpc8vH4TnreqnJwqXfyakxlMrKB3t1lPRqqm9btYm4Ti/BzlGS3dzCpBQ/cjRQhx5QO2eYQg/78E4Ly2HA0K7ZuiNEI1RR+NMMpNn9GODLXVIzmmEdKio8aPmdTibsgrFg1wmYY+sne+2UY9eZYU7BwI/7Ug2OW2SMutbghQDl2n5s21WgDdPEopCcMA2QAswnYQEV+mC7NFQWalMBIg0TuHW21TzGbAlZArrsuX1Z7rknC2bpTUB7gTByVRJYjzWE/FLF6EKuPK2Erlj2vMfTkfqVJKaY3vgXD9UGrR8gdub7Wsr5YQ6yLLxB1yf2Q+kiKtNzdjjflwGNbMZkRTcKletsIDtSJA8PQFt7nyD1z4MGmxsQgAcpNZa7xS+mxti2kswnhp1tNa0N79O8iishNTYJUlQ7lxbWHv/vJSVw8CeWNTGTGuuLURwV0nw4WN5HZmtWk2zRNlbG5ztU1R9MDpPlzHVmR8Tsk0CbJjl7MUUyayf4Sw8rCBP7G4lRQ/5Q7iCaxU7a3NO4mZ2UE+xpQKRKRvpf/IJ4+sZJ5LRE95ZYcPaQbwumIRiAt8q7jr/346LZGrV9StnuHo+hcvnQzY2yqzNq5xSiggDczKkiWbpkX9LPMIlpl0KP89YwFlzAW8wFeJV7fdTpS3bsE/V3CmWW7djcK8GJwZeKwI7qqRmejhT4uNigCUMIJIhWlvbOupSpfVFUjvym1eq7p9bNvnXAUDSZ6kuYcJVSJ7+c2j1x39ItqcXKUCg5riSDxKfevmr6lQ13avbN1WFDwxKtsVEuM4zkIrOz7NziZGHdCNAHkt9bDOVXTnyeYWoTScZrzqsaFkvcnVyVf9oJil7k5O8GCup2ZEqOasNN7L7sJ7uaCgwmiouit0d4ZWHwHtGBoVNAXWIdIF/FxUPim7kz6AnZfsqxOgKZDWZjc+hDlZpQllKTlvy0mh69hL2KoGX1CU+AJqhwqUUPPEN+Zlx/aUec2KaQh8jeEIrhM8uoCz9+Jgpdgu8g5C1spsqgohMVHuhTRC4XzeynjucK2sM33viL9jRj++wf25RrK7q+tra9bL1ZLTvHIk0WuDmswdfBHKL9/ComfhEhnou6UXgx5WXaOXuiczhwnh4IfXBewx4GBpBckZEFYrvGT/wm/qT+jPvmEfi3/FJ4/pi7x38qFc56gtgnMhfIR4NXnNH7QYuQSafkJwbTgi5yZemsQ+ijv0UznVlinJ5g6VJcjBFRAGEklE6nxaKLjFE6y7ZEmPYxkGRMRf6k9xAQzV6q5DswpQcmnXWVCauIMfUJDQ+vY1TPy09OZGA4DupE5Rv/Y/rz9zUJ8wl9phnJVLcxc8/acOvyrcBgXMHuR8IHx08E1YHB7oZY4TXjzt8PtyeBS0Jfe62vRrXeG8OrFgI7yUctLe5dZu2syUbX6u6VoIIz8OJ7kGNWf81mtlhYPBOvBsjErr/Fg9wff93BOvT2sPk8zGY2fWsDy0RXodrVflzmItZ+6JElfE67phENcWbfv9ESZKTIWW4MGT163Yq4tCkUiqEVpiCJppAJXNljwXGAUYnsfvWdL4jZlTzH+bNH7qdmFwjTCZN36Cb/NaW5UCOoXSxDRgRObH8mkjugiTc6bK7W1Y5N8aYRSB/AbUeYllt8n5XCn+idgC04WslaKyodoF/DqVsf7SAiple0xOivgz1/hUVAjnnkCi6GBJRUOq4RD1NIZOJjPTiGylndFgxVkRn8c3iNIESPe1v4cHLtKC5aj9VMSlkd8SDKlWEEW4+0oahp9U38iQQ7P0fTznDN3mDzt14qnQTfMViYzVWJVW42IdZP5Cf0FW99MfiPyVf8GdO3nRbawdvQwSy9p0IwxKk4vj7qRT/saxZnTpRF8Ieu1Nl0oHZIr+gpe+DlwM8qoUULpUpvRrP8KxLRQrQYzwEkZb1TRZrEJ10kaVcdyXYh+qfYnVxf2VpvMXqmPnkAsEWIacpQWGjOh6JRHH3bocqxKIUUfIRn8hyGZYPh4gBgcrda/X8ng46fkWUhH2IzMCNwQR5PoyXeWvWBRfxSwhu54WtJjvksUW69JSxWqpEjMx3pwtGRYFMrn0mDSWFzrnn0f2WwNWDvcLR2JsrecCKHTszO5Aj4BjEymM2B4mma/0yvf7jSwqj8u8Clsrj0ez6wFj8SiXkBBAB2QvtY5EEEpjY6RAkuIIVwcSJzxKl8sYe3t0waJ3hPo6O0HQqg2TRQeGFmqJ8X9AQOerCPN6SBaCTyZVQpIAujloP9JJkBwfAOYFO1n4mKnEXp3cChX4e9i68IwwO8kmwz8im2yCv2N9nig2Rxwy+CfSJ2slT9ZFWTl4h5SAKLiKd0UTbouQaYRTGqWps+Yw+BHm4RuYALcCptCO8DgvFBuPu+cPrqUt2WBb3GBe8AXBI2e4ma4U9Ja07nhxoX7B7QU3Nf4dt9taOm7IfDhInHjt8Rr/D88wz01NXcrPOUZ8ZGbFb7Kf1qLhpJQrNJFaEzm8xFzsx6wIowvM7PRnFv3T13r1qWttbNhZ2FIrvqqueBtWvFz7Y3PsosMGifHxGzXb5RnhaY+d/MMjydyJ4N1L+EZ4LlhFrLDsmPmB8NTP9TCmEeZgKYDVvvRIla9KpXFgvFWPfWKwb29PySdK2+62NKbqvY/c/V2mUW0ekikwdlL1U/B4MCZz7DvGTI4dGDIspyxAN2dgcPOrVAa40GqKd+BUI4V1tnvF8nT5ngWF73qGtDXIeJ5UNSNc0eCjtD5Ct0rlX+7As1+ibtBdjM2Dt+olvNFitsOOH6MZVSX5N14sZ5QibZ8EVvDMWGI+PI7OlLLue9QUJsFzRBlIXWWgFAvaU3ZfLtGU7e1JHQqw1ys2KaTCRKhtvWl4ys7qoInKSrP5m/RJgmdGVtbDe9fqKlqmuJeMaCHtQ8BT8bgXBu1bnu40nGFKHW6+8n/CxOa8XB+VJPMmP6Hri3HHOv8ayd1Vq2ijous/ggXE8YL5be2tQKXaMkSEgOqrM/oEs6umT7YuT1XR5BSFwXZW9uIJD3iVSShYMreS4JWSZcrP07YryYrMO2ayRiflpPB47omfQ0xz4cqxK3tTyXWr8Y9mu1PrJVnqECmgqyhOQvUTjruUfksy5FYPKrePq2D1ixx/7O5aHn3aF8WIuhRbg8erVPOA0D8ZRfWW3KZ/FG7TXK0pCgE4RXQi4CQUwWm50PBZSP5tSa+ThqtgH4tj04NsRsZty6kM2+jUinUGWMo3oNAV8G2nCc+vVnx23WIperrLs8bwAWALFiDCGoWEkYESGzibnBZn/nV9VNByjWy4T1K1V3L1Wyjej6OqxLCqbHtWp1YnYowL7Rz+U+hypoBFy43Um5aD+WkTF6NJdZVgmZpnpgFLqvDk9/0SZSJhRMonprRWNwKKyvXTaSnAIDMqhKnQNdt5igf2aPtUCEQ6DTJAJSK+eS2lOMuP4Y/8uEqJQaJdBTcy64JV8xWxbczmE03PSd2Tbkw0Y6YMJgT9jsp+YPESK8GMyJQqja2qsFNqbKgy7UeNMmdXdciTEC4RJOlBKcdDyztSadzc8UrsA0/zl5Di0cwKrW2fYblwsZkzIyvXMM4Ncs3zH4boovgsyVkEPf9AQOVunz8CeF6xBaanLKAHik+43WESiR1QAp3WPUUDGpGYW6OAyfEKqzTuxQof35PHn023GHhiDFilA/Dgga5iYqy7KnTDoS1kAqOqAtkDhP+tEDTQ/xYIiZYCDU9rm1UDUVButuqjtamiQjskH8vfPssnlKXVopgyoBfPfvACzvll+p69ycJ4iScE0A7DLF5w/2oJv1v3/js7/u/k3rnf/O/sv5Om5xfAlrcK86DNwjpdrFrKOLlaFbIInbodFNwpFaDH4ettcgIteaZq8CoEutHh1MQo3OHUVGT8KS3G83wKyy1Mlgq43tTUIW4jipqiK0t1T0hQtpNPHUC5iwOUM1Bu4tWJIBfNM/IR10xZqLT91ypdALfMrSN2TtKs57CqQ1bMUYkBwvQPKPxMimPDM0UmGanpTJIoRdGwByFFaYs/4Oe3wIFmj8KcB1h7B/9M40TYn32c1kQvB/ctdX9PMpQObg0bA+bMNmVfUeS8SCVKbVlU7e/lw0Ye7AzWuHEqMOkZbCA2z1EnMuNWTqAmjef8IayE+kZW8w2W3t7+pR9FK8gj9LpH8DkGksiBNAlSbN7Eld/dlZyJuEpJx01XXm0oKCcwVD1M4M44DcwyKieelG51KB59X25Lq+aK5TGOMlvquWzIfBGBCz4Bcbg8uHdJ+iFpcCMcWoCoQAwvcGYE96WGdx+TRkYh3qA9M8CeFdpS76XGewA+aN9EGULrU0A4egv/TJj+VpQSlQFWMkMMifs5eIZObfIEWqoDwYtz9AX9cdkq8W+uUP+TFI9Qbp8gPVUuXM/Rn0vzFG+hD5J2nLE4mTqkbw3R1dRQ0Yn0pa2hqicQD0zJX092lcoa6zKUlYeuyu00UbZ4uit3oLrNTy/m1aHnYkvqx9KN7s4gZbUzCxW+e5EGchggK8KJwf0EO50sB2kTGZ5jrLKAV9JY/v/c+2oHTsxsyfZJFZQ39hvPn71pfBtHDNiuRivyGt12t9t4CcNpPI+XSzimrSu4uITfmLro0mt8dU/BZ2FtPPPYawn79pb+PFwtFpTp+IeYfaBt2dRtmiQDmuIsOgzpdVgqbPNidTmjbl6HC0ahCZgQD5Op3m/bZ+dKxKfBqKhVQ5YKpMQApRN0jQtNJiX6Cs2rdBTVYFVHzVJICFYc0nKQMhLf2Q9iAt4WF3ivyQco8v+iNCA60sM9V0hP3gLMJvYAxqM77gru2x4MRpcaqRRQiXMF45ldN1ZFvMzFO9iKcl7jMhykqwIYsm9Z4vl0TZUQ8VIP74qODYb/8QJZAI4iS6/LogV9Xe6ZBmxIGANDK5Ro3ZSFA1D0TGJUXVY7+D/z+JxhzDt1EC5JL8g7Qn98KiSgBvYg5YwsLreRC0LPyXSqup/ZX+Mfgj2Xwsf42uUN/mZjRrvbWEiVlaK5lxkD+JByIbxUZ5iZVYUZhp0B77VstY03L82jJti4kJ+lA/514Exm1wX7brHISSLEi2/LO2eWmqHjDXb/fq+7X9yyo6OjQrd6V2nFm2Bb+NMWKOhJCpJF47+kaAGYgaSR4QgVWXYRMXnZ6/Lr0+7osD/ot7vtM0+M3wOZFcSgY8TaE1dNZp6Ji5nptxjWK2sVAf717t/v9nf73cNRZ9xuj9q3xf37o93O8LDTGeIVDHy0Oxx0xW9o2x0Mpu9DEGu1KxWwVM456SOlkK2eHecmT89EVRNAbXe2hmYoQj6rfM3o8IZPdNIdDNe+LqtTSFfYzhAVx/PXBTBHra7fbDfREqMW8aFEErTbYWK65rRQKfA8TUGzOd0A4mIveJaeIoC1ECXW/3Ua9Ef+N2kwOPQfpcFw4D9Og8O2/zYNxof+yzTotLt6PB8tYnEUvE7hZN8PvkmP2f7rdAJ3HvE7j/FO61G632l7ePstv/2Sbr/lt4XzmOr8e4URef4gA/PZp/iCfWzwJhWCoF7ghRckuKorp5FHoaKCUJ97r0sI64vulp9cJbB8c8qO89EmAp5lZzVdm7ypgTpABEP0kSHe8OO9oKs1Ygjtg+gizB6lc/agQH8zEEYrd/c6njc1mdBMlofAAD7N2DIQ4fbgn73O2dSc3Je1k0MPdXyIXwsj5PebXwJ1+7KJuJHS+za+3Iu9dYJFzDvDr7K9XDkM6HV9brKoYmnVmSJfvaAUw3HXBigN1rb6GpAmlIVy6pMkAmBlHnplwA+qCIj/+PxcGWzKK4ndJWbfcKyU8I0nawpdYfGlvSARbdamed6KPrTWP6mSD2VrQjoyxdqyPKGIn+wpq5EEdCZSdr5Jb/QsTiyJBpPZtzyZax2Wo0ALiaC5sOkN7wWDjgaZ/u0XikeA2/KnLyuABYhe0fggscq3aXCSarTxAoYT9Lq0thepE7dekL7uVZjM08sf0NaYy7NbfdIqV7fk+7++54xeJsf5GozQsltRl9aW40x4eSSqdARw/3FCjIrBn1NKoc/kzzkcv6vQlofxObAvwFb4X9c96xgE5A/OxjWb/FzNeK4682DdmNNETu235t9uinXzN2+vqbhb8R7HCpTIykC1KpmK3n9PhdBFH5anhDhyQHfsWOLbPNBlbMi+k9ze5ru7MaW+sQeW8YFl62bDGpkhgOy18uOmjYMn8H3JjMPz5LipWPJ40ixPxDWTf1oniVmUWx6azq4UII6BgO9hjgadVukvJWoCiZKsdfxdOhEr3mx/tGWh3006DUMgPsJ4/qv5nONA3qp8LEwvD7ODf9jcJZLuOqbmq4KzNfrln+2XRV/6Q7rl35XwzuNnDThqgZlqMiXB96kOjirtHrbXVCfVgHOaGdvHB1ljlVPh+cIIeV0QtvzUzoAiJUEZloXSSCkSQRNKSB7WE8r4CcgqXzW3dgbX5X0SazqoQfijudTV5RVD+ikNgGdvzuJzTCluUufv0vsB0wjlb6nOuEXwsWx/6kM/paQf+AmhR38wsKu4j3o8dj9bi8yu9glQZ5qbD2BH7zUnYqr3g0bSuA8XiT7OhbFRWCQDcAsirki52dF3KfxzFHydIlnueGXet4hw0q2v0/v3xUGCQ7L/tUG4skjgMcyqKPIEaz2k+yCXppGS/y1ImfwtAzcnAgo2tefhhIp/i+2q0Ln8aIwN8x1i9oQFPrbTLF6hkrbBkTk3n/H88lpngeiUA/NvN5hZcS1UnyyBLc3Qn9DIUXMKgDjzuK9oQc5IqvS1bJ9taN+20EcSmVgVyfmPLHz3PLwSS9TKUJNj+ADE3DzcyjyropqEDoBDwofJdzVLg+xThvnz8vVfS57jKND0OFcXHc8Poxri3PX8tO5Zz/Ojumd9z1/VPRt4/kXds0PPX9Q9G3n+su7ZGHjjumdI+rQeKypVLftCieLZURBHx9mk2MsMxVJkoXTELbBbp8X+fuMojqZe8hWW+PkiyBy4bB4pIyZ6ycaRffJgh7OsMDY4yi9/sCxtCBTLlVH3735RKR4v0/lquco1yplyWUDMGuuxAUcTR8DK5BGfSYb7EiaifTy+yIAFi/fzr1rJvQwpQ4ZMN7yXY6padIBP4J28ZlCqxAz7GOeFlnVgCJhX0tCMKcjyMHj2O1V3+j3DpGGZOyMq92L4fRVmrJGlaWFq2j6UVhY6++7V4yev9mCk96II5s4OrtIPLbMgI40hIcgYeq+ajvZX0NGCd3S5WkJHYUQMInWbYBnUXD3C4CNxwf/NeWt0PpU3KHV5K4S/37144tmDSnFQqaFFiwRjxu6nJcgDyAqdGoAYe+5NdBkulwAytpzLBNkB288jPxNy4rT4Ag4+X/7iXhDCk729Kd/nYaTMI6/x0/yFDrR+FpFwN0VDUrK3d9Rhva3WaoLGpFk4W16LUHL0k3jJNzn2m0nk+CESPsKxAGyhnX1bBS0njE76FGmCngjdb5y3W7rMcCL9F5/RWm+7r2gIMWz9VK0iLBJi5UgteEFZbcRFKEAkdnIkVnVqDCrSkZQHPz959Z1Yk45PxRNh40d2H5nqA/HA3p5ql2EyqTIF3TAXKdLkkWId4v1iv8M3LI4/pQyA5KrEPyEmijOncKaVuFhpn5TGyrAAv4tMVdsXEe6rNDr+EE3YFwu8WEXHl3hxjRfL6NjUoUjKSjsNZkmbHc4ZlgoqDhKGMfh0ROC0ZS1RM1c/RGs7bA22dwFb41puDelEzDGgPPuhPoBG9fJI3Yr1VIkGXwQmZgJAwKIvrHsR3pviF6LL9D28lfoX/CN0vfIjfyG/s3T0dm2+ubSxwDU1wIBVb0JAkWrwKDhtcmVG02/G+Q/IKtGvNvwLMMHfyXv4F5ED/wP/wqfh33COTQH1wL8wT/gXQNPE0oTv+dMX/PEL/vwFf/1F80xT0feS0dzpaIFZqIuk7YgbFLJjvteF+hRXsJBhQeTgLuLP8Xxk3nExaSVYIQutCRyRUg1Ffg5ot8K0WrHBLfG+XsXnF8WmDmV3eOHZnecW9n9Wh/053rHICCF/XM/EHKG8gdPmVEDewc0qkT2Vddvd3cnhv7BCSokX/5ads2QOxzi/vpyly0bG8tXSIKnxcWeSH7cn+x09/Idi+FpTsbu7RLFG2Z70k2MssqLE4K7yNBBxtMnDuODWnAkclYfKtjOhSs8Ri2F1741MN5DXelsAnIQQwpwMDE2QaJPBxxCgG0eNtjaYcjzMHY+gW5JAHTZolCl2As5rJXi4itvbkjFNVM7gKZ+uUdDhPnof0kaYna+w6nCucCULiik7ePjszevd3RauMv6keArommecop+er5RUWgqFvfftE2iEOAF/uhsBr3aSCQUeNCasZNziOyfk7nIc8DnJ+RUBvKAhIg+jR8d/yqLVxkpG1kqu1gFtmJj24+qo2+6PPmWp4Osg6uJbDbT95YJuXqgQNiFyLTLG/mCtG3prAt8DqMCmQqDCiB7+482T15OV//zB628mRYQYlVAG8KlwViY5Rg6bYJiEPsd9kyI4OkeXD1TUcSSIt7jukOsGdgy9S+28GmzJcP2N+fHXSyqtQh+96D6erOI+W8OX2xO0IBInJcfxIi3o7s6CMBFqF/AXPSO9Yv7dfI4NWmwXMAuaPmBp2LmY0j7NCfDGRAaGYgSfD4sq5/wVtQBsPRFhQnhzD/3nMROreXOfbgLCM29+RTcBkckPlDUj6MZ8v+7gApjShCF8YMghih55Y6WdRzhTl3GZR7E8sJbydq5uF4Lf5OwVbGMhlZBwlQFoYDtLhhtzLHKci9QTKHV2dIRyjJK8WgueoR4omTVXEMRouggboGS0Wl8xBN6LiRF4izRPXcMKIPFT1wBvmD1Cfy52HJ6wSX57i+E+rQv4exEQFwRMAwwEwy39IqWzjB/MjkmPuPIm/+B//YU86jjWBH0X+NYNuUQUascORVMxqZPw/ShFGp7gPj7QXeqd3NwL95r8eKrtLPubmumSDBPFCpOVox4CgAgERlp79tWLmMx0bfuafcKAVvUDEmz38a9Isya/E+VC93HCcSRDIoB3MIWVPk/lzBY1hztdFXk8Jze4jFJNtA84bTdI6trnguxDVMziugGrs8DVRhZtIg4HribVppGv2WhuYUil30i5rYKQSno4PtY0m7NM6WvFK6bpt5ZcNzRVLpAqqxE8spRXNB7FPe2ZL3WNlx5HJQ0p2y1++R+2a2hG3rqaQItfil1p5HsZqbp8byrO3VyZaJXmkz43yD/QDWH+aIvKfWkufyqPHdVUGfxEgJE2DBay7t+cO6qAUCeq+Xz7JEjE2+QPElQsdfzp+5h9CC6Fj7NwHVnLWtDezRV/ws2zAdmPJeXFNyeFz98BiidHOUnW5FBM2Ew6eAorK0xymt+PlUomDGiVLuOklexLQPjxfk4nI4Sjl3jc6EoKBfKqbOV+vhd6Cm76114Q+vSPAim8r+pRZmmE4d2F3/YMmJfqXJNjEMfTyX3UFE2hQyxxbPUAcuLa9Lbms9zT7gu8sibmuERv20RsgrXh9GTCljtS0c/SXmkLWAsgFz4B3YQ15zdiDnJEMdBtjum06Lo4zff2zgLMXfTBWmMDmp5X2kRHyX5ehlqGUCNw6QDVfMruJxSZWmCJ0vZ0pxx+VPKqMzhE+AxI67gfh31NRs27suScVNVIzWwXxyFVsd1xfzw87I4HyFJyb8YWUM54N0cxVd7YJYk/Oe5P2iABJ4D1+5wGcB8q4C0iqpvn2zdXVMZujcL0/siXmtqvjBUnpVcFTkqjQ5tJlky2vOLSL/o2ivwVq1lMGqqRWZJpSe7q6NDd685ijTOjIL3X91eqYBovlhYdrZzRrJUvAAY+l1FImKwFo4/s6OOIFjc0gNIH1mIFi405kaXbwo21RZmvvoAxynwX8lKyxt5XEhtAfBmDvNz2NQNqYkH0ilj/SvXD5LFhwI5wqs5ri2nUKxaQspkomEh0pY6MgbKES1jiyxM3iX2Ffie5j0cpFJNQm1TjZ1RzqrMK1FvidJSHEbnAnvqCHC7lmSOzic/Woh6aFbFhTFJ5JX+s6P0Nrz/hJ9c5PBy3e73Dds/vdfr9Tq/fPTz0O+1Ob9zud/tdHy57/VH7cNj1O73BeDTudTpjvztst0fd7rjb9wfdEbQY9gZ+Z9Dv9Afjbndw5vnfb/HxXrc36h122r2uP+70O4P2cNjzR53uYbs7Ho996K0/7nSH40Mfjmr78HAwGsDYDqFdu9fuwgeH4z6MbNQb+z0QtdqHg353BN9+vs23+x2YVbs3HPjGMDpD6AI+P2gbI+r2e6NBdwxAMgbXGwz6w25v2DaH2TkEILYBDANzxN3eGD/W7XXMwfeG8LsNHVvz6HTh6bA76vTsKb36tLXst0fjbm9w2G2by9rtdg9hsQbjgbnC8KgD4zrs9qzFhlYwwE53bK37GFoOB53eobkFDjH/GjweG5uh3+0MeqPxoH9o7AuYE4wOJjaGKb2pNa199VWvizrYk1oDW9cwXH0bcQ/njj4RxzcXE4G+2e4bzAejLo+OTiK8tZ5Am/Zt+Ta01DepnebrXugPaQQkWBQuq5U9azMZmGXfLDE0GXAJKj8DqpSWiDZwWqf5GWK20wR/xPDPWXCa+eGZYB9OgX6ficP+XRQoHhzdgzP/a/MO+RZn5Gyb+X+U26J7Lj73n9a+80/7ybAvn+zDsfmh3CHcxD6xlV6o3yNN2SVdbpEPs7fXSuiv1LCBgLGX7bXie7QXbtvebZtWJpa47Vfji7h61IfsK6O//j9kGwp8KaDDZK/FzC5/tlrU9CPH5v9dtyZVKu8xLvX5Y6nVHb3CJHnvP5nvAY+o+89LX/jbNrig04FT2AU84HdG43G/fwhYwO+1+2PAdv1D+DnudtptOOM9fzzsjEeH0B5OKuCNw/Z4jEhv0IMeDvsjH840oIRetwtvDREZdtojxCttQAv9dscftg/hbANq8Tv97nA0wt78zhiQ6OGoN4L3O8Mu/Oy2h4A0Ov0RtEBy0+0D+ugOsKtRb4DYCPrqt+Fet3942Ie2fRgpvAgf4Ehp5B8ibobPwlC7gHQRPyGqGsC4AYnCz/F42B72xyP4FCDobrc9GgENG3U7ox70hggMMPl4OAK49AAAvQ6gYZhWD+jAIQAKfg5GfcRiHUDWgCIBrQMwer1RF1A44M0hEASYbnsAQ+lhVx34KPCRgD97h0giAZiIFTuI1Afw1cN2G0Y1gvcAXh2ABU4BANtGCEMToAaASw9hZUaAIjs4VqQPffh+rzsYw4MR9NDr9QeHQwALDrADUxyMOoewGu12D53o+wC3MbTojNswRaQZ8ALchI4IpftAdcb90bAz9IeDMVCgwWDoj4DejIEeHPpj6K0HWwEGDauMq9KBtRzg2GHRANaHfaQbQF5gKgDsIa6R38VRwrCB2HXpM20AHBA7AABsPCAL8M+o34NR93FMw0MkuYecrAFRgs6AEsB2BCgihWOr8q4uI07g9UVAdLFS4vPLyBafyT2Vy87Dvs/8Ebq4cC77QdC+/RhhND5dPuSXHXH5iF92xeVjftkTl0/4ZV9cnvDLgbh8yi+H4vJrfnl4tiYeUmD2B8DdPgT+8RFg+MfANYLc5Z8Am/h0EvpfT1KLUTwtRRafrUmKtW+K0kA4LaanVOjpZHoqiZ5GrKeQ6+GHeujpWsojZDCxHac7Q3SZRj+svsdWGPJBmV2l2IPQNuQAaM2AChgJiFBXAzLAfmeAcdr0s4vJS2YgYPqH3i/0tzPyfkF02QPyCTcy2IH0BH6MvV8QgXZAwkBRIoj3qI/DM0CVvOPh2W0bqykAwDMAeAIAj32ssfYEAH0ySQHgEQB8JQBuCy3lsa72WvDd0B/S90PACeJHd+B5e4+jFoZ9R97e3yIYDA0Avu5fBC0abVeOuid+dLvw1ltUuiJxuG1PV0EEwmWKJXZABs33Cng7B2kgRucZ8i8p9i5gPlmQ7fHVvkVP84RfPLzFsIOYXzyiV3N+8RguwiDkF0/gIg1SfnECF1EQ8YuntyjTrvjF17dCh8T9rHRYO6aoXJv6iJsPIEvBPSVm3aj32r71f15Jc0Alr/EIZ/oIFyvrCMvj2x0Z5/Z7+9x+b5/b7+1z+719br+3z+339rn93j6339O5FVxGsnIGIAEjeNpsfwT0FnYX49H8EH6wbrfpw81D4I1JHuixxXAQzenmbBC1F7NowaL+vDfrLugmG88G81kIuHc0ns9mEd0ENDyMuoPZAvjwGTDQdHMwXgA9X3RmgLjn7c6YbgJ/vxh1w3646Iz7i/GMboazTjRg88E8HM5HnQ5/fQ7EMwzHo7BHlIWPs9MFojtrA2N+2B4uZoxuAnEH5D1jfcb6s+6IDwmIa3Q4j3rzwWIx6zMxze6MDeaH/UX3cDYaD/mMRu05m3UWrDcD4jecdfg4Z/OoPQxBRogOASoDuhl1xrMFkJVoMUQS2+cA6Y9nwzE8YotOP5zzDzEYG1CfYW8E3xqwHt1sL6DVPBqOZqNoPpgNxODbUdiJosPDMBpHQ3FzzsbdaLgA2jprAxWim/0Q2Jp+GA4Z/H9/xPscRLN2CJ3O5v3OAv7h0xzC+o7m4Qikn0FPfAjYDzboDLqMDYfzRSggD00iuO7OZ33kLPi6A33uHkaj8Wgx63Z6HEozGMzhIjqcMbZoA6A5QIas3YZV78G3RouIz30+CA/HSCl77RAByOc+jELgHzrQHrgSAXlgvMbd8fCwHbbZkB3yr8PSwI0RyKnzbnex4KvZZR0cymgQdYcRwJ4DZA4wmi+iQRj1uyHjm3YAXE97DozBfDyY9eb8Q8NBOwTGBzZnuBj25kxAaRi2w9msB7CfdUO+60adqAsfgMVj8xBAJTYtsIrRaABcIGyFngBdd7Zgo7ADuwE4smFfwLMTDod9OBfAzLTbfC9F3f5sBJOatxfAp47FzcNhNOjA5gbZfcZ6fO5z4D8ZcKLzIVsMuvIgADMHwnUfOJhBOBZrtOi3GTB9gwEwV8DShByesGNDVA90Z7N5Z8Zf74zDfgR89WwEq9yOxE3Wg++3cUqdEE6sgHwf+Kp+NF+MGJuN+YHt9WftWTQbMNj7/ZGAUm/cidoRQG4QjQewrnw52HwUwslmyDGFEYfSYDaOorC/OARWHL7JWw5HXTZcLHrz4aw7gwPOl6M/AszA4HzC4emKdT8chYNhb7iAE37YXQz53Ef9aHQ4gsPWWcD6HfJdN4IjBHwfwr/fGzP++rg9Y4vFIgT2rtdhXT74sA98ZcRmczbqwj98mtBuHPYWsBGiISyROO/AZR+OFl0YeHcAQOU3Q+B7WcRY2AXueByJhRsBgKPDLsIFxAaOBMJ5eDifD6M5awOG4btuMTicAzgWsLfYHHoXp2PRHh7iaenA2Z3x1WwDYAGDDcIuHsWQb0Xg7uFst/s43jbsUH5zdthpz+B0wWEGKYmPszuazw4PYRsBh3s4H/H92etGIYBsBkjnEEQRDvleNGYz1g47sJozJlA6QHw+PIz6gNna7Xlf3IyiwRy+DUvP+t3ZUOD5wwWIFNECsNchE1txsIhmQ8AyvXAOf8RyDCMQ58ajqB+C5AGiQPNMJV/QHvDwP0xs6qZhyYqH+Pp57fMOPQ/v5MtHQOXTbVoJ7j3awL0Djy/IP1odGEhRBv9+AfT5lWYEHiz5teQEHornkhV4KJ5LXuCReC6ZgUfiueQGHovnkh14LJ4fSl5CPB/Ja/F8LJkL8bwjB3giByhH+FS2kEN8KlvIMX4tW8hBfi1bDErSxAWIEw+WIE88RJXRwyUyuhfA6T5aAqv7+AJ43cdLYHafoGfLk+Vk5Z9cTC78k+Vk4T+9mCz9p8vJtf/1xeTc/3o5udooffBseJRZ+to/96+c0ki5kZROLrR4QgtWGIuVGQuVGIsUGwuUG4sTGguTGosSGQuyMhbjwliHhbEESwP61wbgzw2YX20rBYVVKQjPQ+Umti2LRqO2LW7AFLVwBHOUF0nwR0QmLRA/xC8Qkb7DX22QmkAIeKqeP1XPv+a/Dsn2xnvuYgYs0XEXE2FBb7h8KFf9k/8cdqjnHHoeouXrqW7xg27xtfiJXqE/o/dB5KdcEON/QQxDH9G/R60V7JHUD8XDUD6chiS/4SKl4teKi224nx/gfn6I+/kh7udHuJ8f4X5+jPv5Me7nJ7ifn+B+PsH9fIL7+SnuZ9jZV7iz57izHzjFvDLcAQq4dTt9Ai/9HBFA8GcfENAHBINs8lQ3+UE3uQwudpe//M/F7rk/C36MWg/8D/5i9/qX/1nsXgGWRbsXTdTz3wU/Ra2ZP4cDdAn4GZ+E/AmKKzP/PY4Hj1aXDwJ/9vr659jzn+F4ZJMfdJMfdJOHQbYb/5Lthr/Eu6H/Okh281+S3fSXfDedzmmzo2B15Z/Tgbiio7Ck9bim49K6ufABuuvg96iFRwyPVvv2HfyH/sYRHccVHcSQjmxKhzWmY437TYY6fRP8GrWe+M/81+gM/I+o9Y3/zn/vP0Q/5vbtN+uW0Hkn4ksCbfjy19LHHqE/+Cq2jaFtbrZ9qNo+xLYx/JeLtiG0Tc22j1TbR9g2hP9S0TaCtiuz7WPV9jG2JQjwtgZcBBKSLZ9gS7xaiF6X0PbabHui2p5gW/zvWrQ99wkT67ZPVdun2O4c/rsSbec+7W3d9mvV9mtsO4f/HkjjvEOgN1E17MQHVQE/XMF+NWX8kiTv18n85f9TMv9KE/7ILfP3Ryatf16i9c9LtP55idY/L9H65yVa/7xE65+XaP3zEq1/XqL1z0u0/nmZ1j8v0/rnZVr/vEzrn5dp/XNO62VmqQpfdZKKgklowsb9uNjYJMMmy41NImxyvbHJauVJ7u18tcF16S63Jcs76dyy5T+XHm3cBQnzCQUyUxL058ijpBuKlAi2y8IT6Van0hrBO3wOHy7i6EJNg+dXwn5kakvlMmV8QidLKDlR6SbaScPK5qjejCuZeGDC/HBK58XkWM9ZJnrIdJKHSVb2sojNHO8xEJFfgkF/WgFNS7qapCXA3t0dyMJT/arRH+CD2PT2EtZX5ZhUHQTb7Ml0LT2ZzMRWZZ8ms1urH786SPumo7VCbiV/lKrjp9GPHpztc2J1z5x+J8IdUgBfXFGFwbRIcVt/txCwwDSywveEvgqMPs0ZSKVyN0kMd5NYe3XlhhNNxf9EQRLdTPRxRP8TtevRM0VvcAzD47umMN1MxE30muGHNbOfxuLp3e4qJS2ygSPa1vIpnx5zB6gFFAjzaqUNw7iE5yuelKB6lqZXK5X2hLsyG+3/ovBigQjmKyO++MEqcCT4+LCyo2sogIufUFVQMzMTUlyWXsDIo4OTK78wSu797Bn55kVBHJ4GkpGd+MECgyJbmMdK/MxOEyoiYsRXrlSs7qaMf0C5btlRTSzBhziZYxXW+A/ma3fn087BASXZO+Pezj8GdvKLd+LLYgSKUnS/+koWXLzhPecT012XeXsdnz94DV+cQPsWQ3+SyzB/h2EU6PQffuSTgfOUX8SL4uH1RGlODJ+PJyvpy8vPotFtwvuLjb5y1Recu4ycQpQfIduNKXLw6CicpkfoWJruw0mL9oIHKzm3VVB8lagoI6BPL4ArTcmtcrLiLsnhLG+l3n7Hj/OfWZZOMLdAChcv2Pkkvd/mv04mxRfdnaAt3j0BvlYcj/crM0rff2ZdGvnKVgZCf7YiXzhcZyOe6vVKxt3uBMF8VbPwLx6cND3B/n2zqrILnHl78PoJRhLBH362Mcgl4HFigrvCSIcT6ZIcYyGk9a+rJIdt+C2m7RJ+04F6uxyVfjRfTb1i98GKoo8yKkyMAkUSJAfzdAXnHPHK0REshop6X19lDAtirAr2Iy27ceDUxsvMnQYiDGzaQg/To3oMImoXizGUBdGMy6HwwI95iuvQUhIoJ1ks14yDxi5VwxxuytGvlaM+At2MIBcQVEEBWU1QQB6FyzATkUqJhqUvaqXg+qj0DPxwqnmWppUfCPiYpWf4hg7lhk7lFo7E9l3JzXuh9i1IWXACM59h8vwMSFF0HAcxAQIQ5oVfnC7OsG4urKK4t4J76ZlOAQTbFESVmyt005zEawLOW9o4qsqBsWmkW9Lm2cVydru7GW3+6ixzOctQzlIe0khNKRbBQLm/kxpFWk7Ds6mcUHTMFB2YMO03zmeVrIl1kJs0txMyvOfHVnvGJsCCiNlWdjbF7XR4gmaXz3VG0UYZnZn3KxEBg7WPYRCRUWtHB70SCrEYJNqX4gyXBg7MCEaNFli+xlwbvSJWdxgVHx9zTqKCBRJekebAWOnY+dFYfBTdtDkj8AhnooiOdY6f8UlTFBUAgJfnQ1pxEebiNYUwEY40XoOQPFrpOe3YZRHxjHLfLZ0p2j6hYTnXLTMStDBeC6ua/7uoOedXKbC1OvMfZUX1yFOdoTT5OUODr3HskW8xysII99uEiRxDNFIexEGm04+ZeZgw51LuGGSOo6S551SNVw6YYoouwveswX5fhUuRmqmpHfEFIUoDFrVkkgCPY8kIMHR61OkeR0G635ukR3361YVfbSwrGXQN0k7xmxciGlxwBSvgVURAeMi7XAShgW6I5i+WKeV0o1hbYGTuRd5X0ZQdITLaDyLv5kL1YOeyze0shJjeEYAlPh0faVvRLrAgF6f5WYD/EObJoK235l2ZA7pQZZOA3IYwCBzDvidp6gWpMQtgX6kTwnCLYEFXcHLalPTdFSeAjcqkzCiL83hlUDRR/oKHqFXTyPMAOx6HS4tLJUl4BNmkcXLVCILGld84SfBHokPczMQLlDDqSaQD8rmE0MLUToHGjxRzJ4J3ZRwbj9ZVVzyGV8Ym88heeUV7usB0ixKv42dveBDw2mCF365U/ioRF6MSSyWEmZts/iHM5jlllPN8rG5cyW9lM+e/lfJb/e2GrRuP3r764YlIcfWbVyqzftq8whwK8N9F88yQVGDJKWi/VUk7BlQjA87LPuW/0UcO6Hsynk/l6eE9/KYzrMHCFwdXfoaiDWW3oBsJ3kh4nfLT5tOPMKan15ijAf77wGKWAZcJLCfPr9ecNSfNebNSNT70KNWAwkY4kbuH6gigxM54y5Or35QPM92ZFKVIb3EFg8OCJbCcgKX9kyv0BQTJ/S/Oa/VyFaiNu9dChHFcTPYL797JyrtXGOmAJS+/c9qk2uYRpsZAUvmeZeQOAkfHLCxVQtxf6mo/Iju+hJburmH2h1n2qM8vtXhrJBAuibY3a4WAEoS1WdkBwIcya6DOA4Or4wL+meAv2fsfKerYgE33m/hv0/PpDvBBVEikKX40PV9lgcgO+Fx2dwE88gIDiviwnq+CG5j9RJToEbpEgkfJpo25M7laFDkC/9di+X5ywxPYTqyCjtRftg6eryj3+X0SqbuDoYA1qXNbTXhdpL+dND5kaXLeKMJzkS1ot1TR3PGKSnSM5R+MFDjyzXtd4Pf/mZJuEoipurvb6Y7qe13iOBBEMrNhkaZ4mNUHgEYDnTw8hp51n7fY56TZlKtESTr38r14r1j7c8ZT/GqZS4OHc7jtzwSTnOr97u0t7JS9vTODiBiv8xGo15fvm5r54O9NZRQHnp0d9FkAKV/z8jDhXUrwt1Pbewsh502I0UHdXMEkBCknh504gB317+oHo8dlD3FeWYYQ1lkFbwIC3eMZtkMdrb4BDqJbClCn4eHhRj6Yjw5PX4heJXcMkTK5LdmiuEwRSVyr2EELN+dBfv/+6JZRIsU9EJ7z+84daPeNo7oEMF4CI0erT1UDKT0I5s2qg0JehkJ+126gOqqaVxQ4/z1ZHM3O9zDaFw49UDV56FXUOW3oQp/3VyvjqwWyw6Rhm6hcErJ+BjCwgGpxriL/R1Pms6MThL2NdoWy7gp4XNTVtbDSnt8ZeqQBabbbyFT7nd2sijHg06tEsQfIRmEnmBwVUB3LEEdPrITpmofK9Ll1ThJPCLP3SGHw/UalsdLU9RbD17F4Ge+qo0j23X2tkoShR0eYXWNFCNwbtBn18CnfLixXkQJFK02Br2HG8XeCEwJE+fe01dQF+FCAgj2Q8wiuRO7N/kjI+qET1pURT+h0iHMWLjBfu1iApgqfn6Twkcj4SBfTNcH9Fdy/sO5HPKv2X/BtscsBC8veU2DJ9NUKYQf74YTXWtcAJJhJCBLokOCI49AFZk6ejIPM8/bcT3JTly3uAmQT/OYrU8H+xlCw+yfqouv536qLnue/UBd9Qw//ncl73HDmHUbMpjpxcZnLLbwEkyJhIgCepAM3hVHBtOmL6syoxFR5P9B2pkofWUynktN1F0aSkFU8Cknejv9gVuZXORpMALvmmSONlDutpE4bYH4lXRU6CQjq51/sd86arnTEXxOcKJWVZNNASLGYb55y5uYEdW/A3MZSJZ4Da0XM8VSGPIZ+gm4a+TRDjyVgim9E+UmiiNcvUWifqFRRfoQ1yB6lixAZrIkhjcX5m5SqzJ0As20+0NlWjJsyB40pziXzdCIFJx9r8Igqtd8AdNQAZIWsG2oOh5CSnmNCnp2EkhrlB6EHAlg5sUl0MGNFeHtbUqnA7TCPc4Z1Ii2uWiUVws8YaWKwl+ZEyEqky2iKHuAu0Z0vtdrh6YrSA+kdftHirD4O9bt5qYyPLACNDUXmTMWDgOxMUo9KZEpKE95Ly2tKmW0RoD2JQHt7W06exOH2EcSda0ozoS1PKMol8sUWx5fIo2PuPl3NuokZUG8utFXsVdr6Y6UmQ/koQqVAeGUlQk8XmH0X9pr6CrRe+8ug0KfSHLF38/+y9+7dbdtKv/D/76dIclofyYK9SfBuh8lyUqfNTtukTXr1UvLwaqmWJVUXO27s/dnP/AYgCVJy4uzdZz3rvOt071gECGIGwGAwAwxm2P29Duz3gKmwZsDzdToZZyCLlaiff5o2AbTBNdaGFxN4wMMKjP2kWjyw+9WOFSnsCDS93NlxWPzAEI3h/HNnxzXDfyDUMHMlRJA0uEnSVGrxrsTitteFkLs60sL9U+Xqr0UCaaK3CA8qCkCoOeiizQrwnlp9RS28aTEu48smahZxpvGNcerX9FAMl9bQBNfTVuYCHMxortEKhfX01g3E23EXWm57bzgNwm6mkpuYPS+0c7jG/bwZMcDcWWVoj9mpeR34FmrMnXFhz7QFyrH784aeSazZ+deyD9c1mqIXSmCbso/EBbab3h8UqvNvmkl91fLDzW7ACkUDyp9js3euDhbU34VQ70m4Jo5FS/l+akY2a2vh08oF8Vh1XF2f8shKy5miqOX+1++ppq+vtowNN/8eezRfEpEU02KREA9X/VSPzFyjPWV/koQaLdxYr/sir9+wK1ZCt/KsIgNF0ooBq+bNRd7/JBIJKDA1/bkfGS482+S2Iq5OE1LBWN1Ge0TiswUJl1hV2VNj7a6+Oe3fHrHzohufczHDSkTiLzMfY2/dsAOoqspoYWmWklY90xmvIdu2Og22fML+BMTJUiTDIXu8fbXuJbt8SJLheW/MCZ4y67jYm+1O97LdpRjF9Dimx6R2b7gmZYY464h+Dksi4HW8R8M3oScqPGrCuK+yXnN0X2RE4P/AFck3rCygkuvr9aP46vp6xM8jeu74eJ5PxqvX6rygh0aezxbz0Xh5TspgmYwniKpwFhvD8OHMhjfBUpzZJCufSSQm9EtCM4I21z0oxmoLuVrW0nia1fvAeh37ldSB32gt+x1rmdJUeTYsaV6xM9OaXS5oxo5vjCMFUFD/UHn8h2fKVZw85o8OpuzJdVmZ/9ybaZpfQJrKdGKsfCxPtcNsZTmXNPCm6sziSj/caL4J5NYVcl1x8Pd7l0kdXsDk9TOqJ0M0TnHGnVCogxzdCL0ZvymxkZKmZkqx/1vVFbeySGBZiRB1f7Fbt0o+6LD+Bc1FIzm+fSV4jxl+pYO9G9u2ywfVIgjudevnOBVSkS+hGN2P7y3gUld/iz4wZM7e7dUA/Hh6j7177ylvdrQkny5m63nd1wi+ajCiY31kCHcQ1dmicsV20dM0sf8rdM7F/m/073ccvFyuFW0s8LTk8019FKOtMC423c1pM4xf46Peg/esxHL6N6ShvSDqgzbMQNZfD1Bte1ubjdZu4AhqnKm98Mbia1nlGyZHRSMKKkkiLq6vPygyLVoDu2qP823GCwnXWy8kIM82Z20HJK0Zq2bZ7b2UemlTfL7i+Iv+4wvls1mNAR/n8lwyW1gFnqqX4wvT1mrSawmVGl9TtVV7LNxamkkcjMuoXYW8q7r2whCOWOtEdVSED6ZgHXDvfTe0dz2f9t9zgavbC1wZFjA06UMdR1SXfrJvHpqzzz5QzrUyQifqXI3nk6selm42+uy268OZpppRsjy+KKa/1Xebrg4KZba4bfZvqCyNUjL937W2co8LNhOrkqaK/g2f8vIAXdb2x8TJV8TJF8TJtTM8QVlLykooi1TTgjkvu6vWEtWsLyruC+er69brRfM6wetqdElHXN9UBh1mBNELZWD6q1Bynpp/1aTr31Qno7qDEpIAU2yqLQ0RDx1NSI8bpCunfveAO68H6+phVD2U9YIypvU5rnBO4H5dJWZoy2ldLGkCV2gjlVNx2ucKVYGZSvBpMBy+V0tWgcS6XsyuVIKtXOD0FcUQ9WGCRPWmTih3++umtlORNUAXqPqqhnOl8EVtZZVQb05VQmE9ahAtRdnnrlBYGwmuoOqkEhVUuK1R7KrusZlK4M2V+c0VvqkaB4/3NdZXYtLpqlZCkQVf1ejfJEy7n6TYhLJmlJVVO1bbB5xjLFSO9yFfV80giRp0xJ+e1pRFxDCPDcLO67GmMTjSOLPb93OdQHccHuliR+K8eYObgfwNuqP1BqFBGHBaV5LVtHau6zoXJPKndV25+hx1td7ocAUqAQcd/AYVpCZ5QUHgN6iA31SjNgFm63qg8oYgeNjX+pu5SSpzc3C52NycIfO62GnThZOqCQrOuVksV8UA57RKtL5BsXMkqqGao4KGiE6bN6nZnqOqD1D12ix2hNEp629a8+C0Ikm+O0RL3jpdIZqosRwxu2JSra3WSCuEkNgqoTmwWkv7N/VSUQsFvOG10PtqzQk972N+3GaovYVZ2TKKZSN5x49o4VIWa2rN4tj05+veBdZMZZJX4aFUhRVUhbFWFWZQFWh6Qe2CWSGNM7bbE1yIoCQxkoMJkhmsM0eKicHM9JhkNezb0XQuBVaPm8ZzLH23ou8W+K5AXKEVonhUm1iMGqlmyyGiMte9VRkxbvSZtmhsd93ndpuOzASda6rF/FrkYO6hC7xZt8LJPNmvzeF4be+bw26M86d6eYleTupetqnb59ztmz5i1Zb7igNMMIOrDLYqf+k52sD2vwtl/7uMFZFi2Z6qrMq6VrlRHzcmwQs2CRZT0zIY+CyBT0Ia4wVfq2sWxXqccctuZcSEebKvTRunRGf1KB5N86M8Nw1SGwvKVqfpIqu+nl+d/EW/I7WSqMoi5sH0phaimomaVvLaTUd90UPS3kiHNFbVnvCg4zLL44Iaz6N8ULeNa531NcXctDbq68rb2/eblbNh54FZ/7aeSID7a0RyegllqsNiNgorlG6qnd/ClGQ5uGp3m1nxsq4sXmqc0HUqcnerpif6imQNpo9i2jF5Veq/HqrdnC8+aG/bGK0HrAAf6K85JPjNo/9iCX3eleF/VdlX27P/6mT/Thj8mFxuaXcH1Zt3y2L1S23Nrs6lWsbCKKR1kSnMYSZU7HeDrDQXrcqcL89bAUKf4vWYj4VMlaY5YmlpNjA3b3jGy7XycH9zo95oNbjebNSKmFDsqVaSmSPwKzHVcWcu9p/RGoufaW0Q8JzmPCzzxBP+8gUQxSFjPnvcbE89/4fsHzyv55nG0OidkCpvNub+Wm8P2DkjzvlYHjjGHt7Xa7OfPiwL0qxWfLag9/qb0wZ7UHTzWqcO9kDubpT4Jlm+WhTl+P3BfUs0R71yV9dv2Cn/0TnX+/Bsyto5H9gakZWvr7+fEatsm7OhHTDUg8X9siBsnmbEDvU2mrGxwdoXb7kr7ez+S7aIN7bd9QvbwCyB3+Ye7ksWeb/u2PaC0Aq7VJ+8jOHcfwXjwaeZvmQ6fWj7tCw8XGJtsC3p3hL788FgOXiwhwL6SBwhO6c02lWAhmljWXNKjX3MEXkP/lRXDBEaadDE4eBIF9AHEekCvzdqM0C1STzAXxxwVT1WN31WxcGoIwpszg5sD/br2Tw1vs60weyWg+uqm9kqytwvKapXlQ/5hianBjUub6FCWrrZ7mnRidNDvc2HWa1YqDM+MNcH5Z3YDTMUv77GT3JTHWl+0ELN6xqnZRVd5lWNWk0Yxrljg/j0FsSXQByU2YQrbSHUu2+pWK04m5viaKZ3325ylpRz/755yr/qb6VqoaZS04KkbkFz4LzUpYysRIDxNhlvZmrvGwE59CQSDUc66K3ikIPjgVwQncNkV+ys8WZ7pI4PuCtR99ZMUPL1KFkUus/N3sW9ZpAm5E3Y52QbJyPleIEJsjht7H0N6wi1tWPzl10jBaK62TRvf8pY6S8r20JN/8Y1V71VNu03k2TZN46XbwTVcFpMD7aF20ua8y2TGRuEzzGqb4SyTCgEXyGH6Y2OwzQ2jbd/XhvBh09nHMUTbjpg5zA6TzLTAAHGqYalg8FwzVK4kiLZJmIz7935LP/eeHHTmHgutjDwxT5QIHmOcNzf38cljTmuvhTix1mPM/rKhmMJG44EK4G2d5/pKFWktYgPujPXokU3o0260V01qbvq6ibmNWcBLfSDtsM9uG93uqKxKWcz3p0dbc6rzHJ1ED1RvCeV9Hi6WszmV1THDWnTtQVys/zkZkTGR7NHj96sb9qnf3WgIUPx7FD1f20amsFOvGNDY+/vM43g/h1323+Z0auVM4JbN+QX2G1fNBvyS6SXDzgqK4d1W1SBNrRp9VX88Y15Y3ua1vi5Up4WfEejde3n/dqMi3e1XzfxkNeruksReuvx4sCw7FY5A7sakNXgQdNBD/o36gIVm36jaMWYYV63VJZh+8r27msVLMbYIlWRBW86wFQ0OfYT0gy1KNpGFs0USLRoNDYLWOpmQWHahMrdaQd60rLdEmZyCauUjV16Q/JVTgzq8j8o8YC39X7UQ/dkbO6k6Abz2OrBh3yk217PsJ5xPr9UBCaoM6fUmWNREQVbKOkdAXXgiKPiE0vYQgrHsOrPOty3quDeODeOBRGAZPfZ+iERX/bI/sgXy3vJOYkc69l6yWF3R4/s2o6kWsplzNg4+Hk8HcwOeBvh/rLet1h/BCeJgz3HQE37TIkbrWatgpI2Xa/thXr2ToZ4ZHCOEid84rrGBm7Kxyjny1N2B8KXM07pvXbYsHe1O8EOXZ0xRjqPO+KYVjpPla5edvPnapcp11py+2CquZuHk9TyqjmNyje10RxnJ9+MT0evG51PbWvtL01dd878jG951HOvkvDuETHSrDOsNtXOTW0lk9SdqcgRZ4udPGU+3Z6ZyipBH3CbPOqW8aT1yxAPimUxNQJ6bhhytWtknmkYfXFSq+cf1c03zqTMSfxUcROjisvOcRtxNubONeNpMQGajHf5FuPRv6n16dcd9b0Z4cctppA0B0WVr5W6P3gbgTqAMKg1/+1av4bORXnT4bbeUgVRUnfLpypuuqT+5OMA6g9qXx7nJJ1UYk3bMI+tD7TLnNCOZHdvk+Tb6vYDCcenhWH0pVSzRRzu1sH7GgXtkfV4VV+LXFA/3ojUQIJlqzYm1c5VxRHOma7Embru2TrLrwt/QcM/XZ/fe3hPvn0wyCBrrcUZlhRjM6YJKczCUfVt6/RYm55BZ3xML0CqzcmykqRIh61LHRQ324X9/0B6q0VgrPKNML0QSzFjgXfB2l2FA8yHKoWS1K1MnEn6EH7XTH2NVGMM8UnrClqWTGfTMWk7D4b7y9l5oXycwKZi3LXy4s2I/r1JcZpkHNCW6l1uXKhReLCYuRSV4Dlry5C0dP6AnafT/uEqvuBj33rtSiHJj6B7JJBey/jkuDfqi2NaSYbVWns/zkgjhIaYNRacSk16PO2RZFVpF/2D7LBUjh3QXyYS6jC/Oq5TYjkfLq0bHYX6cqL7sunIRjY419seHZF20W9r4lO9FOoAzu09hkXfNNadGYvg/nslFfCBQbvGrCk23a0f54PZ7kitglnrI3VkiRrh1uSxdSD7VTSe8f7VzhtezuvputzZyWmSkQhYxoodZn2xfhvb6qQKwdtLuK6/uVH0iNHaEs21uo3bBKCEQ5sOTwFxIO5ZtUQl9/RXaunrVgEziG4Vf+r4wrfVsenhrBOoGZraM/Pz+otGwC2UG6N2rMYxsjtbkH1tiw8uBtNrFWzOqscNrt8+LNXFcpvFXTxZXOhG0CARFRbYUiDqXwpOIO4B9uisPr5NYpo4+AARYelZ3/7WTJcPXVDAbgoQ3ywVXFDTYPAotgun3QX5Ij09uLdajImv2ZZlqXtYVXjlosZ/AbcrfABUPFwd9j9w/fUasNRx40i+UFOOJnIxiKvAfIYkwRpwtUdSGf8prYlvrPUQ05b68j5pIate2cMJYt8wT884BN1Nb9U41BK1DlKXGrFtw40gVkciX2vrirdXmt3YDW6l9V+DT4HzqCsoFSd/AP1mQeyrw4kxIx6Q5jmmVZfZaKurNdvcVwXYNnBRTJNzFUxQ3aKteWF9/TZ7bK6O7D+gHhKGNT01IjnSWsrL8TS+v6hilcMFyUYkc+R1ty+L/cXWXHX0uYD54S1nnpVCapilN7ND4EbbPYUqFIzXxkUytT+q5itVHis2Q4ggdqAKBnpPHW1iD3EVf0LoqzcGN02BSSQnrKt1jUMK31/1P1FrI3Nt2XKspDTS/Wx4HTjYWg1sTJsduXWzQ9xsiq5aCpW6J0yseG2Iqs1nlX4/JpV0hhsRGa2bC7AKtdTMwNHrhSGjZYEVslq/YsOe7fpVqfSrVTd/olaWq9a5NaHSFdWuaN2CI5nt+7MdTfugc9DQTMlqLk55Ci4wBauuZomB5p7Z04V5sb6/v0Wjr6VA4gg18R1cCoayMncW/1w35//a3YBgDfvlfMXbKds2N2E9tp+IlP6mYn6AAxu9czClxFSM6O9IfP2efr5+L76+wu/VDe8iP5vXQcn1vn6zE613+B8bUcgwO15z9N3bSte+6gwjcBiA0396B6njTcFoHjYlF9iUfJ2xR4gPvB1JLXgyXqnqRfvwAR7bZvmz+ipYsd++4HXTF1uunRVbLJvVPbGCDwg7l846BsGdu2rFfitt3EszplQTHL2iBEgwzCXVfnHBe7atzeHC3NpVW6eF2iCt94qLWo3p7BUXbf3m5vYuXygaLPbZaUKR5cuE86fGMd27j9OkqmFqfDy+if80nTu1tyIbf4jc853TCsONhvjQuS1BsBT8jbKFeIJzyWpLln2J8PEvSSC8RfnzuvfNWlm04e5c/+/yylF30m9db4/xI+q3D5Ci6mleDQNEEAgoimvh3s/f6iPk93X8YV75PkRYDf2fpf6zrVv+K2/5j5TR6e3VbXyWZoVfJojvYQdREbqlk0ZZksky8x2EFaXqRgfNdd7k78M0o6pTozovIZAeIq84SeQUQeoUaZp7XuBHYeinme/ZueWnVpZ5TmqVvkOoO5lTyCCXvuWmVB0xzaY+P7WD3C5lYcvMlW5Qhmhr4flO4rpWKYPAcoI8tGVepI6TWKWb2E7kEgZRmMnIR31XRn1uWTiuLGRZ2ElQRmlYFEGRukmQWWVU2L4EPg6hmzq2V2RFlqa+a/mhE6SlZ5ceSQXin7cM9r/5X9Ed3W6X30IMd/0vC3zHpS4qXSeQeV56oZ1YeSrdMLWSIEjQSjvyk4zGREaBcwdi+W9qaZeYaERtWSZBIR0Mk0skVFienxYI2pXbkR3aeZT5RVmEtmsj6q/tWmFYepbthAFIkegkCokaZUHFc5mEXhYWee4UmUyKsktsSRIGWSJlWlDXeE4QFqmdBXZROtJK8sD1Czt3Ul+GaRJEaRR6URm4dmGF0nNl4oSeZ8lSejmRCvWknzmJ53oFoSIDH6GBusTo+ETchZtEvvQ5vlYeFVGYlpGMZE7UW4ala+dpLsMosd0gK6I8cWzbSb3SSsPMshLfIgwJq4DDNAUJwuQEWWQViVV4JYj1lw6x2uX/+H8derb+c5QSzw79MAidtJRl5PtpUGaZZbthGVhR4uWWk6aIJhSGUZS5RPI0q8uURjYiQqH5HX2E5v/nO6w7LSzLsyOPGCvCpBZ2RsQBkkkkzevUDz3XQjSoHMHO0igCI6P1IExdajyVL22LGJ3n25ETeXaRBUVEzM32PZlZKZF3aqelFRALdPIyDJ1cZo5b0hxwif3lrp96lkPztzt1LCsjyDQ9qe8t13KLKCNipnmW+r4kQKnrSpqqLmKk0tQqU0/aNInDpPTpEzd38jQhGk+9IghoPgdeJEPi0XlmyyCRNMJhTnyZWJaT2aHnJ1QbzZOAuIJjZ7Lw0tzf4PWWbYcOIrolAU0gWmksy6X5n3hl6sqMlpU0jyLiFq7rRh5NaNf1QztIyjS3AwTVIswzAlEEMoo86gBJlJLRHE8j4i9lkluBbzuekwVW6CcykBkiBYdpEbm02pW57fuehSn46zom6fr39f68L77g53/yczHC8y/8vBrFvynZ5fc1PJn9ulbyJ47fR+u+WNTv/8nvvzDeX9H7af3+F35fjKr34ja14eDEdixhOxywdngjJlTNeGS4AFmODBcgychwATKrEwGJVM0bD5Fsmq9sh6bVKD4ZipL/TkbVhpLeZxKrmETgRWwjislh8VDqwKEnCzEdxidT0ZO7i4GzO+1/6Q2pKrXPJHd73u50gGvcpc7qFQO7v0t/Zf8f8kvEuFUWzeNRx+tswABWcW/18OFy9BbxpGej/u561P8yG4nVToI9tfFbQuvhwx7+bI+dXvT7e8sRQdHwx9XW8tUo/j7rTUZ82+90FF+NcKo+5wd7KPJR41h98ciRj3t1khDiiN+IdI2Q33395qBnhgxX8cIRUrx6L45ur7PQda5urxNgGaZZ52EV4eEjUSrY6y+R1ziWLu+9tIJWzGfL2KofX65XVerj0SzUzYZpQlL5ry+f1Tm1U33tT3i5Lsvx+3jVDSOx6FagHeVyVBZEhJ3MsG1yv2c9LHZ2iN4sq3PoMZtOru6dFVmWnO2Vtm9ZtSaFozDz4OMiWdxbqpgOOK7ciHWAukXz2pFxbxk3adEN7VaFhIH/ANI/X7LnY2G4LlX5avL+w+2zZfgnggKohlCJY31OqFFpe6jlAawdFHTQsq3GH+qUSu6tDqeYp1PM07ajVNtiT6lwehrDxedb+jOwLfUr9a+jf11reLjl81g2pqe91SDsf2kjOi89Sn5cxouTMfx/0M/ARuytfKQia/XfwoWhyOIjM4PKHLajjnn0ZxBTs4DFYvg2ngl+opJv40w7ay0QE2dMP073c2r6onEHO43L0ckC/mAJjZUYK2eaR/XzLB7h/SFqnKkaZ0AbKUSI4FSc3LR7wuOeIBQ/ND1vUbdTD025g6fcwYPp8HBrAfXubfyvxUlvqjpuuMPPLj/fwNTnbXw6QofB+9fbeI7nm0tMj5sWqZgTqC826GjLDOepb0Q0aUUmQYSaog7KUUfbWAmuka/e4GJAY3dct3AMB4EPp4dV1y+VW9/z8bS32qsAi+neeLv/XqJKXWYwoPYWRD6D4WGNMBtBcaqaMzfGrLpRXEv5/GmxseZGfjvASnU+y60qhGJYMH6cYfumbvdUGxUVJ6DElYA7NkJkAbvYPbuDEQ0VZSKYjAxFG9fLxXhVdELBcMzHqyZMS9WG+gDHYEbNSCw6od6IsAz/O0Rj48PqRgOP+iPYz7WQOdwYn8We8YEY703h1Zq9nzfGYmYJ43lAdDNtkdmA5s2U/tzULk/fz8qq6bWn/noJaLN3yqj8yFBtyzGVYasqfGOeTLQ8rht9C1iGDcKk6d0KiY1zw34nUA+heFSF6OkE5umc0ukQK3xolEwWRZJf3ctImjNv129g2AnJI4omKM8tcXa2xuipo/N8PLLMpckP+p1oPZtzXM2ChRFaZyoUazkYi3rI2KeVGW+Ho/7wKdFIn+ap6+JFxYcUMbUYU8HTuuYLRcWkTDozAvm0xoFe1BJDUQkbi1Y8HwT+acSMZSsMULubaAQqSxxDUDPjgnGrYJ5CTUpHWwPJno96PonpvqCmIZ7s2UeKBVKQAIxSxwbAbYcYPS0lwipB82sOINaE98GBRe/DjeFYwRC2jNPYVSOiLYwgX1VooBWAsItuavUUxz6tljduuPdzfPh4caCfIEYjWML25h6Peqy91N3y3FRfnpjqy2tTfXlRJ0LDuOjpaKszvsonOG5cUYuezZ9Nvz2+o0e+lje+9cWPcIGyzap8Fr8mVaPCaXeszrb7e09GCHZDfVWdthW4crza11Upg3M+TW/uAVX3OnBLic/1D7RDLurS8QWXh21Y+7Su+cjWHz0f3dzcqDPMzeui1b2Ogj1ILbTd75+IbME3R+vblXBpg1vkS4hCVT7ukVVvc/0E7yx94+oBvEDg/juiFSzFf+INy3DZ19xuMmzI2n6mUOLxkxE1H+f6hrOpcvsJ82m/Gy8P+hJp211XU5Xl0af8H4nb/Bq9GG1xapT1FrvswyjrjXdXzcX5Lc6MqEVXB09G7B0GznmfjD7Pd9GafRdd1b6LKicaK8Fe+theoNhmjbvhn6j2vTDV7U7EG+UeBO2YkrZP7UCDxmyo1Et2E5xnZ71yl51FZL31rmoesrLe1WDUh7M30rsH6BC8H/X7n+uM6B7xiQe62inB5hqT3dnn1yP7HWdEOujjNhW6dhs06rgNGim3QbXPoJHyGdS4EXqDrBWbpfzHboS6nn5Ouzf5FFVv9fOz1QVRbZODRoEwuTULZVPGDhMFmFtvtUvL3vabFc0txEXtrpHobSxyxViL+JeZuvq3aFwAwSP9Sjz4azyXtmcYs//CslFJcv+CROjDEf/Ee7aMdsraice7WY8tJVaPZwf6WPPwi8oh0D7hPxGYRY2HPaI4Zbue9ebErOGTAyQz31NOOGqueqmZ6vlNvO4hTizz1cvb3S5qG5srwwte3Zg07p3vELAYc1icxdpleqkqJXZxTm+ej3Z2zm535hVb7PH0/Tsrthth8oxIPiV2c06t2DuH1b7pdImG+JyGeHKz7ZKGyVVPt/lTUqT93+1OaX43d0qvR7e5U7rSs6fxb1Ru8xYzbbzFwFXQEkwMDAwceQV2pTiy5mSLioEtjfswMPRc7+yM6Gdyu3uPU+3eY5u7o1NiVEqz+rXiGppZiOrFm/42t0dwebSlMWNGfoUlHDjDtI0eXo92FVNWjSrAlUfxarBg3pz1RsRr98Z73ML1AF5wJnsz2NXuJTwxyt0rNS8mu3OEAEfOHK5XiHHT5DlsNYjmhjgXl7WrHqPzm5VGbC4d1WCsKXtE2RPKvsKAzHlFWas5yoZQQGW2uwBWlzxbJwqZ3nQw7u/21rSY7M332KXN5d4Rza/LwZE4pgL53gqIX9Dj+W6K6OFZ72z3GDHCkUMPr+kh3T3rtOkCUbvFk7v7ejFduXy+65baGM++9zCm3HsPlYi0P23c7laeUubbnbicKicujT+CU3FCHHu76xSagJpIP3yes5QaUWsLopUgyKzssQJw0Hh6uL4umP0pLxfzlueMdjPAc/4NFxddjx41fzEhLfenjUuMDfcgk9o9SNeDh+Goo2rCLc45aiO22tEfvNauNhy7sQez+jZRE0jgZFFHmhpexwUtG49prTiwxELf7Ln1Jsnf4XOj2O5zo+iy999U9qbPDc7ubl28+ZT3jNOPe884rbxn3MlTh+H2Y/sdHVKmThtnGobnXiXgILmrVBdx2rjVOO2RJPGE//98hDfsTuPUdKcxr7xoEMLKsKr2GbfNacapEedrZNhXbjeKb4ex+t9smf+gOetgdQo7ZQtah8aLIkeIoeq6dZL/sV5qd7Ebt6pvuWxNecl4auZUFp9G1nkyfzN7Ch6wRUk2TUQJD/QA4j2Zd6pnWy5nZxxTrYMwbyg9YmV6sa9Q07p0HWBPeU2fj8oJAt6IyoPB9XXnOsHT2XRF4vHyH4TeHvCro4qYh0X1XmVbH928+cSeL/odtVPvJxQJrX/oN2yikVqs+Ohym4HqIs6bWzEkKW8EUyjqO0T3lJ27vubUjrgAmVnu8kWWDO6i2d7fEo2fJIXUuEZKF1morzSGfDx6o25IjE1PAnz/pZ5HrSq3tFMo4TVRv4rCZobN5MToT3TbflPuxnTxHbfvcPTVjf16T6O6r9CoMKseLgX8k/cKeLBZlr1/f9qvbxSdxh+UynFACl89f5daa8ljwwHC3HCAMG/5kaEUriDNb1petONZL++4a2GlJ2/5O9F4XMbwOVFvQjR21xuuMo7Ehv+PLTfy+GLBzk61/Q8HItrZzad8hZiOaVquPHCrdJut+Gr2HfXu6ey8WDQ3sj8olbLlCkRMibjrPiTSdHD/WV15Hu/seAH8vm851eXQUETi2O+HUWTEKpDrhkZcp/HjJe+SPRkNoKDuLfoHKmOBvbjFgNSu+t5UTbm0TrewVz1622RUGqsRMqzXukRv+CCDJ4/2q5tNXyZHf4+nko/48bjc79DOJ/16TJRfj9Y9yEnnbmOzQBXtu40w0SYdtODLVAbvBzNYVsxgZjIBeLTr8S7YVQ92uTxHBWt+I5PhrI1LAaSsmIVppUZx45b6ejDZnXWu+/VOt1yR1A7SG6V92fB7GmtiJyPjTirVgJlb3515sCiWhN+DW+4tLYllntYu3xSy1HjNa9hryDo26jtcdYMpreCmcuP6qFh2LzcthTGpjAB+2c4OLYVZs6XCo0PiJnvLq7ZX1v+QojTjgVmC76DQcmZkjggXZZkzJz3vkm/DzFuze6mcoZpZJbIujXGsL6hsYSPswn9nZ77fFvk7N2nundPgz8SRQQ5z47nh/UfKiWgX9Hmf56VS5i77+x35XqsE+prvZX25t7rum9/8bbbw/59qz0/muccr89zjvXHu0SwrP7SicvQg2cElzUcFu/ns8tX5eLpeypZw1tl7ZEN7bHnCPGahZ+8rWsUhd5KgsAliadactORHKPYkwD14z+wa/hBUHEAa4QfvwbiJPsfblUyAM27WzVgWHMXZY6rqgD7F5sVjRx54PjZmHus+ivqV+aDHG81Vvi1hzFe/dCIrtMEtssfvR7u7tfWb2z8w0q4b4H5xXUnY322Vtvt7r2qjU7f10nU9vCTB4XQwH9DDEU6BThHXFheh4nOi/sN28ApNsb/Peke802nIkGn7mkT7agj2N9eQB38aoW4kdQh7Yh3wmFtfPFzBDkCfdBFKs/gnPp0iBkSpklKGqZ1uB6mdfYRYpneIb1xT3OLRo2LnFX0Am4feh/fvJJHB+3cOx3WnGQ820NcvZvxirV7MwEHAaerlczmYweKmOjZY7s1oQI94VwrsfG+CIRisqSuPer1sb93f5R486s1R4jzOB5cijfO9y8OMMs932cPvUW+8e9RLd1OEc6EUbxLN6OF0t5cMjnpXu6eQ/T4b83qnOenNGibTW1L1N71tay+Y9NrcBKaBKk1H6L3ViWMPdxAkkxgn1IeVDoe8RZqjt/qSoh5hVIbiOpIRzE5+Gn08whlO1mrnYaQeZsX4wlRxzmFBVJPeWctdaoGdvW5ghsaUigh3t7faM7QL9OKK8ld7NGjoTDhzWgymtXOLC1OyLg0RpFSydHkjnuM69bpX4jp174odPyhxWhjRTG6Xfp5/Uto5q6WdlpsHfcinJl9bFqK5jI7Rwsx3tLgcpEbiSbIsDs708vGhK7g/35QBn9+Ir9eKZV5Wl7Lr1ebib77q9N3ob7n9UvxNtwecf7OaIMsS6RRR5rpFnrpRUuS+40cWcfosk4EM88wLcY/DCXCRSCapF7pu2bod4xo3BWg9yP+HesUPPL9rj++WdhRYme+nRW6RKiilndte4kuZlo6fJ1Fhu74XWG5glXbgB0Xi54Uj3cTJncT1XVsmhZ2UAbWbVj7bdh0nDa3CDlPLipywkL70k1CmGQHJLK/o2t77kVO6fmD7ReqnmXTDMPCl5RCmWZTRo5sWSeAEjp8lThS6VhgEYZTZheUlVibzwElyGlk7K/wgc2iQyjzNbUdmNFhBFiZ5FNInkZeW0rHKxHYhQP84ijduKX43Eh/MccmDMHXTPAtKK0+oj0pJY4oBJlwSSTSRu77tBdKViWeVNPZWlNp54qBDbFkEUZZRA0Jb+m5WFlGSW1SCeppoJfVtXFFzssyRfJvB89OoOy5BlARWKvmShOV5TlIEWZSXLlFdEMnMt20ZBp6dZLi3EEmXOoN6JMiJIAnryCmkXVJXBUStUSClG+VF4Ehqghv5WW7bfhQGtkNDRJRtuXx1pDUuwb9JmKH1b/1n07j0xZsN853K/OliVOlbH9je54Ao7QYWP89MIfZb03jn+1ETfvSwiT2qmNNL4/JBX3zTfEcf/lWnXJq4Xzc2QGFf/GGUdAzR6ueWoPzdaH8O9XqX/vclnMkudhf8NI7npKwTasTqd6dfwo86ZYyNjAQZS2oJMhZfIi4YZSTiJWckX0LOpYwZ4YyMGWWskZER2sjIKGOEjDVhjow1ZZTIGBklJsgoDShXyJhQbyKDMK1Wacq9okYjd/KlYeXyp7kpyTGCY+lJUZx43vCa7U7p0R/GljAizb8btQVM7qYpPPmip/iOwhipqYqCtsTzeHeq3iQqRR3N/v+oX07Z4qPRwupT9FMc3PEObUxipzpRTypJ4LftJmKvsx6jo+61uyTuj5ffHh+wWQYtkr9/7KvpLV815PHPkeEBp9oifkQqRjceKCvutc+ZJVTTAlanyRRbUewGGXEQ68Dzhsu23jR+8Hp8epxD4RHG3qXyDiDa1kT3sPuTjaCO5sUR9EEOGG34jLm+XiCGfNsNp3bUAUSTMXt5mu4dvX76/Pk91EV6LWH74IsP05PV8ObBvcvxanQPoYM5dC4c7c1nyzH3CKJR/pcRyBpzuWNgerJ4bB9Y9Y76EI7nCqUwTvVg/jLa3NP+6D343LgH/xF3DTn9zT/LXQPM/Ngbd+MioeUcAdY4lWFfUdnl3cDJwO2OBTZ14GLziKI6MSn0+UR9XlLs6yfzuKTYbxJ3dz2QG64H/g7fAS3jt9pzAOmsdX8d1F4CKLO+zaJzeV+ZXQd8Neo9HZmuA3rbZilvNtACT0P02wgD9PvIBPX7SAHiJr8Zben2P0dVL/9zVI/iuxFP8v4hYfBjHWTx1+2MovZGBiZTdc0Po96HV9Rs3vJQGxXmHseKNXniwD+zyyRi1kV/F1NgK4bUIWBUX/ydUncmP/NOeUHiTJGTMJaUbpjgNm2ZS68Is9xySFZ0b3UwYBk3V4MNUSgtfJI8yyjP0jTJPBJ0fBl5WRGSiGQFFq54ZnkqCTCJ45FHwlpoe6ntl6EdROHG1f7QgQeEgARTJyPh1ssTt6QaSGq1rTAJy9wOUhqMxA89z7X5JjCJb2WZ2lbupiFEyKKMPyDwiIlmUkR+IlOSljMrsC2/8F03iIokc1zHLaia0nIjktlk6YURoW87JIqRFGdHnmUXkIx1MMyDkxNDb7FCH1J5EuBSbZYXoY97224kQ7dIeaN1rylduK4Dmc+yrSIMZeiXnhuUSWQlaVm4GWklQ2FUTlJUBvk1SEhSL50SuKMT8ohWkazM0Xefg8pwSPO7jLffhZT9w79VwVyUuBb7Ba/aMFzeqpZ/oUSxJhD9tHr2IW0YQuDSlAGTOuFA1DDkwcwUB9e1jDeK17trftLCFjyk744aWatOa1FrVVbS2WnMUhYCSe5eUXqO9KmAae7uKaVzpOdihvSc0kdI5wh409/NKX2J9FHz/hzpywZgivS5SKr6zpBOiWFq+MdInymElDOvUkUZLtlU+xgbIJ2z7GSq4ntO83vLP9c4yF7MZoYH2eMbkuanZXXV+AvmvYtSXzW2tEefUl1ZXpbxaC2SkhZkMeMxNTwtRGXqBaQl0QRJojTDZWuLyDnKQyckZccvnLT0pZN7pGhaMpSW7bghqbClX3hOEMDSM1N4JAezslIijFmbEzehWUm8LnMsLygKqMmO5eKCd1kEJWmzHs1V6ZOen/lZEbmJm0LBd6zUyyMAMO/c31YuTfMgyNIy8kLS4cC9yqCA2ppmWZ7ZxF1C4hop9HPqqlnZ4rqf6AU7JNU3SBIn9Xw78csgIn5C819GgYs78EFXuSQVkdT2NMrSoKAZn5K6nLqhJIYf2ikutpO2KAk96txcOpmEDxWPnqMkI93fl12OSjymKEPHy5w8gQoeBWVI6jGp26SnkjaaySBwPVLLac0PC8+l/sw9NwskcUSftOLOqlBfWF8i+FsZT9ZiVMZXa1F2qCPM0simdiaOA84UWqWXU/MLzyLea+el7ckygBsDgkZKNunm0NFtQi8NSIF2kix3Etzat4hiEurHwA1IF3Uc2wqKzHMwuJOKespt1ENjEZI27uRhZntW5lCbSNGnbrK8pMQORVokMixofZEygMYd2b5XlGkS2WVklWGSeKHtEgumJYl4qOUmYRbkxGSxlEm/S13d92HqRCkWKZ960g1ovU6DIC8I/TyjIfYlLQJWkXhOUaS+zDHWrhPRgunlaRZFrpOkQehHfkkYuMT5FfWVber7zF527NL2afHLksxypZcEWUlgSCJgbxvUtU4ahg5N1iKi0fd8r0udNBaZ75aWH2al65VlQg1xElAmLZlUSxi6QeKw/wcbbnpy1JuUhZWlOZY9QtUvLFp0/dx3fRJIyjBIZSFpFXeT0t7YggqTFJ5RPGmVRKkJUWdqF2lYYI7mHhhLiq2YqCyIJkLfLewoszy3LKPIlrT20QpIcKQdBHA0Q0sq2BA2gnyHaIhX6K3UPcIlhS6/S3Jae9MwT7HjSMNbEln4SeE4WUQSCo0fLcJ56qSUzqVFK73vRFmWBBbxGaIvaiLxGssiJuH7oUuzPCOCpx+SdQhRX4ahXZaylDnINvQkUaBv0SCQTOSGJVP8aUXxV9soPnQsIgQ7TH0MZFRIRwa26yXEJdws8yKXRiEPcycvidRtKwkd17WzhPhWCCdOYAEe8dwklJ6TJFRA0jBmUZgScwmJy5XUgwFNyrSUWZBGBQ068RRinmVGdSfdGfHfBSfPrJDYbIA9R89KA49E28LLQf5RmvvUmTTnAumoGXPV4df/2Shiv6/wMhfCWSR9O3Lt0CdOSnwryWzLDeyc+JgTkqBGGBGs1AuDyCd+T+Uty9/YTAztpChcjIss8sin0ZLEjCWQy/wkckKPssuAFyrbz2xiEsQuaCl0cyKlkJQBJ7XLgGTEnCTgMPes3PZpUkVOGtECWgaZT3lu4Fp+4hV+SC32pAQRplEZyo31gjhYQUBzj9rtyCIj0Zvk04Qk5IBKl3lJ3xI6liTOGKR2klgWHKqkIF7MMIj6Ocmd9Jr0DK/w0owW2zwMExkQqyiIgZAgLkuS5WmiWn5ACgitiMSH8tAKI3nbjFzD0XPJ5pTfJfOeVl2LKTzgLnsfpuPl6pX0/APS5/nZCd2DhX72pH0wHYl0QWrifDaboODCPshKI4vKU9bEzCJ1gLJOcQyVzemTM6qlFNAFD36F5o2HX0bVQXkO2fp/VaL17j86Z+rv3s0Xs9Xs3bsDXAkTLGizqr88mJf1JcKjDQHd8OOgdotO7MCRkFQiR7gWTXGH+FkgCD/phMTCpaBJH9B6EITCkSEkLWKfw7643Ki76ycitKprTudl7TXkVda68tT/oHyE+K6Qlgj5gjrb0h7F1vVRyfFHkHyikrZOPlVJqZNfqaSjk8cq6Q5hLVwbSh+R/v3kYCWeHizEVwdTcVwF+NWi7Im+fiXGwxtcHq6T2ggYGBUNNqsGk0WDxbTBYHxDQ5QVy6XaNGn7jLB9+IwQq0Hs9i/Lk8UwLvYJWdV9yi7LODun0sXD0GJHNVS6GMZnsx4e9pzhW/4N9a/tVg/+UNjqytERNfgJNfjpwZgavqSGJ50b/coRjgagnAuLGZzvWI97q/grbGSP1YVN27NDD9M16h8UD11+P307fguv9PQmIupwIgfvfH73k/GtdInFUBEr7B8YnzlO5JFsSPygXzvJPoOprdcfrAbJYDbgJl9bh0m8FLiAPcb7qXAs6HgL0vmym0W8GKhRurYoc6oST67hqWCsEk+v4StkqRJfUSKJE5U4vtZ+KjDsPOSwsurf8I3vpwiTRER0iR7fuPqOLyyh/9evL78rvy31mXRa3nbagTlzXtJKd7Z1qpr7uieBcIXtCFvYlvCF7Ql6lgQ3Ep6QwqaXtghpZh6XWzemuvVpZy5+v/JArpzG6r3jFW5L9vriYntlx2XtYrYX7RYDr/8l1aRuXJcf3xc7OTkuh+Lkohx23b247Jajnij3VLw85U4JLmRqkGcgCPNyMG+IPdkO+Dm4CN6/vvW9ze9fbLw/OaEuRcd66GmP+FNAvY08R2f7nBNSe6gAcm2VG9H/AnyET7l8wF8HKOlwLo8X5VDpsKrQUXC4BpTkMjYPbkh5eKNwURUACuWjpMp18P+IMfVF87VdfT1s+rBLDrjfI55u7uiULbIo6u9flDQiahj64quN717f6buf7rBAWaJhOqLhMaJhJ0LiuNij9Qrk/+ouix5JLSREkchFlbshCbgkQlPljm8F0o9sWowIRuSSqC+IeJrjnfdlc0tXEx+8FBSPV28Xb6cHtnreWVz/a7UzPZCc7K2u/7Xo01tHv51eL3b+NT1Yve1RuWllqP3DJxdUmmF6Qf3u7gtqdTd4ZMXGUq+y7HivWt0jnSXjvbqYq/OcuJEBVI5LpdD7IQ2G31plRxYtsyOb1tmRxOGCQwvPyP3MpZZwrddaQrJebAm7erUlrOrllvD5jPX2h23rraWsUBcAplDgtWVcp21eepI6LXFVQWR12sFdSDGq064o466rOU8tsNWOpbtXiEn8E5iZuIpf8e9p/IR/5/Fr/s3jp/x7FH+F366DLJ9ZZm0vhXVzwDRKqIqsP6C2ntJ8Gw4mIqff/mBE6+giHsHwkZE/Q8RU2+KLGNTa6U0bY0geDYAFL7wAAGNq2K8BwJzwGg6uxBFm9aAkANO4pNavqUcYwIwBzHj1Xtzc1Aun7lha49fVCjySgwxVVGM8GA2mdcodLAbLOmUNxoPZtbW5TP9Q3s1DjV6kxZaFvFq4fyzjtBRvPrp8f4fl+1kZG/zlgzrHPPDdm/ow1nDbJnd3HbnLGUm67PHDEk6rBja7aBfflo2XlmJn9fZfxc5CfP9J/vAZsjzxyZefwW++uQu/sX2T30Bc/r4twH/fFuC/bwvw30OA/5jEvpWFtBjIZ0nqd2UXL29nF13ReqtY7bumWJ2wYG37EI6/LSvhOOGraidKYqARk0OI0HDcyKWWzBupVM/bhVtLkrVQ3IMwAj7Ppd2wEcappFNJZSipJAFfSGfIsvf4bW96/S8GHOwWupAPwZIECWnjAB73uQfPwHMG1APJkMTsSvqewtvWGbwqzE6KL91h/98Sv7sSd2civywrufQjMremNTWT6/J68v51u35/nnsHHeL/1pjS32BKL0eJffBjiV8p3YNEPXn+wZKfsCMw4idS7A/WKu8d3qcj9Yz8s5FYjOfFeW771sGbstLuv/587R6BE0m7/6vR7v8o4414LqudnQfZ4mq+miHyzOox/C0hVcUN/bmMP9wwCn+WLbMIZOH6DZr/bDJLVr7bMAH4AmG5XK06teu3lm/HxsJDvDPqxqAZB0rT2b1XP37/NU5Wfyu7DjIdUgF/A8+II8bx9zL+E9fx/sm/ENPFL+rR821JxE8Zv6oMxwpD4nqRRyJwFNGscCw7DIRHqiXNKj+wiK59hx4hYJPCiQJeSFKz79ErkvucSPie7UC8t+2IOGUY0nyxosgjIF8oIL4d0CdRZPnCiUJJQrXlBK5wSVYMBZitLTxJGUQvwnM8TwrftgObXlnQ2TwXfrgCl2RXKQmS5wWBFJHEdBfFRDXMJZQJH9+F4uDTzPRsfOfKyLGEE9ohwbAt16LmRAADw0yqldARXhBRW9zIwUy3PeL3nvQimtOu5ZBK4HkOJraCg0M01CHBQP7+vwRooQBRpzjEWUISFoUfeYS95VIpWqbCULiuQ5j5hCtxPupr6hJp0SB5IUYNY4mdT2oY3kkc1YnIccHNaKRMuXw6adYAECPuE0h3B5ZU7HKUM2y/zpCcEdZpZxjTI62y7Ih0GE9bn3ucYXzuc0bzeaA+nzYWcOPJhqLQdZoFcZddxkKq5EVjSb/Lh+PDJc2r5Jodei6H7LN0WU2vnr2T7NmPCHh/z76pq6KZ08BeTtSapi7coGJzVevDsySWRfppvkkmBhcgFm4fNvNdS5kLnuaD6cAnSvKojCHSLP6BTB8OKdH5e5zanR7CYHAAx5UDJ9jt0a+B5mxSmcoBFBt70XLxr95ij8/o0RUEGX0xjcc7veKE+mJFfwCEHuHJV/02VWZmy9WyojhIwj+bfZGgL9AT/Io6IUGwmuavcqIqG9+2S3CnhP6giUSOC+opqs3j2paoDVVy+709Kg2nQkw6aBOndmJ+ebgkpR2l6e+eIwM/QHGaOVXpccwlVFLwK/2pmE04OJy9N+7fbBleubtQ9AhUBKfZpyyliG6a3lqbvbWFF2Ml32TQ1U2TCS3cRV/QL+wLxBhpWvwhPTcX2huq+nhVbOxk76zgTqS56X4HOl5xawe9lW7lw4dhn6iOOm4n5l41boNv0ptyketrF7lTVDcdDuBN17gffsfP9tqfndafacoGSWOmI9AfVC9oR9AXSVOySA20SAW0SP2zSPWzSO2zSOUjXYX+ndO/lP6d0b9j+ndB/57TP5JtxWv694L+kXArSKoVP9G/V/TvPf37gf59R/9+pH9v4gVE8Wf0QyL4t/RDovf39OMMxUv6cYfiG/rxhuIv+vGH4mv6CYbiD/oJh+Jn+omG4k98TtW8wy/V8xt+qaLf8Us1/RO/VNUv+PWGNHfj3jTGoPZ334iEGMHuMzHDz7ciw8/3Yo2fl2KEn29EiZ+/xAQ/X4sr/PwhTvHzs5jj50+R4+edOMLPb+ISP7+Lc/z8U6T4+QWAGKzNYGcKbKbArhXYkQJbKrATBfZKgT1VYOcKbK7AHimwlwrsuQKbKrBnCuxMg5UMNlNg1wrsSIEtFdiJAnulwJ4qsHMFNldgjxTYSwX2XIFNFdgzBfZYgc00WIfBrhXYkQJbKrATBfZKgT1VYOcKbK7AHimwlwrsuQKbKrBnCuyxAnuhwK41WJfBjhTYUoGdKLBXCuypAjtXYHMF9kiBvVRgzxXYVIE9U2CPFdgLBfa5AjvSYD0GWyqwEwX2SoE9VWDnCmyuwB4psJcK7LkCmyqwZwrssQJ7ocA+V2CfKLClBusz2IkCe6XAniqwcwU2V2CPFNhLBfZcgU0V2DMF9liBvVBgnyuwTxTY1wrsRIMNGOyVAnuqwM4V2FyBPVJgLxXYcwU2VWDPFNhjBfZCgX2uwD5RYF8rsC8U2CsNNmSwpwrsXIHNFdgjBfZSgT1XYFMF9kyBPVZgLxTY5wrsEwX2tQL7QoF9qsCearARg50rsLkCe6TAXiqw5wpsqsCeKbDHCuyFAvtcgX2iwL5WYF8osE8V2K8U2HnFLhSbyhXcIwX3UsE9V3BTBfdMwT1WcC8U3OcK7hMF97WC+0LBfargfqXg/qTg5hVcxaeOFNxLBfdcwU0V3DMF91jBvVBwnyu4TxTc1wruCwX3qYL7lYL7k4L7SsE9quAqRnWp4J4ruKmCe6bgHiu4FwrucwX3iYL7WsF9oeA+VXC/UnB/UnBfKbjvFdzLCq7iVOcKbqrgnim4xwruhYL7XMF9ouC+VnBfKLhPFdyvFNyfFNxXCu57BfcHBfe8gqtYVargnim4xwruhYL7XMF9ouC+VnBfKLhPFdyvFNyfFNxXCu57BfcHBfc7BTet4HrV8ueEuz0G+G0fqwWSDPj7Prg4kozAyz64K5KMyDd9cD0kGaG/+uBGSDJiX/fBJZBkBP/oY/YiyYj+3MesQpIR/rMPakeSEX/XBxEiyQ34rQ/aQJIb8nsfQ4YkN+ifffQkkj9y+yCjU/t6S5XJ/fms3x/0xrHdVzpCX+sBlGXoClOtK/CG1jROBuO7lZ6h9OyupTOUzu5aeo3S67uWHqH06K6lS5Qu71p6gtKTu5a+Qumru5Y+RenTu5aeo/T8rqVzlM7vWvoIpY/uWvoSpS/vWvocpc/vWjpF6fSupWuSH2uVln7/H83/P5r//zXNt6ldYE+HI9VgTwHbC0MOmOMM44x+3GG8xpXQYTyiH38Yl/QTDOMJ/YTD+Ip+omF8is+pmjl+qZ4cv1TREX6ppkv8UlXngnX5OG0U67neFdAK9srYbsjb2z+37PlMW3s+i1h6zuHiEUrs7fXn2M6Y9oW8HyOMiat+TjkXtya270JMW3tpR1tU/y27K8nmZnvI56S8Y5Wpn7X6GakfvR8+aVqmYuA49uGY95/GaNlYtWwJPyBwA7LDHkGufVcs1f1dOLvBFhJfw8X31BZ8n+H7BNGURnia4c8af9T25AwDj+hlMcf48tzDMbptb2/cn016M5FRlxMKiBw2pD+9YGfcx04WvVwL9iUzmWi/J+IKH/DTBG8zOIeivEw90SiMRMm/E3jdP0XptX5C6XJ7XXPUMOMcQJzUX/6iPkCxka5kXVdcFYTLr0RXUjLa3CajAUaX6y5LEHTKV30lkHCk6jNOuETxWZXwXfQeDQ6o4ipOGi9YoIZTMwOHLnpzjGj6SlwxfqfiFE+8yXnaF1ZDcZeTlktTTYC/lf0bwDqfxDTJbN/xEI4Qhx1R4AeuF2JbPnLdwHVt4VsyjOxAesKx3MiRjouDi8h33dB1oogeJZt8BI6QOGeOPI/IKPJtuBfwceAc2r4M3QDGSVYYYcvewSGLEzqu9D0hXWInjhfQV/Ct4Ae2F0RChoEV+I6UNh96EGqeb9GjdNnq2RIycNwwdJzIFY5tebDStnEy4kaROlCxAik9GcCGSjq+TbW5wiaIYQjUhONFFlpE39uR9KwgdHDwYPmhHeJYnFrjS8qVli+iyHaoCpsyfZugEgaO8B0ntBzHpqpo4kgCRlhR70QBNcWn7gwdz4ksoCV9+s920LOuRSWlS2UEepgPLOi9Sx8SMCH51oAMqDd9yw0JaUmZFr2CMw1HBIElPWoszMIiL4qsCK2WbkR9a0sJOyiqy5YODMI8D30fSeqgwJN2SB2BQzDfwrEQjoKiMKIiDkwBqMukFYZUNoqiwCZYGAP6CFcXIxH4foAepq8iT1IdIcyrPN/3IhdGQg4RgWM7PmhDUq84AY2XoF/fC4iYYJvouK5H2FOuF7oebj1Sx7i+TxVwI6gjpM+0EXihI32MAXWxdHFGJGBtbgeR4wvqSofG1sI5WIjrnUSL1C8O0GILOCIWguTQuMrIDeiJSU/K0CLKpK8cBEOVEtZc1FchYFB34gyKugKHX9RkIhwHJ2TUTzRylocG2C6GDaRnYxiIZvl0yg+8iOgKdOyDSKk7qalWQEMXgEppGD2aI8DGCn2HsBN8PcSSOBd0bPSGS+Wo47yIitNIUxcRRXs0OwIcH3pEukEAFHDHxMJU9WwaRS8E8dEDZeH0ix4tGLBZIHRH0pwlJIjiIqrBJlKhXD+gYaIxI8QIqIOvQg++QKhDhUs4gfR4RlnUK0Q1wrMwQjhwpOGFGYlNo0HDTlA9DHFABUIiSUfQbCTSCQPCKQipAcQ4LBF5iOPq8WEn9a8VUFMxIyVmjI1ZQgsR9bgF40d0P3WoA4p3iGAiDHzgUp1OACIjXgSLPOI6hARBx1SizwJMBCJ/+oz6lPqbjSsxT3A5B4eqAYbBYzsXn6akY8HkgaiAGJ90hUs4BUQ01CsucSoHZ7GCWuRH3K3UVT51Co6NnYBaYbPFIZG5iyjS4FU0ZWhEwAIdYoDUSTLilhECFtpLk8km4vBx/EwYEc1FPMhElX5AOAmaSNRZmBHEz3BA7eMo2cXNhcij8SBKIdKxUNS1qI8wSSVzOzsEsjZRoI2o0i76i1rtEsERTRHlEiWD4CIwK4wX9SBha1H9Lg63aaJxW+ByBxaqoeeyLZDwwsClaU4TjnqJ6DtiAgz9gBqgpgORks8NJYHQBcWg04kELTBCiTmG5cRHpDowSmJw1CQrIixtLDHEsEDlxPaJEF3PwlSjaUi9QDAIFV4/AtfHakQNpUaDBoljgB9ECNZYe60zzlSrsxg21RZYp7FCl2IirmiVnAuEDbgU5yIVZ+JYwOH+E/FavBBPxVfiJxa8nrcMncSrbZnvYwi74ocYwq74TgWB/JGDQIo3MYRd8SyGsCu+jSHsiu9jCLviJR96iG/4EEL8xYcC4mvepBd/8Ka5+Jk3scWfvKks3vEmr/gNJ0uP4FXlUDXxmDKOIWsck6xxEYe7x4PfxE8nx8N4cXIxsIYPH0r3Go84+bJ9fpQ4BOMngvaqKus2Zb2mrF+XDZTQqACGFgMclyTsvCfp9QcSVr8jyfRHEkvfkEz6jATSb8X3JIi+JHXsGxJe/iLV6WtSiP4gNednUl7+FO/Ea3VcudN7Er/rixfxk0c4zBRPq+zn8fd98VX8XGW/HjTFe38gz71+Q4iG/bcqGXLSpeQbSkbXf1CDHNJPXgzqmgdN1VyIqvhDV/FGVfGHruIPruKNruKrwTYs/tj5+e2//tj58zYQb3aevf3Xm51vb/v+fHIiacBgpbK9AlVgaH7/PKbR/RK3N+gTquOVSvU7Hz83PqFMbAX2atBPVGn9jTEKZ/rx9fULUMD2MUn149NrbCE+VVWp4tvH6iXlyfD6/cOH6Nj3SF2/fPjQsXQqQEp6t4/Ue1XBS1UBV4fauIKXXMF7XUHTaNU7L3e+efty56+33+z81d+s+P3OD2/f73z39oed78xPy6rExzuu320/Kdmt7jN7dr69L2dGnymMz7bgmZrY/RCPidEsicskxGJm/y6uz0gZ/5Y08e9JDX9POvg3pID/Rdr316R6/xHPOy35mRTwP0n5fkeK90tSukFzcWx7bPR1QSzhAjzoglgC6PNiaDb9FaW3tP5503J807sYRH2ma5N2XjX5W6nDJPNU1WJv1tLrnama1DvukuuUCMgmAjqDrQxS0tWpgFMfoceUKzjTFaRcwZmqAImgvwUrt29M2gYht8EoAljb0TXKiAFolHxGye/3b8OGS9tVccl1OQod30SHnj5FKqogRrGe6F8xEbxqsjRdHBrD/HI7hb/vm+PMq6XqAz71/8hw3hlT3m5638EVtccvb5+P32zH9ocOtnaDrf13YWsP4x82sKXMb27H9q/t2H7XwVY22Mq/C1s5jL/bwJYy/7od26+3Y/tjB1unwdb5u7B1hvGPG9hS5te3Y/vHdmzfdLB1G2zdvwtbdxi/2cCWMv+4Hduft2P7rIOt12Dr/V3YesP42Qa2lPnz7dj+uR3bbzvY+g22/t+FrT+Mv93AljL/vB3bO8igz5X4XmEb/F3YBsP4+w1sKfNdB9vfBuxRcbqHnyqctWHfeNbdWe4qLWFf7zW385Lu/rP0fOw0K6u6MW/pkuZN2hspe2IMdkUqL6ma0JgpTQyBFEHscpHGSWmYy2IDgTeuKE1EbTteRNonbKfHIBtoiNh9Ib17jIHBTpDj+o5HSWq57bm2S3qz9HhTOnZxW9/xsD2xBHjJXlSoTrwn8ISIbQf03qG0g+8jL8BeWERpAi8jegsD7oDSBD6Ag3hCBq99fG57DumTLl4TeEfCA4O0IpFypFnuVLH4UnU/2/ct2LwvUeZ9s73FYKqNRLHhj2LJCR8e+HuU2O0tHpJWDDeG/f5eBHeYU95h3wvF7B+e44eBFdny2hIzLNwVVN6CV+BCBsd2zOEujSzBJVSnw3oj2NjuPW4ZbvKRgDrsIILgn5bV68dOFA6v2IwTCyHWWd45H/F6xUssbzsvSOMe8fb5lAtxcU6PuBAX55I4I1Hb62Nm1sycdXosvij5ccmrDq8yXMkS0XwZcEKfL/R2PsJ5421WP63VWxz7AGiit+8Z9zUiQnCCas7qNw6KrY0Doov2/OHxVN3vcvfDJBkdD3tOYXotf/6JHj/M0UbVJu4y7pix7hXuz7HeuZ/iBM2xh2/jERUkad0wUX3Snd/qIEc3+XfqwKVu8T+rZ2k8O6oMzma85mxGN3oaL07G/wivraFxNHOsTW+Zoui3Kms0/XWr6Sfc6Paf4SFBZ/vSYsKYsJHpqnrWGKJbgGEx4Vfc1EXr+O7FVu5mcC3fBWlvR4EP5q6v3+FuIs5TznhA+HFcn3qNa9f46vE69l3xGjRIo8NjvKzmo6OMvokS+EgHZNHMROD3dLJ5fnciscnOG96eiKSQOFMQdijCUEi+Me7TK1xIkdiuFNhg5N/66uEt/4MS0WyEfbVp5q5J2Xewf0S47+3pTbJFjEtY0z1HYmUgXnU4frg8HAzGfRwUDuLFnu3vgt53n05Oxns9lOzjtpdxFtzjosTm+v/ghQPJPbC+3cWhroWnTGzdNCD5XFLyIVkFSYUmePTI7TMwQMEr0q+4yh2mW+NUs/l6L16oT4wpa4yQTdUDAdTEBtmwfl+17LF/mnz0mhORlnHjwXc7d5s2XvE9B+uQR8JkFK/+A9Zcx5Ey5nWp5/uKzyXHmvcyGx2LX0vmlmCuRcNO+dsll0/07wznmqd8OKqfFsQmxzV7X5rBIf6dE3Rr8wTd/oyjcyBRI9NCq/XEXHCh2zTVK5YGQJlrPBFf26mKqvKTjxd/vGcf9EbqC/iR1jQa7Oxc1Xy3+ZaZrLEKWuqI9f2EOIkRTWfSa7ao1TXQZHG6Pi+mq2V1ea5QG6z3e/Wbk2JoBNxu+F7lkxFE++ZqXuirdOtpHS8Vt//EvfWyML560L/5udxvYkh0orwQ6B8UrRKPNJxBb0aIJoIc/1WoOOhcdHVr0XlV9LYrJYfNCfWCQ26KxY0gNNPZ+/hD9bR/Vly9SsYL8xKh6sgtVhQfu1jSbnG9NOjT8hvV+g9N3I5CGPE8brro8N3uOupG6/ak7sxPdqWqnuOkGB31sSZc6gXawHJlYNn5sOgrrOGB+fbx9t2PDuJ2JDdG8/1kUHSdk3evuKlxY0l321o+25aZbctcb+XYJMRuFwbOlDDJVjb14p80i39SLf7ctDJeDDB764VnwesOKZnuwDSoaa1KxAjkgM1l+JcLnIHDFm27jsUAf2n1IQn1NduYaElj1OdAhVQjwVY1jsEOm7pmiMk5QDvp81llq6NLG3Y5Lbw4P9uKcnPFkDKWquxgSUsnjFd2k5PlkNezNv4kPvNUrca6mbMgsv28WHG86A61VbxvEeuCivKmm0RUNWta8cUxLzBjnFqNa5FruglxX0XHi9s0ZxA6lpSKyongCdQmqVdR8bosbnE7i2tCHRmzY4uwas6PTQOw1uxpZJr3E5ZpxtWlMuNVfetaFxi8n7TF0lsn3+3GZxvzcet0oim5fZohQBTRo46lt2cj4xXmwLTf5G1Oq4/MKWU/xZOA6uJpzBEifuLbmE+URVbCMykTqxalshIz09NrCR1wsQfxfgwOahELIs38w1ZkrMMK2ZvbkIXxVnPBnYWvcTUhFn0SfRr6/I8WL4ihGsyLyV3WJxPkXRYo5v2fs0BVM3nbIiWUOFdNMhbqVuwtA0xxUfXY569dnRa12MvnrLZFfsdmbJkMLSUDdztbk+3FhKNxwt3JLc1b6OYUKzg8aDXgXRkXN8IgEGrRH+XOzh8lvIz8yIEhfkYwk2X/Q1NFr7ddRu/g3pK0VzQmsTLk3awc8ZurCURC9oA1vnM4otlbCG39263MkNoP75ttajp4w0WE0pVuetP+TR9hnxXL/G7yOT4w8qJMEBXt59IMmP3jpLlMTyL9hypo74nth64DqyhLNUSojNDiB1j6CN/3iDu41XtLuqL+qimtsoMglK7bfIucQNo+PPJZMqxKWM0Daq/+6s+k+aBrhEmNpauTxoPKt1TtCtMaZqdBbrt+jb8u2zxU7VNt5yoq7CrgKGK0tgKr4VSodptgfh+2Pgr823qnqk1h0AzKEEvQnrRd2AHJQAo8B65nhbC5lAGMhKzQdrhmN/QCGDoJ9YHjwStG/QEJfOo5dGDU1q2UDY0stylTl1fAbqmeoaPRFrzGhS1wVquyNrZ1HbBRbH2r0GtqdiQMA7soVt+qt9ZmvW6DcrcLqm/NOhV23bdNT7f6qwLmSOO7pp1dfNt4qPZt669t76tesDr4VDDMoTKHvIWq67LI4oEm2azVYT+Z/BzCoBXnGrYmRBt2ktLIogzYHXNGEGCmGU82D6CqVJpluWZLaJgoT4QfGvA99s8IK1CjuIlSC42wKVuB1PmhAV7VWUFrYJl5jKCncW2Qt2WrFzR2dWN065o+qbrAu6UrwxamJj7shrBuXtUBTd82XaErqsdN5/OXYaevQhrjdXwSOjBRtkXoSP0HJzPIjfg3hEkp//pWJEJ4RrOE+qj9G8GdEP2z9Ed+/ZGNz6ROhqKCaOv6OQ/1htxSDdE2k35VQ4VVA64LbDtKJqqyjWEF7PZuUJW0WhFVGHe6qdWMjzS2bssQGriEualrBWEU6Aec4tmghsgHvcD6NmQzcpqfBMjFOBslYSzs+44fViUdB36bwtB8ZdSHx1BacOJEH3jMjptq8a0LC3j1LRw+GY+WLiuZ1FVFTGbNYwO9gWN8VDet3e4abPNSI6cbZTSAvzTw3OwSo7FNF5jdUn1i4FjjYnzShmS0p2lu1YUN3mZfVBhZrf7caGMHNamYDre79aWJoy43FCXxanVCSmTmubble0p2cYhXIB0qR1jGGyMbjkqx7KCKEGgJYiRWYLmtN6pyzgHjrMvWR7MCtsdoZ7sMM0pGBLWihWZ+hRN1bvNk1QhoJEFeXHldRZ3fgG9QalXb+cRor6qy07ZWP3Tb1u5kXZtRv+rcTeQtA5/WuLQ/0N200X3W1vZulBuKCfESKwps+E2LpOVbNsmTAREb/LlZ8P9lpOEuTFqqZGiRzKkf2Gkb12GhMMkPyKoe3aZmmghWVZ2sq1Mfu82Lug79od9ArMtWbxhDVa+BTMSe1hoMqqyNjLrxVRubh7o7auxNTHXLjLbUnagR9azNDqs6oGkeY2y0RqHFyFdv2/U0rW7qabDgzmAk4d/2REIpiJjoLKJO9hMHd3FEEHaA2zJ4j8Ayoinpu61s3F1Chk8shN3XNd/60q0yfK7dx2RgSKqS5hsXrvn0UwQvfa5tVmEC8V2jTi7G/WG+3KhNg67b107VlbUx892qV3TxqrYukKYZLRR0/2gYuvfaPVS1a1tdNerbP9U9wz/cC7rHjCr1uKnWDdmZ8tZ7GOy4qt4xUgr769hhV9k697FzEB2exXCX/frx4vEJKyRyeHDiQNin/w8P6lzh06LC2dQV6D8qFrnI3YO2wt0n6u/EYment9oaDzTcq8B/GSpX0Bwhrbd6GPZ5gybE2WC/8jh/2Nptyovlwb3x9AJBae/NkzwfT08fwC2qdVi5Zu7udmlgg1W/49O5tXUybZ1Ao5DanVzpbfK6GuyXN5vliCLZ9LJybf2ii8KTPtyGccWHzx8+0TdOzuPVyfPBQN0WqR5tv34M9ZNI71owR8BgH1HBvJ3e+aNHj9y3aV+kb+NcnNOfhw9dKqLN8c7ZYq7znsgxj0OEUnRcL9pR9tNvz/v8mgsSDlTEBu+JUA3bbHdKhCjhOjZBCvwKVBeSOI/P6ecaLx2b2gib7etUpebUW/OHrw/hQqW6nnN2Mh/YQ3HBDxL+u+lheHh6P46PD08H8UX/KE7fFienQ9zoR0Uu23qHfWTi0zw+J6gpwcrf9mYnR4/Y9aTvDK/XnLB9TpScCPn56sR3do6G18nJZVM644QuPeKEKj1B6cth/9CAdEPtZCv3c1i5o52N0fyd+ukuvX2HIfvksH+SdF6cPCUi49bIVkq76zRyQjMDFiLnVSJtfZ1ufJ1u+zqtDDQX19e9Fy2monw9L2JsXYKN0MwW9xeVQY59WNQTd28xBF857C8GA5hPVHUap3CWaAr3b3ovcHGhMTh5MzG52An2A9tCJZ7qHT/edaOnyMHF7urJU9sTnq1lRtuVbv2EPT1e4X3Lk/qLyLfqJxdmPIjSUG/8qN+gJZngAdcObS9wsfGnHmxWUKQX8DehI/Wvw59QC6zqwVafYOXUD8FQTAE3rMWujX1PvXcbSb96CCAWfuYXQzEGnEqqMjc4fAfXxC2lE5MY7PHeIBWQuBKqbtI6aleEN0ck34dt7wDRQOAOsOB70fAdjPi5amfE8/n6J0bItbGrtWRE1DJvqwXfVwJJJ6uSJdSCbbNQgq6+JX8oEh5C7ADzIHhqS9JI1lokHni1Vzm+q3Mqvf3jZXiH15T1qs0BH7c9A4gv9Uu1HxBZ9Ustlvw7X/KOYHUYoCVWbEW15kozK1iB0jQeulGz9Rf5vE3pOKBNXBsHIrjPTM8uP/kIkKXyXAuKIfIizw95w6oeq/pBqge/eTC6kbQmL/hIjlvlhJs5vDljdlgtqvmuuC2fx5yTvsvb4I6sk+HH37Iiz1KZJfRMrriB2tptp9U+EmZD8wRKU9vmHm93ddKsIlrNnOX9ESQCGTbzk9RJl/c+LCUgcwZmac2P9FaWZi7Y2uYc7DPWWk0I7wvQeDnHwwYYcgJXKTN6irV2OyVvYFZ06eECOE917HOoGR24av/EV5NPf13xDDt0edeEtXjEtLGqrx1ZfY09t1PF5pl18vRvnm3EgiJ2Kn3bfEY8kWoReRSSfI0FvDr/3J3DN9EJ7/EY/+uklEivRXnlibaWSdUNwTlfEOS1j6CdnFWyYfVIsmH1GOonkpvuVvAwNSWBOUsCF31x8ZbEmflbSGmuqC6u9i7o9R6JE9QuvONSDx/u8W09QyaZs0zSrkXerRZTPpqzfNSuBhJVIx9dsHzUrie8Yy1z9AEqkNYOmPY8vuC+or/hDoOgicEFSNiDTwhV2OXCF3F6uDWeC0K1PO7NUbu85n7wqTBqVp/7/QP11lZvA/XWVm8DaslOvGd74kL9XJIqwOXC4fVCPbk7tje8nqqExYkxJ+DNmhJLlZCcSDgR8vOMn/lzElazkwtd7/rkoql3dHLR1FtyQtc7UQlV79XJRV3vKT+retOO3HnZF/nJMeS6y7dp9Xj+FkPgVwJZ3ohcz1jk4sgTZwXxgm5UHodVt+q9il+2of7V4l24uxL0bxDisJ0/KqYctKElUWosfpz0SOCrqmab306WvZkF09WCTRUQXvE+ImTUbfl2UoXVeDKZZWevx38VsY7y9KK44iQuK+m4G1vMSvjVebI8I5U3bjwncPZitkpWxUZugQge/VqqhTGiAa8TgPzo9RtcsDmATcry3vka4fSKe7Z/L71aFcsmEHnV2tewDVtPCtiH3LduDJCmRc7WWWE2BUEWLbMVnKGrOy1WTW8ZtZqo1AX0N9sGtZLa21sCzYaAMtarNwSWgzhU/DUhKQpO8DXbXFbuH/AoNdtcwv1DhmKV7wc8ek1Bvy4YDA8Tjgc1e7uAXZXZD1UAH90LoCUEvqrKT7vl7XZ5u1N+3C0v2+Vlp/wGPk67vPMpfNx2efdT+Hjt8t6n8PHb5f1P4RO0ywefwidslw8/hU/ULh99crw6A2xbn8LI7g6x/Smc7M4g2/KTWHWG2XY+iVVnoG33k1h1htquxhphJeLsUR0CZMUTjHP0tsCK5xnnhHWGjiGSccIdxrN2DZ7KMWrwVU5Tgw4jMqvWnJXmHXnxfyfvuLWH//1R/HxK+Xxq/HyK//xZ9bnz9nP5wufync/la5/LNz+XL38u3//cdeVz1627rov/nbxjg3V8jHMc1vF2Bf035Eg8+pnvL3HSZVueKqasi0C2/I4wPuGgwojchIh0diRsfaEKt7FPfOEIiThWAg7ILESr5XfUDkSxw8VHSRWQ8gnLAnVZqoFuK+gIY4zP4QcOVcGBCr9EWVvwJgXVRfiF+gVAI0BuwOFs4QRNvwBcxNi1LRWgl5BmlKQBVX6kzfJjbZYfabP8WJsdA7rzsTY7t7XZua3Nzi1tPqx3gtWw14L+orofUR1IrQYFLi08fLi4nuJ8Q+5VB0gc5Ij9uEp3+BbX8TmhyG/Y38OFfM5h+hsOlowmkd/YuG853YD39jZ490x4e114gw64t1vBjTfA7d2peYMuuLcdcGhuA29lzKJVNYuwJ+Zp0sCwraopBIoINLVIqV/weMIHKhMYTHT0Cx5PSzg2Ex99Gqqr9Q08PW8ckAhHe9YlNPFYVaxqR2dLpkxs8EWiynOYzF2O9WgjHvXKmCSrapJo1BhNhaCeIQo1haZCUM8OPTO4K+zqBYDp5quukMonQANPT4uQ42X7QvsMUKAYQ+Aa6FzAUQ1HF4Q6F9XphvPU1ozZ0AUbwckgEEZBoTGOm3t3LCJ1dk1UBM8kdncLMYUiuDj5P8S9CXcTV7r9/VW4+d/FsuMKrnmAOL0kWxgxBTEkISyHa4Qs1BiblgzGnfZ3f/dvn9JgMwT69rtu30tsl0pVp06d84z72c/+nE5vf0m9t7+g3tuXQG93ohtr0rq9CBG0IX2fblxsN5oaWH/xWO5jdlRpD7evA/urzYOB4WsUN4ZbR894sbLX/tiCCuMZf6cQMIf/5D/U369lV81N4BUdTizCidknTswunFiGE/NPnJhfOLEKJxafOLG4cOKxxh3OLT9xbjk/lxPiPWnK889Mwsg1yGES2idHCV2+pJXz5SdHa3x8YvLxk48+MZejS3NZhROzT5x4cS7zjf1wav6JUxezOXn2Di71dxsb5+dfFaiY0CH6UqwiS65OniXlxmhvbgrMVpb8jVnYdg5eF8aAVHWS1hlMrDWQsCSBWxjizrTIaSUZF3TXzM2NXKVlUSIjSqhCa+LTWV4HEGABSXCd1TCeasM3eRwXCZSpVQO5KamutCizWvcAu1oXKbBx81IX8IrCNApBcA4bLX0iMzAp5Gt0AbiQ9THJGUiBoxy2XyhGSerEaZUVWYbYyAC3FGZyzWkyWQGASutGR+vCpNJJlTRNDXtqkmcwQMdRXTVFkpC5TDTOHJRjE8E6m+XYWZW+oiMwPJDIyMCi62PYtBfXpDO97AfNaZkXI82V5hKe4lJnJrp2A8UyaYoaBogiz+KqcBFFWkCHYyAmhNk19DWwZ6e8CahlY+LWmkFNZAk7apbnyOiK+YtpFlroZVX6AgqnbhIaQWtQOTw+dVbKdqh1Yk0uOEv4dlGQdtWLzHO9exkcmX7TSVUeBY5lY4yzFDZavSW4vDW9tSYB8uhEr0DDZGBpk5aaYS4GI0+p2dF7yRvNaQZKqGFcdVa4DyoEsHqx0lS51lHCGHTRAqpuOMJ18TyBJdfTWefQCpt3mzdiLaolmpcp6iSu9QjkjFPSPIUbq5KYy7VSU9+hqtO6Mr10UmR6Izk8zFqwaZXWOQzXVR5Dlaxfa/iBSrdxhTdXD8gqKBuYu6E815cyLf4KbuUCDCUYa10/SRM2QsZFK2LxWiZxCitxEjW1lkbeMCwtbS0onlavHOwuHCExqy2HKruK8zSra7q3ahM2Ffzpkd+cTqKhbM1QU3YUNNplUcCXDv12ob1gDpFKK56nqvTetL1K9p6GX9WQiDOZpUbvVVzneez766Ka18rU6wnL2DlNbR5ytVkGU0kdO6mlYcV66Cq3dNDL0uNgIOceNrm2soFSuCBHqOesUtieKOvRL+Sv4LSOmaHU1OS6Rl7Cu13EGf3KizrSwovL3NToWspFUbJIkEOVCz7qXBukqUnpwhucVzE2vB5aF3I5EGTHMCPDt1zqvrw7CJmZv1jGCnKIdZ84UQr6WI+VUlmSx0wBdNEwIgN2j3WCwddwapcl8GV2spalCZVrdje3JiWY5JXXh+YyN+k3LO0N2yphKqpau710mUxVsnO0NmKa/GrNaPNleuac0UvKpHmRehs6nVzygrQC4HnHpdCzNVXJqqtjuJOZVE0zj+/RVUgexLPWFPzMwEZB6eVsGK5VSfAgRCK9Je28EpRhzcPVhYHeEhK6cmnueQkA5LCeIpXAgDs/yxASumht6mpov2GxLhgV0kA7IG5KuLJTlliZgz+XhNPC5iWy2/T+0sqnlhlc0bpwWNgeBYPRY0tt1Mhc7ZvGFmgBL7jejRduXVOJlpJPT2D41wAkGiQvSx5LL7f0umSxaZHD3h1nnoqMxCpdhdEz0JYzb6be1iatzWWuF1OwSPH9eJuNcZi6uDQd3NlFlWQ0CMjhQpd4kKgFCa+lSJ4X+zPVhSsQGxlE/lrP7jlQFWQBodk3JsJs8LpK0sD/jfzU+2hFj15RIw0DXCKF3xtRpymIJUxiA4XrWtIELYZmrqQ43C255MXXWiK6QomONdUQUjItaFitZQasVFo0ymmqoFdqOaDNFyNppUn0NIhJadbcrGgwxkvK1EA49DOWBObXBtp7cN88eFGyHxGeFXs+MUs8fOElvN9MZ8X+qOiFULEcuK7eAjuFJveGaMDyHSFYGnRmwebNG20KuzGVZLy+RROEAhyNlaZWgNYekkL/IWfvCjHNCsqjZn9Ia+RAr/U6EjAHbG69Oy1Q6XgNCO2KZtNMe8oh56+kpioaPxS6oYyLOLUCKZmQKjJdfOUG4hI/NeO3Aiqh+mfT6r1XwGmtzTQrKBzagGtPSxrRTYH9ocflhELfSg3EwdKS5mrkiOlrNAt3h3KEmcE5WDYW4GWug7Fp/un0oK3qMgxqMGQ10Bu7tpKmRLCIJQy0VzPJPBj4G5dCMBYUvyWBZpMVyY4qkGsoC2yNGEksvRvT0pyXWNQky73oS6107VsNQetB24SmBSlqrbDe0WQ3cL7LatSCyGrttMIYcsR3ppnNMUVqtwrRpaSwCvf2QBG4L7ueHdmHANPklbqI2znQTaDUGkE4J1T5sdOwF3LJqr1AFvhMW1HrUROstUYXB30F7aDlIV0r/d4gD2yN5Bi6mpMKAEesxwPCRRuFwtoBTI8klXYsa4HdDvV+YfiPlK5GhSBA/VTesFgmvESAFg0GAPqjwEJhQWraK9oeNGhgPUtSNQg66Urrx8SdUtw7pKAfB2auO4o0mnf2Hq0QsAlzlqOeTPdNMPv0GmQKNzJXkRlYI/AqIrQrVmZCi3oUh2Qh7Qzymr4q7BykOL3gUUIlHUkkubg7XUA09ExTlCFFdGJKE4+oyGTApy5walgdts4lc6VqtYk8m5qwvDYCJa9gWdTVpRoYFbs1poUMBR6RlQO9CCzn6G/BCtDqLjAfG5u1zC2X1RRmpmikckX7IwaaCDJOq8md4QHuaJ+g4emVUeELaJKahrVKYw7dP3Pn+Yzm8bqsNkmCIEOvJ5bbNrMi5I5mQjYcopcFmntWMGMzezgZ+gyprvcKSyadDLSwGCzOkCQQDVholpHnLotjMWhbamCgoxokVDA9U/qJ5BzlrUmiA1RHUdVZHEysnI3DYqlYAJILBYgh+k9ITMd6/kYmrUVyBm7ILTZsD2GsaH4qZLvRlAUNKuS/sCFk4wEtpAsMrXkIY0ovNTqoR9FE5GhTN5dwgwecIg0Qg1kvSyqnkg2CAtMmq6xiIsQTjXEoi5I0kfhk3UqTVZmtKVlfEnC19aYenu4ssTvlJKx8XpvuVtB6BHNC+pEOGrhwUswpjWg0BRqJbO7KoEmYO90yhhmQ7JeNoLWgx2Y5SeqUmVFx+nKBmewqZFkz0lZ2zEq7QbhO4V0yrpj+Oamlt9wWSQfWe8rOqPkXIfszzBCNUFtY0xCzjbVFJZ1rYmA0FgmNe3hvmjqZxzIxNF0yACJaJ2kB0qpDLxLjHtNEa6iiNwpRYF1Lmlo7k3oMjQk9pp9SCZTBom+S3N068Hro8eKOLTYf9R+0QwoqEZyitD+gN8LaMn21oljjmm9a9xCpi+1FW7hktEmRtsHplHiSHy4HAyMaN5ZXX9qQpgVJLY0jq9Fvgz5NFWqbNlESihkL2qYXDVNSJGjOs+CGJyhrGqPIntJWspMIghXjTBJDRwobOQ0Tq6fFq9D4Q5cQoHA5TWeoSqbRDS8u19tkEMTrEQ66K6WqGe11jNnVBOJL2CnRYkvhoUWAUHaYI11LOpYkhuzVNcEBjkpIajZxcFL3HZLMZbIQXUhbLTIJMOwZzHKaCBU2GqmASn1Z2p9o6fBmMQvAY/nF0K8Jp1uTj12jjYxMYe5dOtdgVccETaTKYqrX2QYAMBvqd721EzNJygxLmZWKJjIx/Z7op0OcBaWToylji7mGJlGht1RMCxk51FqNtNfh1TIX2L+Z1g2LTgLUrwUrrrTI0/W0tRo6V2EZMgl0rmG7EF3RzpH3L+leI4jSVhHJCsmwhCW9GkIGQfbFdOdy65yC55Sfbe9JbyW2qaZ9l9AIDGc8yWhXg6GtV6F/NiJjWl/h7oNJTfH8E3c6Kl3+nblrUG4AaklfodzRI3xsbVLbsXql2heJVpCsEto10eZL8gLLh2flW9I/CEIJMXz/VHNVoSETQMK1bUe9gAbkrlQq+HBZXihl6mNLnCo6pWl2JFQxwuXF5Gxugk81LZdqbLUCZ5wdKoOFhlREI1JEMi1v6HNGJyVEJP4T0QLjNfXaZEK4Oxomukwte/vStthdsqQ0YNnZflcaEy4D1jLxI7pZ6ckbjI0EaxerlwiBtmpCUzc68uC75BROlbgu9F9DMGlcubsYwfvcJOxlpIbbGAVXtrFdhVpIg9xL2YE0VYowKAHlsyq1d7SqaRSkX1nhgFE1yZpBGYb6VSKkoRMW+lpLEHEuNV7RScnmB0239Dteq3yBmpZHODyIRhzYonajIIP2JRFkNVnPOU6YJ16gBCplJks7affkhGsACjfSyfyWUbcgiZB41+pkKuTpBJYStirpLSZTKA/twNiAWjaNXyxiAZWSpO6BZCNcY9ZyJ/UjE10vG7tOmxupzx0aKl0l75iuuKRqvuRaBapccmov8Fs/k8GovRCDHNaGZQcRImjsiFe8fyxx+1kYL3TjIoaAKCbwSkYR1Z4SY7DmJzJIqI9gluwzvLAYX5UQClER8M6ONla2kAis5HjrBU6WJrNyqXCMsYa/Qys9Op/ViTt/EQ9rKOYm3BFjFyNNNB/SInGgginQJ1ZYmjyjuSn3Bn/tEgQZ2YnpwLUya6JgMepbgkt3JopEHzsNCxMXT7fCYGTDyVshylQQMtPawtHUSGMmnAESXiSSKAVUaXEWAbkv6SbRq7HQ8C3sVzYpWgAZUNOTS2s9wnfO2E9MJ2HNkoRWrfXMGkF51nihaHKp5CRxNy/8UEmgynxBFTEVerlFhJWwfCEAjm3BwsUgSYPMJGqJZZXFjV2+DPGUcF+8Y22UxtFf4s2p44faE9SM4JWiNHSStTKV+k3uoBPrLSH8RQRUJzkmn1k/kDCjjpiVgtfns3N3cmyIBqYu/dRwS4KVkiZN4hrVjHAK8R9st5r3S5zZ3fRyh4+0CGN7soTZpYYc59G9YzwdZKK87cZ8HnoBkkSZzUy5KZXtPe++JLX6jfU+y9SCpEYBYNAXqE90gY66ZWWMbesQQZNY/mi+NQfA5hMbytSDxHZjHPhwIEr6NHM/xoSue7bh0qDYgodXO31AmLfC28aQZjB0SGPXyT6pMBiTzGwmlSMmEmq4UiVtM3W1zFtCA4u95nEaEoJzWPUZziC7qyFiTtNMfV3Gmu1oFn+dIrk5EzeOQn46Whb4mrpM1roHCDV6vNmwim2IExh2j0KdILUu/Uq4D69dUsQFHSGEi1Sg9AevUXsncySKvpgha4J69FFtxzAfBOCwt8MUwwBThlpuGkkSrwzGFExSNLLUGkhYIthfZWITid6ZReJmftIgsuUzh9hkgBINc5mJZHuO/e9QZlnYmc2RejnuPj4+fpXNZ62uLAiCWF6nN1cKh42uwgyTWUkQ4RkiWDKIpc8d6MLI5srs0FOUI8uhbkLpFnsEiz+neV0dAh8xcrVC8+kxG3qR4ktpXVe8W3oJSqhUtiJL9zt0wKnCXki8XDAS9EUGoAtR6pa4caHeRYblod0kV9Ed8LSr9MK5VoaJmrFqvbKk5eivSX9QvTp2h2QPe7/A6K9K97TMEvMuFDSbJP6Uaac7JIv7RFGLC/akjBpvc72CFFPDmS3t/1HmOJEukTFvMjZy/Owwb5ohtlyFMHeiAAktJy+s/JIkXhLO1JpMqdXD2w7VewlOgePtMaHTnKujluiYieZyeignWhHTf5FAATurIqiAMrBTxkULehWWcWNnNEUc00AwJxiSOK7R4CXVRNllnmmKcevtoTMwm4MN6jYijsoOxBWVwYN+c2AG+ihae2rgNVJW6yOloYQj5pp9coxSFUGDVewY4lGe8KZ2moKMUJITQpAIplQQfd1QpuNHzWt6ZGRhgNzDqbu8dP6JiB0SkZpK+xNF7BofemboA2ds2O8OGGYExAv3Ay0J4QeGJClN+odmjJV0nOxVAjAu1a/cn9JGeOJsoBueyoEiIGOgkmwA8kSF2wFrekoHk5A7iQ0johaujCPqrMkgJ4QVi4Pb2M+TdsQTsGhD8pKzIomp1yopQeRJK61yD9+MHqHSGqnTS+70kWA9OsrBdtTkEaeIEdSx+0jaZtRg8JhK+81oNVwJftO0ZsHz5y4ySqmOklVEGJ1Ml3RCjleCr8wO4QSn/grSwxVmBoU3JP70tmrnwLQdSnx2pDIx0LDkElPmVEFDWrE6KIQCrnwzhD1Z2jbinhEa1lZmKsmhEcZCPqQRhjA+iuMFlCHFjj3kTUgehqgRE4hM9PLRR9pcZFAw1bCrU+Iq+A05gWqMqgpLi0a9iKQYrc6lCLYlLrzE3cXUgnKioJkp0UpyrBpqTj5PBhOrMDRAlQVQu2aMGB7GFotCYlcvhVRERVwpt+vcOLVvo4zOvBgC1V7ozfKMQq2KsLYDiMRTnMpJpEkRHqxoEukYV6SyqxQnkPEjckm1E+qjA2lWeKPnrs7DHcY1SxyVwrxsnEuhKUxOY1o7G0w2USm9/hhTwh2FyQ+X9FSlF7UkBV2XtVCL2NILoUNkHr+A4AvRWKnn0q2KCW3wMty/tGCJlPZB9Vw8BVES+ec1W17XlJUZh2BuzZLHPMWnr1jvqCancfHmS7KWjQaaQYHYsM3weiorPLfSYf3WxhNgbWJES94goTFJ4sQ5ctQWu9DdJQqENCu9IIwerFy+lrt9sPOU5I7YbAi3jNS7VkhNKD6hIJHdSIAgIUMt6UJUl+goVg+zn+JSEKvAGSzJm8YWczGZGvt1IDQ0C6QrkLnOBcg10EU0Lr1cOgYR4acRUEZKFw+/cmvnxnkk/UW0vfH+QviQ0iOvA6xBRgotn1MHo2uSCPiFWrIFcWe3I44x+9GY5Lrr3GxWQDUSsnBofeYN9ZG20RKzo+m1Fc5DETxOQ5C+AhLgGI7xCISJ0e8VrYa13pAGumruPC05dG15mtmyQLFvnafSao/DayqL4EVridXE0mDrkm9Ok3O2g9RSYE6UQSwn2/WheAeYeEGSYGBpVskYAbMjAIadTIJRbyqxoQGyICG/geDz+FnKtKAuSc6XjkHh+FVe9SmboXKaJHVEggi3ZCgGHoAZVq0mmKylDjv4SYiIltmEnXP8azyFOPR81/pwqA4BSCSRzsY1YTIklFUbWUq9Jo0MZIjbtBOpyYiEJax0Z7JMI5WaG5CAd2yfRjIsTZ1dydxLnXxWSElovInhBRn+exUcKKppuXzBA9lG0CIlVIBvWpDIzpwxqEGKpFYl7jFek3Cl+XXsvWDFJXswJoCjAdL03hvMYeoiuJkS3pJF4D+1dHJaVzvA57bQJBlrEBC1GYCwxM07B9RKc4tuJZOQOK2C55yCQIpgxCrBFJkjoGS54ViCinBTGQSz7QE2RLA8UnqZ40Fqn2nDlpg3xrLAReD0nfQdYXJ2bwEqIQc+FRNfYGFmdnLBfMnow7S2iQNKyGtIS5AZtInT4GSkIS7exlQ19QRji+B380zGRJCyk3aO7X0VeBkSfRVpnNQZpdgkkMS+SDeSv4nQytpt2naSlAjjJjCdad/aKC4b51PSwmKuwYCVO4LULRMDWVKkHzCTkjJwU7lWzgrg7EpWNwS7SkJRyFNWgzYZul+CgHAce5pcTMGW5K3qXNluORXqku5lEWBxzoMTtjOzXQOAQdrGcUFCsKR6mkBzlhs+FUJgUmWlneiGLG+NE19kTq7jfuRaSrozPdRT0AoA7pB6chRDCJA8YJW62J3K8YYEPjAiiVC3J8diIKlp2AOgAGcQDUtLHf4A7EZqnJAJ3G10ts/pEo7lYJEkuUoMFjeOvt4YQDFZkwoBjeuVVLYaGkB+uAayO8H3YV3WngtJLHLFmQl7c2cvKzvaOATSslJnGXZ45qSBFhBpLL1mcgp6cxGGIGAeBG9ROzjFWsIWBw/H7tP6r630Mvaub5CREszCRpSP0ZDQQZ5BUZA4gBDjzqGFG9k42gKklCGQJYrhjvIpcom8S4aFiVGp7Wb0IhasFnvhVLyeQ3ZqRkqT6A3OrTNLeIOIC6Qszp7PTYkeZxgv2MQVwi7yHsd5zphcknuYdDk0LQRJuBYhjBTzE0xWmZighedEXQNGILXp/S2LiWQhywS8ZGOaA+yRmjBeQhO9sjRAiTS9FHYSMl/YcMQ/SvI2dP0jgtNILuC6IT3wWDJMxgZ3oHEgQ6ZM0PnaDgDzCMMlYCkc2yzA8zmpETsRAs0Lnj04UIRFzk7iETE5G0doHXOA3MU6PXYSELBSgnml4+bPKw0mtXYEMFPnle1D3ntKhKOw4+v1q03RmJJQxj0CkhQOaBV8KSOncHRl/O+FnoHP2KbsZSwyUp/EZxCvsm/IkLKkwTwBAMgQk4RYqoiFSHrHUCtiE8TCeBNOgZDTx0hI0FqNdADsFOTmM7QC/BSggcgJScQhiAo0QgNItCB/leI4J3b7oYaQnst9KbaUZBVxRaAZwIcinDzJP4BSGdk9sudcqyaBRqqlxODjpsBx6wo7Ai5XOdalE58FiI3S9kCdOcKgzavh+92j2cmjZWbcBWOAVJe3Q2reEeeK10EiJ0mMnmDTshu1j0huEHLQHYhPEAes2G9ARqTRCDZgROvrlqiYDtzLPCYxMCeSnVyAVHxCpqMCh0eG0lsnC2HHhox6ZbyRlBE5UBwWrcLG9MLIa1LPTrU4olwkfprEBg4+B8EfDNRIAgNFj22PPSq5SzgCqCZ6AVBDafGOxVmTSGlIL+nX2KMmbtWQdGInpbgXftdSmzkmCVpINhTOB6uzNpIM6QvUMw8EOyWpDiR5WeOBOnZEzjABwExSAnMmkIK60yUAN3xDzCSfipMWQHNFyisyHhanMvSaI+1CRJa0FjZWkxlVUujGJapbpl1KdhpHz4kvw5VYVqTk/WAVcR7HaQBCYIra0CaimUYGN5QoHcJVJRAVjDS9d62DKnLor3GCAm/EGD5iS4SzHNAAilmyW6TPyaKjXnLQR8xvgl7IjOsiBkvQ18FFbQXiijy0lgzwxhxIRmz4aZOxmhJUG9ioCoHA2zVtD1u6rvxGyMzYJePBMCURg3pC2fUmbyXCVdfBNasB5AGuBK7Ktyqi0wYJltbcZBmR7cStArY0xz4h5II6No4IxAw4VLwyKJuRMZK0JFGM+GmCk5OCcnRGEgumNFwQNUSeyhKZeCvQEqCxKU1OndQvcuOXMr4k/esobAEQtbH410CwgxBVert8ixlg15QWuRIUsnhopVpgOpExATbAK0tJlLH4uJyRE7XDvwU+oYRvjQSz0VfDn5SB5NWrdCgGO4MkcnDptdic1SO6UmSO4LCx49wRBZq3egPKEpSZhFolk5CRmCL6QSK0cK4YUEMdGxHZgETPHUXV1AH7dDo6w1pg9YLxk3XlIKiDPsSCcpAuDdhx43a1sS0ukWiIIZw7vWM3ms2c1IKJCKxQ5pginQsM9QQSiT1WOZtakePJAQPotMqi3Z4oOXJegpPWCSk98AxQRulURBJ2BXnTDHwOy5mkLTAHQ9O0NNCtjuqQsAJpo7eNFQTBNHAGTDV0DGEKVDBCtrRowGi0iWID1Q/t8GYKaClrvOALkOUYNpItcZB7NRGuGA8FbCfQS0CEwJcoJzCNVU0IP3buJyZyFYi3JNPTwgF4GQMSAmTmtV8K0KIYGfBK146gxFSGNIjmDBS3hExh0IxWGmagdJUJz4ln5MBPSX1rwODNzXtN2IMQc0SoU+q5NJJG34sbm7iSPKXLDYBTERFxfJaKF4tDqXryj0BeZEaBHCBIkbHcsNjKyOFf84mBZGqCa0YQoyJwFIVQU9k4awjyH4fLebXKg8K6JrOSRZjyeYhnFgTqTZoGwZQmqjBYmMxU5gkmpm+/InGkgO7LPH+CaicdFSNxQNI4LE7wnjWsd0JMAi0AeiPO7bjX5MlZKFb5ObmLGvS4njojgBy7Ciax+82wyszyuMLHaOx8MmtEaokMgXY1bV9s5UG0ApwoghGgaePUd+U8PxBVSWIqS4DXIBHIxPI3tUFU05hdLQWxgQhyIRIr2zjJvEwCO3sGxjg2n5bUTU3Ag7EA80cF498DpK+A8VHXgdxnFxGDLO3oSg1UTtglJESxfnIbnubDtsXNgiwiw5eLkOrkTaeG7IAoILHg2KmkIKKgNoJUqov4Rk2yNzWQI/HJjqdgx8SVHX1JVaLRJHPRvpVRrxlmNrOJegeMW1EzRHbfr9R5ndxmNy40YFHtur3Q4fpZTuFSQhovosrE0W+sO8gRsV61j3SdonJGEOQAyDkcWhxtaniImIMOZa3q5fr1SLMB3eVXQmZIWaLBJF3B2JGJlvgnbyFFy5TWfhGoJWwVQqwlQXUvQNJpKTFLwg2FU904ojW4bEccOVn2ETkYl8igfSpy9OgEZ+4bw/8NYNMMJC0ygLybA1K8OBx+tC2gMapCgDppbLAAuiYiYMm0mkDsGRhXGkmFGUPuFeEGI2VFFsNeJdHexPFE42BI7MndJ3mnlyopKUXsmgksLyo9wIQ5+sT4XP6SOJeNq0oYmwIaLQ9J1NhATqxv9iYLBH7ByoUCpAVlmVZawSgtx6qI0UnKgtsr9QA5nilgOUlMIi/AN5r2vZbACWuDlVMKNdK2QQm4nNRxciRAQhIxcVgNbC+RG+ACzn6SdwEuwrSRvy69hMEDyobPpfMKBDUOnNQQYTesZoN6E9dVxKgnALlA5zWT2q8RUEWtQEIKFarBuOqaCsI6JeidgxmqwOw26Cx85OCXO/orY0qefGLQE+tfR70DQUOA68FApP6kKRxtKNAcvkAOibWDyoC1tePRpAUFa5pZ0CMpqF4UIVnCBEsMYwa3ggCe/cQaWYyFjkynWikn/xE7IFZm/p9hoGmJ8Hf7BrKQktPykkgPVCV5PuAcJD0xkaRVARtjVdetmWVF1hjzyRoonQwCHEKYsnKmRQLGMWBeLFlBwMYYj02DCufc2BG9sPRJ47tyhdqhonRQDERKYlCpC0hyh0kQMk58enEa+mA/NyfbWwasamIoFPMFujEQUBaoTuxjgoz4v666kzxEJKJmysaQC/Q4QVXyVQWxIPJyAbAcRF5JOrFxewRtahkXqU1Z9nko9osrRzpLgyvAkLqlFNV5zDPyF7tbbx2kWwxImUinRFqS2USXuRaDdSgNbyTWlLK5yNGyHjT8GK8Qg1MSAcnkyHntUITzuqTJbATR4iCG3TUH6UOSEu8uRy1J32NXlMBZbVcUfuzMtrxDAKwie8KACICOShEVzjwkABzZvSB9YIw0jAwH23WYOVyUsWlYM9cmlS5GoWIuLm0kaZ1VrC3sTXa4m4vHxrca1MJLtuWDIqaatHCWmJyNyz9TTE6/LQIx4DcQdmAQ0A2k3DQQ5h7r15YYt6VEQzOPGeUKQ3B5LCjXxRIMosq2AjcE6pMMaRw2Qk1iAARnBaCV2k7NsFcM6YvYsXTvP/IpFfqe6J1MMjCmBZEzQETOGpFN5dXhDMtdq63aEJBU6yW4WxlBIdKUCHZz/VKWgHqhxi8nlGT2eBBliaczxkMlaoZ5RXloGy7AgUVJJMRaavZdZGSxoaiGKacujsTYBsQciH1TsuKucSbYLLvfUIrcEjmOyA6CDHCUAD2W2Som4pG7q0/KDObkZcFZ40dUbIkC4JEx4VKwSGIMGdnrPB2xfT01FiZvg1JExHlM0j6kLrQWYBjlYR32qMyU6tIVI2ozCgOBRPsKxKH5FXJSfGCtSRmcpCbRY0C6K1udYLMov2uMTaL+RjuhNDbFmG+sdlRvheNELJeQGM6YFqXG2ljHQfRqdcyio7KCkCIBTAbVBgw87ZQv2b3FtgKgZNw/KfvU1WgUGcbYQtICqOoSX1orj6iA87nwubJXqcB0DW7ivUrhnAQjEbsqccwmM3Klzq0ysTrI3OG+1MGsJPgGzLAJ7amMIGVpAHSU4iEwlmNRsyn0pPxRGjgDr23mqm5dsXGcskTfVrgmeE1p49IBAK3Ek/S+SlCoqXOmYMIa3G8oouPwrmAYBvomPWoBzhvGZQ+QdJYlkj2zWS2xU/ihtY2IGbnkhkRA4UQvaE1UcG34aEORquGxBMnD5pFoJ8ouYVaE8nJQhQ31mdSXA46lfMRwJd2W0ISt8YwslTe9RAZVhwW2bEkklohlSR4yAhICKo7MJIgBvF9yI9Iv3m2UYeredtb0psEqx7ZAXakpXZVhhhhASY7UHhgWKalCd/eRAMf2IoZBOKCKIxeb5uBXqPPQ0+foGbD9Tswap0wcNHU9D6VBRrbmEAd4W5J5ZrPhb+Mfgj5wQru07ASvVlBs6E5cjvo0I+QG+Zra4QCtVER1woxS/Ud6hIi5s8CYSdhoMdIdoGWDpUzoF+u58pJyHIXojuMllW4ETJPMDxl/GNvx9gwSIb5auLaV4FniqFVNVDd3OxkQmHiwrslPybNQJZdnxmlWBFYKR/kBRVBLExGi1WPgMKEOa3ZsFfIe7DwqVsnYEFXJSCqnXnkFI01NjV6SuKgaO6eAF+384flgLtnqAd1MPQOoad0kNkwUT5i4JYUfmemSKc3AleNBcW2Ji7hWlc3k3AsR8iTkEBg02TewWNSIVwHOoB1GLYhnkpo49iYrOsHjd7Y8rtxCkSrhrAyqUZYEeft59WAVOAUyL382V+04JCF7mhriEoQ6hgIvm18JPDiknTijRp01myizZHXJsoxyG8cE2innb1gqVHRYYxs0H+MnoNjrxhrX8ejaFho/XJZJZKGQzZ24qoZCEJggHIcFSNU4P5UyLBelUK2VGhFTG0AaGycOIIAEM0ZbTZSKrUg0xWaANgCY2NKVnCkhuoD0r4P1zvw2pQviGnSE2/WAZivtwOZs0ZLiQdYNNcipk272CsyQ4NLIgMPKXRRnZKUWriYAzU3JAOYgyoLJNvYNN0IT17gnqeYwDYkmGUwkotwpjUYIzp66jjMtDUYjkUWimHgYMJMQcgenFdvVLwmtmrmcRGPiIJQ0rSvoI1vd7G2zElDjkmI4h4VpyBMpTN4zWzgn0t+Y+qI25DPw9VMPVLjSkUoYU73TYglcMgpCRn4DpsTTWWMOgiUikViRH9OLJCOfuUaDJCb+JrYWSjLzTsVGq53vr8xIAB6AiBmNgmqjoalcQWRiEeFnUk1QNiQk6SmQhHYH7j7Q4I7ZTKekzMpZw9T79qmuQzM0mIwYCfrK6wXkWhG64TaOAGNaEVetQzW/HtuNArHEpKlKQ1IBDRZ2KMCFO64LHrygmhsQBJUaGY49FnZOCXFqSFdZmMi+dv6q8IaheCcz4h4MkqsKKJlNXXTQ4K7mjWMIZWLqCvzekGR2sWTB1nHhv+xLQ1tcaghpPQAjYDR6m0RYZaSUAO5gBAGXTwOvEESBfCAydCUxR0tRgc9Mjc/Ud9J5S8OY4mDGJzleUEfqYDUwFjs3eKC6Z40RhM/C1wFTgiklqQmghGIQbCVCG4R5yO+GzHZjADbhFDD8pGYgxSGx7qopycWa91DBGlQao0MitMZ1i9y+wnXBkfla8JyYpxgyFXYIuGhJ8dINKBKXahh4QrDKUHLNO24sRmYNMYPDtA1JW6qQMJbshZI/86OTtoAJo6LaGgGVkOiinLsiZ5XDp6INCYjU7fpSfJW4xfJjtDmZXYBilfAK8EbXT+MJQCBifLqZO6okhJ7Qcyx1bDBq/ysLHBQYGsrVlyn5rtDgED8Ut500qNZXTTMB9GPubLZ2J2lOyBZSYq3Un2YB0Job156D2iLjDHATaL/jOS4KtUsJ5iFz7TiodpxCG0o2GswLQVoLn8k544qkZYTLUVWOMiFNHZV2vSUWnbsW0+YNXUtFG4IoDXg/g8FrCCTIIxtoRUWDTNLC8aKSt6sVbM8ReQVqoUF8ozuobEtMn0NSmwo3MqKGOzlKhCYG/sLCppqmSEIzXzhZcO0y5FFmmCx6OaNOPTSbbMFEiTkmvHb1wnKSR/hraebsEidQ7AZSjgSiFm8eOnEG9KeLmyvSdJWrnxySonpaFgi+gOkeUANFoFCgXpjVavu1gpIPzFRsYDT0NZJxGVHL2pFzcE2yuFh9oFhjhkTmA9lM2oyMEbI39IGRzQnUM2Rpc7fiIeYCDRVPTzMTKgXRw2DAXEFQOTBG1TI5V9KGyCVjFisC+A0Azcp1npUzsyEKWNuAwnzUJnT1HXNTuD0g2i3z1jcRVUbYOFQl8fQJpBKupswrk3g1bBdz50gAyBcN6DHjhXjTeAvSEe4Mg4BzRWdMxjUP9XKpMf7YgNyTbDqTXzvE6rppgEfIQQBRDlm4PLJAkdublJzRfXNCrdIrxD9w32qS/kVoykim3HFOysKqgOfFVHIKSK+vdCwblK6cLy0E3NKKLC+FVCVeIPQ+FFIhB5krLX7gXC4IxKQqjZyvKIj0vqXuvHYUIkeDhb7lKdwxpZOyKZinQF+UG9tADVpSmvOGAmkQ4ZWunBtnjlptEjMwEXXF1iF2qi2C+0k4hqAX6yYFl1CaK4kkJbRsdEGJgfAQXUmcXdVbxKmEnAC/GXlM2ybUXGyzMwn0BkRtAYvgtrrW2K5SZna0xvQ2QDTJ0hNdLa3aqR4EFmQGqcYAJG1PuuqkTjehIQDpUe5B8AVrN3EFN5W45IUyJx9LTJAKDxA+JzwyhyAzhwDkqqOi0tCsCW8DRoaMmLKB0yaaoDSHjGwCps/gS8pzCEkhrALMPg/sPqjCNApZNc2Fi0iAEVEeByY6ZjUDI6oNW7FVCdMCFWSAc9H8knbm0nKFQ4aSd/kc+X3Au5lLT3JYLxJ3bMcywHIwCR6AXCSRczWkv6kIA7M/p6uBb8Yo5BzokM1O8+MRg6GSBw4AmtloVZSOGZAVs7QmoEYlde36XObCfWHNzcAiANxHJ5/EpHpSOEUoGWls5oGCQKvh9bPEiT6T5sFAdUCpAFVS8RBg+Z2MyKknBk8EaMw2CRjkNA4IGwJHpo9rTN2Thvqy3JE00AZadVXAp9APjNJsU9GlNWob3QIaNtyK8EJpUDKf49CDTynzBmvC1jwh2rYACO+c2QJ1Qh2xXXMSujxibrMC4yMK8sZ4xaQ2s07uUlgWpKuNpVpdhch6QlEnSMzYBCUmNoFqCp8o9FAGL8lbhnYgceQEJLazO4V5NXIgG1Xw3oqQ+0nsaDQGmfKWCpIwFhQUiWErIBDwlWDkwTDHbszDIgkNWNknAG6AT0uo6GlCnr32xzBYUakZOQeVG15ifdk4u1oj5yszg2TO+Di8gRlT5oEroyTGqs8bNl7mfWQXqXG7azQGCfQISVM40ajTwBoYjWEOpJpvEzdzGVuGx5oGXFMTIL9Om5Rmu4rxOjSUxjx8OfKFfJ53PJVWeVDSCDljIIwMgisBnVUbGFhEQPKrxIK8wa/RMdMZ1iZ3IHOFzZWZsAgABPZnGUZbuUwTHjSsFiL5WBZZEooQIJNJbOxRzEJHLKLzvHUCPKDlC2IFofgB1sAiiPo4jv1eMaW00Ep7ZNDfQACBnk3jQI/G2gQ/3hhVQ4qgoB8wQOQkcAIhKQ3AIRJaW3GnjcuYYqSy8yYoWYpOwHYQRrHdCMIwMT2T6w4JN5obBw+HOL6NyaQ0y6Ot9xLoCS2+nfXJmMLcFYbAHlNzIlQBap6hQXD2TY9IEDqYAJRkV1DNJea4IlkcGLLA77m4D/muLVGB0igNasuI7yOqQAZ4BtiShNacnjTrFaVeiWv0CEkAS8W3iV1oxayBNCUOIb0UfBLH84qQ06Biu3FRfWzCCqPqXXUPQSegvsJ8NATbza8A0lwCyoVkMaSKziVBD8E6RCBBehjbvEProp1j18HkgTIChrTU+DMgP9gUIKpgOXXpWcEKNeOgESp14BAy+SYBC7hZUzdvJLcSHBuST45vEjqGcY8RG/sEPoJVUACdS8sV8uz7y4ZGw/3ZSeFOsXcPo+WRtvkPTXX+qkXRypfas/Th+fnNQzMy0zFHv76dHp8cn5y9HS0OyszV8ReLtjoXTnqx0pvo/upZ979w1vzK9z91u6RsWXF/PtyiyKChsqdY0qXfOoRQfP5Qa6Mffzz51yjwiJ+sX/35cDl5/7xw5hWa9f5L/zEtdO3f0nnfjJONzLTRyy/vHs55y0fXZm8PJ8PR2onbuRVXp9F00SJgumwfMF10BlhfXubvl8bAF78/4aTlOb8sX/LJwWrXokAvTKvS6CT8mG79kNBc050v9d/5/6/Qyc9W3vgE9nIPIV7f+2MCy7j/SvxX2v6V+q+s/StbX1l/+5+8WHbhYvGFiyUXLpauXuw4TEVg0p6tnbg1w2Rrfw2W7PUbpjvX2+XnH9ONycbRs/z70Ua9p5eq7bUe+Ml9Qran++ic9Pv5WY3PCpdNF5elF4WJ4f2tePWySbxy3aQ9I/noukmyd2FNDb/+GcKlLt1v9Rk+cSOP56+e4uKF6/a6y2f4xMTosm0Dij+P9t+Mrn93cnp8MJm9+i7y1pxp412XjXL8dnR0fbEA588ZzaL96Dga3hhtnbR78x1L8BX/OaDLGqcdth+dzQ+4yXh7sKPVKq1KTwQ5DDDCwxPf0sg3ZsfHko9yLeaUfglJ2wkC6nlQwvpu4x4MKETJ1T26Nj971n7RLRZoJx6ReQ8c+nC7u/+CFsszgjKRT/QXsnBd9ED4RkPz2T362umaSXs4D+fwWeJBhVHnPIWu6StVnKjzgP21NP8ZbTu5FQ+wR087XdPtIDwyOqNzXhNOoeltaHgRM04ekyt6kE4k6uw8fDl0yNV5e9Hr0F+Xsz1v2eLRinaGw3f2oh5nNotnb2e/dlNgvpaGJ63o+Bgkyl7U/5xs6a6Ig9EfI7o0cnWAT0a77D3Lro5Wdvyjy+cniy8ZY2y87uUv3VnZYtFRNLkRejNDvV+bev9o6yR0hT7ZOqHZ4s+HVgA6MNoahQOhwYRLKq4eXb26NvljS6ajttEfW0d/TNzBWodoP6Fz5mfIjvIZEzcQ0H/rRQu75ei2w+jCsp4yklwCOSmuntCs4Nlo79n0jyP6AZ/y++tnR3t/9J5NNYntpV6EwzMOT/akdPJ/veHQ5I/ZyhzsrIqZVsrqNq2E1Z1a6ar7tBL5xux0cjJ8tXaose3PRlfy69Ot98jo6d4ff29lpq/xHjF+tDzoy/ngZHnQV/bXZ8uDuokvnV2+dLq4dLK8dPqpS6eLS8fLS6fLS6e+tD7zf+bXT/asZP7eir/lY1y4oYX38qz25kl7rcnyrHTlrOWDXnjaZM9Kbn5WNpeeV/rtuPrtnfvuScLPjG+7K4BW4bWZLQYANcjzRbOvpPyvra3p1atpHn5mKT9vrI+eTelsGa+s9cV3phtb+frBsyltCbZs00zXV86Tteld0c7Y1rbuOl2P2hekP5NPnz+ev8Po7VZ3bbwevdx6xI/2CbfGG2u0OF3fWHPH9/AzzTkh9QlvfYQTxhdPGG+1Y/noymFILxdffNt+cTy/cja/8vjird/6hNCcY+ugnZnNNAqPdOgHmm1pkjZ013dcQzor/C1zL3rFkf3o7NnhD9MfpCjvrOnj1UnJY6Y51TUoGyAH9/1UF5htzP/UKtnRl96t66jU7M7afvRqPaq1En2zjX2Ejn7fCGp4Jg28HzWfmvd2n8629reOt4Zb02i5Yy9subN2x+6H2dxfHkxoaOWDx8uDWmfD8PXh8uByx166dLq4dLK8dPqpS6eLS8fLS1/YsZN2wfQX+3Zld5+tbN6zsHlpo5G030gW31gZx3Ijn4WNzDfS9htpe/KFQS439VnY1Hwja7+RLb6xMjnLDX4WNvje+Xk0PDyeja6vGOCfsrTPo9Z5Wp44iiay37e0Mbcmy5Ye2qr4D38ccYPwx0bOn8niz5o/08WfScrf2d7epS43tXuLYD7PFl1Vd/0VU9TpOzRp221vYaoPHSuWx+qIriI6Vi6PSfND0ayDdJzT6qeb7HnUdjT8+ofLLz5ccfHhyksPV114uOrG6Cee8Icf1ofh6S4+VvyJx0o+8Vjppx4rmz/WeXQwOdo/xMb9REvY8/PztdZ3Pjm4hgW85p5D1w6mx29wq+Ov9Kz17blbffkCK219/0Fb3+Wfz5e+34sDe/f/aL37FwfXJkeTk6927F8sbu8Gt3btf1n62r98ytfO0uiXVaf9l0877VoZ/1j9pHv35+07j/q/9+TOX/jgUffn33qPtF+AiZcFiOtAPw0HO+FGEzq7pAwcPMULphqtmjozXxe8S3RDMOYdaLUJ4qDvcc0/yWkqAEl2gRCkNs74PqrZCdbkAS+UuzKQGG7lMDD428QobOjkCzJUBLpSKqmIWlUO+zvbRVraAN0mJk5NatdEa1kG4hT0IoX6cRFAjnDxNIHUx8m/qHI0EF5X4rGw0hKoplyYbADhcxAd8HKYYrUKVUAg04FXmqAOmA05DmdQyNAY+KM5JCxl0AHlJoX5PECxEG0DAFgZse/IXmaqQpIU0EM3oIhIIAFHdZUs4WfDp0rTwjXOJDvTRnUOVbsFaSxnF1NSObUZbdwig2Q82EUnYYmkA6YwDohKGwMO3eXDwGCK5cmkm/3X9MoOuwO4SRyppokAZeKOwMdx3eZxSKG7dCF1O4sals/S/SCg1IBpAjam0i03gM+7EATkDMgNYBCa0YA5omFBXoOIcAC6DsW3AfmcuDlERXF9Hnjcqb11KhueG0KYhJUhx3FlGYTYLlXNo6IhvduQyiq0TsrKZBxw+EHw4LocUMAZTTvAEga6a6oVySe7gJx6RJcxgrchNR3RkACaTJA77tNTu7oScGvjIgIYCYlnuxMGCWOyqjDyu/CcyCP0P+a0AsMDtYenk34+gcyVUtXKTOXUr5NwY30bpkDlLaiNxijhiFoaCAw9AqoJyCWCTGTBuVS4zCkNN3QAeHdmLhX4OVyIFpm0OCASqxIqnJhUEqzqVNnie8Nq5WAxmJMC6BcONyW0cCJEDUzy4ELoS1CaBcbdCMw7T26E1Z27ztAPEopxID2HdcqVnIVbdJgzjppiM0BXTFKTkP8q6RHQzjYlGST+U7+B2vBz2hqUpmV0gUhsjhwj3JhKRuGuKOT6CIWnxpkgulLDs8h8FoFmTlNs1nhz8tRmMnS1HXCaCPYBQGxUy+XEjTPuWUK+SAloYEijroa0X26a6Spk3ZA5xg6AZzRBJHmhNJSZQbVjrBjo99yVNYWxi1UJqsnUBw3lF4gSo088WBBGTsBH8DiQj06NVapJeRvaEaqBiNybhTgxAWCociA3joyDNNlvg4Ifk72CawTeTZlE4Yx1AaNp1tKxMAEQPRPLoaBTMs61WSWcWmZLa/zmnPGF3Y7cE5uHDB/cw9RkAuXU2oZhjuC+iyJJTxSBo1IitAiAb2PVAo0xddgmzwboGDdeOZoL9pMh4bSeiU3vVQV0c+xeVWllaLzrUjPg3x4soBwe1kRFFCtGoXjR/O0FpM8u6yEdSQl6bLIcVlcGkoDaemqpS/fscDkjWxL92YSWB7BWJX5hAPdhTabuBXaPjBJKSsMtkdkS1J8l0PWA9mNALjaESYtsBlmYJDb/AhiU3OkI+otI0BU8bQ4NXmwoVxMav5hnEyLe2LwmLhOA2C2wnSMaEmed3UzBtSZSFIbpGnfi5zSVm2mtkCvUIYP2dYcMKm+MvE/IddOagwmHLzw1CVTR5Ea8NFnoc2HuF/PMNqad41JUQMOi0tRUg1EK3AC4q40TSSBW4AYZ6SzAHWx7eBPcp6UJWGbTtEGW6EoGijpKM+xRPIidQGkcGBDga5HpWo2CoD2E+7wlbalvXgfiExBPpAFt7nDcBcwlnFzMLbzUIKNDFwswHaYaAR9CuzOTQ+S024O6JqXdXoFGoaMbKWdtQRJHEYnYHB549/QBKVGYxQuVhBEF9wm5KtswaYGqL0K9PnyAuiWwb8CoUFtB3gUFjOncaTIEKDJzb7EsoKcDNCab0y26r1JF2ww/EeBwqixpWteEgl/Wfp64vQPQtjS0CwQ6Bl1iHgHNAQAbui9QlmEODqBlsTnmsYtMggy+FeiXtjTFqAVFgsaHkiiC+AuwCyQ/iA+ovprU3CVMfkN1tDE6PDPFa2D33Y6Fe4HqyQL3GG1ISgKy9GeSYPMz5nWg16NEPjEVJugPuDucnTRzXTIyXxV1opBE0uGJPoypN0HOsE3zXSFVSKfTXAdii9IFBLSic9mAbptjVHrdmH/MhWLkr02oSJ0oxipYbDAdRsvD38JbNOqIEt00cwcHbVL4E+BcgKCocoO1irKSPDQiAUxHawQStDls0OZ1SV0/xuLB+KNUs3aPA2aUSq4Sfj/SoIAjpdWylsIN682s8Ji8Rn+wfApztcHQ4S4zLuqkx5355CitLEx8H1NLUWRN6OUIRCR315TYJPGunoQsOLYwcg85SPnMMY0sQEOCFzdDCj06MHdi7wrg9raBUGZY+9pl7FSAhXBKFGmACyEaMlfUA+qS2HFdTOLd6UKvBj7RkqWam5Zcay8qYE+nujpq2O5AkyLgXSDqU/doQ2pVrgei8N5cmjXkbDFywv3czGdFS5MC1hFeEVsFVLYrxg0QBAAb09uJOkn8iAZ+bzYFXVGMadY+K2E7QNSSZHeBHRAs6FVcXF/ZzKa1FRaEmakSs85WNsWoGClbpt7SUJcATjSsxtApkHJMEOZs20EGTYCudqsXqNAwZyq0UWaUFrT/We2aDoYKvYQbLZK7d1UIfRVMB2mxUFSlLbvG5AKley+Vfn+5uyPAcZ+6+UPpsh2WDnqK7qVm1Nb7KnALoCgJNNsU+Zj1FuQQNV8IU8AZkFFQvQSXkmcYVw+WUcK3lIsD3E8ac8sVYeuULXcXJOjwG7qVTI5YlyhlbwOxpcwJJ7TGpEBAFlmQ2g1+Le3NcvfLo5jEoN1Q6gGMIzB2y80AyF6n7t1A8bB5T90BFd55AEqAnWs3vAPolGam8YIMknZIufmhSneDMMIZ4AH34pKxQVq0h6sBj7ELoXylLpneMrV73QDso76f5QD3FwXCucG3dcv0TrEmlWxFBCbCRKDmhGIbNe7dBKipwuyD746qr9zlfLlbAIBqtsNCyQKLxvw62Numg2bR0NE2tqDD9Cztx0OjE7ulC1WFcWCZLTFMLD0B8lEpZwYRiHwAnyBFKZMoTFRlMhGGilFKwWPopEITCLvxgBlz16bDHBgYMhA9rpin7F5v0VwNeiW5+Smgtnd/zMh2ifwFYz3Y19TJF9AotT1DYTJwiTmNPfBjAMGDd2zaTnXQQxogRVc5SvLdFS00VclDvSx4ssIkL9TRs2/i2Hy9Jj+G8bCGthN4O6sQeBCUc4ULr6rYPMxxHUhQ6BfAr/S5cqvN2jx55t+ErANJBp0qZRiBi40WB27HhlVZuswXM4H6Pti0oId1eZn7qAPlDDTc7r/oig6Em4ke8XYABWHCuytc7hJWM10anxRTGUgFs2vY2cFuKlkY9904hgBWHb4avXZXxEA9A/NoYGJoTKpfuC0PaOramigHFo4JbxqXwqygICEL+Cnx3ihijx2AAkBEkRdgXqhngWCZwI1uhy6EoRUexUQFbEqmAqNtAVgvR0xyszLhkMDwYvQ85TsIwtTYvZx6hNpsg8gmJJkpNan9bgzxhXQqlIMDJyvcjQyApDS6aZezOUURxTi1qY/xEhh2axCgvjCbWXGwNoJfxxVzPYphqvQVcf09I0hCw+YGyqg8OOlmmA7cnDEVbEZXQUUQKItT6wOtdIDfZnuGgxiApEv5SrdvlHQGRWxSIfSbMfP098Axjd0cEg++CKZiaZ6ZEBJKzMxgNCqyxW2iUnceDMvYgH6WltslQMSHdAI9TcUsJH1MoulNaYwd6LzdFsBU/HXuChHCXlRqwxmQu3mzqdddntz2l0VdE7SxhU9Up0mLloUaQg/weRlMsYFYqYaZIzVpYQ6+Fz/LpW3wrkRup9NYGELtMTf1KGXXe2xcME9/v9TlD/Db0qKDorUsgNUgJoXRLXFFWWbK/8YqksJLupY/g+II8wiwHoFX4pqZWcrgP3VpB9K8CdUxjb3JzEWj1HRaNELylrndhWtbCHjVNvskcOB7I7xIrLKFl0IaYWph4+dwL9D3bhqR2mPCRKN4sqLTJMGUxG1d7CDG5tC1TkzN95J4QniPLYUX7LR0y3OLPdr40q6Pfk65menwJSEZdJuDxIX6hfvtuI0v/a15UYT2KNBz2InQGvY39LQV3WXQWGhbQI7YUloXVCixetJA3mQ14nJKlBPMTqbMBM9IaSPRMBhqm+CK2eUhwmh2XRk+jbvmmASfIBsFQXVpRQf1MIx5uVUObAXuT0wzMjyoyiK7YtnKQCh4CW7WDeNdYsodqpDpgkx/VcyWwux7qBZTWoTW4rY7IRkPrj/RpQoWasrqiEbbz4FbB4Ko3HT4gDJr927WD8guCftAwWAMdkmxH1YO8UDw6w5dJa7/d7UwPFZ6cwV91rB2MjNklbBelSEnQBysMACTer1g72PnwI9DmI/qIrfTTd3u3MuBigZ6ApsGjZr7AluAVnSyY4m1wmBVutkmd4M0iDA5DoJfF5xYFQUxNBkqSBYQqklSv5nQhILYgJFGcJ6m1mOeA+IQkTUKvUncTMgFvhjp5tx1XTcUNGZpcKvs2LFHNDzPhH8HtpVS0cR7j7Y4KV5IzbJg/5fwURZpIH6iiRWBK8kDHiUrAm1U6aBxbWLPECSskjYOZGLiyoQg7nmOvnFvaJMcu19e6AoRE0HA7cSqpMzG9hedJgpcMXwAwjb0k4Rd0UrdoVdUW2n+UDjZTPpdEuwE1+6GM5QnxC5Wy0PBdhRIMHMb88CwE9es0EuQRmB5G3PGnTWatnH9gRdmnTjIQfCLQLMb2NEpOmtrDgu7qnwLthk3cYFiDWYn1/NZrBOB5+1VZrljJms6ItmLwfK1CZtD4+PKfUkxuC3clw8RXpgClYJ7bG4kUuI4JjHVHJA8IGrzWjWUs2buChHT08NFrdRkVe7wRcctqmypc8/oeI54cy83SGMiBKIbjzIEeu3GJnaG1A5N5xpkujE4jJAzx0ZpO8NUmpc6Joqflq6HoR25yxeIMRKSMid4U7sRtqt8YBDIQxiS3oNx5JhT7t5NTpC5PU7sNIf5WAO3W+EUAEH/xD0C6NlTwt3MYoDD11oDSc5S9efoIhYHfFvwlxeuuaew2KyeZFkoEaNHA6EmODNyEyrU5n2hvyepJ+8OmoiY9wUKRWD0ALSz2F2X3LnUDYIzN82CrqZtf8cQcCCIDECrYloIiJLNBkqtOoSISRMaMTXmU6BIGPe2CB3R3AmDQD71Lbji9r7pg+CXQwUd5Wkmk8Z5IzpBM7uiba5DcxliHY4PpPAGEgBxBz/3mKL6tzLhEdohNTmuGyM29qpCw8ncWSZiLcTyE1c04YqQv6N8um5CF8CSHhCOaRLupbux2Smo9nUbMip3iNS7tIjuVK7I0nxRVR6bT9+UJk7nuPtR0xKBpIGbiIb0+ufqyYZeC2nTMrSmrrlIzSsEEQFuukmrMdjhXXBwq0D5pKbKonitCIlTLEDqrSo3zAzKoTRBK60eYE6Fydd8uvRPKLJA+ELMDn682uxR0OOgaIhSO0PhYihTbTU0BEEKpASVikBISj1yaZY09zyIkyo0S6cuuaXuhOiB5BldqqkV9zYqA+8Yre2pVabCgXbNjbnK3NXcoT1YTVwaSVTW5AIO86L/a3u/eEbOLeal4yLuYYi4qdykg+CgFmxBfQ8UBLaVaD9EA/U4hAoKYnamd2a74cXY4yxsVBRuY0k5F42AmPDSEWJ4bEzVX1H142Z89uxYK4UpAU0ixaKEbBiJ62CFCY5CSS2hGqInlNThfBHJid2/G0VB2tgNdF3VnIQQSUrdcOiwBUVO47JUp7OatlswtjLQ4IbqycABUtD1lZScy06h7TU5guvMPOMODecOzRDxoxIqdMjWOaZhg+yjyj3jhXPn7iEOaT/eNPKkCSIZfx73srQoj93Tmf41hZup4PrwsugMw+6ravf4rNvwNeX8lblBqOYMjCCuTXU3Okj9UpdcZ+7jZPlL+pV22GQiajMxmnSK6pEGyuSyCW1cKbOl2rlCaLoTc+GkOIVYJpIJ/appKoq2qVCdZHKc9qfJlq1xLFibfewJGuYRrUugtszN+kkyR8aAG+awreqwxCDFyJyfguetdFvA1G0wC/SFOxpAUgK9IGw48N7AL0WcNqzhhruWLdE1/a+LeX9YtzhOMIBpIhK5xqxwdxM8TKhz3KOgNEd9bmuiJFseO0RBipiX0ritLLxreIMu3HLCkLws9dKOMmcmA6FRD12DjTKpCz+scQdZFVJTqQUfJdQEuMn/B1XjqD9Wjxu1u8WXI0f4jVCtUFaaOSVf+fmqwDrPQ1GAhGPH8GoaGLjrO5yHVCQXsFJ5+LHrUvGS8Ctj4l6u9XUfZOozSYk5gkJki0yci8Rz93ihTa1TS+T9+c2IErdkjkqbqwDczc7pjHTtPjLYE7FrZYtQf1r4Pqkj1jykcztUyEOWR0UufQEq052Bu9GsEFMzCypZC5L8XqMQZbn7UkT5ZGJ+LPMPQv+O44VuNbMDPktC3jf0OMstKwCzIHGQ9rF7EWsdNO4CyUJr7LeXgSMEzgk3dqO4Lo7xlXKjTlDg7jfkeGBsA8E0yGBcKLIMvSZSl6+RKYG6Ah4Rhwvg4kZwIPlwCjI3YsWYyojXwmSbIU4Sx2NLMvCmyHFDDMfl0tQ8uIRG9FoQHBFpIRZ5HnrZUGRHgKsmckpylP4HSWgbhQbCgHK7HVptYFwRjGWHGl4AGU2ehrbLFnqhiL9xBy9zxlAO6UaqFRunCbR/XAt+TJpO0HXL9MaBM9PgHLL80FI4bEBJaeyYPZ2aYrcShCelCOy9PGQZmouQB82N7aK1qE4yvxccf6b7pIWKG1a4B4sN74w8YgwLF0iMKnQehuyQpEHu4A59RsHA1OhBFx7idaEkyHTkoScLdHQQUGCDUHEYmwQemkN8V6Rkbv5r8ig0/CqdECyR+WlopARRSeHUAPKDeKVDqHlIzLKXZeYEfh/Mt9Sk+6RkKGYu7I3AAACpi8l5cncoKiEdgSnc5X4x5fZWQGnbi86jIp3hdrHwwhIhTRyirKPQypnwEVs9h3jJ3cSwUeCDstnp3kGSICXBL9NIuAt86ogC/AFNEIWJuwcRQwaDR0ku68NktpWND9pFELmiVjS0iWbaLFYMYihxdOzkxRDQEFdl9pC2VcuR6ZeSwS7fhFYg0N+UjqWmUFGaZaS21+Vi0pIkEu3G+BI0VA4/UUZNx3J6W9CM3ps4JzcPMgJtUmOlukDdURlXvpImQBrn7oJrxubEDwtlGaEcjRP2SKII5MfcZ4CcJRHnhupNdhWJGiBr5MRQ5cQK0tzR+8osdQ6pwk5vlokUjwkyIuQhTeSYeFj8qIQ2vSu9Sxxxc7OGtHKbHFiYID/xZgOZljYh/FgZQ2NoUEmKCbQfUZIGljwn5twAx4lzaH4M5kPumxAGHKMkaGZzkxL82mwgjrkAtSJMjTynZBl0HPTMrE3KdcGyIfNgvkncCAOnjL4+JU1Ey1DonBAiJM1CQpUYeIWgc2czQEula+RxGm1OktpvXARLQhSSZOhuCGlmdJcgMOQMDrXOrH6z7dRgSlK3xK3aRhnwlMMwUhpRRkAS+S0FkLN8UNWGfpEug9eD8HpaBoLWUO8OpscdCQgjmEWBRGTdOlNpiAualg4+aMQwEpqoq/ujuDOCg82B99MUPcSdddSx8hLyAYrkUe7wnqR7exfBsg86Dx92nm49g7koC/C9lDBB7jAByX82FXCPODT9QnmWbk5ML0jat6SWUvSwc1MKlpCZ2iiTLpxsbUiyx0a2wXQQG1rmJmamMkAvgSYNLYvoJxW0CFg43N7IOUeagjTuQk54unL3NWZZPtClZ7p//yOw8PPh4Wj/6AJseXKwNvoxXv9ztLWWmjaBhrNXR+sbi7/qeb3N6PzS1W5euBIw8nlN4nSL4txRdOSfa5SEbdUUAV34c3bhz0WB15Yx1LMXxx9Gs1C9sLF6JKHIh9qw1YMpFUDRycaFg646AEh/cdir0OyPn4ASIaoEjvQjCQD5k634xsmPvvL9+zc2Nqghbm//dh94+bMTzveB5zfXgOK38zDamt6Ybh1xsfPLXwmX2+BWn/5EL5SRtNf1q1s7Wo8Y1oVj0/VLT/jlB1y8omdxFC/GvcCRb6aXn3n1Ix5+yqD4D6Xbfs/PTniMKQPjP6vHj/ZuhLFeAMRP19tRTKhQ/Yv7TXx539GlhT+0VdvRxNf3LS98MF9Jk8tvvi2o+JY3v3gZN05+Sm788MN/5N0nH73z+N9919QlfPJRQv3ayj2on7mwkjfC9PobR+35/rZPyv3hEbWb87epzbSxMf1pUUJ39Sr1VOs3Ls5GGG+QqPrzj6PzxUDCvlwOJNzj0sdcQmcsK7V0z/WLn1NM5COhyCEcaaf9KKzrjzeuHveEurJPLMejtq5j/gwsN5cKXTyacPSCTFg+wGph2ZdvsvIUF++z+kF7q/Po+bJs5PmnKRo4ZVkf8vwzXA/t7Dw9dGHLvf23az+/+PtoeCJhcTKdjGZrf+rH28PRy9Hs+s3DyNQU1+8fRm1x+vVfDilPP/Xvzw/P19dvvN+fXvn9cGvz+//3/PmDJw97z59/v9le82A6Gv1ztPbn8+cey/Pn182YcDga7w/PtidvX42ms+tPdZVlOfPtluMhOpIu0hxsaFsfsSmYdv/BzzU++pFPVngdfm15HdhAUgDeNBveyj+uFAv/trhBNAlV9Ot/+qbTSHpqPWp/P6EYkV0w1BVme3941b/jd92fv/TjBp9svYvCwa1h+O4komoq4ntHnDkJ3zsK35sEcS5xNbSs+uOd9lUUPt56Fw4NOfTJMR2H635mPJHHMzT9BdfVmmiH9i4cG/rYN42Sb2aJvzkf5TAc4gbnYTX9d1hNTyZHJ1nqQqu1Z/iutnFDdiMm1GPGvKquAvjb5Mx5gCFBsgganiCH/FsZhe6+QyP3xCYfwRbzDYJzM+Kjals/Z8QhCEYBCDH0JLZDH4ILAG7k2AANwBbEiiMcQIgJKnNQmClVeaOzxSPU7RPELX9BHhVmLqgDo0BiJoDAA+BWXiZJCJ/OK/05Iw4F/rARZC0dAgfhDAjnmUcoynztQKVQ6b/QKrgcxjfKTU1QhFvEgSag8VUq0x4k8XwM7bhKnWCWgjT8FSgQEh8110AV2BX8lablGpgfyMIVY1MxZKYoWPA+mCgiUDv4oyIMhwcvA+FB2V5mhUWB+FS4aRIu7Sfhqnmge2gHkwTCiaydWY/5PzX3e9feSMqtjbZ+Sr8fra+vyJqTs4vEAZfXMIXiRx8dlTi99uLdwcFIm5Nfz05GPx8czEYnFJZfUp5JKV2zIUtJumx07RU2whRJVu5t/feh/roxfZbme3/os5P4mU0nLcb2z2RvYRud/G3JunM95ku1zppwesMvl2pTk9TFqe1znUDAkN+Q3EPm+a0Q2NeKD+baKKi09ag9w+8SiFgZPkrbU7LlKV4GxOnq8FHenlIsTzHdBcGXOHxUtqdUy1NMHEJ4oD2lbk9pLoyF+OhiuMlivMmF0eR+pnbAyXzESbY6ntoP1Y44mQ85KVAhn3pp4X39scXL+6N9a+fDw/3Z7Mr0LMzt9N3wBHKBucKav69LkqTMW9vo0dafL65f+nB2th69un55kU3ONnPZCfFHH1D4fT2Ojt+dyPa6LleMUu8tjQC+DFuJrVG27gLtrcRV1/oxvXp1AjGVZsPrev6n5q9eXxQRfzSO+VKfrC70ybzaf+XUa92nj3uPnj/oPXzeu9u717v/eP3ysiy9LMNMaHJH3gSjvT9m+s8NOaCLrTja+niSbow83JPWenr39uX+ycgVtYtfcWL/a210ZaJr7B8NR8cHK9dY142nx6dXetOpRvVd/+jtu5Mrb97pbi9GK6ddOZ5e6fqRvwv6/6S1iLUwFvQPbXXwo2vDra2t2ZmmXrZHe+gkjuYfaqhn7eHov5L1xXFs5Zat6OyH+cF2hUii8Jh62HcvbG+uncidnS6/vL6wb+/tn7y69mYiZyCaj0xuyfw6ww35HDJ0j85XKpLPX07GoxkFzH9+bsTzURxMDg/XPvHJUINefa54PiDJmX/969J7a78TVuvl9XDhw7A0WBPL9QG7Btxca9nV0TIs0H7ccnC163OlmvvobLkhiWr8NDm78Or/J9xw8e73tQyOMWL+nJydX1kbT95rY+mv0fn6/yzuynNNlxdu7Z7J2VaZR7OzLVDX8qxcLnx8tpXGhRbGpbmY/5mUcwuJyN3eevsE68/iFVaf4dmc6mzBlGYvAavWXsGJJsa/p/7dpt5UMpo/kJbL+Xi3uBRb7Kf77968GE2v3ev89vxR52bvef/+495u7+HF3XG3V+bXrxzuT8ejK0f+wuzKu6PZu7dvj6cno5ft1pC7u6Lvptoh040qyE4UHi7v2tEP/L6+aY9oHj9ajO3VYmzzRf2x6Iw+kqf5xkLIITY0V1izsc4MIiLSl0Y/6tWsz98eXHxzkTFZv9buAu2q6ULyeTcNRxMZx5sSkD+kl1brzCv0yEOaXyrWWx79bXL9aHFJGevTIFaXGzgwzmRYH+3d9j9aGxrgDzpjtrj08pLri0UYrrwf+cRoupzGg5UlP5/kawdH1377+eHayargnq7+cbTyh7b38nKHn7nc7ldeTOJoOjqYXRv/fuEOR8s7nH3uDul/6hbfj88+9vPaL72dHo0fv3nbirj5S5ErdPHjlReIitQ+GuqCWmb+bQrTjH87kvHR/jqJ4MzxrzO/df9KBmjVMky0U7b2vVH+ZHdeuK1uMVys7rll6vlqz/u99/BnC5pL31v58+GqqE20SE/+Vn9/fJ1lPJ3rsNHGVr1+NhkdvmRdzR9Vd9mo58xKz1bYr97y2Z9vRm+Op2fXZQG0Kvb69Dyo3eOLQva77mTcO3o52T+6MjubnYzeXDk61i5bESDzDb+IWf1JqOL6KHovYaO/dZOT/fFdD/b6NHoru+v0ePry+lE02z88uT6J9l9en0Wz0VBjvb6vz6f7h4ejw8nszfXjKIyTiMf1ob86ml1/dz6XMq+2Fqtv6ydLxR+n//rXyU9HF/UEKuAKNHxXZq+O32mepCxejE5OR1Ie//3n9PzK/tFL/XJ0foUlOPuf9XOkEexRUoRJo58nF+fkyVKCXuFhsTXap/1usclfrX03f9bvtLQAyM5NfxmKa9/x9N9poX30gWbrOz1Tfvl4mIvvomGkNXDhw9nVq/pcNzseTvYZlCTP/ndaufGF0/Z9Wpjp77SRgjz7372uw/0jvZLPvajzdjGki6vLxb927ZpUcvTnri62m+piH46nutJ4dHL39+vH51vTa6MPTO4sGm79eR69039uvLu2KzdJ/023Zvoheah9N18E+fdH1zyO7y37Dw6P9ZKOri2HtLm2OGV9PTrYevX9/tkGWy+2tdoqbgug8OA/Hiwt2KU+WTv44RPnrm+WJKxkr10ba41gyZqyUcpmKLF2WUPMrxAdytBYjw43tjir3cySGN72X/Mln3jxe5IeX/tN5OLiu3NJ9IUv83H79fnZcwE0p6a87HKsfFv+tL561n7j+y96G+31xlt/HhxdfxchC68Pz6O/eDKu//biiF5+4Rurq+N7Jqbz2ZPj6HA9Or0Qkp/bycGIiKYf2TWr4Yb2GBRrMnCOMPFZiOif9u/FfsPeaY8th4d6ag+GfSVXenGk3VZWXPOracPJG19JyBzt3QjfZSP/Ta7g23ezV1hbHw97ed58dcTrmGP+xvLD9fXr7bGp/TlJhr+6Lud88pp8cPl6li5/eUWf9elr+qNLV93/y2ff//RT71983pO5aXcp7Yp+nvtv6wtrP9674H0Gd/ESB+HG3ON9Nt37Gp9Xb3a4f+JPZtev7EjYL5ygCY7V6Ipu9eaKLrG/chGpphPC6NO99s7nl+Nl86U/9wriG0ub7nja2x++cvjtz2C/OqJ9tLF45vN1bFmZ5csoxMnC9l31v1bjAevnmNpvtl5ttgI6erHVmtKtwA7WHU7ieggArknZh1PerOuWr20E6Nia6T/lr7xcMYO+f/M9ssrS/ntZmxf/3mDrt1+77NW2978Ygbs0/NP20WVqaVkwKafeh7Iuo9NF/MYHRosDG1pr8pf25X1Hr80+2p6SrHxn9YRkfe6n9rbebOYfjTOIBQ/0csrvZDl4rToW6NWrslmTxTUmOnGyeNYJp3N45pNPrl4NnlEqk3Pu8Uz/Jot8HJF5OIleRfPbR71otu60UIiyzH7s3Zgt7z7cOvm+tyHdvTX8Kf7bi2eTvWfDH5K96/7tzQ/wSOrK+9eORh+0Wq693z98N7r+7sbx2tmqs/DqQvAqmi8ZjMCZDKbefOUdbDkDe7hFavZG+9yv5V0OpcMY/Tu99YO9Z4d70UjDeRuGMSR98FN89eoBp7SHorfz39bPz9vX8H7rBTgGhr1qn19aNL7Ke/2fFxgnz4fX33rF+l7K/ffRZT9y+eHSbezMHZ2oNTX0W9/GxsuzG/uzs6PhlYWZ3/lESPzX0YuOXtWbF4dn1+5Zv6z9Sbp5sn94HRaI6M3+h8mbd2+u26A5R4ntn+5P9NIvXPuyp//n6Oj99blHMTq38fz+ePLyCvP+Uu7EPMqqOQrXw72eP9TLs63/iqPRuQSaxIskKQeS1nFZe3n2t5Pr03Wdf050TE+0EElbPwVXZuHBHF2b/9pao/g0S8fn9My5tyMoF0l1zkLgaV9Cav/k+AVi6Hhrfy6UZ5+K+vi3EFRcO14PAoNLDbH1fjy+MYSCVCtFlxm+2p9uH78cdU7WhosxX55BvnukZb/6YsIznGDHPzqZjvbfTI7G1z9zQjS59OXh8Zu3k8PPfLH9cBF/+5vHIc2Gybo20376r2T9nDG9OYtenEWvz6LeWfT+LOqfRd2zb8kLvxwd7L+Ts+B1Y3F9ZsVxigseR991dm/+88Wg19H/undOX467t5rNg6zuPNXfB6mO7nZ2DrJmUz9v83P+r/NbM+78xnk39Xu93Tvt7fz+a5F23ySHL35tzkaDfvd1Z9IZdwY72+PX251TXbDTu9kd93rdwc3TzqC/3R2/7h6c3uy+7v+90xnPbh0MjndGu81Zp9PrPjztbHdeD/X7vZu/p7/Ej28ed7rdw4Pf0sN3v+8env3+6/34t/T35MWb+/H+r82737KHr56++XDYGXTucs7+bw/fPv31w9vRmye6cVff++Vs+KZ4/1v64f3T9Ka/o5veHvK99OTx099+P+x0ntxr/370+2/34xfZbR17eqc91n2xq++edm5tD4Z6lF53+7TX2Z7F4+3BvU5ncPK0M7i92Yn1yNud3mDwMO6P7/+j3+mPO+m00Qmdfqe3+H3zl1vN9inHdH7cGwwn/Z39SWe737n/j81BRxfudBe/P0gebg5mvXDd2//ojx92TzvdWzt61u1qOOqMT6pOVu8Mtjs7/e7NbvfWYLKTHo87jzoP9t/HmnePqf19p3nyqH+zvZ7u12iMv7VjuTfeCWN5oLF0+awdS2fxu8bSH8/P74+5T/cgvss9ek962/uT/sPBsNN5eBp3tk/v+5q9Xu/Wy93jieZsoOt2uM5wO/y8t92/2deYNCeD/vhx889xb9x9pEU1iHWov6NFcGdbD9sZ3+tvD47v9juDcfdBfF9rRGtqfHt7PFuet5mNOk963c3hTP/yLtfTs94ePNppzk574+0nvfHmMO5u/tKZbD8K93+y3d/1uZ3X4+2Dz1z3rLPb77xoNN+LcSzPe99k45vdzkF2V/9+7jzq7zKfzPHg0d993+6T3tPFffUOw/3G4+0Hn71fr995/LX3u9PvHGvsvJdfuvce6Ljmb/Bwp/nn4FbzxPP74ivm9em4+/5r51Vz5XXwMIzjkdbl4835/e6F9/lw3L7XcX88GHceeB1Ouu8Z85eebzbuTjq7nxvn5su8O9B9zk5v8Uy6HuN41e2H5+7zrttx9Pva+IPd2aRz0N570/fW8b9//t5nnVtffW+9p81f9LPXO2Zu+p2H3d0H2f3OQaK1rGuFZ9Xcvv/PPOuk02/vdzq/X29xP+2Lza+Y2294Pq3Vu75fHN59v/Oy+2Bzfr94vLPYLwPJ9eGg97D/+Gb3ya83N+P74dqn93fG9dPdh8cvbnXj0a2z/q2w9oca62fXvtbz9BvW/uDCuu52nux2P3Qe9l7de3Lz4dPfdNzX2OnEP+98GP+++2o2vPUwP+C5tmPkAc91wvpZvLftB3/93jQ3/W+Yx1vtPB7P53G5Tobj7bBObvU7B5+/36Rz52vvt/M+yGPJbckivaftzr1vnZ/+eGqZ8aX7fpvMeMp7Wl2bsgOe3up1e496Hwa/3HzFs/sa93YG+YPd7uv93Q+nL2+92mxl6c5cli5kuK53O6ynJ+igz62n2/3O0deup9usPd2vt5DdvRXZzV71/SRv3/9HdEWv1cMdr+MvyvB8vL0ZZG77eW/l839rXrdPkdGdcXe7cxOd9W98/xSbpste8Lx8QTeffUnufmlenki3eX+sjvHj/cFa+Nr9iL1yM9hp7DmvL3/u9bW5ur4W62H+eW/lc3T5t8odPVd//r7/Hbml79/blrE0uPmP/qtud7s31HyfdDvbvYFtzzM+exjLDusMnna6c3trLJlrHSyl3B8/mf/e/b+wucadJ3M74At785t1403L2CdzGfvLiowda/xfoftX3udfrqEJeuoorJ3HC9k0WFk7u18hm75FVtxm7J9bizvb87l9On+32/93dhd236NOd3uu779o635B7300B7cY/2fl89l8ziUPNv9Ttnw75/N33Ft5x+j1v5Z73/J8fWwO3e/W4h3HK+/4Uef+t+vxg7C/v2D3fVGffbS/j/9tfaHnuruQC/GKXDib648vvrdv0R/9Vq7fWqyTeLlONBd3/sN26M9LffV0rPckH+if3zg/9aS1A79w32+XiRfX5lfa6ZvBDunP7ZBHq3bI0Vfoiy/40p/yJd8Hu+bOwq75+/x+d+a+63/ODn28iLuwjludcTrXGUt/6sl4Z9L6P5/zt755XmV39JE//xubS3L1LNgPrZ/yRZn+LX6Knofx9Ty+/x9sa/aIdP//md01Jhbne68+0ze9u51+t9vt/Ho86fV6fce44l6n/7BD7G2bz4i9dYh1PeIdLWN5l+J428Qmerf6E661c7YS69vuPPjUuf1vOPce5/71GLATbUMuYokfnoZ45COuc2/QmXQc49PPHT3l3dFpn3jtho69ki3XvT/Qb4OgD4bjh8Q3jzvYHFnn1fZgxlzfvi8Pw+sp7nX3zyyPXvQ7r2b9zu+axxNCwpvavy+4z/aTpy9kt3of6lnH27sfuryvXWKZ+7FlwMHr/nhyq5CVMTka/Nb8U/btLa433Hm6rXF0vLdPO3e7Y+z7QWf7Q4e/x53dk+7wVm/CMY3nbnfQ5ZS730Wj9fXocxHxB6evvhQRf7gaEV/+49zD1b/5nmauS8RcP/uPO4P7hy+Onu6++PWXkxfZ7aIz3h1syy3odu7d3R6zqnWzQW+3e/rV0fKdEC0fLKPlD//T0fLXl6LlTz8RLR9ejpb3L0bLZ/vbY0fLBxej5fdXouXHbzunXoU7+5PXO53+k8x/b2uXDV6d/dV5khREoXt4PyEK/X60c9rfPhiz0nT+k94O0ejeWefxncE9reUe177JGFh94djtut+9ud15+vv25vvNzc0PG9r5t7c3+d/pxs7B0emk93i4EzR+0u1k2knSGD1pRb7/6olW6aP+w/un97z6t9t7atc8lHZk3JPe0em49+SuL7mT3xv3Xve7r17f3eDvW/n9jYPt+fd7XLfbXvd4cd3uPY4/Xh3vfHyMdXXsK+O92e+ivZmvX7bv9V/Pj9/m+DbHt/uPDrY7Dwd8d7N+MD7rPBqMd3cH7yv+PhhnRa05y9q51/P09DzbN3XO7fnzdl6H58ViXZnj3XaOt799jot2jp/yzLufnOP2npISGtPxN85xn+tufzTHnZjj979xjnc9x5OP5viO53jyjXPs5+l/PMdxO8eTzs8rc3yrneOdb5/jpp3jIc9865Nz3N5Tml9jmn3jHHu97nw8xznHf/7GOb7lOT77aI7veo7PvnGO/Tz3PppjyZIwx2edBytz3G/nuPfNc4z14Dke88z9T83xTntPna8xdb5xjgdct/fxHNccf/CNc9z3XG5/NMcdjne2v22Ou36ewcU5RoaFd9Wu8fmzrj4fzzt/9tVn/dwczjh+9xufddvP1O7ZO8tnfczx3jeup20/6zg869+3by+O/1v75oJs6k7CuO5LNoXrtHvqG9bhBR3Q/1++1wt7ZzJZPOuOdUP8jc96QYeeru4LHe984zvd8fO0MqLz9HUY14q87K4+6+rz8bzzZ19dw5bFT9tnXXmv/5Ze/9xe/bfk4ed0zr+l1z+5VyVDdhZ7tfeNe/VzOuWY43e+8Vm7fq+PPtqrDzi+8417tev1O/x4r/5bdsQFWy3s1c77lzJxHxwYDdHH0915ud3fDQiL3//hZ0fXvDn2GOZ7vvu61x9O/uo8eUpvjifdJ7udzhMyAbOAAuk8lJ6xJ4q+2rZ9vNPuCT77rQ8ag3F0w/Vv+/pzPY0NrXt3g13+i+3t7q+ei/mex2Y/I0rEfTQm7JTdy/fpyhPtvvZ9bgV0y8vL97mp+9wK93nl+2zvXr7P72dEmrnP9q++z+2P7pP1J9thXu+E+7y9fB/m8k64z0m4T3r5Poe6z4nvs7Pr+9y7fJ/to/5kJ8zb/XCf5PJ97uo+98N9Ct9n583l+3zQfYpwn9T3eXD5Pjt6Pzux7zPwfbrdy/f5WfcZ+D6vbvo+vY/eT3Omz3yfXng/jy7fR3thZyi5OjjY3OxkBGduae/d/8C6aj/bnX/WjeefvZp/dnv+2fbr+Wcn88/uzT/bWVyzmH/2YP5Zr9d+1r0ZPnvInD7s1p3u7f7A9peev0dEap7lIvphf3Kg19570hsPHt3s3uv1PoA6Ggx7ncFL/XypnyP9HOnnAc/X6/TwGePetuas23vdezx4dLvbj3tng8f3u6fjbvf0tNuN9TPWz1w/c/2s9bOW900EZMANn/SeDB7+0r3d6x0OHj/s3n9ySxe+dVP/nujfL/r3Wv8O9S/Wv0QOPYiurvbArcHD37s3496bwaOX3fuve9lg+FTjHWqs+vlSP0f6OdLPA/08GM7Hq5d82N3t9X4fPHrVvfOklw8eH0pkdbtng2431c9UP0v9LPVzQz83BvPxvu3KXt8fPDzp3nndmw4ev+3+HN+6o3Hd1b99/Xuhf//Qv6n+lfpXzcerNX5/8PBD99aT3mzwKOk+6PWawVATMYw1Vv18qZ8j/Rzp54F+HsTz8f6sdde99bp3MHhUdO/GvY3B46b7T83jPzWfmX5m+lnpZ6Wfm/q5yfyOg2zshD3cwba2j9P6+NbT8zjABKwYcYDgc7PWva63W7thbs+1EbaubOnuI6/3VoY+uSBntZaeai99+Z5Pej1iA8uYwuzX4DP12ujYvXG4p673obOznc22Heth7w5ejzuPn+jTXkCr/NbvSUZ373S43/1TfX7XvtXjp9vhmi+7nV9nRkvsnnX6L+w335wO9H4Pzjq7Oqb7HO7upo7w3XQmuPNqNmC/dJFtuyfO6BwRJXu1IanZfxvf3ByC1ON6tzqpo3QdooD39CyO+r3W3wP+1rxNB791P+hJXnccUXtCJrm/fbq15WjZ+iq30KOzlQbdo6tXR9eePx/N7h2/fHeov1ps6pI16dX+7OfTowfT47ej6cnZteH+IcQ537Uo1e/W/za6Nkesjox/vXO2tdLMfHKw1j+bF3S8P7vRP9tKFpRgF897sTjvzdlyuKNFG/Kj/Tejre+6/5y8TV3K8V0oxn8zms32xyPYH8wbdbI/fL0Vaj3Ww1/nL3RTqnPmDzX/2KxNK4RhJ9yJUhHwyiP9eR5NKaBbVB4vb07b+WvD6fDx/ovDESRbVQPVM8Ti/x93b97dyHLdCf5fn4LF8RSBBxSxb2ShqjOxJlZiI0GwaSmBTCSSADIBZGItco7Up2XZbcnq7rE97m55kXe7LanPTJ+WbHk5pz9Kt6ree3/NV5h7IyITCZBVj3x6tmfmnccCEJkZy90jMuL+IggWEifw3cEIgmERsC8/YitgMkRE4SPpahHlCjMDIwRNIkHQdRBGK4BoMN4Ipm5OILwAVhzElMReTDAcj0UiIW8cbg8QWKc4JucOJmIkMXIEM+GGg95EOByLYDJmL8lOi1AZBCQEQYUQJARB2kgmXQINggmGMJU/6TgmysUUNmFEGQghRnM4ggiYCI8UQABFf4jAMcYw+TkmqUZUygTCv+K98E/Aj/h2XgL/GcG8/CQ1dALzESFGIsLfhTBLMCJBYY5YRFZGtEZE/kZgnQimHg37SVLvIIIdYMJahHsAipK04AiriclqMalmOEq6RPJ7Y8JbRCcOIORQJI7Jlgk+S4LkKw8QsDMKbx4iECCIn4EJLkOYShZz4yOUAuZ4RrzDSATYgWmlEdsHkzx7aZrfGIENw+TeIQotBSNEOAWSvB5ziGMue8yAnMC0ygQRMBxHUBwCb4BIq9A5gs0Zw8ybCZLAFTN5Uhy7BOYmReB2ID/mS0VgJJKrNU4ACMIItRAnKJnhYDyKkCeYDhcTS8F/mFg2jghcYeQb5o+Kwg9MKISSh8jnCCOGqXUJ/CCMN46JO70kGWoCYQm8CCaBqEkIEAQER7FDKCwYIybZRkBQkvPVG8M8+Ik4AZ7AJPYITBGKhYGeCeByOIIoCgmQ5wimnI6GYwRnFVE2MMUnQWNFlIkwYkdi7nBE2YbBYh6cIMEpDhEEd8x7Gg3TRK4E3xcxSDDRPib6ZZDAQQTFA1XARMmYixQRGkOIWhwgSC2JGIKKIvg1wj1HSSp0xK1BKGyCzYl5iMOYQ4kAHkYIzjcmVY8SuDGSTjSKqc4DBPccUQsw8T/BtCaJdEC6whGEjUNobZoqmmSmB+4QGcWMyQS0AlMdgzUIE0h6ZCkiQmA62kgkhqzBBP6Il4wIIZh7PIpQjSStcBxBxzGRapCkyEaEXy8mOkYwMkzKiyjxQFqCzI3gSaCrcYIthIB4mFc4nIgTgHgKkJEgMJ0IH4TZwCjOMmbV9wcI2FICM/2C9UDMmziiIMdI7nYgUDxIpDGBYPEIq4NJyzDVL2boR9mOBRCtAiF4/RQ6gAC8IZBdgCDVYKIxTMmMeewRMhC1B0r8iG2IkKbhOOb9pknv4SdJfoa4UMAwBB9AFDRMmI1mJoA4HNh1zOidoOBPmLobMwMjNADJ8R9DYB1EHCBo6nGSTz2MPMQcWWDoEEMUUyvFMDl8gGT3QpRsP4GHwzRqUYLaTJJZIz4BCgwY3miCQKCEEYoZuE9Stoewv5hcPggaGURYZ8SZwZS1MW8MswTHEAIeAUcwaRvBnowiPmXQG49gLuOQn+S2jQVoKmwE4cD04gGS6JlkGEaAFIQGQ2QTqCYeJ1YPEwMjYDrITySBQMcIe4TJehGHECFPMOu/F8eMcAwEqiZKEj4jIxHHPRxHAA4ELsOmMQ8xVIAp8tGIoRuJEWQxglgEhEGzAiYyGEfoMgQEjGCCeMQrwwS8EYJbGiECSNC+QDxAxhGRGWHV/KirKCBAQ4KtiUl+Mde/P0aSVycQNYqgzcXikRiaSkR3g+IQgeZAaDJMn4fgQIjvgBmFCTAOokYjTjaYLvCBhP9xMBKIjIs4KwGSKZ5AgoQJd0hSbaAMQt+hMYcOAndQqcIIooUp9hDgDQHASAJuGC26c0R1wXTAmIY7RgBW4wweBB0sWGWC7QGKjJnBMTdbIo5wy1GC64zYBYgJhRhRaOUR5wlB9Uj6dy+iuwJ/0J6C2CEIQoiAN4YQQyNKQJKAQwgkgShLCKEbJL4b9RYBeAiwKiZQxq4jfHGUAh8i3g7GBATuJojQGihTCGeI2dQRwwAxhfwExgZRERHXEmUEtABsAsJ2gelBkJ4wAvsQyGY/QZL3E9gX0EzMKoimKg5uNO4FTiH2BpAyjtBffhpgYH5DTH3uTcQRMAbTgCOqL4onoocHES0B7EIMs7gTF4FONkiAC0MI5A1OCTsYJInSia8OIxpIjCBgYaZzID5mUo+iuyTgiSFUKmAlQXQJI6xeAjNXYyp2xExDBAqEEkR1JvgAcQIBjwB6cUQyD6D/RZw0tIWI1RzD7OAJVBQEMgV7AMIP7gfz4fsxbyPitMURAwAlEOGoEXwUpR+KKUI7hiw0QTqiXyMJEeAEpBCxzxH7A2UUkcmDBMAvgam6gwQAKUJQuIj+ohyBQCPSWpDEl5iv3Y9JvOErZpOPY7xA4BWgwwib4Sc4CCRpP5oCAjJAELMQGDcev4YYlmbDdZ7GpkGxH3POekn+WMxjiAijULU3SmJK7Nv1vYN5qvutdajPwJOxr/2ntDYxGX9pwu+k+MZlvHqVFL3GbVK7Eq8xja7HQxLgetWXSdF9Qq6reJ0c6H6hXamYQfml+tJ0v35NPjGfl+pVk34rQ8uBcXeHCYfU8WTkmFSQI5zslOAxO9GMeZSeB7xGMiBHPpkdD2RRkmd4epEmIxK2CRgM96mkv1XhUUnGw38zmGa4NMyI6jXcd8uBOpJdz1WcIbBadmhIpiJ43DalzzVzv26wXFb62/W4qfNw372MB/YtY7PfWI+7+ugjtcgjGXPw3Tt3iRigcbcXMQTBpj9PyphJ4cUL03VY0Q/GoqL2WGKrgz70ExPSIL1gcuOKu1+G44zDrtmrwO3t7HXCetQ8EA/4jnB2IM56A3UhH+LZda+TUk4usORDW+EQky8DXj15eOilZz+j5Oyn7iHNHpt6w5ypmuIKREliq0NweEEMKREQ4TCZ1Nks0eW/lTE5pft5MmmQjpGJGR7i7+I07eQApmeh4IGkk6w7YzwiCx2V6Wl4LzlsfUgwshIIaRRJHD5P6qQeQVuII1Ui1dBsMJQu8yRr8lR2BSgtHOnADvSuoY9kU3Zks8GnBpTqp4PXKqudHBo+mOiGShNNYYIxULmBCD0n52NJvh32eB8exwQVI5YDgZIsQGkG5Om/CLx6FYi87FFZX9Pbya0S3CrhrRLcumb3SS9euHZF72oEKpgMRD/peSR6hFWBSkLuU5fyKnh7q7yOuj9Klgk2GaFN+pPJyYduZtxWSM93RRuP/fYcw5uQe2yBwYEgyclApNdJ5aP94ZJ7lUv0oPk6Kb0MnK5fQ2Xrly/3e7D2WMnFHWUsXfu2xH+d5PZ0DvvOEbItvWNv1zv0ZpIjT9C7wLzdwn29Bn3kk/tp8IIBJ8sUMlAyfGR/xCJdZkuWU1cflbL/Ouj/IHe8hGZu/PdN/+XLk77Hcypgd/ukuw1vkbTZSBaTAp747+HSDGsE73tdfINXetcn+M+rBkhOg/wG0VgmF0DX5Ns79/FEno3nzILtmCcY6fJ4pI7V+wYwgJe6oiE/fGWsaiVZSzbwq7jCr0XC2lSSPuVNJ1nN3patFw3oPNzXY5kc+ngBRtMno+lfJ5M9GMDS6u5VC6W+777/MI8kSuM/To3LsGs4/msgJF5pJaERL32YPtvyJPFxL3m8BWauBe4s4E1d9VC8Wi9dfXqD+zR9VYQCDw8fL/GGBjR3t20OMwV+QE+8u85l29FxspvMJIfw65QKSebly9tbVyYJAdnw9UcUM5Uk/NyT6yEQCBMz7tDb7ZVAIntJi0fu095ri0kfrP+5S3pFKArSCIOCKiSwRbdEPF0u6WUyhdde+W9vQblRbj6q32fJLRMlkjIVPNvZixcB+JcsJI7dlBp+b9fTt63u/W4xQ7E1hPeU/Xqf1ty1J9k/BWU6dWtXXZQgDjtw9nrk7s5kcUj40H2dVD9iBM+A3/dsFMjMOtn7auzTvXFxD43D47VGcCePDPlgDKIyBlkFkXZ7QUzBlJ+9GZ8EPxl7xyjERDhdA+TS4HWy+2GrIxGdcAoxWF7PPaF9QIwleHbt0LkueZojwCgaPqJd3RvH9W2SZIp/YIBEWlbemrfsrUOfmvCXZarSBVPQpIArdYhEB9dubx1xV+CGlyCUXaZA3ZcvvbVk0+u4tW7fGkomsx7PG9cKbigna3ATPHoCPwPws+k+XaGUiMltErkXLhF6+sukp9bS8RWpWCQZ78tuqHvmKrtPm8+TNehhdhvjQrTjEpP/G9z42o8hD/yeux8f9ex04pcxyA7cGiSDvRtC2PE6ObtzQTC5tyKfsVfkh+vTDK7cI0XlR8wJhuudVXUaVeJ0AuL8pOlCtBv7ukjawngsmUyKL16ANs+sdvEhkg5FYyYXa9KBiSKZXGigaVv4Dbt2aid6MOuYkfw1sxcvRExNQwXEqEO8DuIvvk723rh0kO2eV79NyiBgL9QrDecj2Kz4MtkDdupkvgLXXXANJywimY+IL2dkPgKf3pkH7hAd8xHdfmXgaBGqhHnKNpnTwkEiCJGTAZ9/mzv7iia+MrAf8KfjpKWH/8xp4hWW+Bd9HMmXB8bDv31noiDNST5Kkj9mf55GL4rb/DY4GRJZhlmHL565WScenlUgG6z8RHvZvDxgd3fzSB6WaXqcg+0cAUJmkldSXvVkWSLpMOFRHZNJW5mcdvMIYpbn4CfWRa/ucWkv+24P5pTe76JspZQyUNTMO+NKR1Mn24yBqNw5sZt7MW3pzDugEwPow+CNCyn/HFUaqnHmQdXdbsz4bHFbxKT2dCI5dwNn8KE7106CMwQWmc7lOb7MIg08J0mVXOttAjD3HSaqsvL4WGlmjmVCPRmp/Rwq9t/dOXKBoVihEaEpa1xvDVOcgfi/HcGsVZHNOu0UKDjNQTSZ47s76A3IBIkhmZU7fe7q3d7OQT9ezh0aEkBfLIc8KB0u8fY2DHrFOPKWppiSvZKuYfZTlppodAz9kFDE34Cw+k+sjHHQfWM7UovC0KBrDurqchgdC6vo2BiofRgKEMVNM9Of9t5gD187enjyiC6f4hxJgR4wi0JSJb948Rxmeq7n89tb41XSUYHbflMJNsdlS4J83Bvphuxyn8iMIUyoVZI/3SDkP5A1EOIDkCcwuvOZPFofYt8ZTxGRhT1rQiHjSA8TLhGeWAQUuzCZJAndvW8HqjK4EE15VhZnwxP/nRvNhze1l01o9sEMQr5P/sX2tsbaVVyDKFwV19fbPFDHXIZLZygwjyxhMrwzsTeUzaQoeuXj1EgGgZJXZtl6x6pjqa2/jvs7BlzJzcTxWJzRF6TnWFJSofviyHFjGYtxQPKMlRA0AZRdU+0dKJh/TVS2otA8npDbIMbEZ+6IhG01JE7yk0Hc8+JFjOQQvArAV1YavL5bzqAH29r20U3ifm8s4I37MT8Z9ouNs4Cjr2ryGfSsoSoaYSjr7gYHQL+XVMNM3tDfkqRqytNGNKEP3TlRFNjSEbtErLw95P3BOO+8YwIF95oy6429EGXVJlGoAOzvTF3AjUV5nczhWM/m3ZHaw5+bnZ+2aDSAMqCiUMTGqO/cxwoH28LGvDu0y9dY3iB5Jbc3T7aFOzcvSblF9WR35ye7p4JEp08ls+SG9djuK7gwWQFSrc9AK2AysyOo2v7d90Y2Z3eMZXOm4n6H9UMKMsK7mrO5YT6N6SY+Qlnq3G3Qg0iO1HZA7zMOxJm8ny7aFoCnPocsb2kTcWbI6C9Yj/uYQLxlyDPOhJF256Z1QRHZBSHNSjgsEWdj0GsTc3CDyPZVJZnFr0Tk7pmKvbR3b/EaOIzj42OTJcuW9/JyPljPCU3OiWkSD/QJVgWfZI/KAfTBFFUNBPvg6/jE12kA8bxyrBpsCVF2P64NVvMxFm4hEdCwQy2H2wzkbHcMSJ2BiT6hNSuTOETle1muh5q+1FjNJweHntnxjQ4BzKH34NC9k9FT1lErbUp+AQG7qiaS5ON9FVoWx+B+vZhQ9YQmzU1jZjtMYCqaJ2qSpRLEaOPN4dzsxw9PDmkFMCcAVhh2NnAx6bhVPjF38hCKD1HxSzAIU31/nbbPmAVB0C6/tr8xonmYf49jGzZGPTNtymRV7+Rq3W3OfFxzdASOBneBU+xGKWX1HakxaJD7aKnRd6TGCrcdfRbdOCdAFDsDE0M6uDjHALiJKUFFb/OYmo7m8Yh6ZK/qdp+QO3CFwPjQLV67PphDkduzTOy2qJUD0vyNcTqg0d58m0gULxRE12CbxPG4P9PHtOsw7eqj2DMcynsCzzZ2YZRJ76BW2gDZt1IpGyD8hm2/jRMNU6WrfbDa9s2qV15NgPzoQWTpxMBJFNMPMUl1wmtY3uVEp/MqolC9rUJRc3cyR50ZUPNl6BC8voXfWSyc38EkRKfvl0TdpeKUBD5NzG8NnzOSDlTHF01AJNv3Grvcbw7kg687rn6dycHBQDRA0GSYDstjfQFBJhIRLsraRJlY9PNSHfz6LrG+TnCAwNtQJUAWMZf9YOP2xS/X9j71na1bMuHUBgpd0n+0NvR3tGGbG3XAJiC2MLko5kXPC8Ko3t66cEa97cLbO9qszXcjqb+hNQyOyRjWadkUewNZcukwL8RqTnavu2ipt3+Mq15Jy6qisXwzwMmXI/KFeQMpIrqIj1imO0mKbY1yg5y5+l7iJFH0GjB/vRqAxMy15UycbONul/saVNMgcoj22VoD2SXfuYMZB0huEhrM5OlcnSH2gn5Ah3LAFO1gSw4qLFi1k0gPtsKs44Fq0KiDqBk8zwizdF3Rb96Vy2WnNHVRYlaORQ2DtLEKk6udliywOpmSW5UlzFa9Q+XdUP7kEGdb1/aknDVP29GBrOQ3EH87x6bDqBwjbdlg6FqapUHgQxhpcBftncNWYaC8b662igsWC9VhMpiJBrhSy3rMCF/BeoDpmG1Nx+xum23eqRsa4YH6aN1Qd3SDBFjgJVig79rzbClRQ26x4YALo5qPYnK4zUBO5r2a7Hruxxfk6HQsv/nGPEHgPsfqEqU0Y+Yx7hI2ULjRCrjcNj93OC7SYhPZbIf/Tg120/+8tG7jmKw142jAnhr7jDSOERR4xgZ8JsJcFFr2fpy/jGlk3Hs83s4LjC/rmvbjMiYIqhV6UTeibmVBtd3Ivvsw/rHchmOYX+xBrFjxfkQjPlpOxXs2fEeCHqI/seY0EiEpqJ+mwyxAICbQZjIDI/4IZ9kdW86ieYL6yK+Zg8+aIwQB3rLgwkgekvkSGENHfCHS+GKpjqSeOJNOyMLutmIhbUDYcXW92ziWzrGUyNNgK0/sQTpTM076u09axSMstrtQ0U3iEYwTgoHNRFJB6ZvYIqlsRVKxRVLTcTX1Q3FNDz97GIzCJzpG/OzjvgX4HLm9a/xcu70oeNS1PiDF1qVHijAbqxdYjMhHpjxaH+CE3b4BR22J7/FBWteOTER3ILNzndVJIB8e1B9oeymPRsfUG06+4tDJ7jxVul1x2wvbJl+59u+17pDtvabtCcCEzv8faJ2Uf7l2qbLYTR7bNkbasTET0hXp0TZG2p1rQwA4IwEgWhuoyJ61396KMAV0yXb4iHRwEdxrCO8G3r537l17FXBBMjpD623Bw4n9KZK7rZzYImhHdvtSp2nXAPdDULd9EeI1khqwWO7LMzAYqe1d3EjRYVY2GHutWMbpYWXqQO8hDKjbWb3LGhnIPLjGMYRPDXnUt9fT0LQi7LXmdn+8Awabwj1/Lr54IR6rmiSvqmAs3K+Tflylt2Z44rEMIdvaxes6uGPN/QamYHcuBLsYASHx/y21mTDAVdwhpgOx2V2HdAUBAz3DRoNhkjHZGla8/IatS7kUXJ1nC2SnOy4Fwr/JY3yGpYIPxH3s0v9f4j42nMfFfY44zqvvR4H0q+X9Gd6MubPIAbZDfHDqYG0eYFsQ9f7BlnzGAYEgRWuNnTvYmsdD98fDTtGhFAzchr20smPME+0uKZ/SRzVbCnUCTA0e7cFAEmX8Fwk6HcL1UNDJLm+DnntyhvMXkDDRUkgQMBFMpq2gIGd7IYvmCFIejEvsMETEMORezKHbMYdjKeR+fDF3xBEDlOy+HUcMtuI+gDhi7y3x/nLc/mofIacM0+iDKxz8tb3iBpJCkAOd8Ex3GKLs7v39gsVgR/WHHtNzeL/+Blv/Rft1aBP+0AqFrNDHWvLR8VN3hED/OBHDVka+OHagGj3aMTB9op2jRxuY0T0D49LILg3wWZYbVWmBvRCxW2dFd+gvXYoAjbCFExRCX6iSTNy/Q7fnOvNeBfH+2B24piK4jh46D1BQ+Odplt4xO3Ao43xsJJte9JqaPGMvyvYVcs7knzj+HcNPYBtn3t58toD5n3dmiLxqgg4mw/5E1AstZVYTdUbC8KY6lk9wmwfRM9ER25OXW0QJ395dW9rbe2hWsQ3pH1TF+3oIAZH2BnwRfB7Kvd4hAu7BV9LfYCQSSJRkReyBUp3ATYPjRRTF6o3j+uGJ9dwDD6GDJxMGpgf/OELodwDGvXjx3OrlXj2URbsLX+hSzsN0Okh3mAODDuk2IfUV2WZSb3DIsV0kVMZGBw6qCKOSRYKa7Xzsznug6CaiZ6t3X3fbEI9bgXlQWmwpseXmAUFhYrKVjgel4G67NIpODxqcyQudrgSm5JlJlwWh7bsPYlThdgWsGnedQGh7JqL5PGbNJmXrGwOVw7Wa5Gu8ybpwNbsmJ88ZxPtVRiS1Xp+C1B1TCD7XXi1y8vWQ3uV2b5Fx7zv4GbG4pHgqujTcuawdG2BKcT8pgbmCcJpeV+k2mAfGDo0jKR2YWOrxlkiN7cIwKBShofoBGuKerrV34NhSsV31snH/XI7YQ74DUtVxoAMMKZzxIxg8GecdMEu2fAMpOzZ1+lIdl4jx8ofY+QjTxywamj7o00RUZ7bZs4zdR4KQvQhDpvJofiw8mDlsksYWuVh4oG3NEsTHtt2wlhbUr9h/3h/fYx2osWO7VGI1jEfbLuPjK17g3e73zMZmfhpLH/JmuNfgC1/P9/bfidurlSabrBCI6C3DzDvv/hv8hxp65Ovh/eYf8S7/4dasd7T7FX74rb62w9sZaVd7NG+1B97PWtZJxu02dDKHNh7ioyadqx7TtyT3giS70+w1ijUNPXYIIq36xiAvUnnyPgTqJ29YfklEc/Z814xbWxfuQ/DOkmBxyeI7qM3AnkcgdKUNzIgwptorCyf2VKNnjswr7frYsWsJ8RaTODq2x8X2SeCYwcjr+LaYPOS2Ntg9D1jLCf47PGRItvHvAaVasKG4yoEq4PvlPPTz5MB17HH/ko/Kxy62+FFVG60PDvG2wwO6JfMAPIa+BFKq2gfJe+Q+tTeamleBa9CYyUgEd+L7l4ZP8R4eguObjFQTuHy4fZXx1qHI23fnSErEEdZL0OosJeKuQabDbx8UJXzgwJ5bYDeJiLDuo4jdqw2moqcafdeOcOCkwKttYyE80LgrW/ndRsCVEpLut0aw3G3m4bxHZTtbDa+xXf1HY98VceF/dxeLSjZieEW3ZXUe8iAsfKXLJfR9Hn6/v1qCm2ucqyVgbmBs5n0jgI8/zsps23ZuRcGfH9iN8oHGLCOzre8h8/KhPSdfUKndqQc3mBz+YywakV3ehADW/l4Sk5pesuZgb++17ZnpMGW2F37xYqfYjmp2u8JRkh0QNcSlKGuuTVegjOSMnkYxwAhZ8vaQyTO8NyIu1iDqKFuLbIqKa7u30uqWd2uVrP2H9vxBf3BZCgwxrjjRp+yDsUzUz0WXyIJNHSNPHeyF2ynwxkck3nCKvPGAzO8I/CmFGJZvb8lurOfqg4JjPFn2jT3hN54k/cZD4m/8wvJvPKAAxsc1wHhAA75sUPb/BtlXQfYtkYeQWX/Y1TO574Hwfmm57z1B7nfxsq0nd4G9QSl0phS9Kxmi/SvZg2pxKlIvZW7PSlia8qE4lMnUNgql0mD9/sVV5mlx6W53nIqzG6g+cR/jTkf21OlDAetXsJ/xwWZ3hvPYTY1fpe5ZMu/ouPqARspUI02HRrLbHKrHIrpH6p31lgd1z7yztms+rHZfE3E6BoHO1wzUPrazUbcdQ8+5s1H09ixBd+y0/8cPhbaN/dNFRM42v+rA6KG6/78WHz3VGTjfDv2TBUS7Vl7fsfK4u+dKB7v+0TmfXb8b5UvV5tb7WjO5DZhkDJiIb3BOHXIieoh9X0R794BLuq9ZXyrmetB3aFvfoX1MHP9Jo66dZr/y4OvB2r84Bvtn0QbNDpFUsqnpQU3QmCbgm+tfVBPEfU0wrsRfQBMMpglYh1ekmuCdJW0lOGUHJmfuu49u7f2Yetjr2ZaebI9SfUBL7BtsVdmW/OIB17auJ6mM/ZhTb7aFj1YeR/N7qmNf+cX054EG9jr7zziNeVTQZK/4PFInHStEjsBJ/EDgNEZldJr7LkyhmRGnbzW/cFeN9eLM3HvTOnvgFZlmvUv9+E7M7dsy0fF+Qkep7tF3pvpWzvW77b5HET9Fi3nzHeb1CGnnj2be/KGXmqa9kBfFYzyOndEsr9STX3FaZyQ+QNQvpKhFz4eI99W8akziex/aT2cnZ7hNB83K7At3NFmytL+liRzR25JQNdLz8Xj9xZUo2vylhLeiB8Jdc9v6ns8cr/joZrf7L/hwD1ZaZsdGXfhGc6dBDF/ZiQnJusvxRsLR5VP7Lent7faN6UOvRXffplI6b9fRZ05R8qpJwi0N7b0EdLZd6QLf4WIhmMHtW1CvBr7SZj9riKd3eVVyoB/4eExfVbnICY+3jk2Bb/HREwPbz45ExcBMHNZ3PLrdtH+RRvDMzN2d4y0wZuHbf1XsGA0zfPYt9razDzhPe7sZfcB2RpIuG9usKY5taaxiYJD8oVfgZvI1mAf6ynv3VQ2+owYakffSlo00nvBe2vj4e2njAwoHmmnnA8HXyibm6rLTvh/fU/PkA2Xg1e8XYiJ122Aknd7XUY5p4Z2bHBw/vHSESfqBTZABy3d3roHXnk/fey1uwLWPvBYnl3+B1+KW6j/4YhzrHT44hf+oyYNy0dC1rD7bsvpjp3W3boq5IwOdj0jdkbF1R8bdw2dLxV/obOn2NJ2YNN9YW3TFyWS0flhScdeuYZ2Ls4iEqWy8hmM3sMNwv9ljqkjSQu4yVXQyFS/fnTifIpZm9wF616NYDB1k7LVZS/a4fPgQiPPMB/Kzp05UWTPpGRDUQcY8zcE86xDDiXr/cIdhb6kUP3iMg2y7tJuySnsfOMXx+N2XM+sUh7aNZgz8NLZbF62tF/dOc3zlBxBwKE84fdD/Sk4fOBv94NGDr3ijmkxawEQv4Elk/cULxylG7QNhCDX89CX19q21dU4Tc33RI+h0DIcPt6N+4MgfSudLcjJGvF85C3HM21tnLHp/9kk5RvdyWts32e5NnBL2yQHbpPrGebDCPlPrOM5lOHZvnuycwvjATc6zAZp1NqBvny/fORygvWFi44LK+9bhAK/64gX0TSAOi+TMsK/s7hq/H2NdjV199OMt0CRntIPBzjXdIr49cfqYrTsWHffPG8w1mmxDRndJj+l+xErdO/Ru7h56nzkOvWv3D72rjkPvxr3TiiKbATGjIm6NimgbFcuc6F/xji068sefLu/tqK5OZLn3aNXt/WKqe2Rr7n2VxVk4niezkm88UmGhSnZG23Iqe5tYrGn41nnr7HS77jzdvtXDvdPtqtdE7dqqHjvdTkuBn/un27U38v3T7bLjdLvseA/y4sVz0LUeeJadI+0yEfCHjrTP7CPt+pc9d67b5871x50715907lz7gnPn+t65c52dO9cfYQwo7ck2vp39SZZVuMNJ1ekzn+9/OTD0+awnlyE6w8ChXkpaGjNWteMbMo5nz175jN5MnZivn72yvvg+ef7s4BOy6ejlUjTGB66BaU6ME59vuVwea5MxPNvTxz40jNCyz77RjY9BRACmQVMPeHWmY8G/wNVMzZAPykITfvuePdvuPuO8gvvt1ljjyhHK+QqTEsEM8HCuSXJfRaY9ty6OCQjVG7DM9C73yaFV3bYG+tSLF/TzWBxLb+hX19Uhe+7wGto+EVwuLvlQM8pI74qj5kA13my/nnC3t4Y86rvJFi4ccpKzv97eAuXvSN5s7zZdHQfjm+OrGcwTZR6SpJOCV0m+JWl5Do2BGIxED+kK3A5IfaZWVzgu67uEPy5HAOpTCELPLZU8gsNzNQG+tzJcLZPilMsqp8X5Wj9V4Gumj8vAzZyR73GKA4yeqzagfjGbyHfa9ZR00Rl32lAHNxIu2xW97UfA+BqCuNPfgfNlJ5f1d2pcKjUcDHrBQb8+Hs0vL5YczwXYM9JIylb8l+36iONaVv3py4vVjXSxGki5Fscrk+Z5JtuqnyeajfNJlltmilpGz/M1nle4YUmD8dZqfAoBDJfCkEdAtHwmoyDQW5jL5gSF61aUkq7WsjwHj2oeUVstGk1fN+KrTeebG9+6rsfOlkEEdOONEOdJFTgkyyx3oZxF+7p+YUQ5PuWLNiJq+aIe1Ivd/hrIuemlg7S91Cg2SyuRqjbSpVBtURrPPdWbiS+oTdpxWmeC1WmqiZF+E9dLF54KdH1T7NcCZnpmxEwEoe9WlmeCWsuUYkshxbXDub4fx8ZNuDg83xB4gUuZfTZOhGGrcQVO4HJarZlYCYpQIXxrZNJpLlPihjy/ROC6saHyBECupnCZYVdQKtl0jQKF9xqZrMAVeAXqE9VMDtoacArWWeH5zLCCgJAI5Af35ek1BOS7VBBclFtD+5cIuunnuLTOkXsJ6BzUVxtNSyAKVYUjdXEINDnMpVIXugkCE+UYUDmCWNYuy8468vg8gvNxQwJcWhK4c+wvApjmEJCU1M856y/w3IU+4FQuW2snEPyPPYdAkTCGVo4Dmtagv3BvfUYBJIFO+MzSSEG9HIJENmrQBz9HgPqwzyClU6FWBpplEQSQAxqXoB+lFNRTh3sJPYYZTqi1sG8wDuARApGuEVjVHk+K0KQmIBAgBeVTznnfMrtqUMDAkr4J8/V2gkdQvSInxAUly+fywCvot0+prGq1gb+nciBng2DtMu2hgJyZS0krrMm97R7+rkqhMgVK1BB0UElVU0KqVh/4Cb3OwuleKyNIeYTvg88hrRuv5fKddU8VoM+kfQXkg7bv32k/vdO+32q/TtpH4FFsnwCjs/bzKSFN26/stu93tl+x2s+y9jNPa79D2x+y9ofb9rmntZ9n7Q+f1v6AyGM61EO6VggPhpmipFWAz/DHcTo3UBCE9lJKcQX6fJZP5etrgRvBZ4f2DUFT64NgTxPU1DDTkdZcsVaLhHrksxKET+xbS1BGpG+pXdkoOPuWsmUDQR8LrA/ck/qQzpA+lFkfyo4+lJ/WhwBt/+aJ7aO9AB6mUkKB8nC0w8NUy8nDkcXDs1p9FBK4BJ/WpA1+cqHOBkGSSR/Up/Ehg2C/rcwZ0AF0L4B0gM9JsBfUsR4sL7DyglWeoeV1Vl63y4ekvMHKG3Z5kI6zkhJaZJx8fWec2YxjnHCNjfOcjJM/p+Pkz9k4I1OBZ/xWlwjkjGPldsfKO8fKWWPNUpm7YPy+YPxGkOE6/AmUrgNG1wFrrw5tjaYICkx0kNkgntmgFPIQ7GHKT+ousbpLrO4y1HsOfxVad4DVHWB1gx3nkW8Vqlt+plt+pluDOikH+pBy+GTlEi1n92ft+wekPMfuz9n3j2h5i5W3rPIJLWc6nbN0emDSclZ/zq5/RWiQZ3Ywb9lBStcUG3uKjR3HfQl/VTr2CBt7hI4dx81L8MeTOjOszgyrMwVymYW/jJ/IVJPJVNOSqTyVQYmVS3Y5lUGZlct2eZDU1aF1RVhdpJ/YxzTtY4X1scL4A36MB97zCUKPPKNH3qKHyqMs0v4z25xhtjkL7ZE2W6TNOmuzztpsQZuyiPaEtDti7Y5Yu1A3DzaFX9F2GT/zFj/VLCkXGD8Fi58qtdEC46dg8VOl8iWw/gt2/0G2eZP0H3hcZbwm/c+DXAvQ/xzlrcj6L7L+S9B3Ff46VEdZ/3nWfx7qTiHtBrRuxtsc4y0CcueRv5QfbVZ3m9WNutiFvxatu87qrjPaID8mUD9Px8RoI9i0OSflBUabgk2bDi1ntCnYtKG6VGC0Kdi0obpUZPUX7fqpLhVZ/UW7fqpLRVZ/0a6f0rfI6Fu06EvH3mdj77Ox47g1lA06dqYzvKUzOG7UmwDVQ2aL8swW5cAOFfAvQ3RgyHRgaOlAiZYbrNywy6kumazctMvHpK4OrSvC6iL9xD4qpI/IB+wjfNI+rqCPEC+kIoQeJUaPkk0PsHmpCum/wGgiMJoUoD1sU6Ayp7I2VdbmCNo04W9A282ydrO03RToYgrbpraryPhZtPh5Q+WlzPhZtvh5Q3WpzPhZtvh5Q3WpzPpftvp/g7I9oTxlOl9kOl8C2peh/0Wq8xPW/wnrvwF9X8GfTvvP/EyK+ZkU6GIaxyCRuguMNgVGG9TFIvwVKG3GrO4xqxt1cQp/I1o385kp5jNRF1OgNylqx0qMNiWbNtTPVBhtKjZtqC5VGG0qNm2oLlUYbSo2baguVVj9Fbt+qktVVn/Vrp/qUpXVX7Xr15VqivMLqbBSSnEDgTeUHAExD2PsDfFZ6RLmOmrVnxGBFrFa/RxpEavVpFDPT64P8fpZbsJj3BGGeZ9wEyDfQ+R7ZCOkzZWQDmyAZnlxmLsMRdUWAUunz7fI8wgyniI+PAY+G/gTVtLAg7MGl8M4Gn9XQxCzpCNYD8QZkxDGHtk22nJwbCFpA3XXVSlY4KGuGu17DeuuXehqGueraXMDMUoMAcohHhVJPErHUybjCU74jU9OzzSIc4cFMoYNjmGIsbdfwTp6GKvnMQ4Hu6D1lHQrc470hM+8FKpMa+JFKBAPeES1kIH5nM4ZKs6zcb53JnBQRx7jyxWO4YyOIcHGkGBjyHcHlUWRgzHUGzwvZMrY3op+ZslY89AuxGJNEr8gf0PYH/DvCtgrBT65FqFdCmIhaAfmraCrHPR1zVWw/+k2uZ/0H3hA+g+ftP/93M2qHIe5k1Ak8/J8WanBMzzQvNcm8yEZ6Jar1StIN5jfT0JIzxrwM408JfPtBNL5jADBUzpnGJ0zFp0nQtszbIOeKAbSNYdzAXimDLH1ivCjHgHarPhMCGmz4lOgYyLUDv2qUFrWFB7lgZM+RsvzRT9/KY9BHlJcBemO9VM+ZElsmKc8bDIeUlpm6oyWhGYZpBmf/wjNOjfnmsEngOcppFka6JTOE5pVPkaz+gWjGdiyLOqGiitoYLM5RQH9UPjGHi1bhJZZRsusRUulK1ZGGD8pikXLyhfTkituadl6BC1zHjUuDnCdJq0+gZac6aRlltDyY/LXO4sZooLyV3sKLZ8qf4nSLDKqga4MLp9AM1v+cG2Bp/MVQQF7o2ShPSjL7sllltLynNHy3JJLT9g3zcnY3/VTaAm+XkE+X6JsOOSyQ2k5ZLQcWrZIrsQrkQj0NyNwGZuWXIPSEuaiMpmLUlryFi3TuBY3JjYzB31GWmY/ZjMT1dLiJr/CdTKFA7owWoIuZFdkjkJoWWC0LFjyB3NBIY30FLilwmtIs86Gzt8mZP5GaRawaMb7PcFhH/qVSqF/KuCcAZ6BcWhZMo8gdtHP7KKf0QznPoRmcTJPyDSITWxRmzhUeIgh0owHyH8yTurrztg4z6xxDnRfxNeOEPoDDdM4NngG5KCyIvQj48yycWatcYJe41qYUBC4ONpe6DPxhQU6zhEb58gaZ24e7nq4HKE/0hDHtkI549pZQj8yziEb59CSjTpdHxpklBTKPtp5Mv4skY0M81MZy0/1NmljyqUo/ZGG8NfOkLVGIht+IhtpJhtpSzbAVqkwB1ezKa4OfUaaFbA8S2WjxWjWsmgWS6jD2LJA6P8EmgmMZm343oT5CIxDUTJgJzMqrg9zbYGvKRmkJZ/F+9uElrxEaQmfzGZNVanUxFgj9yRadigtlaGShbEgLbNEz0aElilGy5RFS2nTXM5baLNaT6El2iukJchkAfqMtGz36DxWJPNYSsu6RcvgJD82l2izek+hZYXRsiHwIBtE/kZY3qA0KzCaFSz5a+gLjZehX7nGU2iWYPKHMhcm884cXeuR6DyyjLyrIy0zaP/5CpVLZv8zlv2Xg+VVPBuF/opPoWWO0RJkH+SlgLRsYHmK0rLAaFmwaLkue2AyB75poDyFli1Gyzrajgzaeb6C5XVKyyyjZdaiZd7naUflINGXx9MS12oILQW0VwWkWYrQrEBpxux8xrLz/WpbKUlx1Jcn0YzpMq4ZCimuAePoQd+hnbiSQl1b4xuiLNKy3qNrOiJZ06G0bFq0XEWL8qwNMftg+BRairZdRNlA+w98+4hdrK+mwyCVC6QfjAtjcfQ3bUI7mayL0TGmduQiaOlYBcfS/JiORRLFoY7vVFAucBzQ/x6ZDxVWhHZkLBU2lopTLvjH61guO5LWCfSxIBdIJ5SFFfpoLpQlNCJywfw/13LKBdjSAZ2jFlTCM5XwLNV6Es/m5ZIRx7V8tCXUZ6cf4bM7zGc/lmfxYCw/Ifa38RSfPaE+m/qyJrEZH/NlnaoYLgyzVDaQhlh/hsriR+IcIhvAA7RLTl8GeiWStXVKs4ZFs0BVnEzRN6BsPJ5mLUazJq5HkPX0VI34ssKa+DKwV4LTlzWpzFSYzFQsmYmNRHXDU1vyBFpKLP4ZEtkgtNQ+4svEaEMNR8LUljyBlheMlo/Us4GkCcPQiNqMx9NSZLR8rJ4N/H3POc7/wBc9gWYszkZfltKJLys1iC+bPMmX9RblaI9HX3b5FFpmmVw+1pfFC+J8qEE8O6g9hZZtRstH+rLcjR7LxfrQN4iJnkDLEaPlI31ZR6utwyuYSwudJ8kfm7OgLytTX7agdtF4kl2cCJuhmUdfpj+FlpdPs4u5bDSmKv0giUufQMv60+xiP81N9TJP49InyF/waXZxpBebG+Izv5QvaQppsKlpgehZherZ6kl6dnlzGepneCozT4h/xk+LGTfV6GBO/K/+lDjn8mkxYy7g6RVHXPCJcxa+/rSYsVvtxMtK+qlzFiIbLGYs0fcVBlsfN9j6uA5j88PfplZLhIR0hU/j+NIYK+H8HvwK+sB0j/jA8pN8YL4YqJaCJJ5YPyVuGtG46bE+sOdpxRPLLJWnJ8Sa46fFmvGEJ7Ksdag8PT7WvHxarJmfD7rRIcYN+SfFmnUWa1bI+yV8T1Ji72BK7B1MEfUVfSN9B2MyOTCZHEygTwEyN0c5gDl5ms3NmRy0aHmdldet8ksqH0MiHxDrPEU+FqtJO4tjTT1l7sqb9trJjnx8MN5sLnWxgzFS90vNt9CuOuXjA3YVWNyLaIMvO696LM2iPt88S+b76lNotmI0qylnOT3IzRtkP6KQjj9Flgsoy4+XSeTTE/Txgu4pfGRfkG4F8eYyFSB7MDl897Sg7/jY/p8U2/+Tgn6kJfLO/eE9IIoluzt+5UNrZNGExuvahPIZ5eMC6Un3dwoZ4ust3hcY7wt0DCM2hpHTp/I4Br81BpVbkjGk2bvjNHt3nErQuUGavkuvsveLVev9Iuog2BccwxfHGf18ZCHF6JwBbUZhWlFKPbI/NsWnka8pi2fom7449ghyxprJk4HvSNG++Jl98TP7soTxhtEeUjsyYHZkwOwIh/MtYiOzebLX6WM2ch3vXWwwtgXbnRaxfVOl7eO+UhrTFB4R09TJs/jOrzZf84qQ6S+zHvoekOy35Wq1QhD6u8J9lpxWZ/tkBahX0DmF53EfMIzPLyi8v9ZObHqtHAc046R8OQg9IftzuSFH9meS/aXse32J+0eBt+nL1ALqTPnZHlU/7icVylzNwPsqdcXPo36R/a0KlKmZNO7r5UH3RYinetBH3ItK9D8H9xB9KvjZXtQBV8P9ulnSDpdCvoGfqGVwT6sP97Sy/aypWns0BfkusH3BKSmV4cle2FbuEuRiCjOVEPzC37W938Leb273d0ZBGa81B3nSFhkf7sPOcMXaGY5Z5Ys93KvWJXvVaib2nfNx0qqH741r59s9l7hHJkP3FVaUYpzKK5epDYLCZC1wdJ8gv7vX07l/Dq6R/XOgb3PUN6RRHe09T94dR/DdscLTvZ+Znb2N3M7eT7sP+C6djYUrKTiWJ+y5s20GkTdzTeXtCWMIsb3u2Pfg0/t+6eh768l9NxuOvqee3He/o++bp/e97Oi78OS+E30v0L7Pyfv+lL2fm6P6opB9jVl+TfTd3svN073cxJdxdC83v7OXm4ffaCNS0TLpH9GDOONzfcULWIfM8XXQidzmMhVl5wcmEd94Eu/6h76gp+8vzoywLz4Uq5t4xYD+ZPBcgMLOL6xGetqjRYvZWVXhagvPcH55kx1K09Q4BL68jmcNqC2sTeToMlxtTiJiXvKX1pHZ4kaP9hOT6LmP1VmjdZYuFx1R8BVTgcVNJxWJrzV/pVuLxqoxsG88nnNAOoBtRQplcJwcOXuhlPg8HjXhkodePMRychjvBeKSlAgfOvIC8HhIx6t4eTsxgCYvXcrtrUtJsuNRbrdre+Al462539pP9/AADEHUcvHHGp7+4qxUx3ilBv/c3dl3S867yRGoj96uYhk5UHPKHUu6Jr/JuDgEgJzL7hOXkGTfvYLzEJ3yRjjB41mKa+eQDucSyNlMaFbWXD2v5L5TXS4+ydPT7UiE29ura7iBjMKNN989cPKoMZ+w02rkvNaLF3sFpwQC/iDz1pEcioC1q8bxeG7KK4uox/CQPlrILvfdSO8N4R48M8sl6VFS6yyr47ntVzoGcugUR2odYuPwmJqzAEj0+i2XFHAokmpMLDKzunl6lomdr2UfNtE+cVm5PYXkWpVHEu0L7aszgT29uD8qDknYVzVxNFq/FVwkP/UdyxJUe8KJrIfuxCNab/CfB68uVU3Sl2/oxwmtCpM1zkej58kk0KR2zM/7fXnmfvHCPlouoNSQA7BwGU8xZrSeLskzctJvp4TcduqUUTzjRmnhCkRecG6Pi3v9OnoL/4RexN2vXoVvsVyAcgHLBVp+Z+V5ORQPj3sDcZaC2jnT5Xe/DPi9evLQv1e8bVOkKkslhk/67XxlGfieeaWcZjBRGRYoSeEqc/369evwKXfFezzXSeV14o3i0U4Uj+5VktgvuMF7/6J1lpHm9SDnOVOsN0xjCLk4axyyReDeGw6kDhFVWB4tW3W4rUDRRJkwDHoOeSc1lCPVlnDcJZzywpe1KVf7fUM24Qc7C3pHTvaqBmUnyv/D1XBWNZyzGs6qBk/KkhtpPVDhuSovn14d/iixKun5TnxwD+eMHAImSACH7ruTD5OKNS0h6BHQHHrzz9dNbyV5yPGpdCabywuFYqlcqZ7V6o1m6/yifdkRuz3QQWWg3gxHY02fTGeGOV8sV+uNPxAMhSPRWDzh8R1618m9DgYj0W2qPQ5El3tVsVLtcSDB66uKUwM493WS2yoBFtjy5LT0WJuQLIvm4Lg/0qH641jkky2z6SNK0iphoneYxJO93JXyMnD94oVLeJkMeLdlQasMLKxwB614txV4+f2BCTRbaMahmQJ8F0AzBU8ybHVbSa6vOOcIBfe1t3av0BOA4t794iAUS/eLQ+7rUx50Oqm8ehW8rYHqezMeGAwpQ0NUIyap9/p10Hkh9KIH5dHbaOiFRMotA8AzBU8lA9FQPOxNk9FmWMbCsjjZsmTqtIWPcC/UQhE7kqEfteTzAEFj2tp1Wycu5C4HbnbcHVl5Ix1y67honwYHx6zPTAr7gF05kLWFOtO1sayZzx3pAiw/igfZiUopx+wM8fFYHuuzNVMkN55wRzaHgo5bGk2umflaQ+hkvAiVKCXTx7avJS76i+lA84lBiAY6i8eG3VvBBilnh8eVpGOMBERUHckoarNj0Gv2JDiFu12nTfKUWfWeKqzUWRWNnUwV0/MIXjzjTPC2taSLI0zBeKSGEFDbMSOUxNcETUUdvANfxczY89p9xswnBKzbTTB5ZUTMApXArAfwsBuY4MJnLQ1BbQE1sVXTogMPymbMuyLVLq/gSblRk3hLAzOEBLx7v4st2jhvO4w7t4vESWjS9q3RJwICFIMI8/awPzAmSVVkw/zwmJgCoDDv9yiLERH21JFOgHuTYSlB/XhkXXRVvBn4cuedImHv+4Y3Fn1eIZTcidOiv0oRy7NJTk+NpUrCPcr5tz3RkA/FmaJrwcMT8sMgKecOTzZEAZ77T7szWRyekmvdkTiUg112J/1lkFtRw5OvhVfJSCD44sUU/dL+cyHHjZjGQbh/32qFE5JomDVAf4Z2fgWCcfa7N+vhnayftmEikvxIDcPpDJV8ydJ7LrnHmpxsskACbHzyAzbgNHPP2Hs5b4roDDz3FpStTO4/wY5lvCSpjFUCJEn6Ua6ovHKEyfBEhrZEHrHb9RpWVQ11I5NIYa/DDecNSGBL8z8yMP7xA+MhxkT1RrE+0bxUkU90L5X+k7XXEBcy6fOH9ARvIFqiHegIytOVLY0R+wi5SRWGAM4wFbI06/Bjg2mYxKLAWDA/WOZDIwJTvDci0CqY5nq1/fKwh7eVdjd1heWorZDz9euA7dIx8ObBpfNbFAQlyb96FcBQ+zqpQvTqcMwKCNXOb3DrYI9cmpdmmEDwHhQKyRuGr3fekS5KJwKjrWtnhrvtufs+zfE5oClN/WMAbZ05/C2IMaD3+oByx6Y0/xFKZwilpWTYkwHqfUiCoKfCNu+idK9vX+dF6cDAKg/oXQcu2k3ozy+9le4O0I4ZBDcRfltV3bm/TtNR7XIGg+FtY2C8LRtvY0tZfFKAT8or6/qpsmUXjzESiTeEK+Uac0W6doIpkJXd38gzu4E7G7zKRVkIDLadlB/Y+AB3cErLSLBEZHmwDqasITdExKhHry6aanckU0godTwZyRiuiAz02Erv42gp7D7dE2fNy3szbiJNuhtDKv+dF/SuNx+hAtsODq44/dwGL2znEjh4HQPdtetwIK8OvbVtwESMDbuRmrLePdebshq0cy9Br2pu79a74Qip1zoRyOoArX5D40vix7Kkh6fABHAdptzIczBn2Ab7dqg5dSneUJCt7ZCIgjsmxoVMMSxL8pZYMpICyHEZ+mLZNoVcYRGLQq4wYweKCHEYNU5Qals+CEuIFlF1pc8TDaRPd3G1hJjvaJhVRX6FgvYCD1mcATGjiWJ2JjKIQQfDBw+adT9gnXAB4IkrOTwL/zi2jAOKTQumLqzu1K4OrmC/XBuvk7BABVc2KXizx7Y4QUeQiO6d3JFC8v4dVt3760SCY/nv3i2YNogsCSLa2YO5jFhS9dncACuSPPra17jM+dnXGmdF4WtfO/J2sWa7lOeaqTwWS2C2zkTDSB6dzeQFRPwvETPupT929GyiagTALKVroJhmktXM2unOTRO+JK+Oj48lvTdH1TyezmVwwfJIxqU+bjRyHWnigt16BHO0PlL4C59RtcncvMIQL9kbyL1hV19dw9PPtvNdsevS3G8/UsWxMlOlIwfiqOxVUbvl44EqSbKWVBGu+ZQN4kq9PiZrlRWID5MqSWt1ZMijo5Ojozv3KU0tTxdYk0dHp5RQLvfdM/b8tpkuaaZ7rGs9iGKHJEzD3qpu9zPUYiuLVrIvjgzZa85olnf2cyKuUWO83bmxpkXbMVuNkgnCSO6byaujz7/xa+9//S9+/g+/++mPfvD+t//63d9+78h79OkPfvTZj/743a/+yru//ca7H/7O+9/8eyj8+c9+493f/qt33/8v77732+/+0+9Bybsffef9r/7bd9/7zs//5m/e/fF33//BT/HZ7//+ux/93rvvfOuzP/ujdz/+lc//8F+//6NvHF0jij0EKS7X18jwnl+NZXOgS2zJGXNsEr6SbGGr5OvVMWGbLLm91nivgcRAyB4ENoyOkZc4CMsTkQeaqjmSd0Tu6N1P/s/3P/vBZ//t/zo48jie9hwd+A4iR6emLuk7DzjqfHP07u+/RUd58N9/As+TaySj3dH//MY3j9wnR599+y/f//6f0Hv+77/9zmc//sm77/3pZz/4zqe/9R+AcpQqn/34m++/+6OjU/RUcwMXPz/aIDwBFDzarfvo7pktqyAZA1FT5CRl6JbBMuaMhKgGWPzsgOoYSZ32lmiul2mfF6RUNgys6uQIWfeTP6EtQf/ff/8vP/3Z9z794d+/+7ffhZ+f/+7vUZ7jEH7nN468lGsnO8wz5ImIYdAJZeGV/9pinhdkfqbKC1myrgWc17Dz20vB7SWxZ87F0RlNmHbO+H/y/DkTbgTqYVLPbmVpwTHpoCUuXlYZZ55Y6RddYHl1oVFlyZVB+Q6s7Lw2balrzNA4wXUkHiHi1mAm95OteoldpQkR4bcLa+ZHetd1VWhUK8d0bonJ/kiaPBIW4LoSBQ44woVelmvRd2OAObsjeF6SvtRwWEnCJc/Ryx6wSZfWx+QeuIHYARcaEROzRetzk8zTsEM0Q/C2Q7Svbm/E7/e7n909cyo/PJ5CmhggHk4Goj1i2mcZIacGUividpgsZr0xvGQZNLt0yccRNdFsfd1jcbvE6nJDACDj8mvSgN7b99LFa9EEMhIcqNe93ZV693YQKLkz07Xyjukyz2ongeEY+rab0fNgrmHaPRcYH3mrE2Bjkm/vvDiTB0dyxKTqWJkoYL8MmF9RynuP6hkuXc4cmysTfsyg6yBcx+vxCH7RvJvHE3kMP8aipvYhGsG0h/CTBlaNVrlxdP3sAI3tRDeS/mcHVgytQgytvoqdqhg80zsWyZ01M0o+7DZby4AavPDnCfndezR9ZlFl4VhQ86Oyy25wQ/6VP+wPhbsRP6iNfUsg6orTW/ZKo7TUe/T597/x2Z9+891v/P67P/t1sAqff/u7737j1z/927846AhnR27aaQOir6Sz2QCrFKY1zkqDVq1g9Wbi7iX2xDOkkScZ8tOah5gY/EM00NzEfrq2QyeshCC0N5pLsuGCp3FcwOcr+IqLzVhfMrnD6ttb7P6raCQSgrD16N3f/fv3P/ijT//Tj9793W+hzfvpT4+sTmke0u9Tq77kA33Cutyn5Hb8+uzgbtu5RzE2vM/XD3Ez6A8gN8HT7vWVxXuYp/KeHrAcpH0v6KzJNBokj0wEb28xWGAx8bMDEjlge6e7kcapHWlgHaeMlHRKYdmGZwf7gQ77LamGCPMwKano2+8YOG5/YZMwCH1pWGDBqYE6kmYQKrtPx4ay69Xf//CP3n3/zyG0AL9F3dX/+MafQnPq3n2f/yX45G/+/Kc/PDqFGR7rl/8U7NBefd//y/e/9mfguDE2M+ajXRd99OkPfw08M1QGbR09O8DgnArqhompZWjQxM2S1My5GLc3V05zcc2E173FRH6J/1398strD/l2SzCSj47AXo5Z9cTYujbHW9OyFX56h5VXk019XNANFBgXMuvNkRzs+aO9QD8U6nVjMTnR60XjoWgwFA/0olGwDl0xIPp7UjwaDMf7UiwQSsiBoL/rDyT8ohQNxY9OWPCAmvKtv/r83//J++98+9O/+euf//S7777z159/67uWSdgqLvHIOs6sMSSDuTfMZhGF/ciYDFWcNcy8RxkpGIkEEkdeGrxeHVE5PbreH91uZUyat49Dq94dQl3t2uRroCT0nArK+//jD97/1q9aHR6pmkwzNGNgliaMA/U7Ziwcg62ZqWOXhVd99C+1o23nyMMsdgNih71H73/6rXffdSiljfoNFgpxL64e7WAcpura8hIwA+4mN1dY2TWZ8Sf3mO+c2YPaYDmdm7v3vQ9WdYymCrxQMhxIhEP+sPsteYBN2Z0EpXcTg6V6VY91P83pjN3Zt67ut1t1Iy8PxxA0B/x+L/x94trW4LP78ZCS/8EPQOXe/Zs/gInEZ3/3d599F2Nwx6tIuwm35+h/Pbq72+OL7Q/IqKzFUAj8oRayjE9CAPj9/t/9Dvg6kOVP/+pPiSVFI6RqWBUn3YCKama+WS65jui6qqxJwKBXkro4IFO+5CHGINjm4etX3de0cs/RK1/39SuV3aIPX/+P7//vBz//6Tc++/Z/feVTX7/ywfOvsbVtt0kQCcG0IW8tx1ZctoaDTsRt5UY7enRCCkHI3//aX7//qx9sB2MZ6s1upHN9z1bSyt7jxOVPYf72+Tf+42f/8G2YhlCrx37eY5LL+dj7P/gJPAnP0Fng+2/+IcyAsASpDjMopoDf/zVQQJhehGEKFj54/9vf/vnP/hulDNhWlW30eaBvP//Zt5ztQA3vvvfjd//ldz/78W99/pv/4bMf//jd9/7o5z/7Yyz/le+++8F/fvetP2HDIeX/8xv/CmdVP/7Jz//uHz79zT//9Nf/6tP//Ot06vvpf/zXbOJq3QkExPjn+3/+2Tf/zbs//gvwIO++9+8+/8Y3t1XZzu5B50Z95q6Le04854f9C50yQ8XbzNb3HBrGYh9ghWxhtT7YBMyDP/+dn73/4R+yVuztRNulgjsIHCYw19jOMMn7CGZuyRWMXHCKB7EO/rT8PMxOZ/oEnpNmooJWLEkyfk8gMIDG03JfhP6AEbLv0id4x9v7t5yy1giWjdiciZqB2zPsdu+2swFDxAVdmM2wR7azMWa8j1oZI83zNbJtjzubZ8dZfyrQLWliADNEm3ihhJd6uWykm0sMOqmI1sv10yWlVuCWSlpcp1bTdmPhk1P1cWcRkhftQTtfS61MNWOKw9Jly1RENRBqdCV+vl7057WgL98tNXxLjmulW3xCy55X1FRIHLdq54GL0ICXpbW/ta6tzEYxVhWqlYHWqvcSnWhXmCXUQXwk5HkgTsfk5t2zgFZIbQq5YrM3Hcwmnk7jvFBdlUM1/7nR6Xk852bIECUtnk1M1PJmmT4LpSOJQaB13ljMFoVYYXLuia1wAh6JN4eTQp/ji/OAssyXlWyrLRr8qrPklGpZ7/vD7bNZt30Zv+RWnmFzVFALg+y036yL6XMuoyxHozM+MOkOPOmA2bkZrI3GmSkrqWErPMzXAzcrU6w1pXK6258HF43WZumX/Up81s6FxQif9W1mQruptnh+1vIL/UE2tMwEA63epagW2pP2sBQd9TOx8dwnFqfTwmgwytcNoZ1ubDZRpdvJaPzloNwL5yK5TDdTk8vtebW57EbXzUjpJpjzhDLpWKlUarYa4ZDvMmTG2j0hXh4tY/V2dVoPl7v9QaOcDfUvxVkjFJu3F7O2MBqfb4QSJ8dr1V6v3Zu1ZkIjumr7x3l1WVQ8tVSuPZn2J/1V4iworJuVfMe/yUeUWr8YaHT9qriZbTJiWS1ML7pilx92w6NU+sLjExJtNSLHtHyxualMBzed8/WmJnq04ISrx5obpTn3hf11XTqXqqpvXN8Mlqlgb9XwCeuuJxI8K5X6fk+pejON+oMJQS3ne0E5LF90uq1ZJpoecj1OLxrhWVGTBouOpsY6vXCvczPl11K4nF40przYrU64vplLTPuBVKabjwZ9GY/Uaociq5BRSLdTjdBweB4IFvIRcxWrZ9vybL5a1eK+NW9mBs1ZJptWPRVfb5FqFALBdK51E+jU4npwWeAanDrodDytUL+ymvSby/7yYjU6r/ea+sV5Nzjxm2ZZXw2Mzhq4UW2lEp6LgE/wpfiMcKm0FqPpuuTP+aehKLcxc6Oinls0FplVoXI5nVZTMFTjUlqlc8OFHNEbLTWt+0rV1nm+1AmqRvkiJEzOKpwSbcU8OaN/EeMK/oTSH3Z8/LBnmkMjUfdfLCZhX1f2ZDsDpTCWo4llWJucXVb8l4omxS4DZjUz3VRSnbZRWgeFdnx8cSNGIo1192IlLOKi3BXm7U17dTaPyPlobWLw0w2XyaurcIu7DFZHgp7JdZRNIp06D8vxZrNfLStNVVe7gmcM07FsdTAtBoIxpZ1dR1rxgX8kblJyMTKZz2OhdjqUS/fPtOVqMV9IqUwvJHfO2s3RPJbJrcH0hOsXkbiZL5R7XKLTnfArKRadri+7IX6V6E/k/Hw4bizzqfiwPpynLoR2p14LCZeFCecZLPS2mdmsCzCU6Si2iuXSjUSbhxC/0rqUleDKX4CYJdyOZz2zeME/FM+Fy1J+nS/koiu/EGvfZHyN2CZ1NpDq503o8cVlvJ3uhFXF367Oe0onPlX7mVokdnZRVyJqLheIiu2bRnkcGi+yqiA1/dWsVpBL0rTJ+Qp+NRSS8mWxiVuxc6N8MLG4jF3ctMethZ7JNoAK6dCmkO1c6pVa6qao+c5vCuuEtq4EW76yWon4C5WbhBoveooew5y3jH7p8mJdqofm8ZSwmod7SiFXOg+oenuUFqRlPT70ZROJVnNYqKuXkenZKB/S0o1JbzKa8+VzWdrkm3khmAuaXMVjblqbenY68fuq60KsdN4Q5XFWm1yY60ywqna0cpPLSoF0oeXpBpWQKF9Myh59eTEPCOrIEDtpRV55mrEbcI/nUnHVyKfW9fi0ojWmTWPq0ZrFTKaRmfk7qpAtTZqX81B4Xj0/zytnkfNoe7buLkrrdVT3yGpkUuX6uY4UmWcy5cJGyvYm/UF+luCzwaFQG/a67WKq2GsH1EK5VEsv84mqZJ7X591mK1oTxMl0PA2suw0tNucVU86ugrMbz7Rwrmi63hwH5FlcGm66w7NFUT4rzSY3y1ZJVaO+6cp3sRonpAt1UKlU9Y0Z6K8W5zm9EMjFJtP8VDrLNBVxNm7HjZjarfpb+dBFccgFi6taTtGnMTF9aUxuOLHJ5yap0bRgrM6DZyMt1qnM44N+s1YTCvy43kkXtdFs6Sms8ucTMTsfziPNja4Hc8qwKOmbi2KCyzZWo7jhyd4UuUGvL7cj65vZWCnM28pyJZXmwYwyyRir6TyRUvtSQgyaZ6OzUFDb1PI3rbQ56hmj6aUgzyupwUViFY0XTI9eH+ohJR+WN2a/3U7xg0k8ty6UU0ZAyOpgLOWpUOVuyoJcyEeni1z5pjkocrM4RDZmNny+0QuVQn4Vkps1blWX+Kx/Pa11ImfrTXZ6WUqfCW2pPJQum4V0v2ckispNpq9X+kJpkzG5ItfIVJuDs2i/3Oc3F1195emZwV50ZuSbmTo3mQ6L41BO6miTmtlKzAUxqBdqvYFU0UOtuVYX5HGZD1fCPm6lFcOl1XxaaS8ufZF22OB70cBoVb8cVsR+2bxZp/3KJJ0ZFcV5yIzLkWhVPBuvI5fBuK4MKunldK0OUpw641LQX9WfD5zfjIu5mHERSyvSWZVv5teX7YxnqubL/WyMS3EXXD1jFlu9eSgezeUSl8uRv9Ka+M/LAi6Lt1bZM0/8Jq+GZlImItWnCf3yQix02ou10YvH+23OKMipUvgiLJjpsaLqNy1f5FyId4p1TyAVKhQGseBs2u7WLs7b6XI2VaxdJjZauTHv9dX5fHpTn4ZC65tgTE+UY9NI27g0J+eF2sacK/lhc3nZ9ZV98+7mcmoIRqKvTBJmd3w20KqRkj9lxpTLkJyue0rDvnrZryxajXHropzIzc3CorrqTc87vYTWraRyhUK8Pi5KnZG+8PPVTTa/msqmOu0WBrWJNl5Gl2pvshpq+fN1uSjFA7XioKT4ziHYAzW7rJ8b63r/slboXMb8vN5pZ7MD2YhEuptqqXU2WEiBrLaa17TOTb3ZuRADjZvpoCaGjUxmzCviqOxZnemJ9cXZqlo2AjFxkxmNDE9jba595cXiJlMXOolA9yZxM5zVl/PNKhpTijcX4vSy3dZF3T9ZSEJezEz4RqE88UWXq+pY7EwuBqVqXVroU0MNN9S8IJxt2qVGypAbrUap5qnV+2fDGvxQUrw5yenlxDC7ULTpaDPdNMJ5uS6clcLFcCUPhifQyFcDXMZTzvMX53FfLVc02zDalp6Tg/VUXrtplX09NcitopsLpTofJDatUCKbXiuRseCZy5l5PTeICoXYsKYMN0YLzGImOuzVu5NZsLGs1eNmSFAT4Unft+hUw8Gc2m4LnvNFP3bhj7YrplELNiCwjjWDfGzMnec7kXQ2lVKEWmdTqY8rQd84c7FKnINJbnp81dQQDHPwphw169NSLANifFmAYa/Ts7Vy2VATQnpazEzn8UbXbMra+iJYC2RinGg2Wv3BzD8TF/NoIjUrdxLdqMCt1MvK8KwulMxytpiL+HODID8MBLlUMJj1F/RZr5AK+y6y6ro5TlRvKpNEQ7vR1ctNtXFumM2bi0t5E1lX6o1Oa5DIF6rdwXnN9MT983Za0JeaoYcbzZKyGgRD9fxGBc/UrJ3LaZ/clcPAxulCO8/nzELwZthrFCaZ/ohLdbMLX7WUkMDoBYa+dJHj9MlqlC0UxtOedNErljOTiLbSZ6FpdVhdyIFZ70YNcdNGqtKZKBGhs6grufT5arBq8YHQJOuJDkIBM+HPh2uZTSFenGZTF60zXyQfGXUz1VRFT3jatRpEqstw6aLKyeGEsGl7aqYklfiJcJkProazQS+/8jUGKUPQO4UxNw5vxqFoqxVJeUrN8qjbX0dKpr7oCc12oN3tlKerRmjRDcotaZXSI4WpPoBQOCHH+/lqaLUaZjtpcAyjymCV82cyQmmueqRVuNhcTzbL8mZd7UuqLxrIymmj2m+fhVrVSfFGmk0hcPKUNsJwk51tJmf5eZwzplXprLmazX3aeJ6TZjfqKpRSubW84c+GmtoplZSo3IyDDSgttbNYUYPoqdcP1ELZm47pO+dnq1RCKvDroF8UQuINX6mIzYo/NjhXQsXzjqcDHpSbn5UGy2Y+l61Vyw3fJX8TyLYGzWhPqg4qF9WzrF8M8/NCtBiVNv5wa7Licmo2KJ8ljGXf4DbcRa4urhflTbB2eTHUx2u+UNhkMi1uHl53uxfz0uaslfEPIoNOVW7POxMxHM1wSm4d9pS6Zc88ZQ7z+WBruDLy6Zmx7mf4zHjSrVfqwfZYyKvRIcxNohtJ7fsL2kq6KW/8k9WkW6kWJXUT7fG1tBjXzsZxQZnUy2PNPw6I2fN4ZZSqVNrD81hLLmcynVhPKlYXmifRXOhLLpYpRc/ES3W+XM71pafji1bONx6jv84Xb/ic5JlNe8OBWJucFQZaJXE+PzM8q1Bs0Z0N5/F8rTEVJsXYTF1Hav1sRU6N031RX3WNuqdXW8/EYHO8WZzVPY1LKRw2EutLWeKLsm9SSq0H3FyRNmeFoeRbR2LDdrg0DnVmgrEZe5ZaML0KiVJp0TBbNe0ykK7I3XAiHltwUjBYWUmzxFmO1xLBZr/cLJUD44xgetL1geC5zAaiywAvj7hB82IZWntADDZRvXS5aPO8Z7LJL1bpSDsW5ng5/v9QdBbbDQJAFP0gFrgtgeDussNdggT5+tLTZZsmhZn37g1J46ACWtsAloguU7t2gCmbIW6qrWVu+iF/Al+QzLspyWwtNpy91A1XD1RxkXzb7fok8Htccz+HFZEE8y6sf36QOulQ0FnquyGuiKXXxszNChbvm9sSVd7syJ0tibVgxOpl+ekeKClB6Gy4wXwv4wJP7/YPZHzctdV7/aAL/HHBQVUuBR0Xv6eJMn1TxNnQVQb1mouWpcbcitPtnWGa+jPn+9fZifv1KKVoStWqfhJCIcsNdGsLl4kW9qV5IScjMX3cfT6rsPgMLfU0Z8iGYBbSsnHm+SEVC8nKXg7ThPtw21VWFfdGjHBSYIBcl1Q+lbHsmEUiwf7pXPs21Ww2iN9ryKq3J65PeVWS1ZBfmkTerjvstw1M244dgdL1Ubvu1+ghThhldAWRfKbJDK9roJm5n4gzXFCSSXamG+r9MjTuhpts7MjuDhjsUm2+g4uCquq9VyhDLsBzTBqi+mh7qS6sk/B2St/Zx7zgFr6aqGh8pprVDyMCrGnNCf6MNITioToMoF3ibcaEBIQuG0OrR7cBn+4gG079/CQ3/B75KoUZS+DpLpqKR5xpR/y+5b2BQX/cJAQgjiE4umuPgCD3ZHTnyaqQe9MgznZlr4UJjPpUzF68lVpd0R6VzeR+vNI7xPXnXkfTiaQ+mKBWMkaSggVqYAml8Mg3ksaz5HGVhn6B7NtgSU9EH40X/oYGtDTbZHOCaCFPeYC6TScQYP8OTRNP1hxRm1scg9juRdvycgW3UObpY4A7UrnKye0ZkAQwXDHa1iVe/eEGrAAGVb8jvtGZeynqmsa/mzFJg4VI/NC8RCHD8MylwydhwE8v90AovYmXh3h0wlB0LOruM0u6tI1O9Mzb2o07fw05PhXnGFwD9R6zVQOz2ffIvR3fUug2cPaMmX0dWSaepHE/QsbpaCrQMlvPC/YsgFgAp8Zq9DgAeD0MhR/fj+laW0HFkxYuXTRRrGYQKy3qxEvGhtZu80y+xBOduyMN6OaZghkWc7zneHlygU9ZdUHMo9N4Rvy4kL9Ojd3fO2Q0EiZA37bmajUTMERjG0bLwDLXOR9v0eMkwe0tn0heIQcLw64m/ivdkKeybv85dzL1oOFH1wOA+BjJe0XFf3L45ChaXI+LHUN1cXbbphI+tqvrxi3AvTSPJxBLynUYmQEQ+B2jgXOcECN+hq5PcDjhIip+d95d+BBfkH2/d43PhTJ6czQOqtTUrmfSULLiAMyW+sN4/buUkqn2d48ixarv1eRah4mydfH97iBl9yhjvej0pPHHcx6KmB5oDtucDp7k/FHVJviKaCtOoDj373rHiX/HbSGOe/FWH6Tz2334Y8Oia4eDim8olRyeVAxj8WITzlbuyWPRqFxdm9taxqL1Djt3Vsy5y4MkqP6GsKrrHw5G0B6WDDX2pYos8UEzTzs0EqAG0AAl2YnlulpNlI+mm2REy2vB+oImqzd/BLyibT6NN3psYhb03jh6uWHDGbdoxWhagmVBDQ6xt3eWmHEcdhYeqgC/9zwSWuv7yn2bGVUracf0rafwWzsRL6j0nB0tao5a7oTelqYgDH3MYkU0DPNs6JRIIzsMjCLL1KgtppOhcKXH6Hy5zR9iaUMcECe+0tR30Mcm8QzWXE+nQuXa2LcK6JfRTfSx4aRRMczsxHH6CBIkuJMmKhV8G0/cYKFjDyJixMXyMrRZeggYyyiwcQ7Wfsa4yDxGMziGbycEn22s8oLrcwTOLEFBfVsXqD0DGRc1wVbxO8GGiyPsxy0i045/X2PrxO0r0fs9xKDDKUURROEZj08tzWmcqdAjORacjwBI7lEyuK3PaiCPsKtRuIhyw9k32cnqs3VRkIJrPvSGMdcTNl+Q4veAuOIVyzkKb3hcq5G9joe1aID2deYUkZ6jHgWwFISZbZ/DcSqQdEYijZY6vfiZPl1r5K8t53lEMAVB22IxZX4CRiLLcGQyQv1yvo/Mj6H9P0N6lhbxzFpD0L7ZyF2rh24pimiHgBHRJzSnAXDFYVCbtsWvbEn5l1ZJwKW9J7eEFcGU/yhsThrF5frXxAzr9h6JCyHNduKMbKGZg/ViQppUhtNkbaN8nA9UgIfEPB/T627H+f8D9oocsqC6GcNN5lu5VJrMSgfcpMNi6k+zF31ckvGsdBjZH2S6HJ32Ukjh+VYIz4AgFLXe7lYQhUX1ZROfhupndgmTqZTPNtNvkT3zlwqv5etH9Zkt7sdGWaSrK1rtbJ61+3qIiMbZJE/BqNQcwyvqnJD1i6ay7TjCWDxJBev30SnWF2H9jFnHaCmLkwrNWMwEpRh6jZFhGMsOAsB2KK/2FwOh5WGI3sfHJa+321jDIu6/qPuMTRWFvuPcwUvoACNA17a4qp/ApT8lWVv4xL7jR+d1lcqgmhIzBvid61JrPvbCRHPg+pbAJr6MsqAkrpjFqPYxWtMgScdelHLKbPbjKvYeCVNp277PxIb3mb1rFIqo51QypaSvzW/KZ92jplel17qR+1W6m8btiI4zbwh1E5Nen98Kb8pIcP0kwG+I2i3tHhX87oJvwDWuVVW7u5cdQnXAgWl+3p9xaEcq2wl/7U2fIk3Ap/2B5BWAG8OCS6lZR25CoHSwp76k+a0spmyRoblQL5i6gs6peGXBBM9XByPkEhL6k2UShqDg05vfBrrkj2u6tWMvRG6ojNUm4gZupA8aN3ObXY6f7cXXUK9/0WteREggMhkbcwdqV3XsaRrCQQW2LtOp1WgNQ21/JntmxllvKEa84bWs4+UnRiog3i2/gdKC6vN1fLGZbDPaTaBhvUKH8fevojPrJqrm9ZY1nIAvMv4S9QhBR/By4xY2XY77EZ59iPxOFsj7sBu2H1T85vuW5kqBNIK2Q6L0mUJzORAYRkGu3vxGE7biSA8QPjBDUXmr+K7qtwli8SarQbyakNZAaZo5prZTJKQ8sGk/1qoLOcXjkMzH/rYKwpWLFc5ma2iuqmF29imQV3ur8qzAQ5eQd7WXH+rYJ00ubbG0zPonKnaJyiJHXRhfuduF9B5VBIJ3LKJnPtw1V9/5G3urYKHBY5i6Hoa8Tz+rEQwC6E6w4YqM3D71ke3Y3pKVNSBIeySHZErmnbHjUKAoSZOxUHTOEiKCByv7XAor0B+PBlRmH0MU8bx/5hjpa7a1uuJhgvHdrB0RBBSBqZcrJFa3ARd2I124MEeew40Uewr5kiefW6mOCOQ+h1H9fMoYKfchPUXUlg1EpJez+P6sHprhsPTogqd1h6XtbDrf+9zICU60XxF4uP8ZKymfjDdWY9mIMkzTTlHdl2iB6TCt1QfDcQavt4ZxP64LeYm6gt/FZab8zYfPaIctfIQiIBys+LNK7FVoellW8ukUo+5E8NajviNwH6PtNkPBS/SZJIyvZEC/v5mZfCd6j9tG15VybCrjhPrn8wlaU/r0tuBCMui1dti5Ct7drOqpQrnUbvHrw3T1KkWSpse3s9Rpj6IjNnNvIhr/EV1RKSzlWb6Ua8ebYmWPvDu2fQfVd85by70xWX73fLvpBkekehG1L5KennWYnK1K9lPtLB4pUQxHmtI9PEiN4BV1DPytuZwzi70gJ1oQIXw6pF4gR43lgzSDIJ3lhO15aN00sK/SqGW0TtuvUIcvzdBTrYmE4I9Yd1mrLhsPqEgPeyBAvNaQi5qW5o/K+I6abAq6JuijosntQ4xHS5LDUJVRPeksU3c0VJB9Yrq0AfjwPkw1eqkY9LG4uOuP0zdAOsNL8k7SR8C65yQjVGYvs0GWCtoKqLWl39gQXq7sGndZ2gM5XGYn5YTATZOJ8WsLIcTj2ZwXEDwDJvVQ0JvEt97fz+lCn6plqhx6Tn5L9xiyxHAKBcfZyv1ox2uIH+a+nX41FiPToxfU77MNmyScTZhUbgDpLHHGonlG7HIEaK9pFNIWxJ0Mz///1tvOqvlTxc9XPd6F1DFpPjafEiJGHzW3QswynnjlkbliuS+OnqROYz7TU3D+0SxCa8ReGvWVV/wQH8WshFVcKSI5MCE/gjtShBhmH9EGIPtQACWb1sAYorDUVUEIIls/Q600cY2WoUQ8IPjajxUdAgzfxPkG025l5snaUKnRuTizZ+ELCj5TWEplh6+CMaSsvkaGYD5cYJIC+nPU9rqfTLT8QwyGHzFGhS7C3dv2YobaU7eL07upkVKcjQlUua3lXMyhw/modM7mKHrpdXxWeCsOKc0Ey66rzUskATI69Ga3yPnNqNCJqxos/YnABl3Tipk/y3yE6txWLOnipkJ1J0Ki4YWmznwfB7ZPflLjosaeGG9FCUWwP+VnvBAE6vjiEtALns+DRF/6dnYdSmFLWoGF8gnu2cG5/RXzN1F7+Ny5+sPU2IHYV9U35YZ+GrC8iMvTQYD4vwh/093ydaEpx4a+zTqkxJZ4emETxcvqHPf3q/R1uJYEfejN5fq015Oyn11klMkA2QmvnutCnlbXSTzXD88GX7PW/FuWQUM23xIKgpwBdQG3QUBCDQPGqpKLyFzp0ILlnS1lTK/36sELQOitQILz0vO7b63ny90WiUUpgHi5Lg4xjfIdbFXmmA3frbR3YtXbFV8YjxiplqQTx1nn3eT+h8qSS0Eu4gpGdKJoi8wW2AqUQwbBIh/BM4yxK/ImkhihDLJ8RpTR/QV6zlWuHOu+SPlYeV7BKwM1gOj79Ws/t6omr5vLLfMgV00EXCZn2NSBxLVPB4BCQ/+juWjBxGF+T4Vc/bheGxE/wPotmgzTt+v0Qo4pUa6L/NwbPyTWLze2XcAupxTkB+yLSKOQrfTkQ5EKempDcuGlKOhFgniP6Q2AbKktvYu637X3mN+BiNV0/2Ir+Vr5Htw8JtTvmn2CHQzXoIvD0gVeUl550vB/cBtg81DjiHOMqQ/mbhXj5tXGNf97hC0RpiltUz5JkSpMO0dIqQlHa7SnBWVDeyexFNwn+p3rJjQatDHv8lk3QGmW7IAXC+25gJ/h/ZrqDAwm8/3f0Q+Weee9pMALbDiYvZObMoAOPA6vDUarjN5hLuRYP6/GPMuwiQkXFJqfPVkuuvc2bU3xHdO8Lb5iUgPmub2sMOiptBIRXauLXydBCmZ+PTrbVWiXu3UGGrutT4pB+6DTHKArEKR4qTMZJPu7bBCeERR0IMD3kTdY3pBj+wJWmjfFBAwUqAGG6v4IljUVWHfHtC/dkGMqFrF771sOojIOcI/THycqBGY3DvcUSZPu19kQny9JbcTIqm9kcXfNhNiePNehn0uUpv6XOtxB8BN5qEqELbTK93QDW82FvEJP+1T7d87gJhTFShsegYZ+CrN4XHOk1NoluIew7uwRVLmEnTxEHYOxL2cSnHMOlVWdzxDIIQqyUGk9FiM+kaBwk/VLi2HvLNmDlL2nIIi7Gz5cbVPEgfg58sQc7dXazc/3xNJ09cM6+/oscWenCOIzPAA4Xb+pwwOu7R5JUCek7H+Rekl2H8Zsa7vqduqAWd22/BD55UnEJn92oS8ZGOjbwuE4giw/gPYpud9kqPWEzxcN+5eKB4F3fsKpitEMUh2fjKh6rU7eIBAbwWZgY9t04KiBfir+HDOSQyficEv2wjWx4W2pEVs1oxdh6yAbYqaZTM+6fpjpZ5qg8pMS4MA3/C1noodh6atR80U8/mlRWjRD13jU/gzhM5n3bEUJRNybP5mnq/T7SfuYtWD90+mFjwMZrtdUz5+urabCqupylBwwg6K4X/aZ0wCVPnAM2TGaZSHBG8y7dLvnYyz5cyYo7CCKBiEgTxfGGeN3j0TqqTHFQRvpZltnMfv9J5YyuyOy+WbJ1GW3GZtn+F0wSX5+jI2tYSrTNMbe8lQYKvlTUXI0P8csrp8PA7Ss24oGPGCcl1isbRmD6UHh+iqFvRFJZYhwtEmdog80E+3+ggdoYSHzImsZK+C4Q17YDxq9s/D26xLN7vqlsruBX2UVc9oWheoNrPXDX175pN1Zr5wkpIZbdynqVVtwGr2wCuqhQYIDQH3KLht3DmK80zBwwML6VdG5OjoE7m+EoCKg/ErDdvkou1Dgx7kAxw6rLuerjpmzpx1Nofr8+tiYTYakQNLG05wCea9L4hJSsVyt67CV16+/CCNBfdRJppXjZ8SDpbMXYB1pN212kGDlZnh6UpIgo3l1UVAkHoUP2w0XKBV5D09Hm9hN4odABN7kvaTQo+5pqqyV/DjDVsRocOMrGVsRTuVIIOqzMGEpU2bvlrezGdnaGGQB893YKMJ4ErfXzaW4Orj4ZsFVht4TgKEDAlR/NsyHLsq8U8CnNrlcXH1fpc231ztGiY6DnUaGMnwjlZZf/rPpmeYEg8k2yfOoFT1NNFopkZXfp1mSbt1/CSgtuxmK2ZW/Vw+WtulyQPAQRxCHhKvAhrJgSWxzg+GBQGcct/aNwG+uSuokkSQnhL/T4ivTUHLC8UbF/r3+m1Mkd1ASnLT0pa0fgLrbywMQ453qEEu+7UvimjJIvcCCGnEuqkCV/m8PdE3HQx0VlS1VH0JU76yvp/MY9BE4eL7aDfdCJsklvCRgWF1K9nkBsV+GqEaR5GWohZ4ozamn9MjQJogwQb8Mt6xHznXopz1vIVWz1v8efLZpfSpB+ZoMHcb2JqwqA6FHrcxKuzzWb1Z3GGlxGjyuufJVsrQdRi+TXhB5fqMmcXBgFYzuQXcx5wKerrbOYuthPcm7NN0dXoOQI1AMxubvtAPtDHsMHnhA4cBfhMZNJ2iQXw1RasNLSKF6xAo+B0483vCiYcNNJzqBHmUi345h8Bnb54aUmj8fT19OjyrL1svpIVofIaTHn0X/voKPyWkgbF9xlbhY+06xvhG/8NGoQnzJWecg4nV4Z9oWgNXcCes90JiCjhINej8advdrkNMUGssE7lUF/xwNcm3FD+3Pn+cRz/YSB2KOJ/hBbCzoFCYPBiu0C436cpxJ88NHLnsQz3qozfyr2X4FpxcTd1iBTNW/jbi/N+f7XbwatrEFnvSMZY0kqaV3xzD5TWab14WxXtlBztHtN/iCTBFinBMO8CAd2XjEsAfGCYbW8E/XE10opphBuB7vApJSHTDFLvVD3xaI5vvcaaywF50rJjYtWUElt/cHzvvrevpoP2rXVZdDGgXSRR5KzK2iWqoIf81N3r7sGf2sj5vizA9nESoevj7T0r9jDZzkZKjVHweOzEiqUVDf/nFPs1rbPMCURHYmz3+t1A09QDMOasqI2868QXaPszHr4/yeaa+L1o6VTyE1HwdgfrEBQjxlM1jsdWVylictJg7j1B9hlKQkbowNq9uP9zuJBtibX+SAyCGfw+daFYYlMixXANdgIhGJMlOf0bwwi1bdD2JZLLImiCDulipHGcwSLp8Ch21muo8xrECYrMkjeJFNYMWn2zHWb7zfhzZjwdWN2xgg2sSie8zMGxbbtOYtEqmMuUUeE4/f5iHPXV6NnIbRd0sCezp3pIcQizXXRZ6ngfh4dDROwNbAZ4ZDLUvEuSh9Szb0VPeKooc3SJ1iy7YpEBHGFaCIT4Qc9Re2H9mbp+5i12A/WZwpyR/z88e5yUIp1Eh8qZjgJ7HBapZLwXe6YdQUC2uy3bmtzZU92/dFcv5M+Pz0BhATP+ENPUnudnJ9xaUfwvL7fcTSgbY5fCfbtVYPdFPT9FMsqGtGXucsF5bku0q1mXq3s7Zly9jvRk/gsiGjicbAuANm7lCyTGvB42dg/3ykX8l/P3vEcEKCvhL03T5+0m/sEDsAIoVXxvzOTb3ZBom8jL73x8/1eKyVuOVseHhr967foGKsYlpf5pXIuPVE/fG3Mp8kAiG+yBZaaVCebSR+lk4dOsqFEHqvER4SAbRJg2rF1WynQXnLHijgQUiZc3zwByjCZENBBSRq9YqnFqoJNWfnM2B1pANBGQVlhzC57I0GAYpXia0G0EvWCP6WoDTo+jIU9kgDLXsppv3Brpe9qwnMvrREpZsgy/b4FLp9sWH5nEaYG5IS+teAuSIMAzb2ngAIiZgR9R8c7K9PDrekTTY9OCS4QI39BiPRr8y5x5UA3jwib5d6Q6aIA5AvxF2j7FyJmt0lGkuKmmfNbU683+sbDJewY+NyaXejesqg7M+M9elmM3G5Qgvyg4Qu3/2YcFWdh6zPAln47NZeq5QRVvZMfL02+BFpHpOf5NjyxzcjUh2RqJIh8Xs/Al5szizoUse2bay87ak+dtObIR7v7uecr1jz9ph3SCqshE0BK501zay7Owqsj1tg8TKtdrE6vy/uwSMVAEtTQG0OHzD5mrxL0VffK6gd6CdIqVa0ouFRoOHuFlZS0P1cbeX4SUsx0U+2X3/9iIzr+sCJ0nyzs53wYfNxcDt2cdmyGv9QRWtqXPUsuCgrgCId4j4C50dXvPopekXgGxr9fWEZSPeAgiff4Y8zpfEK72xOwMC24iYC1qR56YDA5/o7mjn/be6q1Q+4lz9h7zzdp0cw7fUDHp5q9lEXtnqI5tQyQJkaObJJmxilzBPTE2JkE/soUQtbe3YdDFF7QKaJrwS9OEtNVo/o6P9z32D0BJ7y3kXREaD3cv6h6TTTCBp6SuXkpxOHq+6Jm/RVrq58WgoIqAo1CJlbwQHtjMt7Q5l83shAn9sD67zs4QTed5uFvCB8tvtSrg8/bS2X8Lp0y50BIA6zJl3bFXik53fOsx4BFcLXV0uvyPnDW+sFcNilNcjs8oHjQ+1j+NnZwGXVDhuLVRdh3tN+M0aOlLpp8aOcRMShw9IoQlhdN3MjX6xTv4nmQ/6hCQABhpyYY2/rV2QgLi1cSKdQ2gbP398eg5bzKPzjWavvvLD4TfS5n+q0nXqB6wf6ohsjkC9PZFryD6YfsUBz0E5GLotqFrZDkBGXFGCr4fms38SNzMGdFZ32REbe61BrTa/qAOZCc46+u5O8NosaWJdichokXeiKw7sUVG4eSlLpvyZON3e53sdgOxkEFBih4G6XcOTBl31o1l6xPNPOUQq0+4fEx16+MHdQhK9Rd14FqNJ2MVEOHuWRyBYeinRGB7OPj0LWrby9FunxJPitCZ2Cgbq2ziWTMjAadavaV+LoCPTSvCtpL4IpMRo+rg83PciPDx5d+5Ef9Uo+riJbJKkCTCnvALT+ruToivdcuQAJVdsomjH9OKPEWYyktxsGusHHDozeYYzxw2mkdBptfedcFrxknEEv0vntK2pU9m7BnltrejrxGNE1Gb8TpT6bRhiGoLXf8smVVe7HVo4YQzfwqH/82l41fe+E9eby+vdsP5BYf4hp/MLyBFoh78YvvBHZtMyEFkmYU9UuiI8hu0eHvtwngR27+u3ZoAP1dOtKqHO8J1L9IIhoYCQXk6LCyc5PBzPYTluiPUjT9vARITdssbLCl/k6TyQA+1RAfeELVS8BxMIdZH/LUGS/VpUmb1wFCj2fTMTKctcFNR58tTZrP5cxVaWgW9qYz05inY7RMiK3f4suUmBpoPp0YWwagLaTU1cUSBkZ2AdmKDN963ikoWGSZioFSkLbY/rydKUHoZB0nDUbxcLEfDsMPM4SnvQTLf0z/c3yxZu2v5ft9GmubIrkFQPKfKkrUMLz7+P6uaX0qpfB4pnVgfJQHKD4YThZsRRC961HoXab9hXbHPvTqBUAllrThOm1M8uGvzi/SVm8fI1EQQSHI+Z7ZJnT9DEj57W7zqe7CNF8shJ3D+0enVMFHDwiTkoLaTZ8hr6/bzafOKgI7PZLvdiJc837aabBG+f0Jr2yLhYmTjITrJB1bflGUfTvYVtY94pKpe2c84a9784JR+ajn/3P5SLHh9XUFZ6UbKIp+nSZrFEPfcZ3qYMjVVrlkVYpCSyAFq48ZS65MLsrFppMW3kBqVo3mYVqn9tkvYo1uT2w3OhSru2+aM/EKJrRoNViKGtxmLG/8iRC//+6RWFmz2KG1sQSrBmA4342knwXRhD2ri9WaQauGO7zlvh941TM29MH2KfZW55LlFC+HTGhkWImPJdd5tpjLs6wS/libc3wI0XOOfWjR97Qm7FUbD58mwPyU6uHwe/0HtRUFpICmPPUuLbRdnHfvTja7AVl3GhYWNZCvNJSghbyydNJ/78q/O4gphZfa4a0LzeujFbSUv9UQ7qNACt+Vva7cF+1L/cgZ8jC6o4bl4S7lWFPN3K0niO4PuYZDzr/NPPfZuGioFHKFN+j5SpWa6a2vblVgug/l1T2vBmy+/lKYgStzdDIeUXA5CztVv19vnqyrgE9Ni81NQQ33QvIoMOAJONTAqEOhKsLH7SxzZF2IeAptVYbszHyIGegGJaEhQKuA8KsCcUNksZxo4ZWUp0ifwXmwUeikb4usMQjREKfp9AwWUPNsMi+gKsY34V9Wvr+InjLUMgn8BWwr8sv2lkXL8eH3ijWhvgkPSBIzqNhhnN7QRmzOaFzGS0nuEDfqHoyZtYAtiRDDV4UoDI7/oI5f2ZiSLm8+QTNsG3DNF/o55TR6Qsi7T1M91UHYO2o2hw0nARk+cAjRQUGhC+0m4w/p3iVRv397XHm5+yesOhKpK/W7e4p04HYCXQAMZ1UZxjAwWcXDR+D2yXJ2hKMLIFBEXcJb13atuMtPvqPnPSzJQFknyKJcVL2SYKFc6zeRHow1Msk+buc2yHLuDm21AK+pbRRKTrGwWteF02ytFre6XTrAOzMkAnXe0EUd8KuEi1+wieBOlyM00dGjNS6qKOf1uqzAG0AyeU2+LH3QBYt7GhqTHwU8/7GE+wKEnGjN/0F3SNmTS9QX/VnuX7GO1Sv+BYlXd13HzKfNQXRiIeE/PDC0AqQS8FQviNrPdsaO49wjpfMSdclUu15nJ6JSHwD5G6E4epXPP/9kCUM299d9ZOdDkfAiq4Hvm4plG+QOo5SH3Wj/hQYArLzTKnM48OlY0SWdYCbpmNnfuxd0rmClHUrmu9+FPsSaXTsrRQRaCA1AakOL6GAOJ0Blr+PLrrk6fbEpKWaocyG67G6e0JhVzrg2LAUDaK6t25XVcc9A3kPqCqhQgkiyGvdYp/Vzg1WLPv8I0F7qf5Y3HzAedyR2wfgvVHL+nXNg+a/+jIkmkdgklD93qRDBAWqSdi1MZvuAy2RQEn1xQeSgmUpZ4OfgxuGwSutG+U5CV7QSOzzDSowhkIHH0AIOnZwD78C68Vr/v92lwF1iolF83GDTxwzlTF4cpCoRLSOMwzDpEafgQDTsyjpHr9zOlzZNB7DbPZ116sJv8n/7y8eY5sQAXX9DxDz1Pn5/bC4VjiPVKrw7N8d6PxOv7GnkAu+52YTpcJHo52D/xfp1RuVqr39o7BFUbwKvJYX0nXiyRx8tuIh/xK9+V0n/S3NzW5BN0EJcgaWvO3BCcq0UU2YzzVFaPas5isX3U9smwXnVKc5p/d+8kNktSC6GPj/w1WggN2rvBGpuyjZC76gYUtPkbbDURfEAGFf+MeZ3yAGjp69nbMiH4nioF9RiZoILhin+PratmpH+CnnFc1hP8vTrGtY38CbAXiTj0NjKZlhomzKdI3cIkE1hHwyWVu9IOLvWuFQvSujJTRj34dGnRRHwj6fIgHfh7dpetgZ3KqnP7Kv/S2d4D7yZ6H1UKvTia5muoFtBiRI+j5++jNNle8qYrDZJTQPRXrVdg1r+q5GXMYX+OXQPFOm7lr0qJlc/fm9SNTaUedGSe9UZXWIKkshFq3u1PZTv973PT5yhRunb1tvjvGUneWf85OK3qtzkFNvnVX4NGfMKey1h+vfp1HQME5095qvP5BvVFfsP2LByT33MZtPQl20ow0WAvxsHH5qzua/8fJyA6hZfktPI4kO5nMB60j5h1tsI8cVWqOxAIkxJU/hpRwDNIjDA8NAjCu9VjxBKeDbkEbYpUnKFS2IX9GXqbIzuYm9+MTePypAgcw211sRMZyCXKE9KKA3TeK8+3emeSIPjfNHNPLxNH5e9JUD2qXvFAd049Mw58uYDnJN+BHeEFmjXu3JTPZDtK/5bTATqDF0EMhY53uBiCY16VuCa8ppmHMGDwJUAhA1nERNVt/d1xR2KaV4Cz0aQ60RWCa6eTPKdSzGpp6h4nBG8uQCAz4i5OHWRrvDTxx7Vixl/BtPnxPhkJAsQCt+FeUmV7n6rX7TRjWsX0vNGbIThWa5T1WEOd66nxLCq+w0R54FgpNSZCbrcfimkN6mhOXBnF5EaCyTtihVwfAvxt6NSZBSNkzyXfPkEBT43O8oNZHFQ9uuTcKBb6g11Cb+/khYj8x1E5IpNcYW4Z2K82X8asTIrvWOLv+50GmL0uHOUfaZo8pZO9r+vtUFZppckPCgRxzcMF1MjSV3auUtyl+PdDBfDxxOlNP4jCz4Ct5D1uuCIRDP6KYVTmvOeuJdiTBOhu5jcJZnRH19q0IIivmYhe6VyxvWIR/PU8LvOL1A7gl4PWm4na/0lkOzsH+DCUNSEhOMHWEnqvWhkMixzn11zPgMywla2ey4f890iLczrm9rMuMO/pwZ1p19b0F7op5OZVKizAfEiNNhMraAz0Nb+N6OZkBVWX7NQtjjIPh/qURHwTOzvZhmfk8p0Ts5DG16RvTSvIpXPayd38S3KDHSF267QS1pbD5AI+FoYtSVnsSFEybHXfjqveLapkb29xTHShTVjb8zJKEkzbXKWmrv48ybH3TRIvWA6Eeff1gI3lgUMiuiL6PEe+/+Ywl0XOLxHT9uMrT2Vv52OkddCeECtyYK9nxtk3ZU5oeoauZBhLoXFku9nMMdgbx5DlEnjOtBB+zNuMiUn4zqUFhaTSwAXUlbv1U93Z8jeTU5dC5QyXhjsubBBQlFJL25CUXL1BEelwkvXT7SN3vIvsvCUeOVu4InQB0Df8QXYgBL4PypijehfdJxZbtfj4IAHfSbA6YqglmMXnV0maLWvnGuTlLtZ+vBFqbTSEU2e17Bn+Lv9hPgbUlBuhUrZXCAnkLE5LQaWX4a3MXn9fqzYnfXAtLxL3s1EQsnmM1JR1KUWM0D8fMJ3p9O2QRMN1AjffG0FnD1vvRG8F2dsXrJ/Nje/EWMrv72RBy/Xvk0PgORx/Phg+hnp8GQcxV9k7EAGjlZa7jnJbsHfppU6EkYsMSAMH5Kw5vAOjdB5c8HG9lK+WvacP8hfFh/EDRL6CITG8UQy5gjmGubaSEx5Hbb/WtJQ9rHb0ankmXf+cD1GhdPbvh2CRRgSPXXmQNAb3G9klFu24tuPbtYrdDDLlyufrj5hfqs7phxMMVsn+EcON6xqKNDXClTNEK04fuXbEkHdw1YWuLHmTCiQOweNNEld6JP+7XwPjMjVmqkoWUE2RJXzeLRviJX73MAW7RPDHkFjvuTN5ukAwkQSVK/jJDbyuH3stSW/UaG9onVLibu7FkFI37GjaMuxn0h6nfQef7MNcD0YShh3ZI6ltWPWTfxequHD3zAopXntTo1B4b39h66lkB8l9h3igDLC2OvW1IjhfqGUaEin4EaJdg7QwkhNHzYMIVLv4eMDpPzGbj8OyyY+E2CNmuAreswm8OmR5K0g2eBYMdzCnG7C58Qb2pFbnvsvHDrJJFIokJb3JVOVEx+P8LEFnDMbdLWkxcxLwn2t8IixTVylk9Yp+/pO/sbVyz+EVDp7MsvZrqUVrXhEKV6QBQQdJ/Ie2R09GujrkecPRjBChnI9ETQ4Ofpl4aDvpuAEyXFfOUnO4iBbDIHkDt6dOeRJOZB2T15mCpGos7SBRjKcD5HSc3bAIHMNfjWeO6MnBjjj+u5Z+gi1wR2EzKQIUU/4of48EfmPEbKwr8D90SgGgHAXZcpJ+QM+v0C9mV07Du/kiDoJWmsQ87argyH2me3f4bMxQTuG+rXL16Xjr+pOy6sJE2N/lJR7+t+iSuLFnEjA+6F5HJ+QIAybmh8BY9+EmSoBmfgt0V5BsD4OMu9IQjjySBV/4aKZwqvAytYb5brtFYRlNWd7O7c+MriiNB5AaeJp6ui5AYP/5i5XniyMyv6fuJCv3zOnWu9NCh0ZZvJ0rVidzBWI5BEWAOTYFQpuyc4pXmB1SJmG8wxRjazQuwGEGwE11/sOZwdXt392e59q7Z6CXlyah3qXtR7fkQXm3ZSs97LuBJDElfqXWqMJxLab78d0HqzscG9DHFTGPIprXx47n5xjXyas1jvP/iyvlJYqqPiM5RkSA1p/OiYko5c7KNz2Ey9d+8pM2gNaww8GwRDCzFeheZ04TX2S5SmnF8+CnbArlqJQEo3r1decbE9HCJ+6Z8YrQHQJigMWdr5PYAm4fsy06udOnBmzvAkRrWH/5IF+DFCfHhVVFZsasfGhm6sA+kVtg2Yj9F+VXYhYP447Gndb9eP8R+/7BUwiDgneBtgFzCCChQM+tnjh4ZfNGHnjQC/lTyDETebHsRdPnlPOZ0fkiBdM/AIaeEj0Yjl9yOSR6bbRv+6xqn4syBEONjuUKwm4LYnw4n/T0/OUnY2DP4jSKUr6bfPdxc9pYdIvuMX0BufrIwheQAzGSi4egXhtpjnWcO3WReGkz6jppLvZCfXsc510H6dm5XQ9gqWGxmFyY1UWunqLl3K/hOexWMi56Fh51KJCQKTjTEiJ2iU4JlznhDAAFY2tYXt64+fYTCzXc4gcyxqafdjxVDlQZ0ZjbZbDLNcLayOHkLp+pJIBYz3NOm8fjKJHnhTl/uiIXbpziXJRD54j0vHEfNORvLr/wvaTm/ABFeeFR+8JM33rLU3rF+DgfH4LYizevET2WgOsh14n7tZt1VW/zW3ypdYpSCQhMSxJwvfb3/8lt60hd/bklDCqskq4rV7KsM0VKyKrn0Uds83sNgMaKbjY54t8fQzi1zGC2TWQyLhZZU/oXHf3s7Nsf7lFqsuC8RmDF+KHJxW7yOV9yR70FbVRdub7bxNszm0xyjZenRUCss53mAeGiGRritprhZZ4fkjoxxn92TiYzR9A059TSegBN1jR1R8+pf3LUVEqKahN9EfAlfCc2u4evhhesj/11APB1LPbt+QJaoCTVsJ1mhVmnfmMAtQKHY+XY4/sNMpwZVLqhChF3Aokm9cyeeYcan6OOUPl01VMvRjb4gaXGbeLG1hEcS1S975NFgnY3O3B11gl+06hZIiv5IXK6TCCVB6c1FHtpSPD8pyT33EoOExPkimx7y2ThJMFED4GLCRNbYqCULSFbIRhoW+Qg/8Huubq3Hp3vnFsN7XPJoAZHpZ4VTWN4hfqT0DzTNiIohgSqIs2T3oFS4rDfCK7W6J0NoE1XfkpUdHPloGk/q6yUyyr6xZc101N5XR9yw4tHFadWvw3aOutlHY79S3SvcSzUkGAZKbFB4jYN6kKXxcMx9W+TCoRFH6bhiqPoZ6YvtR41sXG5EMXqSEeXRHGSjN0G8QPsXlk2IlfwxW6TImJjAg0EBrb+z7sUG8WOOWsMFAAHQSrq+FPrs87ZIJwbI5vkB/XMjf1j0duH/zygb15zz4Y0v4LscqaIqrqP08AmLMVFGsAwXQFewEMQGcz8dNa982IBdAdDuyO6EScae4nUjHBk9AMEFK85Ut/aBIDP+VuoWhZfcgPeDWZCX4qV0DT9oiQFZpSfyRN1D/sgIA7z9uu4nXrXfKUZ57sFte6YR1+0rU4Wx4Uk15+Esq3PouKMDd1PbVvl/0/6JEfPB7zOPCJ+TpcuJZQazwRmSbz2R0mIKKz4lQuqtlJffNpfpUSIAD+AP0rVCCwK/UYV/nvF/QcZ2viuRFH/cNXH0qM203ccEStTXU9YQiiXfBgDuYvkK5R2Gt0VO/Sh0/YRsRKuN9ZcR5hWULTK15oztCH7j8lvT+dkXbNTafLaybsUcMLkEMJJQp0NUoR9kK21Frz3TQJMNeU69G1uAXeIBH6lD0Q6Jdauj4MSFCKEy3ybdiKz7g/smjsfGnnyEsF7fRIHOOzyb8Xu+GoiaDziOm7cOIXMf/7Aun6swFP1Q2rJ49IRn4NFNKtM8CxdOD26jvFfOrIQwHeH5ZDATUBeX5mrWG1/D/O6M8yXowYME570oNSi8rtLjyCOixMH8TKrIJ2sInu2xJ+l65UYbxWoI/KCL/n5XWE0dQOJU6Gq070tNcz/wBXt6TbMc1+Mtp6O42CoU9ATLE5QvpqwYGTGN0u8blHfFjWv4RVci/7xR9zY6RsClUaLKWAW1e4MazDiln0V//OW2LwDp702KxA77exBeMrRxguZFbjVn3hgB7fMiO1ZsbWKNDCNuVmGWh0hivMO/Dm9pu1rWBEklOFgS8X19x9W5sA485n+54BuhpqkoAoAmJ/eUBcew87s4HlqwLx3XSWG9LqSUMoqCjFKx+41X3enV/XZQ8324d8v5DBrxcM4zZwiYiCQvhifeH2Z4+HdWhxERRqYH8R/k4mQ21jRdMElX5L2lXIQl+hcA62y+sWk7T6N83E5w36PdYOjr/9PXh+JJq1wcwi8xBC7tfM8T9X8HuzKIO0swZD11h+xEpa+8uGU4bbJf9VCdFX1hutILNqFIQCtD7ipRxKv35qrpArkiKA98L09BOWsridd2NJw2omeWk2gDoLj6GZDiwOO1KODYvjpVISGOTeq6cOWp9f8z9VgnSW/QgX4ALthAKpxgnqo5p+wJGL340uCRaG/oQOx8x7Ci0FbzAALyAxTcrsd/36b0ZHnHqYh5q4mfj9nes8c2Vz2MJZW3Hx+EptCyXrJufYRy1UlrBF9k/DLQYY5Htfprun58FJu/xvygoR7HS/ET6+FaxlWbKs3zqseo2VDcaWWceNa7UcvInHk6e6+aiuIU5NLqiJ0LhTB+x2GpBs8QrqCMUaIzbLaN20pCNQDgK5F+O+b6ZyCmBX2c8grzzQgSNs5myHbttzjqAvAoqPwE1YRA+0MaEsGnu4cXIPGO04dx1hxlQ9xZQS+Gu6bIbwkMTV0PFp6sN4I1rtULs56+kdR6c7yKD9Y6GievuD2HjR+OIHfH3co0gNhcnwsfg52smyH+k01SiwKDV9rKH7qg9tGRSeL+2Hxzq+3fJ18/2sS7rWBUzxRl6/Frk+gxIP2Fl+TAfHRWcngkd/ISS6P+jq9mAIPJnFZXtnZ45phi46zko6DM4fdGeII26yTaoQBcCXXGIEePn1AL795BOcKtdKr4TmNwi7M6fAbFupvQ/7O3H9g56iEIpTeTWltYt+e3duF+eYMI3/Jyni/75K+zMemXHrsP8rl8h6UHdN3Wl4jyofQVwLlYVWcV5EPTAeZ7J4tAW4AARkAAyMgB6cwA7sJO8RFYAI7ENBf4zacV60l8w65x7u1vqi6iAw8Nh773WXnuvxbWAc+o7nlVlhl1kFC/TPmXenmqC5M7aoUAp1kelq+qUVCYzM49Y+Rymh5SlGGPwTAYPDBqQJxoat3kGbnoJUAUoEcNtFk0KSyoeKwWFpAG2xu0SI9kG1Kiyk9pm3/Acw/CXgCthC8mSsz+OOZiMULGZ+DI7ZcREzmU0E+xiZ3vx0WHWpI57AcU71OA3ubW1+lnMFRTMRUfU00IfdV9+UAh1SDtV6AQJMx7xZAkldKRMIX4IMbgn8pbuP0L5elqIBNnz2USrjhXseeu+/mvZVWxsPZajfSP4WxdWZCGRYNu0odecz2mzopOiMvpJr46xYstSe2UrPwk7D11rM+ztDnl+SaZVGwIWRLXom4ysLdFRrTJkaYTGoXjJfVxz3ZYdhmutYc6x220q+ulhlNKlkKikKx+rjfRpMyh6EKQ441yxpJ2VTPeLdr11FaNfHGjyKyQ3W+JCHQMlOipwRZQTBfP4Yx7iSm0C8hhN0rLNoBHW3J56s8Bpu3onXycpW77j5OkQ6WOyu/OtlqjoVOIktjcjyJadHrfCPAoGo5XHptaw5186LXfmZHoNFAKTu2L3Akdbjcc2/jRwhzXO6GDuirQibFjXTsYYmHnebxO8SQPG7QEAZ7pLblR4LQQym/fyYwUa9hZ6UNYbElGQjml1TEDFt3iveuwLfQz4ZpGWPkQ8bPV5whXc2R9PzV4F95LptGqTY6AXperdW7UjVrEo+nAIFcHoEy44bNSuPaKMj06pF66IziyZXaHYTQdAdHW69AyLH27W9QHZkN4d+SgfEp3naqUB6aqsysQBuNu51/1ZowBJAC5JgW5FPC0vAUcK4GgY9VGmBMEYm21vqkaezqD5noA7S28IOqk/kHQ+GWh2wRNN4Y8QaT+KzhwpM6QPB3rOWKXmZgRFJSNw1Zzaihz0nBUQ2cSdhmjGW6MIpJZX7WM4OfkC0GAU4QfBEM1DofCOBzAQOmvJkWKYh/6IPQgo8gS6NH1/iUk+9kVeZ3kqbBnPo6mbYtPQME5Di/L0wh9XxTF1raYx0zLMiG7S4V6RMkHqylnm3P5qzXHfm/g9YbYEQtmJg8gcNnompzEKWSVkiaZEtbJwE6dkD+OpeqnbVdvTGQyH7MWBSgfnIerq3R1QjYkBwI7GFW9v8ZizirqE6uW2q2CLQJt7tQ+TKcTl52pVpmvWZNF4HhRvLwI2zinghcYRV36AdlYAXAu6KWuDyjJxQ3W6eQdqwfbVeFgPP+Vm2XvEi7KJJiL66THQslulCfgWXcNgkmThqrD5MeAsWQ/DNgSHKjl7B0l2B/ZoUVHUWKxgzCUWNlxpPKZRi08ddFkpb0+ZLisIpdoptI2k99FRzVytesR0pIBoLBIL7mdAfewGWLysMqOeaTdfPShJIuYQn8jbiCjpUUqr2N/Dp0cewnFDfI2nD+4D3NB57lhNGveXLAhdrIrXKA43EyfOpclIKcBiSiCO8Rm/Xf3guvYSmqe1gh8ixDxtVo1tMKgSpR1oFSRJQi6XeS5Ix7s8Bh6pdoBF6NjxkMpYCYvug5PSbMYIbuNiyUmYtX7AqHzGwQtLNZdWDC/kBV/rM767kou5hMBFWMVZSYukNbVIN9Zc4b6vLt2GWA8JunUJtvWPPaOVDOciJLrVxnr8gMbyrESONVJJWk0TbrdbI59uNGnACCmyA9PPIzjaIhteBII8zOypfn63rdweTorhyECDyQeAg67IeTm0u1HGAcEwy5Zkid5ua5bwzhGVb5sWxappk5KykH7lmxvhmpoMkYdElTOkYj20P0U25GIFoYZMel1CfIwNQLhdmSUf3ZPGiqB0UqnlkI8beRoj+HY0pAYyuSTnhSbEAJ8kQbhSbjf1ZmzQo5RaCSCq1Lv0RHiWrp5Hst6+PUMcj47BKtH4dui5k6ROtgNUVXntr2rcLhfcLbcFzknUrq/1SBw3THYWt84733UfK8Y9VnzmJTuM6yZN4MvVvmDldljPz29qkGHMBK7+fXWLQS4a1svpSuntC8ieKYzguzDB7cmOMWa8p02xeQTsOtLdZVAihyKHjR9ATOsXjTlkcnLG8KtpR0ej52VNrK2rcK6dHmCnFT8M5XTU2trqJQfXJu2Iw03UFCSLn8jZv/jUVbiTdngaXayGB8uJ8WoNfL8fxWOkB1VAZ4jioImNVculRmjodKbyhjmFZoPGA4J00waiSuU9PGM+SNsqdmyXwKdFv9FTp54Rloon+TaqdWSVYlHiR2XS7ON2PsUHkRqUY0ltXgHr3czp2WEbtYbsGQkfVXzW9UNDx4c8XjOTvLLiwzzn2hZCrjQ2V7kvoWgapYPlFjKBA63yEPciuK3U1eqa/lnCqEbaCiVT4kQvBQdACA+NajFNl81oScVekoo+i2zZqRLgUYfRy9HvpyOybyWgJEN8rwTnQy8xFewrpMjbdWpaSuPze0DXTgwU55gsFRri7bW0LrD5eHEN0BvgBq5FhCQfl3Q5XRURsMaU0s5ugPlH1dPIfI5bNZNDEYnya4gqU60psNTLJykwNTw/+AZpPQLkZOL1XZxDdzdcM6ByoeP4iV9lLeEaN6PGo2bG4Hwfh+beCjfvTpDhltMkYBo5L+l9I4opuB7HWSMv1sbTUtOxw8ifGLcpMd9zKGkznQmyg6HaSODqIoBW6rZ32lOVRMAMxBNKGjWRreyrG3VHJ+dexyqslsrGCGZ3RvfFQbHWNaNVaRqkSAaTZYGCwOfRGuqJKw4AaZ7IkEb77jYIBs+O1u4ooEiKSTjkHc17AopG6HVSNAWIJ1NCHB+RgdDEKH4JL0Pq9+laRTwaWDnQ6lhtxFMnRwMxwFt57O/N8MgTlFV9q3gIDyY98+BgEI8T3ly6XKETdq9gMMak7yEVDV4y7Bl4KKxHEyoGa9QyNJ1H3WZuXHW0zZLosgZEs5CuKs7r1CMuzJGm1yy6+V7AbIrN82awB4zhOD9IO8hCQxtkMi1czFsuDZEZWogKwtFxz3OndBcz8TstCrz7g0+PnT0YISAMXtyJbvhIswFC8rsfPhwLrvMmKrtzgjFI4g/unhDGvJ56OpaFTNiU1fZAcgvFkrJiA5YgvIcD+Dc+4Lr9ZRbf7YWsPbwJH5RCSEDWt5DqxVf36NLG4XYONwjcNrMj79h1Lg40p4w0nxS9gkHUbFWs3Wc+5ySigdFIS+fqvAZBT/L8qELsJojVvUyOE3w/hN2EStHcF9tN7i4nLO8jsDmSIHckKuZWxm3EHe63cEYwptiYXEOqM55Wkstgc0CoHjjf6u0WccRoU4DSrw4HMmjWFdI2lO3icOX2mBcDzSeLyEVYncAiUyFlklkV4DHUb0As53s3wNFZKIE2Oe3lCEaeVX8ZTlfcv06XikmiuyjznUNT/ZyBIR+64srM4Z6MnauYYc/eVVMQEHrQkKIkXCbcsJWebWqS+OV+dx7HOSThLKjawR5Zdjipkm6duOQUzhy2V+XhgXn01u2cTVzbbzgkIYGXSaeHEj2IEZkm/hpl2vmOS+OhU3A2penhfNwjPlDxaOVDwKLer5Foigq+Uf6mtgWRkdS6Z/jcAtEw4jyio4zuueSSCewZlLz1OAtKipEmWLNbajvGpYOjZKGJE7vvK3zUS/lUkODWQYfsAQrXAFHC3XcP2sHfQ4qM1SwvcWehmsl0i82l8nR1WVzEUK+9CcrWKT5eBOQOCJV6jdeHf/Y6tz3ks0/BKsy2ccFDKjVfmAA+WxsTKZGv+Oa5XqrioWZ8gV7FoW/Atb0HQ6HppoFxCcZatxUV2ujeCwzSq8Yqmu35rpMYwNdlp0RciJyrOsio3CJh93iGES+CRlmIbJi+TPh0QJnVWmqyzomgGnUpch8kFwb72z4Brks5UpV8ZWmiwc4kdqfdsonV9iHu7wjhqO95S5ePyEVQhxuKHNbSTlQTF5QJz1QnbeHM3wPzyuMbwCIFlonN6Mdwd8jIDaFQjIhnUt/WRcyb+BKdSSUm8uJxRsCF4VMZmY0yazmbFXWyGoh8WjHdXfHOgJOTgkZlyJwP+PmkmeRxZUUvVBG6Jum8OwuXSCn9/MLQoTcpVeag/riXJBFvr/nSgTxN3LbaTaxKEbk1QGsLcJqmtkSMoFqHPotmOnUTD0nhxcuZalsWJ/cvNsiORm/zE8cjKo5SuK6YjKrfEYhCqTA5wVxxigrKi2D3sJWbikn0pIQWQUqTd1G22xmm5OC4TO1Wxfb9Oh3C2+wSK32UU+VmGmqBWReC68llf+uLtCjjAEr6aKrNfOfmC6zJlEKq1h3Ol4wD2T5P2zLIo90eN6G+Wf58OxsSxg4XPvIXrkOA6srEC4hiGL7moXTbF2LkHce4jsr5RFxhRmfiWL1mtJIdqj2CypyoH5QztDKohbBVu44EL6s3QHaKWz0sV2q4HEIkPqweMDQR4dpwEcmoeTOx2o0L8FwOnikkUPPY8ttFx/sSh8VAIBtcyEg+rAGEf/hCrmV6OleiylSARMSO6YsHz7BjdC8HaMyQIfqxyLAL6hl9PM1ayA6g3rrOJQhZlLHQGRPEq0UcLQfir4N3t2YktNFTdOGhGplYVSUg+kzPMC8lG24xYS3Aj5ohCkrxLMQ2AgUjEakccaRs1xmQ0kmxYnH3AvG0FmJOeNVZPLl0ubjSY7IpUWE4T76eAURBTWfPZ+Ye0/0UIh41GVo4cj4cFZUhNzLJu7LKXStGtymzU83PQZfpAzLugkk3F6i8nHSXwDk4K1iXvQPivoXThEAYYlCmAmfoaCTv24J0jdbpVilhm3UFpruZ9ocbdXDNJdZUqV3qCiFP9oPPex1/yFPv4WpGVFU0lsaxZIJTqO8VcqdaN7+jir02NbRgABxJ1At4LKJ0gGS0pY251Yja0mixTQz/3uS9od/l9eaQM9smdx0jbAVPTv2xoc3d6Hhy9m8niMWrwQg6UEYeV07sbdlJy0ssFIlPDuKQAM1eSOOEHvDrI0UsmJE3PrNQvzJhVYb0Xj/cWxAZUK8VfJugHApeZOpsjf5WKSf3lCRalyzQMGkme55oO5X1yZY1GOILSVD3kCyvMZhBYHEIinrP4hgLinR6ml2R3wjT3evj6BociJQQaqkXQIyjjg1h0sj0UOLzGdCsEpwx/SR7cRuyDyshYaZGTSA3q6hNO7qxLUzMvXUE8XTWO2RvhtBZogX9Vuyr6GmD5N40N+TqpQyCvXyGMllUFidbwwHG7rXQea2hK8kC4GQQnI0LedM4PWLycqawvfjyJwATxoU4T201pOPsI+x2nwDdRNG8oBsuI52UslHxcTqelE55rLd87W/3uklOo+3cMS6o5VNj8IuMnPPh8rhm9rVMNZzvaRNAb/fwyDfX2hsYYPEFt7fm6jDOyON8Yzo1B0jaH1COJfHGOrWUYnW8f+9RHC1TjJhUkqI8+KENIlg+AAaIx7Sdnc6pLTe5pqZoUUwzbPHFhY/ClW0lOqRQ0XwksCCPVk1LbWYe4Lt9oLwF5fwu1W96i0VDvE6XB3zwANhg79dqoY1BzvwK2GSvk6nZ7xGyH4TU7qJsM8V5AA/BAHICox/vknZlDpc9JfdliUjuaYmc5rZWoXyploppZed43MooUZqHC51uecfMBwzebP8KT/eqlux7XGP8laukUpEB2wPCO2jNXCjwoYyeL904L/a0pldEiWziblwdKQFPjbC4d17l78ju6prQcI/Z4qEcuMmPe3el8MMxvLA3N0RkdyLOjLjuCZLRNLh51IxuMLbbHIxnBxureRI1wfCUYwGVjn7gLoJmg5AUUMi6JxXIqipXflXzBtrn02hSD6w5MOlM2V1E6IZ2I1NatnECNXWE+otzhPYqzCGowNEGDdUnyVhZDijbKr+23AivAHKZCYe/RQ/kigrVYhAXoOR9p0BEsuNhQiKJmRIEBRBoqmmKPAtcdUtPYYjwQZ+0KX0A/FYuBnRWixytQjyAAKrgjIUIFfBhXRzfJrsZu65GOBoeCAvkXguZ7GYIKAmn6f4mGk75UYYh0NDVqLfBqM7cwlImc0+89u1VlgY65458QA57kgSQyDEXeiCIzUOrEsAWMIfUr8pi1NsbUURWTAaFg8g3vJq1ac8p8UZfie62KaBEX2JGPpmUwukWQ1+dkjLL2dvC4WrGpGzUhalHQMIObuW4k3EGBjobK+J8AcIxKR6wPUraWhjpTKnFvBQKim0TKWhCBIJgdsTC41XLNJfGMzjcTKPLxNq2uHMzZW1xRtTK86C0q6HQdvFQ6M781u/VyaQe6xEcRMAnLXGL4VRmCYioQKjPRr1/3PbcrMsInssntNOvIRXsiQLHgei1dyqemMOoKkvcx/WbsKFbudeK0am9Xg720RoqAb2yjwXCbuOl2C4HuhKphZXroOeIvfjlDmGDl2ggRjyD5vleoYcIHnI45siLb6jHlOoilbd7lTg23Z5vCXxBs2ljlXvugxWnTmFiB+jQmF7YjkgrSkBw0oHHweB8x791snG123jPlNftWueYa+qudqCOC2wvB7Lxa2+8GD20x8ZIV0rBEjB4JeaVpdHVthYyR6i9ooKgJiwR8zwv8T49gu6a65VAbmw5o7zuJPN9grhVpUuhlNXeKwUzimWm6L/J24LSrIn3eL5/6Je75xfeFiSnfoZ2AURO0XrOHFvNPUbExEotfYvIYpO+UrNivA7E4qmbhg/TubeJ87whPA/MvB9O59KBSMi1xSmy9sVcac61wMdH9IiCEw29qvBy//I8GIVJqxzIX2sVCbmnbFLRZonjX3tSB8RybC/wLiK5vOj90rV5TmYOrfPgWdIUCOZ41YD9B2RUIzzvmY9iGmdJM6REA0z39Rlw0Q35EQJn1doLCal0YcUuecUKldAwcxnmbcuQB00/F0HOz56x6J4A8pbZwA4kd6ZN906BMibLD6ouL24tkUz2Mu6oGign8rSpFMtZWemrahav+ijtN+cSk05Pl19ZgXoakR4dC23dytxCBt08K1ADd8tcJS8u+wYc8N7UTohFnfBTBjaCMVecc4iITVaOZptDCy2c9BpssFkIjrUDrQO4nbxwYLKjN+75ndfha4gEwkdYbKG/ELKs7LuDNegv1wRIaSk3IAM0ZWPbZ7+JqwSZlaMHoLOlmVtxoJvLmWOJi2NxiKRzq7wVswMZiGtJq2MZgMSmmQyppczubTZukypnvelp6uQO4uhGIp7oNLKWh7PHOhemayY3VtfapW0K4Orctnt4IevBJunGLtN4/hvinh1yqCxwsJPv+rC7/EqBXD3MXD3NJUhZpUqE5MrNHZ2CZTZYpN1PxJOcOxYyebX88JNmH4/P3DzM5G0fO3cWNzdmN0/28ZV9TrsciM8lwUylrdgkVgHknIJdPdl2OflN54Aba1Y3y02lfJcpONDN4kuRoXfd971Vmeu1Lp/ftr3P8Zw7G7XbTs4kSwKkPNllm9U+FrDfX6QtLW66ueutFq6w20c4p7seyy6n2MdMb7vd3Jzf56LAElvsNi62XY6mGjynG8YUnlKAKXcfVUSDWv44X++rD/N+49GzY5eDvyeI1yqcXfBjY308dvzeWK66d6D3XcJP16rdfAjd9zzH8JT0x2PH1z4Jdbo+OwSVmfuwWwYZivrW8tGx6nr3/eRFzxfVmOQbY2HGH8YW/qPzq4Usu7/ElBP3ZUz6vflprvqHsWb3I5pKFfaP+/XXPiJFP8BdhgA+39iVa8vAtZbbj9v94375+3qV2q6XrnG77+mubhqgvuvF06+2OO2WpLJ57y+6+mufd+8+efOTN68c659+a3r+w8wTMzlMfpWN7ynyTyDkt779ESRkFn/6hFT+6Z9+5z3BdD/7Omj6j7OrPwCqP0v+gDj9UVTmKyHzi3/4X+/50i+g7f/79//jBTH9TXT0S6MnYvo97N0bhrnpw3dfV/EbIOwX4X9Ay/4Aln6PqX+Feb5H/DZtVLdJ+4M+8kLp9cmnn/tZ7fXr+8sffsC7DuPeqPr0zU/ffBjq8ydL86d/MNI+kSdV+dPP3wt6+0Hx4Yc//nD6k7dx01fe+MNPXkV98nYfMM6SH37ulWUzG7U3jeluhSzwxijUXgQ/UdHRT3/6gp59b4lP3ptmbEavfAd89jx/TuSJyt41e6LO1ZfLT9+8HYqsfQe8TaMnXDyav/1koBPUE43+KQpCT7Q8sCs11a9PtWjfIG+3qG+Gd8CH6Y7hN4HO3/r2nGZl9OnLDnyPU/78xfBvw6aOPhjnVasXK79uvOfDN/5+XXzrVf3Du5de76nPH9s/3/06nPyVK/+E33736+jil6GOIIAQKI69OXz321JGf/ez30c0/56c97j2p3XefP5s433FVX7efPv11t/P3nz2vPn9d94T7+x9tttlzOp9WV4n/rW+u02/X3+j89P6Pxh2274+2N30BU7/An/29jV481l9eD/2i1r1u3fvnqvzef3UPP70pf/uxf366fLuR99Z3rz5/GWNDoc/VGWX+e4FeSzW46dj+IG7/arAC3AahJC3IIy9efOWePPZe1KyPFX+vkzZoHnxs2eURE/L1W++9739+KN9i3zy21/80xf/+F+/InHvWu2Pvve9HwNvEeInX4ND75J+DKLYT968edlWP/DC8OOKvMCr33xFAgc+efMk0n7r2y9b9sWiQZSVTzHHpzH+1X7YZ/k1LvWLDX70Dvre977z7LP/eir0yRON7pU/GL3+k7ef7GuQ1dGHiw8nbQJi70+fHuN7Q/SDZHs+eOn7/Vc3et4Ym6YcXk/7qIz2hu+vfC8oon1+77uFP1i9F9J4Vu3OP+wnX8HlP/nJV4v3apTUGz7dV/HtJ//v1//4xa/+42/+81/tUfFp1i8D7XfG3svqrE6+ESE/PPhAif7tf/k3u298xZf++uX/Lx7/8ue/+cXf/ebP/ttr06dLgdC3j8/DF//0s9/+xZ+9KvXb//MfvvjZf//k8OlXYn/363/7nhv9i1/95s9/+btf//xJd/7lX33xs7957o+/+NUXf/3nv/nLv//dr//drs4LkvuFv/z5N0P9V/Dlj+n5OpMv/vp//vPf/c0u5J//9n/vo37xt//wgRn9r19R5r/5y19/8et//8V/+vlrbPhyXk+o9JdU5q/Fzm+8O17fad+kTX9Fcv7yhfdEOv/JcQj6rB1/9CfHdKzKH33rXwBtEf1DeBwHAA=='

document.addEventListener('click',async event=>{
 const b=event.target.closest('[data-custody]')
 if(!b||b.disabled||!$('custodyState'))return
 const area=$('custodyState')
 b.disabled=true
 try{
  const action=b.dataset.custody
  const r=await fetch('/api/v1/custody-approval',{method:'POST',cache:'no-store',
   headers:{Authorization:'Bearer '+key,'Content-Type':'application/json'},
   body:JSON.stringify(action?{action,digest:b.dataset.digest}:{})})
  if(!r.ok)throw Error()
  const x=await r.json()
  const labels={missing:'等待四份独立加密公钥',ready:'等待工程师送审',pending:'等待复核员核对',approved:'公钥清单已批准'}
  area.replaceChildren(document.createTextNode(labels[x.state]))
  if(!x.keys)return
  if(x.initialized)area.textContent="已初始化 · 接收人清单只读"
  for(const [seat,fp] of Object.entries(x.keys)){
   const line=document.createElement('p')
   line.style.overflowWrap='anywhere'
   line.textContent=(seat==='admin'?'初始令牌':'保管员 '+seat)+'　'+fp
   area.append(line)
  }
  function add(id,title){
   const button=document.createElement('button')
   button.textContent=title
   button.dataset.custody=id
   button.dataset.digest=x.digest
   area.append(button)
  }
  if(x.initialized)return
  if(model.role==='engineer'&&x.state==='ready')add('submit','提交公钥清单')
  if(model.role==='reviewer'&&x.state==='pending')add('approve','已独立核对指纹，批准清单')
  if(model.role==='reviewer'&&['approved','pending'].includes(x.state))add('cancel','撤销清单')
 }catch{area.textContent='请求被拒绝，请刷新清单或重新登录。'}
 finally{b.disabled=false}
})
let seatKey='',seatTimer
function lockSeat(){
 clearTimeout(seatTimer)
 seatKey=''
 if($('seatArea'))$('seatArea').innerHTML=seatLogin()
}
function seatLogin(){
 return '<div class="space"><h2>保管席独立核验</h2>'+badge('未核验',false)+'</div>'+
 '<p>业务身份仅可查看节点状态。请使用保管席专属 FreeOTP，核验后可操作 5 分钟。</p>'+
 '<div class="seatFields"><label>保管席<select id="seatName"><option value="A">保管席 A</option><option value="B">保管席 B</option></select></label>'+
 '<label>FreeOTP 动态码<input id="seatCode" type="password" inputmode="numeric" maxlength="6" autocomplete="off" placeholder="6 位动态码"></label>'+
 '<button class="primary" data-seat="login">核验身份</button></div><small role="alert" id="seatError"></small>'
}
function seatPanel(d){
 const action=(op,label)=>'<button data-seat="'+op+'" data-id="'+esc(d.id)+'" class="primary">'+label+'</button>'
 const ready=d.audit&&d.health.initialized&&!d.health.sealed&&!d.health.standby
 const events={request:'发起安全检查',confirm:'完成复核',cancel:'取消申请'}
 return '<div class="space"><h2>保管席 '+esc(d.seat)+' · 安全检查</h2><div class="row"><button data-seat="state">刷新检查</button><button data-seat="logout">退出保管席</button></div></div>'+
 '<div class="seatReview"><div><b>'+(d.id?(d.other?'请核对另一席的申请':'待另一席位复核'):'当前无待复核申请')+'</b><p>'+
 (d.audit?'审计文件检查通过':'审计文件异常')+' · '+(ready?'节点正常':'节点状态异常')+(d.id?' · 截止 '+new Date(d.expires*1000).toLocaleTimeString('zh-CN',{hour12:false}):' · 申请后 120 秒内由另一席复核')+'</p></div>'+
 (!d.id?action('request','发起安全检查'):d.other?(ready?action('confirm','确认复核'):'暂不可复核'):action('cancel','取消申请'))+'</div>'+
 '<small>仅检查节点状态与审计文件属性，不签发令牌。核验剩余 '+d.remaining+' 秒（查询时）。</small><h3>最近保管记录</h3>'+
 d.events.map(([ts,seat,event])=>'<div class="entry"><span>保管席 '+esc(seat)+'　'+esc(events[event]||event)+'</span><small>'+new Date(ts*1000).toLocaleString('zh-CN',{hour12:false})+'</small></div>').join('')+'<small role="alert" id="seatError"></small>'
}
document.addEventListener('click',async e=>{
 const btn=e.target.closest('[data-seat]'),area=$('seatArea')
 if(!btn||!area||area.inert)return
 const op=btn.dataset.seat,owner=key
 const body={op}
 if(op==='login'){
  body.seat=$('seatName').value
  body.otp=$('seatCode').value
  $('seatCode').value=''
 }
 if(btn.dataset.id)body.id=btn.dataset.id
 area.inert=true
 try{
  const send=data=>fetch('/api/v1/desk',{method:'POST',cache:'no-store',headers:{Authorization:'Bearer '+owner,'Content-Type':'application/json','X-Portal-Expected-Role':model.role,...(seatKey?{'X-Desk':seatKey}:{})},body:JSON.stringify(data)})
  let res=await send(body)
  if(!area.isConnected||owner!==key)return
  if(op==='logout')return lockSeat()
  if(op==='login'&&res.ok){
   const grant=await res.json()
   if(!area.isConnected||owner!==key)return
   seatKey=grant.token
   res=await send({op:'state'})
  }
  if(!res.ok)throw Error()
  const d=await res.json()
  if(!area.isConnected||owner!==key)return
  area.innerHTML=seatPanel(d)
  clearTimeout(seatTimer)
  seatTimer=setTimeout(lockSeat,d.remaining*1000)
 }catch{
  if(area.isConnected&&owner===key){
   lockSeat()
   $('seatError').textContent='核验失败或状态已变化，请使用新的保管席动态码重新核验。'
  }
 }finally{area.inert=false}
})
function baoDesk(){
 return '<section class="panel"><div class="space"><h2>OpenBao · 安全保管工作台</h2>'+badge(roles[model.role]+' · 只读',false)+'</div>'+
 '<div id="baoHealth" role="status">正在核对节点状态…</div>'+
 '<p>Lite 单节点 · 解封与恢复仍由保管人线下执行。</p></section>'+
 '<section class="panel" id="seatArea">'+seatLogin()+'</section>'+
 '<section class="panel"><h2>接收人清单</h2><p>初始化后仅可核对指纹。审批窗口到期不影响解封状态。</p>'+
 '<button data-custody="">核对接收人</button><div id="custodyState" role="status"></div></section>'
}
async function readBao(signal){
 const el=$('baoHealth')
 if(!el)return false
 try{
  const response=await fetch('/api/v1/custody-status',{method:'POST',cache:'no-store',signal,
    headers:{Authorization:'Bearer '+key,'X-Portal-Expected-Role':model.role,'Content-Type':'application/json'},body:'{}'})
  if(!response.ok)throw Error()
  const d=await response.json()
  if(!el.isConnected||signal.aborted)return false
  const active=d.initialized&&!d.sealed&&!d.standby
  el.innerHTML='<div class="space"><h2>'+(!d.initialized?'未初始化':d.sealed?'已封存':active?'已解封 · Active':'已解封 · 备用')+'</h2>'+
    badge(d.initialized?'已初始化':'未初始化',active)+'</div>'+
    (d.initialized?'<p>解封门限　'+d.n+' 份取 '+d.t+(d.sealed?'　已提交 '+d.progress+' 份':'　无需再次解封')+'</p>':'')+
    '<small>节点采样时间　'+new Date(d.observed*1000).toLocaleString('zh-CN',{hour12:false})+'</small>'
 }catch(e){
  if(!signal.aborted)el.textContent='状态未知 · 采样过期、节点不可达或登录已失效。请勿重复初始化。'
  throw e
 }
}
function security(){
 const v=model.security
 if(!v)return '<p>当前身份不支持此功能。</p>'
 const stamp=t=>new Date(t*1000).toLocaleString('zh-CN',{hour12:false})
 return '<div class="authBox"><section class="panel"><div class=space><h2>FreeOTP 动态码</h2>'+
 badge(v.bound?'已绑定':'未绑定',!!v.bound)+'</div><p>north　/　'+roles[model.role]+'　·　'+(v.manage?'应急令牌登录':'动态码登录')+'</p>'+
 '<div class=authNote>每个角色独立绑定。仅用于离线教学，同一人使用两个角色不能证明独立审批。</div>'+
 (v.locked?'<p class=issue>动态码暂时锁定，刷新时剩余 '+v.locked+' 秒。</p>':'')+
 (v.bound?'<p>绑定时间　'+stamp(v.bound)+'</p>':'')+
 (v.manage?'':'<h2>OpenBao</h2><button data-tab="baoDesk">安全保管工作台 →</button><p>可核对公钥指纹或进入保管席核验。送审后 15 分钟内有效，批准不会自动初始化。</p><button data-custody="">核对接收人</button><div id="custodyState" role="status"></div>')+
 '<div id="bindArea">'+(v.manage?'<button class=primary data-auth=start>'+(v.bound?'更换设备':'生成绑定二维码')+'</button> '+
 (v.bound?'<button data-auth=remove>解除绑定</button>':''):'<p>如需更换手机或解绑，请退出后使用本角色的应急令牌登录。</p>')+
 '</div><p id="bindResult" role="alert"></p></section><section class="panel"><h2>最近安全记录</h2><p>仅显示当前角色最近 20 条记录</p>'+
 v.events.map(([at,name])=>'<div class="space authEvent"><b>'+esc(name)+'</b><small>'+stamp(at)+'</small></div>').join('')+'</section></div>'
}
function showPairing(rows){
 const area=$('bindArea')
 area.innerHTML='<div class=pair><canvas id=pairQR aria-label="仅供本人扫描的 FreeOTP 绑定二维码"></canvas><div><b>AEVP · north-'+model.role+'</b><p>在 FreeOTP 中添加账号，扫描左侧二维码。请勿截图或转发。</p><small id=pairTime></small></div></div>'+
 '<label>输入 FreeOTP 显示的验证码<input id=bindCode class=sixCode autocomplete=off inputmode=numeric maxlength=6 placeholder="000000"></label>'+
 '<button class=primary data-auth=confirm>验证并绑定</button> <button data-auth=cancel>取消</button>'
 const el=$('pairQR'),ctx=el.getContext('2d'),n=rows.length+8
 el.width=el.height=n*5
 ctx.fillStyle='white';ctx.fillRect(0,0,n*5,n*5);ctx.fillStyle='#102438'
 rows.forEach((row,y)=>[...row].forEach((cell,x)=>{if(cell==='1')ctx.fillRect((x+4)*5,(y+4)*5,5,5)}))
 const end=performance.now()+300000
 clearInterval(qrTimer)
 function tick(){
   if(!area.isConnected||!el.isConnected)return clearInterval(qrTimer)
   const left=Math.ceil((end-performance.now())/1000)
   if(left<=0){
     clearInterval(qrTimer)
     area.innerHTML='<p>二维码已过期</p><button data-auth=start>重新生成</button>'
   }else $('pairTime').textContent='剩余 '+left+' 秒 · 验证后生效'
 }
 tick();qrTimer=setInterval(tick,1000)
}
let pairing=false
document.addEventListener('click',async e=>{
 const action=e.target.closest('[data-auth]')?.dataset.auth
 if(!action||pairing||busy||tab!=='security'||!model?.security?.manage)return
 if(action==='remove'&&!confirm('解除本角色的 FreeOTP 绑定并退出其他会话？请先确保可获取应急令牌。'))return
 const body={action},area=$('bindArea'),result=$('bindResult')
 if(action==='confirm'){
   body.code=$('bindCode').value.trim()
   $('bindCode').value=''
   if(!/^[0-9]{6}$/.test(body.code))return result.textContent='请输入 6 位数字。'
 }
 pairing=true
 try{
   const r=await fetch('/api/v1/otp',{method:'POST',cache:'no-store',headers:{Authorization:'Bearer '+key,'Content-Type':'application/json'},body:JSON.stringify(body)})
   const data=await r.json()
   if(!area.isConnected)return
   if(!r.ok){
     result.textContent=r.status===429?'暂时锁定，请在 '+data.wait+' 秒后重试。':r.status===410?'二维码已失效，请取消后重新生成。':data.error==='session'?'登录已过期，请重新登录。':'验证失败，请核对角色和验证码。'
     return
   }
   result.textContent=''
   if(action==='start')return showPairing(data.qr)
   area.replaceChildren()
   await request()
   if(action==='confirm')notify('绑定成功。下次登录请使用下一组新验证码。')
   if(action==='remove')notify('已解除绑定，其他会话已退出。')
 }catch{result.textContent='操作未确认，请刷新核对。'}
 finally{pairing=false}
})

// Reviewer workspace. Engineering navigation and page renderers stay separate.
function reviewMenu(){
 return [
 ['管理工作台',['overview','管理总览','box'],['inbox','待我审批','check'],['decisions','审批历史','clock']],
 ['审批与授权',['cloudPage','云环境管理','cloud'],['planning','授权与预算','guard'],['platform','平台计划','hub'],['media','介质审批','disk'],['management','环境复核','server']],
 ['资源与成本',...(model.planning.diskGuard?[['diskGuard','磁盘容量','disk']]:[]),['capacity','容量与成本','disk'],['fleet','双云资源','cloud'],['clusters','集群身份','server']],
 ['风险与保障',['risks','异常与风险','guard'],['backups','备份与恢复','disk']],
 ['审计与报告',['installState','安装状态','disk'],['automation','自动化审计','code'],['queue','任务审计','clock'],['multi','应用复核','box'],['jobs','发布追溯','net'],['reports','工程验收','check']],
 ...(model.security?[['个人设置',['security','身份安全','guard'],...(model.security.manage?[]:[['baoDesk','安全保管','guard']])]]:[])]
}
function reviewNav(){
 return '<div class="brand">'+icon('guard',32)+'<div><b>AEVP</b><small>REVIEW</small></div></div><nav>'+
 reviewMenu().map(([name,...links])=>'<div class="cap">'+name+'</div>'+links.map(([id,label,path])=>
 '<button class="'+(tab===id?'on':'')+'" data-tab="'+id+'">'+icon(path)+label+(id==='inbox'?'　'+reviewCases().length:'')+'</button>').join('')).join('')+'</nav>'
}
const reviewDate=t=>t?new Date(typeof t==='number'?t*1000:t).toLocaleString('zh-CN',{hour12:false}):'时间未记录'
function reviewCases(){
 const rows=[],p=model.planning,r=model.repository,a=model.platform.plan
 const push=(name,ref,summary,risk,details,yes,no,data,meta={},label='批准')=>{
   const item=model.reviewIndex.open[ref]||meta
   rows.push({name,ref,summary,risk,details,yes,no,data,item,label})
 }
 for(const x of p.reviews.filter(x=>x.current&&!x.job&&x.state==='Pending')){
   const m=x.manifest,d=m.result.deployment,fee=m.result.monthlyFen
   const scope=d?d.items.map(i=>i.name):Object.keys(m.identities)
   const left=p.budget.monthlyFen-p.reserved.monthlyFen-fee
   push(d?'集群安装':'安装预检',x.digest,scope.join(' / ')+' · '+cost(fee),
    '720 小时峰值估算，扣除后余额 '+cost(left)+'。批准后仍需工程师确认。到期 '+reviewDate(x.expires),
    (d?projectionView(d):'')+'<details><summary>冻结清单与授权版本</summary><pre>'+esc(JSON.stringify(m,null,2))+'</pre></details>',
    'approve-install','reject-install',{digest:x.digest},{author:x.author,at:x.submitted,self:x.self})
 }
 if(r.proposal){
   const diff=Object.keys(r.targets).filter(k=>r.targets[k]!==r.proposed[k]).map(k=>k+'　'+r.targets[k]+' → '+r.proposed[k])
   push('应用副本变更',r.proposal,diff.join('　 /　 '),'批准会合并到项目主分支。开启自动同步的在线目标可能随即发布，回退需重新送审。',
    '<details><summary>查看 Git 差异</summary><pre>'+esc(r.diff)+'</pre></details>','approve','reject',{head:r.head,proposal:r.proposal},{},'批准并合并')
 }
 if(a?.phase==='AwaitingApproval')push('平台集成',a.digest,Object.values(a.selection).map(x=>x.provider).join(' / '),
   '批准后由工程师初始化。重新发现组件会替换本计划。','<details><summary>组件策略与检查结果</summary><pre>'+esc(JSON.stringify(a,null,2))+'</pre></details>',
   'accept-plan','reject-plan',{digest:a.digest})
 for(const b of model.backups.filter(b=>b.state==='Requested'))push('备份恢复验证',b.id,'备份 '+b.id.slice(0,12)+' · '+reviewDate(b.created),
   '在隔离数据库验证备份，保留当前业务库。','<p>SHA-256　'+esc(b.sha256)+'</p>','verify-restore','reject-restore',{id:b.id},{at:b.requested},'批准并验证')
 const batch=mvPlan()
 if(batch?.state==='待复核')push('批量发布','B'+batch.id,Object.keys(batch.items).join(' / '),'批准后由工程师推进发布。',Object.entries(batch.items).map(([k,x])=>'<p>'+esc(k)+'　'+esc(x.old)+' → '+esc(x.version)+'</p>').join(''),'multi','multi',{revision:model.multi.revision},{author:batch.owner})
 for(const x of cloudPending())rows.unshift({name:x.status==='pending'?'云环境注册':'云环境注销',ref:'cloud-'+x.slug,summary:x.name+' · '+x.region,item:{at:x.events[0]?.[1]},cloud:x})
 return rows
}
function openCase(i){
 const row=reviewCases()[i]
 if(row?.cloud)return cloudClick({dataset:{cloud:'open',slug:row.cloud.slug}})
 if(!row)return
 const dlg=document.createElement('dialog')
 dlg.className='reviewDialog'
 const {item,name,summary,risk,details,ref,label}=row
 dlg.innerHTML='<div class="space"><b>审批详情　/　'+esc(model.account)+'</b><button data-close>关闭</button></div><h1>'+name+'</h1><h2>'+esc(summary)+'</h2><p>申请人　'+esc(item.author?.slice(0,12)||'历史未记录')+'　 ·　'+esc(reviewDate(item.at))+'</p><small>编号　'+esc(ref)+'</small><div class="rvWarning">'+esc(risk)+'</div>'+details+
 (item.self?'<p>本人提交，请由其他复核员处理。</p>':'<label>审批意见（选填）<textarea maxlength="200" rows="2" placeholder="填写依据或需要修改的内容"></textarea></label><div class="row"><button data-no>驳回</button><button data-yes class="primary">'+label+'</button></div>')
 $('console').append(dlg)
 dlg.onclose=()=>dlg.remove()
 dlg.onclick=e=>{
   e.stopPropagation()
   const b=e.target.closest('button')
   if(!b||busy)return
   if(b.hasAttribute('data-close'))return dlg.close()
   const yes=b.hasAttribute('data-yes'),opinion=dlg.querySelector('textarea').value.trim().replace(/\s+/g,' ')
   const data={...row.data,opinion}
   if(row.yes==='multi')data.op=yes?'approve':'reject'
   dlg.close()
   request(yes?row.yes:row.no,data,'decisions')
 }
 dlg.showModal()
}
function reviewInbox(short=false){
 const rows=reviewCases()
 return '<section class="panel rvPanel"><div class="space"><h2>待我审批　'+rows.length+'</h2>'+(short?'<button data-tab="inbox">查看全部 →</button>':'')+'</div>'+
 rows.slice(0,short?4:rows.length).map((x,i)=>'<div class="rvLine"><div><b>'+x.name+'</b><p>'+esc(x.summary)+'</p><small>'+esc(reviewDate(x.item.at))+'</small></div><button data-case="'+i+'" data-ref="'+esc(x.ref)+'">复核 →</button></div>').join('')+
 (!rows.length?'<p>当前没有待复核的计划或恢复申请。</p>':'')+
 '<div class="row rvLinks"><button data-tab="media">介质审批</button><button data-tab="management">环境复核</button><button data-tab="backups">保管与退役</button></div></section>'
}
function reviewHistory(limit=100){
 const names={git:'应用副本变更',platform:'平台集成',restore:'备份恢复验证',install:'安装计划',multi:'批量发布'}
 return '<section class="panel rvPanel"><h2>最近审批记录</h2><p>本项目工作台最近 100 条决策，历史冻结计划见授权与预算。</p>'+
 (model.reviewIndex.history.slice(0,limit).map(x=>'<div class="rvLine"><div><b>'+names[x.kind]+'　'+esc(x.ref.slice(0,12))+'</b><p>'+esc(x.opinion||'未填写意见')+'</p><small>'+esc(reviewDate(x.at))+' · 复核员 '+esc(x.reviewer)+'</small></div>'+badge(x.action.startsWith('reject')?'已驳回':'已批准',!x.action.startsWith('reject'))+'</div>').join('')||'<p>暂无新的审批记录。</p>')+'</section>'
}
function reviewRisks(){
 const p=model.planning,rows=readTopology(model.demoFleet,false).flatMap(h=>h.rows),issues=[]
 for(const x of model.reviewAlerts?.issues||[])issues.push([x.name,'重大告警 · '+esc(x.phase),''])
 if(!p.inventory?.fresh)issues.push(['库存待更新','请工程师采集有效库存','planning'])
 if(!p.budget.version)issues.push(['预算待设置','尚无项目预算版本','planning'])
 for(const x of rows.filter(x=>x.state===1||x.state===2))issues.push([x.name,x.state===2?'样例数据已过期':'样例集群不可用','fleet'])
 for(const t of model.queue.filter(t=>t.phase==='Failed'))issues.push([t.target,'任务失败','queue'])
 for(const b of model.backups.filter(b=>b.state==='Failed'))issues.push([b.id.slice(0,12),'恢复验证失败','backups'])
 for(const r of p.references.filter(x=>x.state==='Expired'))issues.push([r.slot,'授权已过期','planning'])
 return issues
}
function reviewRiskPanel(){
 const rows=reviewRisks()
 const status=model.reviewAlerts?.status||'主机告警未接入'
 return '<section class="panel rvPanel"><h2>异常与风险　'+rows.length+'</h2><p>'+esc(status)+' · 含共享 Hub 样例</p>'+
 (rows.map(([title,desc,id])=>'<div class="rvLine"><div><b>'+esc(title)+'</b><p>'+desc+'</p></div>'+(id?'<button data-tab="'+id+'">查看</button>':badge('转工程师核查',false))+'</div>').join('')||'<p>当前检查范围未发现异常。</p>')+'</section>'
}
function reviewOverview(){
 const p=model.planning,b=p.budget,available=b.monthlyFen-p.reserved.monthlyFen
 const tile=(label,n,desc,id,path)=>'<button data-tab="'+id+'"><span>'+icon(path)+' '+label+'</span><strong>'+esc(n)+'</strong><small>'+desc+'</small></button>'
 return '<div class="rvTiles">'+tile('待我审批',reviewCases().length,'计划、发布与恢复','inbox','check')+
 tile('风险提示',reviewRisks().length,'含离线样例','risks','guard')+tile('已注册集群',model.registry.clusters.length,'项目登记记录','clusters','hub')+
 tile('可用预算',b.version?cost(available):'待设置',p.reserved.active+' 份活动计划','capacity','disk')+
 tile('恢复已验证',model.backups.filter(b=>b.state==='Verified').length+' / '+model.backups.length,'租户备份','backups','clock')+
 '</div><div class="rvGrid">'+reviewInbox(true)+reviewRiskPanel()+'</div><div class="rvGrid">'+reviewHistory(3)+
 '<section class="panel rvPanel"><h2>资源与授权</h2>'+p.references.filter(x=>x.slot.endsWith('/lab')).map(x=>'<div class="rvLine"><b>'+esc(x.slot)+'</b>'+badge(({Active:'有效',Missing:'未签发',Expired:'已过期'})[x.state]||x.state,x.state==='Active')+'</div>').join('')+'<button data-tab="planning">管理授权与预算 →</button></section></div>'
}
const deskPages={overview:reviewOverview,inbox:reviewInbox,decisions:reviewHistory,risks:reviewRiskPanel,capacity:()=>consumption()+reviewInstallations(true)}

// One scheduler per document. These controls govern display reads only.
const liveControls=new Set()
let downloadBar,livePainting=false
function resetLive(){
 for(const c of liveControls)c.cancel()
 liveControls.clear()
}
function liveBar(scope,label,seconds,read){
 const storage='portal.live.1.'+JSON.stringify([model.account,model.role,model.identity?.subjectHash,scope])
 let pref={}
 try{pref=JSON.parse(localStorage.getItem(storage))||{}}catch{}
 let delay=Number.isInteger(pref.delay)&&pref.delay>=5&&pref.delay<=3600?pref.delay:seconds||30
 let mode=['auto','paused','off'].includes(pref.mode)?pref.mode:seconds?'auto':'off'
 let next=Date.now()+delay*1000,errors=0,last='',running=false,revision=0,hint='',controller
 const bar=document.createElement('div')
 bar.className='liveBar';bar.dataset.live=scope
 const manual=!seconds
 if(manual)mode='off'
 const options=[...new Set([5,10,15,30,60,300,delay])].sort((a,b)=>a-b)
 bar.innerHTML=(manual?'':'<strong>'+esc(label)+'</strong><span role="status"></span><select aria-label="刷新间隔"><option value="0">关闭自动刷新</option>'+options.map(n=>'<option value="'+n+'">'+n+' 秒</option>').join('')+'</select><button data-toggle></button>')+
   '<button data-now>'+(manual?'↻ 刷新':'↻ 立即刷新')+'</button><small aria-live="polite"></small>'
 const find=s=>bar.querySelector(s),input=find('select')
 function paint(){
   bar.dataset.mode=mode
   if(!manual){
     input.value=mode==='off'?'0':String(delay)
     find('span').textContent=running?'更新中':mode==='off'?'手动':mode==='paused'?'已暂停':'自动刷新中'
     find('[data-toggle]').textContent=mode==='paused'?'继续':'暂停'
     find('[data-toggle]').hidden=mode==='off'
   }
   find('[data-now]').disabled=running
   find('small').textContent=hint||(last?'更新于 '+last:scope==='cloudPage'?'仅读取 Portal 记录，不发起云资源同步':'')
 }
 function save(){
   try{localStorage.setItem(storage,JSON.stringify({delay,mode}))}catch{}
   next=Date.now()+delay*1000
   paint()
 }
 async function run(){
   if(running||!liveControls.has(c))return
   const seq=revision
   controller=new AbortController()
   running=true;hint='';paint()
   try{
     const ok=await read(AbortSignal.any([controller.signal,AbortSignal.timeout(30000)]))
     if(seq!==revision)return
     if(ok===false)hint='保留操作现场，稍后再试'
     else last=new Date().toLocaleTimeString('zh-CN',{hour12:false})
     errors=0
   }catch{
     if(seq===revision){errors=Math.min(4,errors+1);hint=mode==='auto'?'更新失败，延迟重试':'更新失败，请重试'}
   }finally{
     running=false
     if(seq!==revision&&next===0&&mode==='auto')queueMicrotask(run)
     else next=Date.now()+delay*1000*2**errors
     paint()
   }
 }
 const c={cancel(){revision++;controller?.abort()},tick(){
   if(mode==='auto'&&!document.hidden&&!busy&&Date.now()>=next)run()
 }}
 liveControls.add(c)
 if(input)input.onchange=()=>{
   c.cancel();hint='';errors=0
   if(input.value==='0')mode='off'
   else{delay=Number(input.value);if(mode==='off')mode='auto'}
   input.blur();save()
 }
 bar.onclick=e=>{
   e.stopPropagation()
   const b=e.target.closest('button')
   if(!b)return
   if(b.hasAttribute('data-now'))return run()
   c.cancel();hint='';errors=0
   mode=mode==='auto'?'paused':'auto'
   save()
   if(mode==='auto'){if(running)next=0;else run()}
 }
 bar.onchange=e=>e.stopPropagation()
 paint()
 return bar
}
function liveTick(){for(const c of liveControls)c.tick()}
setInterval(liveTick,1000)
document.addEventListener('visibilitychange',liveTick)

// Preserve form values, disclosure state and independently managed component roots.
function patchLive(parent,html){
 const tpl=document.createElement('template')
 tpl.innerHTML=html
 function apply(a,b){
   if(a.isEqualNode(b))return
   if(a.nodeType!==b.nodeType||a.nodeName!==b.nodeName||a.id!==b.id){a.replaceWith(b);return}
   if(a.nodeType!==1){a.nodeValue=b.nodeValue;return}
   if(a.shadowRoot||a.matches('input,select,textarea,dialog[open],#opsVault,#dlControls,#rdHost,#mbHost,#vaultBody,#rcStats,#rcTabs,#rcBody,#rcZip'))return
   for(const name of a.getAttributeNames())if(!b.hasAttribute(name)&&name!=='open')a.removeAttribute(name)
   for(const {name,value} of b.attributes)if(name!=='open'&&a.getAttribute(name)!==value)a.setAttribute(name,value)
   children(a,b)
 }
 function children(a,b){
   const nodes=[...b.childNodes]
   nodes.forEach((n,i)=>a.childNodes[i]?apply(a.childNodes[i],n):a.append(n))
   while(a.childNodes.length>nodes.length)a.lastChild.remove()
 }
 children(parent,tpl.content)
}
function mountLive(){
 const area=$('liveContent'),page=tab
 const defaults={baoDesk:15,cloudPage:30,overview:30,health:30,queue:10,scanCenter:30,alertCenter:10,performanceCenter:15,
   automation:5,installState:5,backups:30,deploy:5,runs:5,media:15,inbox:30,risks:30,clusters:60}
 const block=()=>page==='cloudPage'&&ceId&&ceStep<=1||window.portalLists?.holding()||busy||!area.isConnected||page!==tab||document.querySelector('dialog[open],article input:focus,article textarea:focus,article #liveContent select:focus')||
   [...area.querySelectorAll('input[type=file]')].some(x=>x.files.length)||
   (page==='deploy'&&editing)||(page==='security'&&area.querySelector('input'))||
   (page==='multi'&&mvTab===2&&!!$('delivery-review')?.shadowRoot?.querySelector('dialog[open]'))
 const bar=liveBar(page,'数据刷新',defaults[page],async signal=>{
   if(block())return false
   if(page==='baoDesk')return readBao(signal)
   const host=[...area.querySelectorAll('[id]')].find(x=>x.liveRead)
   if(host?.shadowRoot?.querySelector('dialog[open],input:focus,textarea:focus,select:focus'))return false
   if(page==='backups'&&$('cuNotice'))return cuStep===1||cuStep===2?false:cuCall('list',signal)
   if(page==='backups'&&$('drBody')){
     if(drTransfer||vaultMode===3||mbTab===5||$('rdHost')?.querySelector('details[open]'))return false
     return drCall(null,{},signal)
   }
   if(!['automation','installState','performanceCenter','alertCenter','groups','snapshot'].includes(page)){
     const res=await fetch('/api/v1/live/'+page,{signal,cache:'no-store',headers:sso?{}:{Authorization:'Bearer '+key}})
     if(!res.ok)throw Error()
     const delta=await res.json()
     if(signal.aborted||block())return false
     Object.assign(model,delta)
     if(!['inbox','decisions','risks'].includes(page)){
       livePainting=true
       try{patchLive(area,pageContent())}finally{livePainting=false}
     }
     if(model.role==='reviewer'){
       const item=document.querySelector('aside [data-tab=inbox]')
       if(item?.lastChild?.nodeType===3)item.lastChild.textContent='待我审批　'+reviewCases().length
     }
   }
   if(host&&await host.liveRead(signal)===false)return false
   if(!signal.aborted&&!block())return window.portalLists?.refresh(signal)
 })
 const title=document.querySelector('#console article .title')
 title.after(bar)
 if(page==='baoDesk')bar.querySelector('[data-now]').click()
}
