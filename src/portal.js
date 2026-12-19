const app=document.getElementById('app'),dlg=document.getElementById('dialog')
const clouds=['阿里云公有云','Apsara 专有云','AWS'],envs=['生产','预发布','开发'],teams=['零售','支付','平台'],states=['可用','离线','数据过期']
const views=[readTopology(acmFixture,false),readTopology(acmFixture,true)]
const groups=[...new Set(views.flat(2).flatMap(h=>h.sets))],axes=['cloud','set','env','team'],axesLabels=['云平台','ACM 集群集','环境','业务线'],tones=['#2262b6','#097c72','#8156ab','#ac571d']
const menus=[['fleet','多云拓扑','hub'],['groups','分组管理','box'],['snapshot','ACM 快照','guard'],['install','安装向导','server'],['runs','执行中心','clock'],['reports','验收报告','guard'],['delivery','应用交付','box'],['ledger','作业与恢复','server'],['library','任务与参数','code']]
const action=(a,t,cls='',disabled=false)=>button(a,t,false,disabled,'class="'+cls+'"')
const chip=(t,k='')=>'<span class="chip '+k+'">'+t+'</span>'
const seg=(key,choices,current)=>'<div class="seg">'+choices.map((n,i)=>button(key+':'+i,n,false,false,'aria-pressed="'+(i===current)+'"')).join('')+'</div>'
const select=(key,label,choices,n)=>field(label,key,choices.map((v,j)=>[j,v]),n)
const checkbox=(k,t,value=false)=>'<label class="check"><input type="checkbox" data-field="'+k+'" '+(value?'checked':'')+'>'+t+'</label>'
const title=(t,sub,buttons='')=>'<div class="space title"><div><h1>'+t+'</h1><p>'+sub+'</p></div><div class="actions">'+buttons+'</div></div>'
const note=(text,bad=false)=>'<div class="note '+(bad?'warning':'')+'">'+text+'</div>'
const codeBlock=v=>'<pre>'+esc(typeof v==='string'?v:JSON.stringify(v,null,2))+'</pre>'
const numbered=n=>String(n).padStart(2,'0')
const time=()=>new Date().toLocaleString('zh-CN',{hour12:false})
let mode=0,axis=0,scope=0,env=0,team=3,gitops=true,screen='fleet',selected=[],focus=-1,approved=false,scenario=0,showReview=false
let runs=[],current=null,timer=null,toastTimer,openRun=0,libTab=0,libValues={},flagKey=Object.keys(catalog.flags).indexOf('apsara_from'),tplCloud=0,tplKey=0
let approvalSnapshot=''
const fleet=[]
function create(name,cloud,set,env,team,state,count){
 const c={id:fleet.length,name,cloud,set,env,team,state,count}
 c.config={...initial(cloud),cluster_name:name}
 c.zone=cloud===0&&count%2===0?2:1
 c.rep=Math.min(3,count/c.zone)
 c.net=c.id===2?1:c.id===1?2:c.id%16
 c.run=newRun()
 fleet.push(c)
 return c
}
for(const row of views[0][0].rows){
 const c=create(row.name,row.cloud,groups.indexOf(row.set),row.env,row.team,row.state,row.workers)
 c.clusterId=row.clusterId
}
const hub=c=>mode&&c.cloud===1?'hub-private':'hub-main'
const draftBindings=views.map(view=>Object.fromEntries(view.map(h=>[
 h.id,new Set(h.boundSets.map(name=>groups.indexOf(name)))
])))
const bindingsForMode=()=>draftBindings[mode]

