'use strict'
// Registration is independent of installation, lab credentials and live adapters.
const cloudLabels={public:'阿里云公有云',apsara:'Apsara 专有云'}
const cloudStates={draft:'配置中',pending:'待审批',rejected:'已驳回',active:'已启用',paused:'已暂停',retiring:'待注销',removed:'已注销'}
const cloudOps={create:'保存环境',edit:'修改环境',issue:'签发授权',revoke:'撤销授权',test:'执行检查',sync:'同步模拟库存',submit:'提交审批',approve:'批准启用',reject:'驳回申请',pause:'暂停环境',resume:'恢复环境',retire:'申请注销',remove:'批准注销',keep:'保留环境'}
let ceId='',ceStep=0,ceProvider='public',cePage=0,ceFilter='',ceQuery=''
let readMode='',readView='access',netId='',switchId='',planMode='',logPage=0
function cloudReset(){
 evidenceFrom=""
 readMode='';planMode='';readView='access';netId=switchId=''
 ceId='';ceStep=0;ceProvider='public';cePage=0;ceFilter='';ceQuery=''
}
const cloudStore=()=>model.planning.cloudRegistry
const cloudRows=()=>cloudStore()?.rows||[]
const cloudPending=()=>cloudRows().filter(x=>['pending','retiring'].includes(x.status))
const cloudButton=(op,text,attr='',primary=false,disabled=false)=>
 '<button data-cloud="'+op+'" '+attr+' class="'+(primary?'primary':'')+'" '+(disabled?'disabled':'')+'>'+esc(text||cloudOps[op])+'</button>'
