'use strict'
function performanceCenter(){
 return model.account==='north'&&model.role==='engineer'?'<div id="perfRoot"></div>':'<div class="note">教学节点指标仅限 north 工程师查看。</div>'
}
let perfDispose,perfState={}
function classicMount(){
 perfDispose?.()
 const el=document.getElementById('perfRoot')
 if(!el)return
 const root=el.attachShadow({mode:'open'})
 root.innerHTML=`<style>
*{box-sizing:border-box}body{margin:0;background:#f3f6fb;color:#142c47;font:14px/1.6 system-ui,"PingFang SC",sans-serif}aside{position:fixed;width:202px;height:100vh;padding:24px 15px;background:#10263c;color:#c3d4e6}aside strong{display:block;color:white;font-size:23px;letter-spacing:2px;padding:0 12px 26px}aside p{padding:6px 12px;font-size:12px;color:#8aa7c3}aside div{padding:12px 14px;border-radius:8px;margin-bottom:3px}aside .active{color:white;background:#225486}aside footer{position:absolute;bottom:22px;left:26px;color:#94b3ce}main{margin-left:202px}header,.row,.spread,nav{display:flex;align-items:center;gap:9px;flex-wrap:wrap}.spread,header{justify-content:space-between}header{padding:14px 3%;background:white;border-bottom:1px solid #dce6f2}section{margin:22px 3%}h1,h2,h3,p{margin:0}h1{font-size:28px}h2{font-size:17px}small,.muted{font-size:12px;color:#59728d}button,select{background:white;border:1px solid #cddaea;color:#254465;border-radius:7px;font:600 13px system-ui;padding:9px 13px;cursor:pointer}button:hover{border-color:#1365d9;color:#1757c5}button.on{background:#125ad6;color:white;border-color:#125ad6}.pill{padding:4px 9px;border-radius:6px;background:#e0f6ee;color:#057861;font-size:12px}.amber{background:#fff1d9;color:#905405}.cards,.grid{display:grid;grid-template-columns:repeat(5,1fr);gap:13px;margin:17px 0}.cards button,article{border:1px solid #dae4f0;border-radius:13px;background:white;padding:18px;min-width:0;text-align:left}.cards button{position:relative;font-weight:500}.cards b{font-size:25px;display:block;margin:7px 0;color:#102b4b}.cards button.sel{background:linear-gradient(112deg,#12365c,#086477);border-color:transparent;color:white}.sel b,.sel small{color:white}.cards svg{position:absolute;right:12px;top:15px;width:32%;height:24px}.grid{grid-template-columns:minmax(0,2.15fr) minmax(290px,1fr)}nav{border-bottom:1px solid #d4e0ef;gap:18px}nav button{background:transparent;border:none;padding:12px 4px;border-radius:0;font-size:14px}nav .nav{color:#125ad6;border-bottom:3px solid #125ad6}.hint{padding:12px;background:#edf5ff;color:#28588e;border-radius:9px;margin:12px 0;font-size:13px}.chart{width:100%;display:block;min-height:180px}table{border-collapse:collapse;width:100%;text-align:left;margin:10px 0}td,th{padding:9px 8px;border-bottom:1px solid #e6edf5}th{background:#f5f8fc;font-size:12px;color:#58718a}.scroll{overflow:auto}article .spread{margin-bottom:10px}.event{display:block;text-align:left;border:none;border-left:3px solid #b5ccef;border-radius:0;width:100%;margin-top:8px;font-weight:500;padding:7px 11px}.event b{float:right}.event.sel{border-color:#1761dd;background:#edf5ff}.track{background:#e6edf5;border-radius:8px;height:8px;overflow:hidden;margin:12px 0}.track i{display:block;height:100%;background:#0b9485}.big{font-size:30px;font-weight:700}.sep{border-top:1px solid #e3ebf6;margin:15px 0}input{accent-color:#1363db;width:100%}.dot{color:#0c998e}.line{padding:9px 0;border-bottom:1px solid #e9eff5}svg text{font:12px system-ui;fill:#637d96}#tip{min-height:26px;color:#155ac1}#toast{position:fixed;bottom:18px;right:22px;background:#132b44;color:white;padding:10px;border-radius:8px}#toast:empty{display:none}
@media(max-width:1120px){aside{display:none}main{margin:0}.cards{grid-template-columns:repeat(3,1fr)}}@media(max-width:800px){.grid{grid-template-columns:1fr}.cards{grid-template-columns:1fr 1fr}.cards button,article{padding:12px}nav{gap:6px}.cards b{font-size:20px}}
:host{display:block;color:#173452; font:14px/1.6 system-ui} .cards{grid-template-columns:repeat(auto-fit,minmax(155px,1fr))} .grid{grid-template-columns:minmax(0,2fr) minmax(270px,1fr)}@media(max-width:980px){.grid{grid-template-columns:1fr}}</style><div id="app">正在读取服务端历史…</div><div id="toast"></div>`
 const app=root.getElementById('app'),toast=root.getElementById('toast')
 const windows={900:'15 分钟',3600:'1 小时',21600:'6 小时',86400:'24 小时',604800:'7 天',2592000:'30 天',15552000:'180 天'}
 let payload,samples=[],paused=false,epoch=0
 const old=[{t:1798132949,cpu:10.1,mem:9.6,free:44.15,disk:35.8,load:.62},{t:1798133869,cpu:.9,mem:24.4,free:44.08,disk:35.9,load:.47}]
const titles=['性能总览','主机资源','Podman','PostgreSQL','Ansible','历史传输','性能对比','容量预测']
const fields={cpu:['CPU 使用率','%'],mem:['内存使用率','%'],load:['1 分钟负载',''],free:['磁盘可用',' GiB'],disk:['磁盘使用率','%'],wait:['I/O 等待','%'],mac:['批次 B',' MiB'],db0:['客户端连接',''],db1:['阻塞连接',''],db3:['事务速率',' 次/s'],cc:['容器 CPU','%'],cm:['容器内存',' MB'],run:['执行耗时',' s'],queue:['排队耗时',' s']}
const faults=['手动检查','Worker 未就绪','Operator 降级','重启循环','镜像拉取失败','PVC 等待绑定','DNS 异常','读取权限不足','身份冲突']
let tab=0,key='cpu',end=samples.length,playing=false,timer,container='主实例 / portal',range=900,selected=-1,growth=1,reserve=15,left=0,right=1
const clock=t=>new Date(t*1000).toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false,timeZone:'Asia/Shanghai'}),round=x=>+x.toFixed(2),btn=(s,a,on=false)=>'<button data-action="'+a+'" class="'+(on?'on':'')+'">'+s+'</button>',row=(a,b)=>'<div class="spread line"><span>'+a+'</span><b>'+b+'</b></div>',note=s=>'<div class="hint">'+s+'</div>',table=(head,body)=>'<div class="scroll"><table><tr>'+head.map(x=>'<th>'+x+'</th>').join('')+'</tr>'+body.map(r=>'<tr>'+r.map(x=>'<td>'+x+'</td>').join('')+'</tr>').join('')+'</table></div>'
const mb=s=>round(parseFloat(s)*(s.includes('GB')?1000:s.includes('kB')?.001:1))
function val(s,k){if(k==='cm'||k==='cc'){let c=s.containers.find(x=>x[0]===container);return c?k==='cm'?mb(c[2]):+c[1]:null}return s[k]}
function prepare(){samples.forEach((s,i)=>{s.db0=s.db[0];s.db1=s.db[1];let a=samples[i-1];s.db3=i&&s.db[3]!=null&&a.db[3]!=null&&s.db[3]>=a.db[3]?round((s.db[3]-a.db[3])/(s.t-a.t)):null})
}
function go(i,k){tab=i;key=k||['cpu','cpu','cm','db3','run','mac','cpu','free'][i];selected=-1;render()}
function play(){clearInterval(timer);playing=!playing;paused=!playing;if(playing){if(end===samples.length)end=Math.min(2,samples.length);timer=setInterval(()=>{if(end>=samples.length){playing=false;paused=false;clearInterval(timer)}else end++;render()},1200)}render()}
function spark(a,k){let v=a.map(x=>val(x,k)).filter(Number.isFinite),lo=Math.min(...v),hi=Math.max(...v);return '<svg viewBox="0 0 80 26"><polyline fill="none" stroke="#20b6ad" stroke-width="2.5" points="'+v.map((x,i)=>[2+76*i/Math.max(1,v.length-1),22-17*(x-lo)/(hi-lo||2)].join(',')).join(' ')+'"/></svg>'}
let points=[]
function hover(i){
 let [t,v]=points[i],s=samples.find(a=>a.t===t||a.mt===t)
 root.getElementById('tip').textContent=clock(t)+'　'+fields[key][0]+'　'+round(v)+fields[key][1]+(s?'　 /　批次 B '+(s.mac??'—')+' MiB　 /　I/O 等待 '+s.wait+'%':'')
}
function chart(a,keys,title){
 let [label,unit]=fields[key]
 points=a.map(s=>[key==='mac'?s.mt:s.t,val(s,key)]).filter(x=>Number.isFinite(x[1]))
 if(!points.length)return note('本窗口暂无可用样本')
 let v=points.map(x=>x[1]),lo=Math.min(...v),hi=Math.max(...v),min=Math.max(0,lo-(hi-lo||1)*.22),max=hi+(hi-lo||1)*.22
 let x=t=>62+620*(t-points[0][0])/(points.at(-1)[0]-points[0][0]||1),y=n=>213-181*(n-min)/(max-min)

 let grid='',marks=''
 for(let i=0;i<5;i++){let n=min+(max-min)*i/4;grid+='<path d="M62 '+y(n)+'H682" stroke="#deebf6"/><text x="53" y="'+(y(n)+4)+'" text-anchor="end">'+round(n)+'</text>';let t=points[0][0]+(points.at(-1)[0]-points[0][0])*i/4;grid+='<text x="'+x(t)+'" y="239" text-anchor="middle">'+clock(t).slice(range>86400?0:6,range>86400?5:undefined)+'</text>'}
 if(tab<2){
   for(let [t] of payload.events){
     if(t<points[0][0]||t>points.at(-1)[0])continue
     marks+='<path d="M'+x(t)+' 20V213" stroke="#d18a20" stroke-dasharray="3 5"/>'
   }
 }
 if(tab<2||tab===5){
  a.forEach((s,i)=>{
   if(!i||s.mac==null||a[i-1].mac==null||s.mac<=a[i-1].mac)return
   let pos=x(key==='mac'?s.mt:s.t)
   marks+='<g><title>'+clock(s.mt)+'　批次 B 增加 '+(s.mac-a[i-1].mac)+' MiB</title><path stroke="#079885" stroke-dasharray="4 4" opacity=".65" d="M'+pos+' 26V213"/><path fill="#079885" d="M'+pos+' 25l-5 -8h10Z"/></g>'
  })
 }
 if(tab===4&&a[selected])marks='<path d="M'+x(a[selected].t)+' 20V214" stroke="#e88b28" stroke-dasharray="5 4"/>'
 let dots=points.map(([t,n],i)=>'<circle cx="'+x(t)+'" cy="'+y(n)+'" r="4" fill="#1261dc" stroke="white"/><circle cx="'+x(t)+'" cy="'+y(n)+'" r="11" fill="transparent" data-over="hover('+i+')" data-action="hover('+i+')"/>').join('')
 let segments=[[]]
 points.forEach(([t,n],i)=>{
   if(tab!==4&&i&&t-points[i-1][0]>payload.step*1.8)segments.push([])
   segments.at(-1).push([x(t),y(n)])
 })
 const paths=segments.map(part=>'<polygon fill="url(#fill)" points="'+part[0][0]+',213 '+part.map(p=>p.join(',')).join(' ')+' '+part.at(-1)[0]+',213"/><polyline fill="none" stroke="#1765dc" stroke-width="2.8" points="'+part.map(p=>p.join(',')).join(' ')+'"/>').join('')
 return '<div class="spread"><h2>'+title+'</h2><div class="row">'+keys.map(k=>btn(fields[k][0],"go("+tab+",'"+k+"')",key===k)).join('')+'</div></div><small>'+label+unit+'　·　'+v.length+' 个实测点　　最小 '+round(lo)+'　平均 '+round(v.reduce((a,b)=>a+b,0)/v.length)+'　最大 '+round(hi)+'</small>'+(tab<2||tab===5?'<div class="dot"><small style="color:inherit">▼ 绿线为批次 B 进度更新 · 橙线为集群任务入队</small></div>':'')+'<svg class="chart" viewBox="0 0 726 250"><defs><linearGradient id="fill" x2="0" y2="1"><stop stop-color="#4086fb" stop-opacity=".28"/><stop offset="1" stop-color="#4086fb" stop-opacity=".02"/></linearGradient></defs>'+grid+paths+marks+dots+'</svg><div id="tip">'+clock(points.at(-1)[0])+'　'+label+'　'+round(v.at(-1))+unit+'　 ·　移动到采样点查看数值</div>'
}
function spread(a,b){return '<div class="spread"><h2>'+a+'</h2>'+b+'</div>'}
function pair(a,b){return '<div class="grid"><article>'+a+'</article><article>'+b+'</article></div>'}
function meter(p){return '<div class="track"><i style="width:'+Math.max(0,Math.min(p,100))+'%"></i></div>'}
function events(jobs){
 return spread('关联事件','<small>按时间倒序</small>')+jobs.slice(-5).reverse().map((j,i)=>'<button class="event '+(selected===jobs.length-1-i?'sel':'')+'" data-action="go(4);selected='+(jobs.length-1-i)+';render()"><b>'+j.run+' s</b>'+clock(j.t)+'　'+j.type+'<br><small>'+j.name+' · '+(j.fault?'演练':'巡检')+'</small></button>').join('')+note('点击事件查看排队与执行耗时。早于主机采样的事件没有同期资源数据。')
}
function mac(a){
 if(a.at(-1).mac==null)return note('暂无 Mac 回报')
 let s=a.at(-1),dt=s.mt-a[0].mt,delta=s.mac-(a[0].mac??s.mac),p=round(s.mac/1085.301236*100)
 return spread('批次 B · 历史 Mac 回报','<span class="pill">'+(s.phase==='verified'?(s.cached?'上次已验签':'已验签'):s.phase==='pull'?'传输中':'检查回报')+'</span>')+'<div class="big">'+p+'%</div>'+meter(p)+row('已落盘',s.mac+' / 1085.3 MiB')+row('窗口增量',delta+' MiB')+row('平均推进速度',dt?round(delta*1024/dt)+' KiB/s':'—')+row('按窗口速度估算剩余',s.phase==='verified'?'已完成':dt&&delta>0?'约 '+Math.ceil((1085.3-s.mac)*dt/delta/60)+' 分钟':'样本不足')+note('最近回报 '+(s.reported?clock(s.reported):'未知')+'。速度按服务器收到的进度变化估算。')
}
function compare(s){
 const a=old.concat(samples.slice(0,end)),option=i=>a.map((v,n)=>'<option value="'+n+'" '+(i===n?'selected':'')+'>'+clock(v.t)+(n<2?' · 平台巡检':' · 短时采集')+'</option>').join('')
 left=Math.min(left,a.length-1);right=Math.min(right,a.length-1)
 const l=a[left],r=a[right]
 return '<article>'+spread('两点性能对比','<div class="row"><select aria-label="基准时间" data-change="left=+this.value;render()">'+option(left)+'</select> → <select aria-label="对照时间" data-change="right=+this.value;render()">'+option(right)+'</select>'+btn('对比最新','right='+(a.length-1)+';render()')+'</div>')+table(['指标',clock(l.t),clock(r.t),'变化量'],['cpu','mem','disk','free','load','wait','mac','db0','db1','db3'].map(k=>{
 let u=fields[k][1],v=round(r[k]-l[k]),valid=Number.isFinite(l[k])&&Number.isFinite(r[k])
 return [fields[k][0],Number.isFinite(l[k])?l[k]+u:'—',Number.isFinite(r[k])?r[k]+u:'—',valid?(v>0?'+':'')+v+(u==='%'?' 个百分点':u):'缺少同期样本']}))+note('早期巡检仅保留两次主机观测。CPU 取单秒值，不能据此推断整个时段的均值。')+'</article>'
}
function capacity(s){
 let days=Math.max(0,(s.free-reserve)/growth)
 return pair(spread('/home · 容量情景试算','<span class="pill amber">假设场景</span>')+'<div class="big">'+s.free+' GiB 可用</div>'+meter(s.disk)+row('每日净增长（假设）',growth+' GiB')+'<input aria-label="每日净增长" type="range" min=".1" max="5" step=".1" value="'+growth+'" data-change="growth=+this.value;render()">'+row('预留空间',reserve+' GiB')+'<input aria-label="预留空间" type="range" min="5" max="35" value="'+reserve+'" data-change="reserve=+this.value;render()">'+table(['未来','预计可用','预留状态'],[7,14,30].map(n=>[n+' 天',Math.max(0,round(s.free-n*growth))+' GiB',s.free-n*growth>reserve?'充足':'触及预留'])), '<h2>预计触及预留线</h2><div class="big">约 '+round(days)+' 天</div>'+note('可用空间来自真实采样。增长率和预留线均可调整。下方为独立的历史评估。')+'<p>以当前可用空间减去预留量，再除以假设的日净增长。此处不会修改保留策略或删除备份。</p>')
}
function render(){
 if(!end)return
 const s=samples[end-1],a=samples.slice(0,end)
 const jobs=payload.events.map(([t,name,fault,run,queue,auto,status])=>({t,name,fault,run,queue,status,type:auto?'自动巡检':faults[fault]})).sort((x,y)=>x.t-y.t)
 const ranking=s.containers.slice().sort((x,y)=>mb(y[2])-mb(x[2]))
 const card=(i,k,t,v,sub)=>'<button class="'+(tab===i&&key===k?'sel':'')+'" data-action="go('+i+',\''+k+'\')">'+t+spark(a,k)+'<b>'+v+'</b><small>'+sub+'</small></button>'
 let top='<div class="spread"><div><span class="muted">RHEL 9.7　·　8 vCPU　 /　 '+clock(s.t)+' 北京时间　 /　 '+end+' 个采样点</span></div><div class="row"><select aria-label="观察窗口" data-change="range=+this.value;render()">'+Object.entries(windows).map(([v,label])=>'<option value="'+v+'" '+(+v===range?'selected':'')+'>'+label+'</option>').join('')+'</select>'+btn(playing?'暂停回放':'回放采样','play()',true)+btn('导出数据','save()')+'</div></div>'+
 '<div class="cards">'+card(0,'cpu','主机 CPU',s.cpu+'%','负载 '+s.load+' · 单秒采样')+card(1,'mem','内存使用率',s.mem+'%','总量 14.28 GiB')+card(7,'free','磁盘可用',s.free+' GiB','/home 已使用 '+s.disk+'%')+card(3,'db0','PostgreSQL',(s.db0??'—')+' / '+(s.db[2]??'—'),s.db1+' 个阻塞连接')+card(5,'mac','Mac · 批次 B',(s.mac??'—')+' MiB',s.mac==null?'暂无回报':s.cached?'上次已验签':round(s.mac/1085.301236*100)+'% · 文件进度')+'</div>'+
 '<nav>'+titles.map((t,i)=>'<button class="'+(tab===i?'nav':'')+'" data-action="go('+i+')">'+t+'</button>').join('')+'</nav>'
 let body=''
 if(tab<2)body=pair(chart(a,tab?['cpu','mem','load','wait','disk']:['cpu','mem','wait'],'主机趋势')+row('同窗批次 B 增量',s.mac==null||a[0].mac==null?'—':round(s.mac-a[0].mac)+' MiB')+row('同期集群任务',jobs.filter(j=>j.t>=a[0].t&&j.t<=s.t).length+' 条'),events(jobs))+pair(spread('容器内存排行 · 前四',btn('查看全部 '+ranking.length+' 个','go(2)'))+table(['实例 / 组件','Podman CPU','内存'],ranking.slice(0,4).map(c=>[c[0],round(+c[1])+'%',c[2]])),mac(a))
 if(tab===2)body=pair(spread('容器监控','<select aria-label="容器" data-change="container=this.value;render()">'+ranking.map(c=>'<option '+(c[0]===container?'selected':'')+'>'+c[0]+'</option>').join('')+'</select>')+chart(a,['cm','cc'],container),'<h2>内存排行</h2>'+table(['组件','内存'],ranking.map(c=>[c[0],c[2]])))+note('Podman stats 单次返回的容器 CPU 口径与主机单秒采样不同。容器内存包含缓存，不能直接推断泄漏。')
 if(tab===3)body=pair(chart(a,['db3','db0','db1'],'主库 PostgreSQL'),'<h2>主实例 · PG16</h2>'+row('客户端连接',s.db0)+row('配置连接上限',s.db[2])+row('阻塞连接',s.db1)+row('累计提交与回滚',s.db[3])+note('连接数排除本次查询。事务速率采用整个主实例计数差，包含监控查询。'))
 if(tab===4&&!jobs.length)body=note('暂无巡检事件');else if(tab===4){
 let j=jobs[selected]||jobs.at(-1)
 body=pair(chart(jobs,['run','queue'],'近期 Ansible 任务')+note('独立事件窗口 · '+jobs.length+' 条集群任务。橙色线标记选中事件，耗时相同或时间重合时可查下表。'),events(jobs))+
 '<article>'+spread(j.type+' · '+j.name,'<span class="pill">'+clock(j.t)+'</span>')+row('排队 / 执行',j.queue+' s / '+j.run+' s')+linkEvent(j,a)+table(['时间','集群','类型','排队','执行','结论'],jobs.map((x,i)=>[btn(clock(x.t),'selected='+i+';render()',selected===i),x.name,x.type,x.queue+' s',x.run+' s',x.status!=='Succeeded'?'执行异常':x.fault?'演练发现异常':'执行完成']).reverse())+'</article>'
 }
 if(tab===5)body=pair(chart(a,['mac'],'文件进度 · MiB')+table(['服务端采样','推进量','同轮 CPU','I/O 等待'],a.slice(1).map((x,i)=>[clock(x.mt),x.mac==null||a[i].mac==null?'—':round(x.mac-a[i].mac)+' MiB',x.cpu+'%',x.wait+'%']).reverse()),mac(a))
 if(tab===5)body+= '<article>'+spread('推进与资源对照','<small>分组仅表示此轮是否观察到新断点</small>')+table(['观察组','样本数','平均 CPU','平均 I/O 等待'],[true,false].map(m=>{
 const group=a.slice(1).filter((x,i)=>x.mac!=null&&a[i].mac!=null&&(x.mac>a[i].mac)===m)
 const avg=k=>group.length?round(group.reduce((sum,x)=>sum+x[k],0)/group.length)+'%':'—'
 return [m?'断点推进':'断点未变化',group.length,avg('cpu'),avg('wait')]
 }))+note('文件分块提交与网络传输并不同步。断点未变化期间仍可能正在接收数据。')+'</article>'
 if(tab===6)body='<br>'+compare(s)
 if(tab===7)body=capacity(s)+'<article>'+spread('历史容量与自动预测','<span class="pill amber">'+(payload.forecast.rate==null?'历史积累中':'自动评估')+'</span>')+
 table(['采集时间','可用空间','使用率','数据来源'],old.concat([s]).map((x,i)=>[clock(x.t),x.free+' GiB',x.disk+'%',i===2?'持续采集':'历史巡检']))+
 prediction(s)+'</article>'
 if(tab===0||tab===1)body+= '<br><article>'+spread('同轮采样明细','<small>最近 5 次 · 北京时间</small>')+table(['主机采样','CPU','可用内存（约）','I/O 等待','Mac 断点','Mac 回报时间'],a.slice(-5).reverse().map(x=>[clock(x.t),x.cpu+'%',round((1-x.mem/100)*14620/1024)+' GiB',x.wait+'%',(x.mac??'—')+' MiB',x.reported?clock(x.reported):"—"]))+'</article>'
 app.innerHTML=top+note((playing?'历史回放':paused?'回放暂停':payload.now-s.t>Math.max(65,payload.step+320*(payload.step>15))?'数据过期':'持续采集')+' · 粒度 '+payload.step+' 秒 · '+(payload.step===15?'原始样本':'分桶统计')+' · 当前窗口 '+end+' 点 · 采样缺口 '+a.filter((v,i)=>i&&v.t-a[i-1].t>payload.step*1.8).length+' 处')+body+'<p class="muted">原始 15 秒保留 1 天 · 分钟 7 天 · 5 分钟 30 天 · 小时 180 天 · 长窗口展示聚合均值、最新计数和 Mac 断点</p>'
}
function prediction(s){
 const {days,rate}=payload.forecast
 const desc=rate==null?'数据不足，暂不预测':rate<=0?'未观察到持续净增长':('日净增长中位数 '+rate+' GiB，预计 '+Math.ceil(Math.max(0,s.free-reserve)/rate)+' 天触及预留线')
 return note('有效日 '+days+' · '+desc+'。每日须覆盖至少 20 个小时，至少 6 对相邻有效日才自动估算。')
}
function linkEvent(j,a){
 const near=a.reduce((b,v)=>Math.abs(v.t-j.t)<Math.abs(b.t-j.t)?v:b)
 if(Math.abs(near.t-j.t)>payload.step)return note('事件附近缺少当前窗口内的主机数据，请扩大观察窗口。')
 return note('邻近样本 '+clock(near.t)+' · CPU '+near.cpu+'% · I/O 等待 '+near.wait+'% · 内存 '+near.mem+'%。时间接近不能证明因果关系。')
}
function save(){
 const b=document.createElement('a')
 b.href=URL.createObjectURL(new Blob([JSON.stringify({...payload,samples:samples.slice(0,end),windowSeconds:range},null,2)],{type:'application/json'}))
 b.download='AEVP-performance-'+Date.now()+'.json'
 b.click()
 setTimeout(()=>URL.revokeObjectURL(b.href),2000)
 toast.textContent='已发起性能数据下载'
 setTimeout(()=>toast.textContent='',2500)
}
root.addEventListener('click',e=>{
 const a=e.target.closest('[data-action]')?.dataset.action
 if(!a)return
 const goMatch=a.match(/^go\((\d)(?:,'(\w+)')?\)$/)
 if(goMatch)return go(+goMatch[1],goMatch[2])
 if(a==='play()')return play()
 if(a==='save()')return save()
 if(a.startsWith('hover('))return hover(+a.slice(6,-1))
 const m=a.match(/(selected|right)=(\d+)/)
 if(m){
  if(m[1]==='selected'){tab=4;key='run';selected=+m[2]}
  else right=+m[2]
  render()
 }
})
root.addEventListener('mouseover',e=>{
 const a=e.target.dataset.over
 if(a)hover(+a.slice(6,-1))
})
root.addEventListener('change',e=>{
 const k=e.target.dataset.change?.split('=')[0],v=e.target.value
 if(k==='range'){
  range=+v;clearInterval(timer);playing=paused=false;left=0;right=1;selected=-1
  return load()
 }
 if(k==='container')container=v
 if(k==='growth')growth=+v
 if(k==='reserve')reserve=+v
 if(k==='left')left=+v
 if(k==='right')right=+v
 render()
})
async function load(signal){
 const id=++epoch
 try{
  const response=await fetch('/api/v1/performance/'+range,{signal,cache:'no-store',headers:sso?{}:{Authorization:'Bearer '+windowKey()}})
  if(!response.ok)throw Error('HTTP '+response.status)
  const data=await response.json()
  if(id!==epoch||!el.isConnected||playing||paused)return
  if(!data.samples?.length)throw Error('暂无样本')
  payload=data;samples=data.samples;end=samples.length
  prepare()
  render()
 }catch(e){
  if(signal)throw e
  if(id===epoch)app.textContent='历史数据暂不可用，请刷新或重新登录。'+e.message
 }
}
el.liveRead=signal=>playing||paused?false:load(signal)
perfDispose=()=>{clearInterval(timer);epoch++;perfState={tab,key,range,container}}
if(perfState.key)({tab,key,range,container}=perfState)
load()
}
function windowKey(){return key}

