"""Independently bind signed deployment, reviewed group_vars and the ordered field event chain."""
import json
from pathlib import Path
import sys
import time

from cryptography.hazmat.primitives.serialization import load_pem_public_key
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"backend")]
from delivery import LOCK, regular, require
from handoff import scope
from receipts import digest
from site_events import validate
from site_package import verify_directory
from src.evidence import unique
from verify_linked import verify_deployment


def verify(bundle, trust, frozen, execution, attempt, name, folder, expected, approval, runner, chain, latest, *, history=None):
    keys=[load_pem_public_key(regular(p,4096)) for p in (approval,runner,trust)]
    require(all(isinstance(k,Ed25519PublicKey) for k in keys) and len({k.public_bytes_raw() for k in keys})==3)
    receipt=verify_deployment(bundle,trust,frozen,execution,attempt,return_receipt=True)
    target,=[t for t in receipt["handoff"] if t["name"]==name]
    run,=[t for t in receipt["deployment"] if t["name"]==name]
    require(target["executor"]==run["provider"] and target["source"]==json.loads(LOCK.read_bytes())["source"])
    wanted=scope(receipt,target)
    values=verify_directory(Path(folder),digest(wanted),target,expected)
    files=json.loads(chain)
    require(type(files) is list and 0<len(files)<=256)
    previous=None
    now=time.time()
    for path in files:
        packet=json.loads(regular(path,16384),object_pairs_hook=unique)
        event=validate(packet,previous,wanted,keys[:2],now)
        require(event["config"]==expected)
        if history is not None:
            history.append(packet)
        previous=packet
    require(latest==digest(previous))
    return wanted,values,event


if __name__=="__main__":
    try:
        wanted,values,event=verify(*sys.argv[1:])
        require(event["state"] in ("Authorized","Running","Renewed") and event["expires"]>time.time())
        print(json.dumps(dict(subject=digest(wanted),domain=wanted["domain"],parameters=len(values),
                              completed=event["completed"],sequence=event["sequence"],expires=event["expires"],live=False,verdict="NOT_TESTED")))
    except Exception:
        sys.exit("Field package rejected")
