"""Detached signatures for peer evidence and independently retained route history."""
import json
import os
from pathlib import Path
import re
import sys
import time

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

import media_journal as j
import releases as r


def key(path):
    pub = serialization.load_pem_public_key(r.read(path,8192))
    r.check(isinstance(pub,Ed25519PublicKey))
    return pub


def sign(body,trust,private):
    signer = serialization.load_pem_private_key(r.read(private,8192,True),password=None)
    r.check(isinstance(signer,Ed25519PrivateKey)
            and signer.public_key().public_bytes_raw()==key(trust).public_bytes_raw())
    return dict(body=body,signature=signer.sign(r.encode(body)).hex())


def verify(packet,trust):
    return verified(packet,key(trust))


def verified(packet,public):
    r.fields(packet,"body signature")
    public.verify(bytes.fromhex(packet["signature"]),r.encode(packet["body"]))
    return packet["body"]


def create(dest,data):
    with j.locked(dest.parent):
        r.check(not os.path.lexists(dest))
        j.store(dest,data)


def validate_pair(row):
    r.fields(row,"format tenant mode checked scope nodes uid")
    r.check(row["format"]=="aevp-shared/v1" and row["tenant"] in ("north","south")
            and row["mode"]=="Pair" and type(row["checked"]) is int and 0<=time.time()-row["checked"]<3600
            and re.fullmatch(r.SHA,row["scope"]) and type(row["uid"]) is int and row["uid"]>=0
            and type(row["nodes"]) is list and len(set(row["nodes"]))==len(row["nodes"])==2
            and all(re.fullmatch(r.SHA,n) for n in row["nodes"]))


def pair(path,tenant,trust):
    row = j.load(path,tenant,"shared")
    r.check("attestation" in row)
    packet = row.pop("attestation")
    validate_pair(row)
    r.check(verify(packet,trust)==dict(format="aevp-peer-review/v1",tenant=tenant,digest=r.digest(row)))
    return row


def endorse(source,tenant,expected,trust,private,dest):
    row = j.load(source,tenant,"shared")
    validate_pair(row)
    r.check(r.digest(row)==expected)
    packet = sign(dict(format="aevp-peer-review/v1",tenant=tenant,digest=expected),trust,private)
    create(dest,dict(row,attestation=packet))


def history(root,tenant,head,stop=None,mirror=None,anchors=None):
    count = 0
    latest = None
    while head:
        r.check(re.fullmatch(r.SHA,head) and count<100000)
        name = head+".audit"
        entry = j.load(root/name,tenant,"transition")
        r.check(r.digest(entry)==head)
        r.fields(entry,"format tenant request inventory generation event status checked previous grant binding")
        r.check(entry["event"] in ("Begin","Baseline","Commit","Activate","Recover","Rollback")
                and entry["status"] in ("Testing","Active","Reverted")
                and type(entry["checked"]) is int and 0<entry["checked"]<=time.time()
                and type(entry["generation"]) is int and entry["generation"]>0
                and all(re.fullmatch(r.SHA,entry[k]) for k in ("request","inventory","binding"))
                and all(entry[k] is None or re.fullmatch(r.SHA,entry[k]) for k in ("previous","grant")))
        if anchors and count in anchors:
            r.check(anchors[count]==(head,entry["generation"]))
        if latest is None:
            latest = entry
        if mirror:
            target = mirror/name
            if os.path.lexists(target):
                r.check(j.load(target,tenant,"transition")==entry)
            else:
                # Persist only digest-addressed records, never material paths or keys.
                j.store(target,entry)
        count += 1
        if stop==head:
            stop = None
        head = entry["previous"]
    r.check(stop is None and latest)
    return latest,count


