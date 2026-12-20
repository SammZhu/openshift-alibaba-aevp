"""Hash field evidence locally. Only scoped digests are exchanged with the Portal."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import time

from cryptography.hazmat.primitives.serialization import load_pem_private_key,load_pem_public_key

from field import verify
from delivery import regular,require
from field_review import CHECKS,validate
from probe import private
from receipts import check_signature,digest,encode,signed
from src.evidence import unique


def read(path):
    return json.loads(regular(path,16384),object_pairs_hook=unique)


def checks(folder,scope,config,start):
    results={}
    materials=set()
    for check in CHECKS:
        if check=="dual-sign-release":
            continue
        base=Path(folder)/check
        record=read(base.with_suffix(".json"))
        require(set(record)=={"subject","config","check","observed","result","sha256"}
                and record["subject"]==digest(scope) and record["config"]==config and record["check"]==check
                and record["result"]=="Passed" and type(record["observed"]) is int
                and start<=record["observed"]<=time.time())
        hashed=sha256(regular(base.with_suffix(".evidence"),8*1024*1024)).hexdigest()
        require(hashed==record["sha256"] and hashed not in materials)
        materials.add(hashed)
        results[check]=digest(record)
    return results


def run(args,action,folder,usage_path,key_path,draft_path,output):
    scope,_,event=verify(*args)
    chain=json.loads(args[-2])
    latest_grant=next(read(path)["body"] for path in reversed(chain) if read(path)["body"]["state"]=="Authorized")
    results=checks(folder,scope,event["config"],latest_grant["issued"])
    if action=="evidence":
        require(event["state"] in ("Running","Renewed") and event["completed"]==5 and event["expires"]>time.time())
        return dict(evidence=digest(results),subject=digest(scope),live=False)
    require(event["state"]=="Completed" and event["evidence"]==digest(results))
    terminal=read(chain[-1])
    require(digest(terminal)==args[-1])
    release=read(usage_path)
    trust=[load_pem_public_key(regular(p,4096)) for p in args[8:10]]
    key=load_pem_private_key(private(key_path),password=None)
    results["dual-sign-release"]=digest(release)
    body=dict(format="aevp-review/v1",subject=digest(scope),config=args[7],event=args[-1],
              usage=digest(release),checks=results,issued=int(time.time()),mode="EvidenceOnly")
    if action=="attest":
        for index,role in enumerate(("approval","signature")):
            check_signature(trust[index],dict(body=release["body"],signature=release[role]))
        require(release["body"]["released"] is True and release["body"]["event"]==args[-1]
                and release["body"]["scope"]==scope and key.public_key()==trust[1])
        packet=signed(key,body)
    else:
        require(action=="countersign")
        packet=read(draft_path)
        candidate=check_signature(trust[1],packet)
        body["issued"]=candidate["issued"]
        require(digest(candidate)==digest(body))
        packet["approval"]=signed(key,body)["signature"]
        validate(packet,trust,scope,terminal,release)
    path=Path(output)
    require(path.is_absolute() and path.parent.resolve(strict=True)==path.parent)
    with os.fdopen(os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),"wb") as stream:
        stream.write(encode(packet))
    return dict(digest=digest(packet),count=len(results),live=False,mode="EvidenceOnly")


if __name__=="__main__":
    try:
        print(json.dumps(run(sys.argv[1:13],*sys.argv[13:])))
    except Exception:
        sys.exit("Field evidence rejected")
