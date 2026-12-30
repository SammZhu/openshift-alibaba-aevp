"""Local catalog. Existing batch is pinned; published kits are immutable."""
import hashlib,json,os,re,shutil,socket,subprocess,time
from pathlib import Path
root=Path(__file__).resolve().parent
catalog=root/'catalog.json'
pod=(root/'source').read_text().strip()
legacy='verify-'+pod[5:]

def call(*argv):
    return subprocess.check_output(argv,timeout=20,stderr=subprocess.DEVNULL).decode().strip()

def read():
    return json.loads(catalog.read_text())

def write(data):
    tmp=catalog.with_suffix('.new')
    tmp.write_text(json.dumps(data))
    tmp.replace(catalog)

def digest(f):
    return call('sha256sum',str(f)).split()[0]

def identity(r):
    d=root.parent/r['batch']/pod
    return call('podman','pod','inspect',r['clone'],'--format','{{.Id}}')==(d/'test-id').read_text().strip()

def verify(r):
    if not identity(r):
        raise ValueError('clone identity')
    if call('podman','pod','inspect',pod,'--format','{{.Id}}')!=(root.parent/r['batch']/pod/'id').read_text().strip():
        raise ValueError('source identity')

def init():
    s=json.loads((root/'state.json').read_text())
    b=s['batch']
    if catalog.exists() or s['status']!='已验证' or not s['copy']:
        raise ValueError('expected retained first batch')
    r=dict(batch=b,clone=legacy,port=61269,locked=True,pinned=True)
    verify(r)
    if digest(root/'exports'/b/'portable.zip')!=(root/'initial.sha256').read_text().strip():
        raise ValueError('archive changed')
    write(dict(rows=[r],keep=2,days=30))

def reserve(b):
    data=read()
    if not re.fullmatch('dr-[0-9a-f]{24}',b) or (root.parent/b).exists() or any(r['batch']==b for r in data['rows']):
        raise ValueError()
    if shutil.disk_usage(root).free<15*1024**3:
        raise ValueError('capacity')
    for row in data['rows']:
        verify(row)
    clone='verify-'+b
    if clone in call('podman','pod','ps','--format','{{.Name}}').splitlines() or clone+'-' in call('podman','volume','ls','-q'):
        raise ValueError('identity collision')
    for port in range(61270,61470):
        if any(r['port']==port for r in data['rows']):continue
        try:
            with socket.socket() as sock:sock.bind(('127.0.0.1',port))
        except OSError:continue
        data['rows'].append(dict(batch=b,clone=clone,port=port,pinned=False,locked=False))
        write(data)
        return
    raise ValueError('no free port')

def publish():
    data=read()
    data['free']=round(shutil.disk_usage(root).free/2**30,2)
    for r in data['rows']:
        b=r['batch']
        try:
            s=json.loads((root/(b+'.json')).read_text())
            r.update(status=s['status'],size=s.get('size'),portable=s.get('portable',{}),
                     at=next((e['start'] for e in s['events'] if e['step']=='save'),None))
            ref=root/(b+'.baseline')
            if ref.exists():r['baseline']=json.loads(ref.read_text())
            r['power']=call('podman','pod','inspect',r['clone'],'--format','{{.State}}') if identity(r) else '未知'
        except (OSError,ValueError,subprocess.SubprocessError):r['power']='待核验'
    return data

def cache():
    import archive_pool
    pool=archive_pool.mounted(pod+"-portal")
    for r in read()['rows']:
        b=r['batch']
        f=root/'exports'/b/'portable.zip'
        if not f.is_file():continue
        if pool:
            archive_pool.publish(pool,f,b,reserve=json.loads((pool/'policy.json').read_text())['reserve'])
            continue
        target='/tmp/'+b+'.zip'
        if subprocess.run(['podman','exec',pod+'-portal','test','-s',target],stderr=subprocess.DEVNULL).returncode==0:continue
        if int(call('podman','exec',pod+'-portal','python','-c','import shutil;print(shutil.disk_usage("/tmp").free)'))<f.stat().st_size+268435456:continue
        with f.open('rb') as stream:
            subprocess.run(['podman','exec','-i',pod+'-portal','sh','-ec','umask 077;cat >"$1.tmp";mv "$1.tmp" "$1"','sh',target],stdin=stream,check=True,timeout=90)

if __name__=='__main__':
    os.umask(0o077)
    init()
