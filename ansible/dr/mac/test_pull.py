import os,sys,subprocess,tempfile,json,zipfile,hashlib,threading,io,re
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization as s
sha=lambda b:hashlib.sha256(b).hexdigest()
batch='dr-'+'a'*24
key=Ed25519PrivateKey.generate()
pub=key.public_key()
pin=sha(pub.public_bytes(s.Encoding.DER,s.PublicFormat.SubjectPublicKeyInfo))
def fixture(bad=False):
    buf=io.BytesIO()
    files={'README.txt':b'LAB','recover.yml':b'[]','scan.json':json.dumps(dict(batch=batch)).encode(),'payload.gpg':os.urandom(12582912)}
    manifest=''.join(f'{sha(v)}  {k}\n' for k,v in files.items()).encode()
    with zipfile.ZipFile(buf,'w') as z:
        for k,v in files.items():z.writestr(k,v)
        z.writestr('public.pem',pub.public_bytes(s.Encoding.PEM,s.PublicFormat.SubjectPublicKeyInfo))
        z.writestr('manifest.sig',key.sign(manifest+b'x' if bad else manifest))
        z.writestr('SHA256SUMS',manifest)
    return buf.getvalue()
data=fixture()
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_GET(self):
        lo,hi=map(int,re.findall('[0-9]+',self.headers['Range']))
        body=data[lo:hi+1]
        self.send_response(206)
        self.send_header('Content-Range',f'bytes {lo}-{hi}/{len(data)}')
        self.send_header('ETag','"'+sha(data)+'"')
        self.send_header('X-Chunk-SHA256',sha(body))
        self.end_headers()
        self.wfile.write(body)
server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
threading.Thread(target=server.serve_forever,daemon=True).start()
with tempfile.TemporaryDirectory() as d:
    def run(limit=0,expect=''):
        cmd=[str(Path(sys.executable).with_name('ansible-playbook')),'-i','localhost,',str(Path(__file__).with_name('pull.yml')),'-e',json.dumps(dict(repository=d,batch=batch,portal=f'http://127.0.0.1:{server.server_port}',stop_after=limit,trusted_pin=pin))]
        r=subprocess.run(cmd,env=dict(os.environ,PORTAL_TOKEN='test'),stdout=subprocess.PIPE,text=True)
        assert expect in r.stdout and bool(r.returncode)==bool(limit or expect=='InvalidSignature'),r.stdout[-900:]
        print(expect,flush=True)
    run(8388608,'test interruption')
    p=Path(d,batch+'.partial')
    assert p.stat().st_size==8388608
    with p.open('r+b') as f:f.write(bytes([data[0]^1]))
    run(expect=f'transferred {len(data)-4194304} bytes')
    run(expect='transferred 0 bytes')
    final=Path(d,batch+'.zip')
    assert final.read_bytes()==data
    print('size',len(data))
    final.rename(Path(d,'old.zip'))
    data=fixture(True)
    run(expect='InvalidSignature')
    assert not final.exists()
