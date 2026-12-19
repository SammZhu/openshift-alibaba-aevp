'use strict'
let key='', model=null, tab='overview', busy=false, timer
const $=id=>document.getElementById(id)
const esc=v=>String(v).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const tabs={overview:'项目概览',quick:'快速开始',planning:'安装评估',platform:'集成中心',clusters:'集群注册',queue:'执行队列',repository:'配置仓库',jobs:'作业与发布',backups:'备份管理'}
const roles={viewer:'观察员',engineer:'工程师',reviewer:'复核员'}
const states={Ready:'可申请',Requested:'待复核',Rejected:'已驳回',Verifying:'验证中',Verified:'已验证',Failed:'恢复失败'}
function notify(message){
  clearTimeout(timer)
  $('notice').textContent=message
  timer=setTimeout(()=>$('notice').textContent='',4500)
}
let sso=false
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
      if(response.status===409&&action==='assess-plan')return notify('请刷新库存，并核对该项目每个目标与用途的有效授权。')
    if(!response.ok)return notify('退出失败，请重试。')
    }catch{return notify('退出失败，请检查连接并重试。')}
  }
  clearLogin()
}
function clearLogin(){
  model=null
  key=''
  tab='overview'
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
function overview(){
  const fields=[['Git 主分支',model.repository.head.slice(0,8)],['发布作业',model.jobs.length],
    ['备份数',model.backups.length],['等待恢复复核',model.backups.filter(b=>b.state==='Requested').length]]
  return welcome()+'<div class="panel numbers">'+fields.map(([k,v])=>'<div class="metric"><small>'+k+'</small><b>'+v+'</b></div>').join('')+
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
  return '<section class="panel"><div class="space"><h2>本地 Ansible 任务</h2>'+
    badge('活动 '+model.queue.filter(t=>['Running','Queued','Cancelling'].includes(t.phase)).length,true)+'</div>'+
    '<p>每个租户串行执行。显示活动任务和近期记录，点「刷新数据」查看最新状态。</p>'+
    (model.queue.map(t=>'<div class="entry"><div><b>'+esc(t.target)+' · '+(t.kind==='Review'?'只读检查':'发布校验')+
      '</b><small>'+new Date(t.created).toLocaleString()+' · '+esc(t.id)+'</small></div><div class="row">'+badge(labels[t.phase],t.phase==='Succeeded')+
      (['Queued','Running'].includes(t.phase)?button('cancel','取消任务',t.id):
      ['Cancelled','Failed'].includes(t.phase)?button('retry','重试',t.id):'')+'</div>'+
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
  return '<section class="panel"><div class="space"><h2>租户元数据备份</h2>'+button('backup','创建备份','',true)+
    '</div><p>仅备份本租户 PostgreSQL。批准恢复后，将在新库校验数据指纹，原库保持运行。Git 仓库和业务卷单独管理。</p>'+
    (model.backups.map(b=>'<div class="entry"><div><b>'+esc(b.id)+'</b><small>'+new Date(b.created*1000).toLocaleString()+
    ' · '+b.bytes+' B · SHA-256 '+esc(b.sha256.slice(0,16))+'</small></div>'+badge(states[b.state],b.state==='Verified')+
    '<div class="row">'+(['Ready','Rejected'].includes(b.state)?button('request-restore','申请恢复验证',b.id):
    b.state==='Requested'?button('verify-restore','批准并验证',b.id,true)+button('reject-restore','驳回',b.id):'')+'</div></div>').join('')||
    '<div class="feedback">本项目还没有备份。</div>')+'</section>'
}
function planning(){
  const {inventory:i,references,history}=model.planning
  const upload=(id,label,action)=>model.permissions.includes(action)?
    '<div class="row"><input type="file" id="'+id+'" accept=".json" aria-label="'+label+'">'+button(action,label,'',true)+'</div>':''
  return '<section class="panel"><div class="space"><h2>资源库存</h2>'+button('sample-inventory','生成当前样例库存')+'</div>'+
    (i?'<p>'+badge(i.fresh?'有效':'已失效',i.fresh)+' '+i.digest.slice(0,12)+' · '+i.pools.join(' / ')+'</p><small>采集 '+i.capturedAt+' · 截止 '+i.expires+'</small>':'<p>请导入最近 24 小时的库存。</p>')+
    upload('inventory','导入库存','import-inventory')+'</section>'+
    '<section class="panel"><h2>凭据授权 · Secret Store</h2><p>'+(model.planning.external?'外部元数据只读，授权由管理员维护。':'复核员按目标及用途签发 8 小时样例授权。')+'轮换或撤销会使相关评估失效。</p>'+
    references.map(r=>'<div class="history"><div class="space"><b>'+esc(r.slot)+' · v'+r.version+'</b>'+badge(r.state,r.state==='Active')+'</div>'+
      '<div class="row"><small>'+(r.state==='Active'?'截止 '+r.expires:'')+'</small>'+(model.planning.external?'':button('issue-reference',r.version?'轮换授权':'签发授权',r.slot))+
      (!model.planning.external&&r.state==='Active'?button('revoke-reference','撤销',r.slot):'')+'</div></div>').join('')+'</section>'+
    '<section class="panel"><h2>复算与历史 · 最近 20 条</h2><p>从单文件向导导出复算输入。仅提交样例 JSON，禁止上传密钥。费用按峰值 × 720 小时估算，仅供演练。</p>'+
    (!i?.fresh?'<p>需要有效库存。</p>':upload('plan','复算并保存','assess-plan'))+
    history.map(h=>'<div class="history"><div class="space"><b>'+h.digest.slice(0,12)+' · ¥'+(h.monthlyFen/100).toFixed(2)+'</b>'+
      badge(!h.current?'需重新复算':h.blocked?'容量或网络阻塞':'离线可容纳',h.current&&!h.blocked)+'</div>'+
      '<small>'+h.recorded+' · 库存 '+h.inventory.slice(0,12)+' · NOT_TESTED</small>'+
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
  $('console').innerHTML='<div class="shell"><aside><div class="brandmark">AEVP　/　PORTAL</div><nav>'+
    Object.entries(tabs).map(([k,t])=>'<button class="'+(tab===k?'on':'')+'" data-tab="'+k+'">'+t+'</button>').join('')+
    '</nav><div class="navend">PostgreSQL · Git<br>本机演练服务</div></aside><main><header class="space"><b>OpenShift on Alibaba Cloud</b>'+
    '<div class="row">'+badge(model.account+' / '+roles[model.role]+(model.identity?' · '+model.identity.provider+' '+model.identity.subjectHash.slice(0,10):''),true)+'<button id="logout">退出</button></div></header>'+
    '<article><div class="space title"><div><h1>'+tabs[tab]+'</h1><p>项目 '+esc(model.account)+' · '+model.platform.runtime+' / '+model.platform.profile+' · 现场未实测</p></div>'+
    '<button data-refresh>刷新数据</button></div>'+({overview,quick,planning,platform,clusters,queue,repository,jobs,backups})[tab]()+'</article></main></div>'
}
async function request(action='workspace',data,nextTab,probe=false){
  if(busy)return
  busy=true
  $('notice').textContent='正在处理…'
  clearTimeout(timer)
  try {
    const response=await fetch('/api/v1/'+action,{method:data?'POST':'GET',cache:'no-store',
      headers:{...(sso?{}:{Authorization:'Bearer '+key}),'Content-Type':'application/json'},body:typeof data==='string'?data:JSON.stringify(data)})
    if(response.status===401){clearLogin();if(probe){$('notice').textContent='';return}return notify('令牌无效或已过期，请重新登录。')}
    if(!response.ok)return notify(response.status===409?'状态已改变、配置相同或校验未通过，请刷新核对。':'请求被拒绝或服务不可用。')
    model=await response.json()
    if(nextTab)tab=nextTab
    render()
    $('notice').textContent=''
  }catch{notify('连接失败，请确认本机演练服务正在运行。')}
  finally{busy=false}
}
$('login').onclick=()=>{
  key=$('key').value.trim()
  $('key').value=''
  request()
}
$('console').onclick=e=>{
  if(busy)return
  const b=e.target.closest('button')
  if(!b)return
  if(b.id==='logout')return logout()
  if(b.hasAttribute('data-refresh'))return request()
  if(b.dataset.tab){tab=b.dataset.tab;return render()}
  const {action,value}=b.dataset, {head,proposal}=model.repository
  if(['import-inventory','assess-plan'].includes(action))return uploadPlan(action)
  if(['issue-reference','revoke-reference'].includes(action)){
    const ref=model.planning.references.find(r=>r.slot===value)
    return request(action,{slot:value,version:ref.version})
  }
  if(action==='sample-inventory')return request(action,{})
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
