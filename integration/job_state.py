"""Isolated job handoff rehearsal. Never execute the reconstructed project."""
from base64 import b64decode,b64encode
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sys
import time

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.serialization import load_pem_private_key,load_pem_public_key
import yaml

from field import verify,verify_deployment
from field_capacity import ledger
from delivery import regular,require
from probe import private
from receipts import digest,encode,signed,check_signature
from site_package import StrictLoader
from task_graph import compile_nodes


def checked_state(raw):
    state=yaml.load(raw,Loader=StrictLoader)
    allowed={"cluster_id","infra_env_id","ecs_image_id","ros_stack_id","mirror_stack_id","cluster_stack_id",
             "worker_sg","mirror_node_ram_role","jump_host_ip","mirror_private_ip"}
    require(isinstance(state,dict) and set(state)<=allowed and
            all(isinstance(x,str) and re.fullmatch("[A-Za-z0-9._:-]{1,160}",x) for x in state.values()))
    return state


def restore(root,files):
    require(root.is_absolute() and root.resolve(strict=True)==root and root.is_dir() and not any(root.iterdir())
            and root.stat().st_uid==os.getuid() and root.stat().st_mode & 0o777==0o700)
    (root/"ansible").mkdir(mode=0o700)
    (root/"ansible/group_vars").mkdir(mode=0o700)
    for name,data in files.items():
        with os.fdopen(os.open(root/"ansible"/name,os.O_WRONLY|os.O_EXCL|os.O_CREAT,0o600),"wb") as stream:
            stream.write(data)


def run(args,mode,seal,expiry,current,folder,cipher_key,key,workspace,node,capacity):
    history=[]
    scope,_,event=verify(*args,history=history)
    receipt=verify_deployment(*args[:5],return_receipt=True)
    require(scope["receipt"]==digest(receipt))
    target,=[t for t in receipt["handoff"] if t["name"]==scope["name"]]
    jobs=[n for n in compile_nodes(target) if n["kind"]=="job"]
    subject=digest(scope)
    binding=dict(format="aevp-job/v1",subject=subject,config=args[7],seal=seal,tasks=digest(jobs))
    def guard():
        require(event["state"] in ("Authorized","Running","Renewed") and time.time()<int(expiry)<=event["expires"]
                and private(current).decode().strip()==args[-1])
    guard()
    runner=load_pem_public_key(regular(args[9],4096))
    raw_key=b64decode(private(cipher_key).strip(),validate=True)
    require(len(raw_key)==32)
    cipher=AESGCM(raw_key)
    with closing(ledger(folder)) as db,db:
        db.execute("CREATE TABLE IF NOT EXISTS checkpoints(subject TEXT,ordinal INTEGER,packet TEXT,PRIMARY KEY(subject,ordinal))")
        db.execute("CREATE TABLE IF NOT EXISTS leases(subject TEXT PRIMARY KEY,ordinal INTEGER,grant_id TEXT,workspace TEXT)")
        hold=db.execute("SELECT rowdata FROM holds WHERE subject=? AND released IS NULL",(subject,)).fetchone()
        require(hold)
        row=json.loads(hold[0])
        require(row["seal"]==seal)
        anchors={digest(p):p["body"] for p in history}
        prior=None
        state={}
        index=0
        for slot,raw in db.execute("SELECT ordinal,packet FROM checkpoints WHERE subject=? ORDER BY ordinal",(subject,)):
            packet=json.loads(raw)
            body=check_signature(runner,packet)
            context=dict(binding,ordinal=index,node=jobs[index]["identifier"],previous=prior,grant=body["grant"])
            require(index==slot and body["context"]==context and anchors[body["grant"]]["completed"]==jobs[index]["stage"])
            blob=b64decode(body["data"],validate=True)
            state=checked_state(cipher.decrypt(blob[:12],blob[12:],encode(context)))
            prior=digest(packet)
            index+=1
        lease=db.execute("SELECT ordinal,grant_id,workspace FROM leases WHERE subject=?",(subject,)).fetchone()
        job=jobs[index] if index<len(jobs) else None
        aligned=bool(job and job["stage"]==event["completed"])
        summary=dict(completed=event["completed"],nextNode=job["identifier"] if job else None,checkpoint=prior,
                     aligned=aligned,outstanding=bool(lease),verdict="NOT_TESTED",launch=False)
        if lease:
            summary["retryEvidence"]=digest(["retry",lease[1],summary["nextNode"],prior])
        guard()
        if mode=="recover":
            return summary
        require(aligned and node==job["identifier"] and digest(row)==capacity and row["grant"]==args[-1]
                and time.time()<row["expires"])
        root=Path(workspace)
        files={name:regular(Path(args[6])/name,65536) for name in ("inventory.yml","group_vars/all.yml")}
        # Recheck the two bytestrings we will actually transfer against the frozen configuration.
        import hashlib
        require(digest([scope,hashlib.sha256(files["inventory.yml"]).hexdigest(),
                        yaml.load(files["group_vars/all.yml"],Loader=StrictLoader)])==args[7])
        if mode=="restore-job":
            if lease:
                require(lease[0]==index and lease[1]!=args[-1] and event["state"]=="Authorized" and event["sequence"]>1
                        and event["evidence"]==digest(["retry",lease[1],node,prior]))
            files["state.yml"]=encode(state)
            restore(root,files)
            summary.update(outstanding=True,retryEvidence=digest(["retry",args[-1],node,prior]))
            db.execute("INSERT OR REPLACE INTO leases VALUES(?,?,?,?)",(subject,index,args[-1],str(root)))
        else:
            require(mode=="checkpoint" and lease and lease[0]==index and lease[2]==str(root))
            # Same workspace can finish an in-flight node after uninterrupted reviewer renewals.
            start=anchors[lease[1]]["sequence"]
            require(all(p["body"]["state"]=="Renewed" for p in history[start:]))
            require(all(regular(root/"ansible"/name,65536)==data for name,data in files.items()))
            new=checked_state(regular(root/"ansible/state.yml",65536))
            require(state.keys()<=new.keys())
            context=dict(binding,ordinal=index,node=node,previous=prior,grant=args[-1])
            nonce=os.urandom(12)
            data=b64encode(nonce+cipher.encrypt(nonce,encode(new),encode(context))).decode()
            signer=load_pem_private_key(private(key),None)
            packet=signed(signer,dict(context=context,data=data,grant=args[-1]))
            check_signature(runner,packet)
            db.execute("INSERT INTO checkpoints VALUES(?,?,?)",(subject,index,encode(packet).decode()))
            db.execute("DELETE FROM leases WHERE subject=?",(subject,))
            summary.pop("retryEvidence",None)
            following=jobs[index+1] if index+1<len(jobs) else None
            summary.update(checkpoint=digest(packet),outstanding=False,nextNode=following["identifier"] if following else None,
                           aligned=bool(following and following["stage"]==event["completed"]))
        guard()
        require(time.time()<row["expires"])
        return summary


if __name__=="__main__":
    try:
        print(json.dumps(run(sys.argv[1:13],*sys.argv[13:])))
    except Exception:
        sys.exit("Job state, current authorization or predecessor rejected")
