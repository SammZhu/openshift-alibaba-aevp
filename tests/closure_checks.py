"""Exercise reconciliation and the actual POST adapter against a disposable Controller."""
from datetime import datetime,timezone
import json
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"integration"),str(ROOT/"backend"),str(ROOT)]
from receipts import digest,signed
from agent_report import ticket,validate
from onsite import compare
from pilot_checks import controller_fixture,rejected


def exercise_agent(parent,inputs,invoke):
    import yaml
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    grant=json.loads(Path(inputs["event_chain"][0]).read_bytes())
    event=grant["body"]
    scope=event["scope"]
    values=yaml.safe_load((Path(inputs["review_dir"])/"group_vars/all.yml").read_bytes())
    coverage=["ecs","disk","snapshot"]
    if scope["domain"]=="public" or "SLB" in values["aevp_profile"]["endpoints"]:
        coverage.append("loadbalancer")
    now=int(time.time())
    assets=[dict(id="i-1",kind="ecs")]
    common=dict(subject=digest(scope),anchor=digest(grant),config=event["config"],captured=now)
    found=dict(common,format="aevp-discovery/v1",live=False,complete=False,assets=assets,identity="ScopedRPC" if scope["domain"]=="apsara" else "STS",
               coverage=coverage,queryDigest="b"*64)
    proof=dict(common,complete=True,assets=[dict(assets[0],role="worker")],discoveryDigest=digest(found),
               cycle=datetime.now(timezone.utc).strftime("%Y-%m"),currency="CNY")
    def check(**kw):
        return compare(scope,values,event,digest(grant),found,dict(proof,**kw),now)
    assert check()["matched"]
    assert check(assets=[dict(id="disk",kind="disk")])["unexpected"]==["i-1"]
    assert check(assets=[dict(id="i-1",kind="disk")])["conflicting"]==["i-1"]
    for bad in [dict(subject="other"),dict(assets=proof["assets"]*2),dict(captured=now-901),
                dict(discoveryDigest="bad"),dict(complete=False)]:
        rejected(lambda:check(**bad))
    def save(name,data):
        path=parent/name
        path.write_text(json.dumps(data))
        return str(path)
    def key(name):
        return load_pem_private_key((parent/name).read_bytes(),None)
    current=parent/"latest"
    current.write_text(digest(grant))
    config=dict(inputs,current_grant=str(current),discovery_output=save("found",found),
                asset_manifest=save("assets",signed(key("assetsigner"),proof)),asset_trust=str(parent/"assetsigner.pem"),
                agent_ticket=save("ticket",ticket(scope,event,digest(grant))),agent_output=str(parent/"result"),
                site_key=str(parent/"runner"),field_action="reconcile",diff_file=str(parent/"diff"))
    invoke(config,True)
    delta=dict(proof,assets=[])
    invoke(dict(config,asset_manifest=save("wrong",signed(key("assetsigner"),delta)),diff_file=str(parent/"blocked")),False)
    assert json.loads((parent/"blocked").read_bytes())["unexpected"]==["i-1"]
    config["field_action"]="agent"
    invoke(config,True)
    result=json.loads((parent/"result").read_bytes())
    assert validate(result,grant,key("runner").public_key())["count"]==1
    current.write_text("revoked")
    invoke(dict(config,agent_output=str(parent/"revoked")),False)
    assert not (parent/"revoked").exists()
    current.write_text(digest(grant))


def local_agent(cmd,parent,prepared,event_args):
    import subprocess
    args,directory,request=prepared
    root=parent/"local"
    root.mkdir()
    for name in ("assetsigner","assetsigner.pem","runner"):
        (root/name).write_bytes((parent/name).read_bytes())
    grant=root/"auth"
    authorization=dict(event_args,review_dir=str(directory),expected_config=request["config"],event_output=str(grant))
    subprocess.run(cmd[:3]+["site-event.yml","-e",json.dumps(authorization)],capture_output=True,check=True)
    def invoke(inputs,ok):
        out=subprocess.run(cmd[:3]+["site-field.yml","-e",json.dumps(inputs)],capture_output=True,text=True)
        assert (out.returncode==0)==ok,out.stdout[-1350:]
    inputs=dict(args,review_dir=str(directory),expected_config=request["config"],event_chain=[str(grant)],
                latest_digest=digest(json.loads(grant.read_bytes())),approval_trust=event_args["approval_trust"],
                runner_trust=event_args["runner_trust"],freeze_file=str(root/"seal"),freeze_trust=str(parent/"freeze.pem"),
                delivery_tar=str(parent/"source.tar"),delivery_sig=str(parent/"source.sig"),
                delivery_trust=str(parent/"release.pem"),payload_report=str(parent/"payload"),payload_trust=str(parent/"media.pem"))
    invoke(dict(inputs,field_action="freeze",freeze_key=str(parent/"freeze")),True)
    exercise_agent(root,inputs,invoke)


