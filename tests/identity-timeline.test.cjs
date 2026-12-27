const {test}=require('node:test')
const assert=require('node:assert/strict')
const source=require('node:fs').readFileSync('backend/app.js','utf8')
const timeline=require('node:vm').runInNewContext(source.slice(source.indexOf('function identityTimeline('),source.indexOf('async function mountIdentity('))+'\nidentityTimeline')
const c={name:'public-lab',uid:'direct-public-lab',source:'Fixture'}
const t={...c,target:c.name,created:'2026-12-26T14:00:00Z',phase:'Succeeded'}
const receipt={mode:'Simulation',finished:'2026-12-26T13:56:27Z',outcome:'Succeeded',deployment:[{name:c.name,state:'Succeeded',completed:6}]}
test('require a matching successful review queued after the latest delivery',()=>{
 const list=[{receipt}]
 assert.ok(timeline(c,t,list).passed)
 for(const change of [{uid:'other'},{source:'Kubernetes'},{phase:'Failed'},{phase:'Queued'},{created:receipt.finished},{created:'invalid'}])
  assert.equal(timeline(c,{...t,...change},list).passed,false)
 assert.equal(timeline(c,null,list).passed,false)
 assert.equal(timeline(c,t,[...list,{receipt:{...receipt,finished:'2026-12-26T15:00:00Z'}}]).passed,false)
 assert.equal(timeline({...c,name:'another'},t,list),null)
 assert.equal(timeline(c,t,[]),null)
})
