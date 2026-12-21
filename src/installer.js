const names=['阿里云公有云','Apsara 专有云']
const paths={cloud:'M6 19a5 5 0 0 1-1-10 7 7 0 0 1 13 2 4 4 0 0 1 0 8Z',office:'M3 21h18M5 21V4h10v17m0-12h5v12M8 8h3m-3 4h3m-3 4h3',hub:'M9 3h6v6H9zM2 16h6v6H2zm14 0h6v6h-6zM12 9v4m-7 3v-3h14v3',server:'M3 3h18v7H3zm0 11h18v7H3zM7 6.5h1M7 17.5h1',disk:'M3 6c0-5 18-5 18 0s-18 5-18 0v12c0 5 18 5 18 0V6M3 12c0 5 18 5 18 0',check:'m5 12 4 4L20 5',code:'m8 6-6 6 6 6m8-12 6 6-6 6M14 3l-4 18',guard:'M12 2 3 6v5q0 7 9 11 9-4 9-11V6Z M8 12l3 3 5-6',box:'M12 2 3 7v10l9 5 9-5V7ZM3 7l9 5 9-5m-9 5v10',net:'M12 3v5m-8 4V8h16v4M2 13h5v7H2zm15 0h5v7h-5z',clock:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M12 6v6l4 2'}
const icon=(key,n=18)=>'<svg aria-hidden="true" width="'+n+'" height="'+n+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="'+paths[key]+'"/></svg>'
const defaults=()=>({rep:[1,2],zones:[2,1],net:[0,1]})
const sections=['设置安装范围','准备镜像','创建集群','配置云组件','接入 Worker','验证平台']
const opts=(...a)=>a.map(x=>[x,x])
const binary=[[true,'启用'],[false,'关闭']]
const options={
 installation_method:opts('Assisted','Agent-based'),openshift_version:opts(...releaseOptions.config.openshift_version),
 base_domain:opts('example.test','lab.example.test'),
 region:opts('cn-wulanchabu','cn-hangzhou','apsara-lab'),mirror_enabled:[[true,'启用 · split']],
 mirror_data_disk_size:[200,300,500].map(v=>[v,v+' GiB']),agent_iso_build:opts('mirror-ecs','container'),
 system_disk_size:[[120,'120 GiB'],[160,'160 GiB'],[200,'200 GiB']],install_disk_size:[[100,'100 GiB'],[120,'120 GiB']],
 system_disk_category:opts('cloud_essd','cloud_pperf'),control_plane_count:[[3,'3 台 · HA']],
 ccm_enabled:binary,csi_disk_enabled:binary,csi_nas_enabled:binary,oadp_enabled:binary,
 worker_zone_count:opts(1,2,3),replicas_per_zone:opts(1,2,3),worker_namespace:opts('capa-workers'),
 worker_warn_before_seconds:[[1800,'30 分钟'],[3600,'60 分钟']],worker_renew_before_seconds:[[600,'10 分钟'],[900,'15 分钟']],
 vpc_cidr:Array.from({length:16},(_,j)=>j).map(n=>[n,'10.'+n+'.0.0/16']),smoke:[[false,'不加入演练'],[true,'加入演练 · 单独授权']],app:binary,
 profile:[[0,'未选择'],[1,'示例 · 云平台只读身份'],[2,'示例 · 隔离实验身份']]
}
const initial=i=>({cluster_name:i?'apsara-lab':'public-lab',base_domain:'example.test',region:i?'apsara-lab':'cn-wulanchabu',installation_method:i?'Agent-based':'Assisted',openshift_version:releaseOptions.config.openshift_version[0],profile:0,mirror_enabled:true,mirror_data_disk_size:200,agent_iso_build:'mirror-ecs',system_disk_size:120,install_disk_size:100,system_disk_category:i?'cloud_pperf':'cloud_essd',control_plane_count:3,ccm_enabled:true,csi_disk_enabled:true,csi_nas_enabled:true,oadp_enabled:false,worker_namespace:'capa-workers',worker_warn_before_seconds:1800,worker_renew_before_seconds:900,smoke:false})
let configs=[],section=0,book='platform-regression'
const runOptions={
 start:['从环境准备开始','从创建集群继续','从安装云组件继续','从接入 Worker 继续','仅验证现有集群'],
 end:['','镜像验证完成','集群安装完成','云组件就绪','Worker 接入完成','平台验证完成'],
 source:['自动复用匹配的镜像包','强制重新构建','使用已预置的镜像包'],
 restore:['优先恢复匹配的快照','使用空盘重新导入'],
 snapshot:['验证后按条件创建快照','不创建快照'],
 offline:['联网核对源码','使用预置源码'],
 sync:['同步并核对组件版本','核对预置版本'],
 tool:['准备完整安装工具','仅获取 oc 客户端'],
 iso:['继承环境配置','在镜像主机构建','在操作机容器构建'],
 workerSource:['按版本获取系统镜像','使用本地镜像文件'],
 override:['沿用集群配置','每区 1 台','每区 2 台','每区 3 台','每区 4 台'],
 model:['沿用集群配置','ecs.g7.xlarge','ecs.g7.2xlarge'],
 privateModel:['沿用集群配置','ecs.g7x-k25-c1m2.2xlarge'],
 checks:['仅检查版本兼容性','只读回归检查','隔离环境实机回归'],
 smoke:['不安排额外测试','云盘和快照','负载均衡与连通性','存储和负载均衡'],
 nas:['根据服务可用性判断','跳过 NAS 探测'],
 attempts:['60 次','90 次','120 次'],delay:['5 秒','10 秒','20 秒'],
 pool:['caworkers-a','caworkers-b','caworkers-c']
}
Object.assign(runOptions,{emu:['自动探测','强制软件模拟','使用硬件加速'],priv:['自动检查','启用','关闭'],scale:['不附加弹性伸缩注解','启用伸缩注解'],min:['0','1','2'],max:['3','5','8'],capacity:['4 核 · 16 GiB','8 核 · 16 GiB','8 核 · 32 GiB'],cli:['oc','kubectl'],wait:['180 秒','240 秒','300 秒']})
const newRun=()=>Object.assign(Object.fromEntries(Object.keys(runOptions).map(k=>[k,0])),{end:5,checks:1,attempts:1,delay:1})
let plans=[newRun(),newRun()],tech=false
const first=r=>[0,2,3,4,5][r.start]
const active=(i,j)=>j>=first(plans[i])&&j<=plans[i].end
const perZone=i=>plans[i].override||s.rep[i]
const nowWorkers=i=>perZone(i)*s.zones[i]
const esc=v=>String(v).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const s=defaults()
const workers=i=>s.rep[i]*s.zones[i],network=i=>'10.'+s.net[i]+'.0.0/16'
function button(action,label,primary=false,disabled=false,extra=''){
 return '<button type="button" data-action="'+action+'" '+(primary?'class="primary" ':'')+(disabled?'disabled ':'')+extra+'>'+label+'</button>'
}
function field(label,key,options,val){
 return '<label>'+label+'<select data-field="'+key+'">'+options.map(([k,t])=>'<option value="'+k+'" '+(k===val?'selected':'')+'>'+t+'</option>').join('')+'</select></label>'
}

function values(i){
 const c=configs[i],n='10.'+s.net[i]+'.',v={cloud_platform:i?'apsara':'public',cluster_topology:'ha',compute_count:0,csi_managed:true}
 for(const k in c)if(!['profile','smoke','region','agent_iso_build'].includes(k))v[k]=c[k]
 if(!i){v.enable_jump_host=true;v.region=c.region}
 if(c.installation_method==='Agent-based')v.agent_iso_build=c.agent_iso_build
 Object.assign(v,{vpc_cidr:network(i),public_subnet_cidr:n+'0.0/20',private_subnet_cidr:n+'16.0/20',private_subnet_cidr2:n+'32.0/20',private_subnet_cidr3:n+'48.0/20',mirror_private_ip:n+'16.4',worker_zone_count:s.zones[i],replicas_per_zone:s.rep[i]})
 if(c.installation_method==='Agent-based')Object.assign(v,{rendezvous_ip:n+'16.5',ingress_vip:n+'16.6'})
 return v
}
const stIcons=['guard','box','net','disk','server','check']
const zoneLabel=i=>i?'专有云示例按单可用区规划，其他布局须核对现场库存。':'实际容量取决于可用区库存。'
function checks(i){
 const r=plans[i],c=configs[i],disk=c.csi_disk_enabled&&[1,3].includes(r.smoke),lb=c.ccm_enabled&&[2,3].includes(r.smoke)
 return {disk,lb,reg:c.csi_disk_enabled?r.checks:0}
}
const regLabel=i=>runOptions.checks[checks(i).reg]
function plan(i){
 const r=plans[i],c=configs[i],agent=c.installation_method==='Agent-based',run=Array.from({length:6},()=>[])
 const {disk,lb,reg}=checks(i)
 const add=(idx,title,detail,file,params={},status='计划',needs=[])=>{if(active(i,idx))run[idx].push({title,detail,file,params,status,needs,idx,i})}
 const aps=(from,to,vars={})=>({apsara_from:from,apsara_to:to,...vars})
 const target='〈独立核对的集群 ID〉'
 if(i)add(0,'准备操作机并预检','安装工具、检查端点和访问权限','site-apsara',aps('00a','00',{operator_oc_only:!!r.tool}))
 if(!i&&!r.sync)add(0,'同步组件源码','准备固定版本的计算与存储组件','platform-sync')
 add(0,'核对版本组合','OpenShift '+c.openshift_version+' · CAPA v0.1.26 · CSI v0.1.16','platform-versions')
 if(!i)add(0,'检查安装环境','检查工具、身份、云服务及权限','00-preflight')
 const mirror={mirror_restore_from_snapshot:!r.restore,mirror_snapshot_enabled:!r.snapshot}
 if(i){
 const bake=r.source===2?{apsara_skip:['mirror-build']}:{mirror_build_force:r.source===1}
 add(1,'准备并校验镜像仓库',runOptions.source[r.source]+' · '+runOptions.restore[r.restore],'site-apsara',aps('mirror-build','05',{...bake,...mirror}),r.source===2?'核对预置包':'计划')
 add(1,'构建专有云组件镜像','计算、存储'+(c.ccm_enabled?'和云控制器':'')+' · 在集群创建前完成','site-apsara',aps('08b',c.ccm_enabled?'08d':'08c',{platform_build_offline:!!r.offline}))
 }else{
 if(r.source!==2)add(1,'准备离线镜像包',runOptions.source[r.source],'mirror-build',{mirror_build_force:r.source===1})
 if(!agent){
 add(1,'生成安装介质','获取 Assisted Installer 发现镜像','01-prepare-iso')
 add(1,'导入启动镜像','上传对象存储并导入 ECS','02-import-image')}
 add(1,'创建镜像基础设施',runOptions.restore[r.restore],'03-create-mirror-stack',{mirror_restore_from_snapshot:!r.restore})
 add(1,'同步私有仓库',r.source===2?'核对预置镜像包后导入':'导入已准备的镜像包','04-prepare-mirror')
 add(1,'验证镜像可用性',runOptions.snapshot[r.snapshot],'05-verify-mirror',{mirror_snapshot_enabled:!r.snapshot})
 }
 const iso=agent&&r.iso?{agent_iso_build:r.iso===1?'mirror-ecs':'container'}:{}
 if(i)add(2,'部署控制平面并安装系统','创建网络与主机 → 生成引导镜像 → 重装系统 → 登记集群','site-apsara',aps('06','07',iso))
 else{
 add(2,'创建控制平面与负载均衡',network(i)+' · 3 台控制节点','06-create-cluster-stack')
 if(agent){
 add(2,'生成节点引导镜像','绑定网卡与主机名','06a-build-agent-iso',iso)
 add(2,'更换系统盘并引导节点','按已登记的主机信息重新引导','06b-reimage-masters',{},'需确认')}
 add(2,'完成安装并登记集群',c.installation_method+' · 核对集群身份',agent?'07-install-cluster-agent':'07-install-cluster')
 }
 const audit=j=>add(j,'审计安装安全基线','检查 OLM 和现有存储组件归属','platform-security-audit',{},'只读')
 audit(2)
 if(first(r)===3||first(r)===4)audit(first(r))
 if(c.oadp_enabled){
 add(3,'准备备份订阅','只准备手工订阅，须另行审批安装计划','platform-oadp',{oadp_action:'prepare',oadp_confirm_cluster:target},'需确认',['集群 ID'])
 add(3,'人工批准备份安装计划','核对订阅来源、通道与安装计划',null,{},'人工审批')}
 if(i)add(3,'安装计算和存储组件','先安装集群生命周期控制器，再部署云组件','site-apsara',aps('08a','08'))
 else{
 add(3,'安装集群生命周期控制器','核对资源归属与升级影响','08a-capi-core')
 add(3,'部署计算与存储组件','应用存储配置并等待控制器就绪','08-deploy-post-install')}
 const boot=r.workerSource?{rhcos_qcow:'〈操作机上已核对的镜像路径〉'}:{}
 if(r.emu)boot.bootimage_force_tcg=r.emu===1
 if(r.priv)boot.bootimage_become=r.priv===1
 add(4,'准备 Worker 系统镜像',runOptions.workerSource[r.workerSource],i?'site-apsara':'10-prepare-worker-bootimage',i?aps('10','10',boot):boot,r.workerSource?'待补路径':'计划',r.workerSource?['本地镜像路径']:[])
 add(4,'登记专用管理身份','初次创建前核对集群 ID 和权限，续跑时先检查已有身份','platform-worker-client',r.start===3?{}:{worker_client_action:'create',worker_confirm_cluster:target},r.start===3?'只读核验':'需确认',r.start===3?[]:['集群 ID'])
 const size=r.override?{replicas_per_zone:r.override}:{}
 const m=i?'privateModel':'model'
 if(r[m])size.worker_instance_type=runOptions[m][r[m]]
 if(r.scale)Object.assign(size,{autoscale_enabled:true,autoscale_min:r.min,autoscale_max:[3,5,8][r.max],autoscale_cpu:[4,8,8][r.capacity],autoscale_memory:['16Gi','16Gi','32Gi'][r.capacity]})
 add(4,'配置 Worker 池',s.zones[i]+' 个区 × 每区 '+perZone(i)+' 台，目标 '+nowWorkers(i)+' 台',i?'site-apsara':'12-capa-machinedeployment',i?aps('12','12',size):size,'会变更资源')
 if(disk)add(5,'验证云盘读写与快照',c.csi_nas_enabled?runOptions.nas[r.nas]:'未启用 NAS 驱动','13-csi-smoke',r.nas||!c.csi_nas_enabled?{csi_smoke_nas:false}:{},'可能计费')
 if(lb){
 add(5,'验证负载均衡服务','检查服务创建和资源清理','14-ccm-smoke',{lb_wait_seconds:[180,240,300][r.wait]},'可能计费')
 add(5,'验证业务连通性','成功后清理测试服务，失败时复核残留','15-ccm-dataplane',{ccm_keep:false},'可能计费')}
 add(5,'核对组件兼容性','离线渲染并检查固定版本组合','platform-compatibility',{compatibility_cli:runOptions.cli[r.cli]},'只读')
 if(reg){
 const live=reg===2,params={regression_mode:live?'live':'inspect',regression_retries:[60,90,120][r.attempts],regression_delay:[5,10,20][r.delay],regression_worker_source:runOptions.pool[r.pool]}
 if(live)Object.assign(params,{regression_isolated:'〈待确认环境隔离〉',regression_confirm_platform:i?'apsara':'public',regression_confirm_cluster:target,regression_test_image:'〈已核准的镜像地址及 SHA256 摘要〉'})
 add(5,regLabel(i),live?'创建临时 ECS、两块云盘和快照，短时变更 CSI 开关':'检查控制器、集群归属与就绪状态','platform-regression',params,live?'单独授权':'只读',live?['隔离确认','集群 ID','测试镜像摘要']:[])
 }
 add(5,'查看已登记的验收记录','只读取已有证据，本次演练不登记通过','platform-acceptance',{},'只读')

 if(r.end===5){
   add(5,'核对 ACM 管理状态','核对 Hub 归属、集群可用性、策略和选择结果',null,{},'模拟观测')
   if(gitops)add(5,'验证应用发布与回退','核对目标、应用版本、健康状态与回退结果',null,{},'模拟交付')
 }
 return run
}
const listFor=i=>plan(i).flat()

function technical(item){
 const {file,title,params,needs}=item
 if(!file)return '<div class="techrow">'+title+' · 无自动执行命令</div>'
 if(!admitted(item,item.i))return '<div class="warn">未通过白名单检查</div>'
 const command=JSON.stringify({stage:item.idx+1,task:file,parameters:params},null,2)
 return '<div class="techrow"><b>'+title+'</b>'+(needs.length?'<span class="warn"> · 待补 '+needs.join('、')+'</span>':'')+'<pre class="yaml">'+esc(command)+'</pre></div>'
}
function flowline(item,j,flag=item.status){
 return '<div class="flowline"><span class="ord">'+String(j+1).padStart(2,'0')+'</span><span class="label">'+item.title+'<span class="extra">'+item.detail+'</span></span><span class="flag '+(flag.includes('需')||flag.includes('待')||flag.includes('授权')||flag.includes('计费')?'pending':'')+'">'+flag+'</span></div>'
}
function inputs(i,j){
 const c=configs[i],r=plans[i],agent=c.installation_method==='Agent-based',ch=checks(i)
 const choose=(label,key,vals,val,locked=false)=>'<label>'+label+'<select data-field="'+key+'" '+(locked?'disabled':'')+'>'+vals.map(([k,v])=>'<option value="'+k+'" '+(k===val?'selected':'')+'>'+v+'</option>').join('')+'</select></label>'
 const run=(k,t)=>choose(t,'run-'+k,runOptions[k].map((v,n)=>[n,v]).filter(([n])=>k!=='end'||n>=Math.max(1,first(r))),r[k])
 function config(k,label,lock=false){
 const val=({worker_zone_count:s.zones[i],replicas_per_zone:s.rep[i],vpc_cidr:s.net[i],app:s.app})[k]??c[k]
 const opts=options[k].map(([v,t],n)=>[n,t]).filter(([n])=>k!=='region'||(i?n===2:n!==2))
 return choose(label,'opt-'+k,opts,options[k].findIndex(x=>x[0]===val),lock||opts.length===1)
 }
 const wrap=(title,desc,fields)=>fields?'<div class="group-label">'+title+'<small>'+desc+'</small></div><div class="formgrid">'+fields+'</div>':''
 let base='',once='',hint=''
 if(j===0){
 base=config('installation_method','安装方式',!!i)+config('region',i?'地域占位':'地域示例')+config('profile','凭据引用 · 样例')
 once=run('start','从哪里开始')+run('end','执行到哪一步')+(first(r)===0?(i?run('tool','操作机工具'):run('sync','组件源码')):'')
 hint=first(r)===0?'安装范围包含 '+listFor(i).length+' 项任务。'+(r.end<5?'到达选定阶段后暂停。':'验证结果需另行核对。'):'续跑前必须核对独立安装目录和上次完成记录。'+(first(r)===4?'已有 Worker 管理身份须有效。':'')
 }
 if(j===1){
 base=config('mirror_data_disk_size','镜像数据盘容量')+config('system_disk_category','系统盘类型')
 once=run('source','镜像包来源')+run('restore','仓库恢复策略')+run('snapshot','镜像数据盘快照')+(i?run('offline','组件镜像构建'):'')
 hint=(r.source===2?'跳过镜像包构建，需核对已上传的对象、版本和摘要。':'镜像包构建和仓库恢复分别控制。')+(!r.restore?'没有匹配快照时会重新导入。':'')
 }
 if(j===2){
 base=config('vpc_cidr','VPC 地址段')+config('base_domain','基础域名')+config('system_disk_size','系统盘容量')+config('install_disk_size','安装盘容量')+(agent?config('agent_iso_build','默认引导镜像构建位置'):'')
 once=agent?run('iso','本次引导镜像构建位置'):''
 hint='3 台控制节点 · '+network(i)+' · '+(agent?'按网卡信息生成镜像并重装系统。':'通过 Assisted Installer 安装。')+'完成后先审计 OLM。'
 }
 if(j===3){
 base=config('ccm_enabled','云控制器')+config('csi_disk_enabled','云盘驱动')+config('csi_nas_enabled','NAS 驱动')+config('oadp_enabled','OADP 备份')
 hint=(c.oadp_enabled?'准备订阅需要核对集群 ID，并在安装云组件前人工批准。':'备份订阅未启用。')+(i&&c.ccm_enabled?'需核对 SLB 端点。':'')+(i&&c.csi_nas_enabled?'缺少 NAS 端点时跳过 NAS。':'')+'此处仅规划新装。'
 }
 if(j===4){
 base=config('worker_zone_count','目标可用区数')+config('replicas_per_zone','每区默认副本')+config('worker_warn_before_seconds','凭据过期预警')+config('worker_renew_before_seconds','凭据续期窗口')
 once=run('override','每区副本 · 本次覆盖')+run(i?'privateModel':'model','Worker 实例规格')+run('workerSource','系统镜像来源')+run('emu','镜像构建加速')+run('priv','构建时提权')+run('scale','弹性伸缩')+(r.scale?run('min','每区最小台数')+run('max','每区最大台数')+run('capacity','容量提示 · 需匹配实例规格'):'')
 hint='默认 '+workers(i)+' 台 → 本次目标 '+nowWorkers(i)+' 台。'+(r.override?'覆盖值不写回默认配置，后续运行可能重新调整池规模。':'')+zoneLabel(i)
 }
 if(j===5){
 once=run('cli','离线渲染工具')+(ch.lb?run('wait','负载均衡等待时间'):'')+run('smoke','附加功能测试')+(c.csi_disk_enabled?run('checks','回归方式'):'')+(ch.disk&&c.csi_nas_enabled?run('nas','NAS 读写'):'')+(ch.reg?run('pool','源 Worker 池')+run('attempts','重试次数')+run('delay','重试间隔'):'')
 hint=(!c.csi_disk_enabled?'云盘驱动未启用，排除云盘验证与组合回归。':'')+(!c.ccm_enabled?'云控制器未启用，排除负载均衡测试。':'')+(ch.reg===2?'实机回归仅供隔离集群，需确认集群 ID、平台、隔离条件和镜像摘要，暂停并发发布。':'本次不登记实机通过。')+((ch.lb||ch.disk)?'附加测试会创建计费资源。':'')
 }
 return '<div class="scopebar" aria-live="polite">'+icon(stIcons[j],20)+'<span>'+hint+'</span></div>'+
 wrap('本次执行参数','只影响这次计划',once)+
 (!once?'<div class="quiet">'+(j===3&&c.oadp_enabled?'备份准备动作由此步骤生成，集群 ID 待现场确认。':'当前路径沿用环境配置，无需额外传参。')+'</div>':'')+
 wrap('环境配置','作为后续运行的默认值',base)
}
function guide(i){
 const r=plans[i],j=section,items=plan(i)[j]
 return '<div class="space"><h2>'+sections[j]+'</h2><span class="quiet">'+installation.stages[j].risk+' · 步骤 '+(j+1)+' / 6</span></div>'+
 inputs(i,j)+'<div class="group-label">步骤任务 <small>'+(items.length?items.length+' 项 · 尚未执行':'不在本次范围内')+'</small></div>'+
 items.map((t,n)=>flowline(t,n)).join('')+
 '<details id="technical" class="technical" '+(tech?'open':'')+'><summary>技术详情 · 本步白名单参数</summary>'+
 '<div class="extra">仅供核对，不生成执行命令。所有现场占位均须另行确认。</div>'+
 items.map(technical).join('')+
 '<div class="line">'+button('yaml','查看环境配置')+button('index','执行参数目录')+'</div></details>'
}
