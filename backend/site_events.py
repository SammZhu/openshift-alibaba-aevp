"""Append-only observations of a separate site. No remote dispatch or automatic retry."""
import os
import re
import time

from cryptography.hazmat.primitives.serialization import load_pem_public_key
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from psycopg.types.json import Jsonb

from delivery import regular
from handoff import scope
from receipts import check_signature, digest, require
from repository import Conflict

AUTH = ("Authorized","Renewed","Revoked")
ACTIVE = ("Authorized","Running","Renewed")
TERMINAL = ("Revoked","Completed","Abandoned")


def keys(portal):
    keys = tuple(load_pem_public_key(regular(os.environ["AEVP_SITE_"+role+"_TRUST"],4096))
                 for role in ("APPROVAL","RUNNER"))
    require(all(isinstance(k,Ed25519PublicKey) for k in keys))
    require(len({k.public_bytes_raw() for k in (*keys,portal)})==3)
    return keys


def validate(packet, previous, expected, trust, now):
    event = packet["body"]
    require(type(event) is dict and event.keys()=={"format","scope","sequence","previous","state","completed","issued","expires","config","evidence"})
    state = event["state"]
    check_signature(trust[int(state not in AUTH)],packet)
    require(type(event["state"]) is str and event["format"]=="aevp-site/v1" and digest(event["scope"])==digest(expected))
    prev = previous["body"] if previous else None
    old,done = (prev["state"],prev["completed"]) if prev else ("Pending",0)
    require(type(event["sequence"]) is int and event["sequence"]==(prev["sequence"]+1 if prev else 1))
    require(event["previous"]==(digest(previous) if prev else None))
    require(all(re.fullmatch("[a-f0-9]{64}",event[k]) for k in ("config","evidence")))
    require(not prev or event["config"]==prev["config"])
    issued,expires = event["issued"],event["expires"]
    require(type(issued) is int and type(expires) is int and (prev["issued"] if prev else 0)<=issued<=now)
    require(type(event["completed"]) is int and old not in TERMINAL)
    require(0<=event["completed"]<=6)
    if state=="Authorized":
        require(old in ("Pending","Reconciled") and issued < expires <= issued+3600)
    elif state=="Renewed":
        require(old in ACTIVE and prev["issued"]<issued<prev["expires"]<expires<=issued+3600)
    else:
        require(prev and expires==prev["expires"])
        if state=="Revoked":
            pass
        elif state in ("Reconciled","Abandoned"):
            require(old in ("Failed","Unknown"))
        else:
            require(old in ACTIVE)
            if state in ("Running","Completed"):
                require(issued<expires)
                done += 1
                require(state==("Completed" if done==6 else "Running"))
            else:
                require(state in ("Failed","Unknown"))
    require(event["completed"]==done)
    return event


def history(db, receipt, target, trust):
    expected = scope(receipt,target)
    previous = None
    for packet, in db.execute("""SELECT envelope FROM site_events
        WHERE execution=%s AND attempt=%s AND target=%s ORDER BY sequence""",
        (receipt["execution"],receipt["attempt"],target["name"])):
        validate(packet,previous,expected,trust,time.time())
        previous = packet
    return previous


def ingest(db, space, packet, actor, approval):
    try:
        event = packet["body"]
        require(type(event) is dict)
        wanted = event["scope"]
        require(type(wanted) is dict and (event["state"] in AUTH)==approval and wanted["account"]==space.account)
        require(type(wanted["attempt"]) is int and 0<wanted["attempt"]<2**31 and
                re.fullmatch("[a-f0-9]{24}",wanted["execution"]))
        row = db.execute("""SELECT receipt,proof FROM installation_attempts
                         WHERE execution=%s AND attempt=%s FOR UPDATE""",
                         (wanted["execution"],wanted["attempt"])).fetchone()
        require(row and row[1])
        public = space.signer.public_key()
        receipt = check_signature(public,dict(body=row[0],signature=row[1]))
        require(receipt["outcome"]=="Succeeded" and receipt["mode"]=="Simulation")
        require(actor == (receipt["reviewer"] if approval else receipt["actor"]))
        target, = [t for t in receipt["handoff"] if t["name"]==wanted["name"]]
        trust = keys(public)
        previous = history(db,receipt,target,trust)
        now = time.time()
        validate(packet,previous,scope(receipt,target),trust,now)
        if event["state"] in ACTIVE+("Completed",):
            require(now < event["expires"])
            if event["state"]=="Renewed":
                require(now < previous["body"]["expires"])
        db.execute("INSERT INTO site_events(execution,attempt,target,sequence,envelope,imported_by) VALUES (%s,%s,%s,%s,%s,%s)",
                   (wanted["execution"],wanted["attempt"],target["name"],event["sequence"],Jsonb(packet),actor))
    except (KeyError,ValueError,TypeError,OSError,OverflowError) as exc:
        raise Conflict() from exc


def view(db, space, entries):
    try:
        trust = keys(space.signer.public_key())
    except Exception:
        trust = None
    rows = []
    for entry in entries:
        receipt = entry["receipt"]
        if not entry["proof"] or receipt["outcome"]!="Succeeded":
            continue
        for target in receipt.get("handoff",[]):
            row = dict(scope=scope(receipt,target),state="Pending",completed=0,sequence=0,previous=None)
            try:
                require(trust)
                check_signature(space.signer.public_key(),dict(body=receipt,signature=entry["proof"]))
                last = history(db,receipt,target,trust)
                if last:
                    event = last["body"]
                    row.update(event, latestDigest=digest(last))
                    if event["state"] in ACTIVE and time.time()>=event["expires"]:
                        row["state"]="Expired"
            except Exception:
                row["state"]="Unverified"
            rows.append(row)
    return dict(trusted=bool(trust),targets=rows,live=False)
