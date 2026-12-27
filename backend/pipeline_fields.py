"""Only bounded, non-secret inputs for the installation projection."""
from task_graph import schedule

FIELDS = [
    ('method','installation_method','安装方式','决定 ISO 准备、控制面引导和安装路径。', ['Assisted','Agent-based']),
    ('region','region','地域','选择当前环境的资源池，需重新核对库存。',['cn-wulanchabu','cn-hangzhou']),
    ('domain','base_domain','基础域名','与集群名组合，用于 API 和应用域名。',['example.test','lab.example.test']),
    ('net','vpc_cidr','VPC 网段','节点所在的网络范围，需核对路由冲突。',list(range(16))),
    ('zone','worker_zone_count','可用区数','决定 Worker 池数量。',[1,2,3]),
    ('rep','replicas_per_zone','每区副本','每个池的目标 Worker 数。',[1,2,3]),
    ('model','worker_instance_type','Worker 规格','每台 Worker 的实例规格，受资源池限制。',[1,2]),
    ('size','system_disk_size','系统盘 GiB','控制节点系统盘容量，独立于安装盘。',[120,160,200]),
    ('network','Portal.network','镜像接入','jump 使用跳板机，helper 复用已有环境，peering 使用对等连接。',['jump']),
    ('ccm','ccm_enabled','云控制器','专有云启用时镜像构建范围延伸至 08d。',[True,False]),
    ('disk','csi_disk_enabled','CSI 云盘','停用时取消云盘验收和回归检查。',[True,False]),
    ('nas','csi_nas_enabled','CSI NAS','控制文件存储驱动，与云盘分别设置。',[True,False]),
    ('verify','Portal.verify','验收范围','云盘模拟验收增加 13-csi-smoke。',[0,1]),
]


def schema(private):
    overrides = dict(method=['Agent-based'], region=['apsara-lab'], zone=[1,2], model=[1],
                     network=['helper','peering']) if private else {}
    return [dict(key=k,name=n,label=l,help=h,choices=overrides.get(k,opts))
            for k,n,l,h,opts in FIELDS]


def project(item, changes):
    fields = schema(item['route']['domain']=='apsara')
    if type(changes) is not dict or set(changes) != {f['key'] for f in fields}:
        raise ValueError()
    for field in fields:
        value=changes[field['key']]
        if not any(type(value) is type(x) and value==x for x in field['choices']):
            raise ValueError()
    if changes['verify'] and not changes['disk']:
        raise ValueError()
    item.update(method=changes['method'],region=changes['region'],domain=changes['domain'],
                vpc='10.%d.0.0/16'%changes['net'],workers=changes['zone']*changes['rep'],
                ccm=changes['ccm'],network=changes['network'],systemDisk=changes['size'],
                diskTest=bool(changes['verify']))
    driver=item['driver']['spec']
    driver['disk'].update(enabled=changes['disk'],defaultStorageClass=changes['disk'])
    driver['nas']['enabled']=changes['nas']
    item['pools']=[dict(name='caworkers-'+z,replicas=changes['rep']) for z in 'abc'[:changes['zone']]]
    machine=item['machine']['spec']['template']['spec']
    machine['regionID']=changes['region']
    if item['route']['domain']=='public':
        machine['instanceType']=['ecs.g7.xlarge','ecs.g7.2xlarge'][changes['model']-1]
    variables=dict(installation_method=item['method'],ccm_enabled=item['ccm'],
                   csi_disk_enabled=changes['disk'],oadp_enabled=False)
    tasks=schedule(item['route']['domain']=='apsara',variables,
                   dict(sync=1,source=0,checks=int(changes['disk'])),0,5,False,item['diskTest'],False)
    item['stages']=[[t['kind'] for t in tasks if t['stage']==i and t['kind']!='acm'] for i in range(6)]
    return {f['name']:item['vpc'] if f['key']=='net' else machine['instanceType'] if f['key']=='model' else changes[f['key']] for f in fields}
