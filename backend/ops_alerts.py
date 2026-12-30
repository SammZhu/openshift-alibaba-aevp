"""Local north monitoring. Only numeric counters and event metadata are retained."""
import copy
import json
import os
from pathlib import Path
import threading
import time

DEFAULT = [
    ['主机 CPU','%',85,300,75,180,2,96],
    ['内存使用率','%',85,180,75,120,2,92],
    ['磁盘使用率','%',80,60,75,60,1,90],
    ['PG 阻塞',' 个',1,30,0,30,2,4],
    ['I/O 等待','%',15,60,5,30,1,30],
    ['采样延迟',' 秒',60,30,20,30,3,120],
    ['接口失败',' 个',1,30,0,30,3,1],
    ['容器异常',' 个',1,30,0,30,2,2],
]
LOCK = threading.RLock()
PATH = Path('artifacts/web/north/ops-alerts-v1.json')
LEVELS = ['信息','警告','严重','紧急']


def fresh():
    return dict(rules=copy.deepcopy(DEFAULT), active={}, logs=[], notices=[], quiet={},
                windows=[], serial=0, clock=int(time.time()), revision=0, last={}, values=[None]*8)


def log(s,i,kind,desc,at=None):
    s['logs'].insert(0,dict(i=i,t=at or s['clock'],type=kind,desc=desc,
                        id=s['active'].get(str(i),{}).get('id')))
    del s['logs'][2000:]


def notify(s,i,msg,t):
    if s['quiet'].get(str(i),0)>t or any(w['i'] in (-1,i) and w['a']<=t<w['b'] for w in s['windows']):
        log(s,i,'通知抑制',msg,t)
        return
    s['notices'].insert(0,dict(t=t,msg=DEFAULT[i][0]+' · '+msg,id=s['active'][str(i)]['id'],read=False))
    del s['notices'][500:]
    log(s,i,'站内通知',msg,t)


def feed(s,i,v,t,gap=45):
    key=str(i)
    last=s['last'].get(key,0)
    if t<=last:
        return
    s['last'][key]=t
    s['values'][i]=v
    a=s['active'].get(key)
    _,unit,hi,d,lo,r,level,_=s['rules'][i]
    if a and (t-last>gap or v is None):
        if not a.get('fired'):
            log(s,i,'观察中断','采样缺口',t)
            del s['active'][key]
            a=None
        else:
            a.pop('rec',None)
            a['phase']='告警中'
    if v is None:
        return
    if not a:
        if v<hi:
            return
        s['serial']+=1
        a=s['active'][key]=dict(id=s['serial'],i=i,start=t,l=level,phase='待确认',hits=0)
        log(s,i,'首次越限',f'{v}{unit} ≥ {hi}{unit}',t)
    a['v']=v
    if not a.get('fired'):
        if v<hi:
            log(s,i,'未持续','未达到持续时间',t)
            del s['active'][key]
        elif t-a['start']>=d:
            a.update(fired=t,phase='告警中')
            log(s,i,'触发',f'{LEVELS[level]} · 持续至少 {d} 秒',t)
            notify(s,i,'触发 · '+LEVELS[level],t)
    elif v<=lo:
        if 'rec' not in a:
            a.update(rec=t,phase='恢复观察')
            log(s,i,'恢复观察',f'≤ {lo}{unit}',t)
        if t-a['rec']>=r:
            log(s,i,'已恢复',f'持续至少 {r} 秒，合并 {a["hits"]} 次',t)
            s['notices']=[n for n in s['notices'] if n['id']!=a['id']]
            notify(s,i,'已恢复',t)
            del s['active'][key]
    else:
        if a.pop('rec',None):
            a['phase']='告警中'
            log(s,i,'恢复中断','继续跟踪',t)
        if v>=hi:
            a['hits']+=1
            if a['hits']==1 or a['hits']%60==0:
                log(s,i,'重复合并',f'累计 {a["hits"]} 次',t)


def check(ok):
    if not ok:
        raise ValueError('invalid action')


