"""Local Ansible operations. No archive extraction, secrets or cloud access."""
import shutil,tempfile,concurrent.futures,time
import hashlib, json, os, re, sys, urllib.request, zipfile, fcntl
from pathlib import Path
from cryptography.hazmat.primitives import serialization as ser
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

os.umask(0o077)
batch, origin, pin = (os.environ[k] for k in ('ARCHIVE','ORIGIN','PIN'))
def check(ok):
    if not ok:
        raise ValueError('archive or transfer validation failed')
check(re.fullmatch('dr-[0-9a-f]{24}',batch) and re.fullmatch('http://127[.]0[.]0[.]1:[0-9]{1,5}',origin))
check(re.fullmatch('[a-f0-9]{64}',pin))
root = Path(os.environ['DEST'])
check(root.is_absolute() and not root.is_symlink() and root.stat().st_uid==os.getuid())
token=os.environ.get('PORTAL_TOKEN') or (root.parent/'reader').read_text().strip()
os.chdir(root)
lock = os.open('.',os.O_RDONLY)
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
final,part,meta = [Path(batch+s) for s in ('.zip','.partial','.checkpoint')]
for p in (final,part,meta):
    check(not p.is_symlink() and (not p.exists() or (p.is_file() and p.stat().st_nlink==1)))
step = 4194304
sha = lambda b: hashlib.sha256(b).hexdigest()
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None
client=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
def read(lo,hi,tag=None):
    headers={'Authorization':'Bearer '+token,'Range':f'bytes={lo}-{hi}'}
    if tag:
        headers['If-Range']='"'+tag+'"'
    req=urllib.request.Request(origin+'/api/v1/platform-dr/portable/'+batch,headers=headers)
    with client.open(req,timeout=900) as r:
        h=r.headers
        n=int(h['Content-Range'].split('/')[-1])
        t=h['ETag'].strip('"')
        check(r.status==206 and h['Content-Range']==f'bytes {lo}-{hi}/{n}' and hi<n and re.fullmatch('[a-f0-9]{64}',t))
        data=r.read(hi-lo+2)
        check(len(data)==hi-lo+1 and h['X-Chunk-SHA256']==sha(data) and (not tag or (tag==t and n==size)))
        return data,t,n
def digest(stream):
    h=hashlib.sha256()
    for block in iter(lambda:stream.read(step),b''):
        h.update(block)
    return h.hexdigest()
def verify(path):
    check(path.stat().st_size==size)
    with path.open('rb') as f:
        check(digest(f)==tag)
    files={'scan.json','README.txt','recover.yml','payload.gpg'}
    with zipfile.ZipFile(path) as z:
        check(len(z.infolist())==7 and set(z.namelist())==files|{'public.pem','SHA256SUMS','manifest.sig'})
        for i in z.infolist():
            check(i.file_size <= (size if i.filename=='payload.gpg' else 4194304))
        key=ser.load_pem_public_key(z.read('public.pem'))
        check(isinstance(key,Ed25519PublicKey) and sha(key.public_bytes(ser.Encoding.DER,ser.PublicFormat.SubjectPublicKeyInfo))==pin)
        manifest=z.read('SHA256SUMS')
        key.verify(z.read('manifest.sig'),manifest)
        for line in manifest.decode().splitlines():
            h,name=line.split()
            files.remove(name)
            with z.open(name) as f:
                check(digest(f)==h)
        check(not files and json.loads(z.read('scan.json'))['batch']==batch)
if sys.argv[1]=='probe':
    _,tag,size=read(0,0)
    print(tag,size)
    sys.exit()
tag,size=sys.argv[2],int(sys.argv[3])
if sys.argv[1]=='fetch':
    count=0
    if not final.exists():
        record=json.loads(meta.read_text()) if meta.exists() else {'etag':tag,'blocks':{}}
        check(record['etag']==tag)
        check(shutil.disk_usage('.').free > max(0,size-(part.stat().st_size if part.exists() else 0))+1024**3)
        last=None
        def control():
            global last
            from status import api
            while True:
                rule=api()['rules'].get(batch,{})
                mode=rule.get('mode','run')
                rev=rule.get('rev','')
                done=sum(min(step,size-int(k)) for k in record['blocks'])
                phase={'run':'pull','pause':'paused','cancel':'cancelled'}[mode]
                stamp=rev,done,phase
                if stamp!=last:
                    api(dict(batch=batch,phase=phase,done=done,rev=rev))
                    last=stamp
                if mode=='run':return rule.get('rate',512)
                if mode=='cancel':sys.exit(3)
                time.sleep(3)
        def request(i):
            for retry in range(4):
                try:
                    end=min(i+step,size)
                    if os.environ.get('PORTAL_TOKEN'):
                        return read(i,end-1,tag)[0]
                    pieces=[]
                    for start in range(i,end,131072):
                        rate=control()
                        tick=time.monotonic()
                        pieces.append(read(start,min(start+131072,end)-1,tag)[0])
                        time.sleep(max(0.12,len(pieces[-1])/(1024*rate)-(time.monotonic()-tick)))
                    return b''.join(pieces)
                except (TimeoutError,OSError):
                    if retry==3:raise
                    time.sleep(2**retry)
        with part.open('r+b' if part.exists() else 'x+b') as f:
            missing=[]
            for i in range(0,size,step):
                length=min(step,size-i)
                f.seek(i)
                old=f.read(length)
                if len(old)!=length or sha(old)!=record['blocks'].get(str(i)):
                    missing.append(i)
            for i in missing:record['blocks'].pop(str(i),None)
            if not os.environ.get("PORTAL_TOKEN"):control()
            limit=int(os.environ['LIMIT'])
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                for offset in range(0,len(missing),1):
                    group=missing[offset:offset+1]
                    if limit:group=group[:max(1,(limit-count+step-1)//step)]
                    jobs={pool.submit(request,i):i for i in group}
                    for job in concurrent.futures.as_completed(jobs):
                        i=jobs[job]
                        data=job.result()
                        f.seek(i)
                        f.write(data)
                        f.flush()
                        os.fsync(f.fileno())
                        record['blocks'][str(i)]=sha(data)
                        with tempfile.NamedTemporaryFile('w',dir='.',delete=False) as out:
                            json.dump(record,out)
                        Path(out.name).replace(meta)
                        count+=len(data)
                        if not os.environ.get("PORTAL_TOKEN"):control()
                        if count>=limit>0:sys.exit('test interruption')
    print(count)
elif sys.argv[1] in ('verify','publish'):
    verify(final if final.exists() else part)
    if sys.argv[1]=='publish' and not final.exists():
        os.link(part,final)
        part.unlink()
        meta.unlink()
        print('published')
    else:
        print('verified')
