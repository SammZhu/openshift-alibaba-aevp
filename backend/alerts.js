'use strict'
let monitorScope='live',monitorPage=0,monitorFilter=0,monitorIndex=0,monitorEpoch=0
function monitorReset(){
 monitorEpoch++
 monitorPage=monitorFilter=monitorIndex=0
 monitorScope='live'
}
function monitorOpen(scope='live',id=0,actionable=false){
 monitorScope=scope;monitorPage=actionable?1:id?4:0;monitorFilter=id
 tab='alertCenter';render()
}
function alertCenter(){return '<div id="dgAlert"></div><div id="monitorRoot"></div>'}
function openCapacity(){
 tab='performanceCenter';render()
 const target=document.getElementById('perfRoot')
 let tries=0
 const timer=setInterval(()=>{
  const b=target?.shadowRoot?.querySelectorAll('#tabs button')[6]
  if(b||++tries>50||!target?.isConnected){clearInterval(timer);if(target?.isConnected)b?.click()}
 },150)
}
function monitorMount(){
 const epoch=++monitorEpoch
 if(model.monitorEnabled===false||model.account!=='north'||model.role!=='engineer')return
 const bell=document.createElement('button'),dialog=document.createElement('dialog')
 bell.id='alertsBell';bell.textContent='🔔 通知'
 $('logout').before(bell)
 dialog.style='width:480px;max-width:94%;border:1px solid #cedbea;border-radius:12px;color:#143351'
 $('console').append(dialog)
 const el=$('monitorRoot'),root=el?.attachShadow({mode:'open'})
 let db,pending=false,redraw,historyAt=0
 async function api(path,payload){
  try{return await fetchData(path,payload)}
  catch(e){
   if(payload||epoch!==monitorEpoch||!(e instanceof TypeError||e.name==='TimeoutError'))throw e
   return fetchData(path)
  }
 }
 async function fetchData(path,payload,retried=false){
  const response=await fetch('/api/v1/'+path,{signal:AbortSignal.timeout(30000),cache:'no-store',method:payload?'POST':'GET',headers:{...(path==='performance/3600'?{'X-Portal-Chart':'alerts'}:{}),...(sso?{}:{Authorization:'Bearer '+windowKey()}),'Content-Type':'application/json'},body:payload?JSON.stringify(payload):undefined})
  if(response.status===401&&epoch===monitorEpoch&&typeof sessionEnd!=='undefined'&&sessionEnd){
   const valid=await contactSession('status')
   if(epoch!==monitorEpoch)throw Error('请重新登录')
   if(valid&&!payload&&!retried)return fetchData(path,null,true)
   throw Error('认证请求未确认，请刷新核对演练记录。')
  }
  if(!response.ok)throw Error(response.status===401?'会话已过期':'请核对策略、当前状态和操作顺序，或刷新后重试')
  return response.json()
 }
 const tasks=scope=>Object.values(db[scope].active).filter(a=>a.fired&&!a.ack)
 let jump=monitorPage===1&&monitorFilter
 function show(){
  dialog.innerHTML='<div class="space"><b>全局通知 · north</b><button id="closeAlerts">关闭</button></div>'
  dialog.querySelector('button').onclick=()=>dialog.close()
  if(!root)dialog.append(noticeBar)
  for(const scope of ['live','drill']){
   const section=document.createElement('section'),list=db[scope].notices
   section.innerHTML='<h3>'+(scope==='live'?'实时告警':'离线演练')+' · '+list.filter(n=>!n.read).length+' 未读</h3><button>标记已读</button>'
   section.querySelector('button').onclick=()=>update({op:'read'},scope)
   if(!list.length)section.append(' 暂无通知')
   for(const n of list){
    const row=document.createElement('div'),b=document.createElement('button'),remove=document.createElement('button')
    const todo=tasks(scope).some(a=>a.id===n.id),ref={id:n.id,t:n.t}
    row.style='display:flex;align-items:center;gap:10px;padding:10px 0;border-bottom:1px solid #e1eaf4'
    b.style='flex:1;text-align:left;white-space:normal;line-height:1.7;'+(todo?'background:#fff4de;color:#843d00;border-color:#f4c479':'')
    b.textContent=(n.read?'':'● ')+new Date(n.t*1000).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'})+' '+n.msg+(todo?' · 去确认 →':' · 追溯 →')
    b.onclick=async()=>{
     if(!n.read)await update({op:'read-one',...ref},scope)
     if(epoch!==monitorEpoch||!dialog.open||db[scope].notices.some(x=>x.id===n.id&&x.t===n.t&&!x.read))return
     dialog.close();monitorOpen(scope,n.id,tasks(scope).some(a=>a.id===n.id))
    }
    remove.textContent=n.read?'删除':'标为已读'
    remove.onclick=()=>update({op:n.read?'dismiss':'read-one',...ref},scope)
    row.append(b,remove);section.append(row)
   }
   dialog.append(section)
  }
  if(!dialog.open)dialog.showModal()
 }
 // Notification controls must never fall through to workspace actions.
 dialog.addEventListener('click',e=>e.stopPropagation())
 bell.onclick=e=>{e.stopPropagation();if(db)show()}
 async function update(payload,scope=monitorScope,signal){
  if(pending&&!payload)return false
  const token=++historyAt
  pending=true
  try{
   const body=payload?{scope,revision:db[scope].revision,...payload}:null
   let data
   try{
    data=await api('monitor-alerts',body)
   }catch(error){
    if(!payload||!(error instanceof TypeError||error.name==='TimeoutError'))throw error
    if(epoch!==monitorEpoch)return
    stepError='连接中断，正在核对服务端记录…'
    redraw?.()
    data=await api('monitor-alerts')
    if(epoch!==monitorEpoch)return
    // The server checks revision under a lock. Never replay against a newer revision.
    if(data[scope].revision===body.revision){
     try{data=await api('monitor-alerts',body)}
     catch{data=await api('monitor-alerts')}
    }
    stepError=data[scope].revision===body.revision?'未查到变更，请核对后重试。':'已重新同步，请按当前状态继续。'
   }
   if(signal?.aborted||epoch!==monitorEpoch||token!==historyAt)return
   db=data
   bell.textContent='🔔 实时 '+db.live.notices.filter(x=>!x.read).length+' · 演练 '+db.drill.notices.filter(x=>!x.read).length
   const menu=document.querySelector('nav [data-tab=alertCenter]')
   if(menu){
    menu.querySelector('.alertCount')?.remove()
    const count=tasks('live').length
    menu.onclick=count?event=>{
     event.stopPropagation()
     monitorOpen('live',tasks('live')[0].id,true)
    }:null
    if(count)menu.insertAdjacentHTML('beforeend','<b class="alertCount" style="background:#ffda94;color:#713400;border-radius:12px;padding:1px 6px;margin-left:4px">待办 '+count+'</b>')
   }
   if(dialog.open){const y=dialog.scrollTop;show();dialog.scrollTop=y}
   if(!root||(!payload&&redraw&&([2,3].includes(monitorPage)||root.activeElement?.matches('input,select'))))return
   if(redraw&&(payload||monitorPage!==0)){redraw();return}
   const perf=await api('performance/3600')
   if(signal?.aborted||epoch!==monitorEpoch||token!==historyAt)return
   const last=perf.samples.at(-1)
   const o=db.live.ops
   const D={samples:perf.samples.map(r=>[r.t,r.cpu,r.mem,r.disk,r.db[1],r.wait,r.free]),events:perf.events.map(e=>e[0]).filter(t=>t<=last.t),at:o?.at,cpu:o?.cpu,disk:o?.disk,nodes:o?.nodes||[],tmp:last.tmp,ram:last.memAvailable,rows:last.rows}
   if(!redraw||monitorPage===0)mount(D);else redraw()
  }catch(e){
   if(signal)throw e
   if(epoch!==monitorEpoch)return
   if(payload?.op==='step'){stepError=e instanceof TypeError||e.name==='TimeoutError'?'连接仍不稳定，操作结果待核实。请先查看活动告警。':e.message}
   else if(payload)notify(e instanceof TypeError||e.name==='TimeoutError'?'连接中断，请刷新核对操作记录。':e.message)
   else {bell.textContent='通知暂不可用';if(root&&!redraw)root.textContent=e instanceof TypeError||e.name==='TimeoutError'?'连接暂时中断，正在自动重试。':e.message}
  }finally{if(token===historyAt)pending=false}
 }
 const noticeBar=root?null:liveBar('notifications','通知',15,signal=>update(null,monitorScope,signal))
 if(el)el.liveRead=signal=>update(null,monitorScope,signal)
 update()
 let sendingStep=false,stepError=""
 function mount(D){
 root.innerHTML=`<style>*{box-sizing:border-box}:host{display:block;margin:0;background:#f3f6fa;color:#172f4b;font:14px/1.6 system-ui,"PingFang SC"}aside{background:#10253d;color:#bed0e4;width:200px;position:fixed;inset:0 auto 0 0;padding:25px 15px}aside strong{display:block;font-size:22px;color:white;padding:0 12px 38px;letter-spacing:2px}aside span{display:block;margin:10px 12px;color:#8faac8;font-size:12px}aside button{width:100%;text-align:left;background:transparent;border:0;color:inherit;padding:13px}aside footer{position:absolute;bottom:25px;left:25px}main{margin:0}header,.row,nav,.line{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}header{background:white;border-bottom:1px solid #dee6f2;padding:14px 3%}article{max-width:1450px;margin:auto;padding:24px 3%}h1,h2,h3,p{margin:0}h1{font-size:27px}h2{font-size:17px;margin-bottom:14px}small,summary{color:#617894;font-size:13px}button,input,select{font:600 14px system-ui;padding:9px 13px;border-radius:8px;border:1px solid #ccd9eb;background:white;color:#183751;max-width:100%}button{cursor:pointer}button:hover{border-color:#185cd6;color:#165bce}button.on{background:#155bd8;color:white;border-color:#155bd8}nav{justify-content:flex-start;margin:17px 0;border-bottom:1px solid #d5e0ef}nav button{border:0;background:none;padding:12px 5px;margin-right:10px;border-radius:0}nav button.on{background:none;color:#145bd7;border:0;border-bottom:3px solid}section,.card{background:white;border:1px solid #dce5f1;border-radius:15px;padding:20px;min-width:0}section{margin-bottom:16px}.cards,.grid,.form{display:grid;gap:15px;grid-template-columns:repeat(4,minmax(0,1fr));margin-top:16px}.grid{grid-template-columns:minmax(0,1.85fr) minmax(300px,1fr)}.card strong{display:block;font-size:29px;margin:4px 0}.card:first-child{background:linear-gradient(120deg,#102e54,#086575);color:white}.card:first-child small{color:#d6f6ff}.line{padding:13px 0;border-bottom:1px solid #e7edf5}.line:last-child{border:0}i{display:inline-block;font:600 12px system-ui;font-style:normal;padding:5px 9px;border-radius:6px;background:#e0f6ef;color:#007460}.amber{background:#fff2dd;color:#995500}.red{background:#ffebe8;color:#b63232}.blue{background:#e8f1ff;color:#1655b8}.note{padding:12px 15px;border-radius:9px;margin:13px 0;font-size:13px}.scroll{overflow:auto}table{width:100%;border-collapse:collapse;text-align:left;white-space:nowrap}th,td{padding:12px 10px;border-bottom:1px solid #e6edf6}th{background:#f5f8fc;color:#526985}label{display:grid;gap:6px;font-size:13px;color:#526984}.form{margin-bottom:16px}svg{display:block;width:100%;margin:14px 0}svg text{font:12px system-ui;fill:#607897}.track{background:#ebf0f8;height:7px;border-radius:4px;overflow:hidden;margin:6px 0 13px}.track div{height:100%;background:#168b8b}dialog{width:500px;max-width:96%;border:1px solid #d5e2f2;border-radius:15px;color:inherit;padding:22px}dialog::backdrop{background:#10253d55}.tag{border-left:3px solid #2468db;padding-left:12px;margin:17px 0}summary{cursor:pointer}button:disabled{opacity:.48;cursor:default}
@media(max-width:1050px){aside{display:none}main{margin:0}}@media(max-width:820px){.grid{display:block}.cards,.form{grid-template-columns:1fr 1fr}.card,section{padding:13px}.cards{gap:8px}nav{gap:3px}nav button{margin:0}h1{font-size:23px}}
</style><div id="app"></div>`
const H=D.samples,X=H.at(-1),$=id=>root.getElementById(id),tm=t=>new Date(t*1000).toLocaleTimeString('zh-CN',{hour12:false,timeZone:'Asia/Shanghai'}),f=x=>+x.toFixed(2),gb=x=>x/2**30,
btn=(t,c,a=false)=>'<button class="'+(a?'on':'')+'" data-cmd="'+c+'">'+t+'</button>',pill=(x,c='')=>'<i class="'+c+'">'+x+'</i>',line=(a,b)=>'<div class=line><span>'+a+'</span><b>'+b+'</b></div>',note=(t,c='blue')=>'<div class="note '+c+'">'+t+'</div>',panel=(t,x)=>'<section><h2>'+t+'</h2>'+x+'</section>',row=x=>'<div class=row>'+x+'</div>',grid=(a,b)=>'<div class=grid>'+a+b+'</div>',table=(a,b)=>'<div class=scroll><table><tr>'+a.map(x=>'<th>'+x+'</th>').join('')+'</tr>'+b.map(v=>'<tr>'+v.map(x=>'<td>'+x+'</td>').join('')+'</tr>').join('')+'</table></div>',input=(id,t,v,min=0,max=100,step=1)=>'<label>'+t+'<input type=number required id='+id+' min='+min+' max='+max+' step='+step+' value='+v+'></label>',pick=(id,items,i,action='')=>'<select id='+id+' data-change="'+action+'">'+items.map((t,k)=>'<option value='+k+(i==k?' selected':'')+'>'+t+'</option>').join('')+'</select>'
const tabs=['告警总览','活动告警','阈值策略','静默与维护','历史追溯','离线演练'],levels=['信息','警告','严重','紧急'],badge=i=>pill(levels[i],['blue','amber','red','red'][i])

let rules,tab,k,clock,logs,active,notices,quiet,windows,filter,vals
let metric=0,point=H.reduce((p,x,i)=>x[1]>H[p][1]?i:p,0)
function downloadLog(){
 const a=document.createElement('a')
 a.href=URL.createObjectURL(new Blob([JSON.stringify({scope:monitorScope,...db[monitorScope]},null,2)],{type:'application/json'}))
 a.download='north-'+monitorScope+'-alerts.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000)
}
function graph(j){
 let hi=Math.max(rules[j][2]*1.1,1,...H.map(x=>x[j+1]*1.15)),x=i=>46+i*616/(H.length-1),y=v=>212-v*188/hi
 return '<svg viewBox="0 0 685 245">'+[0,1,2,3,4].map(i=>'<path stroke="#dbe5f3" d="M46 '+y(hi*i/4)+'H662"/><text x="2" y="'+(y(hi*i/4)+4)+'">'+f(hi*i/4)+'</text><text text-anchor="middle" x="'+x(i*60)+'" y="235">'+tm(H[Math.round(i*(H.length-1)/4)][0])+'</text>').join('')+D.events.map(t=>'<path stroke="#eab467" stroke-dasharray="3 4" d="M'+x(H.findIndex(h=>h[0]>=t))+' 25V212"/>').join('')+'<path stroke="#e26d54" stroke-dasharray="6 5" d="M46 '+y(rules[j][2])+'H662"/><path fill="#1561df12" d="M46 212 '+H.map((v,i)=>'L'+x(i)+' '+y(v[j+1])).join(' ')+' L662 212Z"/><polyline fill="none" stroke="#1664db" stroke-width="2.4" points="'+H.map((v,i)=>x(i)+','+y(v[j+1])).join(' ')+'"/><circle cx="'+x(point)+'" cy="'+y(H[point][j+1])+'" r="5" fill="#0c9185"/>'+H.map((v,i)=>'<rect x="'+(x(i)-1.3)+'" width="2.7" height="220" fill="transparent" cursor="pointer" data-cmd="point='+i+';draw()"><title>'+tm(v[0])+' · '+v[j+1]+'</title></rect>').join('')+'</svg>'
}
function trend(){let q=rules[metric],s=H[point],hi=Math.max(...H.map(x=>x[metric+1]))
return panel(row('性能趋势 · 近 1 小时'+pick('metric',rules.slice(0,5).map(x=>x[0]),metric,'metric=+this.value;draw()')),row(pill('实测 '+X[metric+1]+q[1],'blue')+pill('峰值 '+hi+q[1],'blue')+pill('当前策略 ≥ '+q[2]+q[1],'amber'))+graph(metric)+row('<small>橙线为巡检入队 · 点击曲线查看同期指标</small>'+btn('查看规则','selectRule(metric,2)'))+note(tm(s[0])+'　CPU '+s[1]+'%　内存 '+s[2]+'%　I/O 等待 '+s[5]+'%　阻塞 '+s[4]+' 个'))}
function historyView(){
 return panel(row((monitorScope==='live'?'实时':'演练')+'时间线'+btn('全部事件','trace(0)')+btn('导出 JSON','downloadLog()')),logs.filter(x=>!filter||x.id===filter).map(x=>'<div class=tag><small>'+new Date(x.t*1000).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'})+'　'+(x.id?'#'+x.id:'策略')+'</small>　<b>'+(rules[x.i]?.[0]||'全部')+' · '+x.type+'</b>　'+x.desc+'</div>').join('')||note('尚未产生演练记录。'))}
function muted(i){return quiet[i]>clock||windows.some(w=>(w.i===i||w.i===-1)&&clock>=w.a&&clock<w.b)}
function draw(){

 const drill=monitorScope==='drill',state=db[monitorScope]
 ;({rules,clock,logs,active,notices,quiet,windows}=state)
 tab=monitorPage;k=monitorIndex;filter=monitorFilter;vals=db.live.values
 const q=rules[k],live=Object.values(active),a=active[k],names=rules.map(x=>x[0]),unread=notices.filter(n=>!n.read).length

 let top=row('<b>北京时间 · '+new Date(clock*1000).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'})+'</b>'+row(btn('实时监控','live',!drill)+btn('演练记录','drill',drill)))
 const stalled=!db.live.heartbeat||db.live.clock-db.live.heartbeat>45
 if(stalled)top+=note('告警评估心跳过期 · 当前告警状态待核实','red')
 // The drill keeps its chart snapshot while live monitor data continues to advance.
 const latestSample=Math.max(X[0],db.live.last?.[0]||0)
 if(db.live.clock-latestSample>60)top+=note('性能采样过期 · 最近样本 '+tm(latestSample),'red')
 else if(tab===0&&db.live.clock-X[0]>60)top+=note('服务端采样正常，趋势图等待刷新','amber')
 const stale=stalled||!D.at||db.live.opsStale
 if(!D.at||db.live.opsStale)top+=note('巡检快照过期或缺失','amber')
 top+='<nav>'+tabs.map((x,i)=>btn(i===1&&tasks(monitorScope).length?x+' · 待确认 '+tasks(monitorScope).length:x,'go('+i+')',tab===i)).join('')+'</nav>'
 const rt=!drill&&db.live.runtime
 let cards='<div class=cards>'+[['平台实例',stale?'待核实':D.nodes.filter(n=>n[0]===200).length+' / 3','巡检 '+(D.at?tm(D.at):'—')],['容器运行',rt?(stalled||rt.stale?'待核实':rt.ready+' / '+rt.total):stale?'待核实':(vals[7]==null?'—':12-vals[7])+' / 12','主实例与隔离副本'],['性能样本',H.length+' 点','截至 '+tm(X[0])],[drill?'活动演练':'活动告警',live.length+' 条','已恢复 '+logs.filter(e=>e.type==='已恢复').length+' · 未读 '+unread]].map(r=>'<div class=card>'+r[0]+'<strong>'+r[1]+'</strong><small>'+r[2]+'</small></div>').join('')+'</div>'

 let sim=drill?note('离线演练 · 独立虚拟时钟与策略，不改变实时判定。','amber'):note('服务端持续判定 · 静默与维护仅抑制站内通知。接口按巡检周期取样。')
 let body=''
 if(tab===0)body=sim+cards+(rt?runtimePanel(stalled?{stale:true}:rt):'')+(live.length?note('活动 · '+live.map(e=>names[e.i]+' '+e.phase).join(' / ')+'　'+btn('查看活动告警','go(1)'),'amber'):'')+grid(trend(),panel(stale?'Ansible 巡检 · 历史快照':'Ansible 巡检 · 实测',D.nodes.map((n,i)=>line(['主实例','隔离副本 A','隔离副本 B'][i],pill(n[0]==null?'未响应':'HTTP '+n[0])+'　'+n[1]+' 容器')).join('')+line('Git 检查',D.nodes.reduce((s,n)=>s+n[2],0)+' / 12')+line('巡检 CPU / 磁盘',D.cpu+'% / '+D.disk+'%')+note('5 批流式试算 · 日增 1 GiB，预留 15 GiB，第 7 天余量 '+f(X[6]-20.55-7-15)+' GiB，未计入活动告警。','amber')+'<button data-perf>查看容量风险 ↗</button>'))+panel('监控指标 · 快照对照',table(['指标','实测','当前策略','级别','本点判断','操作'],rules.map((r,i)=>[r[0],vals[i]==null?'—':vals[i]+r[1],'≥ '+r[2]+r[1],badge(r[6]),vals[i]==null?'未评估':vals[i]>=r[2]?pill('越限','red'):pill('未越限'),btn('策略','selectRule('+i+',2)')+' '+btn('演练','selectRule('+i+',5)')])))
 if(tab===1)body=sim+panel('活动告警',live.map(e=>line('#'+e.id+'　'+names[e.i]+' '+badge(e.l)+' '+e.phase+' · 合并 '+e.hits+' 次',row((!e.fired?'':e.ack?pill('已确认'):btn('确认','ack('+e.i+')'))+(muted(e.i)?pill('通知抑制','amber'):btn('静默 30 分钟','silence('+e.i+')'))+btn('追溯','trace('+e.id+')')+(drill?btn('演练控制','selectRule('+e.i+',5)'):'')))).join('')||note('当前没有活动记录。')+btn('模拟 PG 阻塞','selectRule(3,5)'))
 if(tab===2)body=sim+panel(row('阈值策略 '+pick('rule',names,k,'selectRule(+this.value,2)')),'<form data-submit="saveRule(event)"><div class=form>'+input('r2','触发 ≥ '+q[1],q[2],1,[100,100,100,100,100,3600,3,12][k])+input('r3','持续秒数',q[3],15,3600,15)+input('r4','恢复 ≤ '+q[1],q[4],0,[100,100,100,100,100,3600,3,12][k])+input('r5','恢复秒数',q[5],15,3600,15)+'</div>'+row(pick('r6',levels,q[6])+'<button class=on>保存当前范围策略</button>')+'</form>'+note('同一项目、对象与规则共用一条活动记录。持续时间按事件时间计算。已触发后，进入两个阈值之间仍保留告警。')+btn('进入独立演练','go(5)'))+historyView()
 if(tab===3)body=sim+panel('通知静默',rules.map((r,i)=>line(r[0],quiet[i]>clock?btn('解除静默 · '+tm(quiet[i]),'quiet['+i+']=0;log('+i+',“解除静默”,“手动”);draw()'.replaceAll('“',"'").replaceAll('”',"'")):btn('静默 30 分钟','silence('+i+')'))).join(''))+panel('维护窗口 · 只抑制通知','<form data-submit="maintain(event)">'+row(pick('scope',['全范围',...names],0)+input('delay','延后分钟',0,0,720)+input('duration','维护分钟',30,1,720)+'<button class=on>安排维护</button>')+'</form>'+windows.map((w,i)=>line((names[w.i]||'全范围')+' '+tm(w.a)+' – '+tm(w.b)+' '+(clock<w.a?'待开始':clock<w.b?'维护中':'已结束'),btn('取消窗口','cancelWindow('+i+')'))).join('')+note('按当前范围时钟计时。维护期间照常记录越限和恢复，不补发历史通知。'))
 if(tab===4)body=sim+(filter?note('仅显示事件 #'+filter+' · 点击全部事件取消筛选'):'')+historyView()
 if(tab===5){
 const ready=[!a,!!a&&!a.fired,!!a?.fired,!!a?.fired,!!a?.fired&&!a.rec]
 const stepButton=(x,i)=>'<button data-cmd="step('+i+')" '+(sendingStep||!ready[i]?'disabled':'')+' class="'+(i===(!a?0:!a.fired?1:!a.hits?2:3)?'on':'')+'">'+x+'</button>'
 const hint=!a?'请先点击「① 注入越限」，等右侧显示「待确认」。':!a.fired?'已越限。点击「② 持续至触发」推进 '+q[3]+' 秒虚拟时间，无需等待。':a.rec?'恢复观察中，点击「④ 恢复并观察」完成恢复。':'已触发。点击「③ 重复上报」验证合并，或点击「④ 恢复并观察」。'
 body=sim+grid(panel('选择故障 · 仅注入模拟值','<div class=row>'+names.map((n,i)=>btn(n,'selectRule('+i+',5)',i===k)).join('')+'</div><br>'+row('<h2>'+q[0]+'</h2>'+badge(q[6]))+line('触发','≥ '+q[2]+q[1]+' · '+q[3]+' 秒')+line('恢复','≤ '+q[4]+q[1]+' · '+q[5]+' 秒')+note(stepError||(sendingStep?'正在提交演练，请等待服务端确认…':hint),stepError?'red':'blue')+row(['① 注入越限','② 持续至触发','③ 重复上报','④ 恢复并观察'].map(stepButton).join(''))),panel('告警状态 · '+tm(clock),line('当前',pill(a?.phase||'正常',a?'red':''))+line('模拟值',a?a.v+q[1]:'—')+line('合并次数',a?.hits||0)+line('通知策略',muted(k)?'抑制中':'站内通知')+stepButton('开始恢复观察',4)+' '+btn('查看活动告警','go(1)')+' '+btn('静默与维护','go(3)')))+historyView()
 }
 $('app').innerHTML=top+body
 for(const item of tasks(monitorScope)){
  const action=root.querySelector('[data-cmd="ack('+item.i+')"]')
  if(!action)continue
  action.style='color:white;background:#a44500;border-color:#a44500;font-weight:bold'
  const target=action.closest('.line')
  target.style='background:#fff6e6;padding:12px;border-left:4px solid #ed901d'
  if(jump===item.id){
   jump=0
   requestAnimationFrame(()=>{action.focus({preventScroll:true});target.scrollIntoView({block:'center'})})
  }
 }
}
function go(i){if(i===5)monitorScope='drill';monitorPage=i;monitorFilter=0;draw()}
function selectRule(i,t){monitorIndex=i;go(t)}
function send(op,i=monitorIndex,extra={}){return update({op,i,...extra})}
root.getElementById('app').onclick=e=>{
 if(e.target.hasAttribute('data-perf')){openCapacity();return}
 const cmd=e.target.closest('[data-cmd]')?.dataset.cmd
 if(!cmd)return
 if(cmd==='live'||cmd==='drill'){monitorScope=cmd;go(0);return}
 if(cmd==='downloadLog()')return downloadLog()
 if(cmd==='recoverStart()')return send('step',k,{mode:4})
 if(cmd==='trace(0)'){monitorFilter=0;draw();return}
 if(cmd==='go(5)'&&monitorScope==='live')return go(5)
 if(cmd.startsWith('point=')){point=+cmd.split(';')[0].split('=')[1];draw();return}
 if(cmd.startsWith('quiet['))return send('quiet',+cmd.split(']')[0].slice(6),{enable:false})
 if(cmd.startsWith('selectRule(metric'))return selectRule(metric,2)
 const nums=cmd.match(/\d+/g)?.map(Number)||[],i=nums[0]
 switch(cmd.split('(')[0]){
 case 'go':return go(i)
 case 'selectRule':return selectRule(i,nums[1])
 case 'step':
  if(sendingStep)return
  sendingStep=true;stepError='';draw()
  return send('step',k,{mode:i}).finally(()=>{sendingStep=false;redraw()})
 case 'trace':monitorFilter=i;monitorPage=4;return draw()
 case 'ack':return send('ack',i,{id:active[i].id})
 case 'silence':return send('quiet',i,{enable:true})
 case 'cancelWindow':return send('cancel',k,{index:i})
 }
}
root.getElementById('app').onchange=e=>{
 if(e.target.id==='metric'){metric=+e.target.value;draw()}
 if(e.target.id==='rule')selectRule(+e.target.value,2)
}
root.getElementById('app').onsubmit=e=>{
 e.preventDefault()
 if($('r2'))return send('rule',k,{params:[2,3,4,5,6].map(i=>+$('r'+i).value)})
 if($('scope'))return send('window',k,{params:[+$('scope').value-1,+$('delay').value,+$('duration').value]})
}
redraw=draw
draw()
 }
}
