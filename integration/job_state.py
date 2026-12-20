"""Isolated job handoff rehearsal. Execute only pinned offline checks."""
from base64 import b64decode,b64encode
from contextlib import closing,contextmanager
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
from pilot_artifacts import move,project,private_dir,needed
from job_contract import checked_state,extends,inputs
from onsite import read,store
from pilot_output import outputs,image_lock,installation
from pilot_proof import validate as check_proof


def decision(binding,job,prior,grant,capacity):
    return dict(binding,action="approve-node/v4",job=job,previous=prior,grant=grant,capacity=capacity)


def check_step(job):
    if job["variables"].get("worker_client_action"):
        return job["variables"]["worker_client_action"]
    if job["playbook"].endswith("/12-capa-machinedeployment.yml") or job["variables"].get("apsara_from")=="12":
        return "register"
    return "network"


def rehearse(archive,job,values,state,root):
    import subprocess
    import tempfile
    from delivery import LIMIT
    from restore_project import restore as unpack
    fields=("aevp_mode cloud_platform worker_system_disk_size mirror_enabled zone zone2 zone3 enable_jump_host "
            "existing_vpc_id existing_vswitch_id apsara_peer_operator_vpc_id aevp_network worker_zone_count "
            "replicas_per_zone aevp_worker_peak worker_namespace aevp_installer_sha").split()
    data={k:values[k] for k in fields}
    step=check_step(job)
    data["pilot_step"]=step
    if step!="network":
        data.update(pipeline_state={"ownership":state["ownership"]},worker_confirm_cluster=state["ownership"]["cluster_id"],
                    worker_token_file=str(root/"handoff/worker_token"))
    with tempfile.TemporaryDirectory(dir=root) as temp:
        projects=Path(temp)/"projects"
        pins=unpack(regular(archive,LIMIT),projects)
        require(data["aevp_installer_sha"]==pins["alibaba-openshift"] and data["aevp_mode"]=="ReviewOnly")
        cwd=projects/"alibaba-openshift/ansible"
        config=Path(temp)/"ansible.cfg"
        config.write_text("[defaults]\n")
        env=dict(PATH=os.environ["PATH"],HOME=temp,ANSIBLE_CONFIG=str(config),ANSIBLE_NOCOLOR="1",
                 GIT_CONFIG_NOSYSTEM="1",GIT_CONFIG_GLOBAL=os.devnull)
        for play in (["platform-versions"] if job["playbook"].endswith("/platform-versions.yml") else [])+["platform-pilot"]:
            subprocess.run([str(Path(sys.executable).with_name("ansible-playbook")),"-c","local","-i","local,",
                            "playbooks/"+play+".yml","-e",encode(data).decode()],cwd=cwd,env=env,
                           check=True,capture_output=True,timeout=90)


def record(archive,job,scope,values,state,prior,capacity,grant,seal):
    """Record immutable invocation metadata only. No shell, subprocess or extraction."""
    import io
    import tarfile
    from hashlib import sha256
    from delivery import LIMIT,INDEX,fingerprint
    require(scope["executor"]=="Local" and values["aevp_mode"]=="ReviewOnly")
    raw=regular(archive,LIMIT)
    require(fingerprint(raw)==json.loads(INDEX.read_bytes()))
    inputs(job,state)
    with tarfile.open(fileobj=io.BytesIO(raw),mode="r:") as bundle:
        name="alibaba-openshift/"+job["playbook"]
        source=sha256(bundle.extractfile(name).read()).hexdigest()
    return dict(format="aevp-local/v2",offlineCheck=check_step(job),subject=digest(scope),node=job["identifier"],stage=job["stage"],
                seal=seal,grant=grant,previous=prior,capacity=capacity,playbook=source,state=digest(state),
                argv=["ansible-playbook","-i","ansible/inventory.yml",job["playbook"],"-e",encode(job["variables"]).decode()],
                live=False,launch=False,verdict="NOT_TESTED")


def restore(root,files):
    require(root.is_absolute() and root.resolve(strict=True)==root and root.is_dir() and not any(root.iterdir())
            and root.stat().st_uid==os.getuid() and root.stat().st_mode & 0o777==0o700)
    (root/"ansible").mkdir(mode=0o700)
    (root/"ansible/group_vars").mkdir(mode=0o700)
    for name,data in files.items():
        with os.fdopen(os.open(root/"ansible"/name,os.O_WRONLY|os.O_EXCL|os.O_CREAT,0o600),"wb") as stream:
            stream.write(data)


@contextmanager
def pending_objects():
    # Only remove the random paths created by this failed checkpoint, never prior refs.
    created=[]
    try:
        yield created
    except Exception:
        for path in created:
            path.unlink(missing_ok=True)
        raise


