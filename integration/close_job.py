"""Close a fenced terminal job without releasing capacity or resetting its history."""
from contextlib import closing
import json
import re
import sys
import time

from cryptography.hazmat.primitives.serialization import load_pem_private_key,load_pem_public_key
from field import verify
from field_capacity import ledger
from delivery import regular,require
from probe import private
from onsite import read,store
from receipts import digest,encode,signed,check_signature


def close(args,mode,folder,anchor,evidence,key,draft,approval):
    history=[]
    scope,_,event=verify(*args,history=history)
    subject=digest(scope)
    require(event["state"] in ("Abandoned","Completed","Revoked") and re.fullmatch("[a-f0-9]{64}",evidence))
    runner=load_pem_public_key(regular(args[9],4096))
    reviewer=load_pem_public_key(regular(args[8],4096))
    def guard():
        require(private(anchor).decode().strip()==args[-1])
    guard()
    base=dict(format="aevp-fenced-job/v1",subject=subject,event=args[-1],evidence=evidence)
    now=int(time.time())
    def sign(data,public,path):
        packet=signed(load_pem_private_key(private(key),None),data)
        check_signature(public,packet)
        guard()
        store(path,packet)
    def snapshot(db):
        lease=db.execute("SELECT ordinal,grant_id,workspace FROM leases WHERE subject=?",(subject,)).fetchone()
        bound=db.execute("SELECT ordinal,capacity,approval FROM job_bindings WHERE subject=?",(subject,)).fetchone()
        hold,=db.execute("SELECT rowdata FROM holds WHERE subject=? AND released IS NULL",(subject,)).fetchone()
        checkpoints=list(db.execute("SELECT ordinal,packet FROM checkpoints WHERE subject=? ORDER BY ordinal",(subject,)))
        require(lease and bound and lease[0]==bound[0]==len(checkpoints) and lease[1] in {digest(p) for p in history[:-1]})
        return digest([lease,bound,hold,checkpoints])
    result=dict(leaseClosed=False,capacityReleased=False,launch=False,verdict="NOT_TESTED")
    if mode=="reconcile-job":
        with closing(ledger(folder,True)) as db:
            db.execute("BEGIN")
            sign(dict(base,issued=now,snapshot=snapshot(db)),runner,draft)
        return result
    packet=read(draft)
    data=check_signature(runner,packet)
    require(data==dict(base,issued=data["issued"],snapshot=data["snapshot"]) and
            re.fullmatch("[a-f0-9]{64}",data["snapshot"]) and type(data["issued"]) is int)
    decision=dict(base,draft=digest(packet))
    if mode=="approve-close":
        require(0<=now-data["issued"]<900)
        sign(decision,reviewer,approval)
        return result
    review=read(approval)
    require(mode=="close-job" and check_signature(reviewer,review)==decision)
    proof=encode([packet,review]).decode()
    with closing(ledger(folder)) as db,db:
        db.execute("CREATE TABLE IF NOT EXISTS closures(subject TEXT PRIMARY KEY,proof TEXT NOT NULL)")
        old=db.execute("SELECT proof FROM closures WHERE subject=?",(subject,)).fetchone()
        guard()
        if old:
            require(old==(proof,))
        else:
            require(0<=time.time()-data["issued"]<900 and snapshot(db)==data["snapshot"])
            db.execute("INSERT INTO closures VALUES(?,?)",(subject,proof))
            db.execute("DELETE FROM leases WHERE subject=?",(subject,))
            db.execute("DELETE FROM job_bindings WHERE subject=?",(subject,))
        guard()
    return dict(result,leaseClosed=True,replayed=bool(old))


if __name__=="__main__":
    try:
        print(json.dumps(close(sys.argv[1:13],*sys.argv[13:])))
    except Exception:
        sys.exit("Terminal event, fencing proof or outstanding lease rejected")
