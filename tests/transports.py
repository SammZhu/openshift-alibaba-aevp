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
        if self.path.startswith("/v1/leases/"):
            assert self.connection.getpeercert() and data.pop("account")=="north" and data["grant"]==grant
            if self.path.endswith("/issue"):
                assert data==dict(grant=grant,stage=0,slot="public-lab/lab",version=2)
                live.add(ident)
                return self.send(dict(id=ident,audience=fingerprint(data),expires=int(time.time())+90,token=token))
            assert data["id"] in live
            if self.path.endswith("/active"):
                return self.send(dict(id=ident,active=True))
            assert self.path.endswith("/revoke")
            live.remove(ident)
            return self.send(dict(id=ident,revoked=True))
        assert self.path==prefix+"workflow_job_templates/11/launch/"
        assert self.headers["Authorization"]=="Bearer "+token and data==dict(extra_vars=variables)
        launches.append(data)
        self.send(dict(id=45),201)

    def do_GET(self):
        assert self.headers["Authorization"]=="Bearer "+token
        if self.path==prefix+"workflow_job_templates/11/":
            return self.send(dict(id=11,inventory=21,allow_simultaneous=False,ask_variables_on_launch=True,
                                  ask_inventory_on_launch=False,survey_enabled=False))
        assert self.path==prefix+"workflow_jobs/45/"
        self.send(dict(id=45,inventory=inventory_id,workflow_job_template=11,extra_vars=json.dumps(variables),
                       status="successful"))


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
        broker=EnterpriseBroker(url,tls,"north",binding,grant)
        denied(lambda:Lease(broker,binding,"0"*64,0,lambda:None))
        assert not live
        lease=Lease(broker,binding,grant,0,lambda:None)
        api=Controller(url,pem.read_text(),"gateway",11,21,lease)
        def remote():
            api.run(variables["aevp_intent"],0,variables["aevp_config"],emit)
        denied(lambda:api.run(variables["aevp_intent"],1,variables["aevp_config"],emit))
        remote()
        assert events[-1]==("Succeeded","workflow",45)
        inventory_id=22
        denied(remote)
        assert len(launches)==2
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
        hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (inv,play)}
        def local():
            local_stage(Path(sys.executable).with_name("ansible-playbook"),root,inv,
                        dict(domain="public",executor="Local",variables=dict(installation_method="Assisted")),
                        0,lease,emit,hashes)
        local()
        assert events[-1]==("Succeeded",play.name,None)
        assert token not in str(events+launches)
        play.write_text("--- []")
        denied(local)
        lease.close()
        denied(remote)
        assert not live and len(launches)==2
    finally:
        server.shutdown()
        server.server_close()
print("PASS: scoped mTLS lease, fixed Local entry, AAP HTTPS launch, job identity and revocation")
