// The dialog survives page refreshes inside a session. Sign-out destroys all query state.
window.portalLists=(()=>{
 const history=[]
 const memories={}
 const visited=new Set()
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
   return {tab,inline,query:{...query},top:get('.xlScroll')?.scrollTop||0,y:scrollY,chosen:[...selected]}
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
       get('.xlHead strong').textContent=title(module)
       get('.xlHead span').remove()
       get('.xlHead').insertAdjacentHTML('beforeend',button('columns','显示列'))
       get('[data-do=close]').remove()
       get('input').placeholder='检索当前列表'
     }
     dialog.onclick=e=>{e.stopPropagation();click(e)}
     dialog.onchange=change
     dialog.onkeydown=e=>{if(inline&&e.key==='Escape')hide()}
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
   const lines=rows.map((r,i)=>'<tr '+(query.ref===r.ref?'class="xlMatch"':'')+'><td>'+check(i,selected.has(r.id))+'</td>'+fields.map(k=>'<td>'+cell(r,i,k)+'</td>').join('')+'<td>'+(inline&&module==='inbox'?button('case','复核 →','data-case="'+r.index+'" data-i="'+i+'"'):!inline&&allowed(r.module)?button('goto','进入页面 →','data-i="'+i+'"'):button('detail','详情 →','data-i="'+i+'"'))+'</td></tr>').join('')
   const cards=inline?'<div class="xlStats">'+[['',Object.values(data.states).reduce((a,b)=>a+b,0)],...Object.entries(data.states)].map(([k,n])=>button('state','<span>'+esc(k||'全部记录')+'</span><b>'+n.toLocaleString()+'</b>','aria-pressed="'+((query.state||'')===k)+'" data-v="'+esc(k)+'"')).join('')+'</div>':''
   const move=module==='fleet'&&model.role==='engineer'
   get('.xlBody').innerHTML=(inline?'':'<div class="xlNav">'+nav+'</div>')+'<div class="xlMain">'+cards+'<div class="xlTools">'+(history.length?button('restore','← 返回上页'):'')+(back.length?button('back','← 返回'):'')+'<strong>'+title(module)+' · '+total.toLocaleString()+'</strong><span>已选 '+selected.size+'</span>'+button('compare','批量核对',selected.size?'':'disabled')+(move?button('move','调整分组',selected.size?'':'disabled'):'')+button('export',selected.size?'导出所选':'导出本页',rows.length?'':'disabled')+(selected.size?button('clear','取消选择'):'')+'</div><div class="xlFilters">'+filters+'</div><div class="xlScroll"><table><thead><tr><th>'+check(-1,rows.length&&rows.every(r=>selected.has(r.id)))+'</th>'+head+'<th>操作</th></tr></thead><tbody>'+lines+'</tbody></table>'+(!total?'<p>没有符合条件的记录，试试重置筛选。</p>':'')+'</div><div class="xlFoot">每页 <select aria-label="每页">'+opts([10,20,50,100],size)+'</select> 条　'+button('prev','上一页',page===1?'disabled':'')+'<input type=number min=1 max="'+max+'" aria-label="页码" value="'+page+'"> / '+max+button('next','下一页',page>=max?'disabled':'')+'</div></div>'
   if(inline)get('.xlHead [data-do=columns]').fields=available
   const box=get('[data-i="-1"]')
   box.indeterminate=!box.checked&&rows.some(r=>selected.has(r.id))
 }
 function change(e){
   const el=e.target
   if(pending)return
   ++serial
   if(el.dataset.column){
     const set=hiddenColumns[tab]??=new Set()
     if(el.checked)set.delete(el.dataset.column);else set.add(el.dataset.column)
     paint();return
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
   }else if(el.tagName==='SELECT'){query.size=+el.value;query.page=1}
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
   if(a==='reset'){if(inline)delete hiddenColumns[tab];back=[];return switchTo(fresh(query.module))}
   if(a==='refresh'){selected.clear();return load()}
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
     else query.page+=a==='prev'?-1:1
     load()
   }catch(err){if(dialog?.isConnected)message(err.message)}
 }
 if(!inline)document.addEventListener('keydown',e=>{
   if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'&&!document.querySelector('dialog[open]')&&rolesOK()&&!$('console').hidden){e.preventDefault();open('',true)}
 })
 return {reset,mount,embed,reopen}
 }
 const globalView=create()
 function reset(){
   globalView.reset();inlineView?.reset();history.length=0;visited.clear();destination=null
   for(const k of Object.keys(memories))delete memories[k]
   for(const k of Object.keys(hiddenColumns))delete hiddenColumns[k]
 }
 function mount(){
   globalView.mount()
   inlineView?.reset()
   if(!['engineer','reviewer'].includes(model.role))return
   const article=document.querySelector('#console main article')
   const dest=destination;destination=null
   const map={overview:model.role==='reviewer'?'inbox':'queue',groups:'fleet',snapshot:'fleet',quick:'platform',reports:'deploy',runs:'deploy'}
   const module=map[tab]||tab
   const start=dest?.inline?{...dest,jump:true}:{query:(memories[tab]?.module===module&&memories[tab])||{module,page:1,size:10,q:'',sort:'time',desc:true}}
   const host=document.createElement('div')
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
   const primary=['queue','groups','clusters','multi','jobs','runs','inbox','decisions','risks','scanCenter','media','backups','planning','management','platform','capacity']
   if(['inbox','decisions','risks'].includes(tab)){
     const original=article.querySelector('.rvPanel')
     original?.querySelectorAll('.rvLine').forEach(el=>el.remove())
     if(tab==='decisions')original?.remove()
     else original?.querySelector('h2')?.remove()
   }
   const show=()=>{
     visited.add(tab)
     inlineView=create(true)
     inlineView.embed(host,start)
   }
   if(primary.includes(tab)||dest?.inline||visited.has(tab))show()
   else {
     host.innerHTML='<button class="pageToggle">展开关联记录 ↓</button>'
     host.firstChild.onclick=e=>{e.stopPropagation();show()}
   }
 }
 return {reset,mount}
})()
