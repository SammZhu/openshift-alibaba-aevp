// Offline read model. Scope and replay time are independent of the sample payload.
const demoScope = Object.freeze({
  tenant:'retail', namespace:'retail-demo', placement:'storefront', policy:'baseline',
  asOf:'2026-10-20T10:00:00Z', ttl:300
})

function readHub(snapshot, expectedHub, scope=demoScope){
  const prefix='cluster.open-cluster-management.io/'
  function check(condition, message){
    if(!condition) throw new Error('ACM snapshot: '+message)
  }
  function unique(values, key){
    check(new Set(values).size===values.length, 'duplicate '+key)
    return values
  }
  function index(value, choices){
    check(choices.includes(value),'unsupported label')
    return choices.indexOf(value)
  }
  function single(rows){ return rows?.length===1 ? rows[0] : undefined }
  function condition(obj, type){
    return single(obj.status?.conditions?.filter(x=>x.type===type))?.status==='True'
  }
  function fresh(time){
    const age=Date.parse(scope.asOf)-Date.parse(time)
    return typeof time==='string' && time.endsWith('Z') && age>=0 && age<=scope.ttl*1000
  }
  const {id,tenant,namespace,capturedAt,items,search}=snapshot
  check(id===expectedHub && tenant===scope.tenant && namespace===scope.namespace, 'scope mismatch')
  const versions={
    ManagedCluster:prefix+'v1', ManagedClusterSet:prefix+'v1beta2',
    ManagedClusterSetBinding:prefix+'v1beta2', Placement:prefix+'v1beta1',
    PlacementDecision:prefix+'v1beta1', Policy:'policy.open-cluster-management.io/v1'
  }
  const safe=value=>typeof value==='string' && /^[a-z0-9][a-z0-9-]{0,62}$/.test(value)
  for(const {kind,apiVersion,metadata:m} of items){
    check(Object.hasOwn(versions,kind) && versions[kind]===apiVersion,'resource version')
    check(safe(m.name),'resource name')
    const clusterScoped=['ManagedCluster','ManagedClusterSet'].includes(kind)
    check(m.namespace===(clusterScoped?undefined:namespace),'resource namespace')
  }
  unique(items.map(x=>x.kind+'/'+x.metadata.name),'resource')
  const list=kind=>items.filter(x=>x.kind===kind)
  const sets=list('ManagedClusterSet').map(x=>x.metadata.name)
  const boundSets=list('ManagedClusterSetBinding').filter(x=>sets.includes(x.metadata.name)
    && x.spec?.clusterSet===x.metadata.name && condition(x,'Bound')).map(x=>x.metadata.name)
  const placement=list('Placement').find(x=>x.metadata.name===scope.placement)
  const policy=list('Policy').find(x=>x.metadata.name===scope.policy)
  const match=single(placement?.spec?.predicates)?.requiredClusterSelector?.labelSelector?.matchLabels
  const validPlacement=safe(placement?.metadata.uid) && match?.environment==='prod' && match?.business==='retail'
  const shards=list('PlacementDecision').filter(x=>x.metadata.labels?.[prefix+'placement']===scope.placement)
  const validShards=validPlacement && shards.length>0 && shards.every(x=>{
    const owner=single(x.metadata.ownerReferences)
    return owner?.kind==='Placement' && owner.apiVersion===versions.Placement
      && owner.name===scope.placement && owner.uid===placement.metadata.uid && Array.isArray(x.status?.decisions)
  })
  const decisions=validShards ? shards.flatMap(x=>x.status.decisions.map(d=>({
    name:d.clusterName,decision:x.metadata.name
  }))) : []
  const members=list('ManagedCluster')
  unique(members.map(x=>x.metadata.labels['demo-cluster-id']),'cluster id')
  unique(members.map(x=>x.metadata.uid),'cluster uid')
  const rows=members.map(({metadata:m,status})=>{
    const {name,uid,labels}=m
    const set=labels[prefix+'clusterset']
    const clusterId=labels['demo-cluster-id']
    check(safe(clusterId) && safe(uid) && sets.includes(set),'cluster identity or set')
    const stats=single(search.filter(x=>x.cluster===name))
    const count=n=>Number.isSafeInteger(n) && n>=0
    const linked=stats?.uid===uid && count(stats.workers) && count(stats.pvcs)
    const current=linked && fresh(capturedAt) && fresh(stats.observedAt)
    const state=!current?2:condition({status},'ManagedClusterConditionAvailable')?0:1
    const selected=single(decisions.filter(d=>d.name===name))
    const result=single(policy?.status?.status?.filter(x=>x.clustername===name))
    const compliance=policy?.spec?.remediationAction==='inform' && result?.clusternamespace===name
      && ['Compliant','NonCompliant'].includes(result.compliant)?result.compliant:'Unknown'
    const reasons=[]
    if(!current) reasons.push('快照过期或 Search 身份缺失')
    if(state===1) reasons.push('集群不可用')
    if(!boundSets.includes(set)) reasons.push('缺少有效绑定')
    if(!selected || !Array.isArray(placement?.spec?.clusterSets) || !placement.spec.clusterSets.includes(set)
       || labels.environment!==match.environment || labels.business!==match.business) reasons.push('无匹配决策')
    if(compliance!=='Compliant') reasons.push('策略未通过')
    if(labels.provider==='aws') reasons.push('仅展示')
    return {hub:id,tenant,namespace,name,uid,clusterId,set,capturedAt,state,
      cloud:index(labels.provider,['public','apsara','aws']),
      env:index(labels.environment,['prod','stage','dev']),team:index(labels.business,['retail','pay','platform']),
      workers:linked?stats.workers:null,pvcs:linked?stats.pvcs:null,observedAt:linked?stats.observedAt:null,
      placement:scope.placement,decision:selected?.decision??null,policy:scope.policy,compliance,reasons}
  })
  return {id,sets,boundSets,rows}
}

function readTopology(data, isolated){
  if(data.format!=='aevp-fixture/v1') throw new Error('ACM fixture version')
  const hubs=isolated?data.isolated:data.shared
  const expected=isolated?['hub-main','hub-private']:['hub-main']
  if(hubs.length!==expected.length) throw new Error('ACM hub count')
  return expected.map(id=>readHub(hubs.find(h=>h.id===id),id))
}

// Node-based offline controllers share this projection with the standalone page.
if (typeof module !== 'undefined') module.exports = {readHub, demoScope}
