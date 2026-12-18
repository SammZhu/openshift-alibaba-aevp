'use strict'
const componentNames={fleet:'多集群管理',delivery:'应用交付',automation:'自动化执行'}
const strategyNames={Existing:'接入已有实例',External:'连接外部实例',Install:'模拟安装',Disabled:'停用集成',Mock:'仅预览'}
const scenarioNames={ready:'已有客户实例',empty:'空白环境',foreign:'归属冲突',unsupported:'未验证版本',missing:'缺少必需接口',unhealthy:'健康检查失败',interrupt:'首步后中断'}
const phaseNames={Ready:'就绪',Blocked:'已阻止',AwaitingApproval:'待复核',Approved:'已批准',Rejected:'已驳回',Failed:'中断待恢复',Complete:'演练完成'}
const messages={foreign:'实例属于其他租户',ownership:'禁止接管已有资源',missing:'未发现实例',identity:'实例身份或提供方不符',unhealthy:'服务未就绪',
  version:'不在样例版本范围',disabled:'已停用',policy:'未发现治理扩展',search:'未发现 Search',
  gitopscluster:'未发现 ACM GitOpsCluster 桥接',gateway:'无 AAP 网关，使用 AWX 直连接口'}
const selectBox=(id,choices,value,names={})=>'<select id="'+id+'">'+choices.map(x=>'<option value="'+esc(x)+'" '+
  (value===x?'selected':'')+'>'+esc(names[x]||x)+'</option>').join('')+'</select>'
function preset(value){
  for(const [c,providers] of Object.entries(model.platform.providers)){
    $('provider-'+c).value=providers[value==='community'?1:0]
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
    '<button data-action="preset" data-value="enterprise">企业版</button><button data-action="preset" data-value="community">社区版</button></div></div>'+
    Object.entries(componentNames).map(([c,label])=>'<div class="entry"><b>'+label+'</b><label>产品 '+
      selectBox('provider-'+c,providers[c],plan?.selection[c].provider)+'</label><label>模式 '+
      selectBox('strategy-'+c,strategies,plan?.selection[c].strategy||'Existing',strategyNames)+'</label></div>').join('')+
    '<div class="entry"><label>模拟环境 '+selectBox('scenario',scenarios,plan?.scenario||'ready',scenarioNames)+'</label>'+
    button('discover','发现组件并生成计划','',true)+'</div>'+
    '<small>可逐项混用。重新发现将替换本租户当前计划，原审批失效。不会删除已创建的模拟资源。</small></section>':''
  const intro='<div class="feedback">离线模拟 · 仅访问本机 Mock Server。版本范围和能力属于测试样例。已有与外部实例只读，缺少可选组件时显示限制。</div>'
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
    (plan.blockers.includes('no-components')?'<p>至少启用一项集成。</p>':'')+
    '<div class="row">'+actions+'</div><details><summary>平台资源及状态 · '+resources.length+' 个对象</summary>'+
    '<pre>'+esc(JSON.stringify(resources,null,2))+'</pre></details></section>'
}
