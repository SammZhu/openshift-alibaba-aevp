"""Validate the field ticket and two independent inventory inputs for the one-shot agent."""
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import re
import sys
import time

from cryptography.hazmat.primitives.serialization import load_pem_private_key,load_pem_public_key
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from field import verify
from agent_report import ticket
from delivery import regular,require
from probe import private
from receipts import check_signature,digest,encode,signed
from src.evidence import unique


def read(path,limit=65536):
    return json.loads(regular(path,limit),object_pairs_hook=unique)


def compare(scope,values,event,anchor,observed,proof,now):
    kinds=["ecs","disk","snapshot"]
    if scope["domain"]=="public" or "SLB" in values["aevp_profile"]["endpoints"]:
        kinds.append("loadbalancer")
    for item in (observed,proof):
        require(item["subject"]==digest(scope) and item["config"]==event["config"] and item["anchor"]==anchor
                and type(item["captured"]) is int and event["issued"]<=item["captured"]<=now<item["captured"]+900
                and type(item["assets"]) is list and len(item["assets"])<=10000)
    require(observed["format"]=="aevp-discovery/v1" and observed["coverage"]==kinds
            and observed["complete"] is False and observed["live"] is False
            and observed["identity"]==("STS" if scope["domain"]=="public" else "ScopedRPC")
            and re.fullmatch("[a-f0-9]{64}",observed["queryDigest"]))
    require(proof["complete"] is True and proof["currency"]=="CNY" and proof["discoveryDigest"]==digest(observed)
            and proof["cycle"]==datetime.fromtimestamp(now,timezone.utc).strftime("%Y-%m")
            and proof["captured"]>=observed["captured"])

    def assets(items,inventory):
        result={}
        for row in items:
            ident,kind=row["id"],row["kind"]
            require(kind in kinds and re.fullmatch("[A-Za-z0-9_-]{1,128}",ident) and ident not in result)
            if inventory and kind=="ecs":
                require(row["role"] in ("master","worker","jump","mirror"))
            result[ident]=kind
        return result
    found=assets(observed["assets"],False)
    expected=assets(proof["assets"],True)
    absent=sorted(expected.keys()-found.keys())
    extra=sorted(found.keys()-expected.keys())
    changed=sorted(k for k in found.keys() & expected.keys() if found[k]!=expected[k])
    ok=not (absent or extra or changed)
    return dict(format="aevp-diff/v1",subject=digest(scope),grant=anchor,inventory=digest(proof),
                missing=absent,unexpected=extra,conflicting=changed,count=len(found),matched=ok,
                expires=min(observed["captured"]+900,event["expires"]),live=False,verdict="NOT_TESTED")


def store(path,value):
    dest=Path(path)
    require(dest.is_absolute() and dest.parent.resolve(strict=True)==dest.parent)
    with os.fdopen(os.open(dest,os.O_EXCL|os.O_CREAT|os.O_WRONLY,0o600),"wb") as stream:
        stream.write(encode(value))


def run(args,mode,seal,expiry,current,candidates,inventory,authority,output,task,key,flow,expected,*limits):
    scope,values,event=verify(*args)
    def guard():
        require(event["state"] in ("Authorized","Renewed") and event["completed"]==0 and time.time()<int(expiry)<=event["expires"]
                and private(current).decode().strip()==args[-1])
    guard()
    if mode!="reconcile":
        import field_capacity
        quote=field_capacity.run(args,"check",seal,expiry,current,authority,*limits,"","","")
    if mode=="guard":
        return dict(current=True)
    auditor=load_pem_public_key(regular(authority,4096))
    require(isinstance(auditor,Ed25519PublicKey) and all(auditor.public_bytes_raw()!=
            load_pem_public_key(regular(args[i],4096)).public_bytes_raw() for i in (1,8,9)))
    proof=check_signature(auditor,read(inventory,4194304))
    diff=compare(scope,values,event,args[-1],read(candidates,4194304),proof,time.time())
    diff["expires"]=min(diff["expires"],int(expiry))
    guard()
    if mode=="reconcile":
        store(output,diff)
        return dict(matched=diff["matched"],count=diff["count"],digest=digest(diff),
                    **{k:len(diff[k]) for k in ("missing","unexpected","conflicting")})
    request=ticket(scope,event,args[-1])
    require(diff["matched"] and digest(read(task))==digest(request))
    diff["expires"]=min(diff["expires"],quote["expires"])
    intent=digest([request,seal,diff,flow,quote])
    if mode=="prepare":
        return dict(intent=intent,domain=scope["domain"],config=event["config"],count=diff["count"])
    require(mode=="finish" and intent==expected and time.time()<diff["expires"])
    require(bool(flow)==(scope["executor"]=="AAP"))
    signer=load_pem_private_key(private(key),None)
    body=dict(ticket=request,seal=seal,pricing=quote,inventory=digest(diff),count=diff["count"],flow=flow or None,
              issued=int(time.time()),expires=diff["expires"],stages=list(range(6)),verdict="NOT_TESTED")
    result=signed(signer,body)
    check_signature(load_pem_public_key(regular(args[9],4096)),result)
    guard()
    store(output,result)
    return dict(digest=digest(result),expires=diff["expires"],verdict="NOT_TESTED")


if __name__=="__main__":
    try:
        print(json.dumps(run(sys.argv[1:13],*sys.argv[13:])))
    except Exception:
        sys.exit("Field agent rejected the ticket, grant or asset proof")
