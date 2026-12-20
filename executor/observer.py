"""Bind a pre-existing AAP workflow run to a durable observation lease. No launch or cancel."""
import json
from datetime import datetime
from hashlib import sha256

from executor.shared import Worker


def digest(data):
    return sha256(json.dumps(data,sort_keys=True,separators=(",",":")).encode()).hexdigest()


def observe(connect,call,flow,policy,owner,expected,grant,guard):
    from delivery import require
    require(type(expected) is int and expected>=0 and type(policy["remote"]) is int and policy["remote"]>0)
    key=digest(["aevp-observation/v1",flow["seal"]])
    binding={k:policy[k] for k in ("origin","platform","organization","workflow","inventory","project",
                                   "ee","credential","group","image","remote")}
    intent=digest([flow,binding])
    worker=Worker(connect,key,owner)
    guard()
    root=f"workflow_job_templates/{policy['workflow']}/workflow_jobs/"
    page=call(root+"?page_size=100&order_by=-id")
    require(page["next"] is None and page["previous"] is None and page["count"]==len(page["results"]))
    candidates=[]
    for row in page["results"]:
        require(row["workflow_job_template"]==policy["workflow"])
        created=datetime.fromisoformat(row["created"]).timestamp()
        if created>=grant["issued"]:
            candidates.append(row["id"])
    require(candidates==[policy["remote"]])
    job=call(f"workflow_jobs/{policy['remote']}/")
    require(job["id"]==policy["remote"] and job["workflow_job_template"]==policy["workflow"]
            and job["inventory"]==policy["inventory"] and job["extra_vars"].strip() in ("","---","{}")
            and grant["issued"]<=datetime.fromisoformat(job["created"]).timestamp()<grant["expires"])
    status=job["status"]
    require(status in ("new","pending","waiting","running","successful","failed","error","canceled"))
    terminal=status in ("successful","failed","error","canceled")
    # Hold the same transaction lock for initial binding, takeover and audit.
    if expected:
        claim=worker.takeover(expected,intent)
    else:
        claim=worker.transaction(key)
    with claim as execute:
        guard()
        if not expected:
            require(not execute("SELECT 1 FROM dispatch WHERE job=?",(key,)).fetchone())
            execute("INSERT INTO dispatch(job,intent,remote) VALUES(?,?,?)",(key,intent,policy["remote"]))
        current=execute("SELECT remote,result,cancelled FROM dispatch WHERE job=?",(key,)).fetchone()
        require(current==(policy["remote"],None,0))
        if terminal:
            result="Succeeded" if status=="successful" else "Failed"
            execute("UPDATE dispatch SET result=? WHERE job=?",(result,key))
    return dict(epoch=worker.epoch,job=key,status=status,remote=policy["remote"],live=False,verdict="NOT_TESTED")
