"""A generation-bound dual-domain handoff route with a private trial and a verified fallback."""
import json
import os
from pathlib import Path
import sys
import time

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

import media_handoff as h
import media_journal as j
import media_switch_log as audit
import media_remedy as repair
import releases as r


def view(data):
    r.check(data["status"] in ("Testing","Active","Reverted") and type(data["generation"]) is int
            and 0<data["generation"]<2**53 and type(data["checked"]) is int and 0<data["checked"]<=time.time())
    result = {key:data[key] for key in ("status","generation","checked")}
    if "head" in data:
        r.check(isinstance(data["head"],str) and len(data["head"])==64 and
                all(c in "0123456789abcdef" for c in data["head"]))
        result["head"] = data["head"]
    return result


def resolve(root,tenant,trust):
    r.check(tenant in ("north","south"))
    row = j.load(root/"route",tenant,"route")
    view(row)
    if "head" in row:
        audit.inspect(root,row)
    r.check(row["trust"]==str(trust) and row["status"]!="Testing")
    pair = row["fallback"] if row["status"]=="Reverted" else row["candidate"]
    verify_pair(tenant,list(map(Path,pair)),trust,row["inventory"])
    return dict(public=pair[0],apsara=pair[1])


def verify_pair(account,pair,trust,stamp=None):
    row = repair.evidence(account,pair,trust)
    r.check(row["consistent"] and (stamp is None or row["inventory"]==stamp))
    return row["inventory"]


def recheck_probe(account,probe,stamp):
    h.directory(probe)
    r.check({p.name for p in probe.iterdir()}==set(h.readiness.DOMAINS))
    for domain in h.readiness.DOMAINS:
        body,graph,layout = h.contract(account,domain)
        r.check(body["inventory"]==stamp)
        h.directory(probe/domain)
        h.inspect_tree(probe/domain,{k.split("/",1)[1]:v for k,v in layout.items()},graph,True)


def change(action,tenant,root,trust,pub,request,approval,previous,dest,probe,extra):
    r.check(tenant in ("north","south"))
    candidate = [dest/"verified"/d for d in ("public","apsara")]
    paths = [*previous,*candidate,probe,pub]
    scope = r.digest([str(p) for p in [*paths,root,trust]])
    public = serialization.load_pem_public_key(r.read(pub,8192))
    r.check(isinstance(public,Ed25519PublicKey))
    if action=="renew":
        approved,challenge,expected,private,duration,out = extra
        audit.sign(tenant,scope,public,request,Path(challenge),approved,expected,private,duration,out)
        return
    if action=="approve":
        repair.approve(tenant,request,approval,*extra,public,paths,root,trust,"aevp-switch/v1")
        return
    for key in (trust,os.environ["AEVP_READINESS_TRUST"]):
        r.check(serialization.load_pem_public_key(r.read(key,8192)).public_bytes_raw()!=public.public_bytes_raw())
    with j.locked(root):
        path = root/"route"
        old = j.load(path,tenant,"route") if os.path.lexists(path) else None
        if old:
            view(old)
            if "head" in old:
                audit.inspect(root,old)
        if action=="audit":
            r.check(old and old["request"]==extra[0] and repair.load(request)["scope"]==scope
                    and r.digest(repair.load(request))==extra[0])
            return audit.inspect(root,old,extra[1])
        if action in ("commit","rollback","recover","challenge","activate"):
            body = repair.load(request)
            r.check(old and old["request"]==r.digest(body) and body["scope"]==scope
                    and old["generation"]==body["generation"] and old["inventory"]==body["inventory"]
                    and old["candidate"]==list(map(str,candidate)) and old["fallback"]==list(map(str,previous)))
            r.check(old["status"]==("Active" if action=="rollback" else "Testing"))
            if action in ("recover","rollback"):
                r.check(extra==[old["request"]])
            if "head" not in old:
                # Baseline an existing v1 route before a legacy rollback or recovery.
                audit.record(path,old,"Baseline")
            if action=="challenge":
                r.check(old["request"]==extra[0])
                recheck_probe(tenant,probe,old["inventory"])
                challenge = audit.challenge(old,scope)
                repair.save(Path(extra[1]),challenge)
                return dict(challenge,digest=r.digest(challenge))
            grant = None
            if action in ("commit","activate"):
                if action=="activate":
                    r.check(extra[0]==old["request"])
                    packet = repair.load(Path(extra[1]))
                    audit.authorize(old,scope,public,packet)
                recheck_probe(tenant,probe,old["inventory"])
                verify_pair(tenant,candidate,trust,old["inventory"])
                verify_pair(tenant,previous,trust,old["inventory"])
                if action=="activate":
                    audit.authorize(old,scope,public,packet)
                    grant = r.digest(packet)
                else:
                    repair.authorize(tenant,body,approval,public)
                    grant = r.digest(repair.load(approval))
                status = "Active"
            else:
                # Rollback remains possible after the approval expires.
                verify_pair(tenant,previous,trust,old["inventory"])
                status = "Reverted"
            old.update(status=status,checked=int(time.time()))
            audit.record(path,old,action.capitalize(),grant)
            return view(old)
        r.check(action in ("plan","begin") and not os.path.lexists(probe))
        r.check(len({(p.stat().st_dev,p.stat().st_ino) for p in paths[:4]})==4)
        for directory in paths[:4]:
            h.directory(directory)
            r.check(not any(p.is_relative_to(directory) for p in (root,request,approval,probe)))
        h.directory(probe.parent)
        r.check(probe.is_absolute() and probe.resolve()==probe and not probe.is_relative_to(root))
        if old:
            r.check(list(resolve(root,tenant,trust).values())==list(map(str,previous)))
        stamp = verify_pair(tenant,previous,trust)
        result = repair.load(dest/"verified.json")
        result.pop("checked")
        r.check(result==repair.evidence(tenant,candidate,trust) and result["consistent"]
                and result["inventory"]==stamp)
        body = dict(format="aevp-switch/v1",tenant=tenant,scope=scope,inventory=stamp,
                    generation=old["generation"]+1 if old else 1,prior=r.digest(old))
        if action=="plan":
            repair.save(request,body)
            return dict(body,digest=r.digest(body))
        r.check(body==repair.load(request) and extra==[r.digest(body)])
        repair.authorize(tenant,body,approval,public)
        data = dict(format="aevp-route/v1",tenant=tenant,status="Testing",generation=body["generation"],
                    request=r.digest(body),trust=str(trust),candidate=list(map(str,candidate)),
                    fallback=list(map(str,previous)),inventory=stamp,checked=int(time.time()))
        data["head"] = old.get("head") if old else None
        audit.record(path,data,"Begin",r.digest(repair.load(approval)))
        return dict(view(data),digest=data["request"])


if __name__=="__main__":
    action,tenant = sys.argv[1:3]
    if action=="resolve":
        print(json.dumps(resolve(Path(sys.argv[3]),tenant,Path(sys.argv[4]))))
    else:
        root,trust,pub,request,approval,a,b,dest,probe = map(Path,sys.argv[3:12])
        print(json.dumps(change(action,tenant,root,trust,pub,request,approval,[a,b],dest,probe,sys.argv[12:])))