function evidenceFor(c){
 const source=views[mode].find(h=>h.id===hub(c)).rows.find(row=>row.clusterId===c.clusterId)
 if(!source)return {reasons:['缺少 ACM 集群登记']}
 const reasons=[...source.reasons]
 if(c.name!==source.name || c.cloud!==source.cloud || groups[c.set]!==source.set ||
   c.env!==source.env || c.team!==source.team || c.state!==source.state || !bound(c)){
   reasons.push('草稿与快照不一致')
 }
 return {...source,reasons}
}
function snapshotView(){
 const rows=views[mode].flatMap(h=>h.rows)
 return title('ACM 数据快照','retail / retail-demo · 固定回放时刻 '+demoScope.asOf,
   action('nav:fleet','返回拓扑')+action('nav:groups','管理草稿','primary'))+
 '<div class="panel"><div class="numbers">'+[
 ['管理域',views[mode].length],['纳管集群',rows.length],['策略合规',rows.filter(r=>r.compliance==='Compliant').length],
 ['可演练交付',rows.filter(r=>!r.reasons.length).length]
 ].map(([label,n])=>'<div class="metric"><small>'+label+'</small><b>'+n+'</b></div>').join('')+
 '<div class="topgap">'+note('只读样例 · 有效期 300 秒。下表保留原始决策，分组编辑只影响草稿。展开集群查看证据。')+'</div></div>'+
 views[mode].map(h=>'<div class="panel topgap"><div class="space"><h2>'+h.id+'</h2>'+chip('Placement / storefront','info')+'</div>'+
 '<p class="small">命名空间绑定 · '+h.boundSets.join('、')+'　 /　策略 · baseline (inform)</p>'+
 h.rows.map(r=>'<details><summary><div class="listrow"><span><b>'+r.name+'</b><small class="block">'+r.set+' · '+states[r.state]+'</small></span>'+
 '<span>'+r.compliance+'<small class="block">Search · '+(r.workers??'未知')+' Worker / '+(r.pvcs??'未知')+' PVC</small></span>'+
 '<span>'+chip(r.reasons.length?'暂停交付':'可演练交付',r.reasons.length?'hold':'ok')+'<small class="block">'+(r.reasons.join('、')||r.decision)+'</small></span></div></summary>'+codeBlock(r)+'</details>').join('')+'</div>').join('')
}
const bound=c=>bindingsForMode()[hub(c)].has(c.set)
const allowed=c=>bound(c)&&(scope===-1||c.set===scope)
function reject(c){
 if(!bound(c))return '集群集未绑定'
 if(!allowed(c))return '集群集未选中'
 if(env!==3&&env!==c.env||team!==3&&team!==c.team)return '标签不匹配'
 if(c.state)return states[c.state]+' · 暂停'
 if(c.cloud===2)return '仅纳管展示'
 return ''
}
const candidates=()=>fleet.filter(c=>!reject(c))
const targets=()=>selected.map(id=>fleet[id]).filter(c=>c&&!reject(c))
function syncSelection(auto=false){
 selected=(auto?candidates():targets()).map(c=>c.id)
 if(!selected.includes(focus))focus=selected[0]??-1
 approved=false;showReview=false;tech=false
}
function bind(c){
 const i=c.cloud
 configs[i]=c.config;plans[i]=c.run
 s.rep[i]=c.rep;s.zones[i]=c.zone;s.net[i]=c.net
 return i
}
function describe(c){
 const i=bind(c)
 const envVars=values(i),tasks=plan(i).flat().map(t=>({...t,target:c.name,hub:hub(c),cloud:i,uid:c.id}))
 return {policy:installation.version,credential:credentialFor(c),name:c.name,id:c.id,cloud:i,acm:evidenceFor(c),credentialProfile:options.profile[c.config.profile][1],hub:hub(c),set:groups[c.set],environment:envs[c.env],business:teams[c.team],config:envVars,once:{...c.run},workers:active(i,4)?nowWorkers(i):null,tasks}
}
function toast(t){const n=document.getElementById('toast');n.textContent=t;clearTimeout(toastTimer);toastTimer=setTimeout(()=>n.textContent='',3300)}
function modal(t,content){
 dlg.innerHTML='<div class="space"><h2>'+t+'</h2>'+action('close','关闭')+'</div><div class="topgap">'+content+'</div>'
 if(!dlg.open)dlg.showModal()
}
function domain(key){
 const members=fleet.filter(c=>hub(c)===key)
 if(!members.length)return ''
 const dict=[clouds,groups,envs,teams][axis]
 const buckets=dict.map((label,n)=>{
  const list=members.filter(c=>c[axes[axis]]===n)
  if(!list.length)return ''
  return '<div class="branch"><div class="bucket" style="--tone:'+tones[n%4]+'"><div class="space group"><span>'+icon(axis?'box':n===1?'office':'cloud')+' '+label+'</span><span class="n">'+list.length+'</span></div>'+list.map(nodeCard).join('')+'</div></div>'
 }).filter(Boolean)
 return '<div class="domain"><div class="hub">'+icon('hub',24)+'<div><b>ACM · '+key+'</b><small>'+members.length+' 个集群 · '+(mode?'独立域快照':'共享管理域')+'</small></div></div><div class="trunk"></div><div class="branches" style="--n:'+buckets.length+'">'+buckets.join('')+'</div></div>'
}
function nodeCard(c){
 const picked=selected.includes(c.id),why=reject(c)
 return '<div class="cluster '+(picked?'chosen':'')+'"><div class="space"><div class="row"><input type="checkbox" aria-label="选择 '+c.name+'" data-field="pick:'+c.id+'" '+(picked?'checked':'')+(why?' disabled':'')+'>'+action('edit:'+c.id,c.name,'link')+'</div>'+chip('<span class="dot"></span>'+states[c.state],['ok','err','hold'][c.state])+'</div><div class="meta">'+(axis?clouds[c.cloud]:groups[c.set])+' · '+(axis===2?teams[c.team]:envs[c.env])+' · '+c.count+' Worker</div><div class="hint '+(picked?'yes':'no')+'">'+(why|| (picked?'✓ 已选为向导目标':'可选目标'))+icon('server',14)+'</div></div>'
}
function filters(){
 return '<div class="fields">'+field('筛选已绑定集群集','scope',[[-1,'所有已绑定集合'],...groups.map((g,n)=>[n,g]).filter(([n])=>bindingsForMode()['hub-main'].has(n)||(mode&&bindingsForMode()['hub-private'].has(n)))],scope)+select('env','环境标签',[...envs,'全部环境'],env)+select('team','业务标签',[...teams,'全部业务线'],team)+'</div>'
}
function fleetView(){
 return title('多云集群拓扑','ACM 资源样例 · 管理关系视图 · '+fleet.length+' 个集群，'+fleet.filter(c=>!c.state).length+' 个可用',action('new','＋ 添加模拟集群')+action('nav:install','配置安装计划 ('+selected.length+') →','primary',!targets().length))+
 '<div class="panel flush"><div class="space linebar">'+seg('axis',axesLabels,axis)+'<span class="small">按分组查看 · 点击集群名编辑</span></div><div class="board">'+domain('hub-main')+domain('hub-private')+'</div><div class="linebar"><div class="space"><h3>目标选择 · retail-demo</h3>'+action('match','选中全部候选','link')+'</div>'+filters()+
 '<div class="space"><span class="small">'+selected.length+' 个已选 / '+candidates().length+' 个候选 · 交付前复核模拟决策</span>'+action('nav:snapshot','查看 ACM 快照 →','link')+action('nav:groups','管理分组 →','link')+'</div></div></div><div class="topgap">'+note(mode?'两侧按独立边界预览，计划按 Hub 分开审批和运行。快照无实时同步。':'AWS 仅作纳管样例。连接线表示管理关系。集群分组和标签不授予云资源操作权限。')+'</div>'
}
function editCluster(id){
 const c=fleet[id]||{name:'ocp-'+(fleet.length+1),cloud:0,set:2,env:2,team:2,state:2,count:2}
 modal(id<0?'添加模拟集群':'编辑集群 · '+c.name,'<form id="clusterForm" data-id="'+id+'"><div class="fields">'+(id<0?'<label>集群名称<input id="clusterName" required pattern="[a-z][a-z0-9\\-]{0,22}[a-z0-9]" maxlength="24" value="'+c.name+'"></label>'+select('draftcloud','云平台',clouds,0):'')+select('draftset','ACM 集群集',groups,c.set)+select('draftenv','环境',envs,c.env)+select('draftteam','业务线',teams,c.team)+select('draftstate','模拟观测状态',states,c.state)+'</div>'+note('分组变更会重新计算候选集。真实场景需核对 Hub 授权，名称和标签均不能作为写入凭证。')+'<div id="editWarn" class="error"></div><div class="space topgap"><span class="small">样例修改仅在当前页面生效</span><button type="submit" class="primary">保存并更新拓扑</button></div></form>')
}
function groupView(){
 return title('分组管理','按管理域、集群集和业务标签核对安装范围',action('newGroup','＋ 新建集群集')+action('new','添加模拟集群'))+
 '<div class="panel"><div class="space"><h2>retail-demo · 命名空间绑定</h2>'+chip('仅修改本地样例','info')+'</div>'+
 (mode?['hub-main','hub-private']:['hub-main']).map(h=>'<div class="item"><b>'+h+'</b><div class="row spacer">'+groups.map((g,n)=>checkbox('binding:'+h+':'+n,g+' ('+fleet.filter(c=>hub(c)===h&&c.set===n).length+')',bindingsForMode()[h].has(n))).join('')+'</div></div>').join('')+
 '<p class="small spacer">取消绑定会移除相应目标。绑定后仍需重新选择目标，不授予实际访问权限。</p>'+filters()+
 '<div class="topgap">'+fleet.map(c=>'<div class="listrow"><div><b>'+c.name+'</b><small class="block">'+hub(c)+' / '+clouds[c.cloud]+'</small></div><div>'+groups[c.set]+' · '+envs[c.env]+' · '+teams[c.team]+'<small class="block">'+(reject(c)||'符合安装筛选条件')+'</small></div>'+action('edit:'+c.id,'修改归属')+'</div>').join('')+'</div><div class="space endbar">'+action('nav:fleet','返回拓扑')+action('matchInstall','为 '+candidates().length+' 个候选配置计划','primary',!candidates().length)+'</div></div>'
}
function targetBar(){
 return '<div class="panel space topgap"><div class="row">'+targets().map(c=>action('target:'+c.id,c.name,c.id===focus?'primary':'')).join('')+'</div>'+action('nav:fleet','更改目标','link')+'</div>'
}
function install(){
 const c=fleet[focus]
 if(!c||!targets().includes(c))return empty('尚未选择可用目标','在拓扑中选择公有云或专有云集群。','fleet','选择集群')
 if(!targets().every(validDraft))return note('计划字段或枚举值无效，已阻止演练。请刷新并重新选择。',true)
 if(showReview)return review()
 const i=bind(c),tasks=plan(i)
 if(section&&!active(i,section))section=0
 const previous=sections.reduce((n,x,j)=>j<section&&(j===0||active(i,j))?j:n,0)
 const next=sections.findIndex((x,j)=>j>section&&active(i,j))
 return title('安装流程向导',clouds[i]+' / '+hub(c)+' / '+groups[c.set]+' · 每个目标独立保存草稿',action('review','核对全部计划 →','primary'))+
 targetBar()+'<div class="panel topgap" data-architecture>AEVP 管理机 · '+
 architecture.supported.map(cpu=>cpu.toUpperCase()+(cpu===architecture.recommended?'（推荐）':'')).join(' / ')+
 '。Standalone 的 PostgreSQL 16 随 Podman 宿主机自动选择镜像。离线预览未探测服务端。</div><div class="wizard topgap"><div class="panel stepper">'+sections.map((name,j)=>action('step:'+j,'<span class="disc">'+(j+1)+'</span><span>'+name+'<small>'+(tasks[j].length?tasks[j].length+' 项任务':j?'不在本次范围':'范围选择')+'</small></span>',section===j?'on':'',j>0&&!active(i,j))).join('')+'</div><div class="panel">'+guide(i)+'<div class="space endbar">'+action('step:'+previous,'上一步','',!section)+(next<0?action('review','核对全部计划','primary'):action('step:'+next,'下一步 →','primary'))+'</div></div></div>'
}
function conflicts(batch){
 const issues=batch.flatMap(t=>policyIssues(t).map(reason=>t.name+' · '+reason))
 if(issues.length)return issues
 const assessments=assess(batch)
 assessments.forEach((a,n)=>a.errors.forEach(e=>issues.push(batch[n].name+' · '+e)))
 for(const t of batch){
 if(t.tasks.some(task=>task.status==='模拟交付') && t.acm.reasons.length)
   issues.push(t.name+' 暂停 GitOps 交付 · '+t.acm.reasons.join('、')+'。请核对 ACM 快照或选择「仅核对纳管」。')

 }
 return issues
}
let receiptLink=null
function canonical(value){
 if(Array.isArray(value))return '['+value.map(canonical).join(',')+']'
 if(value&&typeof value==='object')return '{'+Object.keys(value).sort().map(k=>JSON.stringify(k)+':'+canonical(value[k])).join(',')+'}'
 return JSON.stringify(value)
}
async function sha256(value){
 const bytes=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(canonical(value)))
 return Array.from(new Uint8Array(bytes),x=>x.toString(16).padStart(2,'0')).join('')
}
async function importReceipt(file){
 receiptLink=null;approved=false
 const input=planInput()
 try{
  if(!input||!file||file.size>8192)throw Error()
  const {receipt:r,digest}=JSON.parse(await file.text())
  if(r.format!=='aevp-receipt/v1'||r.outcome!=='Succeeded'||r.verdict!=='NOT_TESTED'||
    !/^[a-f0-9]{24}$/.test(r.execution)||await sha256(r)!==digest||await sha256(input)!==r.inputDigest||
    canonical(input)!==canonical(planInput()))throw Error()
  receiptLink={snapshot:canonical(input),execution:r.execution,receiptDigest:digest,inputDigest:r.inputDigest}
 }catch{toast('回执与安装输入不匹配，未关联')}
 render()
}
function linkedInput(){
 return receiptLink&&canonical(planInput())===receiptLink.snapshot?receiptLink:null
}
function planInput(){
 const batch=targets()
 if(!batch.length||quotaMode!==0||conflicts(batch.map(describe)).length||
    batch.some(c=>![initial(c.cloud).cluster_name,c.cloud?'apsara-east':'public-east'].includes(c.name)))return null
 return {format:'aevp-plan/v1',policy:installation.version,source:catalog.version,hubMode:mode?'isolated':'shared',gitops,
   targets:batch.map(({name,cloud,zone,rep,net,config,run})=>({name,cloud,zone,rep,net,config,run}))}
}
function review(){
 const batch=targets().map(describe),issues=conflicts(batch),resources=assess(batch)
 return title('核对安装计划','确认后锁定演练快照。仅本次覆盖值会在下一轮重置，现场参数保留占位。',action('revise','继续编辑'))+
 '<div class="panel space"><div><b>'+installation.version+' · 六阶段白名单</b><p class="small">全量规划估算，含伸缩峰值。未查询云端，不代表可用库存。</p></div>'+select('quota','双云配额场景',quotaLabels,quotaMode)+'</div>'+
 (issues.length?note(esc(issues.join(' · ')),true):'')+batch.map((t,n)=>{
 const needs=[...new Set(t.tasks.flatMap(x=>x.needs))]
 const changes=t.tasks.filter(x=>Object.keys(x.params).length)
 return '<div class="panel topgap"><div class="space"><h2>'+t.name+' · '+clouds[t.cloud]+'</h2>'+chip(t.hub+' / '+t.tasks.length+' 项任务','info')+'</div><p class="small">'+runOptions.start[t.once.start]+' → '+runOptions.end[t.once.end]+' · '+t.config.vpc_cidr+' · '+t.config.installation_method+' · '+esc(t.credential||'凭据未选择')+'</p>'+assessmentPanel(resources[n])+
 '<div class="row spacer">'+chip(t.workers?'默认 '+t.config.worker_zone_count*t.config.replicas_per_zone+' → 目标 '+t.workers+' Worker':'不变更节点池')+chip('附加验证 · '+(t.tasks.some(z=>z.status==='可能计费'||z.status==='单独授权')?'涉及费用':'未选择计费测试'),'hold')+'</div>'+
 (needs.length?'<div class="warn spacer">需现场核验 · '+needs.join('、')+'</div>':'')+
 '<details><summary>ACM 决策 · '+(t.acm.reasons.join('、')||'符合交付演练条件')+'</summary>'+codeBlock(t.acm)+'</details><details><summary>本次传参 · '+changes.length+' 项任务</summary>'+changes.map(x=>'<div class="item">'+x.title+'<div class="mono">'+esc(JSON.stringify(x.params))+'</div></div>').join('')+'</details><details><summary>环境默认值</summary>'+codeBlock(t.config)+'</details></div>'
 }).join('')+
 '<div class="panel topgap"><h2>演练设置</h2><div class="fields">'+select('scenario','场景',['正常流程','首个目标模拟失败并重试','首个目标模拟阻塞'],scenario)+select('gitops','ACM 应用交付',['仅核对纳管','纳管及 GitOps 交付'],+gitops)+'</div>'+
 note('只演练步骤与验收判定。真实写操作、回归、身份变更和计费测试均须单独授权。隔离域分别确认。')+
 '<div class="topgap"><label>关联成功预检回执（可选）<input type="file" accept=".json" data-field="receiptFile"></label>'+
 (linkedInput()?note('已匹配预检 '+receiptLink.execution+' · 签名由项目控制台复核'):'')+'</div>'+
 '<div class="topgap">'+checkbox('approve','确认目标和参数，仅启动离线模拟',approved)+'</div><div class="space endbar">'+'<span class="small">后端复算限标准配额及 public-lab、apsara-lab、public-east、apsara-east</span>'+action('exportPlan','导出复算输入','',!planInput())+action('revise','返回向导')+action('launch','生成演练并开始 →','primary',!!issues.length||!approved||!batch.length)+'</div></div>'
}
function empty(t,desc,dest,btn){return '<div class="panel"><h2>'+t+'</h2><p class="dim">'+desc+'</p><div class="topgap">'+action('nav:'+dest,btn,'primary')+'</div></div>'}
const runState={cancelled:'已终止',pending:'等待中',running:'执行中',paused:'已暂停',failed:'失败',blocked:'已阻塞',passed:'模拟通过',skipped:'未安排',approval:'待模拟确认'}
const statusKind={cancelled:'hold',pending:'',running:'info',paused:'hold',failed:'err',blocked:'hold',passed:'ok',skipped:'',approval:'hold'}
const badge=k=>chip(runState[k],statusKind[k])
function makeRun(batch,scene,n){
 const tasks=batch.flatMap(c=>c.tasks.map(t=>({...t,state:'pending',attempts:0,events:[]})))
 return {createdAt:new Date().toISOString(),assessment:assess(batch),quota:quotaMode,id:'LAB-'+String(n).padStart(3,'0'),date:time(),mode,scenario:scene,batch,tasks,cursor:0,state:'pending',faultAt:Math.min(tasks.length-1,Math.max(0,tasks.findIndex(t=>t.idx>=2))),faulted:false,confirmedHubs:[],finished:null}
}
function logTask(t,text){t.events.push({time:time(),text})}
function begin(r){
 const t=r.tasks[r.cursor]
 if(!t){r.state='passed';r.finished=time();return}
 const needDomain=!r.confirmedHubs.includes(t.hub)
 if(needDomain||(!t.acked&&(t.needs.length||['需确认','人工审批','单独授权','可能计费','会变更资源'].includes(t.status)))){
 t.state=r.state='approval'
 logTask(t,needDomain?'等待管理域模拟确认':'等待模拟审批 · '+(t.needs.join('、')||t.status));return
 }
 t.state=r.state='running';t.attempts++;logTask(t,'第 '+t.attempts+' 次演练 · '+t.title)
}
function advance(r){
 if(r.state!=='running')return
 const t=r.tasks[r.cursor]
 if(!r.faulted&&r.scenario&&r.cursor===r.faultAt){
 r.faulted=true;r.state=t.state=r.scenario===1?'failed':'blocked'
 logTask(t,r.scenario===1?'演练故障 · 操作机请求超时，检查网络与上次资源记录后重试。':'演练阻塞 · 目标身份与样例登记不一致，重新核验身份后继续。');return
 }
 t.state='passed';logTask(t,'模拟完成 · '+t.detail);r.cursor++;begin(r)
}
function acknowledge(r){
 const t=r.tasks[r.cursor]
 if(!t)return
 if(r.state==='approval'){
 if(!r.confirmedHubs.includes(t.hub)){r.confirmedHubs.push(t.hub);logTask(t,'已确认模拟域 '+t.hub)}
 else{t.acked=true;logTask(t,'已模拟确认，不代表真实授权')}
 begin(r)
 }else if(['blocked','failed'].includes(r.state)){logTask(t,'模拟复核后从本项重试');begin(r)}
 else if(r.state==='paused'){t.state=r.state='running';logTask(t,'继续演练')}
}
function confirmation(){
 return JSON.stringify([quotaMode,scenario,mode,gitops,targets().map(describe)])
}
function start(){
 if(!targets().every(validDraft))return
 const batch=targets().map(describe)
 if(!approved||approvalSnapshot!==confirmation()||!batch.length||conflicts(batch).length||runs.some(x=>!x.finished))return
 current=makeRun(batch,scenario,runs.length+1)
 current.link=linkedInput();receiptLink=null
 runs.unshift(current)
 for(const t of batch)fleet[t.id].run=newRun()
 scenario=0;section=0;showReview=false;approved=false;screen='runs';openRun=0;begin(current)
}
function pause(r){if(r.state==='running'){const t=r.tasks[r.cursor];t.state=r.state='paused';logTask(t,'手动暂停')}}
function cancelRun(r){
 if(!r||r.finished)return
 for(const t of r.tasks.slice(r.cursor)){
  t.state='cancelled';logTask(t,'模拟终止，未继续执行')
 }
 r.state='cancelled';r.finished=time()
}
function drive(){
 clearTimeout(timer)
 const running=runs.find(r=>r.state==='running')
 if(!running)return
 timer=setTimeout(()=>{advance(running);if(['runs','reports'].includes(screen)&&running===current){openRun=Math.min(running.cursor,running.tasks.length-1);render()}else drive()},1150)
}
function chooseRun(){
 return '<select aria-label="选择演练" class="barselect" data-field="runId">'+runs.map(r=>'<option value="'+r.id+'" '+(r===current?'selected':'')+'>'+r.id+' · '+runState[r.state]+' · '+r.date+'</option>').join('')+'</select>'
}
const phaseState=tasks=>!tasks.length?'skipped':tasks.every(x=>x.state==='passed')?'passed':tasks.find(x=>x.state!=='passed')?.state||'pending'
function phaseTable(r,c,detail){
 return sections.map((label,j)=>{
 const ts=r.tasks.filter(t=>t.uid===c.id&&t.idx===j),status=phaseState(ts)
 const line='<div class="space"><b>'+numbered(j+1)+'　'+label+'</b><span class="row"><span class="small">'+ts.filter(t=>t.state==='passed').length+' / '+ts.length+'</span>'+badge(status)+'</span></div>'
 if(!detail||!ts.length)return '<div class="item">'+line+'</div>'
 return '<div class="item">'+line+ts.map(t=>{
 const index=r.tasks.indexOf(t)
 return '<button class="taskrow '+(openRun===index?'on':'')+'" data-action="inspect:'+index+'"><span>'+t.title+'</span>'+badge(t.state)+'</button>'
 }).join('')+'</div>'
 }).join('')
}
function control(r){
 const t=r.tasks[r.cursor]
 if(r.finished)return action('nav:reports','查看验收结果 →','primary')
 if(r.state==='running')return action('pause','暂停')+action('advance','下一项')+action('fast','推进到下一确认点','primary')
 if(r.state==='approval')return action('ack',r.confirmedHubs.includes(t.hub)?'模拟确认此项':'确认模拟域 '+t.hub,'primary')
 return action('ack',r.state==='paused'?'继续演练':r.state==='failed'?'模拟修复并重试':'模拟核实后重试','primary')
}
function execution(){
 if(!current)return empty('暂时没有演练','从多云拓扑选择集群，再进入向导核对执行参数。','install','配置安装计划')
 const r=current,t=r.tasks[openRun]||r.tasks[0],activeTask=r.tasks[r.cursor],pct=Math.floor(r.cursor/r.tasks.length*100)
 return title('执行中心','按集群保留独立配置和步骤日志 · 无远程操作',chooseRun())+
 '<div class="panel"><div class="space"><div class="row">'+badge(r.state)+'<b>'+(r.state==='cancelled'?'已终止，保留先前记录':activeTask?activeTask.target+' / '+activeTask.title:'已完成全部演练')+'</b></div><b>'+pct+'%</b></div><div class="meter"><div style="width:'+pct+'%"></div></div>'+
 '<div class="space"><span class="small">'+r.cursor+' / '+r.tasks.length+' 项已模拟完成</span><div class="actions">'+(!r.finished?action('stop','终止演练'):'')+control(r)+'</div></div>'+
 (activeTask&&['failed','blocked','approval'].includes(r.state)?'<div class="topgap">'+note(activeTask.events.at(-1).text,true)+'</div>':'')+'</div>'+
 '<div class="split topgap"><div class="panel">'+r.batch.map(c=>'<div class="space"><h2>'+c.name+'</h2>'+chip(c.hub)+'</div>'+phaseTable(r,c,true)+'<br>').join('')+'</div>'+
 '<div class="panel evidence"><div class="space"><h3>'+t.title+'</h3>'+badge(t.state)+'</div><div class="small">'+t.target+' · '+t.hub+' · 第 '+t.attempts+' 次</div><p class="topgap">'+t.detail+'</p><h3 class="topgap">事件记录</h3>'+(t.events.map(e=>'<div class="item"><span class="date">'+esc(e.time)+'</span><br>'+e.text+'</div>').join('')||'<div class="small">尚未开始</div>')+
 '<h3 class="topgap">本次传参</h3>'+(Object.keys(t.params).length?codeBlock(t.params):'<p class="small">无额外参数</p>')+
 '<details><summary>技术详情</summary>'+technical(t)+'</details>'+action('nav:reports','检查验收证据 →','link')+'</div></div>'
}
function acceptance(r,c){
 const ts=r.tasks.filter(t=>t.uid===c.id),has=k=>ts.find(t=>t.file===k)
 const reg=has('platform-regression'),live=reg?.params.regression_mode==='live'?reg:null
 const storage=has('13-csi-smoke')||live
 const rows=[
 ['安装与集群登记',ts.find(t=>t.idx===2&&t.file!=='platform-security-audit'&&(/07-install/.test(t.file)||t.params.apsara_to==='07')),'集群 ID、版本和安装记录'],
 ['组件版本匹配',has('platform-versions')||has('platform-compatibility'),'组件版本锁及渲染结果'],
 ['OLM 安全审计',has('platform-security-audit'),'安全基线及驱动归属'],
 ['云组件安装',ts.find(t=>t.file==='08-deploy-post-install'||t.params.apsara_to==='08'),'控制器副本和驱动就绪状态'],
 ['专用 Worker 身份',has('platform-worker-client'),'服务账号、权限边界与凭据期限'],
 ['Worker 池与扩缩容',ts.find(t=>t.file==='12-capa-machinedeployment'||t.params.apsara_from==='12')||live,'节点就绪、伸缩前后实例清单'],
 ['ECS 归属保护',live,'云实例 ID、UID 标签与 VPC 核对'],
 ['云盘读写与快照恢复',storage,'恢复前后数据校验值'],
 ['CSI 停用与卸载保护',live,'保护判定及驱动恢复记录'],
 ['身份系统集成',null,'OIDC、LDAP 与角色权限专项证据'],
 ['负载均衡与网络',has('15-ccm-dataplane'),'业务响应及临时负载均衡清理'],
 ['回归检查',reg,'控制器版本与就绪状态'],
 ['ACM 目标与策略',ts.find(t=>t.status==='模拟观测'),'真实 Hub 决策、合规状态与采集时间'],
 ['GitOps 交付与回退',ts.find(t=>t.status==='模拟交付'),'版本摘要、应用健康与回退证据'],
 ['清理后人工验收',null,'需实机报告、资源清单及人工清理确认']
 ]
 return rows.map(([name,t,need],i)=>{
  if(installation.checks[i]!==name)throw Error('验收目录不匹配')
  const state=t?.state||'skipped'
  return {name,need,state,task:ts.indexOf(t),grade:gradeOf(state),real:'NOT_TESTED'}
 })
}
const gradeOf=state=>['skipped','pending'].includes(state)?'E0':state==='passed'?'E2':'E1'
function reports(){
 if(!current)return empty('暂无验收记录','完成演练或查看执行中的阶段结果。','runs','进入执行中心')
 const r=current
 return title('工程验收报告','仅限演练 · 当前版本未连接真实环境',chooseRun()+action('export','导出脱敏 JSON')+action('print','打印 / PDF'))+
 '<div class="panel"><div class="space"><h2>'+r.id+' / '+(r.mode?'独立双 Hub':'共享 Hub')+'</h2>'+badge(r.state)+'</div><div class="small">'+r.date+' · 来源 '+catalog.version.slice(0,8)+'</div><div class="numbers topgap">'+[['目标集群',r.batch.length],['模拟完成',r.cursor+' / '+r.tasks.length],['重试次数',r.tasks.reduce((n,t)=>n+Math.max(0,t.attempts-1),0)],['实机结论','未实测']].map(([label,n])=>'<div class="metric"><small>'+label+'</small><b>'+n+'</b></div>').join('')+'</div><div class="topgap">'+note('模拟完成仅表示流程走通。未连接云端、ACM 或执行器，不能登记实机通过。',true)+'</div></div>'+
 '<div class="panel topgap" data-evidence><div class="space"><h2>证据分级</h2>'+chip(r.link?'未签名 · 已关联预检 '+r.link.execution:'未签名 · 本地导出','hold')+'</div><p>E0 无结果　 E1 过程记录　 E2 模拟完成</p><div class="small">脱敏 JSON 使用目标序号，移除凭据引用、地址、参数、事件和集群名称。普通报告用 evidence.yml 归档。已关联的 v3 报告须交给项目控制台复核并签名。打印保留页面细节，仅供内部查看。</div></div>'+
 r.batch.map((c,n)=>'<div class="panel topgap"><div class="space"><h2>目标 '+(n+1)+' · '+c.name+' · '+clouds[c.cloud]+'</h2>'+chip(c.hub+' / '+c.set)+'</div><details><summary>资源预评估 · '+quotaLabels[r.quota]+'</summary>'+assessmentPanel(r.assessment[n],r.quota)+'</details><details><summary>ACM 计划快照</summary>'+codeBlock(c.acm)+'</details><details><summary>六阶段执行状态</summary>'+phaseTable(r,c,false)+'</details><div class="listrow"><b>验收项</b><b>需补充的现场证据</b><b>模拟状态</b></div>'+acceptance(r,c).map(x=>'<div class="listrow"><span>'+x.name+'</span><span class="small">'+x.need+'</span>'+'<span>'+x.grade+' · '+badge(x.state)+'</span></div>').join('')+'</div>').join('')
}
function reportJSON(r){
 const binding=r.link?{format:'aevp-evidence/v3',inputDigest:r.link.inputDigest,receiptDigest:r.link.receiptDigest}:{format:'aevp-evidence/v2'}
 return {...binding,policyDigest,policy:installation.version,createdAt:r.createdAt,mode:'simulation',hubMode:r.mode?'isolated':'shared',
  liveEvidence:false,verdict:'NOT_TESTED',source:catalog.version,runId:r.id,state:r.state,quota:r.quota,
  targets:r.batch.map((c,n)=>{
   const tasks=r.tasks.filter(t=>t.uid===c.id)
   return {target:n+1,cloud:installation.clouds[c.cloud].id,workers:c.workers,acm:{hub:c.hub},
    demand:r.assessment[n].demand.slice(),peak:r.assessment[n].peak,
    phases:sections.map((_,j)=>({stage:j,state:phaseState(tasks.filter(t=>t.idx===j))})),
    tasks:tasks.map(t=>({stage:t.idx,kind:taskKind(t),state:t.state,attempts:t.attempts})),
    checks:acceptance(r,c).map(({name,state,task,grade,real})=>({name,state,task,grade,real}))}
  })}
}
function taskKind(t){
 if(!admitted(t,t.i))throw Error('拒绝导出未声明的任务')
 if(!t.file)return {'模拟交付':'gitops','模拟观测':'acm','人工审批':'approval'}[t.status]
 if(t.file==='site-apsara')return 'apsara/'+t.params.apsara_from+'/'+t.params.apsara_to
 if(t.file==='platform-regression')return t.file+'/'+t.params.regression_mode
 return t.file
}
function paramList(){
 const all=Object.keys(catalog.flags)
 const k=all[flagKey]||'apsara_from'
 const files=Object.keys(schema).filter(f=>schema[f][k])
 return '<div class="fields">'+select('flags','显式传参索引 · '+all.length+' 项',all,all.indexOf(k))+'</div><h2>'+presets[k].label+'</h2>'+codeBlock(k)+'<div class="row">'+files.map(f=>action('file:'+f,labels[f])).join('')+'<h3 class="topgap">仓库出处</h3>'+catalog.flags[k].map(x=>'<p class="mono">'+esc(x)+'</p>').join('')
}
function refPanel(){
 const keys=catalog.keys[tplCloud],k=keys[tplKey],files=Object.keys(catalog.books).filter(f=>catalog.books[f].refs.includes(k))
 return '<div class="fields">'+select('tplCloud','模板来源',names,tplCloud)+select('tplKey','模板顶层字段 · '+keys.length+' 项',keys,tplKey)+'</div>'+
 note('只读取公开模板的键名。静态引用不含所有外部任务和动态展开，现场凭据不在本页面输入。')+
 (k==='cloud_env'?codeBlock(catalog.env):'')+'<h3 class="topgap">直接引用</h3><div class="row spacer">'+(files.map(f=>action('file:'+f,labels[f])).join('')||'未直接匹配')+'</div>'
}
function library(){
 const files=Object.keys(catalog.books),b=catalog.books[book],fields=schema[book],retired=/^11-|LEGACY/.test(book)
 const form=Object.entries(fields).map(([k,o])=>{
 const val=libValues[book]?.[k]??0
 return '<label>'+o.label+'<span class="mono">'+k+'</span><select data-field="lib:'+k+'" '+(retired||!o.variants.length?'disabled':'')+'>'+['继承 / 未传入',...o.variants].map((v,j)=>'<option value="'+j+'" '+(j===val?'selected':'')+'>'+v+'</option>').join('')+'</select></label>'
 }).join('')
 const sample={}
 for(const [k,n] of Object.entries(libValues[book]||{})){
 const v=fields[k].variants[n-1]
 if(v!=null&&v!=='auto')sample[k]=['true','false'].includes(v)||/^\d+$/.test(v)?JSON.parse(v):v
 }
 const preview='<div class="fields">'+select('book','选择任务 · '+files.length+' 项',files.map(f=>labels[f]),files.indexOf(book))+'</div><div class="space"><h2>'+labels[book]+'</h2>'+chip(retired?'历史入口 · 禁止运行':'参数沙盘 · 不写入计划',retired?'err':'info')+'</div>'+
 '<div class="mono spacer">'+book+'.yml</div><div class="fields">'+form+'</div>'+
 (form?'<div class="small">禁用项由向导推导、受控引用或审批提供。以下为独立参数样例，不校验跨任务依赖。</div>'+(sample.teardown_preserves_ai&&sample.delete_mirror_snapshots?note('保留安装服务与删除镜像快照不能同时启用。',true):codeBlock(sample)):'<p class="small">未映射单独的执行参数，请查阅模板及导入步骤。</p>')+
 (b.imports.length?'<h3>导入步骤</h3><div class="row">'+b.imports.map(f=>action('file:'+f,labels[f])).join('')+'</div>':'')+
 '<details><summary>底层任务名称 · '+b.tasks.length+' 项</summary><ol>'+b.tasks.map(t=>'<li>'+esc(t)+'</li>').join('')+'</ol></details>'
 return title('任务与参数','仓库快照 '+catalog.version.slice(0,8)+' · 根据安装入口和操作指南整理，独立沙盘不执行命令',action('nav:install','返回安装向导'))+'<div class="panel">'+seg('libTab',['任务目录','执行参数','环境模板'],libTab)+(libTab===0?preview:libTab===1?paramList():refPanel())+'</div>'
}
function render(){
 const page={fleet:fleetView,groups:groupView,snapshot:snapshotView,install,runs:execution,reports,delivery:gitopsView,ledger:ledgerView,library}[screen]
 app.innerHTML='<div class="shell"><aside><div class="brand"><svg width="32" height="36" viewBox="0 0 34 36" aria-hidden="true"><path d="M3 12 17 4l14 8v14l-14 8-14-8zM3 12l14 8 14-8M17 20v14" fill="none" stroke="currentColor" stroke-width="2.7"/><path fill="#ff7059" d="M17 0 34 9l-6 4-11-6-11 6-6-4z"/></svg><div><b>AEVP</b><small>ENGINEERING</small></div></div><nav>'+menus.map(([id,label,k],n)=>(n===0||n===3||n===8?'<div class="cap">'+({0:'ACM 管理域',3:'工程交付',8:'工程参考'})[n]+'</div>':'')+action('nav:'+id,icon(k)+label+(n===4&&runs.length?'<span class="count">'+runs.length+'</span>':''),screen===id?'on':'')).join('')+'</nav><div class="navend"><b>OpenShift 4.20.50</b><br>CAPA 0.1.26 · CSI 0.1.16<br>源码 '+catalog.version.slice(0,8)+'</div></aside><main><header class="space"><div class="row"><b>OpenShift on Alibaba Cloud</b><span class="small">/　工程验证门户</span></div><div class="row">'+chip('离线演练 · Hub 未连接','hold')+'<select aria-label="管理域模式" data-field="mode"><option value="0">共享 Hub</option><option value="1" '+(mode?'selected':'')+'>双 Hub 隔离快照</option></select></div></header><article>'+page()+'</article></main></div>'
 drive()
}
function nav(id){
 screen=id;approved=false;showReview=false
 if(id==='runs'&&runs[0]&&!runs[0].finished){current=runs[0];openRun=current.cursor}
 window.scrollTo(0,0)
}
function getValue(k){return Number(dlg.querySelector('[data-field="'+k+'"]').value)}
dlg.addEventListener('submit',e=>{
 e.preventDefault()
 const id=Number(e.target.dataset.id),name=dlg.querySelector('input')?.value.trim()
 if(name!==undefined&&(!/^[a-z][a-z0-9-]{0,22}[a-z0-9]$/.test(name)||fleet.some(c=>c.name===name)||groups.includes(name))){
 dlg.querySelector('#editWarn').textContent='请输入未使用的名称，2–24 位小写字母、数字或中划线。';return}
 if(e.target.id==='newGroup')groups.push(name)
 else{
 const fields=['set','env','team','state'].map(x=>getValue('draft'+x))
 if(id<0){
 const added=create(name,getValue('draftcloud'),...fields,2)
 if(!reject(added))selected.push(added.id)
 }
 else Object.assign(fleet[id],{set:fields[0],env:fields[1],team:fields[2],state:fields[3]})
 }
 dlg.close();syncSelection();render();toast('样例已更新，请复核目标选择')
})
function change(e){
 const t=e.target,k=t.dataset.field,v=Number(t.value)
 if(!k)return
 if(k==='receiptFile')return importReceipt(t.files[0])
 if(k==='ledgerFile')return importLedger(t.files[0])
 const c=fleet[focus]
 tech=!!document.getElementById('technical')?.open
 if(k==='mode'){mode=v;scope=-1;syncSelection()}
 else if(k.startsWith('binding:')){
 const [,h,g]=k.split(':')
 if(t.checked)bindingsForMode()[h].add(+g)
 else bindingsForMode()[h].delete(+g)
 scope=-1;syncSelection()
 }
 else if(k==='scope'||k==='env'||k==='team'){
 if(k==='scope')scope=v
 if(k==='env')env=v
 if(k==='team')team=v
 syncSelection()
 }
 else if(k.startsWith('pick:')){
 const id=Number(k.split(':')[1])
 if(t.checked&&!reject(fleet[id]))selected.push(id)
 else selected=selected.filter(x=>x!==id)
 syncSelection()
 }
 else if(k.startsWith('opt-')){
 const key=k.slice(4)
 if(!Object.hasOwn(options,key)||!Number.isInteger(v)||!options[key][v])return
 const value=options[key][v][0]
 if(key==='vpc_cidr')c.net=value
 else if(key==='worker_zone_count')c.zone=value
 else if(key==='replicas_per_zone')c.rep=value
 else c.config[key]=value
 approved=false
 }
 else if(k.startsWith('run-')&&Object.hasOwn(runOptions,k.slice(4))&&Number.isInteger(v)&&runOptions[k.slice(4)][v]){c.run[k.slice(4)]=v;if(c.run.end<first(c.run))c.run.end=first(c.run);approved=false}
 else if(k==='quota'&&Number.isInteger(v)&&v>=0&&v<quotaLabels.length){quotaMode=v;approved=false}
 else if(k==='approve'){approved=t.checked;approvalSnapshot=approved?confirmation():''}
 else if(k==='scenario'){scenario=v;approved=false}
 else if(k==='gitops'){gitops=!!v;approved=false}
 else if(k==='runId'){current=runs.find(r=>r.id===t.value);openRun=Math.min(current.cursor,current.tasks.length-1)}
 else if(k==='book')book=Object.keys(catalog.books)[v]
 else if(k==='flags')flagKey=v
 else if(k==='tplCloud'){tplCloud=v;tplKey=0}
 else if(k==='tplKey')tplKey=v
 else if(k.startsWith('lib:'))(libValues[book]??={})[k.slice(4)]=v
 else return
 render()
 app.querySelector('[data-field="'+k+'"]')?.focus({preventScroll:true})
}
function click(e){
 const b=e.target.closest('button[data-action]')
 if(!b||b.disabled)return
 const [a,v]=b.dataset.action.split(':'),n=Number(v)
 if(a==='close'){dlg.close();return}
 if(a==='nav')nav(v)
 else if(a==='gitopsScene')gitopsScene=n
 else if(a==='clearLedger'){importedLedger=null;importWarning=''}
 else if(a==='axis')axis=n
 else if(a==='edit'||a==='new'){editCluster(a==='edit'?n:-1);return}
 else if(a==='newGroup'){modal('新建未绑定的集群集','<form id="newGroup"><label class="field">名称<input required maxlength="24" placeholder="例如 lab-east"></label><div id="editWarn" class="error"></div><div class="topgap">'+note('新集合默认没有 retail-demo 的授权。仅允许预览分组。')+'</div><button class="primary topgap">保存分组</button></form>');return}
 else if(a==='match'||a==='matchInstall'){syncSelection(true);if(a==='matchInstall')nav('install')}
 else if(a==='target'){focus=n;tech=false;approved=false}
 else if(a==='step'){section=n;tech=false}
 else if(a==='yaml'){modal('环境配置片段 · '+fleet[focus].name,note('仅供核对。未包含现场必填项、密钥和本次临时覆盖。')+codeBlock(values(bind(fleet[focus]))));return}
 else if(a==='index'){libTab=1;nav('library')}
 else if(a==='review'){showReview=true;approved=false;window.scrollTo(0,0)}
 else if(a==='revise'){showReview=false;approved=false}
 else if(a==='launch'){
 if(runs.some(x=>!x.finished)){toast('请先完成正在进行的演练');nav('runs')}
 else{start();window.scrollTo(0,0)}
 }
 else if(a==='inspect')openRun=n
 else if(a==='stop')cancelRun(current)
 else if(['ack','pause','advance','fast'].includes(a)){
 if(a==='ack')acknowledge(current)
 if(a==='pause')pause(current)
 if(a==='advance')advance(current)
 if(a==='fast')for(let i=0;i<current.tasks.length&&current.state==='running';i++)advance(current)
 openRun=Math.min(current.cursor,current.tasks.length-1)
 }
 else if(a==='libTab')libTab=n
 else if(a==='file'){book=v;libTab=0}
 else if(a==='print'){window.print();return}
 else if(a==='export'||a==='exportPlan'){
 const payload=a==='exportPlan'?planInput():reportJSON(current)
 if(!payload)return
 const url=URL.createObjectURL(new Blob([JSON.stringify(payload,null,2)],{type:'application/json'}))
 const anchor=document.createElement('a');anchor.href=url;anchor.download=a==='exportPlan'?'aevp-plan.json':current.id+'-simulated.json';anchor.click();setTimeout(()=>URL.revokeObjectURL(url),1200);return
 }
 render()
}
syncSelection(true)
app.addEventListener('click',click);dlg.addEventListener('click',click);app.addEventListener('change',change)
render()
