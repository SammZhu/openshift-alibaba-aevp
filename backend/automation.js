'use strict'
function automation(){return '<div id="au">读取项目记录…</div>'}
function installState(){return automation()}
async function automationMount(){
 const host=$('au')
 if(!host)return
 const root=document.createElement('div'),engineer=model.role==='engineer'
 host.replaceChildren();host.attachShadow({mode:'open'}).append(root)
 const style=`<style>
 *{box-sizing:border-box} :host{display:block;font:14px/1.55 system-ui;color:#173451}
 button,select,input{font:inherit;border:1px solid #c9d9ea;border-radius:8px;padding:8px 13px;background:white;color:#193b60;max-width:100%}
 button{cursor:pointer;font-weight:600}button:hover,.selected{background:#edf5ff;border-color:#4183db;color:#125bc6}
 button:disabled{opacity:.52;cursor:default}.primary{background:#1259cd;color:white;border-color:#1259cd}.primary:hover{background:#1146a4;color:white}
 section,.hero{background:white;border:1px solid #d9e5f2;border-radius:14px;padding:20px;margin:14px 0}
 .hero{background:linear-gradient(115deg,#112c4d,#105970);color:white;padding:23px;border:0}
 h2,h3,p{margin:0 0 10px}h2{font-size:22px}h3{font-size:17px}small,.muted{color:#5b718b;font-size:13px}.hero small{color:#c1dfef}
 .row,.bar{display:flex;align-items:center;gap:10px;flex-wrap:wrap}.bar{justify-content:space-between}
 .grid{display:grid;grid-template-columns:minmax(245px,31%) minmax(0,1fr);gap:16px}
 .stat{display:grid;grid-template-columns:repeat(4,1fr);gap:18px;margin-top:18px}.stat b{display:block;font-size:19px}
 .nav{display:flex;gap:12px;flex-wrap:wrap;border-bottom:1px solid #ccdced}.nav button{background:none;border:none;border-bottom:3px solid transparent;border-radius:0;padding:12px}
 .nav .selected{border-color:#1462dc;color:#145ed0}
 .stage,.book{display:flex;width:100%;align-items:center;text-align:left;justify-content:space-between;margin:6px 0;gap:5px;overflow-wrap:anywhere}
 .stage{padding:13px}.book{font:13px/1.5 ui-monospace,monospace}.line{padding:12px 0;border-bottom:1px solid #e6edf5;overflow-wrap:anywhere}
 .tag{display:inline-block;color:#096553;background:#dbf6ed;font-size:12px;border-radius:6px;padding:4px 9px;white-space:nowrap}
 .wait{background:#eaf1fb;color:#42658d}.bad{background:#ffeed9;color:#954500}.hint{background:#eaf3ff;color:#245589;padding:12px 15px;border-radius:9px;margin:12px 0}
 pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#102940;color:#d4f2fa;border-radius:10px;padding:18px;line-height:1.65}
 code{overflow-wrap:anywhere}label{display:grid;gap:5px;color:#45617f}summary{cursor:pointer;color:#155dcc}
 @media(max-width:850px){.grid{display:block}.stat{grid-template-columns:1fr 1fr}.stage{width:auto;display:inline-flex}.nav{gap:0}}

 .pipe{display:flex;gap:20px;overflow:auto;padding:4px 1px 12px}
 .step{position:relative;flex:1;min-width:106px;display:grid;justify-items:center;gap:6px;padding:10px 3px;border-radius:12px}
 .step:not(:last-child):after{position:absolute;left:100%;width:21px;top:40%;content:'⟶';color:#5984af}
 .dot{background:#e6eef8;border-radius:50%;width:27px;line-height:27px;color:#37557c}
 .ok{background:#087b69;color:white}.fail{background:#ba510d;color:white}
 .inputs{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(265px,100%),1fr));gap:12px;margin:16px 0}
 .inputs label{display:grid;gap:5px;align-content:start;border:1px solid #dce6f3;padding:13px;border-radius:10px}
 code{color:#1358ad;overflow-wrap:anywhere}.inputs select{width:100%}
 .trail{border-left:2px solid #b8d1ed;padding-left:14px}.trail button{position:relative}
 .trail button:before{content:'';position:absolute;left:-20px;width:8px;height:8px;background:#1265c9;border:2px solid white;border-radius:50%}
 </style>`
 const api=async body=>{
  const r=await fetch('/api/v1/automation',{method:body?'POST':'GET',headers:{...(sso?{}:{Authorization:'Bearer '+key}),'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined,cache:'no-store'})
  if(!r.ok)throw Error(r.status===409?'版本、执行锁或计划已变化，请刷新后重新核对。':'无法完成操作，请核对身份和参数。')
  return r.json()
 }
 const p=model.planning,plans=p.history.filter(x=>x.deployment?.items.length===1&&x.wizard).flatMap(x=>x.deployment.items.map(item=>({plan:x.digest,item,form:x.wizard.clusters[0]})))
 const localLabel=p.wizard.gate.environment?.appliance?'Lite · 隔离 EE':p.wizard.gate.environment?.image?'独立 EE':'固定 probe.yml'
 const pages=['Pipeline','节点参数','state.yml','版本对比','参数表单与调试','运行记录','单集群维护']
 let data,view=tab==='automation'?3:0,stage=0,book=0,choice=0,provider='Local',version='base',fault=false,selected='',snapshot=-1,busy=false,error=''
 const btn=(id,t,cls='',off=false)=>'<button data-au="'+id+'" class="'+cls+'" '+(off?'disabled':'')+'>'+t+'</button>'
 const tag=(t,c='')=>'<span class="tag '+c+'">'+esc(t)+'</span>'
 const select=(id,opts,val)=>'<select aria-label="'+id+'" data-field="'+id+'">'+opts.map(([k,v])=>'<option value="'+esc(k)+'" '+(String(k)===String(val)?'selected':'')+'>'+esc(v)+'</option>').join('')+'</select>'
 const date=t=>new Date(t*1000).toLocaleString('zh-CN',{hour12:false})
 const status={Running:'运行中',Failed:'检查失败',Passed:'检查通过',Interrupted:'中断',Cancelled:'已取消',Succeeded:'模拟通过',Queued:'排队中'}
 const line=(a,b)=>'<div class="bar line"><span>'+a+'</span><b>'+b+'</b></div>'
 const json=x=>'<pre>'+esc(JSON.stringify(x,null,2))+'</pre>'
 const versionLabels={base:'当前锁定',candidate:'候选对比'}
 let edits=null,compare=null,branch=null,maintenanceBook='platform-worker-client',option='inspect',message=''
 const meanings={apsara_from:'专有云起始阶段',apsara_to:'专有云截止阶段',apsara_skip:'跳过的阶段',worker_client_action:'创建或巡检 Worker 身份',regression_mode:'回归检查模式'}
 function draw(){
  if(!host.isConnected)return
  const {versions:v,records,stages}=data
  const batches=p.deployments.flatMap(d=>(data.progress[d.id]||d.targets).map(t=>({id:d.id+'-'+t.name,target:t.name,status:t.state,provider:t.provider,completed:t.completed,workflow:t.workflow,jobs:t.jobs,events:data.executionEvents[t.intent]||[],nodes:data.previews[d.id+':'+t.name],item:d.plan.items.find(x=>x.name===t.name),revision:d.plan.pins.source,batch:d.id})))
  const all=tab==='installState'?[...batches,...records]:[...records,...batches],run=all.find(r=>r.id===selected)||all[0]
  const done=run?.completed??(run?run.snapshots.length-1:0),item=run?.item||plans[choice]?.item
  const target=run?.target||item?.name||'暂无计划',engine=run?.provider||item?.route.executor||'Local'
  const state=run?status[run.status]||run.status:'计划预览'
  const nodes=run?.nodes||(!run&&item&&data.previews[plans[choice].plan+':'+item.name])||item?.stages.flatMap((s,i)=>s.map(x=>({stage:i,playbook:x,variables:{}})))||[]
  const list=nodes.filter(x=>x.stage===stage),node=list[book]
  const params=run?.params||(item?{cluster_name:item.name,region:item.region,installation_method:item.method,openshift_version:item.version,target_arch:item.targetArch,workers:item.workers,vpc:item.vpc,ccm_enabled:item.ccm,csi_disk_enabled:item.driver.spec.disk.enabled,csi_nas_enabled:item.driver.spec.nas.enabled,inventory_ref:item.route.inventory,simulation:true}:{})
  const header='<div class="hero"><div class="bar"><div><small>OPENSHIFT　 /　 '+(run?.batch?'安装批次':'隔离检查')+'　·　无云端写入</small><h2>'+esc(target)+'　'+tag(state,done===6?'':run?.status==='Failed'?'bad':'wait')+'</h2></div>'+(all.length?select('记录',all.map(r=>[r.id,r.target+' · '+r.provider+' · '+(r.batch?r.batch.slice(0,10):date(r.started))]),run.id):'')+'</div><div class="stat">'+[['执行引擎',engine==='AAP'?'AAP · 回环':'Local'],['阶段进度',done+' / 6'],['计划操作',nodes.length+' 项'],['源版本',(run?.revision||v.base).slice(0,10)]].map(([k,x])=>'<div><small>'+k+'</small><b>'+esc(x)+'</b></div>').join('')+'</div></div>'
  let content=''
  const retryAllowed=run?.canResume&&run.fault&&done===1&&!records.some(r=>r.parent===run.id)
  if(view===0){
   const maintenance=engineer&&model.scans&&scanNames.includes(target)?btn('maintain','单集群巡检 →'):''
   const trace=(run?.events||[]).filter(e=>e.stage===stage)
   const events=trace.filter(e=>!e.node)
   const evidence=x=>trace.some(e=>e.node&&e.node===x.identifier)?tag('目录通过'):tag(engine==='AAP'?'阶段映射':'计划项','wait')
   const failed=run?.status==='Failed'&&stage===done
   const stageTag=i=>i<done?tag('已核对'):i===done&&run?.status==='Failed'?tag('失败','bad'):tag(i===done&&run?.status==='Running'?'检查中':'待核对','wait')
   content='<section><div class="bar"><h3>安装 Pipeline</h3>'+maintenance+'<small>选择阶段查看编排顺序与检查证据</small></div><div class="pipe">'+
    stages.map((s,i)=>btn('s'+i,'<span class="dot '+(i<done?'ok':i===done&&run?.status==='Failed'?'fail':'')+'">'+(i<done?'✓':i+1)+'</span>'+esc(s)+'<small>'+nodes.filter(x=>x.stage===i).length+' 项</small>'+stageTag(i),'step '+(stage===i?'selected':''))).join('')+
    '</div></section><div class="grid"><section><h3>'+esc(stages[stage])+' · Playbook</h3><div class="trail">'+
    list.map((x,i)=>btn('b'+i,esc(x.playbook.split('/').pop())+(x.variables?.apsara_from?' '+esc(x.variables.apsara_from)+' → '+esc(x.variables.apsara_to):'')+evidence(x),'book '+(i===book?'selected':''))).join('')+
    '</div></section><section><div class="bar"><h3>'+esc(node?.playbook.split('/').pop()||stages[stage])+'</h3>'+stageTag(stage)+'</div>'+
    Object.entries(node?.variables||{}).map(([k,x])=>line(esc(meanings[k]||k)+' · <code>'+esc(k)+'</code>',esc(JSON.stringify(x)))).join('')+
   '<div class="hint">'+(engine==='AAP'?'模拟工作流 #'+(run?.workflow||'—')+' · 模板 '+(run?.template||item?.route.template||'—')+' · 仅阶段回报':'Local · '+(run?.batch?(run.events.length?'部署检查脚本 · 实际 Task 回报':'批次仅保留阶段检查点'):'固定 Ansible 检查，不执行云端脚本'))+'</div>'+
   (node?'<div class="bar">'+btn('p1','查看参数 →')+'<small>未取得上游脚本执行证据</small></div>':'')+
   (events.some(e=>e.inherited)?'<div class="hint">沿用前次检查点事件</div>':'')+'<h3 style="margin-top:20px">'+(engine==='AAP'?'工作流事件':'离线 Task 事件')+'</h3>'+
   (events.map(e=>line(esc(e.name),tag(e.status,e.status==='failed'?'bad':e.status==='skipped'?'wait':'')+'　'+(e.ms===undefined?'':e.ms+' ms · ')+new Date(e.at*1000).toLocaleTimeString())).join('')||'<small>'+(run?.jobs?.[stage]?'模拟子作业 #'+run.jobs[stage]:'此阶段暂无逐项事件')+'</small>')+
   (failed?'<div class="hint">'+(run.fault&&done===1&&!run.reason?'模拟镜像域不匹配。上一检查点已保留。':'检查未通过，核对环境和计划。'+esc(run.reason||''))+'</div>'+(engineer&&retryAllowed?btn('retry','修正并从检查点续检','primary'):''):'')+'</section></div>'
  }
  const defs=data.schema[run?.domain||item?.route.domain]||[]
  const varNames={cluster_name:'集群标识，锁定为当前目标',openshift_version:'源计划锁定的 OpenShift 版本',target_arch:'目标 CPU 架构',inventory_ref:'执行环境的库存引用',workers:'可用区数与每区副本的乘积',simulation:'仅允许离线模拟',vpc:'对应 vpc_cidr'}
  if(view===1)content='<section><div class="bar"><h3>目标参数 · 白名单投影</h3>'+tag('敏感字段不返回','wait')+'</div>'+Object.entries(params).map(([k,x])=>line('<code>'+esc(k)+'</code>　<small>'+(defs.find(f=>f.name===k)?.help||varNames[k]||(['inventory_ref','simulation'].includes(k)?'编排约束':k==='workers'&&run?.snapshots&&engine==='Local'?'调试副本 · 原值 '+run.baselineWorkers:'安装计划'))+'</small>',esc(x))).join('')+'<h3 style="margin-top:16px">'+esc(node?.playbook||'未选操作')+'</h3>'+(Object.keys(node?.variables||{}).length?json(node.variables):'<small>没有独立覆盖参数或历史未采集</small>')+'<details><summary>查看参数 JSON</summary>'+json(params)+'</details></section>'
  if(view===1&&node)content='<section><h3>'+esc(node.playbook)+'</h3><small>当前节点 · 编排覆盖值由任务顺序生成</small>'+
   (Object.entries(node.variables||{}).map(([k,x])=>line('<code>'+esc(k)+'</code>　'+esc(meanings[k]||k),esc(JSON.stringify(x)))).join('')||'<p>无额外覆盖值</p>')+btn('p0','← 返回 Pipeline')+'</section>'+content
  if(view===2){
   const snaps=run?.snapshots||[],idx=snapshot<0?snaps.length-1:snapshot,s=snaps[idx],base=compare??Math.max(0,idx-1),before=snaps[base]?.data||{}
   content='<section><div class="bar"><h3>state.yml · '+(engine==='AAP'?'阶段回报投影':'隔离检查快照')+'</h3>'+select('快照',snaps.map((_,i)=>[i,i?'R'+i+' · '+stages[i-1]:'R0 · 初始状态']),idx)+'</div>'+(s?'<div class="row">比较基准 '+select('基准',snaps.map((_,i)=>[i,'R'+i]),base)+btn('export','导出脱敏 YAML')+'</div><small>仅含教学字段 · SHA-256（规范化数据） '+esc(s.sha)+'</small><div class="grid"><div><h3 style="margin-top:18px">与 R'+base+' 的差异</h3>'+Object.entries(s.data).filter(([k,x])=>x!==before[k]).map(([k,x])=>line(esc(k),esc(before[k]??'新增')+' → '+esc(x))).join('')+'</div><pre>'+esc(s.text)+'</pre></div>':'历史批次没有状态文件，未补造快照。')+'</section>'
  }
  const snaps=run?.snapshots||[],idx=snapshot<0?snaps.length-1:snapshot,baseSnap=snaps[idx]
  const spec=data.books[maintenanceBook]
  const edit=branch&&branch.source===run?.id&&branch.index===idx?branch:{source:run?.id,index:idx,sha:baseSnap?.sha,replicas:baseSnap?.data.worker_target??params.workers,ccm:baseSnap?.data.ccm??params.ccm_enabled}
  if(view===2||view===6){
   const editable=engineer&&run?.canResume&&baseSnap
   const rows=data.branches.filter(x=>x.source===run?.id)
   if(view===6)content='<section><h3>'+esc(target)+' · 独立维护</h3><p>仅检查教学副本的参数与状态。固定 Local 检查，不执行现场操作。</p>'+
    (baseSnap?'状态来源 '+select('快照',snaps.map((_,i)=>[i,'R'+i]),idx):'请选择已完成的隔离检查记录。')+'</section>'
   if(editable)content+='<section><div class="bar"><h3>state.yml · 新建配置副本</h3>'+tag('原快照保持不变','wait')+'</div><div class="inputs">'+
    '<label>Worker 目标数<code>worker_target</code>'+select('副本数',Array.from({length:9},(_,i)=>[i+1,i+1]),edit.replicas)+'</label>'+
    '<label>云控制器<code>ccm</code>'+select('云控制器',[[true,'启用'],[false,'停用']],edit.ccm)+'</label>'+
    '<label>维护 Playbook'+select('维护脚本',Object.entries(data.books).map(([k,v])=>[k,k+'.yml']),maintenanceBook)+'<small>'+esc(spec.label)+'</small></label>'+
    '<label>'+esc(spec.key||'固定检查')+select('维护取值',Object.entries(spec.choices).map(([k,v])=>[k,k+' · '+v]),option)+'</label></div>'+
    '<div class="hint">R'+idx+' · '+esc(target)+'　Worker '+esc(baseSnap.data.worker_target??'未记录')+' → '+edit.replicas+'　CCM '+esc(baseSnap.data.ccm??'未记录')+' → '+edit.ccm+'</div>'+
    '<div class="row">'+btn('saveCopy','保存独立副本','',busy)+btn('checkCopy','检查维护参数 · 仅演练','primary',busy||idx!==6||run.status!=='Passed')+'<small>维护检查仅使用通过的 R6。禁止修改集群身份、密钥和检查点。</small></div></section>'
   else if(engineer)content+='<section>请从运行记录选择本人发起的隔离检查。安装批次只读。</section>'
   content+='<section><h3>配置副本与检查记录</h3>'+esc(message)+(rows.map((b,i)=>'<details><summary>R'+b.index+' · '+esc(b.book)+' · '+esc(b.id.slice(0,10))+' · '+(b.status==='Checked'?'参数检查通过':'已保存')+'</summary>'+json(b.variables)+'<pre>'+esc(b.text)+'</pre>'+line('SHA-256',esc(b.sha))+(b.editable?btn('load'+i,'载入为新副本'):'')+'</details>').join('')||'<small>暂无副本</small>')+'</section>'
  }
  if(view===3)content='<section><div class="bar"><h3>alibaba-openshift · Git 版本</h3>'+tag('只读比较','wait')+'</div>'+line('当前锁定',v.base)+line('候选版本',v.candidate)+line('Ansible 目录变化',v.automation.length+' 项')+line('公有云 / 专有云模板字段变化',v.fields.public.length+' / '+v.fields.apsara.length)+'<div class="hint">候选仅做目录兼容性检查，不执行候选代码。变更需经过 Git 审查及重新冻结。</div>'+[...v.files,...v.fields.public,...v.fields.apsara].map(x=>line(esc(x),tag('变更','bad'))).join('')+'</section><section><h3>模拟 AAP 映射</h3>'+data.mappings.map(m=>line(esc(m.inventory)+' · 模板 '+m.template,esc(m.instanceGroup))).join('')+'<p class="muted">沿用 Portal 冻结审批。Controller 负责工作流编号和作业状态，不重复创建审批、凭据或计划任务。</p></section>'
  const source=plans[choice],fields=data.schema[source?.item.route.domain]||[]
  const form=edits||source?.form
  if(view===4){
   content='<section><div class="bar"><h3>单集群 · 隔离检查</h3>'+tag('独立副本 · 不改冻结计划')+'</div>'
   if(!engineer||!source)content+=!engineer?'复核员只读，可查看节点参数和运行记录。':'请先复算一个单集群计划。'
   else{
    const inputs=Object.fromEntries(fields.map(f=>[f.key,form[f.key]]))
    const label=(k,x)=>k==='model'?(source.item.route.domain==='apsara'?'ecs.g7x-k25-c1m2.2xlarge':x===1?'ecs.g7.xlarge':'ecs.g7.2xlarge'):k==='net'?'10.'+x+'.0.0/16':k==='verify'?(x?'平台与云盘模拟':'仅平台'):typeof x==='boolean'?(x?'启用 · true':'停用 · false'):x
    const diff=fields.filter(f=>form[f.key]!==source.form[f.key])
    content+='<div class="row">来源集群 '+select('计划',plans.map(({plan,item},i)=>[i,item.name+' · '+plan.slice(0,8)]),choice)+' 执行器 '+select('执行器',[['Local','Local · Ansible'],['AAP','AAP · 回环模拟']],provider)+' 代码 '+select('版本',Object.entries(versionLabels).slice(0,provider==='Local'?2:1),version)+'</div>'+
     '<div class="hint">'+esc(source.item.name)+'　/　'+esc(form.method)+'　·　'+form.zone+' 区 × '+form.rep+' 台 = '+form.zone*form.rep+' 台 Worker　·　'+(form.verify?'加入 13-csi-smoke':'平台检查')+'　·　'+(provider==='AAP'?'模板 '+(source.item.route.domain==='apsara'?42:41):localLabel)+'</div>'+
     '<small>group_vars · 仅开放教学允许值。集群名、版本和架构沿用来源计划。Portal 字段用于编排。</small><div class="inputs">'+
     fields.map(f=>'<label><b>'+esc(f.label)+'</b><code>'+esc(f.name)+'</code>'+select('edit-'+f.key,f.choices.filter(x=>f.key!=='verify'||form.disk||!x).map(x=>[x,label(f.key,x)]),inputs[f.key])+'<small>'+esc(f.help)+'</small></label>').join('')+
     '</div><div class="bar"><b>变更 '+diff.length+' 项</b>'+btn('undo','重置参数')+'</div>'+
     diff.map(f=>line(esc(f.name),esc(label(f.key,source.form[f.key]))+' → '+esc(label(f.key,form[f.key])))).join('')+
     '<p class="muted">仅验证编排和状态流转。资源和费用需在安装向导中重新复算。</p><div class="row">'+(provider==='Local'?select('条件',[[0,'正常'],[1,'模拟镜像域不匹配']],+fault):'')+
     btn('start',busy?'提交中…':'运行隔离检查','primary',busy||records.some(r=>r.status==='Running'))+'</div>'
   }
   content+='</section>'
  }
  if(view===5)content='<section><h3>近期记录 · '+all.length+'</h3>'+all.map((r,i)=>line(esc(r.target)+'　'+tag(r.provider,'wait')+'　'+esc(r.batch||date(r.started))+(r.parent?' · 从 R'+r.resumed+' 续检':''),btn('r'+i,esc(status[r.status]||r.status)+' →'))).join('')+'</section>'
  root.innerHTML=style+(view===4?'<div class="hero"><small>自动化集成　/　离线演练</small><h2>'+esc(engineer&&source?source.item.name+' · '+provider:'隔离调试')+'</h2>独立参数副本 · 无云端写入</div>':header)+'<div class="nav">'+pages.map((t,i)=>btn('p'+i,t,view===i?'selected':'')).join('')+'</div>'+(error?'<div class="hint">'+esc(error)+'</div>':'')+content
  root.onchange=e=>{
   const k=e.target.dataset.field,x=e.target.value
   if(k?.startsWith('edit-')){
    const f=fields.find(f=>'edit-'+f.key===k)
    edits={...form,[f.key]:f.choices.find(v=>String(v)===x)}
    if(!edits.disk)edits.verify=0
   }
   message=''
   if(k==='副本数')branch={...edit,replicas:+x}
   if(k==='云控制器')branch={...edit,ccm:x==='true'}
   if(k==='维护脚本'){maintenanceBook=x;option='inspect'}
   if(k==='维护取值')option=x
   if(['记录','快照'].includes(k)){branch=null;maintenanceBook='platform-worker-client';option='inspect'}
   if(k==='基准')compare=+x
   if(k==='记录'){compare=null;selected=x;stage=book=0;snapshot=-1;compare=null}
   if(k==='快照'){snapshot=+x;compare=null}
   if(k==='计划'){edits=null;choice=+x}
   if(k==='版本')version=x
   if(k==='条件')fault=!!+x
   if(k==='执行器'){provider=x;version='base';fault=false}
   draw()
  }
  root.onclick=async e=>{
   const id=e.target.closest('button')?.dataset.au
   if(!id)return
   e.stopPropagation()
   error=''
   message=''
   if(id.startsWith('load')){
    const b=data.branches.filter(x=>x.source===run.id)[+id.slice(4)]
    snapshot=b.index;branch={source:run.id,index:snapshot,sha:b.parent,replicas:b.data.worker_target,ccm:b.data.ccm}
    maintenanceBook=b.book;option=Object.values(b.variables)[0]||'inspect';draw();return
   }
   if(id==='saveCopy'||id==='checkCopy'){
    if(busy)return
    busy=true;draw()
    try{
     await api({...edit,book:maintenanceBook,option,action:id==='saveCopy'?'save':'check'})
     message=id==='saveCopy'?'独立副本已保存':'离线参数已核对'
     await load()
    }catch(ex){error=ex.message}finally{busy=false;draw()}
    return
   }
   if(id==='maintain'){
    if(!engineer||!model.scans||!scanNames.includes(target))return
    Object.assign(scanUI,{scope:target,name:target,drill:null,section:0})
    tab='scanCenter';render();return
   }
   if(id==='undo'){edits=null;draw();return}
   if(id==='export'){
    const snaps=run.snapshots,idx=snapshot<0?snaps.length-1:snapshot
    const a=document.createElement('a')
    a.href=URL.createObjectURL(new Blob([snaps[idx].text],{type:'text/yaml'}))
    a.download='state-'+run.target+'-R'+idx+'.yml';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);return
   }
   if(id==='start'||id==='retry'){
    if(busy)return
    busy=true;draw()
    const retry=id==='retry',source=plans[choice]
    try{
     const body=retry?{plan:run.plan,target:run.target,provider:run.provider,workers:run.params.workers,version:run.revision===v.base?'base':'candidate',fault:false,retry:run.id,inputs:run.inputs}:{plan:source.plan,target:source.item.name,provider,workers:form.zone*form.rep,inputs:Object.fromEntries(fields.map(f=>[f.key,form[f.key]])),version,fault,retry:''}
     selected=(await api(body)).id
     view=stage=book=0;snapshot=-1;compare=null
     await load()
    }catch(ex){error=ex.message}
    finally{busy=false;draw()}
    return
   }
   if(id[0]==='p')view=+id.slice(1)
   if(id[0]==='s'){stage=+id.slice(1);book=0}
   if(id[0]==='b')book=+id.slice(1)
   if(id[0]==='r'){selected=all[+id.slice(1)].id;view=stage=book=0;snapshot=-1;compare=null}
   draw()
  }
 }
 host.liveRead=signal=>busy||[2,4,6].includes(view)?false:load(signal)
 async function load(signal){
  if(!host.isConnected)return
  try{
   const latest=await api()
   if(!host.isConnected||signal?.aborted||signal&&(busy||[2,4,6].includes(view)))return false
   if(signal&&JSON.stringify(data)===JSON.stringify(latest))return
   data=latest
   const run=data.records.find(r=>r.id===selected)||(!selected&&tab==='automation'&&data.records[0])
   if(run?.status==='Failed'&&view===0&&stage===0&&run.snapshots.length>1)stage=run.snapshots.length-1
   draw()
  }catch(ex){if(signal)throw ex;root.textContent=ex.message}
 }
 await load()
}
