"""Read-only registration evidence and isolated, project-scoped identity drills."""
from datetime import datetime, timezone
import json
import html
from acm_review import PACK
from multi_delivery import signed_archive
from repository import Conflict

STEPS = ['注入故障','查看诊断','核对影响','模拟恢复','重新核验','验证结果']
SCENES = [
    ('UID 变化', 'uid', 'replacement-public-lab', '暂停覆盖原身份', '核对原登记并恢复可信 UID'),
    ('重复注册', 'duplicate', True, '另一别名引用同一 UID', '撤销重复别名'),
    ('API 不可达', 'reachable', False, '保留上次读取记录', '恢复模拟 API 连通性'),
    ('证书过期', 'certificate', False, '停止连接，保留证书校验', '更新模拟证书并检查有效期'),
    ('权限不足', 'readable', False, '读取 kube-system 返回 403', '恢复必要只读权限'),
    ('版本变化', 'version', 'v1.31', '需复核兼容性', '复核并恢复模拟版本'),
    ('ACM 关联异常', 'linked', False, 'Search 与 ManagedCluster 身份冲突', '重新关联 Hub 内身份'),
    ('记录过期', 'ageHours', 48, '超过 24 小时模拟窗口', '重新采集模拟记录'),
]
BASE = dict(uid='direct-public-lab', duplicate=False, reachable=True, certificate=True,
            readable=True, version='v1.30', linked=True, ageHours=1)

def now():
    return datetime.now(timezone.utc).isoformat()

def drills(space, data=None, save=None):
    path = space.folder / 'identity-drills-v2.json'
    state = json.loads(path.read_text()) if path.exists() else dict(
        revision=0, progress=[0]*len(SCENES), events=[], samples=[BASE.copy() for _ in SCENES])
    if data is None:
        return state
    if (not isinstance(data,dict) or set(data) != {'revision','scene','n','confirmed'}
        or any(type(data[k]) is not int for k in ('revision','scene','n'))
        or not 0 <= data['scene'] < len(SCENES)):
        raise ValueError()
    i, n = data['scene'], data['n']
    if (data['revision'] != state['revision'] or n != state['progress'][i]%6+1
        or data['confirmed'] is not (n==4)):
        raise Conflict()
    label, field, bad, reason, repair = SCENES[i]
    sample = state['samples'][i]
    if n == 1:
        sample[field] = bad
    elif n == 4:
        sample[field] = BASE[field]
    if sample != ({**BASE,field:bad} if n<4 else BASE):
        raise Conflict()
    state['revision'] += 1
    state['progress'][i] = n
    state['events'].append(dict(scene=i, fault=label, step=STEPS[n-1], at=now(),
        revision=state['revision'], field=field, value=sample[field], restored=sample==BASE))
    save(path,state)
    return state

def evidence(space, db):
    import registration
    clusters = registration.inventory(db,space.account)['clusters']
    history = [dict(id=i,target=t,phase=p,created=c.isoformat(),updated=u.isoformat(),
                    uid=uid,source=src,logs=logs)
               for i,t,p,c,u,uid,src,logs in db.execute("""
                   SELECT id,target,phase,created_at,updated_at,payload->>'uid',payload->>'source',logs
                   FROM executions WHERE kind='Review' ORDER BY created_at DESC LIMIT 200""")]
    links = [dict(name=x['name'],hub=x['hub'],clusterSet=x['set'],decision=x['decision'],
                  candidate=x['verdict']==0,match='name-only')
             for x in PACK['shared']['cases'][0]
             if any(c['name']==x['name'] and c['source']=='Fixture' for c in clusters)]
    return dict(clusters=clusters,history=history,links=links,drills=drills(space),
                scenes=SCENES,base=BASE,steps=STEPS)

def archive(space, data):
    d = data['drills']
    meta = dict(format='identity-v2',project=space.account,revision=d['revision'],
                exported=now(),verdict='NOT_TESTED',historyLimit=200,
                mapping='shared fixture, name only',fixture=PACK['sha'])
    docs = {'identity.json':meta,'registrations.json':data['clusters'],'reviews.json':data['history'],
            'links.json':data['links'],'drills.json':dict(d,scenes=SCENES,baseline=BASE)}
    files = {k:json.dumps(v,ensure_ascii=False,indent=2).encode() for k,v in docs.items()}
    summary = '<!doctype html><meta charset=utf-8><title>注册身份验收</title><h1>注册身份验收 · '+html.escape(space.account)+'</h1>'
    summary += '<p>NOT_TESTED · 现场未实测 · ACM 仅按样例名称关联 · 最近 200 条身份检查</p>'
    for label,records in [('当前登记',data['clusters']),('检查结果',[{k:v for k,v in t.items() if k!='logs'} for t in data['history']]),('离线演练',d['events'])]:
        summary += '<h2>'+label+'</h2><pre>'+html.escape(json.dumps(records,ensure_ascii=False,indent=2))+'</pre>'
    files['summary.html'] = summary.encode()
    return signed_archive(files,space.signer,'注册身份验收。独立演练与真实登记分开，历史身份取自任务入队记录。')