const cloudOpen=x=>cloudButton('open','查看详情 →','data-slug="'+esc(x.slug)+'"')
const cloudTime=t=>t?new Date(t*1000).toLocaleString('zh-CN',{hour12:false}):'尚未执行'
const cloudPass=x=>x.checks.length&&x.checks.every(c=>c[1]==='通过')
const cloudReady=x=>x.status==='active'&&x.valid&&x.expires*1000>Date.now()
function cloudStage(x){
 if(['pending','active','paused','retiring','removed'].includes(x.status))return 5
 return !x.valid?2:!cloudPass(x)?3:!x.synced||!Object.keys(x.inventory).length?4:5
}
function cloudList(){
 const rows=cloudRows(),items=rows.filter(x=>(!ceFilter||ceFilter===x.status)&&
   [x.name,x.slug,x.region,cloudLabels[x.cloud]].join(' ').toLowerCase().includes(ceQuery.toLowerCase()))
 const size=6,last=Math.max(0,Math.ceil(items.length/size)-1)
 cePage=Math.min(cePage,last)
 const card=(k,n,c)=>'<button class="ceMetric" data-cloud="filter" data-value="'+k+'" aria-pressed="'+(k===ceFilter)+'">'+n+'<strong>'+c+'</strong></button>'
 return '<div class="ce"><div class="ceHero space"><div><small>AEVP　/　离线沙箱</small><h2>项目云环境</h2><p>登记地域、核对只读权限，再为单集群安装选择环境。</p></div>'+
 (model.role==='engineer'?cloudButton('new','＋ 注册云环境','',true):'<b>复核员 · 授权与审批</b>')+'</div>'+
 '<div class="ceMetrics">'+card('','全部环境',rows.length)+['active','pending','draft','paused'].map(k=>card(k,cloudStates[k],rows.filter(x=>x.status===k).length)).join('')+'</div>'+
 '<section class="panel"><div class="space"><h2>环境目录</h2><div class="row"><input id="ceQuery" placeholder="名称、标识或地域" value="'+esc(ceQuery)+'">'+cloudButton('find','查询')+cloudButton('reset','重置')+'</div></div>'+
 (items.slice(cePage*size,cePage*size+size).map(x=>'<div class="ceLine"><div><b>'+esc(x.name)+'</b><small>'+esc(x.slug)+'</small></div><div>'+cloudLabels[x.cloud]+'<small>'+x.region+'</small></div><div>'+badge(cloudStates[x.status],cloudReady(x))+'<small>'+(x.valid?'只读授权 v'+x.version:x.expires?'授权过期':'未授权')+'</small></div>'+cloudOpen(x)+'</div>').join('')||'<p class="note">暂无匹配环境。由工程师登记草稿，复核员签发模拟授权。</p>')+
 '<div class="space"><small>共 '+items.length+' 个环境 · 按项目隔离</small><div class="row">'+cloudButton('prev','上一页','',false,!cePage)+(cePage+1)+' / '+(last+1)+cloudButton('more','下一页','',false,cePage===last)+'</div></div></section></div>'
}
function cloudPage(){
 if(!ceId&&readMode==="history")return readNav()+evidencePanel()
 if(!ceId)return model.planning.publicRead?readNav()+(readMode?readPanel():cloudList()):cloudList()
 const x=cloudRows().find(r=>r.slug===ceId),review=model.role==='reviewer',b=cloudButton
 if(!x&&ceId!=='_new')return cloudList()
 const editable=!review&&(!x||['draft','rejected'].includes(x.status))
 const steps=['选择云平台','环境信息','凭据授权','连接与权限','资源发现','确认注册']
 const progress=x?cloudStage(x):1
 const nav=steps.map((s,i)=>b('step',(i<progress?'✓ ':'0'+(i+1)+'　')+s,'data-step="'+i+'"',i===ceStep,i>progress)).join('')
 const label=(n,v)=>'<div><small>'+n+'</small><b>'+esc(v)+'</b></div>'
 const next=(i,text)=>b('step',text+' →','data-step="'+i+'"',true)
 let content='',actions=''
 if(ceStep===0){
  content='<div class="ceGrid">'+Object.entries(cloudLabels).map(([k,n])=>'<button class="ceProvider" data-cloud="provider" data-value="'+k+'" aria-pressed="'+(k===ceProvider)+'" '+(!editable?'disabled':'')+'>'+icon('cloud',30)+'<strong>'+n+'</strong><small>'+cloudStore().regions[k].join('　·　')+'</small></button>').join('')+'</div>'
  actions=next(1,'填写环境信息')
 }else if(ceStep===1){
  const pub=ceProvider==='public'
  content='<div class="ceGrid"><label>环境名称<input maxlength="40" id="ceName" value="'+esc(x?.name||(pub?'乌兰察布测试环境':'专有云测试环境'))+'"></label><label>环境标识<input id="ceSlug" maxlength="23" '+(x?'disabled':'')+' value="'+esc(x?.slug||(pub?'aliyun-wlc-lab':'apsara-test'))+'"></label><label>地域'+selectBox('ceRegion',cloudStore().regions[ceProvider],x?.region||cloudStore().regions[ceProvider][0])+'</label>'+
  label('所属项目',model.account)+label('执行方式','Local · 容器化 EE（模拟）')+label('授权范围','测试环境 · 仅读取')+'</div><p>标识使用 3–23 位小写字母、数字或连字符，以字母开头。修改配置会清除旧授权和检查结果。</p>'
  if(!editable)content='<fieldset disabled>'+content+'</fieldset>'
  actions=editable?b(x?'edit':'create','保存并继续 →','',true):next(2,'查看授权')
 }else if(ceStep===2){
  content='<div class="ceGrid">'+label('模拟授权',x.valid?'有效 · v'+x.version:x.expires?'已过期':'未签发')+label('凭据引用',x.method?'mock://'+model.account+'/'+x.slug+'/v'+x.version:'—')+label('有效截止',x.expires?cloudTime(x.expires):'—')+
  (review?'<label>模拟身份类型'+selectBox('ceMethod',cloudStore().methods,x.method||'STS')+'</label>':label('身份类型',x.method||'等待复核员'))+'</div><p class="note">授权有效期 8 小时，仅用于离线读取。轮换或撤销后需重新检查、同步和审批。请勿输入真实密钥。</p>'
  if(review&&!['removed','retiring'].includes(x.status))actions=(x.method?b('revoke'):'')+b('issue',x.method?'轮换授权':'签发模拟授权','',true)
  if(x.valid)actions+=next(3,'查看检查')
 }else if(ceStep===3){
  content='<div class="space"><p>最近一次模拟检查 · '+cloudTime(x.tested)+'</p><label>故障场景 '+selectBox('ceFault',['','DNS','STS 身份','VPC'],'',{'':'正常','DNS':'DNS 不可达','STS 身份':'身份不符','VPC':'VPC 读取被拒'})+'</label></div><div class="ceGrid">'+x.checks.map(([k,v])=>'<div class="ceResult space"><b>'+k+'</b>'+badge(v,v==='通过')+'</div>').join('')+'</div>'+
  (x.checks.length&&!cloudPass(x)?'<p class="issue">请检查模拟网络、身份或授权范围。选择「正常」重新检查后再同步。</p>':'')
  if(x.valid&&['draft','rejected'].includes(x.status))actions=b('test','执行模拟检查','',true)
  if(cloudPass(x))actions+=next(4,'资源发现')
 }else if(ceStep===4){
  content='<p>'+esc(x.region)+'　·　样例剩余容量　·　'+cloudTime(x.synced)+'</p><div class="ceGrid ceStock">'+Object.entries(x.inventory).map(([k,v])=>label(k,v)).join('')+'</div><p class="note">仅同步此地域的配额与价格样例，不枚举真实实例。保留安装库存和现有集群，不自动纳管。</p>'
  if(x.valid&&['draft','rejected','active'].includes(x.status))actions=b('sync','同步模拟库存','',true)
  if(Object.keys(x.inventory).length)actions+=next(5,'核对登记信息')
 }else{
  content='<div class="ceGrid">'+label('云平台 / 地域',cloudLabels[x.cloud]+' · '+x.region)+label('只读授权',x.valid?x.method+' · v'+x.version:'不可用')+label('连接与权限',x.checks.filter(c=>c[1]==='通过').length+' / 9 通过')+label('模拟库存',Object.keys(x.inventory).length+' 类 · '+cloudTime(x.synced))+label('执行方式','Local · 单集群')+label('状态',cloudStates[x.status])+'</div><p class="note">启用后仅可用于离线安装草稿。安装授权、预算和变更审批独立生效。</p>'
  if(editable&&x.valid)actions=b('submit',null,'',true)
  if(review&&x.status==='pending'&&!x.self)actions=selectBox('ceReason',['请复核地域','请重新核验权限','请重新同步模拟库存'],'')+b('reject')+b('approve',null,'',true,!x.valid)
  if(review&&x.status==='active')actions=b('pause')
  if(x.status==='paused')actions=review?b('resume',null,'',true,!x.valid):b('retire')
  if(review&&x.status==='retiring'&&!x.self)actions=b('keep')+b('remove')
  if(!review&&cloudReady(x))actions=b('install','进入安装向导 →','data-slug="'+x.slug+'"',true)
 }
 return '<div class="ce"><section class="ceHero"><div class="space"><div><small>离线注册　/　'+cloudLabels[ceProvider]+'</small><h2>'+esc(x?.name||'注册云环境')+'</h2></div>'+b('list','返回环境目录')+'</div><div class="ceSteps">'+nav+'</div></section>'+
 '<section class="panel"><div class="space"><h2>0'+(ceStep+1)+'　'+steps[ceStep]+'</h2>'+badge(x?cloudStates[x.status]+' · R'+x.rev:'新草稿',x&&cloudReady(x))+'</div>'+
 (x?.reason?'<p class="issue">'+esc(x.reason)+'</p>':'')+content+'<div class="row ceActions">'+actions+'</div></section>'+
 (x?'<details class="panel"><summary>最近操作 · '+x.events.length+' 条</summary>'+x.events.map(([op,t])=>'<p>'+cloudTime(t)+'　'+cloudOps[op]+'</p>').join('')+'</details>':'')+'</div>'
}
function cloudTargets(){
 const active=cloudRows().filter(cloudReady)
 return '<div class="note"><b>已启用的模拟环境</b>　'+(active.map(x=>cloudButton('install',(cloudBinding?.slug===x.slug?'✓ ':'')+x.name+' · '+x.region,'data-slug="'+x.slug+'"')).join(' ')||'暂无')+'　<button data-tab="cloudPage">云环境管理 →</button></div>'
}
async function cloudClick(btn){
 const {cloud:op,slug,value,step:index}=btn.dataset
 if(op.startsWith("kl"))return keyLabAction(op)
 if(op==='history'&&eeHistorySnapshot()){
  evidenceFrom=tab;tab='cloudPage';ceId='';readMode='history';render();return
 }
 if(op==='evBack'&&evidenceFrom){tab=evidenceFrom;evidenceFrom='';readMode='';render();return}
 if(op==='scope'){evidenceFrom='';planMode='';readMode=value;readView='access';netId=switchId='';render();return}
 if(op==='view'){readView=value;logPage=0;render();return}
 if(op==='net'){netId=value;switchId='';render();return}
 if(op==='sub'){switchId=value;render();return}
 if(op==='logs'){logPage=Number(value);render();return}
 if(op==='resumeRead'){planMode=value;readMode=value;readView='map';render();return}
 if(op==='exitPlan'){planMode='';render();return}
 if(op==='leaveRead'){planMode='';tab='cloudPage';render();return}
 if(op==='read'){
  const row=model.planning.publicRead[readMode]
  if(['bind','revoke'].includes(value)&&!confirm(value==='bind'?row.intake?'仅保存加密凭据，不连接云端。继续？':'授权读取身份和四类资源首页，旧审批和定时采集将失效。继续？':'撤销 Portal 读取授权并保留历史快照？'))return
  const args={mode:readMode,op:value,rev:row.rev}
  if(value==='bind'){args.slot=$('readSlot').value;args.auth=document.querySelector('input[name=readAuth]:checked').value}
  if(value==="bind"&&row.sealed&&args.auth==="ak")return sealedBinding(row,args.slot)
  if(value==='schedule')args.interval=Number($('readPeriod').value)
  if(['check','sync'].includes(value))args.scenario=$('wlcCase')?.value||'normal'
  if(value==='plan'){
   args.vpc=netId;args.switch=switchId
   planMode=readMode
   return request('public-read',args,'deploy')
  }
  return request('public-read',args)
 }
 const x=cloudRows().find(r=>r.slug===(slug||ceId))
 if(op==='restore'){
  const k=draftKey()
  if(k&&sessionStorage.getItem(k+'.beforeCloud')){
   sessionStorage.setItem(k,sessionStorage.getItem(k+'.beforeCloud'))
   if(restoreDraft())sessionStorage.removeItem(k+'.beforeCloud')
   else return notify('之前的草稿暂不可用')
  }
 }else if(op==='install'){
  if(!x||!cloudReady(x))return notify('请刷新并检查环境授权')
  if((editing&&draft||hasDraft())&&!confirm('当前标签页已有安装草稿，是否切换到所选环境？原草稿会单独保存。'))return
  const slot=x.cloud==='apsara'?'apsara-lab':x.region==='cn-hangzhou'?'public-east':'public-lab'
  const target=model.planning.wizard.defaults.find(t=>t.slot===slot)
  if(!target)return notify('缺少对应模拟安装目标')
  const k=draftKey()
  if(k&&sessionStorage.getItem(k)&&!sessionStorage.getItem(k+'.beforeCloud'))sessionStorage.setItem(k+'.beforeCloud',sessionStorage.getItem(k))
  siteMode=false
  newDraft({hubMode:'isolated',clusters:[{...target,region:x.region,executor:'Local',version:''}]})
  cloudBinding={slug:x.slug,rev:x.rev}
  tab='deploy'
 }else if(op==='list'||op==='reset')cloudReset()
 else if(op==='find'){ceQuery=$('ceQuery').value.trim();cePage=0}
 else if(op==='filter'){ceFilter=value;cePage=0}
 else if(op==='prev'||op==='more')cePage+=op==='prev'?-1:1
 else if(op==='new'){cloudReset();ceId='_new'}
 else if(op==='open'){ceId=x.slug;ceProvider=x.cloud;ceStep=cloudStage(x);tab='cloudPage'}
 else if(op==='provider')ceProvider=value
 else if(op==='step')ceStep=Number(index)
 else{
  const data={op,slug:x?.slug,rev:x?.rev||0}
  if(['create','edit'].includes(op)){
   Object.assign(data,{slug:$('ceSlug').value.trim(),name:$('ceName').value.trim(),cloud:ceProvider,region:$('ceRegion').value})
   if(!/^[a-z][a-z0-9-]{1,21}[a-z0-9]$/.test(data.slug)||!/^[\u4e00-\u9fffA-Za-z0-9][\u4e00-\u9fffA-Za-z0-9 ._-]{1,39}$/.test(data.name))return notify('请检查名称和标识格式')
   if(op==='create'&&cloudRows().some(r=>r.slug===data.slug))return notify('该标识已登记')
  }
  if(op==='issue')data.method=$('ceMethod').value
  if(op==='test')data.fault=$('ceFault').value
  if(op==='reject')data.reason=$('ceReason').value
  if(['remove','revoke','pause','edit','retire'].includes(op)||op==='issue'&&x.method){
   if(!confirm('确认'+(op==='issue'?'轮换授权':cloudOps[op])+'？仅影响当前模拟环境。'))return
  }
  await request('cloud-change',data)
  if(!model)return
  const saved=cloudRows().find(r=>r.slug===data.slug)
  if(!saved||saved.rev!==data.rev+1)return
  ceId=saved.slug;ceProvider=saved.cloud
  ceStep=({create:2,edit:2,issue:2,revoke:2,test:3,sync:4})[op]??5
  notify(cloudOps[op]+'完成 · 离线模拟')
 }
 render()
}

