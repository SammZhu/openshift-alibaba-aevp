"""One-use CA for the isolated Podman network. No file leaves the lab."""
import datetime
import sys
import os
import json
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization as ser
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID as EKU

def name(cn):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,cn)])

def issue(cn, ca=None):
    key=ec.generate_private_key(ec.SECP256R1())
    now=datetime.datetime.now(datetime.timezone.utc)
    cert=(x509.CertificateBuilder().subject_name(name(cn)).issuer_name(name("lab-ca"))
          .serial_number(x509.random_serial_number()).public_key(key.public_key())
          .not_valid_before(now-datetime.timedelta(minutes=1))
          .not_valid_after(now+datetime.timedelta(hours=2))
          .add_extension(x509.BasicConstraints(ca=ca is None,path_length=None),critical=True))
    if ca:
        cert=cert.add_extension(x509.SubjectAlternativeName([x509.DNSName(cn)]),False)
        cert=cert.add_extension(x509.ExtendedKeyUsage([EKU.SERVER_AUTH if cn=='security' else EKU.CLIENT_AUTH]),False)
    return key,cert.sign(ca or key,hashes.SHA256()).public_bytes(ser.Encoding.PEM).decode()

if __name__=='__main__':
    import subprocess
    ca,crt=issue('lab-ca')
    for cn,target in [('portal','aevp-edge-test'),('security','aevp-broker-test')]:
        key,cert=issue(cn,ca)
        bundle=dict(ca=crt,cert=cert,key=key.private_bytes(ser.Encoding.PEM,ser.PrivateFormat.PKCS8,ser.NoEncryption()).decode())
        subprocess.run(['podman','exec','-i',target,'/opt/ee/bin/python','-c',
                        'import sys,json,os;os.umask(0o077);[open("/tmp/"+k,"x").write(v) for k,v in json.load(sys.stdin).items()]'],
                       input=json.dumps(bundle).encode(),check=True)
