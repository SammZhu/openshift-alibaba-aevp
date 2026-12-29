"""Initial offline enrollment via pre-verified public keyrings only."""
import base64
import os
import secrets
import subprocess
import tempfile
from live import ROOT,db
from pathlib import Path

os.umask(0o077)
if not (ROOT/'wrap.pem').exists():
    if db.execute('SELECT 1 FROM seats').fetchone():
        raise RuntimeError
    subprocess.run(['openssl','genpkey','-algorithm','RSA','-pkeyopt','rsa_keygen_bits:3072',
                    '-out',str(ROOT/'wrap.pem')],check=True,capture_output=True)
for seat in ('A','B'):
    path=ROOT/(seat+'.otp.gpg')
    if db.execute('SELECT 1 FROM seats WHERE name=?',(seat,)).fetchone():
        if not path.exists():
            raise RuntimeError('missing enrollment packet')
        continue
    seed=secrets.token_bytes(20)
    with tempfile.TemporaryDirectory() as home:
        subprocess.run(['gpg','--no-options','--batch','--homedir',home,'--trust-model','always',
                        '--output',str(path),'--encrypt','--recipient-file','delivery/'+seat+'.gpg'],
                       input=base64.b32encode(seed),check=True,capture_output=True)
    wrapped=subprocess.run(['openssl','pkeyutl','-encrypt','-inkey',str(ROOT/'wrap.pem'),
                '-pkeyopt','rsa_padding_mode:oaep','-pkeyopt','rsa_oaep_md:sha256'],input=seed,
                capture_output=True,check=True).stdout
    with db:
        db.execute('INSERT INTO seats(name,secret) VALUES(?,?)',(seat,wrapped))
