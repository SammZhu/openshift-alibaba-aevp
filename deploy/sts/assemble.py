"""Build offline layers from pinned application files only."""
from pathlib import Path
import hashlib, re, subprocess, sys, tempfile

def cmd(*args):
    return subprocess.check_output(['podman',*args],stdin=subprocess.DEVNULL,timeout=120)

def assemble(pod, version, root, role):
    name=pod+'-'+role
    base=cmd('inspect',name,'--format','{{.Image}}').decode().strip()
    tag='localhost/aevp-'+role+':'+version
    with tempfile.TemporaryDirectory() as tmp:
        d=Path(tmp)
        files=d/'files'
        for line in (root/(role+'.sha')).read_text().splitlines():
            digest, absolute=line.split()
            if not re.fullmatch(r'/opt/(?:aevp/backend|check|aevp/persistence/migrations)/(?:automation/)?[\w.-]+\.(?:py|js|css|sql|yml|json|html|sha256)',absolute):
                raise ValueError('invalid source')
            data=cmd('exec',name,'cat',absolute)
            if hashlib.sha256(data).hexdigest()!=digest:
                raise ValueError('source changed')
            dest=files/absolute[1:]
            dest.parent.mkdir(exist_ok=True,parents=True)
            dest.write_bytes(data)
        target=files/('opt/check' if role=='ee' else 'opt/aevp/backend')
        target.mkdir(parents=True,exist_ok=True)
        for file in ('deploy-local.yml','deploy-stage.yml','ee_entry.py','sts_session.py'):
            (target/file).write_bytes((root/'backend'/file).read_bytes())
        if role=='ee':
            for part,names in {
                    'lease':['credential_cli.py','session.py','soak.py','resume.py'],
                    'tasks':['lease.yml','lease_guard.yml'],
                    'playbooks':['00-preflight.yml','02-import-image.yml']}.items():
                directory=files/'opt'/part
                directory.mkdir(parents=True,exist_ok=True)
                for file in names:
                    source=root/'upstream'/part/file
                    (directory/file).write_bytes(source.read_bytes())
        if role=='portal':
            for file in ('task_lease.py','deployment.py','app.js','console.css','custody_gate.py','server.py','performance.js','disk_api.py'):
                (target/file).write_bytes((root/'backend'/file).read_bytes())
            (target/'lite-linked').touch()
        (d/'Containerfile').write_text('FROM '+base+'\nCOPY files/ /\n')
        for f in files.rglob('*'):
            f.chmod(0o755 if f.is_dir() or f.name=="credential_cli.py" else 0o644)
        cmd('build','--pull=never','--network=none','-t',tag,str(d))
        print(role,'built',flush=True)

if __name__=='__main__':
    assemble(sys.argv[1],sys.argv[2],Path.cwd(),sys.argv[3])
