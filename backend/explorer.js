// The dialog survives page refreshes inside a session. Sign-out destroys all query state.
window.portalLists=(()=>{
 const history=[]
 const memories={}
 let lastTab,viewMode,previousScroll=0,fullTab
 const listFirst=new Set(['queue','jobs','runs','inbox','decisions','risks','scanCenter'])
 const visual=new Set(['automation','installState','overview','health','performanceCenter','alertCenter','fleet','snapshot','deploy','security','reports','quick'])
 const densities=['紧凑','标准','舒适']
 const sizes=[0,10,20,50,100]
 function preferences(){
   const key='portal.layout.1.'+JSON.stringify([model.account,model.role,model.identity?.subjectHash||'',tab])
   let saved
   try{saved=JSON.parse(localStorage.getItem(key))}catch{}
   const prefs={size:sizes.includes(saved?.size)?saved.size:0,density:densities.includes(saved?.density)?saved.density:'标准'}
   return {...prefs,save(){
     try{localStorage.setItem(key,JSON.stringify({size:this.size,density:this.density,hidden:[...hiddenColumns[tab]||[]]}))}catch{}
   },hidden:Array.isArray(saved?.hidden)?saved.hidden:[]}
 }
 let resizeTimer
 window.addEventListener('resize',()=>{
   clearTimeout(resizeTimer)
   resizeTimer=setTimeout(()=>inlineView?.resize(),180)
 })
 document.addEventListener('keydown',e=>{
   if(e.key==='Escape'&&!document.querySelector('dialog[open]'))inlineView?.escape()
 })
 const route=m=>{
   if(m==='reports')return 'multi'
   if(m==='repository')return 'backups'
   if(m==='capacity'&&model.role==='engineer')return 'planning'
   if(m==='deploy'&&model.role==='reviewer')return 'reports'
   return m
 }
 const hiddenColumns={}
 const allowed=m=>Array.from(document.querySelectorAll('#console aside nav [data-tab]')).some(b=>b.dataset.tab===route(m))
 let inlineView, destination
 function create(inline=false){
 const prefs=inline?preferences():null
 let fitting=false
 if(inline)hiddenColumns[tab]??=new Set(prefs.hidden.filter(k=>k!=='name'))
 function escape(){
   if(!dialog||dialog.hidden)return
   if(!get('section').hidden)return hide()
   if(dialog.classList.contains('focusList'))toggleFull()
 }
 function toggleFull(){
   const on=dialog.classList.toggle('focusList')
   fullTab=on?tab:null
   if(on)previousScroll=scrollY
   get('[data-do=full]').textContent=on?'退出全屏':'⛶ 全屏'
   window.scrollTo(0,on?0:previousScroll)
   if(!on&&visual.has(tab)){dialog.hidden=true;viewMode=false;window.scrollTo(0,previousScroll);return}
   resize()
 }
 function fit(){
   const row=get('tbody tr')
   if(!row||!dialog.offsetWidth)return query.size
   const footer=get('.xlFoot')
   const offset=row.getBoundingClientRect().top+scrollY
   return Math.max(1,Math.min(100,Math.floor((innerHeight-offset-footer.offsetHeight-25)/row.getBoundingClientRect().height)))
 }
 function alignHeader(){
   dialog.style.setProperty('--head-height',get('.xlHead').offsetHeight+'px')
 }
 function resize(){
   if(!inline||!dialog||pending||dialog.hidden||!data)return
   alignHeader()
   const n=prefs.size||fit()
   if(n!==query.size){
     query.page=Math.floor((query.page-1)*query.size/n)+1
     query.size=n;load()
   }
 }
 const names={platform:'集成组件',health:'实例容器',deploy:'部署目标',capacity:'并发预留',management:'环境修复',performanceCenter:'性能采样',fleet:'集群分组',clusters:'注册身份',multi:'应用实例',jobs:'发布任务',queue:'任务审计',planning:'冻结计划',media:'介质库存',backups:'备份保管',reports:'发布计划',runs:'执行事件',scanCenter:'巡检记录',alertCenter:'监控告警',repository:'主动拉取',inbox:'复核请求',decisions:'审批历史',risks:'风险摘要',security:'本人登录'}
 const columns={name:'对象名称',type:'类型',cloud:'云域',region:'地域',cluster:'集群',namespace:'命名空间',app:'应用',state:'状态',time:'时间 UTC',ref:'关联编号',detail:'说明'}
 const levels=['cloud','region','cluster','namespace','app','state']
 let dialog,query,data,timer,serial=0,memory={},selected=new Map(),back=[],pending
 const get=s=>dialog.querySelector(s)
 const button=(a,t,extra='')=>'<button type="button" data-do="'+a+'" '+extra+'>'+t+'</button>'
 const opts=(values,current)=>values.map(x=>'<option '+(x===current?'selected':'')+'>'+esc(x)+'</option>').join('')
 const fresh=module=>({module,page:1,size:10,q:'',sort:'time',desc:true})
 const rolesOK=()=>['engineer','reviewer'].includes(model?.role)
 const title=m=>names[m]||'全部数据'
 const local=()=>inline&&['risks','inbox','decisions'].includes(query.module)
 let resume
 function localRows(){
   const m=query.module
   const rows=m==='inbox'?reviewCases().map((x,i)=>[x.name,x.ref,'待复核',x.summary,'',i]):
     m==='risks'?reviewRisks().map(([n,d,target],i)=>[n,n,d,'',target,i]):
     model.reviewIndex.history.map((x,i)=>[x.kind,x.ref,x.action,x.opinion||'','',i,x.at])
   return rows.map(([name,ref,state,detail,target,index,at])=>({name,ref,state,detail,target,index,id:m+'-'+index,module:m,type:title(m),time:at?new Date(at*1000).toISOString().slice(0,19):'',cloud:'',region:'',cluster:'',app:'',namespace:''}))
 }
 function localPage(){
   let rows=localRows().filter(r=>(!query.ref||query.ref===r.ref)&&query.q.toLowerCase().trim().split(/\s+/).every(t=>Object.values(r).join(' ').toLowerCase().includes(t)))
   const states=Object.create(null)
   for(const r of rows)states[r.state]=(states[r.state]||0)+1
   if(query.state)rows=rows.filter(r=>r.state===query.state)
   rows.sort((a,b)=>String(a[query.sort]).localeCompare(String(b[query.sort]))*(query.desc?-1:1))
   const total=rows.length,page=Math.min(query.page,Math.ceil(total/query.size)||1)
   return {rows:rows.slice((page-1)*query.size,page*query.size),states,counts:{},options:{state:Object.keys(states)},page,total}
 }
 function remember(){
   return {tab,inline,full:dialog.classList.contains('focusList'),query:{...query},top:get('.xlScroll')?.scrollTop||0,y:scrollY,chosen:[...selected]}
 }
 function jump(m,filters){
   if(!allowed(m))return
   history.push(remember())
   if(history.length>12)history.shift()
   if(!inline)dialog.close()
   destination={tab:route(m),inline:true,query:{...fresh(m),...filters}}
   tab=destination.tab;render()
 }
 function restore(){
   const old=history.pop()
   if(!old)return
   destination=old;tab=old.tab;render()
   if(!old.inline)globalView.reopen(old)
 }
 function reopen(old){resume=old;open(old.query.module,false,old.query)}
 function embed(root,initial){
   resume=initial
   initial.query={...initial.query,size:prefs.size||initial.query.size}
   open(initial.query.module,false,initial.query,root)
 }
 function reset(){
   ++serial;clearTimeout(timer);dialog?.remove();dialog=query=data=pending=null;memory={};selected.clear();back=[]
 }
 function mount(){
   if(!rolesOK())return
   const h=document.querySelector('#console main header')
   if(!h)return
   h.insertAdjacentHTML('beforeend','<div class="xlLaunch">'+button('find','⌕　全局搜索　<kbd>⌘ K</kbd>')+button('list','数据列表')+'</div>')
   h.querySelector('[data-do=find]').onclick=()=>open('',true)
   h.querySelector('[data-do=list]').onclick=()=>open(({groups:'fleet',health:'clusters',snapshot:'fleet',quick:'deploy',platform:'management'})[tab]|| (Object.hasOwn(names,tab)?tab:''))
 }
 async function api(body,path='explorer'){
   const r=await fetch('/api/v1/'+path,{method:body?'POST':'GET',headers:{...(sso?{}:{Authorization:'Bearer '+key}),'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined,cache:'no-store'})
   if(!r.ok)throw Error(r.status===409?'版本已变化，请刷新后重新选择。':'无法读取或提交，请检查登录、权限与数据状态。')
   return r.json()
 }
 function open(module,focus=false,initial,root){
   if(!dialog){
     dialog=root||document.createElement('dialog')
     dialog.className=inline?'xl pageList':'xl'
     dialog.setAttribute('aria-label','全局搜索与数据列表')
     if(!inline)document.body.append(dialog)
     dialog.innerHTML='<div class="xlHead"><strong>数据列表</strong><span>'+esc(model.account)+'　/　'+esc(roles[model.role])+'</span><input type=search maxlength=128 placeholder="搜索名称、集群、编号或状态" aria-label="检索">'+button('refresh','刷新')+button('reset','重置')+button('close','关闭')+'</div><div class="xlMsg" role=status></div><div class="xlBody"></div><section class="xlSide" hidden></section>'
     if(inline){
       dialog.dataset.density=prefs.density
       const full=visual.has(tab)||resume?.full||fullTab===tab
       dialog.classList.toggle('focusList',!!full)
       get('.xlHead strong').textContent=title(module)
       get('.xlHead').insertAdjacentHTML('beforeend','<select aria-label="显示密度" class="density">'+opts(densities,prefs.density)+'</select>'+button('full',full?'退出全屏':'⛶ 全屏'))
       get('.xlHead span').remove()
       get('.xlHead').insertAdjacentHTML('beforeend',button('columns','显示列'))
       get('[data-do=close]').remove()
       get('input').placeholder='检索当前列表'
     }
     dialog.onclick=e=>{e.stopPropagation();click(e)}
     dialog.onchange=change

     dialog.oninput=e=>{
       if(e.target.type!=='search')return
       query.q=e.target.value;query.page=1;if(!inline)clearFilters();else delete query.ref;selected.clear()
       clearTimeout(timer);++serial;hide();pending=true;message('等待检索…');timer=setTimeout(load,280)
     }
     dialog.oncancel=e=>{if(!get('section').hidden){e.preventDefault();hide()}}
     const current=dialog;dialog.onclose=()=>{if(dialog===current&&!current.open){clearTimeout(timer);++serial;selected.clear();back=[]}}
   }
   if(!inline&&!dialog.open)dialog.showModal()
   switchTo(initial||memory[module]||fresh(module))
   if(focus)get('input').select()
 }
 function hide(){get('section').hidden=true;get('section').innerHTML=''}
 function switchTo(next){
   selected.clear();query={...next};get('input').value=query.q;load()
 }
 function clearFilters(){for(const k of [...levels,'ref'])delete query[k]}
 function message(t){get('.xlMsg').textContent=t}
 async function refresh(signal){
   if(!dialog||dialog.hidden)return
   if(pending||!get('section').hidden||selected.size)return false
   const id=++serial
   const result=local()?localPage():await api({...query,inline})
   if(signal?.aborted||id!==serial||selected.size||!get('section').hidden)return false
   if(JSON.stringify(result)===JSON.stringify(data))return
   const top=get('.xlScroll')?.scrollTop||0
   data=result;query.page=data.page;paint()
   if(get('.xlScroll'))get('.xlScroll').scrollTop=top
 }
 async function load(){
   clearTimeout(timer);hide()
   const id=++serial
   pending=true;message('正在查询…')
   try{
     const result=local()?localPage():await api({...query,inline})
     if(id!==serial)return
     data=result;query.page=data.page;memory[query.module]={...query}
     if(inline)memories[tab]={...query}
     if(resume?.chosen)selected=new Map(resume.chosen)
     message('');pending=false;paint()
     if(inline&&!prefs.size&&!fitting&&fit()!==query.size){
       const n=fit()
       fitting=true
       query.page=Math.floor((query.page-1)*query.size/n)+1
       query.size=n
       return load()
     }
     fitting=false
     if(resume){
       get('.xlScroll').scrollTop=resume.top||0
       if(resume.y!=null)window.scrollTo(0,resume.y)
       else if(resume.jump)dialog.scrollIntoView({block:'start'})
       resume=null
     }
   }catch(e){if(id===serial){message(e.message);get('.xlBody').innerHTML=''}}
 }
 function paint(){
   const {rows,total,options,counts}=data,{page,size,module}=query
   const max=Math.max(1,Math.ceil(total/size))
   const all=Object.values(counts).reduce((a,b)=>a+b,0)
   const nav=Object.entries({'':all,...counts}).map(([m,n])=>button('module',title(m)+'<small>'+n+'</small>','data-m="'+m+'" aria-pressed="'+(module===m)+'"')).join('')
   const filters=levels.filter(k=>!inline||options[k]?.length||query[k]).map(k=>'<select data-k="'+k+'" aria-label="'+columns[k]+'" '+(!options[k].length&&!query[k]?'disabled':'')+'><option value="">全部'+columns[k]+'</option>'+opts([...new Set([...(options[k]||[]),...(query[k]?[query[k]]:[])])],query[k])+'</select>').join('')
   const available=inline?['name',...(module==='risks'?[]:['type']),...['cloud','region','cluster','namespace','app'].filter(k=>options[k]?.length&&!(k==='cluster'&&['fleet','clusters','queue','scanCenter'].includes(module))&&!(k==='app'&&module==='multi')),'state',...(rows.some(r=>r.time)?['time']:[]),...(rows.some(r=>r.detail)?['detail']:[])]:['name','type','cloud','cluster','state','time']
   const fields=available.filter(k=>!inline||!hiddenColumns[tab]?.has(k))
   const head=fields.map(k=>'<th>'+button('sort',columns[k]+(query.sort===k?(query.desc?' ↓':' ↑'):' ↕'),'data-k="'+k+'"')+'</th>').join('')
   const check=(i,yes)=>'<input type=checkbox aria-label="'+(i<0?'选择本页':'选择第'+(i+1)+'行')+'" data-i="'+i+'" '+(yes?'checked':'')+'>'
   const cell=(r,i,k)=>k==='name'?button('detail',esc(r.name),'data-i="'+i+'"')+'<small>'+esc(r.ref)+'</small>':k==='state'?'<span class="'+(/Failed|离线|未就绪|失败|过期|不可用|请工程师|尚无|驳回|reject|Blocked/.test(r.state)?'bad':'ok')+'">'+esc(r.state)+'</span>':esc(r[k]||'—')
   const lines=rows.map((r,i)=>'<tr '+(query.ref===r.ref?'class="xlMatch"':'')+'><td>'+check(i,selected.has(r.id))+'</td>'+fields.map(k=>'<td>'+cell(r,i,k)+'</td>').join('')+'<td>'+(inline&&module==='inbox'?button('case','复核 →','data-ref="'+esc(r.ref)+'" data-case="'+r.index+'" data-i="'+i+'"'):!inline&&allowed(r.module)?button('goto','进入页面 →','data-i="'+i+'"'):button('detail','详情 →','data-i="'+i+'"'))+'</td></tr>').join('')
   const cards=inline?'<div class="xlStats">'+[['',Object.values(data.states).reduce((a,b)=>a+b,0)],...Object.entries(data.states)].map(([k,n])=>button('state','<span>'+esc(k||'全部记录')+'</span><b>'+n.toLocaleString()+'</b>','aria-pressed="'+((query.state||'')===k)+'" data-v="'+esc(k)+'"')).join('')+'</div>':''
   const move=module==='fleet'&&model.role==='engineer'
   get('.xlBody').innerHTML=(inline?'':'<div class="xlNav">'+nav+'</div>')+'<div class="xlMain">'+cards+'<div class="xlTools">'+(history.length?button('restore','← 返回上页'):'')+(back.length?button('back','← 返回'):'')+'<strong>'+title(module)+' · '+total.toLocaleString()+'</strong><span>已选 '+selected.size+'</span>'+button('compare','批量核对',selected.size?'':'disabled')+(move?button('move','调整分组',selected.size?'':'disabled'):'')+button('export',selected.size?'导出所选':'导出本页',rows.length?'':'disabled')+(selected.size?button('clear','取消选择'):'')+'</div><div class="xlFilters">'+filters+'</div><div class="xlScroll"><table><thead><tr><th>'+check(-1,rows.length&&rows.every(r=>selected.has(r.id)))+'</th>'+head+'<th>操作</th></tr></thead><tbody>'+lines+'</tbody></table>'+(!total?'<p>没有符合条件的记录，试试重置筛选。</p>':'')+'</div><div class="xlFoot">每页 <select aria-label="每页">'+opts([10,20,50,100],size)+'</select> 条　'+button('prev','上一页',page===1?'disabled':'')+'<input type=number min=1 max="'+max+'" aria-label="页码" value="'+page+'"> / '+max+button('next','下一页',page>=max?'disabled':'')+'</div></div>'
   if(inline){
     alignHeader()
     get('.xlHead [data-do=columns]').fields=available
     get('.xlFoot select').innerHTML=sizes.map(n=>'<option value="'+n+'" '+(n===prefs.size?'selected':'')+'>'+(n||'自动 · '+size)+'</option>').join('')
     const tools=get('.xlTools')
     tools.querySelector('strong').textContent='共 '+total.toLocaleString()+' 条'
     if(!selected.size)tools.querySelectorAll('span,[data-do=compare],[data-do=move]').forEach(el=>el.remove())
     if(prefs.size>=20)tools.insertAdjacentHTML('beforeend',button('prev','‹','aria-label="顶部上一页" '+(page===1?'disabled':''))+'<small>'+page+' / '+max+'</small>'+button('next','›','aria-label="顶部下一页" '+(page===max?'disabled':'')))
   }
   const box=get('[data-i="-1"]')
   box.indeterminate=!box.checked&&rows.some(r=>selected.has(r.id))
 }
 function change(e){
   const el=e.target
   if(pending)return
   ++serial
   if(el.classList.contains('density')){
     dialog.dataset.density=prefs.density=el.value
     prefs.save();resize();return
   }
   if(el.dataset.column){
     const set=hiddenColumns[tab]??=new Set()
     if(el.checked)set.delete(el.dataset.column);else set.add(el.dataset.column)
     prefs.save();paint();return
   }
   if(el.type==='checkbox'){
     hide()
     const list=el.dataset.i==='-1'?data.rows:[data.rows[+el.dataset.i]]
     for(const r of list)if(!el.checked)selected.delete(r.id);else if(selected.size<500)selected.set(r.id,r);else message('一次最多选择 500 条。')
     const top=get('.xlScroll').scrollTop;paint();get('.xlScroll').scrollTop=top;return
   }
   if(el.closest('section'))return
   if(el.type==='number')query.page=Math.min(+el.max,Math.max(1,Math.trunc(el.value)||1))
   else if(el.dataset.k){
     const k=el.dataset.k
     query[k]=el.value;query.page=1;selected.clear()
     for(const child of levels.slice(levels.indexOf(k)+1))if(child!=='state')delete query[child]
   }else if(el.tagName==='SELECT'){
     if(inline){prefs.size=+el.value;prefs.save();query.size=prefs.size||fit()}
     else query.size=+el.value
     query.page=1
   }
   else return
   load()
 }
 function side(title,html){
   const panel=get('section')
   panel.hidden=false;panel.innerHTML=button('hide','收起')+'<h2>'+title+'</h2>'+html
   panel.querySelector('button').focus();panel.scrollTop=0
 }
 function drill(r){
   const canReview=model.role==='reviewer'&&reviewCases().some(x=>x.ref===r.ref)
   side(title(r.module),Object.entries(columns).filter(([k])=>r[k]).map(([k,label])=>'<p>'+label+'<b>'+esc(r[k]||'—')+'</b></p>').join('')+
     (inline?(r.cluster?['fleet','queue','multi','scanCenter','deploy','clusters'].filter(m=>m!==r.module&&allowed(m)).map(m=>button('jump',title(m)+' →','data-m="'+m+'"')).join(''):'')+(r.target&&allowed(r.target)?button('jump','查看关联页面','data-m="'+r.target+'"'):''):(allowed(r.module)?button('gotoRow','进入业务页面 →'):'')+(r.cluster?button('related','查看同集群记录'):'')+button('reference','同编号记录'))+(canReview?button('review','打开独立复核'):''))
   get('section').row=r
 }
 async function batch(action){
   const id=++serial
   const list=selected.size?[...selected.values()]:data.rows
   const result=local()?{rows:list}:await api({module:query.module,ids:list.map(r=>r.id)})
   if(id!==serial)return
   if(action==='export'){
     const a=document.createElement('a')
     a.href=URL.createObjectURL(new Blob([JSON.stringify(result.rows,null,2)],{type:'application/json'}))
     a.download='portal-'+(query.module||'search')+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000);return
   }
   const info=result.rows.map(r=>'<p>'+esc(r.name)+' · '+esc(r.cluster||r.ref)+'<b>'+esc(r.state)+'　'+esc(r.detail)+'</b></p>').join('')
   if(action==='compare')return side('批量核对 · '+list.length,info)
   const db=await api(null,'group-review')
   if(id!==serial)return
   const last=db.history.at(-1)
   if(list.some(r=>(last.labels[r.ref]||'未分组')!==r.state))throw Error('分组已变化，请刷新。')
   side('调整共享分组 · '+list.length,info+'<label>目标分组 <input maxlength=24 list=xlGroups></label><datalist id=xlGroups>'+opts(last.groups||[])+'</datalist>'+button('preview','预览变更'))
   get('section').plan={db,list}
 }
 async function click(e){
   const b=e.target.closest('button')
   if(!b)return
   const {do:a,k,m,i}=b.dataset
   if(a==='close')return dialog.close()
   if(a==='hide'){++serial;return hide()}
   if(a==='reset'){back=[];return switchTo({...fresh(query.module),size:query.size})}
   if(a==='full')return toggleFull()
   if(a==='refresh')return refresh().then(ok=>message(ok===false?'请先结束选择或收起详情，再刷新。':'')).catch(e=>message(e.message))
   if(pending)return
   const panel=get('section'),r=panel.row
   try{
     if(a==='columns')return side('显示列',b.fields.filter(k=>k!=='name').map(k=>'<p><label><input type=checkbox data-column="'+k+'" '+(hiddenColumns[tab]?.has(k)?'':'checked')+'> '+columns[k]+'</label></p>').join(''))
     if(a==='module'){back=[];return switchTo(query.q?{...fresh(m),q:query.q}:memory[m]||fresh(m))}
     if(a==='back')return switchTo(back.pop())
     if(a==='detail'){++serial;return drill(data.rows[i])}
     if(a==='state'){query.state=query.state===b.dataset.v?'':b.dataset.v;query.page=1;selected.clear();return load()}
     if(a==='restore'){if(!inline)dialog.close();return restore()}
     if(a==='case')return openCase(reviewCases().findIndex(x=>x.ref===data.rows[i].ref))
     if(a==='jump')return jump(m,r.state==='任务失败'?{q:r.name,state:'Failed'}:r.cluster?{cluster:r.cluster}:['库存待更新','预算待设置'].includes(r.name)?{}:{q:r.name})
     if(a==='goto'||a==='gotoRow'){const row=a==='goto'?data.rows[i]:r;return jump(row.module,{ref:row.ref,...(row.cluster?{cluster:row.cluster}:{})})}
     if(a==='review'){if(!inline)dialog.close();else hide();return openCase(reviewCases().findIndex(x=>x.ref===r.ref))}
     if(a==='related'||a==='reference'){
       back.push({...query});return switchTo({...fresh(''),...(a==='related'?{cluster:r.cluster}:{ref:r.ref})})
     }
     if(a==='clear'){++serial;hide();selected.clear();return paint()}
     if(['compare','move','export'].includes(a))return await batch(a)
     if(a==='preview'){
       const {db,list}=panel.plan,dest=get('section input').value.trim()
       if(!dest||['未分组','全部'].includes(dest))throw Error('请填写有效分组名。')
       const diff=list.filter(x=>x.state!==dest)
       if(!diff.length)throw Error('所选成员已在此分组。')
       side('确认变更 · '+diff.length,diff.map(x=>'<p>'+esc(x.name)+'<b>'+esc(x.state)+' → '+esc(dest)+'</b></p>').join('')+'仅调整共享视图，保留 ACM 授权。'+button('commit','确认调整'))
       panel.cmd={op:'move',revision:db.revision,base:db.rows,changes:Object.fromEntries(diff.map(x=>[x.ref,dest]))};return
     }
     if(a==='commit'){
       b.disabled=true;const id=++serial
       await api(panel.cmd,'group-review')
       if(id===serial){selected.clear();await load();if(dialog?.isConnected)await request()}
       return
     }
     if(a==='sort'){query.desc=query.sort===k?!query.desc:false;query.sort=k;query.page=1}
     else {query.page+=a==='prev'?-1:1;if(inline&&dialog.getBoundingClientRect().top<0)dialog.scrollIntoView()}
     load()
   }catch(err){if(dialog?.isConnected)message(err.message)}
 }
 if(!inline)document.addEventListener('keydown',e=>{
   if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'&&!document.querySelector('dialog[open]')&&rolesOK()&&!$('console').hidden){e.preventDefault();open('',true)}
 })
 function holding(){return !!(dialog&&!dialog.hidden&&(selected.size||!get('section').hidden))}
 return {holding,refresh,reset,mount,embed,reopen,escape,resize}
 }
 const globalView=create()
 function reset(){
   globalView.reset();inlineView?.reset();history.length=0;lastTab=fullTab=null;destination=null
   for(const k of Object.keys(memories))delete memories[k]
   for(const k of Object.keys(hiddenColumns))delete hiddenColumns[k]
 }
 function mount(){
   globalView.mount()
   inlineView?.reset();inlineView=null
   if(!['engineer','reviewer'].includes(model.role))return
   const article=document.querySelector('#console main article')
   const dest=destination;destination=null
   const map={automation:'deploy',installState:'deploy',overview:model.role==='reviewer'?'inbox':'queue',groups:'fleet',snapshot:'fleet',quick:'platform',reports:'deploy',runs:'deploy'}
   const module=map[tab]||tab
   const start=dest?.inline?{...dest,jump:true}:{query:(memories[tab]?.module===module&&memories[tab])||{module,page:1,size:10,q:'',sort:'time',desc:true}}
   const host=document.createElement('div');host.className='listHost'
   const title=article.querySelector(':scope > .title')
   if(title)title.after(host);else article.prepend(host)
   const menu=document.querySelector('#console aside nav')
   if(menu){
     const toggle=document.createElement('button')
     toggle.className='mobileNav'
     toggle.textContent='☰　'+(menu.querySelector('.on')?.textContent||'菜单')+'　▾'
     toggle.setAttribute('aria-expanded','false')
     toggle.onclick=e=>{e.stopPropagation();toggle.setAttribute('aria-expanded',String(menu.classList.toggle('expanded')))}
     menu.before(toggle)
   }
   if(lastTab!==tab){viewMode=false;fullTab=null}
   lastTab=tab
   if(tab==="cloudPage"){host.remove();return}
   const isList=listFirst.has(tab),isVisual=visual.has(tab)
   if(['inbox','decisions','risks'].includes(tab)){
     const original=article.querySelector('.rvPanel')
     original?.querySelectorAll('.rvLine').forEach(el=>el.remove())
     if(tab==='decisions')original?.remove()
     else original?.querySelector('h2')?.remove()
   }
   const controls=document.createElement('div')
   const show=on=>{
     if(!on)fullTab=null
     if(isVisual&&on)previousScroll=scrollY
     viewMode=on
     host.hidden=!on
     article.classList.toggle('viewRecords',on&&!isList&&!isVisual)
     controls.querySelectorAll('button').forEach((b,i)=>b.setAttribute('aria-pressed',String(i===Number(on))))
     if(!on)return
     if(!inlineView){
       inlineView=create(true)
       inlineView.embed(host,start)
     }else{
       if(isVisual)host.classList.add('focusList')
       inlineView.resize()
     }
     if(isVisual){
       window.scrollTo(0,0)
       host.querySelector('[data-do=full]').textContent='退出全屏'
     }
   }
   if(isVisual){
     const b=document.createElement('button')
     b.className='pageToggle';b.textContent='关联记录'
     b.onclick=e=>{e.stopPropagation();show(true)}
     ;(title||document.querySelector('.xlLaunch')).append(b)
   }else if(!isList){
     controls.className='modeTabs'
     controls.innerHTML='<button>业务总览</button><button class="pageToggle">数据列表</button>'
     controls.onclick=e=>{e.stopPropagation();if(e.target.tagName==='BUTTON')show(e.target===controls.lastChild)}
     host.before(controls)
   }
   show(isList||!!dest?.inline||viewMode)

 }
 return {reset,mount,holding:()=>inlineView?.holding(),refresh:signal=>inlineView?.refresh(signal)}
})()
