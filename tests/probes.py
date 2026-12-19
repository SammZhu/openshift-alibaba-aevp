"""Exercise the administrator entry points using only synthetic layers and a local HTTPS controller."""
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
from threading import Thread
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT),str(ROOT/"backend"),str(ROOT/"integration"),str(ROOT/"persistence")]
import readiness as r
import install_guard
import images
import controller_probe
from delivery import LOCK
pins = json.loads(LOCK.read_bytes())


def refuse(fn,*args):
    try:
        fn(*args)
    except (KeyError,ValueError):
        return
    raise AssertionError(fn.__name__)


def run(kind, **params):
    args = dict(readiness_action=kind,readiness_kind=kind,readiness_policy=str(folder/(kind+".json")),
                readiness_report=str(folder/kind),readiness_key=str(key),readiness_trust=str(trust),**params)
    for action in (kind,"verify"):
        args["readiness_action"]=action
        result = subprocess.run([str(Path(sys.executable).with_name("ansible-playbook")),"-i","localhost,",
                                 "readiness.yml","-e",json.dumps(args)],capture_output=True,text=True)
        assert not result.returncode and "Verified" in result.stdout, result.stdout[-1000:]
        assert token not in result.stdout+result.stderr and token.encode() not in (folder/kind).read_bytes()
    os.environ["AEVP_"+kind.upper()+"_REPORT"]=str(folder/kind)
    assert r.reports()[kind]["domains"] == ["apsara"]


def ref(raw):
    return dict(size=len(raw),digest="sha256:"+hashlib.sha256(raw).hexdigest())


def media_test():
    media = folder/"media"
    entries = {}
    versions = dict(ocp="4.20.50",core="v1.12.7",plugin="v1.35.3",capa="v0.1.26",csi="v0.1.16",ccm="v2.14.0")
    for name,version in versions.items():
        sub = media/"apsara"/name
        sub.mkdir(parents=True)
        labels = {"org.opencontainers.image.revision":pins[name]["commit"] if name in ("capa","csi") else r.CCM_REVISION}
        config = r.encode(dict(architecture="amd64",os="linux",config=dict(Labels=labels)))
        for raw in (config,name.encode()):
            blob = sub/ref(raw)["digest"][7:]
            blob.write_bytes(raw)
        manifest = r.encode(dict(schemaVersion=2,config=ref(config),layers=[ref(name.encode())]))
        (sub/"manifest.json").write_bytes(manifest)
        index = r.encode(dict(schemaVersion=2,manifests=[dict(ref(manifest),platform=dict(os="linux",architecture="amd64"))]))
        (sub/"index.json").write_bytes(index)
        entries[name] = dict(version=version,digest=ref(index)["digest"])
    domains = dict(apsara=entries)
    (folder/"images.json").write_bytes(r.encode(dict(platform="amd64",domains=domains)))
    run("images",image_media=str(media))
    refuse(images.verify,media,"arm64",domains,pins)
    with patch.object(images,"CCM_REVISION","0"*40):
        refuse(images.verify,media,"amd64",domains,pins)
    (media/"public").symlink_to(media/"apsara")
    refuse(images.verify,media,"amd64",dict(public=entries),pins)
    (media/"public").unlink()
    (media/"apsara").rename(media/"public")
    refuse(images.verify,media,"amd64",dict(public=entries),pins)
    public_pins = dict(pins,**{name:dict(pins[name],image=entries[name]["digest"]) for name in ("capa","csi")})
    with patch.object(images,"CCM_IMAGE",entries["ccm"]["digest"]):
        images.verify(media,"amd64",dict(public=entries),public_pins)
    (media/"public").rename(media/"apsara")
    blob.write_bytes(b"bad")
    refuse(images.verify,media,"amd64",domains,pins)


def page(*rows):
    return dict(count=len(rows),next=None,previous=None,results=rows)


