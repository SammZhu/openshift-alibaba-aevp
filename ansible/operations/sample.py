"""Read-only host adapters for inspect.yml. Never export command output on failure."""
import json, os, shutil, subprocess, sys, time, urllib.request

def cmd(*args):
    return subprocess.check_output(args, text=True, timeout=35, stderr=subprocess.DEVNULL).strip()

def unit(name, action):
    return subprocess.run(['systemctl','--user',action,'--quiet',name],timeout=4).returncode == 0

def host():
    def ticks():
        with open('/proc/stat') as f:
            n=list(map(int,f.readline().split()[1:9]))
        return sum(n),n[3]+n[4]
    a,b=ticks()
    time.sleep(1)
    c,d=ticks()
    mem={k.rstrip(':'):int(v)//1024 for k,v,*_ in map(str.split,open('/proc/meminfo'))}
    disk=shutil.disk_usage('/home')
    return dict(cpu=round(100*(1-(d-b)/(c-a)),1), cores=os.cpu_count(),
        load=[round(i,2) for i in os.getloadavg()],total=mem['MemTotal'],
        available=mem['MemAvailable'],swap=mem['SwapTotal'],
        disk=round(100*disk.used/disk.total,1), free=round(disk.free/2**30,2),
        os=cmd('rpm','-q','--qf','%{VERSION}','redhat-release'),
        active=unit('aevp-current','is-active'), enabled=unit('aevp-current','is-enabled'),
        dr=unit('aevp-dr','is-active'))

def instance(pod,port):
    def run(suffix,*args):
        return cmd('podman','exec',pod+'-'+suffix,*args)
    def sql(db,q):
        return run('pg16','env','PGOPTIONS=-cdefault_transaction_read_only=on -cstatement_timeout=5000',
            'psql','-XAt','-h','/tmp/aevp-db/pg16','-U','aevp','-d',db,'-c',q)
    r={'port':port,'git':{},'tables':{},'containers':[],'issues':[]}
    def check(name,f):
        try:
            r[name]=f()
        except Exception:
            r['issues'].append(name)
    def http():
        req=urllib.request.Request('http://127.0.0.1:%d/auth-mode'%port,headers={'Host':'127.0.0.1:58769'})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=5) as res:
            assert 'sso' in json.load(res)
            return res.status
    check('http',http)
    def containers():
        rows=cmd('podman','inspect','--format','{{.Name}} {{.State.Status}} {{.RestartCount}} {{.State.OOMKilled}} {{.State.StartedAt}}',
                 *[pod+'-'+s for s in ('portal','engine','ee','pg16')])
        return [s.replace(pod+'-','').split() for s in rows.splitlines()]
    check('containers',containers)
    def database():
        v,used,limit,blocked=sql('postgres',"""select current_setting('server_version'),count(*),
        current_setting('max_connections'),count(*) filter(where cardinality(pg_blocking_pids(pid))>0)
        from pg_stat_activity where backend_type='client backend'""").split('|')
        for db in sql('postgres',"select datname from pg_database where datname ~ '^aevp_[a-z0-9]+$' order by datname").splitlines():
            r['tables'][db]=int(sql(db,"select count(*) from pg_tables where schemaname='public'"))
        return dict(version=v,used=int(used),limit=int(limit),blocked=int(blocked))
    check('db',database)
    def repos():
        code="""import subprocess,json
results={}
for tenant in ('north','south'):
 for name in ('git','delivery-v2'):
  key=tenant+'/'+name
  git=['git','-C','artifacts/web/'+key]
  results[key]=subprocess.check_output(git+['rev-parse','HEAD'],text=True).strip() if subprocess.call(git+['fsck','--full','--no-dangling'],stdout=subprocess.DEVNULL)==0 else None
print(json.dumps(results))"""
        return json.loads(run('portal','/opt/venv/bin/python','-B','-c',code))
    check('git',repos)
    if port==58769:
        check('probe',lambda:run('portal','/opt/venv/bin/python','-B','-c',
            "import sys;sys.path.insert(0,'backend');import appliance,ansible;appliance.probe();print(ansible.__version__)"))
    return r

print(json.dumps(host() if sys.argv[1]=='host' else instance(sys.argv[1],int(sys.argv[2]))))
