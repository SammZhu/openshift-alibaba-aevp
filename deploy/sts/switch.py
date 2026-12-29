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
        expected.append(('/run/aevp-control',str(Path.home()/'.local/share/aevp-lite/desk-ipc'),False))
    check(sorted(expected)==mounts(b))

def ready(name,cache):
    for f in ('current.tar','cache.tar'):
        with (cache/f).open('rb') as data:
            subprocess.run(['podman','exec','-i',name,'tar','-C','/tmp','--skip-old-files','-xf','-'],
                           stdin=data,timeout=180,check=True)
    for _ in range(45):
        try:
            call('exec',name,'sh','-ec',"""cd backend; python3 -B -c 'import appliance; assert appliance.exchange(appliance.ENGINE,dict(op="probe"))["live"] is False' """)
            subprocess.run(['curl','--noproxy','*','-fsS','--max-time','3',f"http://127.0.0.1:{int(os.environ['AEVP_PORTAL_PORT'])}/auth-mode"],check=True,stdout=subprocess.DEVNULL)
            call('exec',name,'test','-f','backend/lite-linked')
            return
        except subprocess.CalledProcessError:
            time.sleep(2)
    raise RuntimeError('probe failed')

def replace(pod,version,cache):
    names=[pod+'-'+r for r in ('portal','engine','ee')]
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
                if mount['Destination']=='/run/aevp-control':
                    continue
                check(mount['Type']=='volume')
                args.extend(['-v',mount['Name']+':'+mount['Destination']+(':rw' if mount['RW'] else ':ro')])
            if name.endswith('-portal'):
                ipc=Path.home()/'.local/share/aevp-lite/desk-ipc'
                check(ipc.is_dir() and not ipc.is_symlink())
                args.extend(['-v',str(ipc)+':/run/aevp-control:ro,Z'])
            import os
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
    for name in names:
        call('rm',name+'-previous')
    print('switched')

if __name__=='__main__':
    replace(sys.argv[1],sys.argv[2],Path(sys.argv[3]))