function readNav(){
 return '<div class="wlcNav">'+[['','模拟注册'],['fixture','EE 离线验证'],['live','真实云 · 只读'],...(eeHistorySnapshot()?[['history','真实采集快照']]:[])].map(([v,t])=>cloudButton('scope',t,'data-value="'+v+'"',readMode===v)).join('')+'</div>'
}
function readPanel(){
 const x=model.planning.publicRead[readMode], demo=readMode==='fixture', review=model.role==='reviewer'
 const labels={off:'未授权',bound:'待核验',checked:'待申请',pending:'待复核',approved:'同步已获批',rejected:'已驳回'}
 const problems={denied:'读取权限不足',failed:'采集未完成',expired:x.auth==='ak'?'读取授权过期':'临时凭据过期',mismatch:'身份与预设不符'}
 const button=(op,t,p=true)=>cloudButton('read',t,'data-value="'+op+'"',p)
 const types=[['ECS','云服务器'],['VPC','专有网络'],['VSwitch','交换机'],['SLB','负载均衡']]
 const current=x.synced&&x.status==='ok'&&x.source===x.version&&x.stage==='approved'&&!x.expired&&x.enabled
 const job=x.job||{},working=['queued','running'].includes(job.state)
 const latest=current&&x.status==='ok'&&x.details&&x.synced*1000>Date.now()-3600000
 let actions=''
 if(x.intake){
  actions='仅加密保管 · 云端核验与资源同步已锁定。'
  if(review)actions+=x.stage==='off'?'<select id="readSlot"><option value="primary">主凭据</option></select><input type="radio" name="readAuth" value="ak" checked hidden>'+button('bind','加密录入 RAM AK/SK'):button('revoke','撤销授权')
 }else if(!x.enabled)actions=demo?'离线验证未启用':'真实连接已锁定。需单独启用服务端读取通道及专用 EE，离线授权无法沿用。'
 else if(review){
  if(x.stage==='pending')actions=(x.expired?'':button('approve','批准只读同步'))+button('reject','驳回',false)
  actions+=`<div class="authChoice" role="radiogroup" aria-label="认证方式">
   <label><input type="radio" name="readAuth" value="sts" ${x.auth!=='ak'?'checked':''}><span><b>STS 临时凭据</b><small>使用外部签发的临时令牌</small></span></label>
   <label><input type="radio" name="readAuth" value="ak" ${x.auth==='ak'?'checked':''}><span><b>RAM AK/SK</b><small>直接核验 RAM 用户 · 无需扮演角色</small></span></label>
   <div>长期密钥仅由专用 EE 读取。Portal 授权最长 1 小时，密钥本身不会自动失效。</div></div>`
  actions+='<label>凭据引用　<select id=readSlot><option value=primary>主引用 · primary</option><option value=standby '+(x.slot==='standby'?'selected':'')+'>备用引用 · standby</option></select></label>'+button('bind',x.version?'轮换授权':'绑定并授权核验',x.stage!=='pending')
  if(x.stage!=='off')actions+=button('revoke','撤销授权',false)
 }else if(x.stage==='off'||x.expired)actions='请复核员绑定或轮换凭据授权。'
 else if(x.stage==='pending')actions='已提交申请，等待复核员审批。'
 else if(x.stage==='checked')actions=button('submit','申请只读同步')+button('check','重新核验',false)
 else actions=(demo?'<select id="wlcCase" aria-label="模拟场景"><option value="normal">正常样本</option><option value="wrong">身份不符</option><option value="expired">凭据过期</option><option value="denied">VPC 权限不足</option><option value="delta">新增一台 ECS</option><option value="broken">第二页异常</option></select>':'')+(x.stage==='approved'?button('sync',demo?'同步模拟资源':'同步云资源'):button('check','核验身份与权限'))
 if(!review&&x.enabled&&working)actions=button('cancel','取消任务',false)
 if(!review&&x.enabled&&!x.expired&&['failed','cancelled'].includes(job.state)&&(job.op==='check'||x.stage==='approved'))actions+=button('retry','重试任务',false)
 const nav=[['access','凭据与权限'],['map','资源拓扑'],['jobs','同步任务'],['audit','操作审计']].map(([k,t])=>cloudButton('view',t,'data-value="'+k+'"',readView===k)).join('')
 const status={queued:'排队中',running:'采集中',done:'已完成',failed:'失败',cancelled:'已取消'}
 const task=job.id?`<div class="wTask"><b>${job.op==='check'?'身份核验':'资源同步'} · ${status[job.state]}</b>　${job.id}　${cloudTime(job.at)} ${working?' · 刷新查看进度':''}</div>`:''
 const controls=`<div class="wlcNav">${actions}</div>`
 const head=`<div class="wlc">
 <div class="wlcHero"><div>${demo?'离线样本　 /　 容器网络隔离':'真实环境　 /　 只读访问'}<h2>乌兰察布 · cn-wulanchabu</h2>阿里云公有云　 ·　 ${x.version?(x.auth==='ak'?'RAM AK/SK':'STS 临时凭据'):'待选择认证方式'}　 ·　 ${x.version?'版本 '+x.version:'尚未绑定'}</div>
 <strong>${!x.enabled?'未启用':x.expired?'授权过期':labels[x.stage]}</strong></div>
 <div class="wlcNav wTabs">${nav}</div>${task}`
 if(readView==='map')return head+readMap(x,latest,!review&&!working)+'</div>'
 if(readView==='audit')return head+readHistory(x)+'</div>'
 if(readView==='jobs')return head+readJobs(x,review,working,controls,button)+'</div>'
 return head+(!demo&&!x.sealed?keyLabPanel(review):"")+`<section><strong>${review?'复核员 · 读取授权':'工程师 · 资源发现'}</strong>
 <p>${demo?'使用合成数据，核验结果和库存仅保留在离线区。':x.sealed?'浏览器加密 · OpenBao 保管 · 专用 EE 按任务取用。':'密钥只在专用 EE 内挂载，Portal 不接收密钥。'}读取范围不含创建、变更或安装权限。</p>
 <p>当前引用　${x.version?(demo?'fixture':'secret')+'://wlc/'+x.slot:'未设置'}　 ·　 授权范围　身份核验与只读发现</p>
 ${controls}</section>
 <section><strong>身份与权限核验</strong>　${x.checked&&x.stage!=='off'&&x.status?cloudTime(x.checked):'等待核验'}
 <div class="wlcGrid">${[['STS','调用身份'],...types].map(([k,t])=>`<div>${t} · ${k}<b>${({ok:'通过',denied:'拒绝'})[x.checks[k]]||'—'}</b></div>`).join('')}</div>
 ${readRights(x)}
 ${problems[x.status]?'<p class="wlcWarn">'+problems[x.status]+'，本次未更新库存。</p>':''}
 ${x.expires?'授权截止　'+cloudTime(x.expires):''}</section>
 <section><strong>${demo?'模拟库存':'真实库存'} · ${x.synced?(current?'最近同步':'保留的历史快照'):'尚未同步'}</strong>　${x.synced?'v'+x.source+'　'+cloudTime(x.synced):'审批后按需读取，全部分页成功才更新库存'}
 <div class="wlcGrid">${types.map(([k,t])=>`<div>${t}<b>${x.counts[k]??'—'}</b>${x.diff?'新增 '+x.diff[k][0]+'　移除 '+x.diff[k][1]:''}</div>`).join('')}</div></section></div>`
}