let legacy=false
function pillRisk(d,t,r){return '<aside style="background:#fff2de;color:#864200">仅试算 · '+(Math.min(d,t,r)<0?'资源不足':d<3?'余量偏低':'预算范围内')+' · 不触发实时告警</aside>'}
function perfMount(){
 perfDispose?.()
 const el=document.getElementById('perfRoot')
 if(!el)return
 if(legacy){
  classicMount()
  const b=document.createElement('button')
  b.textContent='← 性能分析'
  b.onclick=()=>{legacy=false;el.replaceWith(el.cloneNode(false));perfMount()}
  el.shadowRoot.prepend(b)
  return
 }
 const root=el.attachShadow({mode:'open'})
 root.innerHTML=`<style>
*{box-sizing:border-box}:host{display:block;background:#f3f6fa;color:#152e49;margin:0;font:15px/1.65 system-ui,"PingFang SC"}main{max-width:1460px;margin:auto;padding:26px 3%}h1,h2,p{margin:0}h1{font-size:28px}h2{font-size:18px}small,summary{color:#536f90;font-size:14px}header,.row,nav{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}button,select,input{font:inherit;color:inherit;border:1px solid #ccd9e9;border-radius:8px;background:white;padding:7px 14px;max-width:100%}button,select{cursor:pointer}button:hover{border-color:#1964dd}.on{background:#145ad2;color:white}nav{justify-content:flex-start;margin:20px 0;gap:8px}section,.cards button{border-radius:15px;border:1px solid #d6e1ee;background:white;padding:20px;min-width:0;text-align:left}.cards,.pair{display:grid;grid-template-columns:repeat(5,1fr);gap:14px;margin-top:20px}.cards button:first-child{background:linear-gradient(120deg,#102e52,#11677b);color:white}.cards button:first-child small{color:#daecff}strong{display:block;font-size:26px;letter-spacing:-.6px;margin:6px 0}.pair{grid-template-columns:1.75fr 1fr;margin:0 0 15px}aside{background:#e9f3ff;color:#255687;padding:13px 16px;border-radius:10px;margin:15px 0}i{font-style:normal;font-size:13px;background:#dcf6ed;color:#00735b;padding:4px 10px;border-radius:6px}.warn{color:#945311;background:#fff0d8}table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums;white-space:nowrap}td,th{text-align:right;padding:11px 9px;border-bottom:1px solid #e4ebf4}td:first-child,th:first-child{text-align:left}th{background:#f3f7fd;color:#526983;font-size:14px}.scroll{overflow:auto;margin-top:12px}svg{width:100%;display:block;margin:16px 0}svg text{font-size:13px;fill:#59728e}label{display:block;margin:14px 0}input[type=number]{width:95px}input{accent-color:#145ad2}input[type=range]{width:100%;padding:0}.bar{display:flex;overflow:hidden;height:17px;border-radius:6px;background:#eef3fa;margin:18px 0}.item{padding:12px 0;border-bottom:1px solid #e1e9f1}.active{background:#ecf4ff}footer{margin-top:16px;color:#657d97;font-size:13px} @media(max-width:980px){.cards{grid-template-columns:repeat(2,1fr)}.pair{grid-template-columns:1fr}section,.cards button{padding:12px}strong{font-size:21px}}
</style><main><header><button data-action="classic">历史回放 · Ansible · Mac →</button><button data-action="alerts">告警阈值与趋势 ↗</button><button id="freeze" data-action="freeze">锁定图表</button><div><strong>节点采样</strong><small>north　/　RHEL 9.7　/　8 vCPU　·　教学节点</small></div><div><i>持续采集 · 15 秒</i>　<button data-action="save()">导出采样 JSON ↓</button></div></header><div id="cards" class="cards"></div><nav id="tabs"></nav><div id="body"></div><footer id="foot"></footer></main>`
 let paused=false,busy=false,state,stopped=false
 async function update(signal){
 if(busy||paused||stopped)return
 busy=true
 try{
 const res=await fetch('/api/v1/performance/3600',{signal,cache:'no-store',headers:sso?{}:{Authorization:'Bearer '+windowKey()}})
 if(!res.ok)throw Error('请刷新或重新登录')
 const payload=await res.json()
 if(stopped||paused)return
 const history=payload.samples,tail=history.at(-1),prev=history.at(-2)
 if(!tail?.rows?.length||!tail.tmp||!tail.rows.some(x=>x[0]==='主实例 / portal'))throw Error('等待完整容器及缓存采样')
 const rows=tail.rows,points=history.filter(x=>x.rows&&rows.every(([n])=>x.containers.some(y=>y[0]===n)))
 const pg={}
 for(const [k,v] of Object.entries(tail.pg||{})){
 const base=prev?.pg?.[k]
 if(base&&v.every((x,i)=>x>=base[i]))pg[k]=v.map((x,i)=>x-base[i])
 }
 const D={rows,pg,tmp:tail.tmp,cacheLabels:tail.cacheLabels,pre:tail.pre,mem:tail.memAvailable,disk:tail.free*2**30,at:tail.t,dt:tail.t-prev.t,rate:payload.forecast.rate,
 times:points.map(x=>x.t),data:points.map(x=>[x.cpu,...rows.map(([n])=>x.containers.find(y=>y[0]===n)[1])]),
 h:history.map(x=>[x.t,x.cpu,x.wait,x.mem,x.free,x.load,...x.db]),ev:payload.events.map(x=>[x[0],x[3]]),
 top:Object.fromEntries(points.map(x=>[x.t,[...x.containers].sort((a,b)=>b[1]-a[1]).slice(0,3).map(y=>y[0]+' '+(y[1]/8).toFixed(3)+'%').join(' · ')]))}
 mount(D,payload.now-tail.t)
 }catch(e){if(signal)throw e;root.querySelector('footer').textContent='未更新 · '+e.message}
 finally{busy=false}
 }
 el.liveRead=signal=>paused||busy?false:update(signal)
 perfDispose=()=>{stopped=true}
 function mount(D,age){
const $=x=>root.getElementById(x),tm=t=>new Date(t*1000).toLocaleTimeString('zh-CN',{hour12:false,timeZone:'Asia/Shanghai'}),f=x=>x==null?"—":+x.toFixed(2),avg=a=>f(a.reduce((x,y)=>x+y,0)/a.length),sum=a=>a.reduce((x,y)=>x+y,0),gb=x=>x/2**30,H=D.h.map((s,i)=>s.concat(i&&s[9]!=null&&D.h[i-1][9]!=null&&s[9]>=D.h[i-1][9]?(s[9]-D.h[i-1][9])/(s[0]-D.h[i-1][0]):null)),last=H.at(-1),R=D.rows,host=D.data,colors=['#1966e3','#009689','#dc902d','#9274db'],idx=R.findIndex(x=>x[0]=='主实例 / portal'),names=['主机趋势','容器与内存','PostgreSQL','峰值追溯','区间对比','恢复包缓存','容量规划']
const sizes=D.tmp.slice(1),present=sizes.filter(x=>x>0)
const batches=D.cacheLabels?.join('')==='ABC'&&sizes.length===3?D.cacheLabels:sizes.length===2?['B','A']:sizes.map((_,i)=>String(i+1))
const scope=batches.slice().sort().join(' / ')+(D.cacheLabels?'':' · 旧采样')
let tab=0,m=1,n=idx,peak=0,L=0,T=H.length-41,len=40,growth=1,days=7,res=15,count=2,unit=4.11,stream=false,sel=new Set(),size=240
if(state)({tab,m,n,peak,L,T,len,growth,days,res,count,unit,stream,sel,size}=state)
const table=(h,r)=>'<div class=scroll><table><tr>'+h.map(c=>'<th>'+c+'</th>').join('')+'</tr>'+r.map(a=>'<tr>'+a.map(c=>'<td>'+c+'</td>').join('')+'</tr>').join('')+'</table></div>',item=(a,b)=>'<div class="row item">'+a+'<b>'+b+'</b></div>',note=x=>'<aside>'+x+'</aside>',panel=(t,c)=>'<section><h2>'+t+'</h2>'+c+'</section>',pair=(a,b)=>'<div class=pair>'+a+b+'</div>',btn=(t,c,a=false)=>'<button class="'+(a?'on':'')+'" data-action="'+c+'">'+t+'</button>',pick=(a,v,c)=>'<select data-change="'+c+';draw()">'+a.map((x,i)=>'<option value="'+i+'" '+(v==i?'selected':'')+'>'+x+'</option>').join('')+'</select>',bar=(a,total)=>'<div class=bar>'+a.map((v,i)=>'<div style="background:'+colors[i]+';width:'+v/total*100+'%"></div>').join('')+'</div>'
function graph(a,ks,labels,events=false){
if(a.length<2)return note('增量样本积累中')
if(a.some(x=>ks.some(k=>x[k]==null)))return note('存在采样缺口，暂停绘制该曲线')

let hi=Math.max(.01,...a.flatMap(s=>ks.map(k=>s[k])))*1.1,X=i=>60+590*i/(a.length-1),Y=v=>224-192*v/hi
return labels.map((l,i)=>'<b style="color:'+colors[i]+'">● '+l+'</b>　').join('')+'<svg viewBox="0 0 702 263">'+[0,1,2,3,4].map(i=>'<path stroke="#dce7f4" d="M60 '+(224-i*48)+'h590"/><text x="4" y="'+(228-i*48)+'">'+f(hi*i/4)+'</text><text text-anchor="middle" x="'+X((a.length-1)*i/4)+'" y="251">'+(events?tm(a[Math.round((a.length-1)*i/4)][0]):(labels[0].startsWith('基准')?Math.round((a.length-1)*i/4*15/60)+'分':tm(D.times[Math.round((a.length-1)*i/4)])))+'</text>').join('')+(events?[...new Set(D.ev.map(x=>x[0]))].filter(t=>t>=a[0][0]&&t<=last[0]).map(t=>'<path stroke="#ef9920" stroke-dasharray="4 4" d="M'+X(a.findIndex(s=>s[0]>=t))+' 20V224"/>').join(''):'')+ks.map((k,i)=>'<polyline fill="none" stroke="'+colors[i]+'" stroke-width="2.3" points="'+a.map((s,j)=>X(j)+','+Y(s[k])).join(' ')+'"/>').join('')+a.map((s,j)=>'<rect x="'+(X(j)-295/a.length)+'" width="'+590/(a.length-1)+'" height="230" fill="transparent"><title>'+(events?tm(s[0]):labels[0].startsWith('基准')?j*15+'秒':tm(D.times[j]))+' · '+ks.map((k,i)=>labels[i]+' '+f(s[k])).join(' / ')+'</title></rect>').join('')+'</svg>'}
function go(i){tab=i;if(i===3){m=1;peak=0}draw()}
function draw(){
state={tab,m,n,peak,L,T,len,growth,days,res,count,unit,stream,sel,size}

let a=H.slice(-size),v=a.map(x=>x[m]),p=[...a].sort((x,y)=>y[m]-x[m]),z=p[peak]||p[0],c=R[n],free=gb(D.disk),pack=gb(sum(D.tmp.slice(1))),cpu=k=>avg(host.map(x=>x[k])),out=''
$('cards').innerHTML=[['主机 CPU',last[1]+'%','窗口峰值 '+Math.max(...a.map(x=>x[1]))+'%',0],['Portal 共享内存',f(R[idx][3]/1000)+' GB','含临时文件系统',1],['实例事务速率',f(last[10])+' TPS','锁阻塞 '+last[7]+' 个',2],['恢复包缓存',f(pack)+' GiB',scope+' · 内存盘',5],['根分区可用',f(free)+' GiB','与 /home 共用',6]].map(([t,x,s,i])=>'<button data-action="go('+i+')">'+t+'<strong>'+x+'</strong><small>'+s+'</small></button>').join('')
$('tabs').innerHTML=names.map((t,i)=>btn(t,'go('+i+')',i===tab)).join('')
$('foot').textContent=(age>60?'⚠ 采样过期 · ':'')+'北京时间 · '+new Date(last[0]*1000).toLocaleDateString('zh-CN',{timeZone:'Asia/Shanghai'})+'　历史截至 '+tm(last[0])+'　容器采样 '+tm(D.at)+'　·　缓存与容量仅试算 · 暂停刷新不影响服务端'
let menu='<div class=row>'+['主机 CPU %','I/O 等待 %','内存 %','可用 GiB','负载'].map((x,i)=>btn(x,'m='+(i+1)+';peak=0;draw()',m==i+1)).join('')+'</div>'
if(tab===0||tab===3)out=pair(panel('<div class=row>'+ (tab?'峰值与同期证据':'主机历史 · 15 秒采样')+pick(['近 30 分钟','近 1 小时'],[120,240].indexOf(size),'size=[120,240][this.value];peak=0')+'</div>',note('平均 '+avg(v)+'　最高 '+f(p[0][m])+'　最低 '+f(p.at(-1)[m])+'　P95 '+f(p[Math.floor(v.length*.05)][m])+'　·　橙线为集群巡检入队')+menu+'<br>'+graph(a,[m],['实测趋势'],true)),panel('高值时刻 · 选择查看',p.slice(0,4).map((x,i)=>item(btn(tm(x[0]),'peak='+i+';draw()',peak===i),x[m])).join('')+note('选中 '+tm(z[0])+'　CPU '+z[1]+'%　等待 '+z[2]+'%　TPS '+f(z[10]))+btn('对比附近两段 5 分钟 →','len=20;T=Math.min(H.length-len-1,Math.max(len,'+(H.indexOf(z)-1)+'));L=T-len;go(4)',true)))+panel('峰值追溯 · '+tm(z[0]),item('前后 30 秒内入队的集群任务',D.ev.filter(x=>Math.abs(x[0]-z[0])<=30).length+' 条')+item('锁阻塞快照',z[7]+' 个')+note(D.top[z[0]]?'同期容器贡献（占整机） · '+D.top[z[0]]+'。同时发生不能证明因果。':'历史缺少同期容器增量，根因待确认。')+note('下图仅展示升级后当前小时同步采样。')+graph(host.map(x=>[x[0],x[idx+1]/8]),[0,1],['整机 CPU %','主 Portal 占整机 %']))
if(tab===3){
let near=[...D.ev].sort((a,b)=>Math.abs(a[0]-z[0])-Math.abs(b[0]-z[0]))[0]
out=panel('峰值前后 · '+tm(z[0]),table(['时间','CPU %','等待 %','内存 %','负载','TPS','阻塞'],H.filter(x=>Math.abs(x[0]-z[0])<=32).map(x=>[(x===z?'◆ ':'')+tm(x[0]),x[1],x[2],x[3],x[5],x[10]==null?'—':f(x[10]),x[7]]))+note(near?'最近一次巡检入队 '+tm(near[0])+'，相对所选点 '+Math.round(near[0]-z[0])+' 秒。负数表示先入队。':'暂无巡检记录'))+out}
if(tab===1){
let ids=R.map((r,i)=>i).filter(i=>R[i][0].split('/')[1]===c[0].split('/')[1])
out=pair(panel('同组件 CPU 对比　'+pick(R.map(x=>x[0]),n,'n=+this.value'),note('每 15 秒采集约 1 秒的 cgroup CPU 时间差，100% 代表一个逻辑核。')+graph(host,ids.map(i=>i+1),ids.map(i=>R[i][0]))),panel('内存构成 · '+c[0],'<strong>'+c[1]+' MB</strong>'+bar(c.slice(2,6),c[1])+['匿名内存','共享 / tmpfs','其他文件','内核'].map((x,i)=>item('<b style="color:'+colors[i]+'">● '+x+'</b>',c[i+2]+' MB')).join('')+item('OOM 终止',c[6])+(n===idx?btn('查看恢复包占用 →','go(5)'):'')))+panel('容器清单 · 本轮实测',table(['实例 / 组件','区间平均 CPU','采样 CPU 峰值','总内存 MB','匿名 MB','共享 MB'],R.map((r,i)=>[btn(r[0],'n='+i+';draw()',n===i),cpu(i+1)+'%',Math.max(...host.map(x=>x[i+1]))+'%',...r.slice(1,4)])))}
if(tab===2)out=pair(panel('主实例 · 近一小时',graph(H.slice(-Math.min(240,H.length-1)),[10],['每秒提交与回滚'],true)+note('橙线为巡检入队。首点速率使用窗口前一条累计计数计算。')),panel('最近连接快照',item('其他客户端',last[6]+' / '+last[8])+item('锁阻塞',last[7])+item('累计提交与回滚',last[9])+note('排除本次查询。连接为瞬时值，短连接可在采样之间完成。事务包含监控。')))+panel('分库活动 · 相邻采样增量 '+D.dt+' 秒，含采集查询',table(['数据库','新会话','提交','回滚','死锁','共享缓冲命中率'],Object.entries(D.pg).map(([k,x])=>[k,...x.slice(0,4),x[4]+x[5]?f(100*x[4]/(x[4]+x[5]))+'%':'—'])))
if(tab===4){
let opts=H.slice(1,H.length-len+1).map((x,i)=>tm(x[0])+' – '+tm(H[i+len][0]))
L=Math.min(L,opts.length-1);T=Math.min(T,opts.length-1)
let u=H.slice(L+1,L+len+1),b=H.slice(T+1,T+len+1)
out=panel('区间对比　<i>时间已锁定</i>',note('按点数选取 · 起止时刻以选择框为准。'+(Math.abs(T-L)<len?'区间有重叠。':'两个区间无重叠。'))+'<div class=row>基准 '+pick(opts,L,'L=+this.value')+'对照 '+pick(opts,T,'T=+this.value')+pick(['约 5 分钟','约 10 分钟','约 30 分钟'],[20,40,120].indexOf(len),'len=[20,40,120][this.value]')+'</div>'+table(['指标','基准均值','对照均值','均值变化','基准峰值','对照峰值'],[1,2,3,4,5,10].map((k,i)=>{let x=u.map(s=>s[k]),y=b.map(s=>s[k]);if([...x,...y].includes(null))return ['TPS','缺少同期样本'];return [['CPU %','I/O 等待 %','内存 %','可用 GiB','负载','TPS'][i],k===4?avg4(x):avg(x),k===4?avg4(y):avg(y),k===4?f((sum(y)-sum(x))*1024/len)+' MiB':f((sum(y)-sum(x))/len)+(i<3?' 个百分点':''),f(Math.max(...x)),f(Math.max(...y))]}))+graph(u.map((s,i)=>[s[1],b[i][1]]),[0,1],['基准 CPU %','对照 CPU %']).replace(/(\d+)s<\/text>/g,(_,j)=>Math.round((j-1)*15/60)+'分</text>'))}
if(tab===5){
let files=sizes.map((x,i)=>['批次 '+batches[i]+(x?'':' · 未缓存'),'/tmp · 内存盘',x]).concat(D.pre.map((x,i)=>['预检目录 '+(i+1),'根分区 · 磁盘',x]))
out=pair(panel('恢复包与预检工作目录',note('勾选仅模拟释放量。原始备份、Mac 副本和数据库不在清单中。')+table(['模拟选择','位置','占用'],files.map(([t,p,b],i)=>['<label><input type=checkbox '+(sel.has(i)?'checked':'')+' data-change="toggle('+i+')"> '+t+'</label>',p,f(b/2**20)+' MiB']))),panel('释放量试算　<i class=warn>未执行清理</i>',... [item('内存盘',f(gb(sum(files.map((x,i)=>i<sizes.length&&sel.has(i)?x[2]:0))))+' GiB')+item('磁盘',f(gb(sum(files.map((x,i)=>i>=sizes.length&&sel.has(i)?x[2]:0))))+' GiB')+note('下载占用和重建能力尚未核验。正式清理前应检查活动任务、源包可读性和保护锁。')+btn('重置选择','sel.clear();draw()')]))}
if(tab===6){
let budget=free-res-days*growth,remain=budget-count*unit,per=present.length?pack/present.length:1.06,ram=gb(D.mem),tmp=gb(D.tmp[0]),cost=stream?0:per*count,cap=Math.max(0,Math.floor(budget/unit)),limit=stream?cap:Math.min(cap,Math.floor(tmp/per),Math.floor(ram/per))
let slider=(t,key,v,min,max,step)=>'<label>'+t+'　<b>'+v+'</b><input aria-label="'+t+'" type=range min="'+min+'" max="'+max+'" step="'+step+'" value="'+v+'" data-change="'+key+'=+this.value;draw()"></label>'
out=pair(panel('备份批次规划　<i>保留现有 '+scope+'</i>',slider('新增批次','count',count,0,10,1)+slider('规划天数','days',days,0,90,1)+slider('日常净增长 GiB/天','growth',growth,0,5,.1)+slider('磁盘预留 GiB','res',res,5,35,1)+slider('单批磁盘估值 GiB','unit',unit,1,10,.01)+'<label><input type=checkbox '+(stream?'checked':'')+' data-change="stream=this.checked;draw()"> 模拟流式下载 · 不新增整包内存缓存</label>'+btn('恢复默认','count=2;days=7;growth=1;unit=4.11;res=15;stream=false;draw()')),panel('资源边界 · 情景试算',pillRisk(remain,tmp-cost,ram-cost)+'<strong>'+limit+' 批　<i class=warn>理论上限</i></strong>'+item('仅按磁盘计算',cap+' 批')+item('计划后磁盘剩余',f(remain+res)+' GiB')+item(remain<0?'预留缺口':'高于预留线',f(Math.abs(remain))+' GiB')+item(tmp<cost?'tmpfs 缺口':'计划后 tmpfs 可用',f(Math.abs(tmp-cost))+' GiB')+item(ram<cost?'主机内存缺口':'计划后主机可用内存',f(Math.abs(ram-cost))+' GiB')+note((remain<0||limit<count?'超出预算，减少批次。':remain<3?'余量偏低，预留线上方不足 3 GiB。':'估算范围内。')+'每批缓存按'+(present.length?present.length+' 个非空包均值':'缺样默认值')+' '+f(per)+' GiB。内存与 tmpfs 同时受限，不重复扣磁盘。未计并发峰值、运行内存余量及端口限制。')+item('触及磁盘预留线',free-count*unit<=res?'已触及':growth?f((free-count*unit-res)/growth)+' 天':'无日增长')))+panel('磁盘预测 · 以当前可用 '+f(free)+' GiB 为起点',table(['时间','自然增长','新增备份','剩余 GiB','预留检查'],[7,14,30,90].map(j=>[j+' 天',f(j*growth),f(count*unit),free-j*growth-count*unit<0?'缺 '+f(j*growth+count*unit-free):f(free-j*growth-count*unit),free-j*growth-count*unit<res?'低于预留':'满足']))+note('4.11 GiB 为可调整估值。历史日净增长估值 '+(D.rate==null?'待积累':D.rate+' GiB/天')+'，实际批次需复核共享文件及临时峰值。'))}
$('body').innerHTML=out}
function avg4(x){return (sum(x)/x.length).toFixed(4)}
function toggle(i){sel.has(i)?sel.delete(i):sel.add(i);draw()}
function save(){let e=document.createElement('a');e.href=URL.createObjectURL(new Blob([JSON.stringify(D)],{type:'application/json'}));e.download='performance-v2.json';e.click();setTimeout(()=>URL.revokeObjectURL(e.href),3000)}

function freeze(value){
 paused=value
 $('freeze').textContent=paused?'解除锁定':'锁定图表'

}
root.querySelector('main').onclick=e=>{
 const cmd=e.target.closest('[data-action]')?.dataset.action
 if(!cmd)return
 if(cmd==='alerts'){monitorOpen();return}
 if(cmd==='classic'){legacy=true;el.replaceWith(el.cloneNode(false));perfMount();return}
 if(cmd==='freeze'){freeze(!paused);return}
 if(cmd==='save()')return save()
 if(cmd.startsWith('go(')){const i=Number(cmd[3]);freeze([3,4,5,6].includes(i));go(i);return}
 if(cmd.startsWith('len=')){freeze(true);len=20;T=Math.min(H.length-len-1,Math.max(len,+cmd.split('max(len,')[1].split(')')[0]));L=T-len;go(4);return}
 if(cmd.startsWith('m=')){m=+cmd[2];peak=0}
 if(cmd.startsWith('peak=')){freeze(true);peak=+cmd[5]}
 if(cmd.startsWith('n='))n=+cmd.slice(2).split(';')[0]
 if(cmd.startsWith('sel.'))sel.clear()
 if(cmd.startsWith('count=')){count=2;days=7;growth=1;unit=4.11;res=15;stream=false}
 draw()
}
root.querySelector('main').onchange=e=>{
 const cmd=e.target.dataset.change||'',v=+e.target.value
 if(cmd.startsWith('toggle'))return toggle(+cmd.slice(7,-1))
 switch(cmd.split('=')[0]){
 case 'n':n=v;break
 case 'size':size=[120,240][v];peak=0;break
 case 'len':len=[20,40,120][v];break
 case 'T':T=v;break
 case 'L':L=v;break
 case 'count':count=v;break
 case 'res':res=v;break
 case 'growth':growth=v;break
 case 'days':days=v;break
 case 'unit':unit=v;break
 case 'stream':stream=e.target.checked;break
 }
 draw()
}
draw()
 }
 update()
}

