"""One seat per mounted image. Plain private material never leaves GnuPG."""
import os
import secrets
import subprocess
import sys
import tempfile
import shutil
from pathlib import Path
from mac_image import base, prompt

os.umask(0o077)
seat,fp=sys.argv[1:]
if seat not in ('A','B','C','Root-Recovery') or len(fp)!=40 or not all(c in '0123456789ABCDEF' for c in fp):
    sys.exit(1)
image=base/(seat+'.dmg')
if base.is_symlink() or image.is_symlink() or image.stat().st_uid!=os.getuid() or image.stat().st_mode&0o077:
    sys.exit('insecure image')
if b'encrypted: YES' not in subprocess.check_output(['hdiutil','isencrypted',str(image)]):
    sys.exit('encryption required')
parent=Path(tempfile.mkdtemp(dir='/private/tmp',prefix='av-'))
mount=parent/'disk'
mount.mkdir(mode=0o700)
def gpg(*args,home=None,data=None):
    cmd=['/usr/local/bin/gpg','--no-options','--batch','--no-auto-key-retrieve']
    if home:
        cmd+=['--homedir',str(home)]
    p=subprocess.run(cmd+list(args),input=data,capture_output=True,timeout=360)
    if p.returncode:
        raise RuntimeError('GPG operation failed: '+args[0]+str([w for w in ('permission','cancel','failed','secret key','agent','密码','口令','权限','拒绝','not found','No such') if w in p.stderr.decode(errors='ignore').lower()]))
    return p.stdout

def attach():
    r=subprocess.run(['hdiutil','attach','-nobrowse','-owners','off','-mountpoint',str(mount),
                    '-stdinpass',str(image)],input=prompt(seat,False)+b'\0',capture_output=True)
    if r.returncode:
        err=r.stderr.decode(errors='ignore')
        raise RuntimeError('attach '+str(r.returncode)+' '+str([word for word in ('认证','密码','无效','失败','没有','authentication','permission','验证','文件','busy','挂载','口令','资源','鉴定','不允许') if word in err]))
    if not os.path.ismount(mount):
        raise RuntimeError('not mounted')

def detach():
    subprocess.run(['hdiutil','detach',str(mount)],capture_output=True,check=True)

backup=mount/'private-backup.gpg'
attach()
try:
    if backup.is_symlink():
        raise ValueError
    if not backup.exists():
        temp=mount/('pending-'+secrets.token_hex(8))
        gpg('--output',str(temp),'--export-secret-keys',fp)
        if not temp.stat().st_size:
            raise ValueError
        temp.rename(backup)
finally:
    detach()
mount.mkdir(mode=0o700,exist_ok=True)
attach()
try:
    if backup.is_symlink() or not backup.is_file():
        raise ValueError
    home=Path(tempfile.mkdtemp(dir=mount,prefix='check-'))
    try:
        gpg('--import',str(backup),home=home)
        original=gpg('--export',fp)
        if not original or original!=gpg('--export',fp,home=home):
            raise ValueError('key mismatch')
        challenge=secrets.token_bytes(64)
        packet=gpg('--trust-model','always','--recipient',fp,'--encrypt',data=challenge,home=home)
        if gpg('--decrypt',data=packet,home=home)!=challenge:
            raise ValueError('challenge failed')
    finally:
        subprocess.run(['/usr/local/MacGPG2/bin/gpgconf','--homedir',str(home),'--kill','gpg-agent'],check=True)
        shutil.rmtree(home)
finally:
    detach()
    if mount.exists():
        mount.rmdir()
print('PASS',seat)
parent.rmdir()
