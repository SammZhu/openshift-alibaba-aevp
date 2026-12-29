"""Mac-only operator. No passphrase output or terminal input."""
import os
import subprocess
import sys
import urllib.parse
from pathlib import Path

os.umask(0o077)
base=Path.home()/'AEVP-Local-Vault'
pin='/usr/local/MacGPG2/libexec/pinentry-mac.app/Contents/MacOS/pinentry-mac'


def prompt(seat,new):
    label=('Create a NEW unique image passphrase' if new else 'Unlock encrypted backup image')
    req=('SETTITLE AEVP - '+seat+'\nSETDESC '+label+' for '+seat+' (not GPG). Do not save in Keychain.\n'
         'SETPROMPT Image passphrase:\n'+('SETREPEAT Repeat passphrase:\n' if new else '')+'GETPIN\nBYE\n')
    p=subprocess.run([pin],input=req.encode(),capture_output=True,timeout=600)
    data=[line[2:] for line in p.stdout.splitlines() if line.startswith(b'D ')]
    if len(data)!=1 or b'ERR ' in p.stdout:
        raise RuntimeError('cancelled or unsupported prompt')
    value=urllib.parse.unquote_to_bytes(data[0])
    if not value or b'\n' in value or b'\0' in value:
        raise ValueError('invalid passphrase')
    return value


if __name__=='__main__':
    seat=sys.argv[1]
    if seat not in ('A','B','C','Root-Recovery'):
        sys.exit(1)
    image=base/(seat+'.dmg')
    if image.exists() or image.is_symlink():
        sys.exit('existing image')
    result=subprocess.run(['/usr/sbin/diskutil','image','create','blank','--encrypt','--stdinpassphrase',
        '--size','32MiB','--volumeName','AEVP-'+seat,str(image)],input=prompt(seat,True)+b'\n',capture_output=True)
    if result.returncode:
        sys.exit('diskutil failed '+str(result.returncode))
    image.chmod(0o600)
