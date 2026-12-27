"""RHEL rootless Podman boundary. Never forward a container socket to the EE."""
import fcntl
import json
import os
import re
from pathlib import Path
import subprocess

base = Path(__file__).resolve().parent
os.chdir(base)
lock = open('.vault.lock', 'a')
fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
source=Path(os.getenv('AEVP_ARCHIVE_SOURCE',str(base)))
image = os.environ['AEVP_VAULT_IMAGE']
def permit_read(path):
    if source==base:return
    if not path.is_file() or path.is_symlink() or path.stat().st_uid!=os.getuid():
        raise ValueError('unsafe archive input')
    uid=subprocess.check_output(['podman','unshare','cat','/proc/self/uid_map'],text=True)
    for line in uid.splitlines():
        start,host,count=map(int,line.split())
        if start<=1001<start+count:
            acl=f'user:{host+1001-start}:r--'
            if acl not in subprocess.check_output(['getfacl','-cnp',str(path)],text=True).splitlines():
                subprocess.run(['setfacl','-m',acl,str(path)],check=True)
            return
    raise ValueError('unmapped container user')

args = ['podman', 'run', '--rm', '--pull=never', '--network=none', '--user=1001:1001',
        '--cap-drop=ALL', '--security-opt=no-new-privileges']
for src, dst in [('vault.py','job/vault.py'), ('vault.yml','job/vault.yml'),
                 ('vault-config.json','input/vault-config.json'), ('catalog.json','input/catalog.json'),
                 ('spool','exchange'), ('state','state'), ('lab','targets/lab')]:
    if src=='catalog.json':src=source/src
    if src=='spool' and os.environ.get('AEVP_PORTAL_VOLUME'):
        volume=os.environ['AEVP_PORTAL_VOLUME']
        if not re.fullmatch(r'[a-z0-9-]+-portal-data', volume):raise ValueError('volume')
        point=subprocess.check_output(['podman','volume','inspect','--format','{{.Mountpoint}}',volume],text=True).strip()
        src=Path(point)/'web'/'vault-exchange'
        resolved=subprocess.check_output(['podman','unshare','realpath','-e',str(src)],text=True).strip()
        if resolved!=str(src):raise ValueError('unsafe exchange')
        args.extend(['-v',f'{src}:/{dst}:rw'])
        continue
    if Path(src).is_symlink():raise ValueError(src)
    if src==source/'catalog.json' and source!=base:
        permit_read(src)
        args.extend(['-v',f'{src}:/{dst}:ro,z'])
        continue
    args.extend(['-v',f'{base/src}:/{dst}:'+('rw' if src in ('spool','state','lab') else 'ro')])
# Never expose adjacent passphrases, keys or unpacked recovery material.
for row in json.loads((source/'catalog.json').read_text())['rows']:
    batch=row['batch']
    if not re.fullmatch('dr-[0-9a-f]{24}',batch):raise ValueError('batch')
    archive=source/'exports'/batch/'portable.zip'
    if archive.resolve()!=archive:raise ValueError('source link')
    if archive.is_file():
        permit_read(archive)
        args.extend(['-v',f'{archive}:/exports/{batch}/portable.zip:ro,z'])
config = json.loads(Path('vault-config.json').read_text())
for key, types in {'nas':['nfs','nfs4','cifs'], 'usb':['ext4','xfs','exfat'], 'linux':['fuse.sshfs']}.items():
    identity = config['stores'].get(key,{}).get('identity')
    path = base/'mounts'/key
    if not identity or path.resolve()!=path:continue
    info = subprocess.run(['findmnt','-J','-M',str(path),'-o','SOURCE,FSTYPE,UUID'],capture_output=True)
    if info.returncode:continue
    got = json.loads(info.stdout)['filesystems'][0]
    if got['fstype'] in types and got['uuid' if key=='usb' else 'source']==identity:
        args.extend(['-v',f'{path}:/targets/{key}:rw'])
args.extend(['--entrypoint','/opt/venv/bin/ansible-playbook',image,'-i','localhost,','/job/vault.yml'])
raise SystemExit(subprocess.call(args))
