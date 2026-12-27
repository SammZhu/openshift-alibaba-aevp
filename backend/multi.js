let mvReplica=false, mvTab=0, mvKey='', mvOwner=''
const mvNames=['public-lab','apsara-lab']
const mvBtn=(op,text,arg='',primary=false,off=false)=>'<button data-mv="'+op+'" data-arg="'+esc(arg)+'" '+(off?'disabled':'')+' class="'+(primary?'primary':'')+'">'+esc(text)+'</button>'
const mvAllowed=k=>model.role==='engineer'||model.role==='maintainer'&&k==='storefront/public-lab'
const mvPlan=()=>model.multi.plans.at(-1)
const mvPending=()=>['待复核','已批准'].includes(mvPlan()?.state)
const mvField=(id,label,value='')=>'<label>'+label+'<input id="mv-'+id+'" value="'+esc(value)+'"></label>'
const mvSelect=(id,list)=>'<select id="mv-'+id+'">'+list.map(x=>'<option>'+x+'</option>').join('')+'</select>'
function multi(){
 const d=model.multi,cs=Object.values(d.cells),p=mvPlan()
 if(mvOwner!==model.account+model.role){mvTab=0;mvKey='';mvOwner=model.account+model.role}
 if(mvReplica)return '<div class="space"><button data-replica="back">← 返回交付矩阵</button><b>storefront / 副本与发布</b></div><p>副本配置沿用原 storefront Git 与 Local 发布记录，版本交付历史保留在矩阵。</p>'+repository()
 const count=Object.values(d.checks).filter(x=>x.accepted).length
 if(mvTab===2){
   queueMicrotask(()=>mountAcceptance(d))
   return verifierTools()+'<div class="mv"><div class="row">'+['交付矩阵','批量发布','交付验收','集成与授权'].map((s,i)=>mvBtn('tab',s,i,i===2)).join('')+'</div><div id="delivery-review"></div></div>'
 }
 return '<div class="mv"><div class="space"><p>测试环境 · 独立本地 Git '+d.head.slice(0,12)+' · 离线模拟</p>'+
 (model.role==='engineer'?mvBtn('register','＋ 注册应用','',true,mvPending()):'')+'</div><div class="mvhero">'+
 ['注册应用','目标集群','交付实例','模拟通过','需处理'].map((x,i)=>'<div>'+x+'<strong>'+[Object.keys(d.apps).length,2,cs.length,count+' / '+cs.length,cs.length-count][i]+'</strong></div>').join('')+'</div>'+
 '<div class="row">'+['交付矩阵','批量发布','交付验收','集成与授权'].map((s,i)=>mvBtn('tab',s,i,mvTab===i)).join('')+'</div>'+
 (mvKey?mvDetail(d):'')+[mvMatrix,mvBatch,mvReport,mvIntegration][mvTab](d,p)+'</div>'
}
function mvMatrix(d){
 const rows=Object.entries(d.apps)
 return '<div class="mvgrid"><section class="panel"><div class="space"><h2>应用 × 集群</h2>'+mvBtn('tab','查看发布计划 →',1,true)+'</div><div class="mvscroll"><table><tr><th>应用 / Namespace</th><th>公有云 · public-lab</th><th>专有云 · apsara-lab</th></tr>'+
 rows.map(([n,a])=>'<tr><td><b>'+(n==='storefront'?'<button data-replica="open">storefront · 副本管理</button>':n)+'</b><small>'+a.namespace+' · '+a.origin+'</small></td>'+mvNames.map(t=>{
 const k=n+'/'+t,c=d.cells[k],x=d.checks[k]
 return '<td>'+(c?'<button data-mv="detail" data-arg="'+k+'" class="mvcell '+(x.accepted?'pass':'issue')+'">v'+c.v+'　'+(!c.online?'未知':!c.ready?'健康异常':c.v!==c.live?'配置漂移':x.accepted?'✓ 健康':'依赖异常')+'<small>'+a.provider+' · '+(a.provider==='Local'?'独立执行':c.auto?'自动':'手动')+'</small></button>':'— 未选择')+'</td>'
 }).join('')+'</tr>').join('')+'</table></div><p>点击版本可查看版本差异、策略与恢复操作。</p></section><section class="panel"><h2>依赖顺序 · 专有云</h2>'+
 [...new Set(rows.map(([,a])=>a.wave))].map(w=>'<div class="mvwave">阶段 '+w+'<br>'+rows.filter(([n,a])=>a.wave===w&&d.cells[n+'/apsara-lab']).map(([n])=>n+(d.checks[n+'/apsara-lab'].accepted?' ✓':' ⚠')).join('　')+'</div>').join('')+
 '<div class="note">仅暂停失败目标的下游。其他目标可继续推进。</div>'+mvBtn('detail','打开 inventory · 专有云','inventory/apsara-lab')+'</section></div>'
}
function mvDetail(d){
 const k=mvKey,c=d.cells[k],edit=model.role==='engineer'&&!mvPending(),close=mvBtn('close','关闭')
 if(k==='+')return '<section class="panel"><div class="space"><h2>注册应用</h2>'+close+'</div><div class="row">'+mvField('name','应用名')+mvField('namespace','Namespace','retail-demo')+mvField('url','Git 仓库（不含凭据）','https://git.example.test/'+model.account+'/catalog')+mvField('branch','分支','main')+'</div><div class="row">'+mvSelect('fmt',['Kustomize','Helm','YAML'])+mvSelect('provider',['Argo CD','Local'])+mvSelect('origin',['Direct','ACM'])+'</div><b>目标 · ACM 使用模拟候选集</b><div class="row">'+mvNames.map((n,i)=>'<label><input type="checkbox" name="mvtarget" value="'+n+'" '+(i?'':'checked')+'>'+n+'</label>').join('')+'</div>同集群依赖<div class="row">'+Object.keys(d.apps).map(n=>'<label><input type="checkbox" name="mvdep" value="'+n+'">'+n+'</label>').join('')+'</div>'+mvBtn('save','注册模拟基线 v1.0.0','',true)+'</section>'
 if(!c)return ''
 const a=d.apps[c.app],x=d.checks[k]
 return '<section class="panel"><div class="space"><h2>'+k+'</h2>'+(c.app==='storefront'?'<button data-replica="'+c.target+'">副本与发布</button>':'')+close+'</div><p>'+a.namespace+' · '+a.fmt+' · '+a.provider+' · '+(a.origin==='ACM'?'ACM PlacementDecision 模拟候选':a.origin)+' · 依赖 '+(a.deps.join('、')||'无')+'</p>'+
 (edit?'<div class="row">'+mvField('url','应用级 Git 来源',a.url)+mvField('branch','分支',a.branch)+mvBtn('source','保存应用配置')+'</div>':'<p>'+esc(a.url)+' @ '+esc(a.branch)+'</p>')+
 '<code>apps/'+c.app+'/overlays/'+c.target+'/desired.json</code><div class="note">Git '+c.v+' → 模拟配置 '+(c.online?c.live:'未知')+' · '+x.sync+' / '+x.health+' · '+c.build+'</div>'+
 (mvAllowed(k)?'<div class="row">'+Object.entries({auto:'自动同步 '+(c.auto?'开':'关'),heal:'自愈 '+(c.heal?'开':'关'),drift:'制造漂移',sync:'手动同步',ready:c.ready?'镜像故障':'恢复镜像',online:c.online?'模拟失联':'重新连接'}).map(([op,s])=>mvBtn('fault',s,op,false,!c.online&&op!=='online'||op==='heal'&&!c.auto||op==='auto'&&a.provider==='Local')).join('')+mvBtn('restore','回退上一版','',false,!c.history.length||mvPending())+'</div>':'只读')+'</section>'
}
function mvBatch(d,p){
 if(!mvPending())return '<section class="panel"><h2>新建批量发布</h2><p>只选择本次变更的目标。版本格式 x.y.z。</p>'+Object.entries(d.cells).map(([k,c])=>'<div class="space mvline"><label><input type="checkbox" name="mvchange" value="'+k+'" '+(mvAllowed(k)?'':'disabled')+'>'+k+' · 阶段 '+d.apps[c.app].wave+'</label><div>v'+c.v+' → <input id="version-'+k+'" value="'+c.v.split('.').map((n,i)=>i===2?Number(n)+1:n).join('.')+'" '+(mvAllowed(k)?'':'disabled')+'></div></div>').join('')+
 (Object.keys(d.cells).some(mvAllowed)?'<div class="row">'+mvBtn('all','全选可发布目标')+mvBtn('submit','模拟构建并送审','',true)+'</div>':'当前身份仅可查看')+'</section>'
 return '<section class="panel"><h2>B'+p.id+' · '+p.state+'</h2><p>'+(p.rollback?'单目标回退':'模拟 PipelineRun · 构建检查通过')+' · 已冻结目标及版本</p>'+Object.entries(p.items).map(([k,x])=>'<div class="space mvline">'+mvBtn('detail',k,k)+'<span>阶段 '+x.source.wave+' · '+x.old+' → '+x.version+'<small>'+esc(x.source.url)+' @ '+esc(x.source.branch)+'</small></span>'+badge(x.status,x.status==='通过')+'</div>').join('')+'<div class="row">'+(p.state==='待复核'?model.role==='reviewer'?mvBtn('approve','批准计划','',true)+mvBtn('reject','驳回'):'等待复核员审批':Object.keys(p.items).every(mvAllowed)?mvBtn('advance','推进下一阶段 / 重试','',true):'等待工程师推进')+'</div></section>'
}
function mvReport(d){
 return '<section class="panel"><div class="space"><h2>当前模拟快照 · NOT_TESTED</h2>'+mvBtn('export','导出模拟报告','',true)+'</div>'+Object.entries(d.checks).map(([k,x])=>'<div class="space mvline">'+mvBtn('detail',k,k)+'<span>v'+d.cells[k].v+' · '+x.sync+' / '+x.health+'</span>'+badge(x.accepted?'模拟通过':'待处理',x.accepted)+'</div>').join('')+'<h3>最近批次</h3>'+d.plans.slice().reverse().map(p=>'<details><summary>B'+p.id+' · '+p.state+'</summary>'+Object.entries(p.items).map(([k,x])=>'<p>'+k+' · '+x.old+' → '+x.version+' · '+x.status+'</p>').join('')+'</details>').join('')+'<h3>操作记录</h3>'+d.events.map(([t,r,o,s])=>'<p>'+new Date(t*1000).toLocaleString()+' · '+roles[r]+' · '+esc(o+' '+s)+'</p>').join('')+'</section>'
}
function mvIntegration(){return '<section class="panel"><h2>集成边界 · 仅离线演练</h2><p>ACM PlacementDecision 提供模拟候选集，Direct 显式选择。ACM 合规未验证。</p><p>OpenShift Pipelines · PipelineRun 仅模拟构建。Git 配置在项目本地保存，不访问来源 URL。</p><p>Argo CD · Application 同步和健康分别模拟，Local 单独执行。无真实控制器。</p><p>工程师注册、送审与执行。复核员批准或驳回。应用维护员仅操作 storefront / public-lab。观察员只读。</p></section>'}
async function multiClick(b){
 const op=b.dataset.mv,arg=b.dataset.arg,d=model.multi,k=mvKey
 if(['tab','close','register','detail'].includes(op)){
   if(op==='tab')mvTab=Number(arg)
   mvKey=op==='register'?'+':op==='detail'?arg:''
   render();document.querySelector('.mv').scrollIntoView({block:'start'});return
 }
 if(op==='all'){document.querySelectorAll('[name=mvchange]:enabled').forEach(e=>e.checked=true);return}
 if(op==='export'){
   const a=document.createElement('a')
   a.href=URL.createObjectURL(new Blob([JSON.stringify(d,(k,v)=>['owner','reviewer'].includes(k)?undefined:v,2)],{type:'application/json'}))
   a.download=d.project+'-delivery-v2-'+d.revision+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);return
 }
 const values=name=>Array.from(document.querySelectorAll('[name='+name+']:checked'),e=>e.value)
 const fields=s=>Object.fromEntries(s.split(' ').map(n=>[n,$('mv-'+n).value.trim()]))
 let data={op,revision:d.revision}
 if(op==='save')Object.assign(data,{op:'register',targets:values('mvtarget'),deps:values('mvdep')},fields('name namespace url branch fmt provider origin'))
 if(op==='source')Object.assign(data,{name:d.cells[k].app},fields('url branch'))
 if(op==='fault')Object.assign(data,{key:k,action:arg})
 if(op==='submit'||op==='restore'){
   const changes=op==='restore'?{[k]:'restore'}:Object.fromEntries(values('mvchange').map(n=>[n,$('version-'+n).value]))
   if(!Object.keys(changes).length)return notify('请选择目标')
   Object.assign(data,{op:'propose',changes})
 }
 await request('multi',data)
 if(model?.multi.revision!==d.revision+1)return
 if(op!=='fault'&&op!=='source')mvKey=''
 if(data.op==='propose')mvTab=1
 if(['已完成','已驳回'].includes(mvPlan()?.state)&&['advance','reject'].includes(op))mvTab=2
 render()
}

