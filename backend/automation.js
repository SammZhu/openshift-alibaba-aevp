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
 </style>`
 const api=async body=>{
  const r=await fetch('/api/v1/automation',{method:body?'POST':'GET',headers:{...(sso?{}:{Authorization:'Bearer '+key}),'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined,cache:'no-store'})
  if(!r.ok)throw Error(r.status===409?'版本、执行锁或计划已变化，请刷新后重新核对。':'无法完成操作，请核对身份和参数。')
  return r.json()
 }
 const p=model.planning,plans=p.history.filter(x=>x.deployment).flatMap(x=>x.deployment.items.map(item=>({plan:x.digest,item})))
 const localEnabled=!p.wizard.gate.environment?.appliance&&!p.wizard.gate.environment?.image
 const pages=['执行树','参数来源','state.yml','版本对比','隔离调试','运行记录']
 let data,view=tab==='automation'?3:0,stage=0,book=0,choice=0,provider='Local',version='base',fault=false,workers=plans[0]?.item.workers||2,selected='',snapshot=-1,busy=false,error='',timer
 const btn=(id,t,cls='',off=false)=>'<button data-au="'+id+'" class="'+cls+'" '+(off?'disabled':'')+'>'+t+'</button>'
 const tag=(t,c='')=>'<span class="tag '+c+'">'+esc(t)+'</span>'
 const select=(id,opts,val)=>'<select aria-label="'+id+'" data-field="'+id+'">'+opts.map(([k,v])=>'<option value="'+esc(k)+'" '+(String(k)===String(val)?'selected':'')+'>'+esc(v)+'</option>').join('')+'</select>'
 const date=t=>new Date(t*1000).toLocaleString('zh-CN',{hour12:false})
 const status={Running:'运行中',Failed:'检查失败',Passed:'检查通过',Interrupted:'中断',Cancelled:'已取消',Succeeded:'模拟通过',Queued:'排队中'}
 const line=(a,b)=>'<div class="bar line"><span>'+a+'</span><b>'+b+'</b></div>'
 const json=x=>'<pre>'+esc(JSON.stringify(x,null,2))+'</pre>'
 const versionLabels={base:'当前锁定',candidate:'候选对比'}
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
   const trace=(run?.events||[]).filter(e=>e.stage===stage)
   const events=trace.filter(e=>!e.node)
   const evidence=x=>trace.some(e=>e.node&&e.node===x.identifier)?tag('目录通过'):tag(engine==='AAP'?'阶段映射':'计划项','wait')
   const failed=run?.status==='Failed'&&stage===done
   const stageTag=i=>i<done?tag('已核对'):i===done&&run?.status==='Failed'?tag('失败','bad'):tag(i===done&&run?.status==='Running'?'检查中':'待核对','wait')
   content='<div class="grid"><section><h3>安装阶段</h3>'+stages.map((s,i)=>btn('s'+i,'<span>0'+(i+1)+'　'+s+'</span>'+stageTag(i),'stage '+(stage===i?'selected':''))).join('')+'<small>按阶段查看执行依据</small></section><section><div class="bar"><h3>'+stages[stage]+'</h3>'+stageTag(stage)+'</div>'+
   '<div class="hint">'+(engine==='AAP'?'模拟工作流 #'+(run?.workflow||'—')+' · 模板 '+(run?.template||item?.route.template||'—')+' · 仅阶段回报':'Local · '+(run?.batch?(run.events.length?'部署检查脚本 · 实际 Task 回报':'批次仅保留阶段检查点'):'固定 Ansible 检查，不执行云端脚本'))+'</div>'+
   list.map((x,i)=>btn('b'+i,esc(x.playbook.split('/playbooks/').pop())+evidence(x),'book '+(i===book?'selected':''))).join('')+
   (node?'<div class="bar">'+btn('p1','查看参数 →')+'<small>未取得上游脚本执行证据</small></div>':'')+
   (events.some(e=>e.inherited)?'<div class="hint">沿用前次检查点事件</div>':'')+'<h3 style="margin-top:20px">'+(engine==='AAP'?'工作流事件':'离线 Task 事件')+'</h3>'+
   (events.map(e=>line(esc(e.name),tag(e.status,e.status==='failed'?'bad':e.status==='skipped'?'wait':'')+'　'+(e.ms===undefined?'':e.ms+' ms · ')+new Date(e.at*1000).toLocaleTimeString())).join('')||'<small>'+(run?.jobs?.[stage]?'模拟子作业 #'+run.jobs[stage]:'此阶段暂无逐项事件')+'</small>')+
   (failed?'<div class="hint">'+(run.fault?'模拟镜像域不匹配。上一检查点已保留。':'检查未通过，核对环境和计划。'+esc(run.reason||''))+'</div>'+(engineer&&retryAllowed?btn('retry','修正并从检查点续检','primary'):''):'')+'</section></div>'
  }
  if(view===1)content='<section><div class="bar"><h3>目标参数 · 白名单投影</h3>'+tag('敏感字段不返回','wait')+'</div>'+Object.entries(params).map(([k,x])=>line('<code>'+esc(k)+'</code>　<small>'+(['inventory_ref','simulation'].includes(k)?'编排约束':k==='workers'&&run?.snapshots&&engine==='Local'?'调试副本 · 原值 '+run.baselineWorkers:'安装计划')+'</small>',esc(x))).join('')+'<h3 style="margin-top:16px">'+esc(node?.playbook||'未选操作')+'</h3>'+(Object.keys(node?.variables||{}).length?json(node.variables):'<small>没有独立覆盖参数或历史未采集</small>')+'<details><summary>查看参数 JSON</summary>'+json(params)+'</details></section>'
  if(view===2){
   const snaps=run?.snapshots||[],idx=snapshot<0?snaps.length-1:snapshot,s=snaps[idx],before=snaps[idx-1]?.data||{}
   content='<section><div class="bar"><h3>state.yml · '+(engine==='AAP'?'阶段回报投影':'隔离检查快照')+'</h3>'+select('快照',snaps.map((_,i)=>[i,i?'R'+i+' · '+stages[i-1]:'R0 · 初始状态']),idx)+'</div>'+(s?'<small>仅含教学字段 · SHA-256（规范化数据） '+esc(s.sha)+'</small><div class="grid"><div><h3 style="margin-top:18px">与上版差异</h3>'+Object.entries(s.data).filter(([k,x])=>x!==before[k]).map(([k,x])=>line(esc(k),esc(before[k]??'新增')+' → '+esc(x))).join('')+'</div><pre>'+esc(s.text)+'</pre></div>':'历史批次没有状态文件，未补造快照。')+'</section>'
  }
  if(view===3)content='<section><div class="bar"><h3>alibaba-openshift · Git 版本</h3>'+tag('只读比较','wait')+'</div>'+line('当前锁定',v.base)+line('候选版本',v.candidate)+line('Ansible 目录变化',v.automation.length+' 项')+line('公有云 / 专有云模板字段变化',v.fields.public.length+' / '+v.fields.apsara.length)+'<div class="hint">候选仅做目录兼容性检查，不执行候选代码。变更需经过 Git 审查及重新冻结。</div>'+[...v.files,...v.fields.public,...v.fields.apsara].map(x=>line(esc(x),tag('变更','bad'))).join('')+'</section><section><h3>模拟 AAP 映射</h3>'+data.mappings.map(m=>line(esc(m.inventory)+' · 模板 '+m.template,esc(m.instanceGroup))).join('')+'<p class="muted">沿用 Portal 冻结审批。Controller 负责工作流编号和作业状态，不重复创建审批、凭据或计划任务。</p></section>'
  if(view===4)content='<section><div class="bar"><h3>新建隔离检查</h3>'+tag('独立副本 · 无需云凭据')+'</div>'+(!engineer?'复核员只读，可查看运行记录。':!plans.length?'请先在安装向导中复算目标。':'<div class="row"><label>来源计划'+select('计划',plans.map(({plan,item},i)=>[i,item.name+' · '+plan.slice(0,8)]),choice)+'</label><label>执行器'+select('执行器',[['Local','Local · Ansible'],['AAP','AAP · 回环模拟']],provider)+'</label><label>版本'+select('版本',Object.entries(versionLabels).slice(0,provider==='Local'?2:1),version)+'</label>'+(provider==='Local'?'<label>Worker 目标'+select('Worker',[1,2,3,4].map(x=>[x,x+' 台']),workers)+'</label><label>检查条件'+select('条件',[[0,'正常'],[1,'模拟镜像域不匹配']],+fault)+'</label>':'')+'</div><div class="hint">'+(provider==='Local'?(localEnabled?'临时目录运行固定 probe.yml，逐阶段保存脱敏 state.yml。仅修改副本，不改变安装计划。':'当前 EE 未提供隔离检查入口，禁止回退至宿主机。'):'通过已有 Controller 模拟器提交 6 个阶段，核对模板、参数和作业编号。不会联系外部 AAP。')+'</div>'+btn('start',busy?'提交中…':'运行隔离检查','primary',busy||(!localEnabled&&provider==='Local')||records.some(r=>r.status==='Running')))+'</section>'
  if(view===5)content='<section><h3>近期记录 · '+all.length+'</h3>'+all.map((r,i)=>line(esc(r.target)+'　'+tag(r.provider,'wait')+'　'+esc(r.batch||date(r.started))+(r.parent?' · 从 R'+r.resumed+' 续检':''),btn('r'+i,esc(status[r.status]||r.status)+' →'))).join('')+'</section>'
  root.innerHTML=style+header+'<div class="nav">'+pages.map((t,i)=>btn('p'+i,t,view===i?'selected':'')).join('')+'</div>'+(error?'<div class="hint">'+esc(error)+'</div>':'')+content
  root.onchange=e=>{
   const k=e.target.dataset.field,x=e.target.value
   if(k==='记录'){selected=x;stage=book=0;snapshot=-1}
   if(k==='快照')snapshot=+x
   if(k==='计划'){choice=+x;workers=plans[choice].item.workers}
   if(k==='版本')version=x
   if(k==='条件')fault=!!+x
   if(k==='Worker')workers=+x
   if(k==='执行器'){provider=x;version='base';fault=false;workers=plans[choice].item.workers}
   draw()
  }
  root.onclick=async e=>{
   const id=e.target.closest('button')?.dataset.au
   if(!id)return
   e.stopPropagation()
   error=''
   if(id==='start'||id==='retry'){
    if(busy)return
    busy=true;draw()
    const retry=id==='retry',source=plans[choice]
    try{
     const body=retry?{plan:run.plan,target:run.target,provider:run.provider,workers:run.params.workers,version:run.revision===v.base?'base':'candidate',fault:false,retry:run.id}:{plan:source.plan,target:source.item.name,provider,workers,version,fault,retry:''}
     selected=(await api(body)).id
     view=stage=book=0;snapshot=-1
     await load()
    }catch(ex){error=ex.message}
    finally{busy=false;draw()}
    return
   }
   if(id[0]==='p')view=+id.slice(1)
   if(id[0]==='s'){stage=+id.slice(1);book=0}
   if(id[0]==='b')book=+id.slice(1)
   if(id[0]==='r'){selected=all[+id.slice(1)].id;view=stage=book=0;snapshot=-1}
   draw()
  }
 }
 async function load(){
  clearTimeout(timer)
  if(!host.isConnected)return
  try{
   data=await api()
   if(!host.isConnected)return
   const run=data.records.find(r=>r.id===selected)||(!selected&&tab==='automation'&&data.records[0])
   if(run?.status==='Failed'&&view===0&&stage===0&&run.snapshots.length>1)stage=run.snapshots.length-1
   draw()
   if(data.records.some(r=>r.status==='Running')||Object.values(data.progress).flat().some(t=>['Running','Queued','Reconciling'].includes(t.state)))timer=setTimeout(load,1500)
  }catch(ex){root.textContent=ex.message}
 }
 await load()
}
