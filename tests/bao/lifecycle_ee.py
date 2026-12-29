"""Crash/restart fixture. Keep only synthetic object parts and CLI checkpoints."""
import json,os,secrets,socket,sys,tempfile,time,threading
from pathlib import Path
import resume_test as mock
from credential_cli import fetch
from resume import digest,upload

binding,phase=sys.argv[1:]
root=Path('/work')
src=root/'iso.bin'
assert socket.if_nameindex()==[(1,'lo')] and socket.gethostbyname(mock.soak.host)=='127.0.0.1'
assert not sys.flags.optimize

def check(key):
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(5)
        sock.connect('/run/aevp-job/sts.sock')
        sock.sendall(json.dumps(dict(binding=key,operation='check')).encode()+b'\n')
        with sock.makefile('rb') as stream:
            return json.loads(stream.readline(256))==dict(active=True,binding=key)

if phase=='pending':
    mock.denied(fetch,'oss:PutObject',binding)
    sys.exit(0)

if phase=='start':
    src.write_bytes(secrets.token_bytes(5*1024**2+137))
else:
    assert phase=='recover'
    for n in (1,2,3):
        mock.parts[n]=(root/str(n)).read_bytes()

grants=[]
def grant(op,key):
    v=fetch(op,key)
    assert all(x['token']!=v['token'] for x in grants)
    grants.append(v)
    mock.soak.active.update(v)
    return v

def reply(handler):
    q=mock.urllib.parse.parse_qs(mock.urllib.parse.urlsplit(handler.path).query)
    n=int(q.get('partNumber',['0'])[0])
    if n in (3,4) and phase=='start' and (n==4 or len(grants)==1):
        handler.rfile.read(int(handler.headers['Content-Length']))
        if n==4:
            time.sleep(max(0,grants[0]['until']-time.monotonic()+0.2))
            if not grants[0]['until']<time.monotonic()<grants[1]['until']:
                return
            print('REVOKE',flush=True)
        time.sleep(55)
        return
    mock.reply(handler)

mock.cut.set()
mock.soak.Mock.do_PUT=mock.soak.Mock.do_POST=mock.soak.Mock.do_GET=mock.soak.Mock.do_HEAD=reply
with tempfile.TemporaryDirectory() as tmp:
    ca=mock.soak.start(Path(tmp))
    try:
        upload(src,'oss://fixture/iso.bin',binding,root,grant,ca,authorized=check)
    except PermissionError:
        assert phase=='start' and mock.events==['init',1,2,3] and len(grants)==2
        assert not check(binding)
        mock.denied(fetch,'oss:PutObject',binding)
        for n,data in mock.parts.items():
            (root/str(n)).write_bytes(data)

        assert grants[0]['until']<time.monotonic()<grants[1]['until']
        print('EXPIRED ROTATED STOPPED',flush=True)
    else:
        assert phase=='recover' and mock.events==[4,5,6,'complete']
        assert mock.hashlib.sha256(b''.join(mock.parts.values())).hexdigest()==digest(src)
        print('RECOVERED SHA256',flush=True)
