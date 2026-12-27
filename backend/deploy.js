'use strict'
let intake, siteMode, draft, step, editing, activeDraft, submitted
function clearDeployment(){
  intake=null;siteMode=false;draft=null; step=0; editing=false; activeDraft=0; submitted=null
}
clearDeployment()
const cacheLabel={Ready:'已校验',Missing:'待导入',Invalid:'校验失败',Unavailable:'不可用',CatalogOnly:'仅目录模拟'}
function versionInfo(x){
  const t=x.toolchain
  return t?'OpenShift '+esc(x.version)+' · 目标 '+esc(x.targetArch)+' · 工具 '+esc(t.arch)+' / kubectl '+esc(t.versions.kubectl)+' · '+(t.mode==='Cache'?'缓存已校验':'仅目录模拟')+' · '+esc(t.digest.slice(0,12)):'旧计划 · 请重新复算'
}
const deployNames=['选择环境','选择版本','集群资源','网络与存储','环境评估','安装介质','冻结与审批','执行安装','工程验收']
const deployStatus={Queued:'等待执行',Running:'执行中',Succeeded:'模拟通过',Failed:'失败',Cancelled:'已取消',Cancelling:'取消中',Reconciling:'待对账'}
const depButton=(cmd,label,value='',primary=false,disabled=false)=>
  '<button data-deploy="'+cmd+'" data-id="'+esc(value)+'" class="'+(primary?'primary':'')+'" '+(disabled?'disabled':'')+'>'+esc(label)+'</button>'
