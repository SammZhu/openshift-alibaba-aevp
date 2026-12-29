"""Disposable, synthetic material only. No live endpoint or user keyring."""
import base64
import json
import re
import secrets
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag
from delivery import deliver, SEATS

bao, broker, ee = sys.argv[1:]
assert all(re.fullmatch('[a-f0-9]{64}', c) for c in (bao, broker, ee))
assert not sys.flags.optimize
policy = Path('deploy/custody')
client = """
import sys,json,http.client
path,token,data=json.load(sys.stdin)
c=http.client.HTTPConnection('127.0.0.1',8200,timeout=55 if path=="sys/init" else 8)
c.request('GET' if data is None else 'POST','/v1/'+path,
    None if data is None else json.dumps(data),{'X-Vault-Token':token,'Content-Type':'application/json'})
r=c.getresponse()
print(json.dumps([r.status,json.loads(r.read() or '{}')]))
"""


def run(args, data=b''):
    p=subprocess.run(args,input=data,capture_output=True,timeout=90)
    if p.returncode:
        raise RuntimeError(args[0]+' returned '+str(p.returncode))
    return p.stdout


def api(path, token='', data=None, expected=(200,204)):
    raw=run(['podman','exec','-i',broker,'/opt/ee/bin/python','-I','-c',client],
            json.dumps([path,token,data]).encode())
    status,body=json.loads(raw)
    if status not in expected:
        raise RuntimeError(path+' HTTP '+str(status))
    return body


def gpg(home,*args,data=b''):
    home.mkdir(mode=0o700,exist_ok=True)
    return run(['gpg','--no-options','--homedir',str(home),'--batch','--no-auto-key-retrieve',
                '--pinentry-mode','loopback','--passphrase','',*args],data)


def leader():
    for _ in range(30):
        if api('sys/leader')['is_self']:
            return
        time.sleep(.25)
    raise RuntimeError('no leader')


def exercise(base):
    pubs={}
    for seat in SEATS:
        src=base/('src-'+seat)
        gpg(src,'--quick-generate-key',seat+'@test.invalid','rsa3072','cert','1d')
        fp=gpg(src,'--with-colons','--list-keys').split(b'fpr:::::::::')[1].split(b':')[0].decode()
        gpg(src,'--quick-add-key',fp,'rsa3072','encr','1d')
        pub=gpg(src,'--export',fp)
        pubs[seat]=base64.b64encode(pub).decode()
        archive=base/(seat+'.test')
        box=AESGCM(AESGCM.generate_key(bit_length=256))
        nonce=secrets.token_bytes(12)
        aad=(seat+fp).encode()
        archive.write_bytes(nonce+box.encrypt(nonce,gpg(src,'--export-secret-keys',fp),aad))
        blob=archive.read_bytes()
        try:
            box.decrypt(blob[:12],blob[12:],aad+b'wrong')
        except InvalidTag:
            pass
        else:
            raise AssertionError
        restore=base/('restored-'+seat)
        gpg(restore,'--import',data=box.decrypt(blob[:12],blob[12:],aad))
        assert gpg(restore,'--export',fp)==pub
    packets=deliver(base,pubs,lambda body:api('sys/init',data=body))['packets']
    def decrypt(seat):
        return gpg(base/('restored-'+seat),'--decrypt',data=base64.b64decode(packets[seat])).strip().decode()
    root=decrypt('admin')
    def unlock(pair):
        for index,seat in enumerate(pair):
            state=api('sys/unseal',data={'key':decrypt(seat)})
            assert state['sealed']==(index==0) and state['t']==2 and state['n']==3
        leader()
    unlock('AB')
    print('PASS restored fingerprints x4, first quorum AB',flush=True)
    yield
    api('sys/mounts/aevp',root,{'type':'kv','options':{'version':'2'}})
    for name in ('ee-read','audit-view'):
        api('sys/policies/acl/'+name,root,{'policy':(policy/(name+'.hcl')).read_text()})
    def issue(name, uses):
        return api('auth/token/create',root,{'policies':[name],'no_default_policy':True,
            'ttl':'5m','explicit_max_ttl':'5m','num_uses':uses})['auth']['client_token']
    audit=issue('audit-view',8)
    item='aevp/data/north/probe'
    secret=secrets.token_hex(32)
    api(item,root,{'data':{'sample':secret}})
    assert 'file/' in api('sys/audit',audit)['data']
    api(item,audit,expected=(403,))
    yield
    limited=issue('ee-read',5)
    api(item,limited,{},(403,))
    api('aevp/data/south/probe',limited,expected=(403,))
    api('sys/audit',limited,expected=(403,))
    api('auth/token/revoke',root,{'token':limited})
    api(item,limited,expected=(403,))
    yield
    once=issue('ee-read',1)
    sample=api(item,once)['data']['data']['sample']
    api(item,once,expected=(403,))
    nonce=secrets.token_hex(16)
    import hmac
    response=run(['podman','exec','-i',ee,'/opt/ee/bin/python','-I','-c',
        'import sys,hmac;print(hmac.digest(sys.stdin.buffer.read(),sys.argv[1].encode(),"sha256").hex())',nonce],sample.encode())
    assert response.strip().decode()==hmac.digest(secret.encode(),nonce.encode(),'sha256').hex()
    def checklog():
        log=run(['podman','exec',bao,'cat','/tmp/events.json'])
        assert all(x.encode() not in log for x in (secret,root,once,audit,limited))
        entries=[json.loads(row) for row in log.splitlines()]
        assert any(e['type']=='response' and e['request']['path']==item for e in entries)
    checklog()
    print('PASS least privilege, denial, emergency revocation, one use, EE proof, audit',flush=True)
    yield
    run(['podman','restart',bao])
    time.sleep(3)
    assert api('sys/seal-status')['sealed']
    unlock('BC')
    assert 'file/' in api('sys/audit',audit)['data']
    assert api(item,issue('ee-read',1))['data']['data']['sample']==secret
    checklog()
    print('PASS restart, sealed, restored quorum BC, persistence',flush=True)
    yield

if __name__=='__main__':
    with tempfile.TemporaryDirectory(dir='/tmp',prefix='quota-') as folder:
        base=Path(folder)
        try:
            from quorum_browser import verify
            verify(base,exercise(base))
        finally:
            for home in base.iterdir():
                if home.is_dir():
                    subprocess.run(['/usr/local/MacGPG2/bin/gpgconf','--homedir',str(home),'--kill','gpg-agent'],capture_output=True)
