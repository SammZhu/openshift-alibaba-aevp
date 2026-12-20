"""Create a sealed Controller graph once. Never adopt, patch, launch or delete."""
import json
import os
from pathlib import Path
import sys
import time

from install_flow import Admin,Controller,compiled,dependencies,get,inspect
from delivery import regular,require
from probe import private
from receipts import digest,encode,signed,check_signature
from cryptography.hazmat.primitives.serialization import load_pem_private_key,load_pem_public_key
from onsite import read,store
import field_capacity
from src.evidence import unique


def plan_id(cfg,flow):
    binding={key:cfg[key] for key in ("origin","platform","organization","inventory","credential","project","ee","image","group")}
    return digest(["aevp-provision/v2",binding,flow])


def provision(call,flow,cfg,state,approval):
    dependencies(call,flow,cfg)
    get(call,"instance_groups",cfg["group"])
    scripts=call(f"projects/{cfg['project']}/playbooks/")
    require(type(scripts) is list and all(n["playbook"] in scripts for n in flow["nodes"] if n["kind"]=="job"))
    plan=plan_id(cfg,flow)
    owner="aevp-install-"+plan
    prefix=owner[:29]
    require(state.is_absolute() and state.resolve(strict=True)==state and state.is_dir()
            and state.stat().st_uid==os.getuid() and state.stat().st_mode & 0o777==0o700)
    receipt=state/flow["seal"]
    summary=dict(plan=plan,changed=False,nodes=len(flow["nodes"]),launch=False)
    if approval:
        require(approval==plan)

    def verify(record):
        require(record["plan"]==plan)
        wf=record["workflow"]
        template=get(call,"workflow_job_templates",wf)
        require(template["description"]==owner and template["name"]==prefix)
        inspect(call,flow,dict(cfg,workflow=wf))
        page=call(f"workflow_job_templates/{wf}/workflow_nodes/?page_size=100")
        require(len(page["results"])==len(flow["nodes"]))
        links={row["identifier"]:[row["id"],row["unified_job_template"]] for row in page["results"]}
        require(links==record["links"])
        for node in flow["nodes"]:
            if node["kind"]=="approval":
                require(get(call,"workflow_approval_templates",links[node["identifier"]][1])["timeout"]==1200)
            if node["kind"]=="job":
                key=node["identifier"]
                job=get(call,"job_templates",links[key][1])
                require(job["description"]==owner and job["name"]==prefix+"-"+key)
        summary["workflow"]=wf

    if receipt.exists():
        verify(json.loads(regular(receipt,65536),object_pairs_hook=unique))
        return summary
    for route in ("workflow_job_templates","job_templates"):
        page=call(route+"/?name__startswith="+prefix)
        require(page["count"]==0 and page["results"]==[] and not page["next"])
    if not approval:
        return summary

    def create(route,**body):
        ident=call(route+"/",body)["id"]
        require(type(ident) is int and ident>0)
        return ident

    # An empty marker survives a timeout, crash or partial create. No automatic replay.
    with os.fdopen(os.open(receipt,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),"wb") as out:
        os.fsync(out.fileno())
        directory=os.open(state,os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
        flags=dict(description=owner,inventory=cfg["inventory"],allow_simultaneous=False,
                   survey_enabled=False,ask_variables_on_launch=False,ask_inventory_on_launch=False)
        wf=create("workflow_job_templates",name=prefix,organization=cfg["organization"],**flags)
        require(get(call,"workflow_job_templates",wf)["description"]==owner)
        links={}
        for node in flow["nodes"]:
            name=node["identifier"]
            fields=dict(identifier=name,workflow_job_template=wf)
            if node["kind"]=="job":
                job=create("job_templates",name=prefix+"-"+name,project=cfg["project"],job_type="run",
                           playbook=node["playbook"],extra_vars=encode(node["variables"]).decode(),
                           execution_environment=cfg["ee"],job_slice_count=1,prevent_instance_group_fallback=True,**flags)
                require(get(call,"job_templates",job)["description"]==owner)
                for relation,key in (("credentials","credential"),("instance_groups","group")):
                    call(f"job_templates/{job}/{relation}/",dict(id=cfg[key]))
                ident=create("workflow_job_template_nodes",unified_job_template=job,**fields)
            else:
                ident=create("workflow_job_template_nodes",**fields)
                job=create(f"workflow_job_template_nodes/{ident}/create_approval_template",
                           name=name+"-"+node["reason"],timeout=1200)
            links[name]=[ident,job]
        for node in flow["nodes"]:
            for child in node["success"]:
                ident=links[node["identifier"]][0]
                call(f"workflow_job_template_nodes/{ident}/success_nodes/",dict(id=links[child][0]))
        record=dict(plan=plan,workflow=wf,links=links)
        verify(record)
        out.write(encode(record))
        out.flush()
        os.fsync(out.fileno())
    return dict(summary,changed=True)


def run(args,seal,expiry,archive,path,policy,current,approval,action,approval_file,key,*limits):
    flow,_=compiled(args,seal,expiry,archive)
    require(regular(path,65536)==encode(flow))
    cfg=json.loads(private(policy),object_pairs_hook=unique)
    require("workflow" not in cfg and "remote" not in cfg)
    require(action in ("plan-flow","approve-flow","create-flow"))
    def check():
        return field_capacity.run(args,"review" if action=="approve-flow" else "check",seal,expiry,current,*limits,"","","")
    quote=check()
    reviewer=load_pem_public_key(regular(args[8],4096))
    body=dict(action="create-templates-only/v1",grant=args[-1],config=args[7],seal=seal,plan=plan_id(cfg,flow),
              capacity=quote["capacity"],expires=quote["expires"])
    if action=="approve-flow":
        require(body["plan"]==approval)
        packet=signed(load_pem_private_key(private(key),None),body)
        check_signature(reviewer,packet)
        store(approval_file,packet)
        return dict(plan=approval,changed=True,launch=False)
    if action=="create-flow":
        require(approval==body["plan"] and check_signature(reviewer,read(approval_file))==body)
    else:
        require(not approval)
    api=Controller(cfg["origin"],regular(cfg["ca"],1048576).decode(),cfg["platform"],1,cfg["inventory"],Admin(cfg["token"]),{})
    def guarded(route,body=None):
        require(time.time()<int(expiry) and private(current).decode().strip()==args[-1])
        if body is not None:
            require(action=="create-flow" and check()==quote)
        return api.call(route,body)
    return provision(guarded,flow,cfg,Path(cfg["state"]),approval)


if __name__=="__main__":
    try:
        print(json.dumps(run(sys.argv[1:13],*sys.argv[13:])))
    except Exception:
        sys.exit("Controller configuration rejected. Inspect ownership and any incomplete marker before recovery.")