function readRights(x){
 const apis={STS:'sts:GetCallerIdentity',ECS:'ecs:DescribeInstances',VPC:'vpc:DescribeVpcs',VSwitch:'vpc:DescribeVSwitches',SLB:'slb:DescribeLoadBalancers'}
 return '<details '+(x.status==='denied'?'open':'')+'><summary>查看 API 与授权建议</summary>'+Object.entries(apis).map(([k,a])=>'<div class="wRow"><code>'+a+'</code><span>'+(({ok:'已通过',denied:'拒绝 · 请复核该只读动作的授权范围'})[x.checks[k]]||'未核验')+'</span></div>').join('')+'</details>'
}
function readJobs(x,review,working,controls,b){
 const periods=[0,...(readMode==='fixture'?[30]:[]),300,900,1800,3600]
 const valid=x.enabled&&x.stage==='approved'&&!x.expired
 return `<section><strong>后台同步</strong><p>仅在授权有效时运行。关闭浏览器不影响任务。取消后丢弃结果，已发出的读取可能继续执行。</p>
 ${review?'复核员仅查看进度':controls}</section>
 <section><strong>定时采集</strong><p>${x.interval?'每 '+x.interval+' 秒 · 下次 '+cloudTime(x.due):'未开启'}　 ·　 同步失败或授权过期时停止</p>
 ${!review&&valid&&!working?'<div class="wlcNav"><select id=readPeriod>'+periods.map(n=>'<option value="'+n+'" '+(n===x.interval?'selected':'')+'>'+(n===0?'关闭定时采集':n===30?'30 秒 · 仅模拟':n/60+' 分钟')+'</option>').join('')+'</select>'+b('schedule','保存周期')+'</div>':''}</section>`+readHistory(x,true)
}
function readHistory(x,jobs=false){
 const ops={bind:'绑定 / 轮换',check:'身份核验',submit:'提交申请',approve:'批准同步',reject:'驳回',sync:'资源同步',revoke:'撤销',cancel:'取消任务',retry:'重试',schedule:'调整周期',timer:'定时触发',plan:'引用安装网络',timeout:'超时'}
 const states={ok:'成功',denied:'拒绝',expired:'过期',failed:'失败',mismatch:'身份不符',running:'执行中',queued:'已排队'}
 const rows=x.events.filter(i=>!jobs||['sync','timer','retry','cancel','schedule','timeout'].includes(i.op))
 return '<section><strong>'+(jobs?'同步记录':'操作审计')+'</strong>　最近 '+rows.length+' 条'+rows.slice(logPage*8,logPage*8+8).map(i=>`<div class="wRow"><span>R${i.rev} · ${cloudTime(i.at)}</span><span>${({system:'系统',reviewer:'复核员',engineer:'工程师'})[i.role]||'历史'} · ${i.who}</span><b>${ops[i.op]||'历史操作'} · ${states[i.result]||'—'}</b><span>${i.auth==='ak'?'AK/SK':'STS'} · ${i.slot||'—'} / v${i.version||'—'}　${i.op==='schedule'?(i.interval||0)+' 秒':i.job||''}</span></div>`).join('')+'<div class="wlcNav">'+[...Array(Math.ceil(rows.length/8))].map((_,i)=>cloudButton('logs',String(i+1),'data-value="'+i+'"',logPage===i)).join('')+'</div></section>'
}
function readMap(x,latest,edit){
 const d=x.details
 if(!d)return '<section>'+(x.status==='denied'?'权限不足，无法确认库存。':'尚未完成 Portal 同步。')+(readMode==='live'&&eeHistorySnapshot()?cloudButton('scope','查看独立 EE 快照','data-value="history"'):'')+'</section>'
 if(Object.values(d).every(rows=>rows.length===0))return '<section>最近一次同步成功 · 可见库存为空，暂无拓扑。</section>'
 const v=d.VPC.find(r=>r.id===netId)||d.VPC[0]
 netId=v?.id||''
 const subs=d.VSwitch.filter(r=>r.vpc===netId&&netId)
 const sw=subs.find(r=>r.id===switchId)||subs[0]
 switchId=sw?.id||''
 const nodes=['ECS','SLB'].flatMap(k=>d[k].map(r=>({...r,k})))
 const linked=nodes.filter(r=>switchId&&r.switch===switchId&&(!r.vpc||r.vpc===netId))
 const card=(r,k,op,active,detail)=>`<button class="wNode ${active?'chosen':''}" data-cloud="${op}" data-value="${r.id}"><small>${k}　·　${r.state||'未知'}</small><b>${r.cidr||r.id.slice(0,12)}</b>${detail}</button>`
 return `<section><strong>${latest?'资源拓扑':'历史快照 · 禁止引用'}</strong>　${cloudTime(x.synced)}　 ·　 ${x.counts.VPC} 个 VPC　${x.counts.VSwitch} 台交换机　${nodes.length} 个服务资源
 <div class="wTree"><div><h3>专有网络　→</h3>${d.VPC.map(r=>card(r,'VPC','net',r===v,r.id.slice(0,10))).join('')||'暂无网络'}</div>
 <div><h3>交换机　→</h3>${subs.map(r=>card(r,'VSwitch','sub',r===sw,r.zone)).join('')||'暂无交换机'}</div>
 <div><h3>已关联资源</h3>${linked.map(r=>`<div class="wNode"><small>${r.k}　·　${r.state}</small><b>${r.id.slice(0,12)}</b>${r.zone}</div>`).join('')||'未发现关联'}</div></div>
 ${latest&&edit&&sw?.state.toLowerCase()==='available'?cloudButton('read','引用到安装向导 →','data-value="plan"',true):''}</section>
 <section><strong>库存明细 · 脱敏标识</strong>${Object.entries(d).map(([k,rows])=>`<details><summary>${k}　${rows.length} 项</summary>${rows.map(r=>`<div class="wRow"><code>${r.id.slice(0,14)}</code><span>${r.zone||'—'}</span><span>${r.cidr||r.state}</span><span>VPC　${r.vpc.slice(0,10)||'—'}</span></div>`).join('')}</details>`).join('')}</section>`
}
function readWizard(){
 const x=model.planning.publicRead[planMode],p=x.plan
 const valid=x.enabled&&p&&x.stage==='approved'&&!x.expired&&x.expires*1000>Date.now()+30000&&x.status==='ok'&&p.version===x.version&&p.snapshot===x.snapshot&&x.synced*1000>Date.now()-3600000
 return '<div class="wlc"><section><strong>安装向导 · 只读网络规划</strong><p>乌兰察布 · '+(planMode==='fixture'?'离线样本':'真实库存')+' · 单集群 · 禁止执行</p>'+
 (valid?`<div class="wlcGrid"><div>VPC<b>${p.vpc.slice(0,10)}</b></div><div>交换机<b>${p.switch.slice(0,10)}</b></div><div>可用区<b>${p.zone}</b></div><div>子网<b>${p.cidr}</b></div></div>快照 ${p.snapshot} · 凭据 v${p.version}`:'引用已失效，请重新选择网络。')+
 (valid?'<h3>单集群规划</h3><div class="wlcNav"><label>目标地域　cn-wulanchabu</label><label>版本　'+selectBox('wlcVersion',Object.keys(model.planning.wizard.releases),'')+'</label><label>安装方式　'+selectBox('wlcMethod',['Assisted','Agent-based'],'Assisted')+'</label><label>Worker 数量　'+selectBox('wlcNodes',[2,3,4,5,6],2)+'</label></div><p>以上参数仅供试算前核对，不写入执行计划。</p>':'')+
 '<p>只读规划独立保存，不覆盖现有安装草稿。新快照、授权变更或快照超过一小时后需重新选择。</p>'+cloudButton('leaveRead','返回云环境管理')+' '+cloudButton('exitPlan','返回原安装向导')+'</section></div>'
}

