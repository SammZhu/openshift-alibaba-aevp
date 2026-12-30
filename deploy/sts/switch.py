"""Transactional Podman replacement for an existing backed-up Lite pod."""
import os, json, subprocess, sys, time
from pathlib import Path

def call(*args):
    return subprocess.check_output(['podman',*args],stdin=subprocess.DEVNULL,timeout=100).decode().strip()

def inspect(name):
    return json.loads(call('inspect',name))[0]

def check(ok):
    if not ok:
        print('line',sys._getframe(1).f_lineno,flush=True)
        raise RuntimeError('container verification failed')

ARCHIVE='/opt/aevp-archives'

def desk():
    return Path(os.environ.get('AEVP_DESK_DIR',Path.home()/'.local/share/aevp-lite/desk-ipc'))

def archive_dir():
    source=os.getenv('AEVP_ARCHIVE_DIR')
    if source:
        path=Path(source)
        check(path.is_absolute() and path.resolve()==path and (path/'policy.json').is_file())
        return path

def retention(pod,keep):
    import re
    prefix=pod+'-portal-rollback-'
    rows=call('ps','-a','--format','{{.Names}}').splitlines()
    versions=sorted((n for n in rows if n.startswith(prefix)
                     and re.fullmatch('[0-9]{19}',n[len(prefix):])),reverse=True)
    return dict(protected=versions[:keep],review=versions[keep:])

def verify(old,new):
    a,b = inspect(old),inspect(new)
    for k in ('Pod','Dependencies'):
        check(a[k]==b[k])
    for k in ('User','Entrypoint','Cmd','WorkingDir'):
        if (a['Config'][k] or [])!=(b['Config'][k] or []):
            print('drift',k,flush=True)
            raise ValueError()
    for k in ('SecurityOpt','CapDrop','ReadonlyRootfs'):
        if a['HostConfig'][k]!=b['HostConfig'][k]:
            print('drift',k,flush=True)
            raise ValueError()
    def environment(c):
        return sorted(e for e in c['Config']['Env'] if not e.startswith('HOSTNAME='))
    if environment(a)!=environment(b):
        print('different environment names',sorted({x.split('=')[0] for x in set(environment(a))^set(environment(b))}),flush=True)
        raise ValueError()
    def mounts(c):
        return sorted((m['Destination'],m['Source'],m['RW']) for m in c['Mounts'])
    expected=mounts(a)
    if old.endswith('-portal') and not any(x[0]=='/run/aevp-control' for x in expected):
        expected.append(('/run/aevp-control',str(desk()),False))
    if old.endswith('-portal') and archive_dir() and not any(x[0]==ARCHIVE for x in expected):
        expected.append((ARCHIVE,str(archive_dir()),False))
    check(sorted(expected)==mounts(b))

def ready(name,cache):
    shared=any(m['Destination']==ARCHIVE for m in inspect(name)['Mounts'])
    if shared:
        call('exec',name,'test','-r',ARCHIVE+'/policy.json')
        import tarfile
        with tarfile.open(cache/'current.tar') as files:
            check(not any(Path(x.name).name.endswith('.zip') for x in files))
    for f in (('current.tar',) if shared else ('current.tar','cache.tar')):
        with (cache/f).open('rb') as data:
            subprocess.run(['podman','exec','-i',name,'tar','-C','/tmp','--skip-old-files','-xf','-'],
                           stdin=data,timeout=180,check=True)
    for _ in range(45):
        try:
            call('exec',name,'sh','-ec',"""cd backend; python3 -B -c 'import appliance; assert appliance.exchange(appliance.ENGINE,dict(op="probe"))["live"] is False' """)
            subprocess.run(['podman','exec',name,'curl','--noproxy','*','-fsS','--max-time','3',f"http://127.0.0.1:{int(os.environ['AEVP_PORTAL_PORT'])}/auth-mode"],check=True,stdout=subprocess.DEVNULL)
            call('exec',name,'test','-f','backend/lite-linked')
            return
        except subprocess.CalledProcessError:
            time.sleep(2)
    raise RuntimeError('probe failed')

