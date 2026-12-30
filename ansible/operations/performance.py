"""RHEL teaching node only. Local counters and bounded history, no external endpoints."""
import json, os, shutil, sqlite3, statistics, subprocess, time
from pathlib import Path

import re

def read_targets(folder):
    pod=(folder/'source').read_text().strip()
    rows=json.loads((folder/'catalog.json').read_text())['rows'][:3]
    ids=[row['batch'] for row in rows]
    if (not re.fullmatch('aevp-n-[0-9a-f]{12}',pod) or len(set(ids))!=3
            or not all(re.fullmatch('dr-[0-9a-f]{24}',x) for x in ids)):
        raise ValueError('Expected teaching instance and three distinct batch IDs')
    return pod,*ids

ROOT=Path(__file__).resolve().parent
DAY=86400
KEEP={15:DAY,60:7*DAY,300:30*DAY,3600:180*DAY}
WINDOWS={900:15,3600:15,21600:60,DAY:300,7*DAY:3600,30*DAY:3600,180*DAY:3600}
def run(*args,**kw):
    return subprocess.check_output(args,timeout=12,text=True,**kw)

def read(path):
    return json.loads(run('podman','exec',P+'-portal','cat',path))

def cpu():
    v=list(map(int,Path('/proc/stat').read_text().splitlines()[0].split()[1:9]))
    return sum(v),v[3]+v[4],v[4]

def counters(path):
    return {a:int(b) for a,b in map(str.split,path.read_text().splitlines())}

ROLES=('portal','engine','ee','pg16')

def runtime_snapshot(targets, policy, pods, states):
    rows=[]
    preview=policy.get('preview',{})
    if set(targets)&set(preview):
        raise ValueError('Preview overlaps a protected instance')
    for name,label in list(targets.items())+[(n,'隔离预演') for n in preview]:
        pod=pods.get(name,{})
        trial=name in preview
        members=pod.get('Containers') or []
        planned=preview.get(name,{}) if trial else policy.get('rollback',{}).get(name,{})
        registered=planned.get('pod')==pod.get('Id') and bool(pod)
        expected=set(planned.get('containers',[]))
        waiting=set(ROLES) if not trial else set()
        faults=[]
        ready=[]
        stopped=0
        for c in members:
            cid=c['Id']
            status,oom,code,error,health=states[cid]
            infra=cid==pod.get('InfraId')
            role=c['Names'].removeprefix(name+'-')
            active=not trial and c['Names']==name+'-'+role and role in ROLES
            tag='Infra' if infra else role if active else '预演组件' if trial else '附加容器'
            reason='OOM' if oom=='true' else '运行错误' if error=='yes' else '健康检查失败' if health=='unhealthy' else ''
            if active:
                waiting.discard(role)
            if trial and infra and not reason and status in ("running","exited","stopped") and code=="0":
                continue
            if not reason and not trial and status=='running' and cid not in expected:
                if active:
                    ready.append(role)
                continue
            if (not reason and not active and registered and cid in expected
                    and status in ('exited','stopped') and code in ('0','143') and (trial or not infra)):
                expected.remove(cid)
                stopped+=1
                continue
            faults.append(f'{tag} · {reason or status} ({code})')
        faults.extend(x+' · 缺失' for x in sorted(waiting))
        if expected or (trial and (not registered or not stopped)):
            faults.append('登记与实物不符')
        raw=pod.get('Status','Missing')
        if not faults and (raw not in ('Running','Degraded','Exited','Stopped') or
                           not trial and raw!='Running' and not (raw=='Degraded' and stopped)):
            faults.append('Pod 状态待核实')
        rows.append(dict(label=label,raw=raw,trial=trial,ready=ready,stopped=stopped,faults=faults))
    return dict(rows=rows,count=sum(len(r['faults']) for r in rows),
                ready=sum(len(r['ready']) for r in rows),total=len(targets)*len(ROLES))

def collect_runtime(targets,policy):
    at=int(time.time())
    names=set(targets)|set(policy.get('preview',{}))
    pods={p['Name']:p for p in json.loads(run('podman','pod','ps','--no-trunc','--format','json') or '[]')
          if p['Name'] in names}
    ids=[c['Id'] for p in pods.values() for c in p.get('Containers') or []]
    fmt=('{{.Id}} {{.State.Status}} {{.State.OOMKilled}} {{.State.ExitCode}} '
         '{{if .State.Error}}yes{{else}}no{{end}} {{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}')
    states={}
    if ids:
        for line in run('podman','container','inspect','--format',fmt,*ids).splitlines():
            cid,*parts=line.split()
            states[cid]=parts
    return dict(at=at,**runtime_snapshot(targets,policy,pods,states))