function diskGuard(){
 return '<section id="dg"><div id="dgData">正在读取容量…</div><div id="dgPolicy"></div></section>'
}
let diskPoll
function diskGuardMount(){
 clearTimeout(diskPoll)
 const host=$('dgData'), alert=$('dgAlert'), root=host||alert
 if(!root||!model.planning.diskGuard)return
 const role=model.role, reviewer=role==='reviewer'
 const fmt=n=>(n/1048576).toFixed(2)+' MiB',gb=n=>(n/1073741824).toFixed(3)+' GiB'
 const clock=t=>new Date(t*1000).toLocaleTimeString('zh-CN',{hour12:false})
 let forecast=1
 let sending=false,last='',nonce=''
 async function refresh(body){
  if(!root.isConnected)return
  if(sending){if(body)notify('巡检通道忙，请稍后重试');return}
  clearTimeout(diskPoll)
  sending=true
  try{
   const res=await fetch('/api/v1/disk-guard',{method:body?'POST':'GET',cache:'no-store',
    headers:{...(sso?{}:{Authorization:'Bearer '+key}),'Content-Type':'application/json','X-Portal-Expected-Role':role},
    body:body?JSON.stringify(body):undefined,signal:AbortSignal.timeout(6000)})
   if(!root.isConnected)return
   if(!res.ok)throw Error()
   const d=await res.json()
   if(body){nonce=d.nonce;notify('已提交，等待巡检服务确认');return}
   if(nonce&&d.reply===nonce){notify(d.ok?'操作完成':'操作未通过，请重新检查');nonce=''}
   const mark=JSON.stringify({...d,heartbeat:0,expired:d.plan?.until<=Date.now()/1000})
   if(mark===last)return
   last=mark
   const level=d.fault?'检查异常':d.level
   if(alert){
    alert.innerHTML='<div class="note space">磁盘容量 · '+esc(level)+'<button data-tab="diskGuard">查看磁盘容量</button></div>'
    return
   }
   if(!d.groups)throw Error()
   const [a,b,c]=d.policy,p=d.plan,r=d.result,percent=(100*d.used/d.total).toFixed(2)
   const interval=c===10?'10 秒':c?c/60+' 分钟':'已暂停'
   const btn=(op,label)=>'<button class="primary" data-dg="'+op+'" '+(d.pending?'disabled':'')+'>'+label+'</button>'
   const valid=p&&p.until>Date.now()/1000
   const next=!d.enabled?'仅监测':valid?(p.approved?(reviewer?'等待工程师执行':btn('run','执行已批准回收')):(reviewer?btn('approve','批准本次回收'):'等待复核员审批')):reviewer?'等待工程师提交':btn('plan','分析并提交计划')
   const delta=r?r.after-r.before:0
   root.innerHTML=`<div class="dgHead">
    <div class="space"><b>${d.fixture?'隔离验证 · Linux 测试卷':'受管存储卷'}　<span class="${level==='正常'?'good':'warn'}">${esc(level)}</span></b>
    <div>最近巡检 ${clock(d.at)}　${reviewer?'':btn('scan','立即巡检')}</div></div>
    <div class="dgGrid"><div>磁盘使用率<strong>${percent}%</strong></div><div>可用空间<strong>${gb(d.free)}</strong></div><div>卷总容量<strong>${gb(d.total)}</strong></div></div>
    <progress max="100" value="${percent}"></progress>
    <div class="space"><span>预警 ≥ ${a}%　严重 ≥ ${b}%</span><span>定时巡检 · ${interval}　仅检测</span></div>
   </div>
   ${d.archive?`<section class="dgBox" id="arcForecast">
     <div class="space"><b>升级容量预测 · 共享归档</b><span>保留最近 ${d.archive.keep} 个回滚版本 · 更早版本仅提示复核</span></div>
     <div class="dgGrid">
      <div>已发布归档<strong>${d.archive.count} 份</strong></div>
      <div>单份缓存合计<strong>${fmt(d.archive.size)}</strong></div>
      <div>归档盘可用<strong>${gb(d.archive.available)}</strong></div>
      <div>预留空间<strong>${gb(d.archive.reserve)}</strong></div>
     </div>
     <label>预计新增归档量　<select id="arcAdd">${[0,1,5,10,100,500,1000].map(n=>'<option '+(forecast===n?'selected':'')+' value="'+n+'">'+n+' GiB</option>').join('')}</select></label>
     <p id="arcResult"></p><small>新旧容器共用只读目录。仅计算归档盘，不含镜像、数据库和备份增长。</small></section>`:d.archiveError?'归档策略不可用，请核对挂载':''}
   <div class="dgGrid">${d.groups.map(([count,size],i)=>`<div class="dgBox"><b>${['专用缓存','部署备份','隔离副本','历史发行缓存'][i]} · ${count} ${i===2?'套':'份'}</b><strong>${fmt(size)}</strong><small>${i?'受保护 · 禁止删除':'仅合并重复块 · 保留原文件'}</small></div>`).join('')}</div>
   <div class="dgBox"><div class="space"><h3>安全回收　${d.pending?'处理中':valid?(p.approved?'已批准':'待复核'):r?'已完成':'待分析'}</h3>${next}</div>
   ${valid?`<p>计划 ${esc(p.id)}　匹配 ${fmt(p.size)}　有效至 ${clock(p.until)}</p>`:''}
   ${r?`<div class="dgGrid"><div>上次回收前可用<strong>${gb(r.before)}</strong></div><div>回收后可用<strong>${gb(r.after)}</strong></div><div>卷可用空间变化<strong>${delta>0?'+':''}${fmt(delta)}</strong></div></div>
   <p>内核共享 ${fmt(r.size)}　·　${r.count} 份缓存 SHA-256 一致　·　删除 0 项</p>`:''}
   <small>仅专用缓存可回收。目录按文件逻辑大小统计，共享后数值不变。卷可用空间变化包含同期其他写入。</small></div>
   <div class="dgBox"><b>巡检与告警记录</b>${d.events.slice(0,4).map(([t,msg])=>'<p>'+clock(t)+'　'+esc(msg)+'</p>').join('')}</div>`
   if(d.archive){
    const add=$('arcAdd'), result=$('arcResult'), pool=d.archive
    add.onchange=()=>{
     forecast=Number(add.value)
     const left=pool.available-pool.reserve-forecast*1073741824
     result.className=left<0?'warn':'good'
     result.textContent=(left<0?'容量不足 · 缺口 ':'扣除预留后仍可用 ')+gb(Math.abs(left))+'　·　每个兼容回滚版本少复制 '+fmt(pool.size)
    }
    add.onchange()
   }
   root.onclick=e=>{
    const op=e.target.dataset.dg
    if(op&&!d.pending)refresh(['run','approve'].includes(op)?{op,id:p.id}:{op})
   }
   const policy=$('dgPolicy')
   if(reviewer&&!policy.children.length){
    policy.innerHTML=`<div class="dgBox row"><b>巡检策略</b> 预警 % <input type=number value="${a}"> 严重 % <input type=number value="${b}"><select>${[0,...(d.fixture?[10]:[]),300,900,3600].map(n=>'<option value="'+n+'" '+(n===c?'selected':'')+'>'+(n===10?'10 秒 · 测试':n?n/60+' 分钟':'暂停')+'</option>').join('')}</select><button class="primary" data-dg="policy">保存策略</button></div>`
    policy.onclick=e=>{
     if(e.target.dataset.dg==='policy')refresh({op:'policy',values:Array.from(policy.querySelectorAll('input,select'),x=>Number(x.value))})
    }
   }
  }catch{last='';root.innerHTML='<div class="note">巡检通道不可用或操作被拒绝，正在重试读取。</div>'}
  finally{sending=false;if(root.isConnected)diskPoll=setTimeout(()=>refresh(),nonce?650:3000)}
 }
 refresh()
}
