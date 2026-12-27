// Compile the trusted offline replay catalog using the Portal's ACM projection.
const fs = require('node:fs')
const crypto = require('node:crypto')
const {readHub,demoScope}=require('./acm.js')
const data=fs.readFileSync(__dirname+'/../fixtures/acm.json')
const fixture=JSON.parse(data)
function build(mode){
const raw=fixture[mode].find(h=>h.id==='hub-main')
const faults=['集群离线','Search 数据过期','UID 不匹配','策略违规','绑定缺失','标签不匹配','Hub 失联'],steps=['注入故障','查看诊断','核对影响','模拟恢复','重新评审','验证结果'],dims=['集群可用性','策略合规性','交付就绪度','数据可信度','资源充足度','安全成熟度']
function assess(f=-1){
 const d=structuredClone(raw),get=k=>d.items.find(o=>o.kind===k),c=d.items.find(o=>o.kind==='ManagedCluster'&&o.metadata.name==='public-lab'),s=d.search.find(o=>o.cluster==='public-lab')
 if(f===0)c.status.conditions[0].status='False'
 if(f===1)s.observedAt='2026-10-20T09:40:00Z'
 if(f===2)s.uid='simulated-id'
 if(f===3)get('Policy').status.status.find(x=>x.clustername==='public-lab').compliant='NonCompliant'
 if(f===4)d.items=d.items.filter(x=>x.kind!=='ManagedClusterSetBinding'||x.metadata.name!=='commerce')
 if(f===5)c.metadata.labels.environment='dev'
 const h=readHub(d,d.id),p=get('Placement').spec,match=p.predicates[0].requiredClusterSelector.labelSelector.matchLabels
 return [...h.rows,...(mode==='isolated'?readHub(fixture.isolated[1],'hub-private').rows:[])].map(x=>{
 const source=x.hub===d.id?d:fixture.isolated[1],m=source.items.find(o=>o.kind==='ManagedCluster'&&o.metadata.name===x.name).metadata.labels,o=(x.hub===d.id?d:fixture.isolated[1]).search.find(y=>y.cluster===x.name),age=(Date.parse(demoScope.asOf)-Date.parse(o.observedAt))/1000,uid=o.uid===x.uid,bound=(source===d?h:readHub(source,source.id)).boundSets.includes(x.set),down=f===6&&x.hub===d.id
 const chain=[['命名空间绑定',x.set,bound],['集群集范围',x.set+' / '+p.clusterSets.join(),p.clusterSets.includes(x.set)],['环境标签',m.environment+' / '+match.environment,m.environment===match.environment],['业务标签',m.business+' / '+match.business,m.business===match.business],['PlacementDecision',x.decision||'未选中',!!x.decision]]
 const reasons=down?['Hub 失联，暂停使用缓存决策']:x.reasons.map(y=>y.startsWith('快照')?(!uid?'Search UID 不匹配':'Search 超窗 '+(age-300)+' 秒'):y)
 const verdict=down?1:!reasons.length?0:x.cloud===2&&!x.state&&x.compliance==='Compliant'?2:1
 const ev=down?Array(6).fill(null):[x.state===2?null:x.state===0,x.compliance==='Compliant',chain.every(z=>z[2]),x.state!==2,null,null]
 return {...x,age,uid,bound,chain,reasons,verdict,ev,down}
 })
}
return {scope:demoScope,faults,steps,dims,cases:[assess(),...faults.map((_,i)=>assess(i))]}
}
process.stdout.write(JSON.stringify({sha:crypto.createHash('sha256').update(data).digest('hex'),shared:build('shared'),isolated:build('isolated')}))
