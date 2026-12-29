"""One-shot synthetic probe. No listener or caller-selected path."""
import http.client,ssl,json,secrets,hmac,subprocess,sys,os
from pathlib import Path

ITEM='aevp-probe/data/north/probe'
ROLE='auth/aevp-probe/role/ee'
LOGIN='auth/aevp-probe/login'
EE='localhost/aevp-install-ee:dev'
HERE=Path(__file__).resolve().parent

def require(ok):
    if not ok:
        raise RuntimeError('check failed')

def api(path,token='',body=None,expected=(200,204)):
    ctx=ssl.create_default_context(cafile='probe/ca.pem')
    ctx.load_cert_chain('probe/client.pem','probe/client.key')
    c=http.client.HTTPSConnection('127.0.0.1',8200,context=ctx,timeout=8)
    try:
        c.request('GET' if body is None else 'POST','/v1/'+path,
                  json.dumps(body) if body is not None else None,
                  {'X-Vault-Token':token,'Content-Type':'application/json'})
        r=c.getresponse()
        if r.status not in expected:
            raise RuntimeError(path+' HTTP '+str(r.status))
        return json.loads(r.read() or '{}')
    finally:
        c.close()


def execute(ticket,ref):
    token=api(LOGIN,body=ticket)['auth']['client_token']
    api(LOGIN,body=ticket,expected=(400,403))
    sample=api(ITEM,token)['data']['data']['sample']
    api(ITEM,token,expected=(403,))
    challenge=secrets.token_hex(32)
    cmd=['podman','run','--rm','--pull=never','--network=none','--read-only','--cap-drop=all',
         '--security-opt=no-new-privileges','--log-driver=none','--ulimit','core=0:0','-i',
         '--entrypoint=/opt/ee/bin/python',ref,'-I','-B','-c',
         'import sys,hmac;print(hmac.digest(sys.stdin.buffer.read(),sys.argv[1].encode(),"sha256").hex())',challenge]
    proof=subprocess.run(cmd,input=sample.encode(),capture_output=True,timeout=40,check=True).stdout.strip()
    require(hmac.compare_digest(proof,hmac.digest(sample.encode(),challenge.encode(),'sha256').hex().encode()))
    return token,sample

if __name__=='__main__':
    execute(json.load(sys.stdin),(HERE/'image').read_text().strip())
    print('EE PASS')
