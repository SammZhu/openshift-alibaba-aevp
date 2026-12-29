"""Isolated OpenBao integration. Synthetic samples only, no external routes."""
import base64
import json
import os
import re
import secrets
import socket
import socketserver
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.twofactor.totp import TOTP
from cryptography.hazmat.primitives.hashes import SHA1

SOCK='/tmp/test.sock'
AUTH=Path('/tmp/lab-access')
ITEM='lab/data/north/wlc'


def api(path, token='', data=None):
    req=urllib.request.Request('http://127.0.0.1:8200/v1/'+path,
        headers={'X-Vault-Token':token,'Content-Type':'application/json'},
        data=None if data is None else json.dumps(data).encode())
    with urllib.request.urlopen(req,timeout=60) as response:
        return json.loads(response.read() or '{}')


def unlock(keys):
    first=api('sys/unseal',data={'key':keys[0]})
    assert first['sealed'] and first['progress']==1
    assert not api('sys/unseal',data={'key':keys[1]})['sealed']
    for _ in range(120):
        if api("sys/leader")["is_self"]:
            return
        time.sleep(.5)
    raise RuntimeError("no leader")


def setup():
    init=api('sys/init',data={'secret_shares':3,'secret_threshold':2})
    unlock(init['keys'])
    root=init['root_token']
    Path('/tmp/shares').write_text(json.dumps(init['keys']))
    provision(root)


def provision(root):
    api('sys/policies/acl/restore',root,{'policy': 'path "sys/storage/raft/snapshot" { capabilities=["read","update","sudo"] } path "sys/seal" { capabilities=["update","sudo"] }'})
    recovery=api('auth/token/create',root,{'no_parent':True,'policies':['restore'],'ttl':'45m','no_default_policy':True})
    Path('/tmp/recovery').write_text(recovery['auth']['client_token'])
    api('sys/mounts/lab',root,{'type':'kv','options':{'version':'2'}})
    api('sys/mounts/transit',root,{'type':'transit'})
    api('transit/keys/wlc',root,{'type':'rsa-3072','exportable':False})
    rules='''path "lab/data/north/wlc" { capabilities=["create","read","update"] }
path "transit/keys/wlc" { capabilities=["read"] }
path "transit/decrypt/wlc" { capabilities=["update"] }'''
    api('sys/policies/acl/lab',root,{'policy':rules})
    token=api('auth/token/create',root,{'no_parent':True,'policies':['lab'],'ttl':'45m','no_default_policy':True})['auth']['client_token']
    api('auth/token/revoke-self',root,{})
    for endpoint in ('sys/policies/acl/lab','lab/data/other','transit/export/encryption-key/wlc'):
        try:
            api(endpoint,token)
        except urllib.error.HTTPError as err:
            if err.code==403:
                continue
        raise RuntimeError('ACL')
    api('transit/keys/wlc',token)
    with AUTH.open('x') as f:
        f.write(token)


def job(packet):
    aad=f"north/cn-wulanchabu/primary/{packet['version']}".encode()
    key=api('transit/decrypt/wlc',AUTH.read_text(),{'ciphertext':'vault:v1:'+packet['wrapped']})['data']['plaintext']
    raw=AESGCM(base64.b64decode(key)).decrypt(base64.b64decode(packet['iv']),
        base64.b64decode(packet['cipher']),aad)
    if not re.fullmatch(rb'LAB-[0-9a-f]{32}',raw):
        raise ValueError


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(6)
        try:
            role, req=json.loads(self.rfile.readline(4096))
            out=self.server.state.run(role, req)
        except Exception:
            out={'error':'denied'}
        self.wfile.write(json.dumps(out).encode()+b'\n')


