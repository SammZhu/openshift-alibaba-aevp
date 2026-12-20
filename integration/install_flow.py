"""Compile signed upstream tasks and perform GET-only inspection of a site-owned AAP installation."""
import io
import json
import os
from pathlib import Path
import re
import sys
import tarfile
import time

from field import verify,verify_deployment
from delivery import require,regular,LIMIT,fingerprint,INDEX
from receipts import digest,encode
from install_transport import Controller
from integration.workflow import Admin,private
from src.evidence import unique


def graph(target,files,seal,config):
    stages=target["stages"]
    require(target["executor"]=="AAP" and len(stages)==6 and all(stages))
    nodes=[]
    def add(stage,kind,**fields):
        nodes.append(dict(identifier=f"s{stage}-{len(nodes):02d}",kind=kind,stage=stage,**fields))
    for stage,tasks in enumerate(stages):
        add(stage,"approval",reason="stage")
        for task in tasks:
            if task in ("acm","gitops","approval"):
                add(stage,"approval",reason=task)
                continue
            args={}
            if task.startswith("apsara/"):
                _,start,end=task.split("/")
                require(target["domain"]=="apsara" and (start,end) in {
                    ("00a","00"),("mirror-build","05"),("08b","08c"),("08b","08d"),
                    ("06","07"),("08a","08"),("10","10"),("12","12")})
                task="site-apsara"
                args=dict(apsara_from=start,apsara_to=end,apsara_skip=[])
            elif task.startswith("platform-regression/"):
                task,mode=task.split("/")
                require(mode in ("inspect","live"))
                args=dict(regression_mode=mode)
                if mode=="live":
                    add(stage,"approval",reason="regression")
            elif task=="platform-worker-client":
                add(stage,"approval",reason="worker-identity")
                args=dict(worker_client_action="inspect")
            require(re.fullmatch("[a-z0-9-]+",task) and not task.startswith(("99","teardown")))
            path="ansible/playbooks/"+task+".yml"
            require("alibaba-openshift/"+path in files)
            add(stage,"job",playbook=path,variables=args)
    require(stages[4]==(["apsara/10/10","platform-worker-client","apsara/12/12"] if target["domain"]=="apsara"
                        else ["10-prepare-worker-bootimage","platform-worker-client","12-capa-machinedeployment"]))
    require("platform-security-audit" in stages[2] and "platform-acceptance" in stages[5])
    for i,node in enumerate(nodes):
        node["success"]=[nodes[i+1]["identifier"]] if i+1<len(nodes) else []
    return dict(format="aevp-install-flow/v1",seal=seal,config=config,source=target["source"],domain=target["domain"],
                nodes=nodes,launch=False,verdict="NOT_TESTED")


def get(call,kind,ident):
    require(type(ident) is int and ident>0)
    row=call(f"{kind}/{ident}/")
    require(row["id"]==ident)
    return row

def dependencies(call,flow,cfg):
    org=cfg["organization"]
    require(type(org) is int and org>0 and cfg["domain"]==flow["domain"])
    require(get(call,"inventories",cfg["inventory"])["organization"]==org)
    meta=call(f"inventories/{cfg['inventory']}/variable_data/")
    require(meta==dict(aevp_domain=flow["domain"],aevp_config=flow["config"],aevp_seal=flow["seal"]))
    project=get(call,"projects",cfg["project"])
    require(project["organization"]==org and project["scm_revision"]==flow["source"]
            and project["scm_update_on_launch"] is False)
    require(get(call,"credentials",cfg["credential"])["organization"]==org)
    require(re.fullmatch(r"[\w./:-]+@sha256:[a-f0-9]{64}",cfg["image"])
            and get(call,"execution_environments",cfg["ee"])["image"]==cfg["image"])


