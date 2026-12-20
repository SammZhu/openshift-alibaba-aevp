"""Scope, rotation and discovery failures without sending any SDK requests."""
from datetime import datetime,timezone
from pathlib import Path
import json
import os
import sys
import tempfile
import time
from unittest.mock import patch

root=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root/"integration"),str(root/"backend"),str(root)]
from discovery import Identity,discover,digest,run
from install_flow import graph,inspect
from repository import Conflict


def rejected(fn):
    try:
        fn()
    except (ValueError,KeyError,Conflict):
        return
    raise AssertionError("unexpected admission")


def inventory(folder,domain):
    profile=dict(owner="123")
    if domain=="apsara":
        profile.update(organization="org",group="rg",endpoints=dict(ECS="ecs.example.net",SLB="slb.example.net"))
    scope=dict(domain=domain,account="north")
    subject=digest(scope)
    now=int(time.time())
    event=dict(state="Authorized",completed=0,expires=now+120,config="c"*64)
    grant=folder/"latest"
    grant.write_text("a"*64)
    credentials=folder/"sts"
    credentials.write_text(json.dumps(dict(profile=profile,region="cn-test",subject=subject,id="i",secret="s",sts="t",expires=now+1000)))
    cfg=dict(provider="ProjectedSTS",file=str(credentials),current=str(grant),subject=subject,
             region="cn-test",profile=profile,arn="expected",grant="a"*64)
    args=(scope,dict(aevp_profile=profile,region="cn-test"),event,"a"*64)
    actor=Identity(*args,cfg)

    def read(creds,region,account,action,query,service=None):
        assert account==profile and region=="cn-test"
        if action=="GetCallerIdentity":
            assert domain=="public"
            return dict(AccountId=profile["owner"],Arn="other" if fault=="arn" else "expected")
        assert action=="ListTagResources" and query["Tag.1.Value"]==subject
        assert service in ("ECS","SLB") and query["Tag.1.Key"]=="aevp-subject"
        if fault=="revoke":
            grant.write_text("revoked")
        kind=query["ResourceType"]
        page=int("NextToken" in query)
        row=dict(TagKey="aevp-subject",TagValue="other" if fault=="tag" else subject,ResourceType=kind,
                 ResourceId=service+kind+str(0 if fault=="duplicate" else page))
        return dict(NextToken="more" if fault=="loop" or not page else "",TagResources=dict(TagResource=[row]))

    fault=None
    result=discover(actor,read)
    assert len(result["assets"])==8 and result["complete"] is False and result["live"] is False
    assert "secret" not in json.dumps(result)
    config=folder/"discovery.json"
    config.write_text(json.dumps(cfg))
    output=folder/("inventory-"+domain)
    with patch("discovery.verify",return_value=args[:3]),patch("discovery.protect_transport"), \
            patch("discovery.discover",side_effect=lambda identity:discover(identity,read)):
        rejected(lambda:run(args,config,output,str(now-1)))
        rejected(lambda:run(args,config,output,str(now+121)))
        assert not output.exists()
        run(args,config,output,str(now+60))
        assert json.loads(output.read_bytes())["assets"]==result["assets"]
        assert output.stat().st_mode & 0o777==0o600
    for fault in (["arn"] if domain=="public" else [])+["tag","loop","duplicate","revoke"]:
        rejected(lambda:discover(actor,read))
    grant.write_text("a"*64)
    rejected(lambda:Identity(*args,dict(cfg,profile={})))
    if domain!="public":
        return
    cfg.update(provider="VaultAliCloud",origin="https://example.invalid",role="reader",ca="ca",
               client_key=str(credentials),client_cert="cert",token=str(credentials))
    calls=[]
    def vault(path,body=None):
        calls.append(path)
        if path.startswith("alicloud/"):
            return dict(lease_id=path+"/id"+str(len(calls)),lease_duration=600,
                data=dict(access_key=str(len(calls)),secret_key="secret",security_token="sts",
                          expiration=datetime.fromtimestamp(now+600,timezone.utc).isoformat()))
        if path.endswith("lookup"):
            return dict(data=dict(id=body["lease_id"],ttl=45))
        assert path.endswith("revoke") and body["sync"]

    with patch("discovery.ssl.create_default_context"),patch("discovery.regular"),patch("discovery.VaultBroker") as broker:
        actor=Identity(*args,cfg)
        actor.broker.call.side_effect=vault
        assert actor.get()["id"]!=actor.get()["id"]
        actor.close()
        assert calls.count("sys/leases/revoke")==2
        grant.write_text("revoked")
        rejected(actor.get)