class State:
    seed=None
    grant=None
    enhanced=os.environ.get('PROFILE')=='enhanced'

    def approve(self, role,req,v,cas):
        if role!='custodian' or not self.enhanced or not v:
            raise PermissionError
        step=int(time.time())//30
        if getattr(self,'last',0)>=step:
            raise PermissionError
        TOTP(self.second,6,SHA1(),30).verify(req['otp'].encode(),step*30)
        self.last=step
        self.blocked=False
        self.grant=(v,cas,time.monotonic()+90)
        return dict(approved=True)

    window=0
    attempts=0
    used=0

    def run(self,role,req):
        if role=='init' and self.seed is None:
            self.seed,self.second=[base64.b64decode(x,validate=True) for x in req]
            return {}
        if role=='custodian' and req=={'op':'revoke'}:
            self.grant=None
            self.blocked=True
            return {'revoked':True}
        token=AUTH.read_text()
        try:
            data=api(ITEM,token)['data']
            cas=data['metadata']['version']
            record=data['data']
        except urllib.error.HTTPError as e:
            if e.code!=404:
                raise
            cas=0
            record=dict(version=0,used=False)
        v=record['version']
        approved=bool(self.grant and self.grant[:2]==(v,cas) and self.grant[2]>time.monotonic())
        op=req['op']
        if op=='status' and role in ('engineer','reviewer'):
            public=''
            if role=='reviewer':
                pem=api('transit/keys/wlc',token)['data']['keys']['1']['public_key']
                public=base64.b64encode(serialization.load_pem_public_key(pem.encode()).public_bytes(
                    serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).decode()
            return dict(version=v,used=record['used'],public=public,enhanced=self.enhanced,approved=approved)
        if type(req['version'])!=int or req['version']!=v:
            raise ValueError
        if op=='approve' and not record['used']:
            return self.approve(role,req,v,cas)
        if op=='seal' and role=='reviewer' and set(req)=={'op','version','otp','iv','wrapped','cipher'}:
            step=int(time.time())//30
            if step!=self.window:
                self.attempts=0
                self.window=step
            self.attempts+=1
            if self.attempts>5 or self.used>=step:
                raise ValueError
            TOTP(self.seed,6,SHA1(),30).verify(req['otp'].encode(),step*30)
            self.used=step
            record={}
            for k,n in [('iv',12),('wrapped',384),('cipher',52)]:
                if len(base64.b64decode(req[k],validate=True))!=n:
                    raise ValueError
                record[k]=req[k]
            record.update(version=v+1,used=False)
            api(ITEM,token,dict(data=record,options={'cas':cas}))
            return dict(version=v+1)
        if op=='probe' and role=='engineer' and v and not record['used'] and set(req)=={'op','version'}:
            if getattr(self,'blocked',False) or (self.enhanced and not approved):
                raise PermissionError
            self.grant=None
            record['used']=True
            api(ITEM,token,dict(data=record,options={'cas':cas}))
            subprocess.run([sys.executable,'-IB',__file__,'job'],input=json.dumps(record).encode(),
                check=True,timeout=5,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env={})
            return {'result':'fixture-ok'}
        raise PermissionError


def main():
    os.umask(0o077)
    if len(sys.argv)==1:
        if State.enhanced:
            subprocess.Popen([sys.executable,'-IB','/opt/read/channel.py','server'])
        with socketserver.UnixStreamServer(SOCK,Handler) as server:
            server.state=State()
            server.serve_forever()
    elif sys.argv[1]=='init':
        setup()
    elif sys.argv[1]=='job':
        job(json.load(sys.stdin))
    elif sys.argv[1]=='request':
        with socket.socket(socket.AF_UNIX) as conn:
            conn.connect(SOCK)
            conn.sendall(sys.stdin.buffer.readline(4096))
            sys.stdout.buffer.write(conn.makefile('rb').readline(4096))


if __name__=='__main__':
    try:
        main()
    except Exception as err:
        print(type(err).__name__,getattr(err,"code",0),err.__traceback__.tb_next.tb_lineno)
        sys.exit(1)
