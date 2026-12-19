"""Short lived loopback certificate. No changes to system trust."""
from datetime import datetime, timezone, timedelta
import ipaddress
import os
from pathlib import Path
import sys
from cryptography import x509
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa

os.umask(0o077)
root = Path(sys.argv[1])
key = rsa.generate_private_key(public_exponent=65537,key_size=3072)
name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME,"AEVP loopback")])
now = datetime.now(timezone.utc)
cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
        .public_key(key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now-timedelta(minutes=1)).not_valid_after(now+timedelta(hours=2))
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),critical=False)
        .add_extension(x509.BasicConstraints(ca=False,path_length=None),critical=True)
        .sign(key,hashes.SHA256()))
for filename, data in [("tls.pem",cert.public_bytes(serialization.Encoding.PEM)),
                       ("tls.key",key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,
                                                   serialization.NoEncryption())),
                       ("sessions.key",Fernet.generate_key())]:
    with (root/filename).open("xb") as output:
        output.write(data)
