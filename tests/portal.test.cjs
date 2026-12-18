const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict')
const html=fs.readFileSync('index.html','utf8')
const app={innerHTML:'',addEventListener(){},querySelector(){return null}}
const context={document:{getElementById:()=>app},console,clearTimeout(){},setTimeout(){},window:{scrollTo(){}},assert}
const code=html.split('<script>')[1].split('</script>')[0]
assert(!/\b(fetch|WebSocket|XMLHttpRequest)\s*\(/.test(code))
vm.runInNewContext(code+';\n('+test.toString()+')()',context,{timeout:20000})
function test(){
 assert.equal(Object.keys(catalog.books).length,55)
 assert.equal(Object.keys(catalog.flags).length,79)
 assert.equal(new Set(catalog.keys.flat()).size,94)
 assert.equal(Object.keys(schema).length,55)
 for(const key of Object.keys(catalog.flags)){
  assert(Object.values(schema).some(d=>d[key]),key)
  flagKey=Object.keys(catalog.flags).indexOf(key)
  assert(paramList().includes(key))
 }
 for(const f of Object.keys(catalog.books)){
  book=f;assert(labels[f],f)
  assert(library().includes(f+'.yml'))
  for(const f2 of catalog.books[f].imports)assert(catalog.books[f2])
 }
 for(tplCloud of [0,1])for(tplKey in catalog.keys[tplCloud])assert(refPanel().includes(catalog.keys[tplCloud][tplKey]))
 for (gitopsScene of [0,1,2]) {
  assert(gitopsView().includes(['Healthy','OutOfSync','Degraded'][gitopsScene]))
 }
 gitopsScene=0
 const row=evidenceFor(fleet[0]), d=storefront.delivery, r=storefront.release
 for(const bad of [{...row,reasons:['blocked']},{...row,decision:null},{...row,tenant:'foreign'}])
   assert.throws(()=>deliveryPlan(d,r,bad,'public-lab'))
 const {application,applicationSet}=deliveryPlan(d,r,row,'public-lab')
 assert.equal(applicationSet.spec.syncPolicy.applicationsSync,'create-update')
 const observed=JSON.parse(JSON.stringify(application))
 observed.status={sync:{revision:r.spec.revision,status:'Synced'},health:{status:'Healthy'}}
 assert.equal(observeApplication(application,observed).phase,'Healthy')
 observed.metadata.annotations['aevp/uid']='recreated'
 assert.equal(observeApplication(application,observed).phase,'Blocked')
 const doc={format:'aevp-ledger/v1',tenant:'retail',namespace:'retail-demo',liveEvidence:false,
   verdict:'NOT_TESTED',jobs:[]}
 assert(validateLedger(doc))
 for(const fields of [{tenant:'other'},{liveEvidence:true},{verdict:'PASS'},{jobs:[{}]}])
   assert(!validateLedger({...doc,...fields}))
 assert.equal(candidates().length,2)
 assert.equal(targets().length,2)
 for(axis=0;axis<4;axis++)assert(fleetView().includes('public-lab'))
 axis=0
 mode=1;assert(fleetView().includes('hub-private'))
 bindingsForMode()['hub-private'].delete(0);syncSelection();assert.equal(targets().length,1)
 bindingsForMode()['hub-private'].add(0);assert.equal(targets().length,1)
 syncSelection(true);assert.equal(targets().length,2)
 assert(reject(fleet[3]));assert(reject(fleet[4]))
 scope=-1;team=env=3
 assert(reject(fleet[5]))
 groups.push('new-lab');const third=create('new-public',0,3,0,1,0,2)
 assert(reject(third));bindingsForMode()['hub-main'].add(3);assert(!reject(third))
 third.run.override=3;assert.equal(describe(third).workers,6)
 assert(conflicts([describe(third)]).some(x=>x.includes('GitOps')))
 gitops=false
 assert(!conflicts([describe(third)]).length)
 gitops=true
 const orig=fleet[0].team
 fleet[0].team=1
 assert(conflicts([describe(fleet[0])]).some(x=>x.includes('草稿')))
 assert(!views[1][0].rows[0].reasons.length)
 fleet[0].team=orig
 assert(!conflicts([describe(fleet[0])]).length)
 assert.equal(describe(fleet[0]).workers,2)
 assert.equal(describe(fleet[2]).workers,2)
 const same=describe(fleet[0]);assert(conflicts([same,same]).length)
 const phases=['00a','00','mirror-build','03','04','05','08b','08c','08d','06','06a','06b','07','08a','08','10','12','13','14','15']
 let n=0
 for(const c of [fleet[0],fleet[2]]){
  const i=bind(c)
  for(let start=0;start<5;start++)for(let end=1;end<=5;end++)for(let smoke=0;smoke<4;smoke++)for(let checks=0;checks<3;checks++){
   if([0,2,3,4,5][start]>end)continue
   Object.assign(c.run,{start,end,smoke,checks})
   const list=listFor(i)
   assert(list.length)
   for(const t of list){
    assert(t.idx>=first(c.run)&&t.idx<=end)
    if(!t.file)continue
    assert(catalog.books[t.file],t.file)
    assert(!/^(99|09|11)/.test(t.file))
    for(const k in t.params)assert(schema[t.file][k],t.file+' '+k)
    if(t.file==='site-apsara'){
     const {apsara_from:f,apsara_to:l}=t.params
     assert(phases.indexOf(f)>=0&&phases.indexOf(l)>=phases.indexOf(f))
    }
    if(t.params.regression_mode==='inspect')assert(!('regression_isolated' in t.params))
    if(t.params.regression_mode==='live')assert(t.needs.includes('隔离确认'))
   }
   n++
  }
  c.run=newRun()
 }
 assert.equal(n,360)
 console.log(n+' execution plans; 55 files, 79 documented -e keys, 94 unique template keys.')
 env=0;scope=0;selected=[0,2];focus=0
 for(section=0;section<6;section++)assert(install().includes(sections[section]))
 fleet[2].run.source=2;fleet[2].run.smoke=3;fleet[2].run.checks=2;fleet[2].config.oadp_enabled=true
 fleet[0].run.override=3
 const batch=targets().map(describe)
 assert.equal(batch[0].workers,6);assert.equal(batch[0].config.replicas_per_zone,1)
 assert(batch[1].tasks.find(t=>t.params.apsara_skip?.[0]==='mirror-build'))
 assert(!conflicts(batch).length)
 assert(review().includes('apsara-lab'))
 for(const scene of [0,1,2]){
  current=makeRun(batch,scene,scene+1);runs.unshift(current);begin(current)
  assert.equal(current.state,'approval');acknowledge(current);pause(current)
  assert.equal(current.state,'paused');acknowledge(current)
  for(let j=0;j<160&&!current.finished;j++){
   if(current.state==='running')advance(current)
   else{
    if(['failed','blocked'].includes(current.state)){
     assert.equal(reportJSON(current).verdict,'NOT_TESTED')
     assert(current.tasks.slice(current.cursor+1).every(t=>t.state==='pending'))
    }
    acknowledge(current)
   }
  }
  assert(current.finished);assert.equal(current.confirmedHubs.length,2)
  assert.equal(current.tasks.filter(t=>t.attempts>1).length,scene?1:0)
  assert(current.tasks.every(t=>t.state==='passed'));assert(execution().includes('已完成全部演练'))
  assert(reports().includes('未实测'));const out=reportJSON(current)
  assert(!out.liveEvidence);assert(out.targets.every(c=>c.checks.every(row=>row.real==='NOT_TESTED')))
  assert.equal(out.targets[0].checks.find(v=>v.name.includes('快照')).state,'skipped')
  assert.equal(out.targets[1].checks.find(v=>v.name.includes('快照')).state,'passed')
 }
 fleet[0].run.override=1;assert.equal(current.batch[0].workers,6)
 approved=true;fleet[0].run.override=4;start()
 assert.equal(current.batch[0].workers,8);assert.equal(fleet[0].run.override,0)
 cancelRun(current);assert.equal(current.state,'cancelled');assert.equal(reportJSON(current).targets[0].phases[0].state,'cancelled')
 for(const [id] of menus){screen=id;render();assert(!app.innerHTML.includes('undefined'),id)}
 console.log('PASS: filtering, binding, overrides, gates, pause, retry, blocking, acceptance, snapshot isolation and navigation')
}
