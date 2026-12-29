import json,sys,time,subprocess,tempfile,os
from pathlib import Path
from unittest.mock import patch
from dispatch import dispatch,issue
from issuer_setup import provision
from probe_agent import ROLE,ITEM,LOGIN,HERE
import rotate
from quorum import api,run,bao,broker,ee

def test():
    for _ in range(20):
        try:
            if not api('sys/init')['initialized']: break
        except RuntimeError:
            time.sleep(1)
    d=api('sys/init',data={'secret_shares':1,'secret_threshold':1})
    root=d['root_token']
    api('sys/unseal',data={'key':d['keys'][0]})
    time.sleep(3)
    api('sys/mounts/aevp-probe',root,{'type':'kv','options':{'version':'2'}})
    api('sys/auth/aevp-probe',root,{'type':'approle'})
    api('sys/policies/acl/aevp-probe-reader',root,{'policy':(HERE/'read.hcl').read_text()})
    api(ROLE,root,dict(bind_secret_id=True,secret_id_num_uses=1,secret_id_ttl=90,token_num_uses=1,
        token_ttl=60,token_max_ttl=60,token_no_default_policy=True,token_policies=['aevp-probe-reader']))
    api(ITEM,root,{'data':{'sample':'test'}})
    material=provision(root,api)
    def login(ticket):
        return api(LOGIN,data=ticket)['auth']['client_token']
    ticket={k:material[k] for k in ['role_id','secret_id']}
    for path,body in [(ITEM,None),('sys/audit',None),('auth/aevp-probe/role/issuer/secret-id',{})]:
        api(path,login(ticket),body,(403,))
    for _ in range(2):
        grant=issue(material,lambda path,token="",body=None:api(path,token,body))
        token=login(grant)
        assert api(ITEM,token)['data']['data']['sample']=='test'
        api(ITEM,token,expected=(403,))
    from renewal import replace
    from task_lease import Lease
    from linked import serve
    def consume(grant):
        token=login(grant)
        sample=api(ITEM,token)['data']['data']['sample']
        assert run(['podman','exec','-i',ee,'/opt/ee/bin/python','-I','-c',
                    'import sys;sys.exit(sys.stdin.read()!="test")'],sample.encode())==b''
    def mint(m):
        return issue(m,lambda path,token="",body=None:api(path,token,body))
    with tempfile.TemporaryDirectory() as folder:
        path=Path(folder)/'issuer.private'
        path.write_text(json.dumps(material))
        now=[0]
        proofs=[]
        def exchange(op,nonce):
            if op=='request':
                def db(statement):
                    if statement.startswith('UPDATE'):
                        proofs.append(nonce)
                    return [nonce]
                serve(lambda:mint(json.loads(path.read_text())),consume,db)
            if op=='check' and nonce in proofs:
                return 59
        def run_job(stop):
            replace(root,path,lambda m:consume(mint(m)),api)
            api(LOGIN,data=ticket,expected=(400,403))
            now[0]+=32
            assert not stop()
            return 'Passed'
        assert Lease(exchange,lambda:False,lambda:now[0]).execute(run_job)=='Passed'
        assert len(set(proofs))==2
        from lease_pg import exercise
        exercise(os.environ['TEST_PG'],lambda:mint(json.loads(path.read_text())),consume,ee)
    print('PASS restricted issuer and rotation')
test()