// REVIEW-BEGIN
const reviewStyle=`
*{box-sizing:border-box}:host{display:block;margin:0;background:#f2f5fa;color:#162e48;font:14px/1.55 -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif}header{background:#102841;color:white}header>div,main{max-width:1440px;padding:0 3.3%;margin:auto}header>div,.row,.tabs,.filters,.stats{display:flex;align-items:center;gap:10px}header>div{height:56px}header b{letter-spacing:2px;font-size:19px}header span{color:#c7d7e7}header label{color:#f7d492}h1,h2,h3,p{margin:0}h1{font-size:26px}h2{font-size:17px}h3{font-size:15px}.heading{padding:20px 0 15px}.push{margin-left:auto}small,.muted,summary{color:#597089;font-size:13px}button{cursor:pointer;font:inherit;font-weight:550;background:#fff;color:#274764;border:1px solid #cbd7e5;border-radius:7px;padding:7px 12px}button:hover{background:#eef5ff}button:focus-visible{outline:3px solid #66a8ff}.blue,.blue:hover{background:#155bcc;color:white;border-color:#155bcc}.badge{display:inline-block;padding:4px 9px;border-radius:6px;background:#e2f6ef;color:#007459;font-weight:600}.banner{border-radius:10px;padding:12px 16px;background:#e1f5ef;color:#006b57}.history{background:#fff0d8;color:#8d4908}.stats{margin:14px 0;gap:0}.stats,section,aside,dialog{background:white;border:1px solid #dbe4ef;border-radius:13px;box-shadow:0 2px 4px #203c6504}.stats button{flex:1;text-align:left;border:none;border-radius:0;background:none;margin:14px 0;padding:0 20px;border-right:1px solid #e1e8f1}.stats button:last-child{border:none}.stats strong{display:block;font-size:25px;line-height:1.35}.stats button:hover strong{color:#135bcc}.layout{display:grid;grid-template-columns:310px minmax(0,1fr);gap:16px}aside,section{padding:18px;min-width:0}aside{align-self:start}section+section{margin-top:14px}.events{margin:12px -6px}.events button{display:block;position:relative;text-align:left;width:100%;border:0;padding:9px 6px 9px 28px;background:transparent}.events button:before{content:"";position:absolute;left:9px;top:18px;width:8px;height:8px;border-radius:50%;background:#0a9981}.events button.inc:before{background:#e16d34}.events button:hover,.events .on{background:#eaf3ff;color:#1255b9;box-shadow:inset 3px 0 #1667dc}.events small{display:block;font-size:12px;font-weight:400;font-variant-numeric:tabular-nums}.track{display:flex;gap:6px;margin:15px 0}.track button{flex:1;border:none;padding:4px;background:#dce5f0}.track .past{background:#88b9f6}.track .selected{background:#155bcc;outline:2px solid #bedaff;outline-offset:2px}.graph{display:grid;grid-template-columns:1fr 2.35fr;gap:10px;margin-top:12px}.zone{background:#f6f9fd;border:1px solid #e1e8f1;border-radius:10px;padding:10px}.zone small{margin-left:7px}.map{position:relative;height:168px;margin-top:5px}.map svg{position:absolute;width:100%;height:100%}.node{position:absolute;transform:translate(-50%,-50%);border:1px solid #9cdace;background:#e6f7f2;color:#006952;padding:6px 2px;font-size:13px;white-space:nowrap}.node.chosen{outline:2px solid currentColor;outline-offset:2px}.bad{color:#b32d24!important}.node.bad{background:#ffebe8;border-color:#f7a59c}.warn{color:#985004!important}.node.warn{background:#fff1da;border-color:#eec281}.ok{color:#007960}.why{background:#edf4ff;border-radius:8px;padding:10px 13px;margin-top:10px;color:#274a78;overflow-wrap:anywhere}.why.alert{background:#fff3ec;color:#873614}.metrics{display:grid;grid-template-columns:1fr 1fr;gap:10px;padding:12px 0}.metrics b{display:block;font-size:17px}.filters{gap:5px;flex-wrap:wrap;margin:12px 0}.filters button,.compact{font-size:13px;padding:5px 10px}.filters .on{color:#1055bc;border-color:#a4c9ff;background:#e7f1ff}.scroll{overflow:auto}table{width:100%;text-align:left;border-collapse:collapse;white-space:nowrap;font-size:13px}th,td{padding:9px 7px;border-bottom:1px solid #e0e7ef}th{color:#516987;background:#f4f7fb;font-weight:500}details{margin-top:12px;overflow-wrap:anywhere}summary{cursor:pointer}dialog{width:min(600px,94%);padding:24px;color:inherit}dialog::backdrop{background:#10284188}dialog p{margin:14px 0}code{overflow-wrap:anywhere}footer{padding:18px 0 30px}.row{flex-wrap:wrap}.metrics+small{font-size:12px}#result{white-space:pre-line}input{max-width:100%}
@media(max-width:1280px){.layout{grid-template-columns:1fr}.events{display:grid;grid-template-columns:1fr 1fr}aside{order:2}.stats{flex-wrap:wrap}.stats button{min-width:115px;padding:0 10px}.graph{grid-template-columns:1fr}.zone:first-child .map{max-width:310px;margin:auto}header span{display:none}.node{font-size:12px}.zone{padding:6px}.events button{font-size:13px}section{padding:10px}.map{height:180px}}

.map2{display:grid;gap:8px;max-height:390px;overflow:auto;padding:4px}.svc{white-space:normal;overflow-wrap:anywhere;font-size:13px;padding:6px;min-width:0;background:#e4f7ef;border-color:#99d8bb;color:#006850}.svc.bad{background:#ffebe8;border-color:#e79080}.svc.warn{background:#fff3d9;border-color:#d8ac68}.svc.chosen{outline:2px solid currentColor}.edge{display:block;font-size:12px}.scrollbox{max-height:510px;overflow:auto}.stats button{padding:0 10px}.graph{grid-template-columns:repeat(auto-fit,minmax(min(100%,305px),1fr))}.events button{overflow-wrap:anywhere}.row{flex-wrap:wrap}.track{overflow:auto}.track button{min-width:16px}select{font:inherit;border:1px solid #cbd7e5;border-radius:6px;padding:7px}section{min-width:0}.wrap{min-width:0}.layout{align-items:start}code{word-break:break-all}
`
function showReview(root,report){
 const {frames:F,batch}=report,last=F.at(-1)
 const names=['全部实例','本批目标','版本差异','自身异常','依赖受阻','全部需处理']
 const E=v=>String(v??'未知').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
 const B=(a,n,label,c='')=>`<button data-a="${a}" data-n="${E(n)}" class="${c}">${E(label)}</button>`
 let i=F.length-1,filter=0,sel='',timer
 const scene=F.findIndex(f=>f.event[2]==='advance'&&Object.values(f.checks).some(x=>!x.accepted))
 const fault=scene<0?F.findIndex(f=>Object.values(f.checks).some(x=>!x.accepted)):scene
 const duration=(a,b)=>{
   if(!a||!b)return '—'
   const s=b.event[0]-a.event[0]
   return s<0?'—':(s>=60?Math.floor(s/60)+' 分 ':'')+s%60+' 秒'
 }
 const start=F.findIndex(x=>x.title==='注入镜像故障'||x.title==='模拟失联')
 const broken=F[start],recovered=broken&&F.find((x,n)=>n>start&&Object.values(x.checks).every(c=>c.accepted))
 const end=last.state==='已完成'?last:null
 const metrics=[['审批等待',F[0],F.find(x=>['approve','reject'].includes(x.event[2]))],['首故障至全健康',broken,recovered],['恢复后至完成',recovered,end],['送审至完成',F[0],end]]
 const role={engineer:'工程师',maintainer:'应用维护员',reviewer:'复核员'}
 function title(x){
   if(x.event[2]==='advance'){
     if(x.state==='已完成')return '发布完成 · '+Object.keys(x.items).length+' 项通过'
     if(Object.values(x.items).some(v=>v[4]==='健康异常'))return '发布遇到异常 · 下游检查'
     const prev=F[F.indexOf(x)-1]
     const passed=Object.keys(x.items).filter(k=>x.items[k][4]==='通过'&&prev?.items[k]?.[4]!=='通过')
     if(passed.length===1)return passed[0].split('/')[0]+' 升级至 '+x.items[passed[0]][1]
     if(passed.length)return '推进发布 · 新增 '+passed.length+' 项通过'
   }
   return x.title
 }
 function draw(){
  const f=F[i],C=f.checks,keys=Object.keys(C),items=f.items,done=Object.values(items).filter(x=>x[4]==='通过').length
  const own=k=>C[k].health!=='Healthy'
  const groups=[keys,Object.keys(items),f.diff,keys.filter(own),keys.filter(k=>C[k].dependencies.some(a=>!C[a].accepted)),keys.filter(k=>!C[k].accepted)]
  const count=groups.map(g=>g.length)
  const status=k=>own(k)?(C[k].health==='Unknown'?'失联':'自身异常'):groups[4].includes(k)?'依赖受阻':C[k].accepted?'健康':'配置漂移'
  const color=k=>own(k)?'bad':C[k].accepted?'ok':'warn'
  const current=sel||groups[3][0]||groups[5][0]
  const path=new Set()
  function visit(k){if(path.has(k))return;path.add(k);C[k].dependencies.forEach(visit)}
  if(current)visit(current)
  function cause(k){
   const a=C[k].dependencies.find(n=>!C[n].accepted)
   return a&&!own(k)?cause(a)+' → '+k.split('/')[0]:k.split('/')[0]
  }
  const zone=t=>{
   const list=keys.filter(k=>k.endsWith('/'+t)),waves={}
   function level(k){return waves[k]??(waves[k]=1+Math.max(0,...C[k].dependencies.map(level)))}
   list.forEach(level)
   return '<div class="zone"><b>'+E(t==='public-lab'?'公有云':'专有云')+'</b>　'+E(t)+
     '<div class="map2">'+Array.from(new Set(Object.values(waves))).sort((a,b)=>a-b).map(l=>
       '<small>阶段 '+l+'</small><div style="display:grid;gap:7px;grid-template-columns:repeat(auto-fit,minmax(130px,1fr))">'+list.filter(k=>level(k)===l).map(k=>
         '<button data-a="node" data-n="'+E(k)+'" class="svc '+color(k)+(path.has(k)?' chosen':'')+'">'+E(k.split('/')[0])+' · '+status(k)+
         (C[k].dependencies.length?'<span class="edge">↑ '+E(C[k].dependencies.map(n=>n.split('/')[0]).join(' + '))+'</span>':'')+'</button>').join('')+'</div>').join('')+'</div></div>'
  }
  const impact=current?keys.filter(k=>k!==current&&cause(k).startsWith(current.split('/')[0]+' → ')&&k.split('/')[1]===current.split('/')[1]):[]
  const rows=groups[filter].map(k=>'<tr>'+[...k.split('/'),F[0].live[k],f.expected[k],f.live[k],f.live[k]==null?'未观测':f.diff.includes(k)?'有差异':'一致',status(k),items[k]?.[4]||'未纳入'].map((v,n)=>'<td class="'+(n===6?color(k):'')+'">'+E(v)+'</td>').join('')+'</tr>').join('')
  const stats=[['批次通过',done+' / '+count[1],1],['矩阵通过',keys.length-count[5]+' / '+keys.length,0],...names.slice(2).map((n,j)=>[n,count[j+2],j+2])]
  const history=f!==last
  root.innerHTML=`
  <div class="row banner ${history?'history':''}"><b>${history?'历史回放':end?'最终结果':'批次快照'} · B${batch} · 修订 ${f.revision} · ${E(f.state)}</b>
  <span>${E(f.time)} UTC</span><span class="push">批次最新状态 · ${E(last.state)}</span>${history?B('jump',F.length-1,'返回最终结果'):''}</div>
  <div class="stats">${stats.map(([a,b,j])=>'<button data-a="filter" data-n="'+j+'"><small>'+a+'</small><strong class="'+(j>=2&&b?(j===3?'bad':'warn'):'')+'">'+b+'</strong></button>').join('')}</div>
  <div class="layout"><aside><h2>操作时间线</h2><div class="events scrollbox">${F.map((x,n)=>'<button data-a="jump" data-n="'+n+'" class="'+(i===n?'on ':'')+(x.event[2]==='fault'?'inc':'')+'">'+E(title(x))+'<small>'+E(x.time.slice(6))+'　'+E(role[x.event[1]])+' · 修订 '+x.revision+'</small></button>').join('')}</div>
  <h3>本批次耗时</h3><div class="metrics">${metrics.map(([a,b,c])=>'<div><small>'+a+'</small><b>'+duration(b,c)+'</b></div>').join('')}</div><small>含人工等待，缺少事件显示 —</small>
  <details><summary>操作标识与审计信息</summary>propose 提交 · approve 批准 · reject 驳回 · fault 切换模拟状态 · advance 推进或重试<br>${E(f.event[2])} · Git ${E(f.head)}</details></aside>
  <div class="wrap"><section><div class="row"><h2>依赖拓扑与故障回放</h2><small>${i+1} / ${F.length}</small><span class="push"></span>${fault>=0?B('fault',fault,'故障现场'):''}${B('last',F.length-1,'最终结果')}${F.length>1?B('play',0,timer?'暂停':'▶ 播放','blue'):''}</div>
  <div class="track">${F.map((x,n)=>'<button aria-label="修订 '+x.revision+'" data-a="jump" data-n="'+n+'" class="'+(i===n?'selected':n<i?'past':'')+'"></button>').join('')}</div>
  <p>${E(f.note)}</p><div class="graph">${Array.from(new Set(keys.map(k=>k.split('/')[1]))).map(zone).join('')}</div>
  <div class="why ${count[3]?'alert':''}">${current?E(current)+' · '+status(current)+(C[current].accepted?' · 上游 '+E(C[current].dependencies.join('、')||'无'):' · 根因路径 '+E(cause(current))+(impact.length?' · 影响 '+E(impact.map(k=>k.split('/')[0]).join('、')):'')):'全部实例健康'}　<small>↑ 表示直接依赖，点击节点查看上游</small></div></section>
  <section><h2>版本与健康检查</h2><div class="filters">${names.map((s,j)=>B('filter',j,s+' '+count[j],filter===j?'on':'')).join('')}</div>
  <div class="scroll"><table><thead><tr>${['应用','集群','送审时','计划','模拟实际','版本','健康与依赖','批次状态'].map(x=>'<th>'+x+'</th>').join('')}</tr></thead><tbody>${rows||'<tr><td colspan="8">当前时点暂无匹配实例</td></tr>'}</tbody></table></div></section></div></div>
  <footer>离线模拟 · NOT_TESTED · 归档覆盖整个所选批次，与回放位置无关。</footer>`
 }
 function stop(){clearInterval(timer);timer=null}
 root.onclick=e=>{
   const b=e.target.closest('button')
   if(!b)return
   const a=b.dataset.a,n=Number(b.dataset.n)
   if(a==='play'&&!timer){
    if(i===F.length-1)i=0
    timer=setInterval(()=>{if(!root.isConnected)return stop();sel='';if(++i===F.length-1)stop();draw()},1800)
   }else stop()
   sel=''
   if(a==='filter')filter=n
   if(a==='node')sel=b.dataset.n
   if(a==='fault'||a==='last'||a==='jump'){i=n;filter=a==='fault'?5:0}
   draw()
 }
 draw()
 return stop
}
// REVIEW-END
function batchScope(report,receipts=[]){
 const last=report.frames.at(-1), at=last?.event?.[0]
 const totals=new Map()
 for(const key of Object.keys(last?.items||{})){
  const name=key.split('/')[1]
  if(name)totals.set(name,(totals.get(name)||0)+1)
 }
 const lines=[]
 for(const [name,count] of totals){
  const match=identityTimeline({name},null,receipts)?.delivery
  const delta=Math.floor(Date.parse(match?.finished)/1000)-at
  const status=!match?'无同名模拟交付记录':!Number.isFinite(at)||!delta?'时间先后待核实':
   delta>0?'本批末次事件早于最近同名集群交付':'本批末次事件晚于最近同名集群交付'
  lines.push(name+' · '+count+' 项 · '+status)
 }
 return lines
}