def run(args,mode,seal,expiry,current,folder,cipher_key,key,workspace,node,capacity,approval,expected,archive,agent):
    history=[]
    scope,values,event=verify(*args,history=history)
    receipt=verify_deployment(*args[:5],return_receipt=True)
    require(scope["receipt"]==digest(receipt))
    target,=[t for t in receipt["handoff"] if t["name"]==scope["name"]]
    graph=compile_nodes(target)
    jobs=[n for n in graph if n["kind"]=="job"]
    subject=digest(scope)
    audit=mode=="audit-job"
    reviewer=load_pem_public_key(regular(args[8],4096))
    def bound(freeze):
        return dict(format="aevp-job/v4",subject=subject,config=args[7],seal=freeze,tasks=digest(graph))
    def guard():
        if audit:
            require(private(current).decode().strip()==args[-1])
            return
        require(event["state"] in ("Authorized","Running","Renewed") and time.time()<int(expiry)<=event["expires"]
                and private(current).decode().strip()==args[-1])
    guard()
    runner=load_pem_public_key(regular(args[9],4096))
    if mode=="approve-job":
        job,=[j for j in jobs if j["identifier"]==node and j["stage"]==event["completed"]]
        require(expected=="initial" or re.fullmatch("[0-9a-f]{64}",expected))
        body=decision(bound(seal),job,None if expected=="initial" else expected,args[-1],capacity)
        packet=signed(load_pem_private_key(private(key),None),body)
        check_signature(reviewer,packet)
        guard()
        store(approval,packet)
        return dict(approved=node,stage=job["stage"],launch=False,verdict="NOT_TESTED")
    raw_key=b64decode(private(cipher_key).strip(),validate=True)
    require(len(raw_key)==32)
    cipher=AESGCM(raw_key)
    with closing(ledger(folder,audit)) as db,pending_objects() as created,db:
        if audit:
            db.execute("BEGIN")
        hold=db.execute("SELECT rowdata FROM holds WHERE subject=? AND released IS NULL",(subject,)).fetchone()
        require(hold)
        row=json.loads(hold[0])
        if audit:
            seal=row["seal"]
        binding=bound(seal)
        require(row["seal"]==seal and row["tasks"]==binding["tasks"])
        anchors={digest(p):p["body"] for p in history}
        prior=None
        state={}
        index=0
        boundaries=[]
        token_expiry=0
        account=None
        for slot,raw in db.execute("SELECT ordinal,packet FROM checkpoints WHERE subject=? ORDER BY ordinal",(subject,)):
            packet=json.loads(raw)
            body=check_signature(runner,packet)
            context=dict(binding,ordinal=index,node=jobs[index]["identifier"],previous=prior,grant=body["grant"])
            require(index==slot and body["context"]==context and anchors[body["grant"]]["completed"]==jobs[index]["stage"])
            original=body["decision"]
            claim=check_signature(reviewer,original)
            first=anchors[claim["grant"]]["sequence"]
            last=anchors[body["grant"]]["sequence"]
            require(anchors[claim["grant"]]["completed"]==jobs[index]["stage"]
                    and first<=last and all(p["body"]["state"]=="Renewed" for p in history[first:last])
                    and body["approval"]==digest(original) and
                    claim==decision(binding,jobs[index],prior,claim["grant"],claim["capacity"]))
            if jobs[index]["variables"].get("worker_client_action")=="create":
                token_expiry=body["worker"]["expires"]
                account=body["worker"]["serviceAccount"]
            blob=b64decode(body["data"],validate=True)
            restored=checked_state(cipher.decrypt(blob[:12],blob[12:],encode(context)),values)
            extends(state,restored)
            state=restored
            prior=digest(packet)
            index+=1
            if index==len(jobs) or jobs[index]["stage"]!=jobs[index-1]["stage"]:
                boundaries.append(prior)
        reported=[p["body"]["evidence"] for p in history if p["body"]["state"]=="Running"]
        lease=db.execute("SELECT ordinal,grant_id,workspace FROM leases WHERE subject=?",(subject,)).fetchone()
        job=jobs[index] if index<len(jobs) else None
        aligned=bool(job and job["stage"]==event["completed"])
        summary=dict(completed=event["completed"],nextNode=job["identifier"] if job else None,checkpoint=prior,
                     aligned=aligned,outstanding=bool(lease),verdict="NOT_TESTED",launch=False)
        if lease:
            require(job and lease[0]==index and lease[1] in anchors
                    and anchors[lease[1]]["completed"]==job["stage"])
            summary["retryEvidence"]=digest(["retry",lease[1],summary["nextNode"],prior])
        guard()
        if mode=="recover" or audit:
            return summary
        require(digest(row)==capacity and row["grant"]==args[-1] and time.time()<row["expires"]
                and reported==boundaries[:len(reported)] and len(reported)==event["completed"])
        if mode=="prove-jobs":
            require(len(boundaries)==6 and not job and not lease and event["completed"]==5
                    and not db.execute("SELECT 1 FROM job_bindings WHERE subject=?",(subject,)).fetchone())
            parts=receipt["gate"]["reports"]["payload"]["summary"][scope["domain"]]["components"]
            own=state["ownership"]
            body=dict(format="aevp-checkpoints/v1",subject=subject,config=args[7],grant=args[-1],
                      tasks=digest(graph),seal=seal,boundaries=boundaries,jobs=len(jobs),
                      cluster=digest(own["cluster_id"]),serviceAccount=account,workers=sorted(digest(i) for i in own["capa"]["workers"].values()),
                      installation=installation(image_lock(archive),scope["domain"],state,parts,values["ccm_enabled"]),
                      components=parts,authority=row["authority"],issued=int(time.time()),verdict="NOT_TESTED")
            proof=signed(load_pem_private_key(private(key),None),body)
            check_proof(proof,target,scope,args[7],args[-1],runner)
            guard()
            require(time.time()<row["expires"])
            store(approval,proof)
            return dict(summary,proof=digest(proof),jobs=index)
        require(aligned and node==job["identifier"])
        if check_step(job)=="register":
            require(token_expiry-time.time()>values["worker_warn_before_seconds"])
        root=Path(workspace)
        files={name:regular(Path(args[6])/name,65536) for name in ("inventory.yml","group_vars/all.yml")}
        # Recheck the two bytestrings we will actually transfer against the frozen configuration.
        import hashlib
        require(digest([scope,hashlib.sha256(files["inventory.yml"]).hexdigest(),
                        yaml.load(files["group_vars/all.yml"],Loader=StrictLoader)])==args[7])
        inputs(job,state)
        if mode=="restore-job":
            authorized=read(approval)
            require(check_signature(reviewer,authorized)==decision(binding,job,prior,args[-1],capacity))
            if scope["executor"]=="Local" and index==0:
                from agent_report import validate
                review=validate(read(agent),history[-1],runner)
                require(review["pricing"]["capacity"]==capacity and review["seal"]==seal)
            if lease:
                require(lease[0]==index and lease[1]!=args[-1] and event["state"]=="Authorized" and event["sequence"]>1
                        and event["evidence"]==digest(["retry",lease[1],node,prior]))
            files["state.yml"]=encode(state)
            restore(root,files)
            move(root,folder,binding,raw_key,state,True,needed(job))
            summary.update(outstanding=True,retryEvidence=digest(["retry",args[-1],node,prior]))
            db.execute("INSERT OR REPLACE INTO leases VALUES(?,?,?,?)",(subject,index,args[-1],str(root)))
            db.execute("INSERT OR REPLACE INTO job_bindings VALUES(?,?,?,?)",
                       (subject,index,capacity,digest(authorized)))
        else:
            require(mode in ("local-record","checkpoint") and lease and lease[0]==index and lease[2]==str(root))
            bound_capacity,approval_id=db.execute(
                "SELECT capacity,approval FROM job_bindings WHERE subject=? AND ordinal=?",(subject,index)).fetchone()
            original=read(approval)
            require(digest(original)==approval_id and check_signature(reviewer,original)==
                    decision(binding,job,prior,lease[1],bound_capacity))
            # Same workspace can finish an in-flight node after uninterrupted reviewer renewals.
            start=anchors[lease[1]]["sequence"]
            require(all(p["body"]["state"]=="Renewed" for p in history[start:]))
            require(all(regular(root/"ansible"/name,65536)==data for name,data in files.items()))
            private_dir(root)
            private_dir(root/"ansible")
            raw=regular(root/"ansible/state.yml",65536)
            new=checked_state(encode(project(yaml.load(raw,Loader=StrictLoader),values,root,state,job)),values) if mode=="checkpoint" else checked_state(raw,values)
            require(all(new.get(k)==state.get(k) for k in ("artifacts","objects")))
            extends(state,new)
            trace=None
            if scope["executor"]=="Local":
                trace=record(archive,job,scope,values,state,prior,bound_capacity,lease[1],seal)
                path=root/"record.json"
                if mode=="local-record":
                    require(state==new and lease[1]==args[-1] and capacity==bound_capacity)
                    rehearse(archive,job,values,state,root)
                    packet=signed(load_pem_private_key(private(key),None),trace)
                    check_signature(runner,packet)
                    guard()
                    require(time.time()<row["expires"])
                    store(path,packet)
                    return dict(summary,record=digest(packet),stage=job["stage"])
                require(check_signature(runner,read(path))==trace)
            require(mode=="checkpoint")
            move(root,folder,binding,raw_key,new,False,needed(job),created)
            checked_state(encode(new),values)
            status=outputs(job,state,new,values,root,anchors[lease[1]]["issued"])
            context=dict(binding,ordinal=index,node=node,previous=prior,grant=args[-1])
            nonce=os.urandom(12)
            data=b64encode(nonce+cipher.encrypt(nonce,encode(new),encode(context))).decode()
            signer=load_pem_private_key(private(key),None)
            packet=signed(signer,dict(context=context,data=data,grant=args[-1],decision=original,worker=status,approval=approval_id,record=digest(trace) if trace else None))
            check_signature(runner,packet)
            db.execute("INSERT INTO checkpoints VALUES(?,?,?)",(subject,index,encode(packet).decode()))
            db.execute("DELETE FROM leases WHERE subject=?",(subject,))
            db.execute("DELETE FROM job_bindings WHERE subject=?",(subject,))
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
