"""Sign one observation for a previously reviewed, explicitly pinned request."""
import hashlib
import json
import yaml
import os
from pathlib import Path
import sys
import time
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key, load_pem_public_key

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT),str(ROOT/"backend")]
from delivery import regular, require
from probe import private
from receipts import check_signature, digest, encode, signed
from site_events import AUTH, validate
from site_package import StrictLoader
from src.evidence import unique


def sign(folder, expected, approval, runner, secret, prior, state, count, evidence, output):
    request = json.loads(regular(Path(folder)/"request.json",16384),object_pairs_hook=unique)
    variables = yaml.load(regular(Path(folder)/"group_vars/all.yml",65536),Loader=StrictLoader)
    inventory = hashlib.sha256(regular(Path(folder)/"inventory.yml",65536)).hexdigest()
    require(request["live"] is False and request["verdict"]=="NOT_TESTED" and
            request["config"]==expected==digest([request["scope"],inventory,variables]))
    keys = tuple(load_pem_public_key(regular(path,4096)) for path in (approval,runner))
    require(all(isinstance(k,Ed25519PublicKey) for k in keys) and keys[0]!=keys[1])
    signer = load_pem_private_key(private(secret),password=None)
    require(isinstance(signer,Ed25519PrivateKey))
    previous = json.loads(regular(prior,16384),object_pairs_hook=unique) if prior else None
    if previous:
        prev = check_signature(keys[int(previous["body"]["state"] not in AUTH)],previous)
        require(prev["scope"]==request["scope"])
    now = int(time.time())
    event = dict(format="aevp-site/v1",scope=request["scope"],config=expected,state=state,issued=now,
                 completed=int(count),evidence=evidence,previous=digest(previous) if prior else None,
                 sequence=prev["sequence"]+1 if prior else 1,expires=now+3600 if state in ("Authorized","Renewed") else prev["expires"])
    packet = signed(signer,event)
    validate(packet,previous,request["scope"],keys,now)
    require(state not in ("Running","Completed") or now<event["expires"])
    require(Path(output).is_absolute() and Path(output).parent.resolve(strict=True)==Path(output).parent)
    with os.fdopen(os.open(output,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as f:
        f.write(encode(packet))
    print(digest(packet))


if __name__=="__main__":
    try:
        sign(*sys.argv[1:])
    except Exception:
        sys.exit("Site event rejected")
