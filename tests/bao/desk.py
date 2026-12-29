"""Loopback-only test console. The lab controller owns both Podman namespaces."""
import base64
import hashlib
import json
import os
import secrets
import subprocess
import time
from http.server import HTTPServer,BaseHTTPRequestHandler
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from portal_otp import code

ORIGIN='http://127.0.0.1:49189'
ROOT=Path(__file__).parent
STORE="""import os,sys
os.umask(0o077)
with open('/archive/'+sys.argv[1],'xb') as f:
 f.write(sys.stdin.buffer.read())
 f.flush()
 os.fsync(f.fileno())
"""
READ="import sys;sys.stdout.buffer.write(open('/archive/'+sys.argv[1],'rb').read())"


def run(container,args,data=b''):
    return subprocess.run(['podman','exec','-i',container,'/opt/ee/bin/python',*args],
        input=data,capture_output=True,timeout=125,check=True).stdout


def archive(op,data=b''):
    return run('aevp-broker-test',['/opt/read/archive.py',op],data).strip()


def local(op,**kw):
    data=json.dumps(['custodian',dict(op=op,**kw)]).encode()+b'\n'
    result=json.loads(run('aevp-broker-test',['/opt/read/broker.py','request'],data))
    if 'error' in result:
        raise ValueError
    return result


class Desk:
    def __init__(self,root,seeds):
        self.seeds=seeds
        self.sessions={}
        self.used={}
        self.fail={}
        self.root=root
        audit=root/'custody-audit.jsonl'
        self.log=[json.loads(line) for line in audit.read_text().splitlines()[-6:]] if audit.exists() else []
        self.pending=None
        self.part=None
        self.file=root/'custody-index.json'
        key=root/'recovery.key'
        if not key.exists():
            with key.open('xb') as f:
                os.fchmod(f.fileno(),0o600)
                f.write(AESGCM.generate_key(bit_length=256))
        self.box=AESGCM(key.read_bytes())

    def backup(self):
        raw=archive('backup')
        name=secrets.token_hex(12)
        iv=os.urandom(12)
        blob=iv+self.box.encrypt(iv,raw,name.encode())
        run('aevp-site-test',['-c',STORE,name],blob)
        self.decode(name)
        meta=dict(name=name,size=len(blob),digest=hashlib.sha256(blob).hexdigest()[:16],
                  version=json.loads(raw)['version'])
        tmp=self.file.with_suffix('.tmp')
        tmp.write_text(json.dumps(meta))
        tmp.replace(self.file)

    def decode(self,name):
        blob=run('aevp-site-test',['-c',READ,name])
        return self.box.decrypt(blob[:12],blob[12:],name.encode())

    def login(self,seat,otp):
        step=int(time.time())//30
        if seat not in self.seeds:
            raise PermissionError
        k=(seat,step)
        self.fail[k]=self.fail.get(k,0)+1
        if self.fail[k]>5 or self.used.get(seat,0)>=step or not secrets.compare_digest(
                code(self.seeds[seat],step),otp.encode()):
            raise PermissionError
        self.used[seat]=step
        token=secrets.token_urlsafe(32)
        self.sessions[token]=(seat,time.monotonic()+300)
        return dict(token=token)

    def request(self,token,req):
        op=req['op']
        if op=='login':
            return self.login(req['seat'],req['otp'])
        seat,end=self.sessions[token]
        if time.monotonic()>=end:
            raise PermissionError
        if op=='logout':
            del self.sessions[token]
            return {}
        if self.pending and time.monotonic()>self.pending[2]:
            self.pending=None
        meta=json.loads(self.file.read_text()) if self.file.exists() else None
        state=json.loads(archive('state'))
        if op=='state':
            record={} if state['sealed'] else local_status()
            return dict(**state,version=record.get('version',0),approved=record.get('approved',False),
                        used=record.get('used',False),site=meta,seat=seat,events=self.log[-6:][::-1],
                        pending=self.pending is not None,canRestore=bool(self.pending and seat!=self.pending[0]))
        if op=='revoke':
            local('revoke')
            self.pending=None
        elif op=='lock' and not state['sealed']:
            local('revoke')
            self.pending=self.part=None
            archive('lock')
        elif op=='part' and state['sealed'] and seat!=self.part:
            archive('part'+seat)
            self.part=seat if state['progress']==0 else None
        elif op=='approve' and not state['sealed'] and not self.pending:
            local('approve',version=req['version'],otp=req['otp'])
        elif op=='backup' and not state['sealed'] and not self.pending:
            self.backup()
        elif op=='prepare' and meta and not state['sealed'] and not self.pending:
            local('revoke')
            self.pending=(seat,meta['name'],time.monotonic()+120)
        elif op=='restore' and self.pending and seat!=self.pending[0] and meta and not state['sealed']:
            if self.pending[1]!=meta['name'] or time.monotonic()>self.pending[2]:
                raise PermissionError
            local('revoke')
            raw=self.decode(meta['name'])
            result=archive('restore',raw)
            if result!=b'sealed' and int(result)!=json.loads(raw)['version']:
                raise ValueError
            self.pending=None
        else:
            raise PermissionError
        event=dict(at=time.strftime('%H:%M:%S'),op=op,seat=seat)
        self.log.append(event)
        with (self.root/'custody-audit.jsonl').open('a') as f:
            f.write(json.dumps(event)+'\n')
        return {'ok':True}


def local_status():
    return json.loads(run('aevp-broker-test',['/opt/read/broker.py','request'],
                          b'["engineer",{"op":"status"}]\n'))


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def respond(self,status,body,mime='application/json'):
        self.send_response(status)
        self.send_header('Content-Type',mime+'; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header('X-Content-Type-Options','nosniff')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get('Host')!='127.0.0.1:49189':
            return self.respond(403,b'{}')
        if getattr(self.server,'wizard',False) and self.path in ('/','/first.js'):
            html=self.path=='/'
            return self.respond(200,(ROOT/('first.html' if html else 'first.js')).read_bytes(),
                                'text/html' if html else 'text/javascript')
        if self.path=='/':
            return self.respond(200,(ROOT/'desk.html').read_bytes(),'text/html')
        if self.path=='/desk.js':
            return self.respond(200,(ROOT/'desk.js').read_bytes(),'text/javascript')
        self.respond(404,b'{}')

    def do_POST(self):
        try:
            size=int(self.headers['Content-Length'])
            if (self.path!='/action' or not 0<size<=2048 or self.headers.get('Origin')!=ORIGIN
                    or self.headers.get('Host')!='127.0.0.1:49189'
                    or self.headers.get_content_type()!='application/json'):
                raise PermissionError
            out=self.server.desk.request(self.headers.get('X-Desk'),json.loads(self.rfile.read(size)))
            self.respond(200,json.dumps(out).encode())
        except Exception:
            self.respond(403,b'{"error":"denied"}')


def start(root,seeds):
    import threading
    server=HTTPServer(('127.0.0.1',49189),Handler)
    server.desk=Desk(root,seeds)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    return server
