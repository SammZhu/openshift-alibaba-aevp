"""Exercise real subprocess and HTTPS clients with a harmless play and ephemeral loopback endpoints."""
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
from threading import Thread
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"backend"),str(ROOT/"persistence")]
from install_transport import Lease, Controller, local_stage, fingerprint
from secret_store import EnterpriseBroker
from repository import Conflict


class Endpoint(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def send(self,value,status=200):
        self.send_response(status)
        self.send_header("Content-Type","application/json")
        self.end_headers()
        self.wfile.write(json.dumps(value).encode())

    def do_POST(self):
        data=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path.startswith(("/v1/aevp/","/v1/sys/")):
            assert self.connection.getpeercert() and self.headers["X-Vault-Token"]==vault_token[0]
            handle="aevp/creds/stage/fixture"
            if self.path=="/v1/aevp/creds/stage":
                assert data["account"]=="north" and data["grant"]==grant
                live.add(handle)
                return self.send(dict(lease_id=handle,lease_duration=120,renewable=True,
                                      data=dict(account="north",audience=data["audience"],token=token)))
            assert data["lease_id"]==handle
            if self.path.endswith("/lookup"):
                return self.send(dict(data=dict(id=handle,ttl=120 if live else 0,renewable=True)))
            if self.path.endswith("/renew"):
                assert live and data["increment"]==120
                renewals.append(handle)
                return self.send(dict(lease_id=handle,lease_duration=120,renewable=True))
            assert self.path.endswith("/revoke") and data["sync"]
            live.discard(handle)
            self.send_response(204)
            self.end_headers()
            return
        if self.path.startswith("/v1/leases/"):
            assert self.connection.getpeercert() and data.pop("account")=="north" and data["grant"]==grant
            if self.path.endswith("/issue"):
                assert data==dict(grant=grant,stage=0,slot="public-lab/lab",version=2)
                key=ident if not live else "b"*32
                live.add(key)
                return self.send(dict(id=key,audience=fingerprint(data),expires=int(time.time())+90,token=token+key))
            assert data["id"] in live
            if self.path.endswith("/active"):
                return self.send(dict(id=data["id"],active=True))
            assert self.path.endswith("/revoke")
            live.remove(data["id"])
            return self.send(dict(id=data["id"],revoked=True))
        if self.path==prefix+"workflow_jobs/45/cancel/":
            assert self.headers["Authorization"]=="Bearer "+token+"b"*32 and not data
            cancelled.append(45)
            return self.send({},202)
        assert self.path==prefix+"workflow_job_templates/11/launch/"
        assert self.headers["Authorization"]=="Bearer "+token+"b"*32 and data==dict(extra_vars=variables)
        launches.append(data)
        self.send(dict(id=45),201)

    def do_GET(self):
        assert self.headers["Authorization"]=="Bearer "+token+"b"*32
        path=self.path.removeprefix(prefix)
        if path in discovery:
            return self.send(discovery[path])
        assert path=="workflow_jobs/45/"
        self.send(dict(id=45,inventory=inventory_id,workflow_job_template=11,extra_vars=json.dumps(variables),
                       status="canceled" if cancelled else status))


def denied(fn):
    try:
        fn()
    except (Conflict,ValueError):
        return
    raise AssertionError("unexpected admission")


token,ident,grant="synthetic-lease-only","a"*32,"f"*64
live,launches,events=set(),[],[]
binding=dict(slot="public-lab/lab",version=2,state="Active")
variables=dict(aevp_intent="b"*64,aevp_stage=0,aevp_config="c"*64)
prefix="/api/controller/v2/"
inventory_id=21
status="successful"
cancelled=[]
policy=dict(domain="public",organization=19,revision="a"*40,template=dict(workflow=11,job=12,inventory=21,credential=6,
            group=7,project=8,ee=9,image="example.test/ee@sha256:"+"a"*64,playbook="ansible/playbooks/aevp-public.yml"))
flags=dict(inventory=21,allow_simultaneous=False,survey_enabled=False,
           ask_variables_on_launch=False,ask_inventory_on_launch=False)
wf,jt="workflow_job_templates/11/","job_templates/12/"
def page(*rows):
    return dict(count=len(rows),next=None,previous=None,results=rows)
node=dict(failure_nodes=[],always_nodes=[])
approval=dict(node,id=1,success_nodes=[2],summary_fields=dict(unified_job_template=dict(type="workflow_approval_template")))
job=dict(node,id=2,success_nodes=[],unified_job_template=12,summary_fields=dict(unified_job_template=dict(type="job_template")))
discovery={"inventories/21/":dict(id=21,organization=19),"inventories/21/variable_data/":dict(aevp_domain="public"),
           wf:dict(flags,id=11,ask_variables_on_launch=True),wf+"schedules/":page(),wf+"workflow_nodes/":page(approval,job),
           jt:dict(flags,id=12,execution_environment=9,project=8,job_slice_count=1,playbook=policy["template"]["playbook"],
                   prevent_instance_group_fallback=True),
           jt+"credentials/":page(dict(id=6)),jt+"instance_groups/":page(dict(id=7)),jt+"schedules/":page(),
           "projects/8/":dict(id=8,scm_revision=policy["revision"],scm_update_on_launch=False),
           "execution_environments/9/":dict(id=9,image=policy["template"]["image"])}


def emit(*args):
    events.append(args)


with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp).resolve()
    subprocess.run([sys.executable,"enterprise/cert.py",str(root)],check=True)
    pem,key=root/"tls.pem",root/"tls.key"
    server=HTTPServer(("127.0.0.1",0),Endpoint)
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(pem,key)
    ctx.load_verify_locations(cafile=pem)
    ctx.verify_mode=ssl.CERT_OPTIONAL
    server.socket=ctx.wrap_socket(server.socket,server_side=True)
    Thread(target=server.serve_forever,daemon=True).start()
    try:
        url="https://127.0.0.1:"+str(server.server_port)
        tls=ssl.create_default_context(cafile=str(pem))
        tls.load_cert_chain(pem,key)
        from vault_broker import VaultBroker
        renewals=[]
        vault_token=[token]
        vault=VaultBroker(url,tls,"north",binding,grant,lambda:vault_token[0])
        denied(lambda:Lease(vault,binding,"0"*64,0,lambda:None))
        dynamic=Lease(vault,binding,grant,0,lambda:None)
        for n in range(3):
            vault_token[0]=token+str(n)
            dynamic.reply["expires"]=int(time.time())+20
            dynamic.check()
        assert len(renewals)==3 and dynamic.reply["token"]==token
        live.clear()
        denied(dynamic.check)
        dynamic.close()
        assert not vault.pending
        broker=EnterpriseBroker(url,tls,"north",binding,grant)
        denied(lambda:Lease(broker,binding,"0"*64,0,lambda:None))
        assert not live
        lease=Lease(broker,binding,grant,0,lambda:None)
        lease.reply["expires"]=int(time.time())+25
        lease.check()
        assert live=={"b"*32}
        api=Controller(url,pem.read_text(),"gateway",11,21,lease,policy)
        def remote():
            api.run(variables["aevp_intent"],0,variables["aevp_config"],emit)
        denied(lambda:api.run(variables["aevp_intent"],1,variables["aevp_config"],emit))
        remote()
        assert events[-1]==("Succeeded","workflow",45)
        inventory_id=22
        denied(remote)
        assert len(launches)==2
        inventory_id=21
        discovery["inventories/21/variable_data/"]["aevp_domain"]="apsara"
        denied(remote)
        discovery["inventories/21/variable_data/"]["aevp_domain"]="public"
        discovery[jt]["project"]=19
        denied(remote)
        discovery[jt]["project"]=8
        status="running"
        denied(lambda:api.run(variables["aevp_intent"],0,variables["aevp_config"],emit,lambda:len(launches)>2))
        assert cancelled==[45] and events[-1]==("Cancelled","workflow",45)
        play=root/"ansible/playbooks/00-preflight.yml"
        play.parent.mkdir(parents=True)
        play.write_text("""---
- hosts: local
  connection: local
  gather_facts: false
  tasks:
    - ansible.builtin.assert:
        that:
          - lookup('file',lookup('env','AEVP_LEASE_FILE')) | length > 15
      no_log: true
""")
        inv=root/"inventory.yml"
        inv.write_text("all:\n  hosts:\n    local: {}\n")
        versions=play.with_name("platform-versions.yml")
        versions.write_bytes(play.read_bytes())
        from pilot_checks import workflow_target
        hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (inv,play,versions)}
        def local():
            local_stage(Path(sys.executable).with_name("ansible-playbook"),root,inv,
                        dict(workflow_target("public")[0],executor="Local"),
                        0,lease,emit,hashes)
        local()
        assert events[-1]==("Succeeded",play.name,None)
        assert token not in str(events+launches)
        play.write_text("--- []")
        denied(local)
        lease.close()
        denied(remote)
        assert not live and len(launches)==3
    finally:
        server.shutdown()
        server.server_close()
print("PASS: scoped mTLS lease, fixed Local entry, AAP HTTPS launch, job identity and revocation")