const cost=fen=>'¥'+(fen/100).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2})
const privateSlot=x=>x.slot.startsWith('apsara')
const cloudLabel=x=>privateSlot(x)?'Apsara 专有云':'阿里云公有云'
// Keep only editable offline inputs. No credentials, approval state or API responses.
const draftFields='slot name version targetArch executor method region zone rep net domain disk nas ccm size model verify network'.split(' ')
function draftKey(){
  if(model?.role!=='engineer'||!model.permissions.includes('plan-deployment'))return null
  return 'aevp.wizard.v1:'+JSON.stringify([model.account,model.role,
    model.identity?.provider||'demo',model.identity?.subjectHash||''])
}
function legacyDraft(){
  try{
    const key=draftKey()+'.legacy',raw=sessionStorage.getItem(key)
    if(!raw)return false
    if(Date.now()-JSON.parse(raw).time<=86400000)return true
    sessionStorage.removeItem(key)
  }catch{}
  return false
}
function hasDraft(){
  try{return Boolean(draftKey()&&sessionStorage.getItem(draftKey()))}catch{return false}
}
function forgetDraft(){
  try{if(draftKey())sessionStorage.removeItem(draftKey())}catch{}
}
function saveDraft(){
  const id=draftKey()
  if(!id||!editing||siteMode||!draft)return false
  try{
    const clusters=draft.clusters.map(c=>Object.fromEntries(draftFields.map(k=>[k,c[k]])))
    sessionStorage.setItem(id,JSON.stringify({clusters,hubMode:draft.hubMode,
      step:Math.min(step,5),activeDraft,time:Date.now()}))
    return true
  }catch{
    forgetDraft()
    return false
  }
}
// Explicit offline training link. Never accept arbitrary URL parameters as plan input.
function openTrainingDraft(){
  if(location.hash!=='#public-lab-42050'||!draftKey()||hasDraft())return false
  const w=model.planning.wizard
  const base=w.defaults.find(x=>x.slot==='public-lab')
  if(!base||!w.gate.rehearsal||mediaReason(w,'4.20.50','amd64','public'))return false
  newDraft({hubMode:'isolated',clusters:[{...base,name:'ocp-wlc-01',version:'4.20.50',
    targetArch:'amd64',executor:'Local',method:'Assisted',region:'cn-wulanchabu',
    zone:2,rep:1,model:1,size:120,network:'jump',domain:'example.test',net:0,
    ccm:true,disk:true,nas:true,verify:1}]})
  step=5
  tab='deploy'
  history.replaceState(null,'',location.pathname)
  return true
}
function restoreDraft(legacy=false){
  const id=draftKey()
  if(!id||!model.planning.wizard.gate.rehearsal)return false
  try{
    const raw=sessionStorage.getItem(legacy?id+".legacy":id)
    if(!raw)return false
    const d=JSON.parse(raw), w=model.planning.wizard
    if(!Number.isFinite(d.time)||d.time>Date.now()||Date.now()-d.time>86400000||
       !['isolated','shared'].includes(d.hubMode)||!Array.isArray(d.clusters)||
       d.clusters.length>4||!Number.isInteger(d.step)||d.step<0||d.step>5||
       !Number.isInteger(d.activeDraft)||d.activeDraft<0||d.activeDraft>=Math.max(1,d.clusters.length)||
       (d.step&&!d.clusters.length)||new Set(d.clusters.map(x=>x.slot)).size!==d.clusters.length)
      throw Error()
    const clusters=d.clusters.map(c=>{
      const source=w.defaults.find(x=>x.slot===c.slot)
      if(!source||draftFields.some(k=>typeof c[k]!==typeof source[k])||
         c.name.length>24||!w.architectures.includes(c.targetArch)||
         !['Local','AAP'].includes(c.executor)||(!c.disk&&c.verify))throw Error()
      return Object.fromEntries(draftFields.map(k=>[k,c[k]]))
    })
    newDraft({clusters,hubMode:d.hubMode})
    activeDraft=d.activeDraft
    if(clusters.length>1){step=0;tab="deploy";return true}
    step=clusters.some(c=>!c.version||mediaReason(w,c.version,c.targetArch,privateSlot(c)?'apsara':'public'))?
      Math.min(1,d.step):d.step
    tab='deploy'
    return true
  }catch{
    forgetDraft()
    return false
  }
}
function newDraft(wizard){
  const defaults=model.planning.wizard.defaults
  draft=structuredClone(wizard||{hubMode:'isolated',clusters:defaults.slice(0,1)})
  for(const entry of draft.clusters){
    entry.version??=''
    entry.targetArch??=defaults[0].targetArch
  }
  step=0; activeDraft=0; editing=true; submitted=null
}
function readiness(g, historical=false){
  if(!g)return '<p>该计划没有部署前检查记录，请重新复算。</p>'
  const source=g.material, env=g.environment
  const report=k=>{
    const r=g.reports?.[k]
    if(!r||r.status==='Missing')return '未提供 · 可选'
    if(r.status!=='Verified')return '报告无效或已过期'
    return esc(r.platform+' · '+r.domains.join(' / '))+'<br><small>签名有效至 '+esc(new Date(r.expires*1000).toLocaleString())+'</small>'
  }
  const status={Fixture:'随包样例 · 未提供安装包',Verified:'已验签 · '+source.files+' 个源码文件',Rejected:'安装包校验失败'}
  return '<section class="panel depGate"><div class="space"><h2>'+(historical?'冻结时的检查记录':'部署前检查')+'</h2>'+badge('实机执行已锁定',false)+'</div>'+
    '<div class="depGrid"><div><small>交付包</small><b>'+(env?.appliance?'三仓内容已核对 · 未验签':status[source.status])+'</b></div>'+
    '<div><small>Local 独立环境</small><b>'+(env?(env.appliance?'独立引擎 / EE · ':env.image?'UBI 容器 · ':'进程 · ')+'Ansible '+esc(env.core)+' · '+esc(env.arch):'不可用')+'</b></div>'+
    '<div><small>作业目录</small><b>按租户、云域和集群隔离</b></div>'+
    '<div><small>基础镜像报告（六项）</small><b>'+report('images')+'</b></div>'+
    '<div><small>Release Payload 与配套镜像</small><b>'+report('payload')+'</b>'+
    Object.entries(g.reports?.payload?.summary||{}).map(([domain,row])=>'<small>'+esc(domain)+' · '+row.images+' 个引用 · 13 个配套镜像'+(row.provenance?' · 已验重建签名':'')+'</small>').join('')+'</div>'+
    '<div><small>AAP 只读发现报告</small><b>'+report('aap')+'</b></div></div>'+
    '<details><summary>查看校验依据与未满足条件</summary><p>现场签名记录不授予派单权限。云身份、发行方签名和实机执行适配仍待验证。</p>'+
    '<pre>'+esc(JSON.stringify(g,null,2))+'</pre></details>'+
    (g.rehearsal?'':'<p class="issue">演练已暂停。请管理员检查报告有效期、交付签名、组合版本与执行环境。</p>')+'</section>'
}
function deploy(){
  const p=model.planning, {pins}=p.wizard, engineer=model.permissions.includes('plan-deployment')
  const gate=p.wizard.gate
  const mode='<section class="panel space"><div class="row">'+depButton('simulation','离线演练','',!siteMode)+
    depButton('site','实机安装','',siteMode)+'</div>'+badge('云端写入已锁定',false)+'</section>'
  if(siteMode){
    if(p.site.targets.some(t=>['Queued','Running'].includes(t.run?.state))){
      setTimeout(function pollSite(){
        if(model?.planning!==p||!siteMode||tab!=='deploy')return
        if(busy||$('siteFile')?.files?.length||$('agentFile')?.files?.length||document.querySelector('article details[open]'))return setTimeout(pollSite,1700)
        request()
      },1700)
    }
    const ends=p.site.targets.filter(t=>['Authorized','Running','Renewed'].includes(t.state)).map(t=>Math.min(t.expires,t.agent?.expires??Infinity)*1000)
    if(ends.length)setTimeout(()=>{
      if(model?.planning===p&&siteMode&&tab==='deploy'&&!busy)request()
    },Math.max(10000,Math.min(...ends)-Date.now()+500))
    return mode+'<div class="siteView">'+sitePanel(p)+'</div>'
  }
  const pending=p.reviews.filter(r=>r.manifest.result.deployment&&!r.job)
  const plans=p.history.filter(h=>h.deployment)
  const selected=plans.find(h=>h.digest===submitted)
  const active=p.deployments.some(d=>['Queued','Running','Cancelling'].includes(d.phase))
  if(active&&!editing)setTimeout(function poll(){
    if(model?.planning!==p||tab!=='deploy'||editing)return
    if(busy||document.querySelector('article details[open]'))return setTimeout(poll,2000)
    request()
  },2000)
  const status=editing?step:active?7:pending.some(r=>r.current&&r.state!=='Rejected')?6:p.deployments.length?8:0
  const header='<section class="panel deployHero"><div class="space"><div><small>OPENSHIFT　/　离线演练</small>'+
    '<h2>从环境规划到集群交付</h2><p>不会连接真实云或 AAP。新集群无需预先纳管。</p></div>'+
    (engineer&&!editing&&gate.rehearsal&&legacyDraft()?depButton('legacy','从旧草稿选取'):'')+
    (engineer&&!editing&&gate.rehearsal&&hasDraft()?depButton('resume','继续草稿'):'')+
    (engineer&&!editing&&gate.rehearsal?depButton('new','＋ 新建部署','',true):'')+'</div>'+
    '<div class="deployPath">'+deployNames.map((s,i)=>'<span class="'+(i===status?'here':'')+'"><b>0'+(i+1)+'</b> '+s+'</span>').join('')+'</div></section>'
  const track='<section class="panel"><div class="space"><b>组合版本</b>'+badge('NOT_TESTED',false)+'</div>'+
    '<p>alibaba-openshift '+esc(pins.source.slice(0,10))+'　·　CAPI '+esc(pins.core)+' / CAPA '+esc(pins.capa.tag)+'　·　CSI Operator '+esc(pins.csi.tag)+'　·　CCM '+esc(pins.ccm)+'</p>'+
    '<details><summary>核对来源与公有云镜像摘要</summary><pre>'+esc(JSON.stringify(pins,null,2))+'</pre></details></section>'
  if(editing&&engineer){
    const content=step===0?selectEnvironments(p):step<=3?configureTarget(p):
      step===4?'<h2>检查授权与剩余容量</h2>'+consumption()+draft.clusters.map(x=>'<p>'+esc(x.name)+' · '+(p.references.some(r=>r.slot===x.slot+'/lab'&&r.state==='Active')?'已授权':'待签发授权')+'</p>').join('')+'<p>下一步核对工具后，由服务端复算峰值与预算。</p>':
      step===5?'<h2>核对安装介质</h2><div id=media06></div>'+draft.clusters.map(x=>'<div class="entry"><b>'+esc(x.name)+'</b>'+esc(x.version)+' · '+esc(x.targetArch)+' · '+esc(cacheLabel[p.wizard.releases[x.version]]||'未选择')+'</div>').join(''):
      selected?reviewDraft(selected,p):'<p>历史已更新，请返回复算。</p>'
    const saved=saveDraft()
    return header+'<div class="note" id="draftStatus">'+(saved?'草稿已自动保存至本标签页 · 24 小时内重新登录可恢复 · 主动退出将清除':'草稿暂未保存，请勿关闭页面')+'</div><div class="note space">复核员签发目标授权并设置预算 → 工程师采集库存、选择版本 → 单集群复算送审 → 审批后确认执行<div class="row"><button data-tab="planning">授权与预算</button>'+button('collect-inventory',p.inventory?.fresh?'刷新库存':'采集模拟库存')+'<button data-tab="media">检查介质</button></div></div><section class="panel deployForm">'+content+'<div class="space deployFoot">'+
      depButton('exit','返回安装向导')+depButton('discard','放弃草稿')+'<div class="row">'+(step>0?depButton('back','上一步'):'')+
      (step===0?depButton('next','配置集群 →','',true,draft.clusters.length!==1):
       step<5?depButton('next','下一步 · '+deployNames[step+1]+' →','',true):step===5?depButton('assess','复算当前集群 →','',true):'')+'</div></div></section>'+track
  }
  const ready=p.inventory?.fresh&&p.inventory.collected
  return mode+header+(p.deployments.length?'<div class="note space">查看部署结果<button data-tab="runs">部署执行 →</button><button data-tab="reports">工程验收 →</button></div>':'')+readiness(gate)+'<section class="panel"><div class="space"><h2>项目准备</h2>'+
    '<button data-tab="planning">授权与预算设置 →</button></div><div class="numbers">'+
    [['受控库存',ready?'有效':'待采集'],['项目可用预算',cost(p.budget.monthlyFen-p.reserved.monthlyFen)],['待审批',pending.filter(r=>!r.state||r.state==='Pending').length]].map(([k,v])=>'<div class="metric"><small>'+k+'</small><b>'+v+'</b></div>').join('')+'</div>'+
    '<p>复核员在「安装评估」签发各目标的 lab 授权并设置预算，工程师采集库存后即可配置。</p>'+
    button('collect-inventory','双云只读采集与询价')+'</section>'+
    pending.map(r=>frozenCard(r)).join('')+
    '<section class="panel"><h2>部署批次</h2>'+ (p.deployments.map(d=>runCard(d,p)).join('')||
    '<p>暂无作业。新建部署，复算费用并交由复核员审批。</p>')+'</section>'+
    (plans.length?'<section class="panel"><h2>已保存的配置</h2>'+plans.map(h=>'<div class="entry"><div><b>'+
      h.targets.map(t=>esc(t.name)).join(' / ')+'</b><small>'+esc(h.digest.slice(0,12))+' · '+cost(h.monthlyFen)+' · '+(h.current?'当前库存':'需复算')+'</small></div>'+
      (engineer?depButton('copy','载入配置',h.digest):'')+'</div>').join('')+'</section>':'')+track
}
function selectEnvironments(p){
  return '<h2>选择一个安装目标</h2><p>每个集群独立配置、复算、审批和执行。多云应用仍可分发到多个集群。</p>'+
    '<div class="depGrid">'+p.wizard.defaults.map(x=>{
      const chosen=draft.clusters.some(y=>y.slot===x.slot)
      const ref=p.references.find(r=>r.slot===x.slot+'/lab')
      return '<button class="depPick" data-deploy="toggle" data-id="'+esc(x.slot)+'" aria-pressed="'+chosen+'">'+
        '<b>'+(chosen?'✓　':'＋　')+cloudLabel(x)+'</b><span>'+esc(x.slot)+'/lab · '+(ref.state==='Active'?'已授权 v'+ref.version:'待授权')+'</span></button>'
    }).join('')+'</div><label>网络关系'+selectBox('deploy-network',['isolated','shared'],draft.hubMode,{isolated:'独立网络',shared:'共享网络'})+'</label>'
}
function mediaNeed(p,x,domain){
  const index=p.mediaStorage.preflight
  if(!x.version)return '选择版本后预估镜像缺口'
  if(index.status==='Rejected')return '介质签名清单复核失败，请重新验签'
  if(index.arch!==x.targetArch||index.versions?.[domain]!==x.version)return '缺少匹配的签名清单，镜像缺口和空间待核实'
  const r=index.domains[domain], size=n=>Math.ceil(n/1048576).toLocaleString()+' MiB'
  return '镜像文件缺 '+r.missing+' / '+r.objects+' · 需补 '+size(r.bytes)+' · 暂存 '+size(r.scratch)+
    ' · 本地可用 '+size(r.free)+(r.shortfall?' · 空间不足 '+size(r.shortfall):' · 当前可容纳')+
    (r.examples.length?' · 缺失示例 '+esc([...new Set(r.examples)].join('、')):'')+'。不含工具、解包与离线归档'
}
function configureTarget(p){
  const x=draft.clusters[activeDraft], priv=privateSlot(x)
  const available=Object.keys(p.wizard.releases).filter(v=>!mediaReason(p.wizard,v,x.targetArch,priv?'apsara':'public'))
  const fields=[[],['version','targetArch','executor'],['region','method','zone','rep','model','size'],['network','domain','net','disk','nas','ccm','verify']]
  const field=(k,label,choices,names={})=>!fields[step].includes(k)?'':'<label>'+label+selectBox('dep-'+k,choices,x[k],names)+'</label>'
  const toggle=(k,label)=>field(k,label,[true,false],{true:'启用',false:'停用'})
  return '<div class="row">'+draft.clusters.map((y,i)=>depButton('target',y.slot,i,i===activeDraft)).join('')+'</div>'+
    '<h2>'+cloudLabel(x)+' · '+(x.version?'OpenShift '+esc(x.version):'选择 OpenShift 版本')+'</h2><p>授权引用 '+esc(x.slot)+'/lab　·　3 个控制节点　·　内网镜像</p>'+
    '<div class="depGrid">'+(step===2?'<label>集群名称<input id="dep-name" maxlength="24" value="'+esc(x.name)+'"></label>':'')+
    field('targetArch','目标集群架构',p.wizard.architectures)+
    field('version','OpenShift 版本',['',...available],{'':'请选择版本',...Object.fromEntries(Object.entries(p.wizard.releases).map(([v,s])=>[v,v+' · '+lifecycle[p.wizard.media.matrix[v]?.state]+' · '+cacheLabel[s]]))})+
    field('executor','执行方式',['Local','AAP'],{Local:'Local · 独立 Ansible',AAP:'AAP · 工作流模拟'})+
    field('network','镜像仓库接入',priv?['helper','peering']:['jump'],{jump:'新建 VPC 与跳板机',helper:'已有 VPC 与 Helper',peering:'新建 VPC 与对等连接'})+
    field('region','地域',priv?['apsara-lab']:['cn-wulanchabu','cn-hangzhou'])+
    field('method','安装方式',priv?['Agent-based']:['Assisted','Agent-based'])+
    field('domain','基础域名',['example.test','lab.example.test'])+
    field('net','VPC 网段',Array.from({length:16},(_,i)=>i),Object.fromEntries(Array.from({length:16},(_,i)=>[i,'10.'+i+'.0.0/16'])))+
    field('zone','可用区数',priv?[1,2]:[1,2,3])+field('rep','每区 Worker',[1,2,3])+
    field('model','Worker 规格',priv?[1]:[1,2],{1:priv?'8 核 / 16 GiB':'4 核 / 16 GiB',2:'8 核 / 32 GiB'})+
    field('size','控制面系统盘 GiB',[120,160,200])+toggle('ccm','云控制器')+toggle('disk','CSI 云盘')+toggle('nas','CSI NAS')+
    field('verify','验证范围',x.disk?[0,1]:[0],{0:'平台检查',1:'首装验收 · 平台及云盘测试模拟'})+
    '</div><div class="feedback">'+x.zone+' 区 × '+x.rep+' 台 = '+x.zone*x.rep+' 台 Worker　·　'+
    (x.version?esc(mediaReason(p.wizard,x.version,x.targetArch,priv?'apsara':'public')||lifecycle[p.wizard.media.matrix[x.version]?.state])+' · ':'')+
    '工具执行架构 '+esc(p.wizard.gate.environment?.arch??'待核对')+' · '+(x.version?cacheLabel[p.wizard.releases[x.version]]??'版本已移除':'待选择')+'。缺包时按随包指南导入后刷新。<br>'+
    '<span id="media-need">'+mediaNeed(p,x,priv?'apsara':'public')+'</span><br>'+
    (x.verify?'已预留 CSI 验收容量':'仅平台检查，九项验收需先选云盘验证并重新审批')+'<br>'+
    '首区临时 +1 · Worker 系统盘 40 GiB · 10 后审批创建身份 → 12 登记 → 巡检<br>'+
    (x.executor==='AAP'?'工作流模板 '+(priv?42:41)+' · 本机模拟控制器':'无需 AAP、ACM 或 GitOps')+'</div>'
}
function projectionView(plan){
  return plan.items.map(i=>'<div class="history"><b>'+esc(i.name)+'　·　'+esc(i.route.executor)+'　·　'+esc(i.region)+'</b>'+
    '<p>'+versionInfo(i)+'</p>'+
    '<p>'+esc(i.method)+' · '+esc(i.vpc)+' · '+i.workers+' 台 Worker · 云盘 '+(i.driver.spec.disk.enabled?'开':'关')+' / NAS '+(i.driver.spec.nas.enabled?'开':'关')+'</p>'+
    '<p>接入 '+esc(i.network)+' · 分区峰值 '+i.peak.workers.join(' / ')+' · 峰值磁盘 '+i.peak.diskGiB+' GiB · NAS '+i.peak.nasGiB+' GiB · 现场按签名价格复核</p>'+
    (i.route.constraints?'<p>模板 '+i.route.template+' · '+esc(i.route.inventory)+' · 实例组 '+esc(i.route.constraints.instanceGroup)+' · 禁止并发与定时触发</p>':'')+
    '<details><summary>查看阶段与组件配置</summary><ol>'+i.stages.map((s,n)=>'<li>'+model.planning.wizard.stages[n]+' · '+s.length+' 项任务</li>').join('')+'</ol><pre>'+esc(JSON.stringify(i,null,2))+'</pre></details></div>').join('')
}
function reviewDraft(h,p){
  const ok=p.wizard.gate.rehearsal&&h.current&&!h.blocked&&p.inventory?.collected&&!p.external&&p.budget.monthlyFen>=h.monthlyFen
  return '<div class="space"><h2>峰值估算 · 720 小时</h2><b>'+cost(h.monthlyFen)+'</b></div>'+
    readiness(h.deployment.gate)+projectionView(h.deployment)+h.targets.map(t=>'<p>'+esc(t.name)+' · '+cost(t.hourlyFen)+'/小时　'+esc([...t.errors,...t.warnings].join(' · '))+'</p>').join('')+
    (ok?depButton('freeze','冻结并送审',h.digest,true):'<p class="issue">请核对预算、受控库存、授权与容量后重新复算。</p>')
}
function finalReview(r, retryId){
  if(!r?.current||!r.preview||r.state!=='Approved'||!model.permissions.includes('confirm-deployment'))return ''
  const v=r.preview
  return '<div class="feedback finalReview"><b>变更预览 · 第 '+v.attempt+' 次演练</b>'+
    '<p>预计新建 '+v.targets.length+' 个集群 · 计划 '+v.targets.reduce((n,x)=>n+x.workers,0)+' 台 Worker · 峰值 '+cost(v.monthlyFen)+' · 实际写入 0</p>'+
    v.targets.map(x=>'<p>'+esc(x.name)+' · '+versionInfo(x)+' · '+esc(x.domain)+' / '+esc(x.region)+' · '+esc(x.vpc)+' · '+esc(x.executor)+
      ' · '+x.workers+' 台 Worker · 云盘 '+(x.disk?'开':'关')+' / NAS '+(x.nas?'开':'关')+' / CCM '+(x.ccm?'开':'关')+'</p>').join('')+
    (v.expires?'<small>本人已确认 · '+esc(new Date(v.expires).toLocaleTimeString())+' 到期</small> '+
      (retryId?button('retry','从检查点重试',retryId):button('run-deployment','启动离线部署',r.digest,true)):
      button('confirm-deployment','确认变更范围 · 仅演练',r.digest,true))+'</div>'
}
function frozenCard(r){
  const m=r.manifest
  return '<section class="panel"><div class="space"><h2>冻结计划 · '+cost(m.result.monthlyFen)+'</h2>'+badge(!r.current?'已失效':({Pending:'待复核',Approved:'已批准',Rejected:'已驳回'})[r.state],r.current&&r.state==='Approved')+'</div>'+
    (m.result.deployment.gate?readiness(m.result.deployment.gate,true):'<p>旧版计划，请重新复算。</p>')+projectionView(m.result.deployment)+'<details><summary>冻结摘要与授权版本</summary><pre>'+esc(r.digest+'\n'+JSON.stringify(m,null,2))+'</pre></details><div class="row">'+
    (r.state==='Pending'?(r.current?button('approve-install','批准部署演练',r.digest,true):'')+button('reject-install','驳回',r.digest):
      finalReview(r))+'</div></section>'
}
function runCard(d,p){
  const entry=p.receipts.find(e=>e.frozen===d.frozen)
  return '<div class="depRun"><div class="space"><b>'+esc(d.id)+'</b>'+badge(deployStatus[d.phase],d.phase==='Succeeded')+'</div>'+
    d.targets.map(t=>'<div class="depResult"><b>'+esc(t.name)+'　·　'+t.provider+'</b>　'+deployStatus[t.state]+
      (t.workflow?' · 工作流 #'+t.workflow+' · 子作业 '+t.jobs.join(', '):'')+
      '<div class="depSteps">'+p.wizard.stages.map((s,i)=>'<span class="'+(i<t.completed?'done':i===t.completed?'current':'')+'">'+
      (i<t.completed?'✓ ':i+1+'. ')+s+'</span>').join('')+'</div><small>'+esc(t.updated)+(t.worker?' · 节点 '+esc(t.worker):'')+' · '+t.completed+'/6　现场未实测</small></div>').join('')+
    '<details><summary>执行记录与验收范围</summary>'+(d.plan.gate?readiness(d.plan.gate,true):'')+'<small>冻结摘要 '+esc(d.frozen)+' · '+cost(d.monthlyFen)+(entry?' · 第 '+entry.receipt.attempt+' 次':'')+'</small><pre>'+esc(d.logs.join('\n'))+'</pre>'+projectionView(d.plan)+'</details><div class="row">'+
    (['Running','Queued'].includes(d.phase)?button('cancel','取消部署',d.id):['Failed','Cancelled'].includes(d.phase)&&p.wizard.gate.rehearsal&&d.plan.gate?finalReview(p.reviews.find(r=>r.digest===d.frozen),d.id):'')+
    (entry?.proof?'<button data-download="receipt" data-id="'+entry.digest+'">下载签名回执</button>':'')+'</div></div>'
}
// Preserve edits before a select or a refresh replaces the focused input.
document.addEventListener('input',e=>{
  if(tab==='deploy'&&editing&&e.target.id==='dep-name'){
    draft.clusters[activeDraft].name=e.target.value
    if(!saveDraft())$('draftStatus').textContent='草稿暂未保存，请勿关闭页面'
  }
})
document.addEventListener('change',e=>{
  if(tab!=='deploy'||!editing)return
  const id=e.target.id
  if(id==='deploy-network'){draft.hubMode=e.target.value;render();return}
  if(id==='dep-name'||!id.startsWith('dep-'))return
  const k=id.slice(4), x=draft.clusters[activeDraft], raw=e.target.value
  x[k]=typeof x[k]==='boolean'?raw==='true':typeof x[k]==='number'?Number(raw):raw
  if(k==='targetArch'&&mediaReason(model.planning.wizard,x.version,x.targetArch,privateSlot(x)?'apsara':'public'))x.version=''
  if(!x.disk)x.verify=0
  render()
})
async function deploymentAction(b){
  const cmd=b.dataset.deploy,id=b.dataset.id,p=model.planning
  if(cmd==='releaseAck'){
    const ack=p.site.targets.find(t=>t.subject===id)?.usage?.ack
    if(!ack)return notify('请刷新并核对双签释放。')
    const link=document.createElement('a')
    link.href=URL.createObjectURL(new Blob([JSON.stringify(ack)],{type:'application/json'}))
    link.download='release-'+id.slice(0,12)+'.json'
    link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1500)
    return
  }
  if(cmd==='site'||cmd==='simulation'){siteMode=cmd==='site';return render()}
  if(['intake','intakeBack','intakeNext','ticket','agentImport'].includes(cmd)){
    const target=p.site.targets.find(t=>t.subject===id)
    if(!target)return
    if(cmd==='intake'){intake=intake?.subject===id?null:{subject:id,index:0};return render()}
    if(intake?.subject!==id)return
    if(cmd==='intakeBack'||cmd==='intakeNext'){
      intake.index=Math.max(0,Math.min(3,intake.index+(cmd==='intakeNext'?1:-1)))
      return render()
    }
    if(!target.ticket||Date.now()>=target.expires*1000)return notify('请刷新并核对授权。')
    if(cmd==='ticket'){
      const link=document.createElement('a')
      link.href=URL.createObjectURL(new Blob([JSON.stringify(target.ticket,null,2)],{type:'application/json'}))
      link.download='ticket-'+target.scope.name+'.json'
      link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1500)
      return
    }
    const file=$('agentFile')?.files[0], prior=model
    if(!file||file.size>16384)return notify('请选择 16 KiB 以内的代理回执。')
    try{
      const raw=await file.text()
      const task=JSON.parse(raw).body.ticket
      if(task.subject!==id||task.grant!==target.latestDigest)return notify('回执与所选目标或授权不符。')
      if(model===prior&&tab==='deploy'&&siteMode&&intake?.subject===id)return request('site-agent',raw)
    }catch{return notify('无法读取代理回执。')}
    return
  }
  if(cmd==='stopSite')return request('site-check-stop',{id})
  if(cmd==='verifySite'){
    const t=p.site.targets.find(x=>x.preview===id)
    if(!t)return notify('请刷新并核对授权和预算。')
    const {execution,attempt,name}=t.scope
    return request('site-check-start',{execution,attempt,name,preview:id})
  }
  if(['siteImport','usage','siteReview'].includes(cmd)){
    const file=$('siteFile').files[0]
    if(!file||file.size>16384)return notify('请选择 16 KiB 以内的签名事件 JSON。')
    const before=model
    const raw=await file.text()
    const reviewer=model?.role==='reviewer'
    const action=cmd==='siteReview'?'site-review':cmd==='usage'?(reviewer?'site-release':'site-usage'):(reviewer?'site-authorization':'site-progress')
    if(model===before&&((siteMode&&tab==='deploy')||(reviewer&&tab==='planning'&&p.site.trusted)))return request(action,raw)
    return
  }
  if(cmd==='new'){
    if(hasDraft()&&!confirm('用新部署替换本标签页的草稿？'))return
    newDraft()
  }
  if(cmd==='discard'){
    if(!confirm('放弃本标签页的部署草稿？'))return
    forgetDraft()
    clearDeployment()
  }
  if(cmd==='exit'){saveDraft();clearDeployment()}
  if(cmd==='legacy'&&legacyDraft()&&(!hasDraft()||confirm('载入旧草稿将替换当前草稿。')))restoreDraft(true)
  if(cmd==='resume')restoreDraft()
  if(cmd==='copy'&&hasDraft()&&!confirm('替换未提交的安装草稿？'))return
  if(cmd==='copy')newDraft(p.history.find(h=>h.digest===id).wizard)
  if(cmd==='toggle'){
    const i=draft.clusters.findIndex(x=>x.slot===id)
    const next=i<0?{...p.wizard.defaults.find(x=>x.slot===id),version:''}:draft.clusters[i]
    if(draft.clusters.length>1){
      if(!confirm('将所选目标复制为单集群草稿，保留原多目标草稿用于再次选择。'))return
      sessionStorage.setItem(draftKey()+'.legacy',JSON.stringify({...draft,time:Date.now(),step:0,activeDraft:0}))
    }
    draft.clusters=[next]
    activeDraft=0
  }
  if(cmd==='target')activeDraft=Number(id)
  if(cmd==='back')step--
  if(['next','assess'].includes(cmd)&&draft.clusters.length!==1)return notify('请先选一个集群')
  if(cmd==='next'){
    if(step===1&&draft.clusters.some(x=>!x.version))return notify('请为每个集群选择 OpenShift 版本。')
    step++
  }
  if(cmd==='assess'){
    if(draft.clusters.some(x=>!x.version))return notify('请为每个集群选择 OpenShift 版本。')
    if(draft.clusters.some(x=>mediaReason(p.wizard,x.version,x.targetArch,privateSlot(x)?'apsara':'public')))return notify('版本不可用，请在介质与双域镜像检查兼容性。')
    if(draft.clusters.some(x=>!['Ready','CatalogOnly'].includes(p.wizard.releases[x.version])))return notify('请先按随包指南导入对应工具，刷新后再复算。')
    if(!p.inventory?.collected||!p.inventory.fresh)return notify('请先在安装向导采集受控库存。')
    if(draft.clusters.some(x=>!p.references.some(r=>r.slot===x.slot+'/lab'&&r.state==='Active')))return notify('所选目标需要有效的 lab 授权。')
    const prev=model
    await request('plan-deployment',{inventory:p.inventory.digest,wizard:draft})
    if(!model||model===prev)return
    const equal=(a,b)=>Object.keys(a).length===Object.keys(b).length&&Object.keys(a).every(k=>a[k]===b[k])
    const match=model.planning.history.find(h=>h.wizard&&h.wizard.hubMode===draft.hubMode&&
      h.wizard.clusters.length===draft.clusters.length&&h.wizard.clusters.every((c,i)=>equal(c,draft.clusters[i]))&&h.current)
    if(!match)return notify('未找到最新复算结果，请刷新后重试。')
    submitted=match.digest;step=6
  }
  if(cmd==='freeze'){
    const prev=model
    await request('freeze-install',{digest:id})
    if(!model||model===prev)return
    forgetDraft()
    clearDeployment()
  }
  render()
}

