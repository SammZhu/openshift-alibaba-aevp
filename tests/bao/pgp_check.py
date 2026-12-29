import base64,json,subprocess,sys,tempfile,time
from pathlib import Path
from delivery import deliver,SEATS
import urllib.request
endpoint=subprocess.check_output(['podman','port','aevp-pgp-test','8200/tcp']).decode().strip()
assert endpoint.startswith('127.0.0.1:')
def api(path,token='',data=None):
    req=urllib.request.Request('http://'+endpoint+'/v1/'+path,headers={'X-Vault-Token':token,'Content-Type':'application/json'},data=json.dumps(data).encode() if data is not None else None)
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req) as r:
        return json.loads(r.read() or '{}')
def wait_leader():
    time.sleep(2)

def gpg(i,*args,data=b''):
    return subprocess.run(['podman','machine','ssh','gpg --homedir '+home+'/'+i+
        ' --batch '+ ' '.join(args)],input=data,capture_output=True,check=True).stdout

def ssh(cmd):
    return subprocess.run(['podman','machine','ssh',cmd],capture_output=True,check=True).stdout.decode().strip()
home=ssh('mktemp -d /tmp/bao-test-XXXXXXXX')
import re
assert re.fullmatch('/tmp/bao-test-[A-Za-z0-9]{8}',home)
try:
    keys={}
    for i in SEATS:
        ssh('mkdir -m 700 '+home+'/'+i)
        gpg(i,"--pinentry-mode loopback --passphrase '' --quick-generate-key",i+'@example.invalid','rsa3072','encr','1d')
        keys[i]=base64.b64encode(gpg(i,'--export')).decode()
    with tempfile.TemporaryDirectory() as t:
        def call(body):
            return api('sys/init',data=body)
        deliver(Path(t),keys,call)
        result=deliver(Path(t),keys,call)
        for i in SEATS:
            raw=base64.b64decode(result['packets'][i])
            secret=gpg(i,'--decrypt',data=raw).decode().strip()
            if i in 'AC':
                status=api('sys/unseal',data={'key':secret})
                assert status['sealed']==(i=='A')
            if i=='admin':
                wait_leader()
                api('auth/token/revoke-self',secret,{})
        print('PASS encrypted init, resumed packets, quorum and revocation')
finally:
    ssh('rm -rf '+home)
