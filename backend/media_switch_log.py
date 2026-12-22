"""Content-addressed route transitions. Retain the head independently for later audits."""
import os
from pathlib import Path
import re
import time

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import media_journal as j
import media_remedy as repair
import releases as r


def binding(row):
    return r.digest([row["trust"],row["candidate"],row["fallback"]])


def record(path,row,event,grant=None):
    now = int(time.time())
    prior = row.get("head")
    entry = dict(format="aevp-transition/v1",tenant=row["tenant"],request=row["request"],
                 inventory=row["inventory"],generation=row["generation"],event=event,
                 status=row["status"],checked=now,previous=prior,grant=grant,binding=binding(row))
    key = r.digest(entry)
    dest = path.parent/(key+".audit")
    if os.path.lexists(dest):
        r.check(repair.load(dest)==entry)
    else:
        repair.save(dest,entry)
    row.update(head=key,checked=now)
    j.store(path,row)


def inspect(root,row,expected=None):
    key = row["head"]
    r.check(expected is None or expected==key)
    count = 0
    newer = None
    while key:
        r.check(re.fullmatch(r.SHA,key) and count<100000)
        entry = j.load(root/(key+".audit"),row["tenant"],"transition")
        r.check(r.digest(entry)==key)
        if not count:
            r.check(entry["binding"]==binding(row))
            r.check(all(entry[k]==row[k] for k in ("status","generation","request","inventory","checked")))
        if newer:
            if newer["event"]=="Begin":
                r.check(newer["generation"]==entry["generation"]+1 and entry["status"]!="Testing")
            else:
                r.check(newer["generation"]==entry["generation"] and newer["request"]==entry["request"]
                        and newer["binding"]==entry["binding"])
        newer = entry
        key = entry["previous"]
        count += 1
    r.check(count and newer["event"] in ("Begin","Baseline"))
    return dict(events=count,head=row["head"],generation=row["generation"],status=row["status"])


def challenge(row,scope):
    return dict(format="aevp-extension/v1",tenant=row["tenant"],generation=row["generation"],
                request=row["request"],inventory=row["inventory"],scope=scope,trial=row["head"])


def sign(account,scope,public,request,challenge_file,approved,expected,key_file,duration,out):
    body = repair.load(challenge_file)
    original = repair.load(request)
    r.fields(body,"format tenant generation request inventory scope trial")
    r.check(body["format"]=="aevp-extension/v1" and body["tenant"]==account
            and body["scope"]==scope==original["scope"] and original["tenant"]==account
            and original["format"]=="aevp-switch/v1" and body["inventory"]==original["inventory"]
            and body["generation"]==original["generation"] and re.fullmatch(r.SHA,body["trial"])
            and body["request"]==r.digest(original)==approved and r.digest(body)==expected)
    duration = int(duration)
    r.check(1800<=duration<=86400)
    key = serialization.load_pem_private_key(r.read(key_file,8192,True),password=None)
    r.check(isinstance(key,Ed25519PrivateKey) and key.public_key().public_bytes_raw()==public.public_bytes_raw())
    now = int(time.time())
    grant = dict(body=body,issued=now,expires=now+duration)
    repair.save(Path(out),dict(grant=grant,signature=key.sign(r.encode(grant)).hex()))


def authorize(row,scope,public,packet):
    grant = packet["grant"]
    public.verify(bytes.fromhex(packet["signature"]),r.encode(grant))
    r.fields(grant,"body issued expires")
    r.check(type(grant["issued"]) is type(grant["expires"]) is int
            and 1800<=grant["expires"]-grant["issued"]<=86400)
    r.check(grant["body"]==challenge(row,scope) and row["checked"]<=grant["issued"]<=time.time()
            <grant["expires"]<=grant["issued"]+86400)
