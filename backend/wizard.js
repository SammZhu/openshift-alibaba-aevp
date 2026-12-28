'use strict'
const componentNames={fleet:'多集群管理',delivery:'应用交付',automation:'自动化执行'}
const strategyNames={Native:'本地原生',Existing:'接入已有实例',External:'连接外部实例',Install:'模拟安装',Disabled:'停用集成',Mock:'仅预览'}
const scenarioNames={ready:'已有客户实例',empty:'空白环境',foreign:'归属冲突',unsupported:'未验证版本',missing:'缺少必需接口',unhealthy:'健康检查失败',interrupt:'首步后中断'}
const phaseNames={Ready:'就绪',Blocked:'已阻止',AwaitingApproval:'待复核',Approved:'已批准',Rejected:'已驳回',Failed:'中断待恢复',Complete:'演练完成'}
const messages={foreign:'实例属于其他租户',ownership:'禁止接管已有资源',missing:'未发现实例',identity:'实例身份或提供方不符',unhealthy:'服务未就绪',
  version:'不在样例版本范围',disabled:'已停用',policy:'未发现治理扩展',search:'未发现 Search',
  gitopscluster:'未发现 ACM GitOpsCluster 桥接',gateway:'无 AAP 网关，使用 AWX 直连接口'}
const selectBox=(id,choices,value,names={},locked=false)=>'<select id="'+id+'" '+(locked?'disabled':'')+'>'+
  choices.map(x=>'<option value="'+esc(x)+'" '+(x==='Native'?'disabled ':'')+
  (value===x?'selected':'')+'>'+esc(names[x]||x)+'</option>').join('')+'</select>'
