"""Offline holder validation and single-shot encrypted initialization. No secret output."""
import base64
import hashlib
import json
import os
import ssl
import subprocess
import tempfile
import time
from pathlib import Path

SEATS=('A','B','C','admin')


def public(raw, fingerprint):
    with tempfile.TemporaryDirectory() as home:
        def gpg(*args, data=None):
            return subprocess.run(['gpg','--no-options','--homedir',home,'--batch',
                '--no-auto-key-retrieve',*args],input=data,capture_output=True,
                check=True,timeout=15).stdout
        def rows(data):
            return [s.split(':') for s in data.decode().splitlines()]
        info=rows(gpg('--with-colons','--show-keys',data=raw))
        if sum(r[0]=='pub' for r in info)!=1 or any(r[0] in ('sec','ssb') for r in info):
            raise ValueError('one public key required')
        gpg('--import',data=raw)
        actual=rows(gpg('--with-colons','--list-keys'))
        primary=next(r for r in actual if r[0]=='fpr')[9]
        if primary!=fingerprint or not any(r[0] in ('pub','sub') and r[1] not in ('r','e','d','i')
                and 'e' in r[11] and r[3]=='1' and int(r[2])>=3072 for r in actual):
            raise ValueError('fingerprint or encryption capability mismatch')
        return base64.b64encode(gpg('--export',primary)).decode()


def durable(folder,name,value):
    tmp=folder/(name+'.tmp')
    with tmp.open('xb') as f:
        f.write(json.dumps(value,sort_keys=True).encode())
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp,folder/name)
    fd=os.open(folder,os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def deliver(folder,keys,call):
    if set(keys)!=set(SEATS) or len(set(keys.values()))!=4:
        raise ValueError('four distinct recipients required')
    digest=hashlib.sha256(json.dumps(keys,sort_keys=True).encode()).hexdigest()
    path=folder/'encrypted.json'
    if path.exists():
        packet=json.loads(path.read_bytes())
        if packet['binding']!=digest or not call(None)['initialized']:
            raise ValueError('wrong recipient set or store')
        return packet
    if (folder/'pending.json').exists() or call(None)['initialized']:
        raise RuntimeError('ambiguous initialization, stop for independent review')
    # The caller holds the exclusive delivery lock.
    durable(folder,'pending.json',dict(binding=digest))
    response=call(dict(secret_shares=3,secret_threshold=2,
                       pgp_keys=[keys[k] for k in SEATS[:3]],root_token_pgp_key=keys['admin']))
    shares=response['keys_base64']
    if len(shares)!=3:
        raise ValueError('unexpected count')
    payload=dict(zip(SEATS,shares+[response['root_token']]))
    for value in payload.values():
        data=base64.b64decode(value,validate=True)
        if len(data)<384 or data[0] not in (0x84,0x85,0x86,0xc1):
            raise ValueError('expected encrypted OpenPGP packet')
    packet=dict(binding=digest,packets=payload)
    durable(folder,'encrypted.json',packet)
    return packet


def main():
    import fcntl
    os.umask(0o077)
    home=Path.home()/'.local/share/aevp-lite'
    folder=home/'delivery'
    folder.mkdir(mode=0o700,exist_ok=True)
    with (folder/'lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        login=home/'portal-login'
        expected=json.loads((login/'recipients.json').read_bytes())
        def require_review():
            proof=json.loads((login/'custody-approval.json').read_bytes())
            digest=hashlib.sha256(json.dumps(expected,sort_keys=True).encode()).hexdigest()
            if (proof.get('state')!='approved' or proof.get('digest')!=digest or
                not time.time()<proof['until']<=time.time()+900 or not proof['author'] or
                not proof['reviewer'] or proof['author']==proof['reviewer'] or
                json.loads((login/'recipients.json').read_bytes())!=expected):
                raise PermissionError
        require_review()
        if len(set(expected.values()))!=4:
            raise ValueError('distinct fingerprints required')
        keys={k:public((folder/(k+'.gpg')).read_bytes(),expected[k]) for k in SEATS}
        ctx=ssl.create_default_context(cafile=str(home/'probe/ca.pem'))
        ctx.load_cert_chain(home/'probe/client.pem',home/'probe/client.key')
        def call(body):
            require_review()
            import http.client
            conn=http.client.HTTPSConnection('127.0.0.1',8200,context=ctx,timeout=90)
            try:
                conn.request('GET' if body is None else 'PUT','/v1/sys/init',
                             None if body is None else json.dumps(body),{'Content-Type':'application/json'})
                response=conn.getresponse()
                if response.status!=200:
                    raise RuntimeError('initialization refused')
                return json.load(response)
            finally:
                conn.close()
        deliver(folder,keys,call)
        print('encrypted envelopes available')

if __name__=='__main__':
    main()