def controller_fixture(flow):
    cfg=dict(workflow=1,inventory=2,project=3,organization=4,group=5,credential=6,ee=7,domain=flow["domain"],
             image="example.invalid/ee@sha256:"+"b"*64)
    def page(*items):
        return dict(count=len(items),results=list(items),next=None,previous=None)
    flags=dict(inventory=2,allow_simultaneous=False,ask_variables_on_launch=False,survey_enabled=False,extra_vars="")
    data={"inventories/2/":dict(id=2,organization=4),"credentials/6/":dict(id=6,organization=4),
          "inventories/2/variable_data/":dict(aevp_domain=cfg["domain"],aevp_config=flow["config"],aevp_seal=flow["seal"]),
          "projects/3/":dict(id=3,organization=4,scm_revision=flow["source"],scm_update_on_launch=False),
          "execution_environments/7/":dict(id=7,image=cfg["image"]),
          "workflow_job_templates/1/":dict(flags,id=1,organization=4),
          "workflow_job_templates/1/schedules/?page_size=100":page()}
    rows=[]
    for i,node in enumerate(flow["nodes"],10):
        gate=node["kind"]=="approval"
        kind="workflow_approval_template" if gate else "job_template"
        rows.append(dict(id=i,identifier=node["identifier"],unified_job_template=i,extra_data={},
            summary_fields=dict(unified_job_template=dict(type=kind)),always_nodes=[],failure_nodes=[],
            success_nodes=[i+1] if node["success"] else []))
        for relation in ("credentials","instance_groups"):
            data[f"workflow_job_template_nodes/{i}/{relation}/?page_size=100"]=page()
        path=f"{kind}s/{i}/"
        if gate:
            data[path]=dict(id=i,name=node["identifier"]+"-"+node["reason"],timeout=1200)
        else:
            row=dict(flags,id=i,execution_environment=7,project=3,playbook=node["playbook"],
                     job_slice_count=1,job_type="run",prevent_instance_group_fallback=True)
            row["extra_vars"]=json.dumps(node["variables"])
            data[path]=row
            data[path+"schedules/?page_size=100"]=page()
            data[path+"credentials/?page_size=100"]=page(dict(id=6))
            data[path+"instance_groups/?page_size=100"]=page(dict(id=5))
    data["workflow_job_templates/1/workflow_nodes/?page_size=100"]=page(*rows)
    return cfg,data,rows


def workflow_target(domain):
    private=domain=="apsara"
    from task_graph import schedule
    v=dict(installation_method="Agent-based",ccm_enabled=False,csi_disk_enabled=False,oadp_enabled=False)
    stages=[[] for _ in range(6)]
    for row in schedule(private,v,dict(sync=1,source=0,checks=0),0,5,False,False,False):
        if row["kind"]!="acm":
            stages[row["stage"]].append(row["kind"])
    files={"alibaba-openshift/ansible/playbooks/"+task+".yml" for stage in stages for task in stage+["site-apsara"]}
    target=dict(domain=domain,stages=stages,executor="AAP",source="b"*40,variables=v,diskTest=False)
    return target,files


def workflow(domain):
    private=domain=="apsara"
    target,files=workflow_target(domain)
    flow=graph(target,files,"a"*64,"c"*64)
    cfg,data,rows=controller_fixture(flow)
    assert inspect(data.__getitem__,flow,cfg)==digest(flow)
    injected=data["workflow_job_template_nodes/11/credentials/?page_size=100"]
    injected.update(results=[dict(id=88)],count=1)
    rejected(lambda:inspect(data.__getitem__,flow,cfg))
    injected.update(results=[],count=0)
    from install_transport import commands
    stage=commands(target,4)
    assert len(stage)==4 and stage[1][1]=={"worker_client_action":"create"} and stage[3][1]=={"worker_client_action":"inspect"} and stage[1][0]=="platform-worker-client.yml"
    if private:
        assert stage[0][1]["apsara_to"]=="10" and stage[2][1]["apsara_from"]=="12"
    rejected(lambda:graph(dict(target,executor="Local"),files,"a"*64,"c"*64))
    for obj,key,value in [(rows[0],"success_nodes",[12]),(rows[2],"failure_nodes",[11]),
                          (data["job_templates/11/"],"extra_vars",'{"teardown_confirmed":true}'),
                          (data["projects/3/"],"scm_update_on_launch",True),
                          (data["workflow_approval_templates/10/"],"timeout",0)]:
        old=obj[key]
        obj[key]=value
        rejected(lambda:inspect(data.__getitem__,flow,cfg))
        obj[key]=old


def observed_nodes():
    from executor.observer import completed_nodes
    job=dict(identifier="job",kind="job",playbook="install.yml",success=[])
    gate=dict(identifier="approve",kind="approval",reason="stage",success=["job"])
    flow=dict(nodes=[gate,job],source="a"*40)
    policy=dict(remote=17,workflow=42,ee=2,project=3,inventory=4,group=5)
    node=dict(id=22,workflow_job=17,identifier="job",job=18,unified_job_template=8,
              success_nodes=[],failure_nodes=[],always_nodes=[])
    approval=dict(node,id=21,identifier="approve",job=16,unified_job_template=7,success_nodes=[22])
    page=dict(previous=None,next=None,count=2,results=[node,approval])
    result=dict(id=18,unified_job_template=8,job_template=8,inventory=4,project=3,scm_revision=flow["source"],
                execution_environment=2,instance_group=5,playbook=job["playbook"],job_type="run",status="successful")
    data={"workflow_job_templates/42/workflow_nodes/?page_size=100":page,
          "workflow_jobs/17/workflow_nodes/?page_size=100":page,"jobs/18/":result,
          "workflow_approvals/16/":dict(id=16,status="successful",name="approve-stage",timed_out=False,unified_job_template=7)}
    def run():
        return completed_nodes(data.__getitem__,flow,policy)
    assert run()==2
    for row,key,value in [(result,"status","failed"),(result,"project",5),(result,"scm_revision","other"),
                          (approval,"success_nodes",[]),(node,"job",None),(node,"workflow_job",2),
                          (page,"count",3),(page,"next","more"),(data["workflow_approvals/16/"],"timed_out",True)]:
        with patch.dict(row,{key:value}):
            rejected(run)


if __name__=="__main__":
    observed_nodes()
    os.umask(0o077)
    for domain in ("public","apsara"):
        with tempfile.TemporaryDirectory() as folder:
            inventory(Path(folder).resolve(),domain)
        workflow(domain)
    print("PASS scoped tag pagination, Vault STS rotation, installation graph and drift rejection")
