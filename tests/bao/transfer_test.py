import json,time,subprocess,os,secrets
from pathlib import Path
from issuer_setup import provision
from probe_agent import ROLE,ITEM,HERE
from quorum import api,run,bao,broker,ee

def copy(container,files):
    import io,tarfile
    buf=io.BytesIO()
    with tarfile.open(fileobj=buf,mode='w') as tar:
        for f in files:
            assert f.is_file() and not f.is_symlink()
            tar.add(f,arcname=f.name)
    run(['podman','exec','-i',container,'tar','xf','-','-C','/tmp'],buf.getvalue())

def setup():
    binding=secrets.token_hex(32)
    copy(broker,[HERE/'dispatch.py',HERE/'probe_agent.py',Path('tests/bao/transfer_broker.py')])
    copy(ee,[Path(os.environ['LEASE_DIR'])/(name+'.py') for name in ('session','credential_cli','soak','resume','resume_test')])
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
    state=dict(binding=binding,operation='oss:PutObject',active=True)
    api(ITEM,root,{'data':state})
    material=provision(root,api)
    return binding,root,state,material

def test():
    binding,root,state,material=setup()
    cmd=['podman' ,'exec','-i',broker,'/opt/ee/bin/python','-B','/tmp/transfer_broker.py']
    import selectors
    proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    try:
        proc.stdin.write(json.dumps([material,binding]).encode()+b'\n')
        proc.stdin.close()
        with selectors.DefaultSelector() as sel:
            sel.register(proc.stdout,selectors.EVENT_READ)
            assert sel.select(15) and proc.stdout.readline()==b'READY\n'
        client=['podman','exec',ee,'/opt/ee/bin/python','-B','/tmp/resume_test.py',binding]
        subprocess.run(client+['transfer'],timeout=65,check=True)
        state['active']=False
        api(ITEM,root,{'data':state})
        subprocess.run(client+['revoked'],timeout=12,check=True)
        assert proc.wait(10)==0 and proc.stdout.read()==b'deny deny allow allow revoked\n'
        print('PASS scope, binding, two grants, KV revocation')
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()

if __name__=='__main__':
    test()
