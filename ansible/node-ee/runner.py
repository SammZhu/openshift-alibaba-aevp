"""Rootless EE launcher with per-run, fixed read-only host probes."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import time

base=Path(__file__).resolve().parent
center=Path.home()/'aevp-archive/dr-center'
sys.path[:0]=[str(base.parent/'operations'),str(base.parent/'dr')]
os.umask(0o077)
args=argparse.ArgumentParser()
args.add_argument('job',choices=['inspect','observe'])
args.add_argument('--publish',action='store_true')
opts=args.parse_args()
image=os.environ['AEVP_PROBE_IMAGE']
if not re.fullmatch('[a-f0-9]{64}',image):
    raise ValueError('image ID')
pod=(center/'source').read_text().strip()
if not re.fullmatch('aevp-n-[a-f0-9]{12}',pod):
    raise ValueError('source')
targets={58769:pod}
for row in json.loads((center/'catalog.json').read_text())['rows']:
    port=row['port']
    if type(port)!=int or port not in range(61269,61470) or port in targets:
        raise ValueError('port')
    if not re.fullmatch('dr-[a-f0-9]{24}',row['batch']):
        raise ValueError('batch')
    expected='verify-'+(pod[5:] if port==61269 else row['batch'])
    if row['clone']!=expected:
        raise ValueError('clone')
    targets[port]=expected

def portal(code,*extra,**kwargs):
    return subprocess.check_output(['podman','exec','-i',pod+'-portal','python','-B','-c',code,*extra],
                                   timeout=15,**kwargs)

def schedule():
    raw=portal("""import json,pathlib
def get(name):
 p=pathlib.Path('/tmp/'+name+'.json')
 return json.loads(p.read_text()) if p.exists() else {}
cfg=get('ops09-policy')
print(json.dumps([cfg.get('minutes',15),cfg.get('requested',0),get('ops09').get('at',0)]))""")
    minutes,requested,last=json.loads(raw)
    if type(minutes)!=int or minutes not in (5,15,60):
        raise ValueError('policy')
    return dict(minutes=minutes,requested=requested,last=last,now=time.time(),
                preview=not opts.publish,ports=sorted(targets))

def publish(result):
    name={'inspect':'ops09','observe':'dr-observed'}[opts.job]
    portal("""import os,pathlib,sys,tempfile
p=pathlib.Path('/tmp/'+sys.argv[1]+'.json')
with tempfile.NamedTemporaryFile(dir='/tmp',delete=False) as f:
 f.write(sys.stdin.buffer.read())
os.replace(f.name,p)""",name,input=json.dumps(result).encode())

def run(folder):
    command=['podman','run','--rm','--pull=never','--network=none','--cap-drop=ALL',
             '--security-opt=no-new-privileges','--userns=keep-id:uid=1001,gid=1001','-e','HOME=/tmp',
             '-v',str(folder)+':/bridge:rw,Z','--entrypoint','/opt/venv/bin/ansible-playbook']
    for file in (base/'probe.py',base.parent/('operations/inspect.yml' if opts.job=='inspect' else 'dr/observe.yml')):
        command+=['-v',str(file)+':/job/'+file.name+':ro,z']
    command+=[image,'-i','localhost,','/job/'+opts.job+'.yml']
    seen=set()
    results={}
    if opts.job=='inspect':
        import sample
        actions={'policy':schedule,'host':sample.host}
        for port,name in targets.items():
            actions[str(port)]=lambda n=name,p=port:sample.instance(n,p)
    else:
        import observe
        actions={'verify':observe.verified}
        for probe in (observe.code,observe.git,observe.images,observe.databases):
            actions[probe.__name__]=probe
    with subprocess.Popen(command) as process:
        request=folder/'request'
        while process.poll() is None:
            if not request.exists():
                time.sleep(.1)
                continue
            try:
                with os.fdopen(os.open(request,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as stream:
                    if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                        raise ValueError('invalid request')
                    key,=json.loads(stream.read(256))
                    if key not in actions or key in seen:
                        raise ValueError('invalid probe')
                    if opts.job=='observe' and key!='verify' and 'verify' not in results:
                        raise ValueError('unverified')
                    seen.add(key)
                    results[key]=actions[key]()
                    answer={'value':results[key] if key=='policy' else key}
            except Exception as exc:
                answer={'error':type(exc).__name__}
            request.unlink()
            with tempfile.NamedTemporaryFile(dir=folder,delete=False) as reply:
                reply.write(json.dumps(answer).encode())
            os.replace(reply.name,folder/'reply')
        if process.returncode:
            raise SystemExit(process.returncode)
    if opts.job=='inspect' and set(results)=={'policy'}:
        print('not due')
        return
    if set(results)!=set(actions):
        raise RuntimeError('incomplete probe set')
    if opts.job=='inspect':
        output=dict(at=time.time(),host=results['host'],nodes=[results[str(p)] for p in sorted(targets)])
        print('ports/http/issues',[(n['port'],n.get('http'),n['issues']) for n in output['nodes']])
    else:
        output=observe.finish(opts.publish)
        print('checks',len(output['checks']),'tables',len(output['tables']))
    if opts.publish:
        publish(output)
    else:
        print('preview only')

with tempfile.TemporaryDirectory() as tmp:
    lock=open(base/('.'+opts.job+'.lock'),'a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    run(Path(tmp))
