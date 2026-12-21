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
    history=[]
    scope,values,event=verify(*args,history=history)
    require(event["state"] in ("Authorized","Renewed","Running"))
    anchor,initial=digest(history[0]),history[0]["body"]
    require(not key or (anchor==args[-1] and event["sequence"]==1))
    receipt=verify_deployment(*args[:5],return_receipt=True)
    require(scope["receipt"]==digest(receipt))
    gate=receipt["gate"]
    source=delivery.verify(archive,signature,release)
    fresh=readiness.verify("payload",media,authority)
    payload=gate["reports"]["payload"]
    # A renewed window may carry a newly signed report for identical locked content.
    if fresh!=payload:
        require(not key and event["sequence"]>1 and fresh["expires"]>payload["expires"]
                and any(p["body"]["state"] in ("Renewed","Authorized") for p in history[1:])
                and dict(fresh,digest=payload["digest"],expires=payload["expires"])==payload)
    import field_tools
    selected = receipt["toolchains"][scope["name"]]
    version = values["openshift_version"]
    import releases
    require(selected["compatibility"] == releases.decision(releases.center(),version,selected["targetArch"],
            scope["domain"],values["installation_method"],"Local",gate["reports"]))
    require(source==gate["material"] and scope["domain"] in payload["domains"]
            and payload["platform"] == selected["targetArch"] == "amd64"
            and payload["versions"][scope["domain"]] == version
            and selected["tools"] == field_tools.selection(version, gate["environment"]["arch"],
                    "Cache" if "appliance" in gate["environment"] else "CatalogOnly"))
    signer=load_pem_public_key(regular(trust,4096))
    require(isinstance(signer,Ed25519PublicKey) and all(signer.public_bytes_raw()!=load_pem_public_key(regular(other,4096)).public_bytes_raw()
                for other in [args[1],args[8],args[9],release,authority]))
    report=dict(format="aevp-freeze/v1",subject=digest(scope),scope=scope,latest=anchor,config=args[7],
                material=source,payload=payload,environment=digest(gate["environment"]),
                companions=sha256(LOCK.with_name("companion-lock.json").read_bytes()).hexdigest(),
                acceptance=json.loads(LOCK.with_name("first-install.json").read_bytes()),
                expires=min(initial["expires"],payload["expires"]),live=False,verdict="NOT_TESTED")
    output=Path(path)
    deadline=min(event["expires"],fresh["expires"])
    require(deadline>time.time() and output.is_absolute() and output.parent.resolve(strict=True)==output.parent)
    if key:
        packet=signed(load_pem_private_key(private(key),password=None),report)
        check_signature(signer,packet)
        with os.fdopen(os.open(output,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),"wb") as stream:
            stream.write(encode(packet))
    packet=json.loads(regular(path,65536),object_pairs_hook=unique)
    require(digest(check_signature(signer,packet))==digest(report))
    return dict(freeze=digest(packet),executor=scope['executor'],subject=report["subject"],expires=deadline,completed=event["completed"],live=False,verdict="NOT_TESTED")


if __name__=="__main__":
    try:
        print(json.dumps(freeze(sys.argv[1:13],*sys.argv[13:])))
    except Exception:
        sys.exit("Field freeze rejected")
