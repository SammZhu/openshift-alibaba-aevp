"""Single host primitives for the offline portable play."""
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys

ROLES = ('portal', 'engine', 'ee', 'pg16')
SIGNED = ('payload.gpg', 'scan.json', 'recover.yml', 'README.txt')


def run(*args, **kwargs):
    sp.run(args, check=True, timeout=800, **kwargs)


def handle(key, tmp, store, pod):
    kit = Path('exports') / store.parent.name
    if kit.resolve() != kit.absolute():
        raise ValueError('export path')
    secret = kit/'passphrase'
    if key == 'inspect':
        run(sys.executable, '-I', 'portable.py', 'inspect', store, 'scan.json')
    elif key == 'verify':
        for name in ['verified', 'SHA256SUMS']:
            run('sha256sum', '-c', name, cwd=store)
    elif key == 'validate':
        run(sys.executable, '-I', 'portable.py', 'validate', 'scan.json')
    elif key == 'keys':
        kit.mkdir(parents=True, exist_ok=True)
        if not Path('portable.key').exists():
            run('openssl', 'genpkey', '-algorithm', 'ED25519', '-out', 'portable.key')
        run('openssl', 'pkey', '-in', 'portable.key', '-pubout', '-out', kit/'public.pem')
        if not secret.exists():
            run('openssl', 'rand', '-out', secret, '-hex', '32')
    elif key in ROLES:
        image = (store/'images').read_text().splitlines()[ROLES.index(key)]
        if not re.fullmatch('[a-f0-9]{64}', image):
            raise ValueError('image')
        run('podman','save','-q','--format','oci-archive','-o',tmp/(key+'.tar'),image)
    elif key == 'images':
        run(sys.executable,'-I','portable.py','images',tmp,'scan.json')
    elif key == 'encrypt':
        files = [line[66:] for line in (store/'SHA256SUMS').read_text().splitlines()]
        if any(not re.fullmatch('[a-z][a-zA-Z0-9.-]*', n) or not (store/n).is_file()
               or (store/n).is_symlink() for n in files):
            raise ValueError('archive member')
        with sp.Popen(['tar','-C',store,'-cf','-',*files,'SHA256SUMS','verified',
                       '-C',tmp,*[r+'.tar' for r in ROLES]], stdout=sp.PIPE) as tar:
            try:
                run('gpg','--batch','--pinentry-mode','loopback','--passphrase-file',secret,
                    '--symmetric','--cipher-algo','AES256','--compress-algo','none',
                    '--output',tmp/'payload.gpg',stdin=tar.stdout)
            finally:
                tar.stdout.close()
            if tar.wait():
                raise RuntimeError('tar')
    elif key == 'sign':
        for name in ['scan.json','recover.yml','README.txt',kit/'public.pem']:
            shutil.copyfile(name, tmp/Path(name).name)
        with (tmp/'SHA256SUMS').open('xb') as output:
            run('sha256sum', *SIGNED, cwd=tmp, stdout=output)
        run('openssl','pkeyutl','-sign','-inkey','portable.key','-rawin','-in',
            tmp/'SHA256SUMS','-out',tmp/'manifest.sig')
    elif key == 'publish':
        run(sys.executable,'-I','portable.py','publish',tmp,pod+'-portal')
    else:
        raise ValueError('unknown export operation')