def inspect(call,flow,cfg):
    def page(path):
        result=call(path+"/?page_size=100")
        require(result["count"]==len(result["results"]) and not result["next"] and not result["previous"])
        return result["results"]

    def clean(row,path,variables=None):
        require(row["inventory"]==cfg["inventory"] and row["allow_simultaneous"] is False
                and row["survey_enabled"] is False and not row.get("limit") and not row.get("scm_branch")
                and not any(v for k,v in row.items() if k.startswith("ask_") and k.endswith("_on_launch"))
                and not page(path+"/schedules"))
        raw=row["extra_vars"].strip()
        require(digest({} if raw in ("","---") else json.loads(raw,object_pairs_hook=unique))==digest(variables or {}))

    wf=cfg["workflow"]
    dependencies(call,flow,cfg)
    workflow=get(call,"workflow_job_templates",wf)
    root=f"workflow_job_templates/{wf}"
    require(workflow["organization"]==cfg["organization"])
    clean(workflow,root)
    rows=page(root+"/workflow_nodes")
    mapping={row["identifier"]:row for row in rows}
    require(len(mapping)==len(rows)==len(flow["nodes"]) and len({r["id"] for r in rows})==len(rows))
    for node in flow["nodes"]:
        actual=mapping[node["identifier"]]
        require(type(actual["id"]) is int and actual["id"]>0)
        for relation in ("credentials","instance_groups"):
            require(not page(f"workflow_job_template_nodes/{actual['id']}/{relation}"))
        require(actual["success_nodes"]==[mapping[n]["id"] for n in node["success"]]
                and not actual["failure_nodes"] and not actual["always_nodes"] and not actual.get("inventory")
                and not actual.get("scm_branch") and not actual.get("limit") and not actual.get("job_tags")
                and not actual.get("skip_tags") and not actual.get("job_type") and not actual["extra_data"])
        ident=actual["unified_job_template"]
        kind=actual["summary_fields"]["unified_job_template"]["type"]
        if node["kind"]=="approval":
            require(kind=="workflow_approval_template")
            gate=get(call,"workflow_approval_templates",ident)
            require(gate["name"]==node["identifier"]+"-"+node["reason"] and type(gate["timeout"]) is int and 0<gate["timeout"]<=1800)
            continue
        require(kind=="job_template")
        job=get(call,"job_templates",ident)
        path=f"job_templates/{ident}"
        clean(job,path,node["variables"])
        require(job["playbook"]==node["playbook"] and job["execution_environment"]==cfg["ee"]
                and job["project"]==cfg["project"] and job["job_slice_count"]==1
                and job["prevent_instance_group_fallback"] is True and job["job_type"]=="run"
                and not job.get("job_tags") and not job.get("skip_tags"))
        for relation,key in (("credentials","credential"),("instance_groups","group")):
            require([x["id"] for x in page(path+"/"+relation)]==[cfg[key]])
    return digest(flow)


def compiled(args,seal,expiry,archive):
    scope,_,event=verify(*args)
    expiry=int(expiry)
    require(time.time()<expiry<=event["expires"])
    require(event["state"]=="Authorized" and event["completed"]==0 and event["expires"]>time.time())
    receipt=verify_deployment(*args[:5],return_receipt=True)
    require(scope["receipt"]==digest(receipt) and re.fullmatch("[a-f0-9]{64}",seal))
    target,=[t for t in receipt["handoff"] if t["name"]==scope["name"]]
    raw=regular(archive,LIMIT)
    require(fingerprint(raw)==json.loads(INDEX.read_bytes()))
    with tarfile.open(fileobj=io.BytesIO(raw),mode="r:") as tar:
        flow=graph(target,set(tar.getnames()),seal,args[7])
    return flow,event


def main(args,seal,expiry,archive,output,policy,observer,current):
    expiry=int(expiry)
    flow,event=compiled(args,seal,expiry,archive)
    path=Path(output)
    require(path.is_absolute() and path.parent.resolve(strict=True)==path.parent)
    if policy:
        require(regular(path,65536)==encode(flow))
        cfg=json.loads(private(policy),object_pairs_hook=unique)
        api=Controller(cfg["origin"],regular(cfg["ca"],1048576).decode(),cfg["platform"],cfg["workflow"],
                       cfg["inventory"],Admin(cfg["token"]),{})
        settings=json.loads(private(observer),object_pairs_hook=unique) if observer else None
        def guard():
            require(time.time()<expiry)
            if current:
                require(private(current).decode().strip()==args[-1])
            if observer:
                require(private(settings["current"]).decode().strip()==args[-1])
        def get(route):
            guard()
            return api.call(route)
        inspect(get,flow,cfg)
        guard()
        if observer:
            from executor.observer import observe
            from executor.shared import writable_pair
            def connect():
                return writable_pair(settings["hosts"],tls=settings["tls"])
            result=observe(connect,get,flow,cfg,settings["worker"],settings["epoch"],event,guard)
            print(json.dumps(result))
            return
    else:
        with os.fdopen(os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),"wb") as stream:
            stream.write(encode(flow))
    print(json.dumps(dict(digest=digest(flow),nodes=len(flow["nodes"]),checked=bool(policy),launch=False)))


if __name__=="__main__":
    try:
        main(sys.argv[1:13],*sys.argv[13:])
    except Exception:
        sys.exit("Installation workflow rejected")