const productNames={Direct:'直接清单',Manual:'手动交付',Local:'本地 Ansible',OpenShiftGitOps:'OpenShift GitOps',ArgoCD:'Argo CD'}
const stateNames={Basic:'基础',Enhanced:'已接入',Blocked:'阻塞',Disabled:'已停用',Preview:'仅预览',Pending:'待生效'}
function architectureNote(p){
  const a=p.architecture
  const options=a.supported.map(cpu=>cpu.toUpperCase()+(cpu===a.recommended?'（推荐）':'')).join(' / ')
  const server=a.supported.includes(a.server)?a.server.toUpperCase():'未适配'
  return '<p data-architecture>AEVP 管理机 · '+esc(options)+'<br>当前 Portal 服务端 · '+esc(server)+
    '。Standalone 的 PostgreSQL 16 随 Podman 宿主机自动选择镜像。</p>'
}
function welcome(){
  const p=model.platform
  return '<div class="panel space start"><div><small>'+p.runtime+' · 离线演练</small><h2>'+p.profile+
    (p.plan?' · '+phaseNames[p.plan.phase]:' · 默认配置')+'</h2>'+architectureNote(p)+'</div><div class="row">'+
    '<button data-tab="quick" class="primary">快速开始</button><button data-tab="platform">平台集成</button></div></div>'
}
function quick(){
  const p=model.platform
  const current=p.profile==='Lite'&&p.plan?.phase==='Complete'
  const action=current?'<button class="primary" data-tab="jobs">选择演练目标</button>':
    button('lite',p.plan?'提议切换到 Lite':'启用 Lite','',true)
  return '<div class="panel"><h2>Lite · 本机快速开始</h2><p>使用当前租户和内置的公有云、Apsara 样例。无需管理平台账号。</p>'+architectureNote(p)+
    '<div class="entry"><b>01　确认项目</b><span>'+model.account+' / storefront · '+p.runtime+'</span></div>'+
    '<div class="entry"><b>02　使用原生能力</b><span>直接清单 · 手动交付 · 本地 Ansible</span></div>'+
    '<div class="entry"><b>03　选择目标</b><span>初始化完成后，在作业与发布中选择单个目标。</span></div>'+
    (p.plan&&!current?'<div class="limitation">切换会替换当前计划并暂停发布，需复核员重新批准。模拟库存保留。</div>':'')+
    '<div class="row topgap">'+action+'<button data-tab="platform">自定义集成</button></div></div>'+capabilityPanel()
}
function capabilityPanel(){
  const p=model.platform
  const rows=p.capabilities.map(r=>{
    const basic={fleet:'直接核对身份与就绪状态，无跨集群策略和搜索',delivery:'单目标手动演练，无持续同步',automation:'本地任务队列与固定检查，无远程执行器'}
    const detail=r.state==='Basic'?basic[r.component]:r.features.length?r.features.join(' / '):'当前未开放此能力'
    return '<div class="entry"><div><b>'+componentNames[r.component]+' · '+(productNames[r.provider]||esc(r.provider))+
      '</b><small>'+esc(detail)+'</small></div>'+badge(stateNames[r.state],r.features.length>0)+'</div>'
  }).join('')
  return '<section class="panel topgap"><div class="space"><h2>能力与限制</h2>'+badge(p.deliveryEnabled?'可演练交付':'发布暂停',p.deliveryEnabled)+'</div>'+
    rows+'<small>仅按所选来源检查。接入故障不会自动切回本地。</small></section>'
}
function syncStrategy(c){
  const local=$('provider-'+c).value===model.platform.native[c].provider
  const mode=$('strategy-'+c)
  mode.disabled=local
  mode.value=local?'Native':'Existing'
}
document.addEventListener('change',e=>{
  if(e.target.id.startsWith('provider-'))syncStrategy(e.target.id.slice(9))
})
function preset(value){
  for(const [c,providers] of Object.entries(model.platform.providers)){
    $('provider-'+c).value=providers[value==='lite'?2:value==='community'?1:0]
    syncStrategy(c)
  }
}
function wizardInput(){
  const selection={}
  for(const c of Object.keys(componentNames)){
    selection[c]={provider:$('provider-'+c).value,strategy:$('strategy-'+c).value}
  }
  return {selection,scenario:$('scenario').value}
}
function platform(){
  const {plan,providers,strategies,scenarios,creates,resources}=model.platform
  const engineer=model.permissions.includes('discover')
  const phase=plan?.phase
  const stage=!plan||phase==='Blocked'?0:phase==='AwaitingApproval'||phase==='Rejected'?1:phase==='Complete'?3:2
  const steps='<div class="panel numbers">'+['组件发现','复核计划','初始化','结果核对'].map((v,i)=>
    '<div class="metric">'+badge('0'+(i+1)+' · '+v,i<=stage)+'</div>').join('')+'</div>'
  const picker=engineer?'<section class="panel topgap"><div class="space"><h2>组件与接入方式</h2><div class="row">'+
    '<button data-action="preset" data-value="lite">Lite</button><button data-action="preset" data-value="enterprise">企业版</button><button data-action="preset" data-value="community">社区版</button></div></div>'+
    Object.entries(componentNames).map(([c,label])=>'<div class="entry"><b>'+label+'</b><label>产品 '+
      selectBox('provider-'+c,providers[c],plan?.selection[c].provider||model.platform.native[c].provider,productNames)+'</label><label>模式 '+
      selectBox('strategy-'+c,strategies,plan?.selection[c].strategy||'Native',strategyNames,
        !plan||plan.selection[c].strategy==='Native')+'</label></div>').join('')+
    '<div class="entry"><label>模拟环境 '+selectBox('scenario',scenarios,plan?.scenario||'ready',scenarioNames)+'</label>'+
    button('discover','发现组件并生成计划','',true)+'</div>'+
    '<small>可逐项混用。重新发现将替换本租户当前计划，原审批失效。不会删除已创建的模拟资源。</small></section>':''
  const intro=capabilityPanel()+'<div class="feedback">离线模拟 · 原生能力只读取本机数据，外部组件仅访问本机 Mock Server。版本范围和能力属于测试样例。已有与外部实例只读，缺少可选组件时显示限制。</div>'
  if(!plan)return steps+intro+picker+'<p>等待工程师生成初始化计划。</p>'
  const actions=phase==='AwaitingApproval'?
    button('accept-plan','批准计划',plan.digest,true)+button('reject-plan','驳回',plan.digest):
    ['Approved','Failed','Complete'].includes(phase)?button('initialize',phase==='Failed'?'继续未完成步骤':phase==='Complete'?'复核幂等性':'执行已批准计划',plan.digest,true):''
  const rows=plan.steps.map(s=>{
    const ok=plan.completed.includes(s.component)
    const owner=s.resultUID?model.account:s.resource?.owner
    const ownership=owner==='customer'?'客户自管':owner==='other'?'其他租户':owner?'当前租户 '+owner:'无'
    const warnings=s.warnings.map(w=>messages[w]||w)
    const blockers=s.blockers.map(b=>messages[b]||'缺少 '+b)
    return '<div class="entry"><div><b>'+esc(s.provider)+' '+esc(s.version)+'</b><small>'+componentNames[s.component]+' · '+
      strategyNames[s.strategy]+' · '+esc(s.path||'未探测')+'</small><small>资源归属 · '+esc(ownership)+'　资源 UID · '+esc(s.resultUID||s.resource?.uid||'无')+'</small>'+
      '<small>'+esc(s.capabilities.join(' / '))+'</small></div>'+
      badge(blockers.length?'已阻止':ok?'已完成':s.strategy==='Disabled'?'跳过':'已检查',ok)+
      (blockers.length?'<div class="issue">'+esc(blockers.join(' · '))+'</div>':'')+
      (warnings.length?'<div class="limitation">'+esc(warnings.join(' · '))+'</div>':'')+'</div>'
  }).join('')
  return steps+intro+picker+'<section class="panel topgap"><div class="space"><h2>计划 '+plan.digest.slice(0,12)+'</h2>'+
    badge(phaseNames[phase],phase==='Complete'||phase==='Approved')+'</div><p>'+scenarioNames[plan.scenario]+
    ' · 尝试 '+plan.attempts+' 次 · 累计模拟创建 '+creates+' 个资源</p>'+rows+
    (plan.blockers.includes('no-components')?'<p>至少选择一项原生能力或集成。</p>':'')+
    '<div class="row">'+actions+'</div><details><summary>平台资源及状态 · '+resources.length+' 个对象</summary>'+
    '<pre>'+esc(JSON.stringify(resources,null,2))+'</pre></details></section>'
}

// On slow forwarded connections load dependencies in order and retry only failed assets.
if(document.currentScript?.hasAttribute('data-portal-boot')){
  (async()=>{
    const enter=document.getElementById('login')
    for(const file of ['deploy','media-center','acm','fleet','scans','performance','alerts','explorer','automation','cloud','app','multi']){
      let loaded=false
      for(let attempt=0;attempt<3&&!loaded;attempt++){
        enter.textContent=attempt?'连接中断，正在重试…':'正在加载工作区…'
        loaded=await new Promise(resolve=>{
          const script=document.createElement('script')
          script.src='/'+file+'.js'
          script.onload=()=>resolve(true)
          script.onerror=()=>resolve(false)
          document.head.append(script)
        })
      }
      if(!loaded){
        enter.textContent='加载失败，请刷新页面'
        return
      }
    }
    enter.textContent='进入工作区 →'
    enter.disabled=false
  })()
}
