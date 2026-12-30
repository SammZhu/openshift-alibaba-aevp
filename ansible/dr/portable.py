import json,sys,subprocess as sp,shutil,tarfile,zipfile,hashlib,time
from pathlib import Path
op=sys.argv[1]
root=Path(sys.argv[2])
roles=['portal','engine','ee','pg16']
if op=='inspect':
    ids=(root/'images').read_text().splitlines()
    assert len(ids)==4
    rows=[]
    for role,i in zip(roles,ids):
        assert len(i)==64 and all(x in '0123456789abcdef' for x in i)
        r=sp.run(['podman','image','inspect',i],stdout=sp.PIPE)
        m=json.loads(r.stdout)[0] if not r.returncode else {}
        rows.append(dict(role=role,id=i,arch=m.get('Architecture'),size=m.get('Size',0),available=m.get('Id','').removeprefix('sha256:')==i))
    Path(sys.argv[3]).write_text(json.dumps(dict(batch=root.parent.name,at=int(time.time()),images=rows,free=shutil.disk_usage('.').free,digest=(root/'verified').read_text().split()[0])))
elif op=='validate':
    s=json.loads(root.read_text())
    assert s['free']>8*1024**3 and all(x['available'] and x['arch']=='amd64' for x in s['images'])
elif op=='images':
    data=json.loads(Path(sys.argv[3]).read_text())
    for row in data['images']:
        p=root/(row['role']+'.tar')
        with tarfile.open(p) as t:
            def get(n): return json.load(t.extractfile(n))
            digest=get('index.json')['manifests'][0]['digest']
            assert get('blobs/'+digest.replace(':','/'))['config']['digest']=='sha256:'+row['id']
        row['archived']=p.stat().st_size
    Path(sys.argv[3]).write_text(json.dumps(data))
elif op=='publish':
    dest=Path('exports')/json.loads((root/'scan.json').read_text())['batch']/'portable.zip'
    with zipfile.ZipFile(root/'bundle','w') as z:
        for name in ['payload.gpg','scan.json','recover.yml','README.txt','public.pem','SHA256SUMS','manifest.sig']:
            z.write(root/name,name)
    if dest.exists(): raise FileExistsError(dest)
    (root/'bundle').replace(dest)
    import archive_pool
    if not archive_pool.mounted(sys.argv[3]):
      with dest.open('rb') as f:
        sp.run(['podman','exec','-i',sys.argv[3],'sh','-ec','umask 077; cat >/tmp/portable.next; mv /tmp/portable.next /tmp/portable.zip'],stdin=f,check=True)
    fp=hashlib.sha256(sp.check_output(['openssl','pkey','-pubin','-in',str(root/'public.pem'),'-outform','DER'])).hexdigest()
    Path('published.json').write_text(json.dumps(dict(size=dest.stat().st_size,fp=fp)))
