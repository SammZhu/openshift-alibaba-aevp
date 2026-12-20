"""Exercise the documented Ansible initialization against a loopback Controller."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from field_checks import Handler, gateway, TOKEN

prefix="/api/controller/v2/"
wf="workflow_job_templates/11/"
jt="job_templates/12/"
nodes="workflow_job_template_nodes/"
posts=[]
domain="public"
inventory=21
image="test.example/ee@sha256:"+"b"*64


def page(*items):
    return dict(results=list(items),count=len(items),next=None,previous=None)


data={"projects/8/":dict(id=8,organization=19,scm_revision="a"*40,scm_update_on_launch=False),
      "projects/8/playbooks/":["ansible/playbooks/aevp-public.yml"],
      "inventories/21/":dict(id=21,organization=19),"inventories/21/variable_data/":dict(aevp_domain=domain),
      "credentials/6/":dict(id=6,organization=19),"instance_groups/7/":dict(id=7),
      "execution_environments/9/":dict(id=9,image=image),
      jt+"schedules/":page(),wf+"schedules/":page(),jt+"credentials/":page(),jt+"instance_groups/":page()}


def handle(self):
    assert self.path.startswith(prefix) and self.headers["Authorization"]=="Bearer "+TOKEN
    route=self.path[len(prefix):]
    code=200
    if self.command=="GET":
        if "?name=" in route:
            result=page()
        elif route==wf+"workflow_nodes/":
            result=page(*(v for k,v in data.items() if k.startswith(nodes)))
        else:
            result=data[route]
    else:
        posts.append(route)
        body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        code=201
        if route in ("job_templates/","workflow_job_templates/"):
            target=jt if route=="job_templates/" else wf
            result=data[target]=dict(body,id=12 if target==jt else 11)
        elif route==nodes:
            approval=body["identifier"]=="approval"
            ident=1 if approval else 2
            result=data[nodes+str(ident)+"/"]=dict(body,id=ident,success_nodes=[],always_nodes=[],failure_nodes=[],
                summary_fields={} if approval else dict(unified_job_template=dict(type="job_template")))
        elif route==nodes+"1/create_approval_template/":
            assert body["timeout"]==1800
            data[nodes+"1/"].update(unified_job_template=13,summary_fields=dict(unified_job_template=dict(type="workflow_approval_template")))
            result=data["workflow_approval_templates/13/"]=dict(body,id=13)
        else:
            assert route in (jt+"credentials/",jt+"instance_groups/",nodes+"1/success_nodes/")
            if route.startswith(nodes):
                data[nodes+"1/"]["success_nodes"]=[body["id"]]
            else:
                data[route]=page(body)
            code=204
    self.send_response(code)
    self.send_header("Content-Type","application/json")
    self.end_headers()
    if code!=204:
        self.wfile.write(json.dumps(result).encode())


Handler.do_GET=Handler.do_POST=handle
with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp).resolve()
    with gateway(root) as adapter:
        config=root/"workflow.json"
        config.write_text(json.dumps(dict(origin=adapter["usage_gateway"],ca=adapter["gateway_ca"],state=str(root),
            token=adapter["gateway_token_file"],platform="gateway",domain=domain,organization=19,revision="a"*40,
            dependencies=dict(inventory=inventory,group=7,credential=6,project=8,ee=9,image=image))))
        config.chmod(0o600)

        def invoke(action,ok=True):
            result=subprocess.run([str(Path(sys.executable).with_name("ansible-playbook")),"-i","localhost,","site-workflow.yml",
                    "-e","workflow_action="+action,"-e","workflow_config="+str(config),"-e","workflow_confirm=CREATE_VALIDATION_ONLY"],
                    capture_output=True,text=True)
            assert TOKEN not in result.stdout+result.stderr and (result.returncode==0)==ok,result.stdout[-1200:]
            return result.stdout

        invoke("plan")
        assert not posts
        invoke("initialize")
        assert len(posts)==8
        assert "changed=0" in invoke("initialize")
        invoke("verify")
        approval=data["workflow_approval_templates/13/"]
        approval["timeout"]=0
        invoke("verify",False)
        approval["timeout"]=1800
        data[jt]["description"]="somebody-else"
        invoke("initialize",False)
        assert len(posts)==8
print("PASS dedicated workflow provisioning, second apply, verification and ownership drift")