def archive_view(root,tenant,trust,expected,*,head_only=False,chain=None,candidate=False):
    r.check(re.fullmatch(r.SHA,expected))
    packet = j.load(root/(expected+".seal" if candidate else tenant+".latest"),tenant,"anchor")
    active = key(trust)
    used = {active.public_bytes_raw().hex()}
    rotation = False
    r.check(re.fullmatch(r.SHA,expected) and r.digest(packet)==expected)
    top = packet
    next_head = None
    anchors = {}
    seals = set()
    while packet:
        digest = r.digest(packet)
        r.check(len(seals)<101000 and digest+".seal" not in seals)
        seals.add(digest+".seal")
        if chain is not None:
            chain.append((digest,active.public_bytes_raw().hex()))
        rotating = "retirement" in packet
        r.fields(packet,"format tenant proof retirement" if rotating else "format tenant proof")
        body = verified(packet["proof"],active)
        if rotating:
            change = packet["retirement"]["body"]
            old = change["old"]
            r.check(old not in used and len(used)<1001 and re.fullmatch(r.SHA,old)
                    and change==dict(format="aevp-rotation/v1",tenant=tenant,old=old,
                                    new=active.public_bytes_raw().hex(),statement=r.digest(body)))
            active = Ed25519PublicKey.from_public_bytes(bytes.fromhex(old))
            verified(packet["retirement"],active)
            used.add(old)
            r.check(body["previous"] is not None)
        r.fields(body,"format tenant head generation events previous preserved")
        r.check(body["format"]=="aevp-preserved/v1" and body["tenant"]==tenant
                and type(body["preserved"]) is int and 0<body["preserved"]<=time.time()
                and type(body["events"]) is int and 0<body["events"]<=100000
                and type(body["generation"]) is int and body["generation"]>0
                and re.fullmatch(r.SHA,body["head"])
                and j.load(root/(r.digest(packet)+".seal"),tenant,"anchor")==packet)
        if head_only:
            return dict(head=body["head"],generation=body["generation"],preserved=body["preserved"],
                        rotated=rotating,key=key(trust).public_bytes_raw().hex())
        if next_head:
            r.check(body["preserved"]<=next_head["preserved"])
            if rotation:
                r.check(all(body[k]==next_head[k] for k in ("head","generation","events")))
            else:
                r.check(body["events"]<next_head["events"])
        rotation = rotating
        anchors[top["proof"]["body"]["events"]-body["events"]] = (body["head"],body["generation"])
        next_head = body
        prior = body["previous"]
        if prior is None:
            break
        r.check(re.fullmatch(r.SHA,prior))
        packet = j.load(root/(prior+".seal"),tenant,"anchor")
        r.check(r.digest(packet)==prior)
    r.check(seals=={p.name for p in root.glob("*.seal")})
    body = top["proof"]["body"]
    latest,count = history(root,tenant,body["head"],anchors=anchors)
    r.check(latest["generation"]==body["generation"] and count==body["events"])
    return dict(head=body["head"],events=count,generation=body["generation"],anchor=expected,
                preserved=body["preserved"],rotations=len(used)-1)


def rotate(root,tenant,trust,expected,private,new_trust,new_private):
    with j.locked(root):
        chain = []
        prev = archive_view(root,tenant,trust,expected,chain=chain)
        current = key(trust).public_bytes_raw().hex()
        new = key(new_trust).public_bytes_raw().hex()
        r.check(new not in {k for _,k in chain} and prev["rotations"]<1000 and len(chain)<101000)
        body = dict(format="aevp-preserved/v1",tenant=tenant,previous=expected,preserved=int(time.time()),
                    **{k:prev[k] for k in ("events","generation","head")})
        change = dict(format="aevp-rotation/v1",tenant=tenant,old=current,new=new,statement=r.digest(body))
        packet = dict(format="aevp-anchor/v1",tenant=tenant,proof=sign(body,new_trust,new_private),
                      retirement=sign(change,trust,private))
        digest = r.digest(packet)
        j.store(root/(digest+".seal"),packet)
        j.store(root/(tenant+".latest"),packet)
        return archive_view(root,tenant,new_trust,digest)


def preserve(root,tenant,trust,expected,source,head,approval,private):
    import media_switch_log
    r.check(key(approval).public_bytes_raw()!=key(trust).public_bytes_raw()
            and not source.is_relative_to(root) and not root.is_relative_to(source))
    with j.locked(root):
        current = root/(tenant+".latest")
        prev = None
        if expected=="first":
            r.check(not os.path.lexists(current) and not any(root.glob("*.seal")))
        else:
            prev = archive_view(root,tenant,trust,expected)
            r.check(prev["head"]!=head)
        row = j.load(source/"route",tenant,"route")
        r.check(key(row["trust"]).public_bytes_raw()!=key(trust).public_bytes_raw())
        media_switch_log.inspect(source,row,head)
        latest,count = history(source,tenant,head,prev["head"] if prev else None,root)
        r.check(not prev or count>prev["events"])
        now = int(time.time())
        r.check(latest["checked"]<=now and (not prev or prev["preserved"]<=now))
        body = dict(format="aevp-preserved/v1",tenant=tenant,head=head,generation=row["generation"],
                    events=count,previous=expected if prev else None,preserved=now)
        packet = dict(format="aevp-anchor/v1",tenant=tenant,proof=sign(body,trust,private))
        digest = r.digest(packet)
        r.check(j.load(source/"route",tenant,"route")==row)
        history(root,tenant,head)
        j.store(root/(digest+".seal"),packet)
        j.store(current,packet)
        return archive_view(root,tenant,trust,digest)


if __name__=="__main__":
    action,tenant,trust,expected,path,*args = sys.argv[1:]
    r.check(tenant in ("north","south"))
    if action=="sign":
        endorse(Path(path),tenant,expected,trust,args[0],Path(args[1]))
    elif action=="verify":
        r.check(r.digest(pair(Path(path),tenant,trust))==expected)
        print(json.dumps(dict(verified=True)))
    elif action=="rotate":
        print(json.dumps(rotate(Path(path),tenant,trust,expected,*args)))
    elif action=="preserve":
        print(json.dumps(preserve(Path(path),tenant,trust,expected,Path(args[0]),*args[1:])))
    else:
        r.check(action=="inspect")
        print(json.dumps(archive_view(Path(path),tenant,trust,expected)))