def action(s,p,sim):
    op=p['op']
    i=p.get('i',0)
    check(type(i) is int and 0<=i<8)
    key=str(i)
    a=s['active'].get(key)
    q=s['rules'][i]
    t=s['clock']
    if op=='rule':
        hi,d,lo,r,l=p['params']
        check(not a and all(type(x) is int for x in (hi,d,lo,r,l)))
        check(0<=lo<hi<=[100,100,100,100,100,3600,3,12][i] and 0<=l<=3)
        check(all(15<=x<=3600 and x%15==0 for x in (d,r)))
        q[2:7]=[hi,d,lo,r,l]
        log(s,i,'更新策略',f'≥ {hi} 持续 {d}s，≤ {lo} 恢复 {r}s · {LEVELS[l]}')
    elif op=='step':
        mode=p['mode']
        check(sim and mode in (0,1,2,3,4))
        check((mode==0 and not a) or (mode==1 and a and not a.get('fired')) or
              (mode in (2,3,4) and a and a.get('fired')))
        v=q[4] if mode>=3 else max(q[2],q[7])
        duration=[15,q[3],15,q[5]+15,15][mode]
        for delta in range(15,duration+1,15):
            s['clock']=t+delta
            feed(s,i,v,t+delta,10**12)
    elif op=='quiet':
        s['quiet'][key]=t+1800 if p['enable'] else 0
        log(s,i,'静默 30 分钟' if p['enable'] else '解除静默','只抑制通知')
    elif op=='window':
        scope,delay,duration=p['params']
        check(all(type(x) is int for x in (scope,delay,duration)))
        check(-1<=scope<8 and 0<=delay<=720 and 1<=duration<=720)
        s['windows']=[w for w in s['windows'] if w['b']>t]
        check(len(s['windows'])<64)
        s['windows'].append(dict(i=scope,a=t+60*delay,b=t+60*(delay+duration)))
        log(s,scope,'安排维护',f'{delay} 分钟后开始，持续 {duration} 分钟')
    elif op=='cancel':
        j=p['index']
        check(type(j) is int and 0<=j<len(s['windows']))
        log(s,s['windows'].pop(j)['i'],'取消维护','工程师')
    elif op=='ack':
        check(a and a.get('fired') and a['id']==p['id'] and not a.get('ack'))
        a['ack']=True
        s['notices']=[n for n in s['notices'] if n['id']!=a['id']]
        log(s,i,'已确认','north 工程师')
    elif op in ('read-one','dismiss'):
        check(type(p.get('id')) is int and type(p.get('t')) in (int,float))
        matches=[n for n in s['notices'] if (n['id'],n['t'])==(p['id'],p['t'])]
        check(len(matches)==1)
        if op=='dismiss':
            check(matches[0]['read'])
            s['notices'].remove(matches[0])
        else:
            matches[0]['read']=True
    elif op=='read':
        for n in s['notices']:
            n['read']=True
    else:
        raise ValueError('unknown action')
    s['revision']+=1


def read(path,default):
    try:
        return json.loads(Path(path).read_text())
    except FileNotFoundError:
        return default


def runtime_tick(s,t):
    try:
        data=read('/tmp/ae-runtime.json',None)
        if data is None and 'runtime' not in s:
            return 0
        if (0<=t-data['at']<=45 and data['at']>=s['last'].get('7',0)
                and data['rows'] and data['count']==sum(len(r['faults']) for r in data['rows'])):
            s['runtime']=data
            feed(s,7,data['count'],data['at'])
            return 0
    except (ValueError,OSError,KeyError,TypeError):
        pass
    since=s.get('runtime',{}).get('since',t-45)
    s['runtime']={'stale':True,'since':since}
    feed(s,7,None,t)
    return t-since


def process(p=None,tick=False):
    with LOCK:
        db=read(PATH,None)
        if db is None:
            db={'live':fresh(),'drill':fresh()}
        s=db['live']
        t=s['clock']=int(time.time())
        if tick:
            rows=read('/tmp/ae-perf-900.json',{}).get('samples',[])
            for x in rows:
                if 0<=t-x['t']<=45:
                    for i,v in enumerate([x['cpu'],x['mem'],x['disk'],x['db'][1],x['wait']]):
                        feed(s,i,v,x['t'])
            base=rows[-1]['t'] if rows else s.setdefault('missing',t)
            if rows:
                s.pop('missing',None)
            feed(s,5,max(runtime_tick(s,t),t-base),t)
            o=read('/tmp/ops09.json',{})
            s['opsStale']=True
            if o:
                period=read('/tmp/ops09-policy.json',{}).get('minutes',15)*60
                nodes=o['nodes']
                s['ops']=dict(at=o['at'],cpu=o['host']['cpu'],disk=o['host']['disk'],
                    nodes=[[n.get('http'),sum(c[1]=='running' and c[3]!='true' for c in n['containers']),
                            sum(map(bool,n['git'].values())),len(n['issues'])] for n in nodes])
                if 0<=t-o['at']<=period+120:
                    s['opsStale']=False
                    feed(s,6,sum(n.get('http')!=200 for n in nodes),o['at'],period+120)
                    if "runtime" not in s:
                        feed(s,7,max(0,12-sum(c[1]=='running' and c[3]!='true' for n in nodes for c in n['containers'])),o['at'],period+120)
            s['heartbeat']=t
        if p is not None:
            check(p['scope'] in ('live','drill'))
            target=db[p['scope']]
            check(p['revision']==target['revision'])
            action(target,p,p['scope']=='drill')
        if tick or p is not None:
            tmp=PATH.with_suffix('.new')
            tmp.write_text(json.dumps(db,ensure_ascii=False))
            os.replace(tmp,PATH)
        return db


def start():
    def loop():
        while True:
            try:
                process(tick=True)
            except Exception as exc:
                print('monitor tick failed',type(exc).__name__,flush=True)
            time.sleep(15)
    threading.Thread(target=loop,daemon=True,name='north-alerts').start()
