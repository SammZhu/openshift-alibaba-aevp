"""Tenant-local group versions and isolated group exercises."""
import hashlib
import html
import json
from acm_review import PACK
from identity_review import now, STEPS
from multi_delivery import signed_archive
from repository import Conflict

SCENES = [
    ('集群错误分组','ali-pay','支付业务','跨云零售','成员归属错误，候选不变','恢复支付业务'),
    ('重复分组名称','组名','开发验证','支付业务','与已有组重名，暂停保存','恢复唯一名称'),
    ('批量保存冲突','提交版本','R2','R1','版本过旧，拒绝整批提交','重新读取 R2 并合并'),
    ('集群 UID 变化','身份','uid-A','uid-B','新身份不能继承旧组','重新核对原 UID'),
    ('集群离线','public-lab','可用','离线','候选由 2 降至 1','恢复模拟连接'),
    ('数据过期','apsara-lab','60 秒','900 秒','超过 300 秒，候选降至 1','刷新观测'),
    ('无匹配调度决策','public-lab','已选中','未选中','候选降至 1，移动分组无法修复','恢复样例决策'),
    ('误操作批量移动','零售 / 支付 / 开发','3 / 2 / 1','5 / 0 / 1','支付组被清空，两成员误移','恢复初始快照')
]

def advance(events, mode, i, actor, expected, confirmed):
    if type(i) is not int or not 0 <= i < len(SCENES):
        raise ValueError()
    past = [x for x in events if x['mode']==mode and x['scene']==i and x['actor']==actor]
    n = len(past)%6+1
    if expected != n or confirmed is not (n==4):
        raise Conflict()
    name,field,base,bad,_,_ = SCENES[i]
    value = bad if n==1 else base if n==4 else past[-1]['value']
    if value != (bad if n<4 else base):
        raise Conflict()
    events.append(dict(actor=actor,mode=mode,source='自动验收' if mode else '人工实操',
        scene=i,name=name,step=n,action=STEPS[n-1],field=field,value=value,
        restored=value==base,at=now(),round=len(past)//6+1))

def process(db,fleet,principal,cmd=None):
    actor=hashlib.sha256(str(principal).encode()).hexdigest()[:12]
    if cmd is not None:
        db.execute("LOCK TABLE fleet_groups IN SHARE ROW EXCLUSIVE MODE")
        db.execute("CREATE TABLE IF NOT EXISTS fleet_group_versions (id int PRIMARY KEY, state jsonb NOT NULL)")
    state=dict(history=[],events=[],revision=0)
    if db.execute("SELECT to_regclass('fleet_group_versions')").fetchone()[0]:
        saved=db.execute('SELECT state FROM fleet_group_versions WHERE id=1').fetchone()
        if saved:
            state=saved[0]
    rows={u:dict(label=l,revision=r) for u,l,r in db.execute('SELECT uid,label,revision FROM fleet_groups')}
    keys={r['metadata']['name']:r['metadata']['uid'] for h in fleet['shared'] for r in h['items'] if r['kind']=='ManagedCluster'}
    cases=PACK['shared']['cases'][0]
    uids=[keys[c['name']] for c in cases]
    current={u:rows.get(u,{}).get('label','') for u in uids}
    hist=state['history']
    def catalog(snapshot):
        return set(snapshot.get('groups', [])) | (set(snapshot['labels'].values()) - {''})

    if not hist or hist[-1]['labels']!=current:
        hist.append(dict(labels=current,groups=sorted((catalog(hist[-1]) if hist else set()) | (set(current.values())-{''})),why='同步已有分组' if hist else '初始快照',actor='system',at=now()))
    if cmd is not None:
        op=cmd['op']
        if op!='legacy' and (cmd['revision']!=state['revision'] or cmd['base']!=rows):
            raise Conflict()
        if op=='manual':
            advance(state['events'],0,cmd['scene'],actor,cmd['step'],cmd['confirmed'])
        elif op=='auto':
            for i in range(len(SCENES)):
                for n in range(1,7):
                    advance(state['events'],1,i,actor,n,n==4)
        elif op in ('legacy','move','restore','create','rename','delete'):
            groups=catalog(hist[-1])
            before=groups.copy()
            if op=='restore':
                r=cmd['version']
                if type(r) is not int or not 1<=r<len(hist):
                    raise ValueError()
                changes=hist[r-1]['labels']
                groups=catalog(hist[r-1])
                why='恢复 R'+str(r)
            elif op in ('create','rename','delete'):
                old_name=cmd.get('source')
                name=cmd.get('name')
                changes={}
                if op!='create':
                    if old_name not in groups or (op=='delete' and old_name in current.values()):
                        raise Conflict()
                    groups.remove(old_name)
                if op!='delete':
                    if (not isinstance(name,str) or not name or name.strip()!=name or
                            not name.isprintable() or len(name)>24 or name in before or name in ('全部','未分组')):
                        raise ValueError()
                    groups.add(name)
                if op=='rename':
                    changes={u:name for u,g in current.items() if g==old_name}
                    why=f'重命名 {old_name} → {name}'
                else:
                    why='新建 '+name if op=='create' else '删除 '+old_name
            else:
                changes=cmd['changes']
                why='调整分组'
            if not isinstance(changes,dict) or (not changes and groups==before) or set(changes)-set(uids):
                raise ValueError()
            target={**current,**changes}
            for u,label in changes.items():
                if not isinstance(label,str) or label.strip()!=label or not label.isprintable() or len(label)>24 or label in ('全部','未分组'):
                    raise ValueError()
                old=rows.get(u,{}).get('revision',0)
                if op=='legacy' and old!=cmd['rev']:
                    raise Conflict()
                if current[u]==label:
                    continue
                db.execute("""INSERT INTO fleet_groups(uid,label,revision,actor) VALUES(%s,%s,1,%s)
                    ON CONFLICT(uid) DO UPDATE SET label=excluded.label,revision=fleet_groups.revision+1,
                    actor=excluded.actor,updated=now()""",(u,label,principal))
                rows[u]=dict(label=label,revision=old+1)
            groups.update(set(target.values())-{''})
            if target!=current or groups!=before:
                hist.append(dict(labels=target,groups=sorted(groups),why=why,actor=actor,at=now()))
        else:
            raise ValueError()
        state['revision']+=1
        db.execute("""INSERT INTO fleet_group_versions VALUES(1,%s::jsonb)
            ON CONFLICT(id) DO UPDATE SET state=excluded.state""",(json.dumps(state),))
    return dict(**state,rows=rows,uids=uids,cases=cases,actor=actor,scenes=SCENES)

def archive(space,d):
    meta=dict(format='groups-v2',project=space.account,revision=len(d['history']),sequence=d['revision'],
              exported=now(),verdict='NOT_TESTED',fixture=PACK['sha'])
    docs={'groups.json':meta,'members.json':d['history'][-1]['labels'],'eligibility.json':d['cases'],
          'history.json':d['history'],'drills.json':d['events']}
    files={k:json.dumps(v,ensure_ascii=False,indent=2).encode() for k,v in docs.items()}
    summary='<!doctype html><meta charset=utf-8><title>分组验收</title><h1>分组验收 · 共享 Hub · NOT_TESTED</h1>'
    for name in ('groups.json','members.json','history.json','drills.json'):
        summary+='<h2>'+name+'</h2><pre>'+html.escape(files[name].decode())+'</pre>'
    files['summary.html']=summary.encode()
    return signed_archive(files,space.signer,'分组验收 · 共享 Hub 离线样例，历史与演练按项目记录。')
