"""Bind the upstream regression, read-only health and independent measurements."""
from hashlib import sha256
import json
from pathlib import Path
import re
import time
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from field import verify,verify_deployment
from delivery import LOCK,require,regular
from field_review import CHECKS
from receipts import digest,encode,check_signature
from pilot_proof import validate
from pilot_output import timestamp
from onsite import store,read
from probe import private


def context(args,proof_path):
    history=[]
    scope,v,event=verify(*args,history=history)
    completed=event["state"]=="Completed"
    anchor=history[-2] if completed else history[-1]
    phase=anchor["body"]
    require(phase["state"] in ("Running","Renewed") and phase["completed"]==5
            and (completed or (time.time()<phase["expires"] and event["completed"]==5)))
    receipt=verify_deployment(*args[:5],return_receipt=True)
    require(digest(receipt)==scope["receipt"])
    target,=[x for x in receipt["handoff"] if x["name"]==scope["name"]]
    packet=read(proof_path)
    proof=validate(packet,target,scope,args[7],digest(anchor),load_pem_public_key(regular(args[9],4096)))
    require(proof["components"]==receipt["gate"]["reports"]["payload"]["summary"][scope["domain"]]["components"]
            and proof["boundaries"][:5]==[p["body"]["evidence"] for p in history if p["body"]["state"]=="Running"]
            and phase["issued"]<=proof["issued"]<=time.time()
            and (not completed or proof["issued"]<=event["issued"]))
    return scope,v,event,packet,proof


def inspect_regression(report,proof,v):
    pins=json.loads(LOCK.read_bytes())
    require(report["mode"]=="live" and report["passed"] is True and report["failed_task"]==""
            and re.fullmatch("ali-reg-[a-z]{12}",report["run"]) and report["platform"]==v["cloud_platform"]
            and report["installer"]==pins["source"] and report["ocp"]==v["openshift_version"]
            and digest(report["cluster"])==proof["cluster"] and report["fingerprint"]==proof["installation"])
    for k in ("capa","csi"):
        pin=pins[k]
        require(report["images"][k]==dict(tag=pin["tag"],sha=pin["commit"],published=pin["image"],
                                         digest=proof["components"][k]))
    worker=report["checks"]["worker"]
    storage=report["checks"]["storage"]
    require(worker["scale"]=="0-1-0" and worker["source_unchanged"] is True and worker["reserved_tag_rejected"] is True
            and worker["ecs_removed"] is True and report["worker_ecs"]==worker["ecs"]
            and report["worker_machine_uid"]==worker["infra_uid"] and re.fullmatch("i-[a-zA-Z0-9-]+",worker["ecs"])
            and digest(worker["ecs"]) not in proof["workers"])
    volumes=storage["volumes"]
    require(type(volumes) is list and len(set(volumes))==len(volumes)==2
            and all(type(x) is str and x.strip() for x in volumes+[storage["snapshot_content"],storage["driver_uid"],
                    worker["node"],worker["infra_uid"],report["worker_pool_uid"]])
            and all(storage[k] is True for k in ("point_in_time","disable_blocked","uninstall_guard_rejected","recovered")))
    return timestamp(report["utc"])


