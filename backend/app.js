'use strict'
let key='', model=null, tab='fleet', busy=false, timer
const $=id=>document.getElementById(id)
const esc=v=>String(v).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const tabs=labels
const roles={viewer:'观察员',engineer:'工程师',reviewer:'复核员'}
const states={Ready:'可申请',Requested:'待复核',Rejected:'已驳回',Verifying:'验证中',Verified:'已验证',Failed:'恢复失败'}
function notify(message){
  clearTimeout(timer)
  $('notice').textContent=message
  timer=setTimeout(()=>$('notice').textContent='',4500)
}
let sso=false,pendingLogout=false
$('authorize').onclick=()=>location.assign('/sso/start')
fetch('/auth-mode').then(r=>r.json()).then(mode=>{
  if(!mode.sso)return
  sso=true
  $('bearer').hidden=true
  $('sso').hidden=false
  request('workspace',undefined,undefined,true)
}).catch(()=>notify('无法读取登录模式。'))
async function logout(){
  if(sso){
    try {
      const response=await fetch('/api/logout',{method:'POST'})
      if(!response.ok)return notify('退出失败，请重试。')
    }catch{return notify('退出失败，请检查连接并重试。')}
  }
  clearLogin()
}
function clearLogin(){
  resetFleet()
  clearDeployment()
  model=null
  key=''
  tab='fleet'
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
    (w.gate.rehearsal?'<button class="primary" data-tab="deploy">集群部署 →</button>':'')+'</div></div>'+
    '<p>现场结论为 NOT_TESTED。ACM、GitOps 与 AAP 均可选。刷新数据会重新探测执行链路。</p></section>'
}

