"""Disposable broker only. Encrypted packages leave the Pod, raw shares never do."""
from broker import api, provision
from archive import wait_leader
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import os, json, sys, secrets, hashlib, base64
from pathlib import Path

os.umask(0o077)
state=Path('/tmp/ceremony')
def pack(seat,password,data=None,blob=None):
    if not 14<=len(password)<=128:
        raise ValueError
    raw=base64.b64decode(blob,validate=True) if blob else secrets.token_bytes(28)
    key=hashlib.scrypt(password.encode(),salt=raw[:16],n=32768,r=8,p=1,dklen=32,maxmem=67108864)
    aad=('AEVP-LAB-1/'+seat).encode()
    if data:
        return base64.b64encode(raw+AESGCM(key).encrypt(raw[16:28],data.encode(),aad)).decode()
    return AESGCM(key).decrypt(raw[16:28],raw[28:],aad).decode()

def handle(q):
    op=q['op']
    seat=q['seat']
    if seat not in '123' or len(seat)!=1:
        raise ValueError
    if op=='generate' and (seat!='1' or state.exists()):
        raise PermissionError
    if op=='generate':
        init=api('sys/init',data={'secret_shares':3,'secret_threshold':2})
        with state.open('x') as f:
            json.dump(dict(keys=init['keys'],root=init['root_token'],saved=[],sent=[],parts=[]),f)
    d=json.loads(state.read_text()) if state.exists() else {}
    if op=='view':
        st=api('sys/seal-status')
        return dict(seat=seat,created=bool(d),saved=d.get('saved',[]),parts=(d.get('resume',[]) if st['progress'] else []) if d.get('done') and st['sealed'] else d.get('parts',[]),progress=st['progress'],
                    sealed=st['sealed'],done=d.get('done',False))
    if op=='resume' and d.get('done'):
        status=api('sys/seal-status')
        if not status['sealed']:
            raise PermissionError
        previous=d.get('resume',[]) if status['progress'] else []
        if seat in previous:
            raise PermissionError
        share=pack(seat,q['password'],blob=q['packet'])
        result=api('sys/unseal',data={'key':share})
        d['resume']=previous+[seat]
        if not result['sealed']:
            wait_leader()
            d['parts']=d['resume']
        tmp=state.with_suffix('.new')
        tmp.write_text(json.dumps(d))
        tmp.replace(state)
        return {'ok':True}
    if d.get('done') or not d:
        raise PermissionError
    if op=='download' and seat not in d['saved']:
        packet=pack(seat,q['password'],d['keys'][int(seat)-1])
        d['sent']=list(set(d['sent']+[seat]))
    elif op in ('confirm','unlock') and seat in d['sent']:
        share=pack(seat,q['password'],blob=q['packet'])
        if not secrets.compare_digest(share,d['keys'][int(seat)-1]):
            raise PermissionError
        if op=='confirm' and seat not in d['saved']:
            d['saved'].append(seat)
        elif op=='unlock' and len(d['saved'])==3 and seat not in d['parts']:
            result=api('sys/unseal',data={'key':share})
            d['parts'].append(seat)
            if not result['sealed']:
                wait_leader()
                provision(d.pop('root'))
                del d['keys']
                d['done']=True
        else:
            raise PermissionError
    elif op!='generate':
        raise PermissionError
    tmp=state.with_suffix('.new')
    tmp.write_text(json.dumps(d))
    tmp.replace(state)
    return {'packet':packet} if op=='download' else {'ok':True}

if __name__=='__main__':
    print(json.dumps(handle(json.load(sys.stdin))))
