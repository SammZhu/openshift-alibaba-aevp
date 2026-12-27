'use strict'
const scanNames=['public-lab','apsara-lab'], scanRows=['集群版本','核心 Operator','节点 Node','工作负载 Pod','存储 PVC','DNS 解析','只读权限','集群身份']
const scanFaults=[
[2,'Worker 未就绪','worker-01 · Ready=False','检查节点心跳、kubelet 和资源压力。','4 / 5'],
[1,'Operator 降级','ingress · Degraded=True','核对路由器副本、事件和负载均衡状态。','7 / 8'],
[3,'CrashLoopBackOff','checkout · 重启 6 次','查看上一次退出原因、探针和配置。','重启循环'],
[3,'ImagePullBackOff','inventory · 镜像拉取失败','核对镜像标签、仓库连通性和拉取授权。','拉取失败'],
[4,'PVC Pending','orders-data · 等待绑定','检查 StorageClass、供应事件与消费者调度。','等待绑定'],
[5,'DNS 解析异常','集群服务域名查询超时','核对 DNS Pod、服务端点及网络策略。','超时'],
[6,'只读权限不足','读取 Node 返回 403','检查 nodes 的 list 授权，保留最小权限。','403 拒绝'],
[7,'集群身份冲突','kube-system UID 与登记值不符','停止后续采集，核对连接别名和重装记录，禁止自动覆盖。','UID 冲突']]
const scanUI={scope:'all',name:'apsara-lab',row:1,section:0,drill:null,utc:false}
let scanTimer
const scanTargets=()=>scanUI.scope==='all'?scanNames:[scanUI.scope]
const scBtn=(id,text,on=false)=>'<button data-sc="'+id+'" class="'+(on?'primary':'')+'">'+esc(text)+'</button>'
const scTime=t=>t?new Date(t*1000).toLocaleString('zh-CN',{hour12:false,timeZone:scanUI.utc?'UTC':undefined}):'—'
const scLive=j=>['Queued','Running'].includes(j.state)
function scanLineTime(line,date){
 const match=line.match(/^(\d\d:\d\d:\d\d) UTC /)
 if(!match)return ''
 let t=Date.parse(new Date(date).toISOString().slice(0,10)+'T'+match[1]+'Z')
 if(t+1000<Date.parse(date))t+=86400000
 return scTime(t/1000)
}
function scanRefresh(){
 clearTimeout(scanTimer)
 if(!['queue','scanCenter'].includes(tab))return
 const active=model.scans?.jobs.some(scLive)||opsActive(model.queue).length
 if(active||model.scans?.interval)scanTimer=setTimeout(()=>{
   if(!model||!['queue','scanCenter'].includes(tab))return
   if(busy||document.hidden)return scanRefresh()
   request()
 },active?2200:30000)
}
function scJob(n){
 const d=model.scans
 return d.jobs.find(j=>j.batch===scanUI.drill&&j.name===n)||d.baseline[n]
}
function scReport(){
 const d=model.scans
 const doc={format:'AEVP-cluster-scan/v1',tenant:model.account,source:'Ansible · 离线样例 · 现场未实测',generated:new Date().toISOString(),operators:d.operators,
  clusters:scanTargets().map(name=>{
    const j=scJob(name)
    return {name,inspection:j||null,identity:d.identity[name]||null,scenario:j?.fault?scanFaults[j.fault-1][1]:'基线',
      checks:scanRows.map((component,r)=>({component,result:j?.checks?.[r]||'未采集',advice:scanFaults[j?.fault-1]?.[0]===r?scanFaults[j.fault-1][3]:undefined}))}
  })}
 const a=document.createElement('a')
 a.href=URL.createObjectURL(new Blob([JSON.stringify(doc,null,2)],{type:'application/json'}))
 a.download='AEVP-cluster-scan-'+Date.now()+'.json';a.click()
 setTimeout(()=>URL.revokeObjectURL(a.href),2000);notify('已发起巡检报告 JSON 下载')
}
async function scanAction(id){
 if(busy||!model.scans)return
 const u=scanUI,d=model.scans,[k,v,w]=id.split(':')
 let req=null
 if(k==='scope'){u.scope=v;if(v!=='all')u.name=v}
 if(k==='section')u.section=+v
 if(k==='cell'){u.name=v;u.row=+w}
 if(k==='target')u.name=v
 if(k==='clock')u.utc=!u.utc
 if(k==='tasks'){tab='queue';opsFilter=0}
 if(k==='open'){tab='scanCenter';u.section=0;u.drill=v==='base'?null:v;u.name=w;u.scope='all';u.row=scanFaults[d.jobs.find(j=>j.batch===v)?.fault-1]?.[0]??1}
 if(k==='restore'){u.drill=null;u.section=0}
 if(k==='save')return scReport()
 if(k==='plan')req={mode:'plan',interval:+v,targets:scanTargets()}
 if(k==='scan'){req={mode:'scan',targets:scanTargets()};u.drill=null;u.section=0}
 if(k==='identity'){req={mode:'identity',targets:[v]};u.name=v;u.row=7}
 if(k==='fault'){req={mode:'scan',targets:[u.name],fault:+v};u.row=scanFaults[v-1][0];u.section=0}
 if(!req)return render()
 const prev=d.jobs[0]?.batch
 await request('cluster-scan',req)
 if(k==='fault'&&model?.scans){
  const j=model.scans.jobs[0]
  if(j&&j.batch!==prev&&j.fault===+v){u.drill=j.batch;render()}
 }
}
function scanCenter(){
 if(!model.scans)return '<div class="note">仅工程师可执行本地巡检。</div>'
 const d=model.scans,u=scanUI,n=u.name,ns=scanTargets(),jobs=ns.map(scJob),j=scJob(n)
 const drill=d.jobs.find(x=>x.batch===u.drill)
 const checks=jobs.flatMap(x=>x?.checks||Array(8).fill('—'))
 const bad=checks.filter(x=>x.startsWith('!')).length,unknown=checks.filter(x=>x.startsWith('—')).length
 const card=(a,b,c)=>'<div><small>'+a+'</small><strong>'+b+'</strong><small>'+c+'</small></div>'
 const scope=['all',...scanNames].map(x=>scBtn('scope:'+x,x==='all'?'全部集群':x,u.scope===x)).join('')
 const top='<div class="sc"><div class="space"><div class="row">'+scope+'</div><div class="row">'+scBtn('save','导出报告')+scBtn('scan','立即巡检',true)+'</div></div>'+
 '<p>服务端 Ansible · 离线样例，未连接集群　'+badge(d.alive?'调度器在线':'调度器中断',d.alive)+' '+badge('活动 '+d.jobs.filter(scLive).length,!d.jobs.some(scLive))+'</p>'+
 (drill?'<div class="note space">演练 · '+drill.name+' · '+scanFaults[drill.fault-1][1]+'　不覆盖基线'+scBtn('restore','恢复基线')+'</div>':'')+
 '<div class="scStats">'+card('健康集群',jobs.filter(x=>x?.checks&&!x.issue).length+' / '+ns.length,'当前范围')+card('通过检查',(checks.length-bad-unknown)+' / '+checks.length,'组件与身份')+card('异常项',bad,'未评估 '+unknown)+card('自动巡检',d.interval?d.interval+' 分钟':'关闭','租户独立策略')+'</div>'+
 '<div class="row opTabs">'+['健康矩阵','身份与权限','Ansible 巡检','故障演练'].map((s,i)=>scBtn('section:'+i,s,i===u.section)).join('')+'</div>'
 const fault=scanFaults[j?.fault-1],r=u.row
 const info=[ 'ClusterVersion · Available / Progressing / Failing',d.operators.join(' · '),'3 个控制节点和 2 个 Worker，检查 Ready','检查就绪与异常重启','检查 Bound，未验证业务读写','服务名解析样例','组件读取授权样例，未实测 RBAC','登记 UID · '+(j?.uid||'无') ]
 const evidence=fault&&fault[0]===r?fault[2]+'。'+fault[3]:info[r]
 const detail=opsCard('检查详情 · '+esc(n),'<b>'+scanRows[r]+'</b><div class="note">'+esc(j?.checks?.[r]||'尚无结果')+'　'+esc(evidence)+'</div><p>采集时间　'+scTime(j?.end)+'</p><p>批次　'+esc(j?.batch||'—')+'</p>'+scBtn('section:1','复查身份与权限')+scBtn('tasks','查看任务时间线 →'))
 let body=''
 if(!u.section)body=opsCard('OpenShift 组件健康矩阵','<table><thead><tr><th>检查项目</th>'+ns.map(x=>'<th>'+x+'</th>').join('')+'</tr></thead><tbody>'+scanRows.map((s,i)=>'<tr><td>'+s+'</td>'+ns.map(x=>{
  const c=scJob(x)?.checks?.[i]||'— 未采集'
  return '<td><button data-sc="cell:'+x+':'+i+'" class="scCell '+(c.startsWith('!')?'scBad':c.startsWith('—')?'scUnknown':'')+(x===n&&i===r?' scSelected':'')+'">'+esc(/^[!—]/.test(c)?c:'✓ '+c)+'</button></td>'
 }).join('')+'</tr>').join('')+'</tbody></table><small>点击结果查看证据。恢复基线只退出演练视图。</small>')
 if(u.section===1)body=opsCard('只读身份与权限',ns.map(x=>{
  const a=d.identity[x]||d.baseline[x]
  return '<div class="entry"><b>'+x+'</b><p>'+esc(a?.uid||'待复查')+' · '+esc(a?.checks?.slice(6).join(' / ')||'未采集')+'</p><small>'+scTime(a?.end)+'</small>'+scBtn('identity:'+x,'复查 '+x)+'</div>'
 }).join('')+'<p>比对租户登记 UID 与本地 Fixture。真实注册探测限 GET 版本及 kube-system 身份。此处不修改登记记录。</p>')
 if(u.section===2)body=opsCard('定时巡检 · Ansible','<p>已保存范围　'+esc(d.targets.join('、')||'未设置')+'</p><p>下次计划　'+scTime(d.due)+'</p><div class="row">'+[5,15,60,0].map(m=>scBtn('plan:'+m,m?'每 '+m+' 分钟':'关闭自动巡检',d.interval===m)).join('')+'</div><div class="note">点击即按顶部范围保存，启用后立即安排首轮。服务端串行，维护时暂停，关闭浏览器仍执行。保留最近 200 条，列表展示最近 40 条。</div>')
 if(u.section===3)body=opsCard('八种离线故障演练','<div class="row">目标 '+ns.map(x=>scBtn('target:'+x,x,x===n)).join('')+'</div><div class="scTiles">'+scanFaults.map((a,i)=>'<button data-sc="fault:'+(i+1)+'">0'+(i+1)+'　'+a[1]+'<small>'+a[2]+'</small></button>').join('')+'</div>')
 return top+'<div class="scGrid">'+body+detail+'</div>'+scanHistory(true)+'</div>'
}
function scanHistory(short=false){
 if(!model.scans)return ''
 const jobs=model.scans.jobs.filter(j=>short?scanTargets().includes(j.name):!opsFilter||(opsFilter===1?scLive(j):j.issue)).slice(0,short?4:40)
 return '<section class="panel sc"><div class="space"><h2>集群巡检 · Ansible</h2>'+scBtn('clock',scanUI.utc?'切换本地时间':'切换 UTC')+'</div>'+jobs.map((j,i)=>{
  const f=scanFaults[j.fault-1],label=j.state==='Succeeded'?'执行完成':({Queued:'排队中',Running:'执行中',Interrupted:'重启中断',Failed:'执行失败'})[j.state]
  const step=(t,s)=>t?'<div class="opStep"><small>'+scTime(t)+'</small>'+esc(s)+'</div>':''
  const secs=(a,b)=>a&&b?(b-a).toFixed(1)+' s':'—'
  return '<div class="entry"><div class="space"><b>'+esc(j.name)+' · '+(f?'演练 / '+f[1]:j.mode==='identity'?'身份复查':j.scheduled?'自动巡检':'手动巡检')+'</b><div>'+badge(label,j.state==='Succeeded')+' '+(j.checks?badge(j.issue?'需检查':'检查通过',!j.issue):'')+'</div></div><small>'+j.batch+' · 排队 '+secs(j.start,j.claim)+' · 执行 '+secs(j.claim,j.end)+'</small><details '+(!i?'open':'')+'><summary>中文时间线 · '+(scanUI.utc?'UTC':'本地时间')+'</summary>'+step(j.start,'任务入队')+step(j.claim,'执行器领取 · 启动本地 Ansible 只读检查')+step(j.end,label+' · '+(j.error||j.checks?.join(' / ')||'请重试'))+(f?'<p>'+f[3]+'</p>'+scBtn('open:'+j.batch+':'+j.name,'查看演练矩阵'):'')+'</details></div>'
 }).join('')+(jobs.length?'':'<p>当前筛选无巡检记录</p>')+'</section>'
}