// Disposable lab only. No user-supplied cloud key is accepted.
function keyLabPanel(review){
 if(location.origin!=='http://127.0.0.1:49187')return ''
 return `<section class="keyLab"><header><div><small>凭据保护　 /　 隔离演练</small><h2>乌兰察布 · RAM AK/SK</h2></div><b>仅合成样本</b></header>
 <div class="keyFlow"><div>01　浏览器加密<small>AES-256-GCM</small></div><div>02　OpenBao · Transit<small>RSA-OAEP · KV v2</small></div><div>03　容器代理 · 单次执行<small>本地模拟 · 禁止云调用</small></div></div>
 <div id="klTrust">连接安全服务后显示部署模式。真实凭据已锁定。</div>
 <div id="klBody">${cloudButton('kl','查看凭据状态','',true)}</div><p id="klMsg" role="status"></p></section>`
}
async function keyLabAction(op){
 const review=model.role==='reviewer', area=$('klBody')
 const api=async body=>{
  const response=await fetch('/api/v1/key-lab',{method:'POST',cache:'no-store',headers:{Authorization:'Bearer '+key,'Content-Type':'application/json'},body:JSON.stringify(body)})
  if(!response.ok)throw Error()
  return response.json()
 }
 const b64=b=>btoa(String.fromCharCode(...new Uint8Array(b)))
 const bytes=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0))
 const enc=new TextEncoder()
 try{
  const s=await api({op:'status'}),version=s.version
  const trust=state=>{
   const dual=state.enhanced
   $('klTrust').innerHTML='<div class="klRoute"><strong>'+(dual?'增强安全 · 双节点模拟':'Lite · 同机容器')+'</strong><span>'+(dual?'双向 TLS 1.3':'本机套接字')+'</span><span>OpenBao 已解封</span><span>2 / 3 解封门限</span></div><p>'+(dual?'Portal 节点只能提交请求。独立保管员批准后可执行一次，有效期 90 秒。':'同机管理员可调用代理。仅用于合成演练。')+'</p>'
  }
  trust(s)
  if(op==='klNew'){
   area.innerHTML=`<label>新样本 · v${version+1}<input id="klSecret" type="password" readonly autocomplete="off"></label><button type="button" id="klEye">显示 10 秒</button>
   <label>测试动态码<input type="password" inputmode="numeric" maxlength="6" id="klOtp" autocomplete="off"></label>${cloudButton('klSeal','加密保存','',true)}${cloudButton('kl','取消')}`
   const field=$('klSecret'),eye=$('klEye')
   field.value='LAB-'+crypto.randomUUID().replaceAll('-','')
   let timer
   const hide=()=>{clearTimeout(timer);field.type='password';eye.textContent='显示 10 秒'}
   eye.onclick=()=>{if(field.type==='text')return hide();field.type='text';eye.textContent='立即隐藏';timer=setTimeout(hide,10000)}
   eye.onblur=hide
   window.addEventListener('blur',hide,{once:true})
   area.dataset.version=version
   return
  }
  let msg=''
  if(op==='klSeal'){
   if(Number(area.dataset.version)!==version)throw Error()
   const otp=$('klOtp').value,plain=enc.encode($('klSecret').value)
   area.replaceChildren()
   const label=enc.encode('north/cn-wulanchabu/primary/'+(version+1))
   const pub=await crypto.subtle.importKey('spki',bytes(s.public),{name:'RSA-OAEP',hash:'SHA-256'},false,['wrapKey'])
   const dek=await crypto.subtle.generateKey({name:'AES-GCM',length:256},true,['encrypt'])
   const iv=crypto.getRandomValues(new Uint8Array(12))
   const cipher=await crypto.subtle.encrypt({name:'AES-GCM',iv,additionalData:label},dek,plain)
   plain.fill(0)
   const wrapped=await crypto.subtle.wrapKey('raw',dek,pub,{name:'RSA-OAEP'})
   await api({op:'seal',version,otp,iv:b64(iv),cipher:b64(cipher),wrapped:b64(wrapped)})
   msg='动态码核验通过 · 已保存密文，原值不可回显'
  }
  if(op==='klProbe'){
   if(Number(area.dataset.version)!==version)throw Error()
   await api({op:'probe',version})
   msg='模拟执行成功 · 本次授权已消费'
  }
  const now=await api({op:'status'})
  trust(now)
  area.dataset.version=now.version
  area.innerHTML='<strong>'+(now.version?'主引用 · v'+now.version+'　'+(now.used?'已消费':now.enhanced?(now.approved?'独立授权已批准':'等待独立授权'):'待使用'):'尚未录入')+'</strong>'+
   (review?cloudButton('klNew',now.version?'替换样本':'新增样本','',true):cloudButton('klProbe','执行一次模拟核验','',true,!now.version||now.used||(now.enhanced&&!now.approved)))+cloudButton('kl','刷新状态')
  $('klMsg').textContent=msg
 }catch{
  $('klTrust').textContent='未确认授权状态，暂停使用。'
  area.innerHTML=cloudButton('kl','重新检查')
  $('klMsg').textContent='操作未完成，请核对版本、动态码及授权状态。'
 }
}