def discovery_test():
    policy = dict(workflow=42,job=4,inventory=5,credential=6,group=7,project=8,ee=9,
                  image="example.test/ee@sha256:"+"a"*64,playbook="site-apsara.yml")
    domains = dict(apsara=policy)
    flags = dict(inventory=5,allow_simultaneous=False,survey_enabled=False,
                 ask_variables_on_launch=False,ask_inventory_on_launch=False)
    wf,jt="workflow_job_templates/42/","job_templates/4/"
    node = dict(failure_nodes=[],always_nodes=[])
    approval = dict(node,id=1,success_nodes=[2],summary_fields=dict(unified_job_template=dict(type="workflow_approval_template")))
    job = dict(node,id=2,success_nodes=[],unified_job_template=4,summary_fields=dict(unified_job_template=dict(type="job_template")))
    data = {wf:dict(flags,id=42),wf+"schedules/":page(),wf+"workflow_nodes/":page(approval,job),
            jt:dict(flags,id=4,execution_environment=9,project=8,job_slice_count=1,playbook=policy["playbook"],
                    prevent_instance_group_fallback=True),
            jt+"credentials/":page(dict(id=6)),jt+"instance_groups/":page(dict(id=7)),jt+"schedules/":page(),
            "projects/8/":dict(id=8,scm_revision=pins["source"],scm_update_on_launch=False),
            "execution_environments/9/":dict(id=9,image=policy["image"])}
    calls=[]
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            calls.append(self.path)
            row=data[self.path.removeprefix("/api/controller/v2/").removeprefix("/api/v2/")]
            assert self.headers["Authorization"]=="Bearer "+token
            self.send_response(200 if row else 302)
            self.send_header("Content-Type","application/json")
            self.end_headers()
            self.wfile.write(r.encode(row))
        def log_message(self,*args):
            pass
    subprocess.run([sys.executable,"enterprise/cert.py",folder],check=True)
    ca=str(folder/"tls.pem")
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(ca,folder/"tls.key")
    with HTTPServer(("127.0.0.1",0),Handler) as server:
        server.socket=ctx.wrap_socket(server.socket,server_side=True)
        thread=Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            origin="https://127.0.0.1:"+str(server.server_port)
            (folder/"aap.json").write_bytes(r.encode(dict(origin=origin,platform="gateway",domains=domains)))
            run("aap",aap_ca=ca,aap_token_file=str(folder/"token"))
            args = origin,"controller",token,ca,domains,pins
            controller_probe.discover(*args)
            assert len(calls)==2*len(data)
            for field,bad in (("job_slice_count",2),("allow_simultaneous",True),("ask_tags_on_launch",True),
                              ("prevent_instance_group_fallback",False),("project",2)):
                with patch.dict(data[jt],{field:bad}):
                    refuse(controller_probe.discover,*args)
            for path,bad in ((wf,None),(wf+"schedules/",page(dict(id=3))),(jt+"credentials/",dict(page(),next="x")),
                             (wf+"workflow_nodes/",page(job)),("projects/8/",dict(data["projects/8/"],scm_revision="stale"))):
                with patch.dict(data,{path:bad}):
                    refuse(controller_probe.discover,*args)
        finally:
            server.shutdown()
            thread.join()


with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ):
    folder=Path(tmp).resolve()
    key,trust=folder/"key",folder/"trust"
    signer=Ed25519PrivateKey.generate()
    key.write_bytes(signer.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,
                                        serialization.NoEncryption()))
    trust.write_bytes(signer.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    token="temporary-fixture"
    (folder/"token").write_text(token)
    for f in folder.iterdir():
        f.chmod(0o600)
    os.environ["AEVP_READINESS_TRUST"]=str(trust)
    media_test()
    discovery_test()
    gate=install_guard.baseline()
    assert gate["rehearsal"] and not gate["live"] and r.covers(gate,"apsara","AAP") and not r.covers(gate,"public","Local")
    with patch.object(r.time,"time",return_value=gate["reports"]["aap"]["expires"]):
        assert r.reports()["aap"]["status"] == "Rejected"
    packet=json.loads((folder/"aap").read_bytes())
    packet["body"]["checks"]["public"]="0"*64
    (folder/"aap").write_bytes(r.encode(packet))
    assert not install_guard.baseline()["rehearsal"]
print("Synthetic images and loopback controller only. NOT_TESTED")