async function mountAcceptance(d){
 const host=$('delivery-review')
 if(!host||host.shadowRoot)return
 const root=host.attachShadow({mode:'open'})
 root.innerHTML='<style>'+reviewStyle+'</style><div class="row"><h2>交付验收</h2><select aria-label="选择批次">'+d.plans.slice().reverse().map(p=>'<option value="'+p.id+'">B'+p.id+' · '+esc(p.state)+'</option>').join('')+'</select><button class="push" data-act="json">项目当前快照 JSON</button>'+
 (['engineer','reviewer'].includes(model.role)?'<button class="blue" data-act="zip" disabled>↓ 导出签名交付包</button>':'')+'</div><div id="scope" hidden style="margin:10px 0;padding:12px 16px;background:#fff4de;color:#774310;border-radius:9px;overflow-wrap:anywhere"></div><div id="result"></div>'
 const result=root.querySelector('#result'),pick=root.querySelector('select'),zip=root.querySelector('[data-act=zip]')
 let stop=()=>{},seq=0
 async function fetchBatch(download=false){
   const response=await fetch('/api/v1/acceptance/'+pick.value+(download?'.zip':''),{cache:'no-store',headers:sso?{}:{Authorization:'Bearer '+key}})
   if(!response.ok)throw Error(response.status===401?'会话已过期，请重新登录':response.status===403?'当前角色没有导出权限':'批次历史不完整或不可用，请刷新后重试')
   return download?response.blob():response.json()
 }
 async function loadBatch(){
   stop()
   const id=++seq
   if(zip)zip.disabled=true
   const scope=root.querySelector("#scope")
   scope.hidden=true
   result.textContent='正在读取本批次历史…'
   try{
     const r=await fetchBatch()
     if(id!==seq||!host.isConnected)return
     const lines=batchScope(r,model.planning?.receipts)
     scope.innerHTML='<b>B'+esc(r.batch)+' 发布范围</b><br>'+lines.map(esc).join('<br>')+'<br>仅按名称和时间对照。矩阵可能包含本批以外的实例，无法据此确认新集群已部署应用。'
     scope.hidden=!lines.length
     stop=showReview(result,r)
     if(zip)zip.disabled=false
   }catch(e){if(id===seq)result.textContent=e.message}
 }
 host.liveRead=()=>pick.value?loadBatch():false
 pick.onchange=loadBatch
 root.addEventListener('click',async e=>{
   e.stopPropagation()
   const b=e.target.closest('button')
   if(!b)return
   const act=b.dataset.act,n=Number(b.dataset.n)
   if(act==='json')return multiClick({dataset:{mv:'export'}})
   if(act==='zip'){
     const id=pick.value
     try{
       const blob=await fetchBatch(true)
       if(!host.isConnected||pick.value!==id)return
       const a=document.createElement('a')
       a.href=URL.createObjectURL(blob);a.download=d.project+'-B'+id+'.zip';a.click()
       setTimeout(()=>URL.revokeObjectURL(a.href),5000)
     }catch(err){notify(err.message)}
     return
   }
 })
 if(d.plans.length)await loadBatch()
 else {pick.hidden=true;result.textContent='暂无发布批次，可导出当前模拟报告。'}
}