def publish_runtime():
    try:
        path=ROOT/'runtime-intent.json'
        policy=json.loads(path.read_text()) if path.exists() else {}
        snapshot=collect_runtime(runtime_targets(),policy)
    except Exception as exc:
        print('runtime',type(exc).__name__,flush=True)
        snapshot={'at':0}
    run('podman','exec','-i',P+'-portal','sh','-ec',
        'umask 077; cat >/tmp/ae-runtime.new && mv /tmp/ae-runtime.new /tmp/ae-runtime.json',
        input=json.dumps(snapshot))

def runtime_targets():
    return {P:'主实例','verify-'+P[5:]:'副本 A','verify-'+B:'副本 B','verify-'+C:'副本 C'}

def groups():
    pods=runtime_targets()
    out={}
    names=run('podman','ps','--format','{{.Names}}').splitlines()
    names=[n for n in names if n.rpartition('-')[0] in pods and n.rpartition('-')[2] in ('portal','pg16','ee','engine')]
    if names:
        lines=run('podman','inspect','-f','{{.Name}} {{.State.Pid}}',*names).splitlines()
        for line in lines:
            name,pid_text=line.lstrip('/').split()
            try:
                pid=int(pid_text)
                path=Path('/proc/%s/cgroup'%pid).read_text().strip().split(':')[-1]
                if path.startswith('/') and path!='/':
                    pod,_,component=name.rpartition('-')
                    g=Path('/sys/fs/cgroup'+path)
                    out[pods[pod]+' / '+component]=g
            except Exception:
                continue
    return out

def capture(gs):
    result={}
    for name,g in gs.items():
        try:result[name]=counters(g/'cpu.stat')['usage_usec']
        except (OSError,KeyError):continue
    return time.monotonic(),result

def cache_info():
    src=Path.home()/'aevp-archive/dr-center/exports'
    ids={'A':A,'B':B,'C':C}
    cmd='d=/tmp; if test -d /opt/aevp-archives; then d=/opt/aevp-archives; fi; df -B1 $d | tail -1; '+ ''.join('stat -c %s $d/'+i+'.zip 2>/dev/null || echo 0; ' for i in ids.values())
    lines=run('podman','exec',P+'-portal','sh','-c',cmd).splitlines()
    if len(lines)!=len(ids)+1:
        raise ValueError('incomplete cache sample')
    return dict(cacheLabels=list(ids),tmp=[int(lines[0].split()[3])]+list(map(int,lines[1:])),
        pre=[int(run('du','-sb',str(f)).split()[0]) for i in ids.values() for f in sorted((src/i).glob('precheck.*')) if not f.is_symlink()])

def sample():
    try:gs=groups()
    except Exception:gs={}
    t=int(time.time())
    start,first=capture(gs)
    a=cpu()
    time.sleep(1)
    b=cpu()
    end,second=capture(gs)
    m={r[0]:int(r[1]) for r in map(str.split,Path('/proc/meminfo').read_text().splitlines())}
    disk=shutil.disk_usage('/home')
    s=dict(t=t,cpu=round(100*(1-(b[1]-a[1])/(b[0]-a[0])),2),
           wait=round(100*(b[2]-a[2])/(b[0]-a[0]),2),load=os.getloadavg()[0],
           mem=round(100*(1-m['MemAvailable:']/m['MemTotal:']),2),
           disk=round(100*disk.used/disk.total,2),free=round(disk.free/2**30,4),
           containers=[],db=[None]*4,mac=None,mt=t,phase='unknown')
    detail=[]
    s.update(rows=detail,memAvailable=m['MemAvailable:']*1024,elapsed=round(end-start,4))
    for n,g in sorted(gs.items()):
        try:
            delta=second[n]-first[n]
            if delta<0:continue
            usage=round(delta/(end-start)/10000,3)
            stats=counters(g/'memory.stat')
            total=int((g/'memory.current').read_text())
            values=[total,stats['anon'],stats['shmem'],stats['file']-stats['shmem'],stats['kernel']]
            detail.append([n]+[round(x/1e6,2) for x in values]+[counters(g/'memory.events')['oom_kill']])
            s['containers'].append([n,usage,str(round(total/1e6,3))+'MB'])
        except (OSError,KeyError,ValueError):continue
    try:s.update(cache_info())
    except Exception:print('cache unavailable',flush=True)
    try:
        sql="""select count(*),count(*) filter(where cardinality(pg_blocking_pids(pid))>0),
        current_setting('max_connections'),(select sum(xact_commit+xact_rollback) from pg_stat_database)
        from pg_stat_activity where backend_type='client backend' and pid<>pg_backend_pid();
        select datname,sessions,xact_commit,xact_rollback,deadlocks,blks_hit,blks_read
        from pg_stat_database where datname in ('aevp_a1','aevp_b2','postgres') order by datname"""
        lines=run('podman','exec',P+'-pg16','psql','-XAt','-h','/tmp/aevp-db/pg16','-U','aevp','postgres','-c',sql).splitlines()
        s['db']=list(map(int,lines[0].split('|')))
        s['pg']={x[0]:list(map(int,x[1:])) for x in map(lambda l:l.split('|'),lines[1:])}
    except Exception:
        print('database sample unavailable',flush=True)
    return s

