"""No package-supplied code is run, including for legacy archives."""
import hashlib
import json
from pathlib import Path
import platform
import re
import subprocess as sp

from export_steps import SIGNED, ROLES, run


def inspect_package(key, directory, fingerprint, secret):
    folder = Path(directory)
    if not folder.is_absolute() or not Path(secret).is_absolute():
        raise ValueError('absolute paths required')
    for name in (*SIGNED, 'public.pem', 'SHA256SUMS', 'manifest.sig'):
        if (folder/name).resolve() != folder/name or not (folder/name).is_file():
            raise ValueError('invalid file')
    if key == 'pin':
        der = sp.check_output(['openssl','pkey','-pubin','-in','public.pem','-outform','DER'], cwd=folder)
        if hashlib.sha256(der).hexdigest() != fingerprint:
            raise ValueError('untrusted signer')
    elif key == 'signature':
        run('openssl','pkeyutl','-verify','-pubin','-inkey','public.pem','-rawin',
            '-in','SHA256SUMS','-sigfile','manifest.sig', cwd=folder)
    elif key == 'checksums':
        lines = (folder/'SHA256SUMS').read_text().splitlines()
        if sorted(re.fullmatch(r'[0-9a-f]{64}  ([A-Za-z0-9.]+)', line)[1] for line in lines) != sorted(SIGNED):
            raise ValueError('signed file set')
        run('sha256sum','-c','SHA256SUMS',cwd=folder)
    elif key == 'platform':
        run('podman','--version')
        images = json.loads((folder/'scan.json').read_bytes())['images']
        if platform.machine() != 'x86_64' or [i['role'] for i in images] != list(ROLES):
            raise ValueError('platform')
    elif key == 'decrypt':
        with sp.Popen(['gpg','--batch','--pinentry-mode','loopback','--passphrase-file',secret,
                       '--decrypt',folder/'payload.gpg'],stdout=sp.PIPE) as gpg:
            try:
                files = sp.check_output(['tar','-tf','-'],stdin=gpg.stdout,timeout=800).decode().splitlines()
            finally:
                gpg.stdout.close()
            required = {'database.gz','portal-data.gz','tools.gz','releases.gz','backend.gz',
                        'pod.yaml','images','SHA256SUMS','verified',*(r+'.tar' for r in ROLES)}
            if gpg.wait() or not required.issubset(files) or len(set(files)) != len(files):
                raise ValueError('payload')