async function sealedBinding(row,slot){
 const session=key
 const send=async body=>{
  if(!session||session!==key||model.role!=='reviewer')throw Error()
  const r=await fetch('/api/v1/wlc-envelope',{method:'POST',redirect:'error',cache:'no-store',
   headers:{Authorization:'Bearer '+session,'Content-Type':'application/json','X-Portal-Expected-Role':'reviewer'},body:JSON.stringify(body)})
  if(!r.ok)throw Error()
  return r.json()
 }
 const d=document.createElement('dialog')
 try{
  if(!window.isSecureContext)throw Error()
  const info=await send({})
  const der=Uint8Array.from(atob(info.spki),c=>c.charCodeAt(0))
  const hex=bytes=>Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('')
  if(hex(new Uint8Array(await crypto.subtle.digest('SHA-256',der)))!==info.fingerprint)throw Error()
  const pub=await crypto.subtle.importKey('spki',der,{name:'RSA-OAEP',hash:'SHA-256'},false,['encrypt'])
  if(pub.algorithm.modulusLength!==3072||session!==key)throw Error()
  d.className='wlcEnvelope'
  d.innerHTML='<h3>乌兰察布 · 加密录入</h3><p>请通过保管席独立核对公钥 SHA-256</p><code style="overflow-wrap:anywhere"></code><p>仅授权查询 1 小时。原 RAM 密钥权限和有效期不变。</p><label>AccessKey ID <input type="password" autocomplete="off" maxlength="64"></label><br><label>AccessKey Secret <input type="password" autocomplete="new-password" maxlength="96"></label><p><label><input type="checkbox"> 已独立核对指纹</label></p><button>取消</button> <button class="primary">加密并绑定</button>'
  if(row.intake)d.querySelectorAll('p')[1].textContent='仅保管 1 小时，云端核验已锁定。RAM 密钥本身不会失效。'
  d.querySelector('code').textContent=info.fingerprint
  const [id,secret,verified]=d.querySelectorAll('input')
  const [cancel,submit]=d.querySelectorAll('button')
  document.body.append(d)
  d.showModal()
  const ok=await new Promise(resolve=>{
   const stop=()=>d.close()
   const timeout=setTimeout(stop,120000)
   window.addEventListener('pagehide',stop)
   cancel.onclick=stop
   submit.onclick=()=>{
    if(!verified.checked||!id.value.trim()||!secret.value.trim())return
    d.close('ok')
   }
   d.onclose=()=>{clearTimeout(timeout);window.removeEventListener('pagehide',stop);resolve(d.returnValue==='ok')}
  })
  if(!ok)return
  const ref=hex(crypto.getRandomValues(new Uint8Array(16)))
  const raw=new TextEncoder().encode(JSON.stringify({id:id.value.trim(),secret:secret.value.trim(),region:'cn-wulanchabu',slot,ref,version:row.version+1,expires:Math.floor(Date.now()/1000)+3600}))
  id.value=secret.value=''
  let encrypted
  try{encrypted=await crypto.subtle.encrypt({name:'RSA-OAEP'},pub,raw)}finally{raw.fill(0)}
  await send({slot,rev:row.rev,ref,box:btoa(String.fromCharCode(...new Uint8Array(encrypted)))})
  await request()
 }catch{notify('加密录入未确认，请刷新核对版本及安全通道。')}
 finally{d.querySelectorAll('input').forEach(i=>i.value='');d.remove()}
}