function intakeGuide(t){
  const id=t.subject, open=intake?.subject===id, aap=t.scope.executor==='AAP'
  const trigger=depButton('intake',open?'收起接入向导':'授权环境接入向导',id)
  const q=t.agent?.pricing
  const price=q?'<p class="agentResult">现场复算 · 库存 v'+q.version+' · '+q.demand.ecs+' 台 ECS / '+q.demand.cpu+' vCPU / '+q.demand.GiB+
    ' GiB 内存 / '+q.demand.diskGiB+' GiB 峰值磁盘 · 临时 Worker +1 · CSI 云盘申请 '+q.smokeGiB+' GiB / NAS '+q.demand.nasGiB+' GiB · 基线月估 '+cost(q.steadyFen)+' · 高峰每小时增量 '+cost(q.peakHourlyFen)+' · 原月估 '+cost(q.estimateFen)+' → 720 小时预留上限 '+cost(q.monthlyFen)+
    ' · 差额 '+cost(q.deltaFen)+' · 预留凭据 '+esc(q.capacity.slice(0,12))+' · 离线口径</p>':''
  const result=t.agent?'<p class="agentResult">已核验代理签名 · '+t.agent.count+' 项资产匹配 · 六阶段离线检查 · 有效至 '+
    esc(new Date(t.agent.expires*1000).toLocaleString())+'</p>':t.agentStale?'<p class="issue">回执过期或信任已变化，检查信任。有效期内进度为零可续签，重新复算并取得新回执。</p>':''
  const head='<div class="row">'+trigger+result+price+'</div>'
  if(!open)return head
  const i=intake.index, steps=['独立授权','库存对账',aap?'AAP 工作流':'Local 隔离','回传与归档']
  const body=[
    '<p>核对专用账号、网络、预算和恢复负责人。由复核员登记初次授权，再用 site-field.yml 的 inspect 验签冻结材料。</p>'+
    (t.ticket?'<p>配置 '+esc(t.config.slice(0,12))+' · 授权 '+esc(t.latestDigest.slice(0,12))+' · 任务单不含凭据</p>'+
      depButton('ticket','下载代理任务单',id,true,Date.now()>=t.expires*1000):'<p>仅在授权或续签有效、进度为零时提供任务单。</p>'),
    '<p>在操作机执行 discover。独立审核员核对资源归属后签署完整库存，再执行 reconcile。漏列、多出或类型冲突均须停止。按现场区名和规格执行 price，复核差额后 approve-capacity，再 reserve。</p>',
    aap?'<p>执行 flow、plan-flow 和独立签名 approve-flow。仅获准的隔离环境可用 create-flow 创建模板。逐作业演练 approve-job、restore-job 和 checkpoint。换只读身份运行 check-flow，核查审批节点和 Worker 权限。</p>':
      '<p>先运行 agent 并保留回执，再逐节点执行 approve-job、restore-job、local-record 和 checkpoint。只运行锁定的离线检查并签名记录，不连接云端。失联后使用 audit-job 对账，禁止重发。</p>',
    '<p>在受控操作机执行 agent。回执仅证明离线检查，不能启动安装。完成六阶段作业后用 prove-jobs 核对检查点，另行授权上游 live 回归，cluster-health 只读采集集群状态。资产审核员用 sign-measurements 签署测量结果。通过 index-evidence 和 evidence 复核后登记完成，再双签清零并取得 Portal 回执，完成双签验收和归档。</p>'+
    (t.ticket&&!t.agent&&!t.agentStale&&model.permissions.includes('site-agent')?
      '<div class="row"><input type="file" id="agentFile" aria-label="代理回执" accept=".json">'+depButton('agentImport','导入代理回执',id,true)+'</div>':'')
  ]
  return head+'<div class="intake"><div class="depSteps">'+steps.map((name,n)=>'<span class="'+(i===n?'current':'')+'">'+(n+1)+' · '+name+'</span>').join('')+
    '</div><h3>'+esc(t.scope.name)+' · '+steps[i]+'</h3>'+body[i]+'<div class="space"><small>操作指引 · 参见 docs/CLOSURE.md · NOT_TESTED</small><div class="row">'+
    depButton('intakeBack','上一步',id,false,!i)+depButton('intakeNext','下一步',id,false,i===3)+'</div></div></div>'
}

