"""RHEL offline acceptance. Use installed restricted dispatch. No production DB connection."""
import os,sys,time,json,secrets,subprocess as sp,threading
from pathlib import Path
import dispatch,linked
from renewal import remaining
binding=secrets.token_hex(32)
pg,portal,broker=sys.argv[1:]
def sql(q):
    return sp.check_output(['podman','exec',pg,'psql','-h','127.0.0.1','-XAtq','-U','postgres','-v','ON_ERROR_STOP=1','-c',q],text=True,timeout=6).splitlines()
def action(op):
    sp.run(['podman','exec','-e','PYTHONPATH=/opt/aevp/backend:/opt/aevp/persistence:/opt/aevp',portal,'python','-B','/tmp/node_job.py',op,binding],check=True,timeout=12)
def relay():
    for line in proc.stdout:
        assert line.strip() in ('check','oss:PutObject')
        check=f"SELECT 1 FROM custody.eligible WHERE id='{job}' AND claim='{job}' AND intent='{binding}'"
        ok=sql(check)==['1']
        if ok and line.strip()!='check':
            nonce=secrets.token_hex(16)
            sql(f"INSERT INTO custody.requests VALUES('{job}','{job}','{binding}','{nonce}',now(),NULL) ON CONFLICT(job) DO UPDATE SET nonce=excluded.nonce,requested=now(),approved=NULL")
            remaining(dispatch.HERE/'issuer.private',time.time())
            m=json.loads((dispatch.HERE/'issuer.private').read_text())
            linked.serve(lambda:dispatch.issue(m),dispatch.consume,sql)
            ok=sql(check+f" AND EXISTS (SELECT 1 FROM custody.requests WHERE nonce='{nonce}' AND approved>now()-interval '10 seconds')")==['1']
            if ok:
                proofs.append(job)
        proc.stdin.write('yes\n' if ok else 'no\n')
        proc.stdin.flush()
def start():
    return sp.check_output(['podman','run','-d','--rm','--pull=never','--network=none','--read-only','--cap-drop=all','--security-opt=no-new-privileges',
        '--sysctl','net.ipv4.ip_unprivileged_port_start=443','--add-host','fixture.oss-cn-wulanchabu.aliyuncs.com:127.0.0.1',
        '--name',os.environ['RUN']+'-ee','-v',os.environ['WORK']+':/work:rw,z','-v',os.environ['SOCK']+':/run/aevp-job:ro,z',
        '--entrypoint=/bin/sleep','localhost/aevp-ee:desk3','infinity'],text=True).strip()
def client(mode):
    return ['podman','exec','-e','PYTHONPATH=/opt/lease',ee,'/opt/ee/bin/python','-B','/tmp/lifecycle_ee.py',binding,mode]
def copy():
    sp.run(['podman','exec','-i',ee,'tar','xf','-','-C','/tmp'],input=sp.check_output(['tar','cf','-','-C',str(Path(__file__).resolve().parent),'lifecycle_ee.py','resume_test.py']),check=True)
os.chdir(dispatch.HERE.parent)
action('prepare')
job='j1'
proofs=[]
proc=sp.Popen(['podman','exec','-i',broker,'/opt/ee/bin/python','-B','/tmp/node_socket.py',binding],text=True,stdin=sp.PIPE,stdout=sp.PIPE)
assert proc.stdout.readline()=='ready\n'
threading.Thread(target=relay,daemon=True).start()
ee=start()
copy()
sp.run(client('pending'),check=True,timeout=10)
action('1')
print('approved',flush=True)
with sp.Popen(client('start'),stdout=sp.PIPE,text=True) as child:
    assert child.stdout.readline()=='REVOKE\n'
    start_at=time.monotonic()
    action('cancel')
    assert child.stdout.readline()=='EXPIRED ROTATED STOPPED\n' and child.wait(10)==0
    print('stopped',round(time.monotonic()-start_at,2),flush=True)
sp.run(['podman','rm','-f',ee],check=True,stdout=sp.DEVNULL)
old=ee
action('2')
assert not sql("SELECT 1 FROM custody.eligible WHERE id='j1'")
job='j2'
ee=start()
assert old!=ee
copy()
sp.run(client('recover'),check=True,timeout=30)
assert proofs==['j1','j1','j2']
print('three restricted dispatch proofs PASS')
proc.kill()
proc.wait()