// Read-only historical evidence lives outside the installation inventory.
let evidenceFrom=''
function eeHistorySnapshot(){
 return model.account==='north'&&['engineer','reviewer'].includes(model.role)&&model.planning?.eeHistory
}
function evidenceLink(page){
 const x=eeHistorySnapshot()
 const notes={overview:'独立 EE 采集',planning:'规格数不代表配额或报价',deploy:'仅供选型，不能作为安装授权',fleet:'云资源与纳管集群分开统计',capacity:'规格数不计入容量或预算',clusters:'云资源不会自动注册为集群',management:'历史结果不替代部署前检查'}
 if(!x||!notes[page])return ''
 const count=Object.values(x.counts).reduce((a,b)=>a+b,0)
 return '<div class="evLink"><div><b>真实快照 · 乌兰察布</b>　'+Object.keys(x.zones).length+' 个可用区 · '+count+' 项可见资源　<small>'+notes[page]+' · 下方为原业务数据</small></div>'+cloudButton('history','查看采集结果 →')+'</div>'
}
function evidencePanel(){
 const x=eeHistorySnapshot()
 if(!x)return '<section class="panel">尚无可用采集记录</section>'
 const labels={ECS:'ECS 实例',VPC:'专有网络',VSwitch:'交换机',SLB:'传统 SLB',Disk:'云盘',SecurityGroup:'安全组',EIP:'弹性公网 IP',NAT:'NAT 网关'}
 const empty=Object.values(x.counts).every(n=>n===0)
 const time=t=>new Date(t*1000).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})
 const rows=Object.entries(x.zones).sort().map(([z,[all,ok]])=>`<div class="evZone"><b>可用区 ${z.toUpperCase()}</b><div><i style="width:${100*ok/(all||1)}%"></i></div><strong>${ok} / ${all}</strong></div>`).join('')
 return `<div class="evReport">
 <section class="evHead"><div><span>真实采集　 /　 独立 EE　 /　 历史快照</span><h2>乌兰察布 · ${x.region}</h2>北京时间　${time(x.at)} 至 ${time(x.extra).split(' ').pop()}　·　两批取用</div>
 <div><b>10 / 10 查询成功</b><br>仅供参考 · 不可用于安装</div></section>
 <section class="panel"><h2>可见库存　<small>${empty?'采集成功 · 库存为空':'按资源类型汇总'}</small></h2>
 <div class="evCounts">${Object.entries(labels).map(([k,v])=>`<div>${v}<strong>${x.counts[k]}</strong></div>`).join('')}</div>
 <p>${empty?'当前身份在该地域未查到这八类资源，暂无可绘制的网络拓扑。':'本次仅保留汇总，不含资源关联明细。'} 不影响模拟环境和已纳管集群。</p></section>
 <section class="panel"><h2>实例规格　<small>按量付费 · VPC · 可用种类 / 返回种类</small></h2>${rows}
 <p>各区规格可能重叠。数量不代表可购买台数、配额或实时库存。</p></section>
 <div class="evLink"><div>独立采集未经过 Portal 双角色同步审批，刷新页面不会重新访问云端。</div>${evidenceFrom?cloudButton('evBack','返回来源页'):''}</div></div>`
}
