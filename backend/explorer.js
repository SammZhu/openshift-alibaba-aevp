// The dialog survives page refreshes inside a session. Sign-out destroys all query state.
window.portalLists=(()=>{
 const names={deploy:'部署目标',capacity:'并发预留',management:'环境修复',performanceCenter:'性能采样',fleet:'集群分组',clusters:'注册身份',multi:'应用实例',jobs:'发布任务',queue:'任务审计',planning:'冻结计划',media:'介质库存',backups:'备份保管',reports:'发布计划',runs:'执行事件',scanCenter:'巡检记录',alertCenter:'监控告警',repository:'主动拉取',inbox:'复核请求',decisions:'审批历史',risks:'风险摘要',security:'本人登录'}
 const columns={name:'对象名称',type:'类型',cloud:'云域',region:'地域',cluster:'集群',namespace:'命名空间',app:'应用',state:'状态',time:'时间 UTC',ref:'关联编号',detail:'说明'}
 const levels=['cloud','region','cluster','namespace','app','state']
 let dialog,query,data,timer,serial=0,memory={},selected=new Map(),back=[],pending
 const get=s=>dialog.querySelector(s)
 const button=(a,t,extra='')=>'<button type="button" data-do="'+a+'" '+extra+'>'+t+'</button>'
 const opts=(values,current)=>values.map(x=>'<option '+(x===current?'selected':'')+'>'+esc(x)+'</option>').join('')
 const fresh=module=>({module,page:1,size:10,q:'',sort:'time',desc:true})
 const rolesOK=()=>['engineer','reviewer'].includes(model?.role)
 const title=m=>names[m]||'全部数据'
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
 function open(module,focus=false){
   if(!dialog){
     dialog=document.createElement('dialog')
     dialog.className='xl'
     dialog.setAttribute('aria-label','全局搜索与数据列表')
     document.body.append(dialog)
     dialog.innerHTML='<div class="xlHead"><strong>数据列表</strong><span>'+esc(model.account)+'　/　'+esc(roles[model.role])+'</span><input type=search maxlength=128 placeholder="搜索名称、集群、编号或状态" aria-label="检索">'+button('refresh','刷新')+button('reset','重置')+button('close','关闭')+'</div><div class="xlMsg" role=status></div><div class="xlBody"></div><section class="xlSide" hidden></section>'
     dialog.onclick=click
     dialog.onchange=change
     dialog.oninput=e=>{
       if(e.target.type!=='search')return
       query.q=e.target.value;query.page=1;clearFilters();selected.clear()
       clearTimeout(timer);++serial;hide();pending=true;message('等待检索…');timer=setTimeout(load,280)
     }
     dialog.oncancel=e=>{if(!get('section').hidden){e.preventDefault();hide()}}
     const current=dialog;dialog.onclose=()=>{if(dialog===current&&!current.open){clearTimeout(timer);++serial;selected.clear();back=[]}}
   }
   if(!dialog.open)dialog.showModal()
   switchTo(memory[module]||fresh(module))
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
     const result=await api(query)
     if(id!==serial)return
     data=result;query.page=data.page;memory[query.module]={...query}
     message('');pending=false;paint()
   }catch(e){if(id===serial){message(e.message);get('.xlBody').innerHTML=''}}
 }
 function paint(){
   const {rows,total,options,counts}=data,{page,size,module}=query
   const max=Math.max(1,Math.ceil(total/size))
   const all=Object.values(counts).reduce((a,b)=>a+b,0)
   const nav=Object.entries({'':all,...counts}).map(([m,n])=>button('module',title(m)+'<small>'+n+'</small>','data-m="'+m+'" aria-pressed="'+(module===m)+'"')).join('')
   const filters=levels.map(k=>'<select data-k="'+k+'" aria-label="'+columns[k]+'" '+(!options[k].length&&!query[k]?'disabled':'')+'><option value="">全部'+columns[k]+'</option>'+opts([...new Set([...options[k],...(query[k]?[query[k]]:[])])],query[k])+'</select>').join('')
   const fields=['name','type','cloud','cluster','state','time']
   const head=fields.map(k=>'<th>'+button('sort',columns[k]+(query.sort===k?(query.desc?' ↓':' ↑'):' ↕'),'data-k="'+k+'"')+'</th>').join('')
   const check=(i,yes)=>'<input type=checkbox aria-label="'+(i<0?'选择本页':'选择第'+(i+1)+'行')+'" data-i="'+i+'" '+(yes?'checked':'')+'>'
   const lines=rows.map((r,i)=>'<tr><td>'+check(i,selected.has(r.id))+'</td><td>'+button('detail',esc(r.name),'data-i="'+i+'"')+'<small>'+esc(r.ref)+'</small></td><td>'+esc(r.type)+'</td><td>'+esc(r.cloud||'—')+'</td><td>'+esc(r.cluster||'—')+'</td><td><span class="'+(/Failed|离线|未就绪/.test(r.state)?'bad':'ok')+'">'+esc(r.state)+'</span></td><td>'+esc(r.time||'—')+'</td></tr>').join('')
   const move=module==='fleet'&&model.role==='engineer'
   get('.xlBody').innerHTML='<div class="xlNav">'+nav+'</div><div class="xlMain"><div class="xlTools">'+(back.length?button('back','← 返回'):'')+'<strong>'+title(module)+' · '+total.toLocaleString()+'</strong><span>已选 '+selected.size+'</span>'+button('compare','批量核对',selected.size?'':'disabled')+(move?button('move','调整分组',selected.size?'':'disabled'):'')+button('export',selected.size?'导出所选':'导出本页',rows.length?'':'disabled')+(selected.size?button('clear','取消选择'):'')+'</div><div class="xlFilters">'+filters+'</div><div class="xlScroll"><table><thead><tr><th>'+check(-1,rows.length&&rows.every(r=>selected.has(r.id)))+'</th>'+head+'</tr></thead><tbody>'+lines+'</tbody></table>'+(!total?'<p>没有符合条件的记录，试试重置筛选。</p>':'')+'</div><div class="xlFoot">每页 <select aria-label="每页">'+opts([10,20,50,100],size)+'</select> 条　'+button('prev','上一页',page===1?'disabled':'')+'<input type=number min=1 max="'+max+'" aria-label="页码" value="'+page+'"> / '+max+button('next','下一页',page>=max?'disabled':'')+'</div></div>'
   const box=get('[data-i="-1"]')
   box.indeterminate=!box.checked&&rows.some(r=>selected.has(r.id))
 }
 function change(e){
   const el=e.target
   if(pending)return
   ++serial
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
     for(const child of levels.slice(levels.indexOf(k)+1))delete query[child]
   }else if(el.tagName==='SELECT'){query.size=+el.value;query.page=1}
   else return
   load()
 }
 function side(title,html){
   const panel=get('section')
   panel.hidden=false;panel.innerHTML=button('hide','收起')+'<h2>'+title+'</h2>'+html
   panel.querySelector('button').focus()
 }
 function drill(r){
   const canReview=model.role==='reviewer'&&reviewCases().some(x=>x.ref===r.ref)
   side(title(r.module),Object.entries(columns).map(([k,label])=>'<p>'+label+'<b>'+esc(r[k]||'—')+'</b></p>').join('')+
     (r.cluster?button('related','查看同集群记录'):'')+button('reference','同编号记录')+(canReview?button('review','打开独立复核'):''))
   get('section').row=r
 }
 async function batch(action){
   const id=++serial
   const list=selected.size?[...selected.values()]:data.rows
   const result=await api({module:query.module,ids:list.map(r=>r.id)})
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
   if(a==='reset'){back=[];return switchTo(fresh(query.module))}
   if(a==='refresh'){selected.clear();return load()}
   if(pending)return
   const panel=get('section'),r=panel.row
   try{
     if(a==='module'){back=[];return switchTo(query.q?{...fresh(m),q:query.q}:memory[m]||fresh(m))}
     if(a==='back')return switchTo(back.pop())
     if(a==='detail'){++serial;return drill(data.rows[i])}
     if(a==='review'){dialog.close();return openCase(reviewCases().findIndex(x=>x.ref===r.ref))}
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
       if(id===serial){selected.clear();await load();if(dialog?.open)await request()}
       return
     }
     if(a==='sort'){query.desc=query.sort===k?!query.desc:false;query.sort=k;query.page=1}
     else query.page+=a==='prev'?-1:1
     load()
   }catch(err){if(dialog?.open)message(err.message)}
 }
 document.addEventListener('keydown',e=>{
   if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'&&!document.querySelector('dialog[open]')&&rolesOK()&&!$('console').hidden){e.preventDefault();open('',true)}
 })
 return {reset,mount}
})()
