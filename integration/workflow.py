"""Small Automation Controller resource operations. No launch, delete, patch or adoption."""
import json
import os
from pathlib import Path
import re
import sys

from probe import private,regular,require,fingerprint
from install_transport import Controller


class Admin:
    def __init__(self,path):
        self.reply=dict(token=private(path).decode().strip())
        require(re.fullmatch("[A-Za-z0-9._~-]{16,4096}",self.reply["token"]))

    def check(self):
        pass


def operate(path,mode,step):
    cfg=json.loads(private(path))
    domain,org=cfg["domain"],cfg["organization"]
    require(domain in ("public","apsara") and type(org) is int and org>0)
    revision=cfg["revision"]
    deps=cfg["dependencies"]
    require(set(deps)=={"project","ee","image","credential","inventory","group"} and
            all(type(v) is int and v>0 for k,v in deps.items() if k!="image"))
    require(re.fullmatch("[a-f0-9]{40}",revision) and re.fullmatch(r"[\w./:-]+@sha256:[a-f0-9]{64}",deps["image"]))
    root=Path(cfg["state"])
    require(root.is_absolute() and root.resolve(strict=True)==root and root.is_dir()
            and root.stat().st_uid==os.getuid() and not root.stat().st_mode & 0o077)
    inventory=deps["inventory"]
    policy=dict(domain=domain,organization=org,revision=revision)
    api=Controller(cfg["origin"],regular(cfg["ca"],1048576).decode(),cfg["platform"],1,inventory,Admin(cfg["token"]),policy)
    call=api.call
    owner="aevp-validation-"+fingerprint([policy,deps,cfg["origin"],cfg["platform"]])
    name="aevp-"+domain+"-"+owner[-12:]
    script="ansible/playbooks/aevp-"+domain+".yml"
    changed=False

    def page(url):
        result=call(url)
        require(result["count"]==len(result["results"]) and not result["next"] and not result["previous"])
        return result["results"]

    def create(route,body):
        nonlocal changed
        require(mode=="initialize")
        result=call(route,body)
        changed=True
        return result

    def pin(label,route,body):
        stamp=root/(owner+"-"+label)
        if stamp.exists():
            ident=int(regular(stamp,32))
            require(ident>0)
            existing=call(f"{route}/{ident}/")
            require(existing["id"]==ident and all(existing.get(k)==v for k,v in body.items()))
            if label in ("job","workflow"):
                require(not existing.get("scm_branch") and not existing.get("limit")
                        and existing.get("extra_vars","").strip() in ("","{}","---")
                        and not any(v for k,v in existing.items() if k.startswith("ask_")
                                    and k.endswith("_on_launch") and k!="ask_variables_on_launch"))
            return ident
        if step!=label:
            return None
        if label in ("job","workflow"):
            require(not page(route+"/?name="+name))
        else:
            require(all(row["identifier"]!=label for row in page(f"workflow_job_templates/{body['workflow_job_template']}/workflow_nodes/")))
        # Lost POST or missing local receipt requires independent inspection.
        with os.fdopen(os.open(stamp,os.O_CREAT|os.O_WRONLY|os.O_EXCL,0o600),"w") as stream:
            ident=create(route+"/",body)["id"]
            require(type(ident) is int and ident>0)
            stream.write(str(ident))
        return ident

    def dependency(resource,key):
        data=call(f"{resource}/{deps[key]}/")
        require(data["id"]==deps[key])
        return data

    project=dependency("projects","project")
    require(project["organization"]==org and project["scm_revision"]==revision and project["scm_update_on_launch"] is False)
    require(script in call(f"projects/{deps['project']}/playbooks/"))
    require(dependency("inventories","inventory")["organization"]==org and
            call(f"inventories/{inventory}/variable_data/")==dict(aevp_domain=domain))
    require(dependency("credentials","credential")["organization"]==org)
    require(dependency("execution_environments","ee")["image"]==deps["image"])
    dependency("instance_groups","group")
    flags=dict(name=name,description=owner,inventory=inventory,allow_simultaneous=False,
               ask_inventory_on_launch=False,survey_enabled=False)
    job=pin("job","job_templates",dict(flags,project=deps["project"],execution_environment=deps["ee"],
            playbook=script,job_slice_count=1,prevent_instance_group_fallback=True,ask_variables_on_launch=False))
    if job:
        require(not page(f"job_templates/{job}/schedules/"))
        for resource,key in (("credentials","credential"),("instance_groups","group")):
            route=f"job_templates/{job}/{resource}/"
            ids=[r["id"] for r in page(route)]
            require(ids in ([],[deps[key]]))
            if not ids and step=="bindings":
                create(route,dict(id=deps[key]))
    workflow=pin("workflow","workflow_job_templates",dict(flags,organization=org,ask_variables_on_launch=True))
    if workflow:
        require(not page(f"workflow_job_templates/{workflow}/schedules/"))
        route="workflow_job_template_nodes"
        approval=pin("approval",route,dict(identifier="approval",workflow_job_template=workflow))
        if approval:
            approval_url=f"{route}/{approval}/"
            node=call(approval_url)
            if step=="approval" and not node.get("unified_job_template"):
                create(approval_url+"create_approval_template/",dict(name=name+"-approval",timeout=1800))
            if node.get("unified_job_template"):
                approval_id=node["unified_job_template"]
                require(type(approval_id) is int and approval_id>0)
                approved=call(f"workflow_approval_templates/{approval_id}/")
                require(approved["name"]==name+"-approval" and approved["timeout"]==1800)
            stage=pin("stage",route,dict(identifier="stage",workflow_job_template=workflow,unified_job_template=job))
            if step=="edge":
                require({n["id"] for n in page(f"workflow_job_templates/{workflow}/workflow_nodes/")}=={approval,stage})
            if step=="edge" and not node["success_nodes"]:
                require(stage and node["summary_fields"]["unified_job_template"]["type"]=="workflow_approval_template")
                create(approval_url+"success_nodes/",dict(id=stage))
    if mode=="verify":
        require(job and workflow and approval and stage)
        api.template=workflow
        policy["template"]=dict(deps,job=job,workflow=workflow,playbook=script)
        api.validate_template()
        return policy
    return dict(name=name,domain=domain,job=job,workflow=workflow,changed=changed,live=False)


if __name__=="__main__":
    try:
        print(json.dumps(operate(*sys.argv[1:])))
    except Exception:
        sys.exit("Validation workflow rejected. Check prerequisites, ownership receipts and drift.")