def projections(proof,v,report,health,signed_measurements,auditor,end):
    require(isinstance(auditor,Ed25519PublicKey) and digest(auditor.public_bytes_raw().hex())==proof["authority"])
    facts=check_signature(auditor,signed_measurements)
    require(set(facts)==set("format proof health regression captured dns ingress identity foreignBefore foreignAfter "
                            "sourceChecksum restoredChecksum changedChecksum billing inventory residuals monthlyFen".split())
            and facts["format"]=="aevp-measurements/v1" and facts["proof"]==digest(proof)
            and facts["health"]==digest(health) and facts["regression"]==digest(report))
    start=proof["issued"]
    observed=facts["captured"]
    require(type(observed) is int and start<=inspect_regression(report,proof,v)<=observed<=end
            and type(health["captured"]) is int and start<=health["captured"]<=observed
            and observed-min(health["captured"],timestamp(report["utc"]))<900)
    require(health["proof"]==digest(proof) and health["cluster"]==proof["cluster"] and health["ready"] is True
            and health["version"]==v["openshift_version"] and health["account"]==proof["serviceAccount"]
            and health["masters"]==3 and health["workers"]==len(proof["workers"])
            and type(health["operators"]) is int and health["operators"]>=8)
    require(all(facts[k] is True for k in ("dns","ingress","identity"))
            and all(re.fullmatch("[a-f0-9]{64}",facts[k]) for k in ("foreignBefore","foreignAfter","sourceChecksum",
                    "restoredChecksum","changedChecksum","billing","inventory"))
            and facts["foreignBefore"]==facts["foreignAfter"]
            and facts["sourceChecksum"]==facts["restoredChecksum"]!=facts["changedChecksum"]
            and facts["residuals"]==[] and type(facts["monthlyFen"]) is int and facts["monthlyFen"]>=0)
    return {k:encode(dict(check=k,proof=digest(proof),measurements=digest(signed_measurements),
                     observed=observed,regression=digest(report),health=digest(health))) for k in CHECKS[:-1]}


def measure(args,proof_path,sources,authority,current,key_path,inputs):
    from receipts import signed
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    _,v,event,_,proof=context(args,proof_path)
    raw=Path(sources)
    report,health=[read(raw/name,8*1024*1024) for name in ("regression.json","health.json")]
    data=read(inputs)
    body=dict(**data,format="aevp-measurements/v1",proof=digest(proof),health=digest(health),regression=digest(report))
    key=load_pem_private_key(private(key_path),password=None)
    packet=signed(key,body)
    now=time.time()
    projections(proof,v,report,health,packet,load_pem_public_key(regular(authority,4096)),now)
    require(event["state"]!="Completed" and now<event["expires"] and now-body["captured"]<900
            and private(current).decode().strip()==args[-1])
    store(raw/"measurements.json",packet)
    return dict(measurements=digest(packet),proof=digest(proof),verdict="NOT_TESTED")


def materials(args,folder,proof_path,sources,authority,generate=False):
    scope,v,event,packet,proof=context(args,proof_path)
    raw=Path(sources)
    dest=Path(folder)
    require(raw!=dest)
    report,health,facts=[read(raw/name,8*1024*1024) for name in ("regression.json","health.json","measurements.json")]
    end=event["issued"] if event["state"]=="Completed" else time.time()
    projected=projections(proof,v,report,health,facts,load_pem_public_key(regular(authority,4096)),end)
    if event["state"]!="Completed":
        require(end-facts["body"]["captured"]<900)
    if generate:
        require(event["state"]!="Completed" and dest.is_absolute() and dest.resolve()==dest)
        dest.mkdir(mode=0o700)
    checks={}
    for name,data in projected.items():
        record=dict(subject=digest(scope),config=args[7],check=name,result="Passed",
                    observed=facts["body"]["captured"],sha256=sha256(data).hexdigest())
        base=dest/name
        if generate:
            store(base.with_suffix(".evidence"),json.loads(data))
            store(base.with_suffix(".json"),record)
        require(regular(base.with_suffix(".evidence"),16384)==data and regular(base.with_suffix(".json"),16384)==encode(record))
        checks[name]=digest(record)
    return scope,event,packet,checks


def health(args,proof_path,profile,current,sources):
    from cluster_health import collect
    _,v,event,_,proof=context(args,proof_path)
    def guard():
        require(event["state"]!="Completed" and int(time.time())<event["expires"]
                and private(current).decode().strip()==args[-1])
    guard()
    result=collect(profile,v,proof,guard)
    guard()
    result.update(proof=digest(proof),captured=int(time.time()))
    store(Path(sources)/"health.json",result)
    return dict(health=digest(result),proof=digest(proof),workers=result["workers"],
                operators=result["operators"],verdict="NOT_TESTED")