def setup(db):
    db.executescript('''
    create table if not exists series(step integer,t integer,data text,primary key(step,t));
    create table if not exists events(id text primary key,t integer,data text);
    create index if not exists event_time on events(t);
    ''')

def mean(values):
    v=[x for x in values if x is not None]
    return round(statistics.mean(v),4) if v else None

def mb(v):
    for unit,factor in [('GB',1000),('MB',1),('kB',.001),('B',.000001)]:
        if v.endswith(unit):return float(v[:-len(unit)])*factor

def aggregate(rows):
    out=rows[-1].copy()
    for key in ('rows','pg','tmp','cacheLabels','pre','elapsed','memAvailable'):
        out.pop(key,None)
    for k in ['cpu','wait','mem','load','disk','free']:
        out[k]=mean(x[k] for x in rows)
    out['peak']=max(x['cpu'] for x in rows)
    out['count']=len(rows)
    out['db']=[mean(x['db'][i] for x in rows) for i in (0,1)]+out['db'][2:]
    groups={}
    for x in rows:
        if 'rows' in rows[-1] and 'rows' not in x:continue
        for n,c,m in x['containers']:
            groups.setdefault(n,[]).append((c,mb(m)))
    out['containers']=[[n,mean(c for c,m in g),str(mean(m for c,m in g))+'MB'] for n,g in groups.items()]
    return out

def rows(db,step,lo,hi):
    return [json.loads(x[0]) for x in db.execute('select data from series where step=? and t>=? and t<? order by t',(step,lo,hi))]

def put(db,s,jobs):
    t=s['t']
    db.execute('insert or replace into series values(15,?,?)',(t,json.dumps(s)))
    for j in jobs:
        if j.get('end') and j.get('claim'):
            event=[int(j['start']),j['name'],j['fault'],round(j['end']-j['claim'],2),
                   round(j['claim']-j['start'],2),j['scheduled'],j['state']]
            db.execute('insert or ignore into events values(?,?,?)',(j['batch']+j['name'],event[0],json.dumps(event)))
    for step,keep in KEEP.items():
        if step!=15:
            start=t//step*step
            bucket=rows(db,15,start,t+1)
            db.execute('insert or replace into series values(?,?,?)',(step,start,json.dumps(aggregate(bucket))))
        db.execute('delete from series where step=? and t<?',(step,t-keep))
    db.execute('delete from events where t<?',(t-180*DAY,))

def forecast(hourly):
    days={}
    for r in hourly:
        days.setdefault((r['t']+28800)//DAY,[]).append(r['free'])
    full={k:statistics.median(v) for k,v in days.items() if len(v)>=20}
    rates=[full[k-1]-full[k] for k in sorted(full)[-30:] if k-1 in full]
    return dict(days=len(full),rate=round(statistics.median(rates),4) if len(rates)>=6 else None)

def publish(db,s,cache):
    t=s['t']
    if cache and run("podman","exec",P+"-portal","sh","-c","test -s /tmp/ae-perf-15552000.json || echo missing").strip():
        cache.clear()
    events=[json.loads(v[0]) for v in db.execute('select data from events order by t desc limit 200')]
    run('podman','exec','-i',P+'-portal','sh','-ec',
        'umask 077; cat >/tmp/ae-perf-events.new && mv /tmp/ae-perf-events.new /tmp/ae-perf-events.json',input=json.dumps(events))
    for seconds,step in WINDOWS.items():
        if seconds not in cache or t-cache[seconds]>=min(step,300):
            data=rows(db,step,(t-seconds)//step*step,t+1)
            body=dict(samples=data,step=step,at=t)
            if seconds==180*DAY:
                body['forecast']=forecast(data)
            path='/tmp/ae-perf-'+str(seconds)+'.json'
            run('podman','exec','-i',P+'-portal','sh','-ec',
                'umask 077; cat > '+path+'.new && mv '+path+'.new '+path,input=json.dumps(body))
            cache[seconds]=t

def main():
    os.umask(0o077)
    db=sqlite3.connect(ROOT/'performance.sqlite')
    setup(db)
    cache={}
    while True:
        start=time.monotonic()
        try:
            publish_runtime()
        except Exception as exc:
            print('runtime publish',type(exc).__name__,flush=True)
        try:
            s=sample()
            try:jobs=read('artifacts/web/north/cluster-scans.json')['jobs']
            except Exception:jobs=[]
            with db:put(db,s,jobs)
            publish(db,s,cache)
        except Exception as exc:
            cache.clear()
            print(type(exc).__name__,flush=True)
        time.sleep(max(1,15-time.monotonic()+start))

if __name__=='__main__':
    P,A,B,C=read_targets(Path.home()/'aevp-archive/dr-center')
    main()
