const fs=require('node:fs'), vm=require('node:vm'), assert=require('node:assert/strict')
const fixture=JSON.parse(fs.readFileSync('fixtures/acm.json'))
const context={fixture,assert,console}
vm.runInNewContext(fs.readFileSync('src/acm.js','utf8')+';('+test.toString()+')()',context)

function test(){
  const source=fixture.shared[0]
  const changed=mutate=>{
    const data=JSON.parse(JSON.stringify(source))
    const find=kind=>data.items.find(x=>x.kind===kind)
    mutate(data,find)
    return readHub(data,'hub-main').rows[0]
  }
  const eligible=list=>list.filter(r=>!r.reasons.length).map(r=>r.name).sort().join(',')
  const shared=readTopology(fixture,false)[0].rows
  assert.equal(eligible(shared),'apsara-lab,public-lab')
  const isolated=readTopology(fixture,true)
  assert.equal(eligible(isolated[0].rows),'public-lab')
  assert.equal(eligible(isolated[1].rows),'apsara-lab')
  assert.equal(shared.find(x=>x.name==='apsara-dev').state,2)
  assert.equal(shared.find(x=>x.name==='aws-retail').state,1)
  assert.equal(shared.find(x=>x.name==='ali-pay').compliance,'NonCompliant')
  const invalid=[
    d=>d.tenant='other', d=>d.id='other', d=>d.namespace='other',
    (d,get)=>get('Policy').metadata.namespace='other',
    (d,get)=>get('ManagedCluster').metadata.uid='',
    (d,get)=>get('Placement').apiVersion='invalid',
    (d,get)=>d.items.push(get('ManagedCluster')),
    (d,get)=>get('ManagedCluster').metadata.name='<script>',
    (d,get)=>get('ManagedCluster').metadata.uid='demo-hub-main-ali-pay',
    (d,get)=>get('ManagedCluster').metadata.labels['demo-cluster-id']='sample-ali-pay',
    d=>d.items.push({kind:'Secret',apiVersion:'v1'})
  ]
  for(const mutate of invalid) assert.throws(()=>changed(mutate),/ACM snapshot/)
  const blocked=[
    d=>d.capturedAt='2026-10-20T10:00:01Z',
    d=>d.capturedAt='2026-10-20T09:54:59Z',
    d=>d.search[0].observedAt='bad',
    d=>d.search[0].uid='wrong',
    d=>d.search.push(d.search[0]),
    d=>d.search=[],
    (d,get)=>get('ManagedCluster').status.conditions=[],
    (d,get)=>get('ManagedClusterSetBinding').status.conditions[0].status='False',
    (d,get)=>get('ManagedClusterSetBinding').spec.clusterSet='sandbox',
    (d,get)=>get('PlacementDecision').metadata.labels={},
    (d,get)=>get('PlacementDecision').metadata.ownerReferences[0].uid='old',
    (d,get)=>get('PlacementDecision').status.decisions.push({clusterName:'public-lab'}),
    (d,get)=>get('ManagedCluster').metadata.labels.business='pay',
    (d,get)=>get('Policy').status.status[0].compliant='NonCompliant',
    (d,get)=>get('Policy').status.status[0].clusternamespace='foreign',
    (d,get)=>get('Policy').spec.remediationAction='enforce',
    ...['Placement','PlacementDecision','Policy','ManagedClusterSetBinding'].map(kind=>d=>{
      d.items=d.items.filter(x=>x.kind!==kind)
    })
  ]
  for(const mutate of blocked) assert(changed(mutate).reasons.length,mutate.toString())
  assert(!changed(d=>d.capturedAt='2026-10-20T09:55:00Z').reasons.length)
  assert(!changed((d,get)=>{
    const shard=get('PlacementDecision')
    const second=JSON.parse(JSON.stringify(shard))
    second.metadata.name='second'
    second.status.decisions=[shard.status.decisions.shift()]
    d.items.push(second)
  }).reasons.length)
  console.log('PASS: shared / isolated hubs, shards, TTL, '+invalid.length+' rejected inputs and '+blocked.length+' blocked deliveries')
}
