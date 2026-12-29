import json,time,subprocess,os,threading,datetime,selectors
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from transfer_test import setup,copy,broker,ee,api,ITEM
import sys
sys.path.insert(0,str(Path("backend").resolve()))
sys.modules.pop("delivery",None)
import execution
import install_gate as gate
from bootstrap import digest

def sql(q):
    return subprocess.run(['podman','exec','-i',os.environ['TEST_PG'],'psql','-XAtq','-v','ON_ERROR_STOP=1','-U','postgres'],
                          input=q,text=True,capture_output=True,timeout=6,check=True).stdout.splitlines()

class DB:
    def execute(self,q,args=()):
        rows=sql(q%tuple("'"+x.replace("'","''")+"'" for x in args))
        if 'SELECT manifest' in q:
            doc,author,status,ts=rows[0].split('|')
            value=(json.loads(doc),author,status or None,datetime.datetime.fromisoformat(ts))
        elif 'SELECT phase' in q:
            value=(rows[0],)
        elif 'SELECT clock_timestamp' in q:
            value=(datetime.datetime.fromisoformat(rows[0]),)
        else:
            value=None
        return SimpleNamespace(fetchone=lambda:value)

doc={'assessment':'offline','result':{}}
key=digest([doc,'engineer'])
def approve(actor):
    with patch.object(gate,'manifest',return_value=doc):
        gate.handle(DB(),None,'approve-install',{'digest':key},actor)

def prepare(binding):
    folder=Path('deploy/custody')
    sql(f"""
CREATE TABLE executions(id text,phase text,kind text,claim text,request_key text,payload jsonb,updated_at timestamptz,logs text[]);
CREATE TABLE installation_attempts(execution text,attempt int,frozen text,actor text,released timestamptz,acquired timestamptz);
CREATE TABLE deployment_confirmations(frozen text,attempt int,actor text,consumed timestamptz);
CREATE TABLE frozen_plans(digest text,decision text,author text,reviewer text,manifest jsonb,submitted_at timestamptz,decided_at timestamptz);
CREATE TABLE deployment_targets(execution text,intent text,provider text,state text);
INSERT INTO executions VALUES('j','Running','Installation','claim','install-{key}',jsonb_build_object('frozen','{key}'));
INSERT INTO installation_attempts VALUES('j',1,'{key}','engineer',NULL,now());
INSERT INTO deployment_confirmations VALUES('{key}',1,'engineer',now());
INSERT INTO frozen_plans VALUES('{key}',NULL,'engineer',NULL,'{json.dumps(doc)}',now(),NULL);
INSERT INTO deployment_targets VALUES('j','{binding}','Local','Running');
"""+(folder/'link.sql').read_text().replace(r'\ir eligible.sql',(folder/'eligible.sql').read_text()))
    try:
        approve('engineer')
    except gate.Conflict:
        pass
    else:
        raise AssertionError()

def main():
    binding,root,state,material=setup()
    prepare(binding)
    cmd=['podman','exec','-i',broker,'/opt/ee/bin/python','-B','/tmp/transfer_broker.py','lifecycle']
    proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
    claim="claim"
    def control():
        for line in proc.stdout:
            assert line=='ELIGIBLE\n'
            ok=sql(f"SELECT 1 FROM custody.eligible WHERE id='j' AND claim='{claim}' AND frozen='{key}' AND intent='{binding}' AND attempt=1")==['1']
            proc.stdin.write('yes\n' if ok else 'no\n')
            proc.stdin.flush()
    def client(cid,phase):
        return ['podman','exec',cid,'/opt/ee/bin/python','-B','/tmp/lifecycle_ee.py',binding,phase]
    try:
        proc.stdin.write(json.dumps([material,binding])+'\n')
        proc.stdin.flush()
        assert proc.stdout.readline()=='READY\n'
        thread=threading.Thread(target=control,daemon=True)
        thread.start()
        script=Path('tests/bao/lifecycle_ee.py')
        copy(ee,[script])
        subprocess.run(client(ee,'pending'),timeout=10,check=True)
        approve('reviewer')
        print('PASS pending blocked, self-review denied, independent approval',flush=True)
        with subprocess.Popen(client(ee,'start'),stdout=subprocess.PIPE,text=True) as child:
            assert child.stdout.readline()=='REVOKE\n'
            start=time.monotonic()
            execution.cancel(DB(),'j')
            assert sql("SELECT phase FROM executions")==['Cancelling']
            assert child.stdout.readline()=='EXPIRED ROTATED STOPPED\n' and child.wait(10)==0
            latency=time.monotonic()-start
            assert latency<10
            print(f'PASS expiry during upload, renewal, cancel and denial in {latency:.2f}s',flush=True)
        subprocess.run(['podman','rm','-f',ee],check=True,stdout=subprocess.DEVNULL)
        sql("UPDATE executions SET phase='Running',claim='replacement'")
        assert not sql("SELECT 1 FROM custody.eligible WHERE claim='claim'")
        sql("UPDATE frozen_plans SET decision=NULL,reviewer=NULL,decided_at=NULL")
        assert not sql("SELECT 1 FROM custody.eligible")
        approve('reviewer')
        claim='replacement'
        args=['podman','run','--pull=never','-d','--network','none','--sysctl','net.ipv4.ip_unprivileged_port_start=443',
              '--add-host','fixture.oss-cn-wulanchabu.aliyuncs.com:127.0.0.1','--read-only','--cap-drop=all',
              '--security-opt=no-new-privileges','-v',os.environ['WORK']+':/work:rw','-v',os.environ['SOCKET_VOL']+':/run/aevp-job:ro',
              '--entrypoint=/bin/sleep','localhost/aevp-field-ee:dev','infinity']
        new=subprocess.check_output(args,text=True).strip()
        try:
            assert new!=ee
            copy(new,[script]+[Path(os.environ['LEASE_DIR'])/(name+'.py') for name in ('session','credential_cli','soak','resume','resume_test')])
            subprocess.run(client(new,'recover'),timeout=30,check=True)
        finally:
            subprocess.run(['podman','rm','-f',new],check=True,stdout=subprocess.DEVNULL)
        print('PASS replacement EE parts 4-6 only and SHA256')
    finally:
        proc.kill()
        proc.wait()

if __name__=='__main__':
    main()
