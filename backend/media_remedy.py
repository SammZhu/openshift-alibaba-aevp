"""Approve a specific observed drift and publish replacement copies without touching either source."""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

import media_handoff as h
import media_reconcile as inventory
import releases as r


def save(path,body):
    h.directory(path.parent)
    r.check(path.is_absolute() and path.resolve()==path and path.parent.stat().st_uid==os.getuid())
    with os.fdopen(os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),"wb") as f:
        f.write(r.encode(body))
        f.flush()
        os.fsync(f.fileno())
    h.sync_dir(path.parent)


def load(path):
    return r.parse(r.read(path,16*1024**2,private=True))


def evidence(account,paths,trust):
    row = inventory.compare(account,*paths,trust)
    row.pop("checked")
    return row


def plan(account,paths,trust,dest):
    h.directory(dest.parent)
    r.check(dest.parent.stat().st_uid==os.getuid() and dest.is_absolute() and dest.resolve()==dest
            and not os.path.lexists(dest))
    r.check(len({(p.stat().st_dev,p.stat().st_ino) for p in paths})==4)
    for path in paths:
        h.directory(path)
        r.check(not dest.is_relative_to(path))
    drift = evidence(account,paths[:2],trust)
    r.check(not drift["consistent"])
    donor = evidence(account,paths[2:],trust)
    r.check(donor["consistent"] and donor["inventory"]==drift["inventory"])
    return dict(format="aevp-remedy/v1",tenant=account,inventory=drift["inventory"],
                differences=drift["differences"],scope=r.digest([str(p) for p in [*paths,dest,trust]]))


def approve(account,request,approval,approved,private,public,paths,dest,trust,kind="aevp-remedy/v1"):
    body = load(request)
    r.check(body["format"]==kind and body["tenant"]==account and r.digest(body)==approved)
    r.check(body["scope"]==r.digest([str(p) for p in [*paths,dest,trust]]))
    key = serialization.load_pem_private_key(r.read(private,8192,True),password=None)
    r.check(isinstance(key,Ed25519PrivateKey) and key.public_key().public_bytes_raw()==public.public_bytes_raw())
    now = int(time.time())
    grant = dict(tenant=account,digest=approved,issued=now,expires=now+1800)
    save(approval,dict(grant=grant,signature=key.sign(r.encode(grant)).hex()))


def authorize(account,body,approval,public):
    packet = load(approval)
    grant = packet["grant"]
    public.verify(bytes.fromhex(packet["signature"]),r.encode(grant))
    r.check(grant["tenant"]==account and grant["digest"]==r.digest(body)
            and grant["issued"]<=time.time()<grant["expires"]<=grant["issued"]+1800)


def apply(account,paths,trust,dest,request,approval,public):
    body = load(request)
    authorize(account,body,approval,public)
    r.check(plan(account,paths,trust,dest)==body)
    domains = ("public","apsara")
    graphs = [h.contract(account,d) for d in domains]
    r.check(shutil.disk_usage(dest.parent).free>sum(g[0]["bytes"] for g in graphs))
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp)/"verified"
        stage.mkdir(mode=0o700)
        copies = [stage/d for d in domains]
        for i,(record,graph,_) in enumerate(graphs):
            target = copies[i]
            (target/"objects").mkdir(parents=True,mode=0o700)
            diff = body["differences"][domains[i]]
            replace = set(diff["missing"]+diff["corrupt"])
            for key,(size,_) in graph.items():
                source = paths[i+2] if key in replace else paths[i]
                h.clone(source/"objects"/key,target/"objects"/key,key,size)
            save(target/"transfer.json",r.parse(r.read(paths[i]/"transfer.json")))
            h.sync_dir(target/"objects")
            h.verify(target,trust,record,graph)
        result = inventory.compare(account,*copies,trust)
        r.check(result["consistent"] and result["inventory"]==body["inventory"])
        r.check(plan(account,paths,trust,dest)==body)
        authorize(account,body,approval,public)
        h.sync_dir(stage)
        dest.mkdir(mode=0o700)
        stage.rename(dest/"verified")
        h.sync_dir(dest)
        h.sync_dir(dest.parent)
    return result


if __name__=="__main__":
    action,account = sys.argv[1:3]
    request,approval,pub,trust,dest,*paths = map(Path,sys.argv[3:12])
    r.check(len(paths)==4 and account in ("north","south"))
    for out in (request,approval):
        r.check(not any(out.is_relative_to(p) for p in paths))
    public = serialization.load_pem_public_key(r.read(pub,8192))
    r.check(isinstance(public,Ed25519PublicKey))
    if action=="approve":
        approve(account,request,approval,sys.argv[12],sys.argv[13],public,paths,dest,trust)
    else:
        for key in (trust,os.environ["AEVP_READINESS_TRUST"]):
            r.check(serialization.load_pem_public_key(r.read(key,8192)).public_bytes_raw()!=public.public_bytes_raw())
        if action=="plan":
            body = plan(account,paths,trust,dest)
            save(request,body)
            print(json.dumps(dict(digest=r.digest(body),**body)))
        else:
            r.check(action=="apply")
            print(json.dumps(apply(account,paths,trust,dest,request,approval,public)))
