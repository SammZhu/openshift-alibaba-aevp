"""Sign a reproducible manifest only after rechecking the original field and media evidence."""
import json
import os
from pathlib import Path
import sys
import time
from hashlib import sha256
from cryptography.hazmat.primitives.serialization import load_pem_private_key,load_pem_public_key

from field import verify,verify_deployment
import delivery
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
import readiness
from delivery import regular,require,LOCK
from probe import private
from receipts import digest,encode,signed,check_signature
from src.evidence import unique


def freeze(args,archive,signature,release,media,authority,trust,path,key):
    scope,values,event=verify(*args)
    require(event["state"]=="Authorized" and event["completed"]==0)
    receipt=verify_deployment(*args[:5],return_receipt=True)
    require(scope["receipt"]==digest(receipt))
    gate=receipt["gate"]
    source=delivery.verify(archive,signature,release)
    payload=readiness.verify("payload",media,authority)
    require(source==gate["material"] and payload==gate["reports"]["payload"]
            and scope["domain"] in payload["domains"] and payload["platform"]==gate["environment"]["arch"])
    signer=load_pem_public_key(regular(trust,4096))
    require(isinstance(signer,Ed25519PublicKey) and all(signer.public_bytes_raw()!=load_pem_public_key(regular(other,4096)).public_bytes_raw()
                for other in [args[1],args[8],args[9],release,authority]))
    report=dict(format="aevp-freeze/v1",subject=digest(scope),scope=scope,latest=args[-1],config=args[7],
                material=source,payload=payload,environment=digest(gate["environment"]),
                companions=sha256(LOCK.with_name("companion-lock.json").read_bytes()).hexdigest(),
                acceptance=json.loads(LOCK.with_name("first-install.json").read_bytes()),
                expires=min(event["expires"],payload["expires"]),live=False,verdict="NOT_TESTED")
    output=Path(path)
    require(report["expires"]>time.time() and output.is_absolute() and output.parent.resolve(strict=True)==output.parent)
    if key:
        packet=signed(load_pem_private_key(private(key),password=None),report)
        check_signature(signer,packet)
        with os.fdopen(os.open(output,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),"wb") as stream:
            stream.write(encode(packet))
    packet=json.loads(regular(path,65536),object_pairs_hook=unique)
    require(digest(check_signature(signer,packet))==digest(report))
    return dict(freeze=digest(packet),executor=scope['executor'],subject=report["subject"],expires=report["expires"],live=False,verdict="NOT_TESTED")


if __name__=="__main__":
    try:
        print(json.dumps(freeze(sys.argv[1:13],*sys.argv[13:])))
    except Exception:
        sys.exit("Field freeze rejected")