def replace(pod,version,cache):
    names=[pod+'-'+r for r in ('portal','engine','ee')]
    pool=archive_dir()
    if pool:
        keep=json.loads((pool/'policy.json').read_text())['keep']
        check(1<=keep<=20)
    for name in names:
        for suffix in ('-candidate','-previous'):
            check(subprocess.call(['podman','container','exists',name+suffix])==1)
    prepared=[]
    renamed=[]
    stopped=[]
    try:
        for name in names:
            image='localhost/aevp-'+name.split('-')[-1]+':'+version
            check(inspect(name)['State']['Running'])
            src=inspect(name)
            config=src['Config']
            args=['create','--pull=never','--pod',pod,'--name',name+'-candidate',
                  '--cap-drop=all','--security-opt=no-new-privileges','--user',config['User'],
                  '--workdir',config['WorkingDir']]
            if config['Entrypoint']:
                args.extend(['--entrypoint',json.dumps(config['Entrypoint'])])
            for mount in src['Mounts']:
                if mount['Destination']==ARCHIVE:
                    check(name.endswith('-portal') and pool and str(pool)==mount['Source'] and not mount['RW'])
                    continue
                if mount['Destination']=='/run/aevp-disk':
                    check(name.endswith('-portal') and mount['Type']=='bind')
                    args.extend(['-v',mount['Source']+':/run/aevp-disk:'+('rw' if mount['RW'] else 'ro')+',z'])
                    continue
                if mount['Destination']=='/run/aevp-control':
                    continue
                check(mount['Type']=='volume')
                args.extend(['-v',mount['Name']+':'+mount['Destination']+(':rw' if mount['RW'] else ':ro')])
            if name.endswith('-portal'):
                if pool:
                    args.extend(['-v',str(pool)+':'+ARCHIVE+':ro,z'])
                ipc=desk()
                check(ipc.is_dir() and not ipc.is_symlink())
                args.extend(['-v',str(ipc)+':/run/aevp-control:ro,Z'])
            env=os.environ.copy()
            for entry in config['Env']:
                key,value=entry.split('=',1)
                if key in ('HOME','PATH'):
                    args.extend(['--env',entry])
                if key not in ('HOSTNAME','PATH','HOME','container'):
                    env[key]=value
                    args.extend(['--env',key])
            subprocess.run(['podman',*args,image,*(config['Cmd'] or [])],env=env,
                           stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,check=True)
            prepared.append(name)
            verify(name,name+'-candidate')
            check(inspect(name+'-candidate')['Image']==call('image','inspect',image,'--format','{{.Id}}'))
        print('candidates checked',flush=True)
        for name in names:
            call('stop','-t','30',name)
            stopped.append(name)
            call('rename',name,name+'-previous')
            renamed.append(name)
            call('rename',name+'-candidate',name)
        for name in reversed(names):
            call('start',name)
        ready(names[0],cache)
        if pool:
            import re
            inventory=json.loads(Path(os.environ['AEVP_ARCHIVE_MANIFEST']).read_text())
            check(bool(inventory))
            for batch,expected in inventory.items():
                check(re.fullmatch(r'dr-[a-f0-9]{24}',batch))
                check(call('exec',names[0],'sha256sum',ARCHIVE+'/'+batch+'.zip').split()[0]==expected)
            print('archive integrity OK')
    except Exception:
        for name in reversed(renamed):
            if subprocess.call(['podman','container','exists',name])==0:
                call('rm','-f',name)
            call('rename',name+'-previous',name)
        for name in prepared:
            call('rm','--ignore',name+'-candidate')
        for name in reversed(stopped):
            call('start',name)
        if stopped:
            ready(names[0],cache)
        raise
    if pool:
        suffix='-rollback-'+str(time.time_ns())
        for name in names:
            call('rename',name+'-previous',name+suffix)
        print(json.dumps(retention(pod,keep)))
    else:
        for name in names:
            call('rm',name+'-previous')
    print('switched')

if __name__=='__main__':
    replace(sys.argv[1],sys.argv[2],Path(sys.argv[3]))
