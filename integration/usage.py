"""Sign an observed allocation, propose zero usage, or countersign a zero-use release."""
from pathlib import Path
import json
import os
import re
import sys
import time
from cryptography.hazmat.primitives.serialization import load_pem_public_key,load_pem_private_key
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey,Ed25519PrivateKey

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"backend")]
from delivery import require, regular
from receipts import signed, digest, encode, check_signature
from src.evidence import unique
from probe import private
from site_events import AUTH


def read(path):
    return json.loads(regular(path,16384),object_pairs_hook=unique)


def create(action, observation, event, previous, approval, runner, key, output, anchor=None):
    private_key=load_pem_private_key(private(key),password=None)
    keys=[load_pem_public_key(regular(path,4096)) for path in (approval,runner)]
    require(isinstance(private_key,Ed25519PrivateKey) and all(isinstance(k,Ed25519PublicKey) for k in keys)
            and keys[0]!=keys[1] and keys[int(action!="approve")]==private_key.public_key())
    packet=read(event)
    current=check_signature(keys[int(packet["body"]["state"] not in AUTH)],packet)
    data=read(observation)
    if anchor is not None:
        require(action=="observe" and anchor==digest([digest(packet),data]))
    if action=="approve":
        body=check_signature(keys[1],data)
        require(body["released"] is True and body["format"]=="aevp-usage/v1"
                and body["event"]==digest(packet) and body["scope"]==current["scope"])
        result=dict(data,approval=signed(private_key,body)["signature"])
    else:
        fields={"captured","demand","workers","monthlyFen","evidence"}
        require(set(data)==fields or (action=="observe" and set(data)==fields|{"meter"}))
        if "meter" in data:
            from handoff import validate_meter
            validate_meter(data["meter"],current["scope"],data["captured"],data["demand"])
        prior=read(previous) if previous else None
        if prior:
            old=check_signature(keys[1],dict(body=prior["body"],signature=prior["signature"]))
            require(old["scope"]==current["scope"] and old["format"]=="aevp-usage/v1")
        body=dict(data,format="aevp-usage/v1",scope=current["scope"],event=digest(packet),
                  sequence=old["sequence"]+1 if prior else 1,previous=digest(prior) if prior else None,
                  released=action=="release")
        if action=="release":
            require(prior and old["released"] is False and old["event"]==digest(packet) and old["captured"]<=data["captured"])
        result=signed(private_key,body)
    require(type(body["captured"]) is int and 0<=time.time()-body["captured"]<900
            and body["captured"]>=current["issued"] and re.fullmatch("[a-f0-9]{64}",body["evidence"]))
    require(len(body["demand"])==6 and 1<=len(body["workers"])<=3)
    numbers=body["demand"]+body["workers"]+[body["monthlyFen"]]
    require(all(type(n) is int and n>=0 for n in numbers))
    if body["released"]:
        require(not any(numbers) and body["previous"] and current["state"] in ("Abandoned","Revoked","Completed"))
    require(Path(output).is_absolute() and Path(output).parent.resolve(strict=True)==Path(output).parent)
    with os.fdopen(os.open(output,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as f:
        f.write(encode(result))
    print(digest(result))


if __name__=="__main__":
    try:
        create(*sys.argv[1:])
    except Exception:
        sys.exit("Usage signing rejected")
