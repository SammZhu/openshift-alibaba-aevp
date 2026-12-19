const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict')
const html=fs.readFileSync('index.html','utf8')
const app={innerHTML:'',addEventListener(){},querySelector(){return null}}
const cases=[],samples=[],spec=JSON.parse(fs.readFileSync('src/plan-options.json'))
const context={cases,spec,samples,document:{getElementById:()=>app},console,clearTimeout(){},setTimeout(){},window:{scrollTo(){}},assert}
const code=html.split('<script>')[1].split('</script>')[0]
assert(!/\b(fetch|WebSocket|XMLHttpRequest)\s*\(/.test(code))
vm.runInNewContext(code+';\n('+test.toString()+')()',context,{timeout:20000})
fs.mkdirSync('artifacts/evidence-test',{recursive:true})
fs.writeFileSync('artifacts/evidence-test/plans.jsonl',samples.map(x=>JSON.stringify(x)).join('\n')+'\n')
fs.writeFileSync('artifacts/evidence-test/inputs.json',JSON.stringify(cases))
function test(){
 assert.equal(JSON.stringify(spec.config),JSON.stringify(Object.fromEntries(Object.keys(initial(0)).filter(k=>k!=='cluster_name').map(k=>[k,options[k].map(([v])=>v)]))))
 assert.equal(JSON.stringify(spec.run),JSON.stringify(Object.fromEntries(Object.entries(runOptions).map(([k,v])=>[k,v.length]))))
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
 assert(conflicts([describe(third)]).some(x=>x.includes('凭据')))
 for(const c of [third,fleet[0],fleet[2]])c.config.profile=2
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
 assert.equal(assess([describe(fleet[2])])[0].pool,'apsara/apsara-lab')
 const same=describe(fleet[0]);assert(conflicts([same,same]).length)
 assert.throws(()=>cidr('10.0.0.1/16'))
 assert.throws(()=>cidr('10.999.0.0/16'))
 assert(overlaps(cidr('10.0.0.0/16'),cidr('10.0.128.0/17')))
 assert(!overlaps(cidr('10.0.0.0/16'),cidr('10.1.0.0/16')))
 assert(networkIssues({...same.config,private_subnet_cidr2:same.config.private_subnet_cidr},installation.clouds[0]).length)
 assert(networkIssues({...same.config,mirror_private_ip:'10.1.0.2'},installation.clouds[0]).length)
 for(const c of [fleet[0],fleet[2]]){
  const t=describe(c),x=t.tasks[0]
  assert(!validDraft({...c,config:{...c.config,secret:'raw'}}))
  assert(!validDraft({...c,run:{...c.run,command:'raw'}}))
  assert(!validDraft({...c,run:{...c.run,override:'1'}}))
  assert(policyIssues({...t,credential:describe(fleet[c.cloud?0:2]).credential}).length)
  for(const task of [{...x,file:'99-teardown'},{...x,file:'shell'},{...x,idx:4},{...x,params:{...x.params,ansible_connection:'local'}},{...x,params:{command:'raw'}}])
   assert(!admitted(task,c.cloud))
  assert(assess([t],2)[0].errors.length)
  const old=c.net
  c.net=14+c.cloud
  assert(conflicts([describe(c)]).some(x=>x.includes('保留网段')))
  c.net=old
  Object.assign(c.run,{scale:1,max:2,capacity:c.cloud?1:0})
  assert(assess([describe(c)])[0].peak===8*c.zone)
  assert(assess([describe(c)],1)[0].errors.length)
  c.run=newRun()
  c.config.profile=1
  assert(conflicts([describe(c)]).some(x=>x.includes('只读')))
  c.run.start=4
  assert(!conflicts([describe(c)]).length)
  c.run=newRun();c.config.profile=2
 }
 fleet[2].zone=3
 assert(conflicts([describe(fleet[2])]).some(x=>x.includes('可用区')))
 fleet[2].zone=1
 fleet[2].net=0
 assert(assess(targets().map(describe))[0].warnings.some(x=>x.includes('互联')))
 mode=0;assert(conflicts(targets().map(describe)).some(x=>x.includes('重叠')))
 mode=1;fleet[2].net=1
 assert(assess([same,same],1)[0].errors.some(x=>x.includes('超额')))
 const phases=['00a','00','mirror-build','03','04','05','08b','08c','08d','06','06a','06b','07','08a','08','10','12','13','14','15']
 let n=0
 for(const c of [fleet[0],fleet[2]]){
  const i=bind(c)
  for(let start=0;start<5;start++)for(let end=1;end<=5;end++)for(let smoke=0;smoke<4;smoke++)for(let checks=0;checks<3;checks++){
   if([0,2,3,4,5][start]>end)continue
   Object.assign(c.run,{start,end,smoke,checks})
   const list=listFor(i)
   assert(list.length)
   assert(validDraft(c))
   for(const t of list)assert(admitted(t,i),JSON.stringify(t))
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
   const example=makeRun([describe(c)],0,n+1)
   begin(example)
   if(n%2)cancelRun(example)
   const {name,cloud,zone,rep,net,config,run}=c
   cases.push({format:'aevp-plan/v1',policy:installation.version,source:catalog.version,hubMode:'isolated',gitops,
     targets:[{name,cloud,zone,rep,net,config:{...config},run:{...run}}]})
   samples.push(reportJSON(example))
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
     assert.equal(reportJSON(current).verdict,'NOT_TESTED');samples.push(reportJSON(current))
     assert(current.tasks.slice(current.cursor+1).every(t=>t.state==='pending'))
    }
    acknowledge(current)
   }
  }
  assert(current.finished);assert.equal(current.confirmedHubs.length,2)
  assert.equal(current.tasks.filter(t=>t.attempts>1).length,scene?1:0)
  assert(current.tasks.every(t=>t.state==='passed'));assert(execution().includes('已完成全部演练'))
  assert(reports().includes('未实测'));const out=reportJSON(current)
  samples.push(out)
  assert(out.targets.every(x=>x.checks.some(y=>y.grade==='E0')&&x.checks.some(y=>y.grade==='E2')))
  current.tasks[0].events.push({text:'raw-secret'})
  current.batch[0].credential='raw-secret'
  const clean=JSON.stringify(reportJSON(current))
  assert(!/raw-secret|fixture:|public-lab|apsara-lab|params|events|vpc_cidr/.test(clean))
  current.batch[0].credential=credentialFor(fleet[0])
  assert(!out.liveEvidence);assert(out.targets.every(c=>c.checks.every(row=>row.real==='NOT_TESTED')))
  assert.equal(out.targets[0].checks.find(v=>v.name.includes('快照')).state,'skipped')
  assert.equal(out.targets[1].checks.find(v=>v.name.includes('快照')).state,'passed')
 }
 fleet[0].run.override=1;assert.equal(current.batch[0].workers,6)
 approved=true;approvalSnapshot=confirmation();fleet[0].run.override=4;start()
 assert.equal(current.batch[0].workers,6)
 approvalSnapshot=confirmation();start()
 assert.equal(current.batch[0].workers,8);assert.equal(fleet[0].run.override,0)
 cancelRun(current);assert.equal(current.state,'cancelled');assert.equal(reportJSON(current).targets[0].phases[0].state,'cancelled')
 for(const [id] of menus){screen=id;render();assert(!app.innerHTML.includes('undefined'),id)}
 console.log('PASS: filtering, binding, overrides, gates, pause, retry, blocking, acceptance, snapshot isolation and navigation')
}