function sitePanel(p){
  const site=p.site
  const labels={Pending:'待现场授权',Authorized:'授权已登记',Renewed:'授权已续签',Running:'执行中',Expired:'授权过期',Completed:'已报告完成',
    Failed:'失败 · 先对账',Unknown:'状态未知 · 先对账',Reconciled:'已对账 · 待重新授权',Abandoned:'已终止',
    Revoked:'授权已撤销',Unverified:'未验签'}
  const canImport=site.trusted&&model.permissions.some(a=>a.startsWith('site-'))
  return '<section class="panel deployHero"><small>OPENSHIFT　/　实机安装</small>'+
    '<h2>现场授权与安装进度</h2><p>现场进度由签名记录更新。执行器联调只检查本地交付材料，独立记录进度，不会创建云资源。</p>'+
    '<button disabled>启动实机安装 · 尚未开放</button></section>'+
    '<section class="panel"><h2>交付与回传</h2><p>下载成功演练的签名回执，用 Ansible 在受控目录生成每个集群的 Inventory 和配置草案。复核员导入授权或撤销，原执行人导入进度或对账记录。</p>'+
    (site.trusted?'':'<p class="issue">请管理员配置独立的授权与执行公钥。</p>')+
    (canImport?'<div class="row"><input type="file" aria-label="签名事件" id="siteFile" accept=".json">'+
      depButton('siteImport',model.role==='reviewer'?'导入签名授权或撤销':'导入签名进度或对账','',true)+depButton('usage',model.role==='reviewer'?'导入双签释放证明':'导入签名用量')+(model.permissions.includes('site-review')?depButton('siteReview','导入双签验收记录'):'')+'</div>':'')+'</section>'+
    (site.targets.map(t=>{
      const s=t.scope, entry=p.receipts.find(e=>e.digest===s.receipt)
      const payload=entry.receipt.gate.reports?.payload?.summary?.[s.domain]
      return '<section class="panel siteTarget"><div class="space"><h2>'+esc(s.name)+'</h2>'+badge(labels[t.state],t.state==='Completed')+'</div>'+
        '<p>'+esc(s.domain)+' / '+esc(s.executor)+'　·　作业 '+esc(s.execution.slice(0,8))+'　·　'+t.completed+'/6 阶段　·　事件 #'+t.sequence+'　·　'+
        (payload?'冻结时已核对 '+payload.images+' 个 Payload 引用':'演练未绑定完整镜像报告')+'</p>'+
        '<div class="depSteps">'+p.wizard.stages.map((name,i)=>'<span class="'+(i<t.completed?'done':'')+'">'+(i<t.completed?'✓ ':i+1+'. ')+esc(name)+'</span>').join('')+'</div>'+
        (['Authorized','Renewed','Running'].includes(t.state)?'<p>授权版本 '+t.sequence+' · 检查点 '+t.completed+'/6 · 到期前由复核人签署 Renewed，更新当前摘要。'+
          (t.completed?'先 recover 核对下一作业，禁止从头派单。':'')+'</p>':
          ['Expired','Unknown','Failed','Reconciled'].includes(t.state)?'<p class="issue">暂停执行并保留额度。失联先登记 Unknown，对账后登记 Reconciled，再授权并核对检查点。</p>':'')+
        (t.expires?'<p>授权截止 '+esc(new Date(t.expires*1000).toLocaleString())+'</p>':'')+
        (['Failed','Unknown','Expired'].includes(t.state)?'<p class="issue">暂停后续操作，核对资源归属、远端作业和最后确认阶段。状态不明时禁止重放。</p>':'')+
        (t.state==='Completed'?'<p class="fieldReview">'+(t.review?'已复核 '+t.review.count+' 项双签证据 · '+t.review.jobs+' 个作业 · 末次检查点 '+esc(t.review.boundary.slice(0,12))+' · '+esc(t.review.digest.slice(0,12))+' · 仅核验材料':t.reviewStale?'用量或信任已变化，请重新核查':'六阶段已完成 · 等待双签清零与验收证据')+'</p>':'')+
        '<details class="fieldBaseline"><summary>首次实机验收 · '+(t.state==='Completed'?'核对验收证据':t.state==='Authorized'&&t.completed===0?(payload&&entry.receipt.gate.material.status==='Verified'?'可复核冻结材料':'需补齐签名交付材料'):'核对授权与进度')+'</summary>'+
        '<p>'+esc(t.scope.domain==='public'?'公有云 · Alibaba SDK 与实例账单':'Apsara · 原生 RPC 与签名费用清单')+'　/　'+esc(t.scope.executor==='Local'?'Local 隔离目录':'AAP 独立审批与接管审计')+'</p>'+
        '<p>接入顺序　核验冻结材料 → 只读身份与标签发现 → 独立审核归属 → 核对安装流程与 Worker 授权</p>'+
        '<p>交付源码、组合锁、配置与授权链须独立验签。'+(payload?'镜像报告已关联，仍需现场复核。':'缺少完整镜像报告。')+'</p>'+
        '<p>核对节点就绪、网络与身份、Worker 扩缩容及归属、CSI 读写与恢复、停用与卸载保护、费用与回收。离线结果均为 NOT_TESTED。</p></details>'+
        intakeGuide(t)+dispatchPanel(t)+
        '<details><summary>核对范围、事件链和交付摘要</summary><pre>'+esc(JSON.stringify(t,null,2))+'</pre></details>'+
        '<button data-download="receipt" data-id="'+entry.digest+'">下载签名交付回执</button></section>'
    }).join('')||'<section class="panel">暂无交付目标。请先完成一次新版部署演练。</section>')
}

