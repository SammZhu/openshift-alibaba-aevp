"""Hash field evidence locally. Only scoped digests are exchanged with the Portal."""
import json
import os
from pathlib import Path
import sys
import time

from cryptography.hazmat.primitives.serialization import load_pem_private_key,load_pem_public_key

from field import verify_deployment
from field_material import materials,health
from delivery import regular,require
from field_review import validate
from probe import private
from receipts import check_signature,digest,encode,signed
from src.evidence import unique


def read(path):
    return json.loads(regular(path,16384),object_pairs_hook=unique)


def release_context(args,scope,release,prior,ack):
    from field_capacity import check_release
    receipt=verify_deployment(*args[:5],return_receipt=True)
    target,=[x for x in receipt["handoff"] if x["name"]==scope["name"]]
    check_release(args,scope,read(json.loads(args[-2])[-1])["body"],release,prior,ack,False)
    require(len(release["body"]["workers"])==target["variables"]["worker_zone_count"])
    return target


def run(args,action,folder,usage_path,key_path,draft_path,output,proof_path,sources,authority,profile,current,prior,ack,measurements=""):
    if action in ("cluster-health","index-evidence","evidence","sign-measurements"):
        require(private(current).decode().strip()==args[-1])
    if action=="sign-measurements":
        from field_material import measure
        return measure(args,proof_path,sources,authority,current,key_path,measurements)
    if action=="cluster-health":
        return health(args,proof_path,profile,current,sources)
    scope,event,proof,results=materials(args,folder,proof_path,sources,authority,action=="index-evidence")
    anchor=digest([proof,results])
    if action in ("index-evidence","evidence"):
        require(event["state"] in ("Running","Renewed") and event["completed"]==5 and event["expires"]>time.time()
                and private(current).decode().strip()==args[-1])
        return dict(evidence=anchor,subject=digest(scope),live=False,verdict="NOT_TESTED")
    chain=json.loads(args[-2])
    require(event["state"]=="Completed" and event["evidence"]==anchor)
    terminal=read(chain[-1])
    require(digest(terminal)==args[-1])
    release=read(usage_path)
    release_context(args,scope,release,prior,ack)
    require(read(prior)["body"]["monthlyFen"]==read(Path(sources)/"measurements.json")["body"]["monthlyFen"])
    trust=[load_pem_public_key(regular(p,4096)) for p in args[8:10]]
    key=load_pem_private_key(private(key_path),password=None)
    results["dual-sign-release"]=digest(release)
    body=dict(format="aevp-review/v2",proof=proof,subject=digest(scope),config=args[7],event=args[-1],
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