class Lab:
    def __init__(self,flow):
        cfg,data,_=controller_fixture(flow)
        del cfg["workflow"]
        self.policy=cfg
        self.data={k:v for k,v in data.items() if not k.startswith(("workflow_","job_templates"))}
        self.data["instance_groups/5/"]=dict(id=5)
        self.data["projects/3/playbooks/"]=[n["playbook"] for n in flow["nodes"] if n["kind"]=="job"]
        self.nodes=[]
        self.posts=[]

    def call(self,path,body=None):
        def page(rows):
            return dict(count=len(rows),results=rows,next=None,previous=None)
        db=self.data
        if body is None:
            if "?name__startswith=" in path:
                return page([])
            if path.endswith("/workflow_nodes/?page_size=100"):
                return page(self.nodes)
            return db[path]
        self.posts.append(path)
        ident=100+len(self.posts)
        row=dict(body,id=ident)
        if path in ("workflow_job_templates/","job_templates/"):
            route=path+str(ident)+"/"
            db[route]=row
            row.setdefault("extra_vars","")
            db[route+"schedules/?page_size=100"]=page([])
        elif path=="workflow_job_template_nodes/":
            self.nodes.append(row)
            for relation in ("credentials","instance_groups"):
                db[f"workflow_job_template_nodes/{ident}/{relation}/?page_size=100"]=page([])
            row.update(success_nodes=[],failure_nodes=[],always_nodes=[],extra_data={},
                       summary_fields=dict(unified_job_template=dict(type="job_template")))
        elif path.endswith("/create_approval_template/"):
            node=self.nodes[-1]
            assert path==f"workflow_job_template_nodes/{node['id']}/create_approval_template/"
            node.update(unified_job_template=ident,summary_fields=dict(unified_job_template=dict(type="workflow_approval_template")))
            db[f"workflow_approval_templates/{ident}/"]=row
        elif path.endswith("/success_nodes/"):
            node,=[n for n in self.nodes if str(n["id"])==path.split("/")[1]]
            node["success_nodes"].append(body["id"])
            return None
        else:
            assert path.endswith(("/credentials/","/instance_groups/"))
            db[path+"?page_size=100"]=page([body])
            return None
        return row


def provision_lab(parent,flow,inputs,invoke,adapter,handler,token):
    import re
    lab=Lab(flow)
    old=handler.do_GET,handler.do_POST
    def handle(self):
        assert self.headers["Authorization"]=="Bearer "+token
        body=json.loads(self.rfile.read(int(self.headers["Content-Length"]))) if self.command=="POST" else None
        result=lab.call(self.path.removeprefix("/api/controller/v2/"),body)
        self.send_response(204 if result is None else 201 if body else 200)
        self.send_header("Content-Type","application/json")
        self.end_headers()
        if result is not None:
            self.wfile.write(json.dumps(result).encode())
    handler.do_GET=handler.do_POST=handle
    try:
        policy=parent/"provision.json"
        policy.write_text(json.dumps(dict(lab.policy,origin=adapter["usage_gateway"],ca=adapter["gateway_ca"],
               platform="gateway",token=adapter["gateway_token_file"],state=str(parent))))
        args=dict(inputs,field_action="plan-flow",provision_policy=str(policy),current_grant=str(parent/"latest"))
        preview=invoke(args,True)
        plan=re.search(r'"plan": "([a-f0-9]{64})"',preview)[1]
        create=dict(args,field_action="create-flow",approved_plan=plan,create_confirm="CREATE_TEMPLATES_ONLY")
        invoke(dict(create,approved_plan="a"*64),False)
        assert not lab.posts
        invoke(create,True)
        count=len(lab.posts)
        assert len(lab.nodes)==len(flow["nodes"]) and count>len(lab.nodes) and not any("launch" in p for p in lab.posts)
        assert "changed=0" in invoke(create,True)
        lab.data["workflow_job_templates/101/"]["description"]="other"
        invoke(create,False)
        (parent/flow["seal"]).write_bytes(b"")
        invoke(create,False)
        assert len(lab.posts)==count
    finally:
        handler.do_GET,handler.do_POST=old