function dispatchPanel(t){
  const r=t.run,u=t.usage,v=u?.observation
  const state={Queued:'排队中',Running:'联调中',Unknown:'状态未知 · 需对账',Failed:'失败 · 需对账',Stopped:'中断 · 需对账',Passed:'联调通过'}
  const event={...state,Renewed:'阶段凭据已轮换',Recovered:'失联后已匹配作业',Cancelling:'已请求取消',Cancelled:'已确认取消',Started:'开始',Accepted:'已受理',Succeeded:'通过',Checkpoint:'已记录'}
  const held=(r?.heldFen||0)+(u?.heldFen||0)
  const confirm=t.preview?'<details class="dispatchCheck"><summary>安装前最终检查</summary>'+
    '<p>已核对签名授权、配置摘要与当前可用预算。启动时重新复算冻结计划并逐阶段核对凭据。此操作仅联调执行器。</p>'+
    '<p>现场参数 '+t.parameterCount+' 项 · 按阶段签发凭据，剩余 30 秒时自动轮换</p>'+
    '<p>预计预留 '+cost(t.estimate)+' · '+esc(t.scope.executor)+' · 配置 '+esc(t.config.slice(0,12))+'</p>'+
    depButton('verifySite','确认并启动离线联调',t.preview,true)+'</details>':''
  return '<div class="dispatch"><div class="space"><b>执行器联调 · 离线</b><span>保留预算 '+cost(held)+'</span></div>'+
    (t.blocked?'<p>暂不能启动。请核对原执行身份、审核目录、授权及剩余容量。</p>':'')+confirm+
    (r?'<p>'+esc(state[r.state])+' · '+r.completed+'/6 · '+esc(r.id.slice(0,10))+'</p>'+
      (r.stopRequested&&r.state==='Running'?'<p>正在中止 · 待执行器确认</p>':'')+
      (['Unknown','Stopped','Failed'].includes(r.state)&&held?'<p class="issue">占用已保留，请核对作业、资源和账单。清零后需双签释放。</p>':'')+
      (!r.stopRequested&&['Queued','Running'].includes(r.state)&&model.permissions.includes('site-check-stop')?depButton('stopSite','中止联调并保留预算',r.id):'')+
      '<progress value="'+r.completed+'" max="6"></progress><details><summary>阶段日志 · '+r.logs.length+' 条</summary>'+
      r.logs.map(l=>'<p>'+esc(new Date(l.at*1000).toLocaleTimeString())+'　阶段 '+l.stage+' · '+esc(l.operation)+' · '+
        esc(event[l.status])+(l.remote?' #'+esc(l.remote):'')+'</p>').join('')+'</details>':'')+
    (u?.ack?depButton('releaseAck','下载 Portal 释放回执',t.subject,true):'')+
    (['Unknown','Revoked','Failed'].includes(t.state)?'<p class="issue">执行暂停。使用 audit-job 核对未决租约和检查点，账单不明时保留预留。终态须先隔离旧作业，再按 reconcile-job → approve-close → close-job 双签关闭租约。</p>':'')+
    (v?.meter?'<p>'+esc(v.meter.source||'现场网关')+' · '+esc(v.meter.domain)+' · '+esc(v.meter.cycle)+' UTC · '+v.meter.resources+' 个资源 · '+v.meter.pages+ (v.meter.source?' 份来源记录 · ':' 页 · ')+esc(new Date(v.captured*1000).toLocaleString())+'</p>':'')+
    (v?'<p>签名用量 #'+v.sequence+' · '+(v.released?'Portal 已双签释放 · 现场预留需独立核对':cost(v.monthlyFen)+(v.meter?' 本期已计费用 · ':' / 月 · ')+v.demand[0]+' ECS · '+v.demand[1]+' vCPU · '+v.demand[2]+' GiB 内存 · '+v.demand[3]+' GiB 磁盘')+'</p>':'<small>尚未导入现场用量</small>')+'</div>'
}

