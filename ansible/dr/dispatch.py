"""User service transport. Only the Ansible play runs host operations."""
import batches
import datetime, json, os, pathlib, re, subprocess, sys, time
root=pathlib.Path(__file__).resolve().parent
os.chdir(root)
os.umask(0o077)
pod=(root/'source').read_text().strip()
portal=pod+'-portal'
state=root/'state.json'
def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')
def save(s):
    tmp=root/'state.tmp'
    tmp.write_text(json.dumps(s))
    tmp.replace(state)
    (root/(s['batch']+'.json')).write_text(json.dumps(s))
def mirror(s,claim=False):
    program="""import os,sys,pathlib
p=pathlib.Path('/tmp/dr-status')
t=p.with_suffix('.next')
t.write_bytes(sys.stdin.buffer.read())
t.replace(p)
q=p.with_name('dr-request')
if sys.argv[1]=='yes' and q.exists():
 print(q.read_text()[:300])
 q.unlink()
"""
    return subprocess.run(['podman','exec','-i',portal,'python','-c',program,'yes' if claim else 'no'],
        input=json.dumps(dict(s,heartbeat=time.time(),catalog=batches.publish() if claim else {})),text=True,stdout=subprocess.PIPE,timeout=15).stdout
def existing_package(batch, result):
    """Retain the signed export only when the served copy matches this batch."""
    import zipfile, hashlib
    path=root/'exports'/batch/'portable.zip'
    if not path.is_file():
        return
    try:
        with zipfile.ZipFile(path) as z:
            saved=json.loads(z.read('scan.json'))
            if saved['batch']!=batch or saved['digest']!=result['digest']:
                return
            pem=z.read('public.pem')
        der=subprocess.check_output(['openssl','pkey','-pubin','-outform','DER'],input=pem)
        with path.open('rb') as stream:
            digest=subprocess.check_output(['sha256sum'],stdin=stream).split()[0]
        import archive_pool
        prefix=archive_pool.MOUNT if archive_pool.mounted(portal) else '/tmp'
        served=subprocess.check_output(['podman','exec',portal,'sha256sum',prefix+'/'+batch+'.zip']).split()[0]
        if digest==served:
            result.update(phase='已签名',size=path.stat().st_size,fp=hashlib.sha256(der).hexdigest())
            sizes={x['id']:x['archived'] for x in saved['images']}
            for row in result['images']:
                if row['id'] in sizes:
                    row['archived']=sizes[row['id']]
    except (OSError,ValueError,KeyError,zipfile.BadZipFile,subprocess.CalledProcessError):
        return

def read():
    return json.loads(state.read_text()) if state.exists() else dict(batch='',status='就绪',events=[],copy=False)
def post_verify():
    if read()['status'] != '已验证':
        raise ValueError('unverified batch')
    result = subprocess.run(['systemctl','--user','start','aevp-observe.service'])
    batches.cache()
    return result.returncode


if sys.argv[1:] == ['post-verify']:
    sys.exit(post_verify())
if len(sys.argv)>1:
    s=read()
    phase=sys.argv[1]
    if phase=='done':
        s['events'][-1]['end']=now()
    else:
        s['events'].append(dict(step=phase,start=now()))
    save(s)
    try: mirror(s)
    except subprocess.TimeoutExpired: pass
    sys.exit()
if read()['status']=='运行中':
    save(dict(read(),status='中断待检查'))
last_cache=0
while True:
    time.sleep(4)
    s=read()
    try:
        if time.time()-last_cache>60:
            last_cache=time.time()
            batches.cache()
        raw=mirror(s,True)
        if not raw: continue
        req=json.loads(raw)
        op,b=req['op'],req['batch']
        if not re.fullmatch('dr-[a-f0-9]{24}',b) or abs(time.time()-req['at'])>60: continue
        c=batches.read()
        if req.get('parent')!=s['batch']:continue
        if op=='policy':
            if all(type(req.get(k)) is int and 1<=req[k]<=maxval for k,maxval in [('keep',99),('days',3650)]):
                c.update(keep=req['keep'],days=req['days'])
                batches.write(c)
            continue
        if op in ('lock','unlock','stop','start'):
            r=next((x for x in c['rows'] if x['batch']==b),None)
            if not r or r['pinned']:continue
            if op in ('lock','unlock'):
                r['locked']=op=='lock'
                batches.write(c)
            elif not r['locked']:
                batches.verify(r)
                subprocess.run([sys.executable,str(root/'ee.py'),op,b],check=True)
            continue
        if op=='pack' and ((root/'exports'/b/'portable.zip').exists() or any(x['locked'] for x in c['rows'] if x['batch']==b)):continue
        if op in ('scan','pack') and s['status']=='已验证' and b==s['batch']:
            s['portable']={'phase':'检查中' if op=='scan' else '镜像归档与加密中'}
            save(s)
            mirror(s)
            with open('portable.log','a') as log:
                rc=subprocess.call([sys.executable,str(root/'ee.py'),op,b],stdout=log,stderr=subprocess.STDOUT)
            result={'phase':'检查或归档失败' if rc else '已检查' if op=='scan' else '已签名'}
            if pathlib.Path('scan.json').exists():
                meta=json.loads(pathlib.Path('scan.json').read_text())
                if meta['batch']==b: result.update(meta)
            if op=='pack' and not rc:
                result.update(json.loads(pathlib.Path('published.json').read_text()))
            if op=='scan' and not rc:
                existing_package(b,result)
            if op=='pack' and not rc:
                batches.cache()
            save(dict(s,portable=result))
            continue
        if op=='backup':
            if s['status']!='已验证' or not s.get('portable',{}).get('fp'):continue
            batches.reserve(b)
            s=dict(batch=b,events=[],copy=False)
        else: continue
    except (ValueError,KeyError,TypeError,OSError,subprocess.SubprocessError): continue
    save(dict(s,status='运行中',op=op))
    with open(b+'.log','a') as log:
        result=subprocess.run([sys.executable,str(root/'ee.py'),op,b],stdout=log,stderr=subprocess.STDOUT)
    s=read()
    if result.returncode:
        save(dict(s,status='失败待检查'))
    else:
        folder=root.parent/b/pod
        save(dict(s,status='已验证',copy=op!='recycle',digest=(folder/'verified').read_text().split()[0],
                  size=sum(p.stat().st_size for p in folder.glob('*.gz')))
)

        if post_verify():
            print('Observation callback failed', file=sys.stderr, flush=True)
