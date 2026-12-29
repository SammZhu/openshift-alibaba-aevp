"""Unix socket custody service, no administrative credential or shell endpoint."""
import hmac
import json
import os
import secrets
import sqlite3
import subprocess
import struct
import time
import socketserver, stat
from pathlib import Path
from status import read


ROOT=Path(__file__).resolve().parent
db=sqlite3.connect(ROOT/'control.db',check_same_thread=False)
db.executescript("""
CREATE TABLE IF NOT EXISTS seats(name TEXT PRIMARY KEY,secret BLOB UNIQUE,used INTEGER DEFAULT 0,tries INTEGER DEFAULT 0,window INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS actions(id TEXT PRIMARY KEY,author TEXT,at INTEGER,state TEXT,reviewer TEXT);
CREATE TABLE IF NOT EXISTS events(at INTEGER,seat TEXT,event TEXT);
""")
sessions={}
owners={}


def code(seed,n):
    d=hmac.digest(seed,struct.pack('>Q',n),'sha1')
    offset=d[-1]&15
    return '%06d'%((int.from_bytes(d[offset:offset+4],'big') & 0x7fffffff)%1000000)


def login(seat,otp,binding):
    step=int(time.time())//30
    with db:
        secret,used,tries,window=db.execute('SELECT secret,used,tries,window FROM seats WHERE name=?',(seat,)).fetchone()
        count=tries+1 if window==step else 1
        ok=False
        if count<=5 and used<step and isinstance(otp,str) and otp.isascii():
            seed=subprocess.run(['openssl','pkeyutl','-decrypt','-inkey',str(ROOT/'wrap.pem'),
                '-pkeyopt','rsa_padding_mode:oaep','-pkeyopt','rsa_oaep_md:sha256'],input=secret,
                capture_output=True,check=True).stdout
            ok=hmac.compare_digest(code(seed,step),otp)
        db.execute('UPDATE seats SET tries=?,window=?,used=? WHERE name=?',(count,step,step if ok else used,seat))
        db.execute('INSERT INTO events VALUES(?,?,?)',(int(time.time()),seat,'登录' if ok else '拒绝登录'))
    if not ok:
        raise PermissionError
    token=secrets.token_urlsafe(32)
    sessions[token]=(seat,time.monotonic()+300,binding)
    return dict(token=token)


def handle(token,data,binding):
    op=data['op']
    if op=='login':
        if data['seat'] not in ('A','B') or owners.get(binding,(data['seat'],))[0]!=data['seat']:
            raise PermissionError
        result=login(data['seat'],data['otp'],binding)
        owners[binding]=(data['seat'],time.monotonic()+28800)
        return result
    seat,end,owner=sessions[token]
    if owner!=binding:
        raise PermissionError
    if end<=time.monotonic():
        del sessions[token]
        raise PermissionError
    if op=='logout':
        del sessions[token]
        return {}
    now=int(time.time())
    health=read()
    audit=Path('audit/aevp.jsonl')
    protected=not audit.is_symlink() and audit.is_file() and audit.stat().st_mode&0o777==0o600 and audit.stat().st_size>0
    with db:
        db.execute("UPDATE actions SET state='expired' WHERE state='pending' AND at<=?",(now-120,))
        pending=db.execute("SELECT id,author,at FROM actions WHERE state='pending'").fetchone()
        if op=='request' and not pending:
            pending=(secrets.token_hex(16),seat,now)
            db.execute("INSERT INTO actions VALUES(?,?,?,'pending',NULL)",pending)
        elif op in ('confirm','cancel') and pending and pending[0]==data.get('id'):
            if op=='cancel' and seat!=pending[1]:
                raise PermissionError
            if op=='confirm':
                if seat==pending[1] or not protected or health['sealed'] or health['standby'] or not health['initialized']:
                    raise PermissionError
            db.execute("UPDATE actions SET state=?,reviewer=? WHERE id=?",(op,seat,pending[0]))
            pending=None
        elif op!='state':
            raise PermissionError
        if op!='state':
            db.execute('INSERT INTO events VALUES(?,?,?)',(now,seat,op))
    return dict(health=health,audit=protected,seat=seat,id=pending[0] if pending else '',
                expires=pending[2]+120 if pending else 0,remaining=int(end-time.monotonic()),other=bool(pending and pending[1]!=seat),
                events=db.execute('SELECT at,seat,event FROM events ORDER BY rowid DESC LIMIT 8').fetchall())


class Channel(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(5)
        reply=process(self.rfile.readline(1024))
        self.wfile.write(json.dumps(reply).encode()+b'\n')


def process(line):
    try:
        owner,token,data=json.loads(line)
        if not isinstance(owner,str) or len(owner)!=64:
            raise PermissionError
        for key,(_,expiry) in list(owners.items()):
            if expiry<=time.monotonic():
                del owners[key]
        for k,(_,end,_) in list(sessions.items()):
            if end<=time.monotonic():
                del sessions[k]
        result=handle(token,data,owner)
        reply=[200,result]
    except (PermissionError,KeyError,TypeError,ValueError):
        reply=[403,{}]
    except Exception:
        reply=[503,{}]
    return reply


def relay(path):
    import re
    label=subprocess.check_output(['podman','inspect',os.environ['AEVP_DESK_PORTAL'],'--format','{{.ProcessLabel}}'],text=True).strip().split(':',3)[3]
    if not re.fullmatch('s0:c[0-9]+,c[0-9]+',label):
        raise ValueError()
    cmd=['podman','run','--rm','--pull=never','--name','aevp-desk-relay','--network=none',
         '--log-driver=none','--read-only','--user=0','--cap-drop=all','--security-opt=no-new-privileges',
         '--security-opt=label=level:'+label,'--entrypoint=/opt/venv/bin/python','-i',
         '-v',str(path.parent)+':/ipc:rw',os.environ['AEVP_DESK_IMAGE'],'-I','-B','-u','-c',(ROOT/'relay.py').read_text()]
    with subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE) as child:
        if child.stdout.readline()!=b'ready\n':
            raise RuntimeError()
        subprocess.run(['setfacl','-m','u:'+str(int(os.environ['AEVP_DESK_UID']))+':rw',str(path)],check=True)
        for line in child.stdout:
            child.stdin.write(json.dumps(process(line)).encode()+b'\n')
            child.stdin.flush()
        raise RuntimeError('relay stopped')


def listen(path):
    os.umask(0o077)
    if path.exists():
        if not stat.S_ISSOCK(path.lstat().st_mode):
            raise RuntimeError('unexpected path')
        path.unlink()
    server=socketserver.UnixStreamServer(str(path),Channel)
    path.chmod(0o600)
    uid=os.environ.get('AEVP_DESK_UID')
    if uid:
        subprocess.run(['setfacl','-m','u:'+str(int(uid))+':rw',str(path)],check=True)
    return server


if __name__=='__main__':
    if os.environ.get('AEVP_DESK_IMAGE'):
        relay(Path(os.environ['AEVP_DESK_SOCKET']))
    with listen(Path(os.environ.get('AEVP_DESK_SOCKET','control/desk.sock'))) as server:
        server.serve_forever()