const lifecycle={Active:'可选',Deprecated:'即将退役',Blocked:'已禁用',Retired:'已退役'}
let mediaDomain='public', mediaArch='amd64'
function mediaReason(w,v,arch,domain){
  const m=w.media, row=m.matrix[v]
  if(!row)return '目录不可用或版本已移除'
  if(!['Active','Deprecated'].includes(row.state))return lifecycle[row.state]
  if(!row.targets.includes(arch)||!row.domains.includes(domain))return '超出兼容范围'
  const mirror=m.mirrors.find(x=>x.arch===arch&&x.domain===domain&&x.version===v)
  if(m.mirrors.length&&!mirror)return '缺少仓库核验'
  for(const kind of ['images','payload']){
    const r=w.gate.reports[kind]
    if(r.status==='Rejected')return '介质报告被拒绝'
    if(r.status==='Verified'&&(r.platform!==arch||r.versions[domain]!==v||
       (mirror&&r.releases[domain]!==mirror.digest)))return '介质报告不符'
  }
  return ''
}
let mediaPoll
function poolPanel(p){
  const size=n=>n<1048576?n.toLocaleString()+' B':(n/1048576).toLocaleString(undefined,{maximumFractionDigits:1})+' MiB'
  const button=(key,name,value)=>model.permissions.includes(key)?
    '<button data-action="'+key+'" data-value="'+esc(value)+'">'+name+'</button>':''
  const rate=p.hits+p.fills?(100*p.hits/(p.hits+p.fills)).toFixed(1)+'%':'暂无样本'
  let html='<section class="panel" id="media-pool"><div class="space"><h2>共享容量与清理</h2><button data-refresh>刷新水位</button></div>'+
    '<p>本租户命中率 '+rate+' · 复用 '+p.hits+' 次，入库 '+p.fills+' 次 · 节省传输 '+size(p.saved)+' · 不含巡检</p>'
  const svc=p.service
  const labels={Queued:'等待校验',Verifying:'后台校验中',Committing:'正在复核',Completed:'已完成',Interrupted:'中断待核实',Failed:'校验未通过',
    Normal:'水位正常',Warning:'容量预警',Critical:'容量危险',Unavailable:'暂时不可用',Released:'已回收',Recheck:'核实文件与授权',Revoked:'授权已失效',
    FeedRestored:'外部依赖已恢复',WaterRestored:'水位已恢复',Blocked:'外部依赖异常',Verified:'外部清单已验签',
    Delayed:'告警长期积压',Stalled:'投递暂停或目标变化',Clear:'积压已解除',BacklogRestored:'队列已恢复',
    PrimaryFault:'主检查点历史异常',ReplicaFault:'异地历史不一致',HistoryFault:'历史摘要不匹配',Healthy:'巡检通过',
    CheckpointRestored:'检查点已恢复',Pending:'等待首次巡检',Stale:'巡检超时',Disabled:'未配置',
    CheckMissing:'提交中断 · 文件缺失，须对账',CheckPresent:'提交中断 · 保留文件，须复核'}
  const c=svc.continuity,feed=c.feed
  html+='<h3>外部集群依赖</h3><p role="status">'+({Disabled:'未配置 · 沿用本地与人工清单',Verified:'已验签',Blocked:'等待有效清单 · 暂停清理'}[feed.state])+
    ' · 最近导入 '+feed.clusters+' 个集群 · 版本 '+feed.revision+(feed.expires?' · 到期 '+esc(feed.expires):'')+'</p>'+
    '<p>'+(feed.source==='ACM'?'ACM · 校验双版本文件图':'文件清单 · 采集方负责完整性')+' · 独立检查点 '+({Matched:'已匹配',Missing:'缺失或不匹配',Disabled:'未配置'}[feed.guard])+(feed.offsite?' · 要求异地副本匹配':'')+'</p>'+
    '<p>检查点巡检 · '+esc(labels[c.patrol.state]||c.patrol.state)+(c.patrol.checked?' · '+esc(c.patrol.checked):'')+'</p>'+
    '<h3>'+(c.gateway?'企业告警网关':'离线通知')+'</h3><p>'+ (Object.entries(c.subscriptions).map(([name,topics])=>esc(name)+'（'+topics.map(t=>({Water:'水位',Feed:'清单',Recovery:'恢复',Cleanup:'回收',Checkpoint:'检查点',Backlog:'积压'}[t])).join('、')+'）').join(' · ')||'未订阅')+
    ' · 已投递 '+c.sent+' · 待投递 '+c.pending+' · 其中重试 '+c.retry+'</p>'+
    '<p>已确认消费 '+c.acked+' · '+(c.retentionDays?'确认后保留至少 '+c.retentionDays+' 天':'未启用自动清理事件')+'</p>'
  if(c.gateway) html+='<p>本租户投递上限 '+c.perSecond+' 次/秒 · 失败后退避 5 至 320 秒</p>'
  const failures={Timeout:'请求超时',Receipt:'回执无效',Transport:'连接异常',Expired:'投递租约失效'}
  html+=c.dispatch.map(q=>'<p>'+esc(q.subscription)+' · 积压 '+q.pending+' 条 · 队首已尝试 '+q.attempts+' 次 · '+
    '队首等待 '+q.ageSeconds+' 秒 · '+(q.overdue?'超过积压阈值 · ':'')+
    (q.blocked?'目标或订阅变化，请核对原配置':q.active?'投递中':q.held?'已暂停 · 待复核 '+(failures[q.failure]||'')+
      button('redrive-alert','复核并重试',q.redrive):(failures[q.failure]||'等待投递')+' · 最早 '+q.waitSeconds+' 秒后可投递')+'</p>').join('')
  const {watch,transfer,route,share,sentinel,custody}=c.operations||{}
  const faults={Backlog:'告警积压',Checkpoint:'检查点异常',Feed:'清单异常',Water:'容量异常',Missing:'心跳缺失',Invalid:'心跳无效',Stale:'心跳超时'}
  const unavailable='未配置或记录缺失、失效，请核查独立操作端'
  if(watch||transfer||route||share||sentinel||custody) html+='<h3>介质接管</h3>'
  if(watch) html+='<p>独立监控 · '+(watch.rejected?unavailable:
    (watch.faults.map(k=>faults[k]).join('、')||'心跳正常')+' · 待发送 '+watch.pending+' · 保留 '+watch.retained+' · 已清理 '+watch.purged+' · '+esc(new Date(watch.checked*1000).toISOString()))+'</p>'
  if(sentinel) html+='<p>观察机巡检 · '+(sentinel.rejected?unavailable:
    (sentinel.faults.map(k=>({ObserverMissing:'观察记录缺失',ObserverInvalid:'观察记录无效',ObserverStale:'观察机失联',ObserverPending:'观察机投递积压'})[k]).join('、')||'观察机正常')+' · 巡检通知待发送 '+sentinel.pending)+'</p>'
  if(custody) html+='<p>异地链头 · '+(custody.rejected?'签名或外部摘要未核实':
    (custody.matched?'签名与当前链头相符':'已验签，当前链头不符或缺失')+' · '+esc(new Date(custody.preserved*1000).toISOString())+(custody.rotated?' · 双签轮换':'')+' · 当前公钥 '+esc(custody.key.slice(0,12))+
    (custody.sequence===undefined?' · 未接台账':custody.sequence?' · 外部台账第 '+custody.sequence+' 条已匹配':' · 台账未匹配，请暂停并核查')+
    ' · 完整历史请在保全端复核')+'</p>'
  if(share) html+='<p>共享卷预检 · '+(share.rejected?unavailable:
    (share.mode==='Pair'?'双节点回执已验签，接管前复核任务匹配':'同机演练，不能用于接管')+' · '+esc(new Date(share.checked*1000).toISOString()))+'</p>'
  if(transfer) html+='<p>持久传输 · '+(transfer.rejected?unavailable:
    '任期 '+transfer.epoch+' · '+(transfer.expired?'租约到期，核对后接管':{Running:'写入中',Paused:'已暂停',Complete:'已校验发布'}[transfer.status])+
    ' · '+transfer.offset+' / '+transfer.size+' 字节 <progress value="'+transfer.offset+'" max="'+transfer.size+'"></progress>')+'</p>'
  if(route) html+='<p>双域切换 · '+(route.rejected?unavailable:
    '第 '+route.generation+' 代 · '+{Testing:'复验中，禁止取用',Active:'复验通过',Reverted:'已回退'}[route.status]+
    ' · '+esc(new Date(route.checked*1000).toISOString()))+'</p>'
  if(route?.head) html+='<p>切换审计摘要 · <code>'+esc(route.head)+'</code> · 请与独立留存记录核对</p>'
  const recon=c.reconciliation
  html+='<h3>跨域库存对账</h3>'
  if(!recon||recon.rejected) html+='<small>'+(recon?'报告过期或无效，请重新对账':'未加载对账报告')+'</small>'
  else html+='<p role="status">'+(recon.consistent?'两域符合签名清单':'发现差异，暂停使用该副本')+
    ' · 共有对象通过 '+recon.both+' / '+recon.common+' · '+esc(new Date(recon.checked*1000).toISOString())+'</p>'+
    ['public','apsara'].map(k=>{const d=recon[k];return '<p>'+(k==='public'?'公有云':'Apsara')+
      ' · 通过 '+d.valid+' / '+d.expected+' · 缺失 '+d.missing+' · 损坏 '+d.corrupt+' · 额外 '+d.extra+'</p>'}).join('')
  if(recon?.differences&&!recon.consistent){
    html+='<details><summary>定位差异 · 每类最多显示 5 项</summary>'+
      ['public','apsara'].map(k=>Object.entries(recon.differences[k]).map(([type,ids])=>ids.length?
        '<p>'+esc(k)+' · '+({missing:'缺失',extra:'额外',corrupt:'损坏'}[type])+'</p>'+
        ids.map(id=>'<code style="overflow-wrap:anywhere">'+esc(id)+'</code><br>').join(''):'').join('')).join('')+
      '<p>通过 media-remedy.yml 生成计划，独立签名审批后在新目录修复并复验。</p></details>'
  }
  const metrics=c.measurements
  html+='<h3>离线接管演练</h3>'+(metrics&&!metrics.rejected?
    '<p>合成文件 '+metrics.files.toLocaleString()+' 个 · '+size(metrics.bytes)+' · 扫描 '+metrics.scanSeconds+' 秒 · 校验 '+metrics.verifySeconds+' 秒</p>'+
    (metrics.restoredFiles?'<p>全量恢复 '+metrics.restoredFiles.toLocaleString()+' 个文件 · '+metrics.hardlinks+' 个硬链接 · '+
      (metrics.transport==='ssh'?'SSH 中继往返':'本机传输')+' '+metrics.transferSeconds+' 秒 · 重建 '+metrics.restoreSeconds+
      ' 秒 · 复验 '+metrics.rehashSeconds+' 秒</p><p>Portal 切换 '+metrics.switchSeconds+' 秒 · 重启至可读 '+metrics.restartSeconds+' 秒</p>':
      '<p>旧版报告，未包含全量文件恢复</p>')+
    '<p>实测恢复时间 '+metrics.rtoSeconds+' 秒（RTO 对照） · 恢复点间隔 '+metrics.rpoSeconds+' 秒（RPO 对照） · 未恢复探针 '+metrics.lostCanaries+' 条</p>':
    '<small>'+(metrics?'演练报告校验失败':'尚未加载演练报告')+'</small>')
  if(metrics?.rounds) html+='<h4>重复重建 · '+metrics.rounds.length+' 轮</h4><p>限速 '+metrics.rateMiB+
    ' MiB/s · '+metrics.parts+' 段 · 最短 '+metrics.minimum+' 秒 · 中位数 '+metrics.median.toFixed(3)+' 秒 · 最长 '+metrics.maximum+' 秒</p>'+
    metrics.rounds.map((r,i)=>'<p>第 '+(i+1)+' 轮 · 重建至可读 '+r.rebuildSeconds+' 秒 · 传输 '+r.transferSeconds+
      ' 秒 · 续传复用 '+size(r.resumedBytes)+'</p>').join('')
  html+='<div id="media-activity"><h3>近 24 小时 · 增量统计</h3>'+
    '<p>维护依赖 '+svc.current+' 项 · 回滚依赖 '+svc.rollback+' 项 · 另保留冻结计划与人工清单</p>'+
    (svc.windows.length?'<details><summary>查看 '+svc.windows.length+' 个活跃时段</summary>'+
      svc.windows.map(w=>'<p>'+esc(w.hour)+' · 复用 '+w.hits+' · 入库 '+w.fills+' · 节省 '+size(w.saved)+'</p>').join('')+'</details>':'<small>暂无访问记录</small>')+
    '<h3>告警与恢复事件</h3>'+(svc.alerts.map(e=>'<p>'+esc(labels[e.detail]||e.detail)+' · '+esc(e.at)+'</p>').join('')||'<small>暂无事件</small>')+
    '<h3>双域交接回执</h3>'+(svc.handoff?'<p>上次验签 '+esc(svc.handoff.verified)+' · 仅代表当时的副本</p>'+
      svc.handoff.domains.map(d=>'<p>'+(d.domain==='public'?'阿里云公有云':'Apsara 专有云')+' · '+esc(d.version)+' / '+esc(d.arch)+' · '+d.objects+' 项 · '+size(d.bytes)+' · '+esc(d.inventory.slice(0,16))+'</p>').join(''):
      '<small>未登记双域副本。由管理员通过 Ansible 验签，无需上传文件。</small>')+'</div>'
  if(p.status==='Ready'){
    html+='<small>'+(p.measured?'容量采样 '+esc(p.measured):'当前目录统计')+' · 审批时重新核算</small>'
    const m=p.limits,c=m.parts,b=p.preview,i=b.item
    const state={Critical:'危险 · 暂停新增并核查空间',Warning:'预警 · 检查配额',Normal:'正常'}[m.water]
    const pending=p.tasks.some(t=>['Requested','Approved'].includes(t.phase))
    html+='<div class="depGrid"><div><b>共享池 '+size(m.total)+' / '+size(m.capacity)+'</b><br>总预留 '+size(m.poolReserved)+' · 安全余量 '+size(m.reserve)+'</div>'+
      '<div><b>本租户 '+size(m.used)+' / '+size(m.quota)+'</b><br>本租户预留 '+size(m.reserved)+' · 可新增 '+size(m.available)+'</div>'+
      '<div role="status"><b>'+state+' · '+m.percent+'%</b><br><progress max="100" value="'+Math.min(m.percent,100)+'"></progress></div></div>'+
      '<p>内容 '+size(c.sha256)+' · 暂存 '+size(c.staging)+' · 断点 '+size(c.partial)+' · 归档 '+size(c.archives)+' · 还原及其他 '+size(c.restored+c.other)+'</p>'+
      '<h3>清理预览</h3><p>保留 '+p.retention/3600+' 小时 · 审批后宽限 '+p.grace/60+' 分钟 · '+(p.enabled?'每次仅处理最早一项':'只读，回收已关闭')+'</p>'+
      (b.blocked?(b.reason==='Feed'?'请核查外部清单、独立检查点及有效期':'任务或租约尚未结束，暂停清理'):'可申请 '+b.count+' 项 · '+size(b.bytes))+
      (i?'<p>下一项 <code>'+esc(i.digest)+'</code> · '+size(i.size)+' · 最后使用 '+esc(i.touched)+'</p>'+
        (p.enabled&&!pending?button('request-storage','申请回收一项',i.revision):''):'')
  }else html+='<p>'+(p.status==='Disabled'?'未配置共享池策略，回收关闭':'策略、存储或库存异常，请先对账。禁止回收。')+'</p>'
  const phases={Requested:'等待复核',Approved:'已批准',Rejected:'已驳回',Expired:'已过期',Cancelled:'已撤回',Released:'已回收'}
  return html+p.tasks.map(t=>{
    const job=svc.checks[t.id], valid=p.enabled&&p.preview?.item?.revision===t.item.revision
    const progress=job?'<p data-verification="'+job.state+'">'+esc(labels[job.state])+' · 第 '+job.epoch+' 次领取 · '+size(job.verified)+' / '+size(t.item.size)+'</p><progress value="'+job.verified+'" max="'+t.item.size+'"></progress>':''
    return '<div class="panel" data-cleanup="'+t.phase+'"><b>'+phases[t.phase]+' · '+size(t.item.size)+'</b>'+progress+'<p><code>'+esc(t.item.digest)+'</code></p>'+
      '<small>申请 '+esc(t.id)+' · 授权截止 '+esc(t.expires)+(t.eligible?' · 可执行时间 '+esc(t.eligible):'')+'</small><div class="row">'+
      (t.phase==='Requested'&&!t.mine?((valid?button('approve-storage','批准回收',t.id):'')+button('reject-storage','驳回',t.id)):'')+
      (t.mine&&['Approved','Requested'].includes(t.phase)?button('cancel-storage','撤回申请',t.id):'')+
      (!job&&valid&&t.mine&&t.phase==='Approved'&&t.due?button('release-storage','复核并永久回收',t.id):'')+'</div></div>'
  }).join('')+'</section>'
}

