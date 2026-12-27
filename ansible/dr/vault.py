"""Ansible helper: batch-specific, ciphertext-only, mounted repository operations."""
import os, sys, json, time, hashlib, re, zipfile, tempfile, subprocess, shutil, stat
from pathlib import Path

os.umask(0o077)
root=Path('/state')
exchange=Path('/exchange')
state=root/'vault-state.json'
cfg=json.loads(Path('/input/vault-config.json').read_text())
if not re.fullmatch('[a-f0-9]{64}',cfg['pin']):
    raise ValueError('Configure the independent signer fingerprint first')
data=json.loads(state.read_text()) if state.exists() else {}
rows=json.loads(Path('/input/catalog.json').read_text())['rows']
sha=lambda b:hashlib.sha256(b).hexdigest()
size=4*1024*1024

def save():
    tmp=state.with_suffix('.tmp')
    tmp.write_text(json.dumps(data))
    tmp.replace(state)

def publish():
    save()
    sizes={}
    for row in rows:
        b=row['batch']
        if re.fullmatch('dr-[a-f0-9]{24}',b):
            f=Path('/exports')/b/'portable.zip'
            if f.is_file():sizes[b]=f.stat().st_size
    tmp=exchange/'status.tmp'
    tmp.write_text(json.dumps(dict(protocol=1,at=time.time(),stores=data,sizes=sizes)))
    tmp.replace(exchange/'vault.json')

def readhash(f):
    d=hashlib.sha256()
    for b in iter(lambda:f.read(size),b''):d.update(b)
    return d.hexdigest()

def verify(f,batch):
    with zipfile.ZipFile(f) as z,tempfile.TemporaryDirectory() as tmp:
        names={'public.pem','manifest.sig','SHA256SUMS','payload.gpg','scan.json','recover.yml','README.txt'}
        if len(z.infolist())!=7 or set(z.namelist())!=names:raise ValueError('members')
        for n in ['public.pem','manifest.sig','SHA256SUMS']:
            if z.getinfo(n).file_size>8192:raise ValueError('size')
            (Path(tmp)/n).write_bytes(z.read(n))
        der=subprocess.check_output(['openssl','pkey','-pubin','-in','public.pem','-outform','DER'],cwd=tmp)
        if sha(der)!=cfg['pin']:raise ValueError('pin')
        subprocess.run(['openssl','pkeyutl','-verify','-pubin','-inkey','public.pem','-rawin','-in','SHA256SUMS','-sigfile','manifest.sig'],cwd=tmp,check=True,stdout=subprocess.DEVNULL)
        entries=z.read('SHA256SUMS').decode().splitlines()
        if len(entries)!=4:raise ValueError('count')
        expected={n:h for h,n in (x.split() for x in entries)}
        if set(expected)!=names-{'public.pem','manifest.sig','SHA256SUMS'}:raise ValueError('scope')
        for n,h in expected.items():
            with z.open(n) as stream:
                if readhash(stream)!=h:raise ValueError('digest')
        if json.loads(z.read('scan.json'))['batch']!=batch:raise ValueError('batch')

def mount(key):
    if key not in ('lab','nas','usb','linux'):return None
    path=Path('/targets')/key
    if not any(line.split()[4]==str(path) for line in Path('/proc/self/mountinfo').read_text().splitlines()):return None
    return path

def status(key):
    st=data.setdefault(key,dict(auto=False,keep=2,days=30,items={},paused=False))
    st.update(configured=key=='lab' or bool(cfg['stores'][key].get('identity')),online=False)
    try:
        p=mount(key)
        if p and p.is_dir() and not p.is_symlink() and os.access(p,os.W_OK):
            st.update(online=True,free=round(shutil.disk_usage(p).free/2**30,2))
            return p
    except (OSError,ValueError,subprocess.SubprocessError):pass

def command():
    active=exchange/'active'
    pending=exchange/'vault-request'
    if not active.exists():
        if not pending.exists():return
        pending.rename(active)
    q=json.loads(active.read_text())
    if q.get('protocol')!=1:raise ValueError('protocol')
    k=q['store']
    if k not in cfg['stores']:return
    st=data[k]
    op=q['op']
    if op=='policy':
        if 1<=q['keep']<=99 and 1<=q['days']<=3650 and type(q['auto'])==bool:
            st.update(keep=q['keep'],days=q['days'],auto=q['auto'])
    elif op in ('copy','verify','repair','pause','cancel'):
        b=q['batch']
        if b not in [x['batch'] for x in rows]:return
        job=st['items'].setdefault(b,{})
        job.update(op=op,state={'pause':'已暂停','cancel':'已取消'}.get(op,'排队中'))
    st['request']=q['id']
    publish()
    active.unlink()

def process(k):
    dest=status(k)
    st=data[k]
    if not dest:
        publish()
        return
    os.chdir(dest)
    for row in rows:
        b=row['batch']
        if not re.fullmatch('dr-[a-f0-9]{24}',b):continue
        f=Path('/exports')/b/'portable.zip'
        if not f.is_file():continue
        j=st['items'].setdefault(b,{})
        if j.get('op')=='cancel' and not Path(b+'.partial').is_symlink():
            Path(b+'.partial').unlink(missing_ok=True)
            j.update(op='',done=0)
        if not j and st['auto']:j.update(op='copy',state='排队中')
        op=j.get('op')
        if op not in ('copy','verify','repair'):continue
        final=Path(b+'.zip')
        part=Path(b+'.partial')
        if final.is_symlink() or part.is_symlink():raise ValueError('link')
        try:
            j.update(state='检查源包',done=0,written=0,total=f.stat().st_size,bad=[])
            publish()
            verify(f,b)
            with f.open('rb') as src:expected=readhash(src)
            if final.exists() and op!='verify' and j.get('digest')!=expected:raise ValueError('unmanaged destination')
            if op=='verify' and not final.exists():raise ValueError('missing')
            if not final.exists() and shutil.disk_usage('.').free<j['total']+2**28:raise ValueError('capacity')
            target=final if final.exists() else part
            if target.exists() and (not stat.S_ISREG(target.stat().st_mode) or target.stat().st_nlink!=1):raise ValueError('unsafe')
            j['state']='回读校验' if op=='verify' else '比对分块'
            publish()
            with f.open('rb') as src,target.open('rb' if op=='verify' else 'r+b' if target.exists() else 'x+b') as dst:
                for i,block in enumerate(iter(lambda:src.read(size),b'')):
                    if i%32==0:
                        command()
                        if j.get('op')!=op:break
                        publish()
                    dst.seek(i*size)
                    if dst.read(size)!=block:
                        if op=='verify':j['bad'].append(i+1)
                        else:
                            dst.seek(i*size)
                            dst.write(block)
                            j['written']+=len(block)
                    j['done']+=len(block)
                if j.get('op')!=op:continue
                if op!='verify':
                    dst.truncate(j['total'])
                    dst.flush()
                    os.fsync(dst.fileno())
            if j['bad']:raise ValueError('blocks')
            with target.open('rb') as fh:
                if readhash(fh)!=expected:raise ValueError('readback')
            verify(target,b)
            if target==part:
                if final.exists():raise ValueError('collision')
                part.rename(final)
            j.update(state='校验通过',digest=expected,at=time.time(),op='')
        except Exception as exc:
            j.update(state='核验失败',error=type(exc).__name__,op='')
        publish()

if __name__=='__main__':
    if sys.argv[1]=='scan':
        for k in cfg['stores']:status(k)
        command()
        publish()
    elif sys.argv[1] in cfg['stores']:process(sys.argv[1])
