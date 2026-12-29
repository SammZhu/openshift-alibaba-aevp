import subprocess,time,contextlib
from pathlib import Path
from types import SimpleNamespace
from task_lease import linked
from linked import serve

def exercise(pg,grant,consume,ee):
    def sql(statement):
        return subprocess.run(['podman','exec','-i',pg,'psql','-XAtq','-v','ON_ERROR_STOP=1','-U','postgres'],
            input=statement,capture_output=True,text=True,check=True).stdout.splitlines()
    folder=Path('deploy/custody')
    sql("""
CREATE TABLE executions(id text,phase text,kind text,claim text,request_key text,payload jsonb);
CREATE TABLE installation_attempts(execution text,attempt int,frozen text,actor text,released timestamptz,acquired timestamptz);
CREATE TABLE deployment_confirmations(frozen text,attempt int,actor text,consumed timestamptz);
CREATE TABLE frozen_plans(digest text,decision text,author text,reviewer text);
CREATE TABLE deployment_targets(execution text,intent text,provider text,state text);
INSERT INTO executions VALUES('j','Running','Installation','claim','install-d','{"frozen":"d"}');
INSERT INTO installation_attempts VALUES('j',1,'d','a',NULL,now());
INSERT INTO deployment_confirmations VALUES('d',1,'a',now());
INSERT INTO frozen_plans VALUES('d','Approved','a','b');
INSERT INTO deployment_targets VALUES('j','i','Local','Running');
"""+(folder/'link.sql').read_text().replace(r'\ir eligible.sql',(folder/'eligible.sql').read_text()))
    class DB:
        def execute(self,q,args):
            rows=sql(q%tuple("'"+x+"'" for x in args))
            return SimpleNamespace(fetchone=lambda: (int(rows[0]) if rows[0] else None,) if rows else None)
    proofs=[]
    def tick():
        serve(grant,lambda t:(consume(t),proofs.append(True)),sql)
        return False
    def install(stop):
        with subprocess.Popen(['podman','exec','-e','HOME=/tmp',ee,'/opt/ee/bin/ansible','localhost','-i','localhost,','-c','local',
             '-m','ansible.builtin.wait_for','-a','timeout=38'],stdout=subprocess.DEVNULL) as p:
            while p.poll() is None:
                assert not stop()
                time.sleep(1)
            assert p.returncode==0
        return 'Passed'
    assert linked(lambda _:contextlib.nullcontext(DB()),SimpleNamespace(database=None),'j','claim','i',tick,install)=='Passed'
    assert len(proofs)>=2 and not sql('select * from custody.requests')
    print('PASS PostgreSQL to EE, renewal during Ansible')