function overview(){
  const fields=[['Git 主分支',model.repository.head.slice(0,8)],['发布作业',model.jobs.length],
    ['备份数',model.backups.length],['等待恢复复核',model.backups.filter(b=>b.state==='Requested').length]]
  return welcome()+
    '<section class="panel space"><div><h2>部署 OpenShift 集群</h2><small>公有云与 Apsara · 六阶段离线演练</small></div><button class="primary" data-tab="deploy">进入部署中心 →</button></section>'+'<div class="panel numbers">'+fields.map(([k,v])=>'<div class="metric"><small>'+k+'</small><b>'+v+'</b></div>').join('')+
    '</div><div class="splitview"><section class="panel"><h2>近期作业事件</h2>'+
    (model.events.map(([e,p,t])=>'<div class="history"><b>'+esc(e)+' · '+esc(p)+'</b><small>'+esc(t)+'</small></div>').join('')||
    '<p>在「作业与发布」中选择目标，演练当前 Git 版本。</p>')+
    '</section><section class="panel"><h2>当前项目</h2><p>storefront · 阿里云公有云 / Apsara 专有云</p>'+
    '<p>在集成中心查看集群来源和交付能力。配置由本地 Git 复核，作业与元数据保存在 PostgreSQL。</p>'+
    '<div class="feedback">本地演练使用独立租户数据库和 Git 仓库。只读复核不会连接云端。实机结论为 NOT_TESTED。</div></section></div>'
}
function repository(){
  const r=model.repository
  const edit=model.permissions.includes('propose')&&!r.proposal
  return '<div class="panel"><div class="space"><h2>storefront / main</h2>'+badge(r.head.slice(0,12),true)+'</div>'+
    (r.proposal?'<h3>待复核 · '+r.proposal.slice(0,12)+'</h3><pre>'+esc(r.diff)+'</pre><div class="row">'+
      button('approve','批准并合并','',true)+button('reject','驳回提案')+'</div>':
      '<p>当前没有待复核的变更。</p>')+
    (edit?'<div class="entry"><label>两侧应用副本数 <select id="replicas">'+
      Array.from({length:10},(_,i)=>'<option '+(i===2?'selected':'')+'>'+(i+1)+'</option>').join('')+
      '</select></label><div class="row">'+button('propose','生成配置提案','',true)+
      (r.history.length>1?button('rollback','提议回退一版'):'')+'</div></div>':'')+
    '</div><div class="panel topgap"><h2>最近提交</h2>'+r.history.map(h=>'<div class="entry"><code>'+esc(h.slice(0,12))+'</code>'+esc(h.slice(41))+'</div>').join('')+'</div>'
}
function clusters(){
  const {profiles,clusters}=model.registry
  return '<section class="panel"><h2>原生集群注册</h2><p>从本租户的预置连接中选择。Kubernetes 只读取版本与 kube-system 身份，样例不连接集群。</p>'+
    (model.permissions.includes('register')?'<div class="entry"><label>连接别名 '+selectBox('cluster',profiles,profiles[0])+'</label>'+
      button('register','注册或复查','',true)+'</div>':'')+
    (clusters.map(c=>'<div class="entry"><div><b>'+esc(c.name)+'</b>　'+badge(c.source==='Fixture'?'离线样例':'只读 API',true)+
      '<small>'+esc(c.version)+' · UID '+esc(c.uid)+'</small><small>最近成功读取 · '+new Date(c.checked).toLocaleString()+'</small></div>'+
      button('review-cluster','加入检查队列',c.name)+'</div>').join('')||'<p>暂无已注册集群。</p>')+
    '<small>只用于身份检查，不会成为安装或发布目标。历史记录不代表当前健康状态。</small></section>'
}
function queue(){
  const labels={Queued:'排队中',Running:'执行中',Cancelling:'正在取消',Cancelled:'已取消',Failed:'失败',Succeeded:'完成'}
  return '<section class="panel"><div class="space"><h2>执行任务</h2>'+
    badge('活动 '+model.queue.filter(t=>['Running','Queued','Cancelling'].includes(t.phase)).length,true)+'</div>'+
    '<p>每个租户串行执行。显示活动任务和近期记录，点「刷新数据」查看最新状态。</p>'+
    (model.queue.map(t=>'<div class="entry"><div><b>'+esc(t.target)+' · '+(t.kind==='Review'?'只读检查':t.kind==='Installation'?(model.planning.deployments.some(d=>d.id===t.id)?'部署演练':'安装预检'):'发布校验')+
      '</b><small>'+new Date(t.created).toLocaleString()+' · '+esc(t.id)+'</small></div><div class="row">'+badge(labels[t.phase],t.phase==='Succeeded')+
      (['Queued','Running'].includes(t.phase)?button('cancel','取消任务',t.id):
      ['Cancelled','Failed'].includes(t.phase)?(model.planning.deployments.some(d=>d.id===t.id)?'<button data-tab="deploy">查看部署确认</button>':button('retry','重试',t.id)):'')+'</div>'+
      '<details><summary>执行日志</summary><pre>'+esc(t.logs.join('\n'))+'</pre></details></div>').join('')||
    '<p>暂无记录。请先注册样例集群并加入检查队列。</p>')+'</section>'
}
function jobs(){
  return '<div class="panel"><div class="space"><h2>发布演练 · '+model.repository.head.slice(0,12)+'</h2><div class="row">'+
    (model.platform.deliveryEnabled?
      button('run','公有云演练','public-lab',true)+button('run','专有云演练','apsara-lab'):
      '<span class="issue">请完成平台初始化，核对目标来源与交付能力。</span>')+'</div></div>'+
    '<p>同一计划、主分支提交与目标复用作业。Local 异步执行，请到「执行队列」查看进度，完成后刷新此页。</p>'+
    model.jobs.map(j=>'<div class="entry"><span><b>'+esc(j.sample)+'</b><small>'+esc(j.hub)+' · Git '+esc(j.revision?.slice(0,12)??'待观测')+
    '</small></span><span>'+(j.route.delivery==='Manual'?'手动交付 · '+esc(j.route.replicas)+' 副本':esc(j.gitops?.sync??'等待')+' / '+esc(j.gitops?.health??'未知'))+
    '<small>'+esc([j.route.fleet,j.route.delivery,j.route.automation].filter(Boolean).join(' · '))+'</small>'+
    '<small>作业 '+esc(j.job.slice(0,16))+'</small></span>'+badge(j.phase,j.phase==='Succeeded')+'</div>').join('')+'</div>'
}
function backups(){
  const m=model.maintenance
  return '<section class="panel"><div class="space"><h2>维护模式 · '+esc(model.account)+'</h2>'+
    button(m.enabled?'maintenance-off':'maintenance-on',m.enabled?'退出维护':'进入维护','',true)+'</div>'+
    '<p>进入后拒绝新任务，已有任务继续排空。整机备份前须分别维护两个租户。</p>'+
    badge(m.blockers.length?'等待释放 · '+m.blockers.join(' / '):'当前空闲',!m.blockers.length)+'</section>'+
    '<section class="panel"><div class="space"><h2>租户元数据备份</h2>'+button('backup','创建备份','',true)+
    '</div><p>仅备份本租户 PostgreSQL。批准恢复后，将在新库校验数据指纹，原库保持运行。Git 仓库和业务卷单独管理。</p>'+
    (model.backups.map(b=>'<div class="entry"><div><b>'+esc(b.id)+'</b><small>'+new Date(b.created*1000).toLocaleString()+
    ' · '+b.bytes+' B · SHA-256 '+esc(b.sha256.slice(0,16))+'</small></div>'+badge(states[b.state],b.state==='Verified')+
    '<div class="row">'+(['Ready','Rejected'].includes(b.state)?button('request-restore','申请恢复验证',b.id):
    b.state==='Requested'?button('verify-restore','批准并验证',b.id,true)+button('reject-restore','驳回',b.id):'')+'</div></div>').join('')||
    '<div class="feedback">本项目还没有备份。</div>')+'</section>'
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
function reviewInstallations(){
  const {reviews,budget}=model.planning
  return '<section class="panel"><div class="space"><h2>项目并发预算（720 小时）</h2>'+badge(budget.version?'¥'+(budget.monthlyFen/100).toFixed(2)+' · v'+budget.version:'待设置',!!budget.version)+'</div>'+
    (model.permissions.includes('set-budget')?'<div class="row"><label>新上限（元）<input id="cap" type="number" min="0.01" step="0.01"></label>'+button('set-budget','保存预算')+'</div>':'')+
    '<p>仅受控采集的离线库存可送审。入队时合并核算所有活动计划，结束即释放。存在预留时不可调整预算或替换库存。</p></section>'+
    '<section class="panel"><h2>冻结与审批 · 最近 20 条</h2><p>审批窗口一小时。执行前动态核验模拟身份，只运行本地 Ansible 预检。</p>'+
    (reviews.filter(r=>!r.manifest.result.deployment).map(r=>{
      const m=r.manifest
      const actions=!r.current||r.job?'':r.state==='Pending'?button('approve-install','批准',r.digest,true)+button('reject-install','驳回',r.digest):
        r.state==='Approved'?button('run-install','加入安装预检队列',r.digest,true):''
      return '<div class="history"><div class="space"><b>'+r.digest.slice(0,12)+' · ¥'+(m.result.monthlyFen/100).toFixed(2)+'</b>'+
        badge(r.state+' · '+(r.current?'有效期内':'需重新评估'),r.state==='Approved'&&r.current)+'</div>'+
        '<p>'+Object.keys(m.identities).map(esc).join(' / ')+' · Git '+m.revision.slice(0,10)+' · 预算 v'+m.budget.version+' · '+esc(r.job||'未入队')+'</p>'+
        '<small>提交人 '+r.author.slice(0,10)+' · 复核人 '+(r.reviewer?.slice(0,10)||'—')+' · 截止 '+r.expires+'</small>'+
        '<details><summary>核对冻结清单与任务</summary><pre>'+esc(JSON.stringify(m,null,2))+'</pre></details><div class="row">'+actions+'</div></div>'
    }).join('')||'<small>尚无冻结版本</small>')+'</section>'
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
    consumption()+reviewInstallations()+receiptsPanel()+'<section class="panel"><h2>复算与历史 · 最近 20 条</h2><p>从单文件向导导出复算输入。仅提交样例 JSON，禁止上传密钥。费用按峰值 × 720 小时估算，仅供演练。</p>'+
    (!i?.fresh?'<p>需要有效库存。</p>':upload('plan','复算并保存','assess-plan'))+
    history.filter(h=>!h.deployment).map(h=>'<div class="history"><div class="space"><b>'+h.digest.slice(0,12)+' · ¥'+(h.monthlyFen/100).toFixed(2)+'</b>'+
      badge(!h.current?'需重新复算':h.blocked?'容量或网络阻塞':'离线可容纳',h.current&&!h.blocked)+'</div>'+
      '<small>'+h.recorded+' · 库存 '+h.inventory.slice(0,12)+' · NOT_TESTED</small>'+
      (!model.planning.external&&h.current&&!h.blocked&&i?.collected?(model.planning.budget.monthlyFen>=h.monthlyFen?button('freeze-install','冻结并送审',h.digest):'<p class="issue">超预算或尚未设置上限</p>'):'')+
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
function render(){
  $('signin').hidden=true
  $('console').hidden=false
  $('console').innerHTML='<div class="shell"><aside>'+navigation()+
    '<div class="navend">OpenShift · 按集群选择<br>离线演练 · Hub 未连接</div></aside><main><header class="space"><b>OpenShift on Alibaba Cloud　/　工程验证门户</b>'+
    '<div class="row">'+badge('离线演练 · Hub 未连接',false)+badge(model.account+' / '+roles[model.role]+(model.identity?' · '+model.identity.provider+' '+model.identity.subjectHash.slice(0,10):''),true)+'<button id="logout">退出</button></div></header>'+
    '<article>'+(model.maintenance.enabled?'<div class="note space">维护中 · 暂停新任务<button data-tab="backups">查看维护状态</button></div>':'')+(tab==='fleet'?fleetHeader():'<div class="space title"><div><h1>'+tabs[tab]+'</h1><p>项目 '+esc(model.account)+' · '+model.platform.runtime+' / '+model.platform.profile+' · 现场未实测</p></div>'+
    '<button data-refresh>刷新数据</button></div>')+({fleet,groups,snapshot,runs,reports,overview,quick,management,media,deploy,planning,platform,clusters,queue,repository,jobs,backups})[tab]()+'</article></main></div>'
}
async function request(action='workspace',data,nextTab,probe=false){
  if(busy)return
  busy=true
  $('console').setAttribute('aria-busy','true')
  $('notice').textContent='正在处理…'
  clearTimeout(timer)
  try {
    const response=await fetch('/api/v1/'+action,{method:data?'POST':'GET',cache:'no-store',
      headers:{...(sso?{}:{Authorization:'Bearer '+key}),'Content-Type':'application/json'},body:typeof data==='string'?data:JSON.stringify(data)})
    if(response.status===401){clearLogin();if(probe){$('notice').textContent='';return}return notify('令牌无效或已过期，请重新登录。')}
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
    model=await response.json()
    if(nextTab)tab=nextTab
    render()
    $('notice').textContent=''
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
$('login').onclick=()=>{
  key=$('key').value.trim()
  $('key').value=''
  request()
}
$('console').onclick=e=>{
  const b=e.target.closest('button')
  if(busy){
    if(b?.id==='logout')pendingLogout=true
    return
  }
  if(!b)return
  if(b.hasAttribute('data-host-report')){
    const report={format:'aevp-lite-readiness/v2',tenant:model.account,...model.management,workspace:model.management.workspace?.state,pins:model.planning.wizard.pins}
    const a=document.createElement('a')
    a.href=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:'application/json'}))
    a.download='aevp-lite-readiness.json'
    a.click()
    setTimeout(()=>URL.revokeObjectURL(a.href),1000)
    return
  }
  if(fleetClick(b))return
  if(b.dataset.deploy)return deploymentAction(b)
  if(b.id==='logout')return logout()
  if(b.hasAttribute('data-refresh'))return request()
  if(b.dataset.tab){tab=b.dataset.tab;return render()}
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
  const payload={propose:()=>({head,replicas:Number($('replicas').value)}),rollback:()=>({head}),
    approve:()=>({head,proposal}),reject:()=>({head,proposal}),run:()=>({head,sample:value}),backup:()=>({})}
  request(action,payload[action]?payload[action]():{id:value})
}
