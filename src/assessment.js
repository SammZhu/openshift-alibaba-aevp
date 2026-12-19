// This policy only admits synthetic plans. No secret resolver or execution command is exposed.
const sameValue=(a,b)=>JSON.stringify(a)===JSON.stringify(b)
const exactKeys=(obj,keys)=>obj && typeof obj==='object'&&!Array.isArray(obj)&&sameValue(Object.keys(obj).sort(),[...keys].sort())
const quotaLabels=['标准实验配额','低配额 · 模拟受限','配额未知 · 待核对']
let quotaMode=0
function credentialFor(c){
 const role=['','inspect','lab'][c.config.profile]
 return role?'fixture://retail/retail-demo/'+installation.clouds[c.cloud].id+'/'+c.name+'/'+role:null
}
function validDraft(c){
 const i=c.cloud,v=c.config,r=c.run
 return [0,1].includes(i)&&exactKeys(v,Object.keys(initial(i)))&&exactKeys(r,Object.keys(newRun()))&&
   v.cluster_name===c.name&&/^[a-z][a-z0-9-]{0,22}[a-z0-9]$/.test(c.name)&&
   Object.entries(v).every(([k,x])=>k==='cluster_name'||options[k]?.some(([y])=>y===x))&&
   installation.clouds[i].regions.includes(v.region)&&(!i||v.installation_method==='Agent-based')&&
   ['net','zone','rep'].every((k,j)=>options[['vpc_cidr','worker_zone_count','replicas_per_zone'][j]].some(([x])=>x===c[k]))&&
   Object.keys(r).every(k=>Number.isInteger(r[k])&&r[k]>=0&&r[k]<runOptions[k].length)&&r.end>=Math.max(1,first(r))&&
   !r[i?'model':'privateModel']&&v.worker_renew_before_seconds<v.worker_warn_before_seconds
}
function admitted(t,i){
 const stage=installation.stages[t.idx],p=t.params
 if(!stage||i!==t.i||!Number.isInteger(t.idx)||!p||Array.isArray(p)||typeof p!=='object')return false
 if(t.file===null)return !Object.keys(p).length&&((t.idx===3&&t.status==='人工审批')||(t.idx===5&&['模拟观测','模拟交付'].includes(t.status)))
 const routed=t.file==='site-apsara'
 if(!Object.hasOwn(catalog.books,t.file)||routed&&!i||i&&!routed&&t.idx<5&&!t.file.startsWith('platform-'))return false
 const key=routed?p.apsara_from+'/'+p.apsara_to:t.file, rules=routed?stage.apsara:stage.files
 if(!Object.hasOwn(rules,key))return false
 const fields=Array.isArray(rules[key])?rules[key]:installation[rules[key]]
 const names=Object.keys(p).filter(k=>!routed||!['apsara_from','apsara_to'].includes(k))
 if(!names.every(k=>fields.includes(k)&&Object.hasOwn(schema[t.file],k)&&installation.choices[k].some(x=>sameValue(x,p[k]))))return false
 if(routed&&(![p.apsara_from,p.apsara_to].every(x=>typeof x==='string'&&!x.includes('/'))))return false
 if(key==='mirror-build/05')return names.length===3&&('apsara_skip' in p)!==('mirror_build_force' in p)
 if(key==='platform-regression')return p.regression_mode==='live'?
   names.length===8&&p.regression_confirm_platform===installation.clouds[i].id:
   p.regression_mode==='inspect'&&names.length===4&&fields.slice(0,4).every(k=>Object.hasOwn(p,k))
 if(rules[key]==='workers'){
   const autos=names.filter(k=>k.startsWith('autoscale_'))
   return (!autos.length||autos.length===5)&&(!p.worker_instance_type||runOptions[i?'privateModel':'model'].slice(1).includes(p.worker_instance_type))
 }
 if(rules[key]==='boot'||['06a-build-agent-iso','06/07','13-csi-smoke'].includes(key))return true
 return names.length===fields.length||(key==='platform-worker-client'&&!names.length)
}
function changesResources(t){
 return t.idx<5||['13-csi-smoke','14-ccm-smoke','15-ccm-dataplane'].includes(t.file)||t.params.regression_mode==='live'
}
function policyIssues(t){
 const c=fleet[t.id]
 if(!c||!validDraft(c)||t.cloud!==c.cloud||t.name!==c.name||t.hub!==hub(c)||t.policy!==installation.version||
    !sameValue(c.run,t.once)||t.credential!==credentialFor(c)||!t.tasks.every(x=>admitted(x,t.cloud)))return ['计划或参数不在白名单内']
 const canonical=describe(c)
 if(!sameValue(t,canonical))return ['计划与当前草稿不一致，请重新核对']
 if(!t.credential)return ['请选择样例凭据引用']
 if(c.config.profile!==2&&t.tasks.some(changesResources))return ['只读身份不能演练资源变更，请选择隔离实验身份']
 return []
}
function cidr(text){
 if(typeof text!=='string'||!/^([0-9]{1,3}\.){3}[0-9]{1,3}\/(?:[0-9]|[12][0-9]|3[0-2])$/.test(text))throw Error('invalid CIDR')
 const [ip,prefix]=text.split('/'),octets=ip.split('.')
 if(octets.some(x=>+x>255||String(+x)!==x))throw Error('invalid IP')
 const lo=octets.reduce((a,x)=>a*256+Number(x),0),size=2**(32-prefix)
 if(lo%size)throw Error('unaligned CIDR')
 return [lo,lo+size-1]
}
const overlaps=(a,b)=>a[0]<=b[1]&&b[0]<=a[1]
function networkIssues(v,policy){
 const vpc=cidr(v.vpc_cidr),subnets=[v.public_subnet_cidr,v.private_subnet_cidr,v.private_subnet_cidr2,v.private_subnet_cidr3].map(cidr)
 const errors=[]
 if(policy.reserved.some(range=>overlaps(vpc,cidr(range))))errors.push('VPC 与保留网段重叠')
 if(subnets.some(([a,b])=>a<vpc[0]||b>vpc[1]))errors.push('子网超出 VPC')
 if(subnets.some((a,n)=>subnets.slice(n+1).some(b=>overlaps(a,b))))errors.push('子网重叠')
 const ips=[v.mirror_private_ip,...(v.installation_method==='Agent-based'?[v.rendezvous_ip,v.ingress_vip]:[])]
 if(new Set(ips).size!==ips.length||ips.some(ip=>{
   const [n]=cidr(ip+'/32')
   return n<=subnets[1][0]||n>=subnets[1][1]
 }))errors.push('固定 IP 重复或超出私有子网')
 return errors
}
const units=['ECS 台','vCPU 核','内存 GiB','磁盘 GiB','负载均衡','快照']
function assess(batch,quota=quotaMode){
 const pools=new Map()
 const result=batch.map(t=>{
  const v=t.config,r=t.once,policy=installation.clouds[t.cloud],zones=v.worker_zone_count
  const target=t.workers??v.replicas_per_zone*zones
  const peak=t.workers&&r.scale?zones*[3,5,8][r.max]:target
  const [cpu,ram]=t.cloud?[8,16]:r.model===2?[8,32]:[4,16]
  const live=+t.tasks.some(x=>x.params.regression_mode==='live'),disk=+t.tasks.some(x=>x.file==='13-csi-smoke')
  const lb=+t.tasks.some(x=>x.file==='14-ccm-smoke'),extra=+!t.cloud
  const hosts=4+extra+peak+live
  const demand=[hosts,16+extra*2+(peak+live)*cpu,64+extra*4+(peak+live)*ram,
    hosts*v.system_disk_size+v.mirror_data_disk_size+3*v.install_disk_size+(live*2+disk)*20,
    2+lb,Number(!r.snapshot)+live+disk]
  const pool=policy.id+'/'+(v.region??policy.regions[0])
  if(!pools.has(pool))pools.set(pool,{sum:units.map(()=>0),zones:[0,0,0]})
  const used=pools.get(pool)
  demand.forEach((x,j)=>used.sum[j]+=x)
  for(let z=0;z<zones;z++)used.zones[z]+=peak/zones
  const errors=networkIssues(v,policy),warnings=[]
  if(zones>policy.zones)errors.push('目标可用区数量超过样例库存')
  if(t.workers&&r.scale){
   if(target/zones<r.min||target>peak)errors.push('每区副本超出伸缩上下限')
   if([4,8,8][r.capacity]!==cpu||[16,16,32][r.capacity]!==ram)errors.push('伸缩容量提示与 Worker 规格不符')
  }
  if(v.install_disk_size>v.system_disk_size)errors.push('安装盘超过系统盘容量')
  if(zones===1)warnings.push('单区 Worker 无跨区冗余')
  if(quota===2)errors.push('配额未知，请核对库存')
  return {demand,peak,target,pool,used,errors,warnings,limits:policy.limits.map(x=>quota===1?Math.floor(x/2):x)}
 })
 result.forEach((a,j)=>{
  const policy=installation.clouds[batch[j].cloud]
  if(a.used.zones.some(x=>x>policy.perZone))a.errors.push('每区 Worker 峰值超过库存')
  if(quota!==2)a.used.sum.forEach((n,k)=>{
    if(n>a.limits[k])a.errors.push(units[k]+' 超额 '+(n-a.limits[k]))
    else if(n>=a.limits[k]*0.8)a.warnings.push(units[k]+' 用量已达 80%')
  })
  batch.forEach((t,k)=>{
   if(k===j||!overlaps(cidr(batch[j].config.vpc_cidr),cidr(t.config.vpc_cidr)))return
   const isolated=t.hub!==batch[j].hub
   ;(isolated?a.warnings:a.errors).push('与 '+t.name+' 的 VPC 重叠'+(isolated?'，隔离域互联前需重编址':''))
  })
 })
 return result
}
function assessmentPanel(a,quota=quotaMode){
 const rows=units.map((u,j)=>{
  const total=a.used.sum[j],limit=a.limits[j],unknown=quota===2
  return '<div><small>'+u+'</small><strong>'+total+' / '+(unknown?'未知':limit)+'</strong>'+
   (unknown?'': '<meter min="0" max="'+limit+'" value="'+Math.min(total,limit)+'" class="'+(total>limit?'over':'')+'"></meter>')+
   '<small>本集群 '+a.demand[j]+'</small></div>'
 }).join('')
 return '<section data-assessment><div class="space"><b>资源预评估 · '+a.pool+'</b>'+chip(a.errors.length?'需调整':'样例可容纳',a.errors.length?'err':'ok')+'</div>'+
 '<p class="small">Worker 目标 '+a.target+' 台 · 峰值 '+a.peak+' 台　/　同地域合计需求与合成配额</p><div class="quota">'+rows+'</div>'+
 a.errors.map(x=>note(esc(x),true)).join('')+a.warnings.map(x=>note(esc(x))).join('')+'</section>'
}
