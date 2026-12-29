import io, os, tarfile, zipfile, hashlib, runpy, sys
from pathlib import Path
root=Path('/pool')
for name in ('cache','backups','replicas'):
    (root/name).mkdir()
for name,count in [('backups',2),('replicas',3)]:
    for i in range(count):
        (root/name/str(i)).write_bytes(os.urandom(2**20))
buf=io.BytesIO()
with zipfile.ZipFile(buf,'w') as z:
    z.writestr('sample',os.urandom(32*2**20))
for i in range(3):
    with tarfile.open(root/'cache'/f'{i}.tar','x') as t:
        info=tarfile.TarInfo('sample.zip')
        info.size=len(buf.getvalue())
        info.mtime=i
        buf.seek(0)
        t.addfile(info,buf)
Path('/state/check').write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.glob('*/*'))))
runpy.run_path('/guard.py',run_name='__main__')