function batchPanel(batch){
  clearTimeout(mediaPoll)
  const stage={Review:'申请复核',Dispatch:'调度检查',Validate:'归档校验',Validated:'归档已校验',Restore:'还原入库',Restored:'内容已入库',Verify:'库存对账',Complete:'目录已生成'}
  const phase={Requested:'待复核',Rejected:'已驳回',Queued:'已预留 · 排队中',Running:'正在还原',Succeeded:'入库完成',Failed:'失败 · 需重新申请',Expired:'授权过期',Cancelling:'取消中',Cancelled:'已取消'}
  const size=n=>n<1048576?n.toLocaleString()+' B':Math.ceil(n/1048576).toLocaleString()+' MiB'
  const action=(key,name,value)=>model.permissions.includes(key)?
    '<button data-action="'+key+'" data-value="'+esc(value)+'">'+name+'</button>':''
  const list=s=>s.targets.map(t=>esc(t.name)+' · '+esc(t.domain)+' · '+esc(t.version)+' / '+esc(t.arch)+' · 工具 '+esc(t.executionArch)).join('<br>')
  const running=batch.tasks.some(t=>['Running','Queued','Cancelling'].includes(t.phase))
  const hashing=Object.values(model.planning.mediaStorage.pool.service.checks).some(j=>['Queued','Verifying','Committing'].includes(j.state))
  if(running||hashing)mediaPoll=setTimeout(()=>{if(model&&tab==='media'&&!busy)request()},3000)
  const current=batch.status==='Ready', s=batch.summary,n=batch.need
  const blocked=running||batch.tasks.some(t=>t.phase==='Requested'&&t.revision===batch.revision)
  return '<section class="panel" id="media-batches"><div class="space"><h2>离线同步任务</h2><button data-refresh>刷新进度</button></div>'+
    (!current?'<p>'+(batch.status==='Missing'?'管理员尚未配置归档批次':'归档策略或签名索引待复核')+'</p>':
    '<p>'+list(s)+'</p><div class="depGrid"><div><b>'+s.archives+' 份归档 · '+s.objects+' 个文件</b><br>含工具 '+s.tools+' 项，去重节省 '+size(s.saved)+'</div>'+
    '<div><b>缺 '+n.missing+' 项 · '+size(n.download)+'</b><br>暂存 '+size(n.scratch)+' · 峰值 '+size(n.peak)+'</div>'+
    '<div><b>可用 '+size(n.available)+'</b><br>'+(n.shortfall?'空间不足 '+size(n.shortfall):'复核通过后预留')+'</div></div>'+
    '<p>批次 '+esc(batch.revision.slice(0,16))+' · 源文件由管理员配置，目标共享同一租户库存。</p>'+
    (!blocked&&!n.shortfall?action('request-media','申请同步',batch.revision):''))+
    batch.tasks.map(t=>'<div class="panel" data-media-phase="'+t.phase+'"><div class="space"><b>'+phase[t.phase]+' · '+stage[t.stage]+'</b><small>'+esc(t.id)+' · 批次 '+esc(t.revision.slice(0,16))+'</small></div>'+
      '<small>'+list(t.summary)+'</small><p><progress value="'+t.completed+'" max="'+t.summary.objects+'"></progress> '+t.completed+' / '+t.summary.objects+
      ' · 申请峰值 '+size(t.summary.estimate.peak)+' · 当前预留 '+size(t.reserved)+(t.admitted?' · Job 已准入，未调度':'')+'</p>'+
      '<small>授权截止 '+esc(t.expires)+' · 更新 '+esc(t.updated)+'</small><div class="row">'+
      (t.phase==='Requested'?((current&&t.revision===batch.revision&&!running&&!n.shortfall?action('approve-media','批准并预留',t.id):'')+
      action('reject-media','驳回',t.id)):'')+
      (t.mine&&['Requested','Queued','Running'].includes(t.phase)?action('cancel-media','取消任务',t.id):'')+'</div></div>').join('')+
      '<small>审批与申请须由不同身份完成。显示最近 12 条，运行时每 3 秒刷新。入库结果不授予安装权限。</small></section>'
}
function storagePanel(){
  const s=model.planning.mediaStorage,v=s.volume
  const labels={PVC:'共享文件卷',OCI:'OCI 仓库',OSS:'阿里云 OSS',S3:'S3 兼容存储'}
  const cards=Object.entries(s.stores).map(([k,x])=>
    '<div><b>'+labels[k]+' · '+x.ready+' / '+x.total+'</b><br><small>'+
    (k==='OCI'?'清单核验':'已核验 '+(x.bytes/1048576).toFixed(1)+' MiB')+
    '　运行 '+x.active+'　待复核 '+x.stale+'　失败 '+x.failed+'</small></div>').join('')
  return '<section class="panel" id="media-storage"><h2>介质库存与引用</h2><p>'+
    (v?'Operator 演练 · RWX '+esc(v.capacity)+' · '+esc(v.phase)+' · 临时卷上限 '+esc(v.scratch)+' · 读写隔离已预检':
       '独立模式 · 准备机库存通过 Ansible 核对')+'</p><div class="depGrid">'+cards+'</div>'+
    '<p>载荷文件清单 · '+({Verified:'已验签',Rejected:'复核失败',Missing:'待导入'}[s.preflight.status])+
    ' · 安装向导按目标域、版本和架构估算缺口</p>'+
    '<p>'+s.plans+' 个冻结计划保护 '+s.protected+' 个不同摘要</p>'+
    '<small>按租户统计最近一小时核验结果。引用可先于文件登记。卷预检不能证明实际挂载，仓库清单不计入文件容量。</small></section>'
}
function media(){
  const w=model.planning.wizard,m=w.media,p=w.pins
  const stamp=t=>t?esc(new Date(t*1000).toISOString().replace('T',' ').slice(0,16))+' UTC':'未设置'
  const state={Rejected:'目录验签或有效期检查失败，暂停部署',Verified:'已验签 · 修订 '+m.sequence,Builtin:'内置目录'}
  const rows=Object.entries(m.matrix).map(([v,r])=>{
    const reason=mediaReason(w,v,mediaArch,mediaDomain)
    const mirror=m.mirrors.find(x=>x.arch===mediaArch&&x.domain===mediaDomain&&x.version===v)
    return '<section class="panel" data-release-row><div class="space"><h3>OpenShift '+esc(v)+'</h3><b>'+esc(reason||lifecycle[r.state])+'</b></div>'+
      '<p>kubectl '+esc(r.kubectl)+' · '+esc(cacheLabel[w.releases[v]]||'不可用')+' · '+(reason?'暂停选择':m.methods[mediaDomain].join(' / ')+' · Local / AAP')+'</p>'+
      '<small>预警 '+stamp(r.warnAt)+'　退役 '+stamp(r.retireAt)+'<br>仓库摘要 '+(mirror?esc(mirror.digest.slice(0,23))+'…':'未提供')+'</small></section>'
  }).join('')
  const candidates=m.discoveries.filter(x=>x.arch===mediaArch)
  return '<div id=mediaV2></div><details id=rawMedia'+(document.getElementById('rawMedia')?.open?' open':'')+'><summary>正式介质库存、共享容量与清理、兼容性矩阵及更新说明</summary><section class="panel"><div class="space"><h2>'+state[m.status]+'</h2><button data-tab="deploy">进入安装向导 →</button></div>'+
    '<p>目录到期 '+stamp(m.expires)+' · 工具运行架构 '+esc(w.gate.environment?.arch||'待核对')+' · 仅离线演练</p>'+
    '<small>签名报告　镜像 '+esc(w.gate.reports.images.status)+'　完整载荷 '+esc(w.gate.reports.payload.status)+'　·　仓库检查仅覆盖清单与平台配置。</small></section>'+
    storagePanel()+poolPanel(model.planning.mediaStorage.pool)+batchPanel(model.planning.mediaStorage.batch)+'<section class="panel"><h2>兼容性矩阵</h2><p>本地准入策略 · CAPI '+esc(p.capa.tag)+' · CSI '+esc(p.csi.tag)+' · CCM '+esc(p.ccm)+'</p>'+
    '<div class="row"><label>云环境 '+selectBox('media-domain',['public','apsara'],mediaDomain,{public:'阿里云公有云',apsara:'Apsara'})+'</label>'+
    '<label>目标架构 '+selectBox('media-arch',w.architectures,mediaArch)+'</label></div></section>'+
    '<div id="release-matrix">'+(rows||'<p>请管理员检查目录和信任公钥。</p>')+'</div>'+
    '<section class="panel"><h2>发行候选 · '+candidates.length+'</h2><p>在线发现的版本须经管理员审核，添加工具锁后才能进入矩阵。</p>'+
    candidates.map(x=>'<p>'+esc(x.version)+' · '+esc(x.channel)+' · '+(m.matrix[x.version]?'已列入矩阵':'待审核')+' · '+esc(x.digest.slice(0,23))+'…</p>').join('')+
    '<details><summary>如何更新离线介质</summary><p>准备机通过 releases.yml 获取、审核和签发目录。管理机按随包指南导入目录，再按运行架构导入客户端包，刷新数据后复算计划。请勿上传密钥。</p></details></section></details>'
}
document.addEventListener('change',e=>{
  if(tab!=='media')return
  if(e.target.id==='media-domain')mediaDomain=e.target.value
  else if(e.target.id==='media-arch')mediaArch=e.target.value
  else return
  render()
})
