"""Loopback TLS only. Exercise the published Ansible commands without a registry or a cloud."""
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, HTTPServer
import hashlib
import json
import os
from pathlib import Path
import ssl
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization as pem
sys.path.insert(0,str(Path("backend").resolve()))
import releases as r
import release_io as io
import field_tools


def reject(call,*args):
    try:
        call(*args)
    except (ValueError,KeyError,OSError,TypeError):
        return
    raise AssertionError("unexpected acceptance")


def play(action, fail=False, **options):
    result=subprocess.run(["ansible-playbook","-i","localhost,","releases.yml","-e",
                           json.dumps(dict(release_action=action,**options),default=str)],
                          text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=70)
    assert "only-for-fixtures" not in result.stdout
    assert bool(result.returncode)==fail, result.stdout[-1800:]
    return result.stdout


def sign(body,key):
    return r.encode(dict(body=body,signature=key.sign(r.encode(body)).hex()))


def ref(raw):
    return dict(size=len(raw),digest="sha256:"+hashlib.sha256(raw).hexdigest())


version="4.20.50"
cfg=r.encode(dict(architecture="amd64",os="linux",config=dict(Labels={"io.openshift.release":version})))
manifest=r.encode(dict(schemaVersion=2,config=ref(cfg),layers=[ref(b"layer")]))
child=dict(ref(manifest),platform=dict(architecture="amd64",os="linux"))
index=r.encode(dict(schemaVersion=2,manifests=[child]))
graph=r.encode(dict(nodes=[dict(version=v,payload="quay.io/example/ocp@"+ref(index)["digest"])
                          for v in [version,"4.19.1","4.20.51"]]))
routes={"/v2/ocp/release/"+section+"/"+ref(raw)["digest"]:(kind,raw) for raw,section,kind in
        [(cfg,"blobs","application/octet-stream"),(manifest,"manifests",io.MANIFEST[0]),(index,"manifests",io.INDEX[0])]}
calls=[]


class Source(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_GET(self):
        calls.append(self.path)
        token=self.headers.get("Authorization")
        if self.path=="/api/upgrades_info/v1/graph?channel=stable-4.20&arch=amd64" and not token:
            kind,body="application/json",graph
        elif self.path in routes and token=="Bearer only-for-fixtures":
            kind,body=routes[self.path]
        else:
            self.send_response(302)
            self.send_header("Location","/redirect")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type",kind)
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)


with TemporaryDirectory() as tmp:
    root=Path(tmp).resolve()
    subprocess.run([sys.executable,"enterprise/cert.py",root],check=True)
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ca=root/"tls.pem"
    ctx.load_cert_chain(ca,root/"tls.key")
    with HTTPServer(("127.0.0.1",0),Source) as srv:
        srv.socket=ctx.wrap_socket(srv.socket,server_side=True)
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        origin="https://127.0.0.1:"+str(srv.server_port)
        g=root/"graph.json"
        opts=dict(graph_origin=origin,channel="stable-4.20",target_arch="amd64",source_ca=ca,release_output=g)
        play("graph",fail=True,**opts)
        assert not calls
        play("graph",allow_network=True,**opts)
        assert [x["version"] for x in r.parse(g.read_bytes())]==["4.20.51",version]
        reject(io.graph,origin,"fast-4.20","amd64",ca)
        reject(io.graph,origin+"/extra","stable-4.20","amd64",ca)
        reject(io.graph,origin,"stable-4.20","amd64","")
        token=root/"bearer"
        token.write_text("only-for-fixtures")
        token.chmod(0o600)
        cfgpath=root/"registry.json"
        registry=dict(origin=origin,repository="ocp/release",domain="public",version=version,
                      arch="amd64",digest=ref(index)["digest"])
        cfgpath.write_bytes(r.encode(registry))
        m=root/"mirror.json"
        play("registry",registry_policy=cfgpath,bearer_file=token,source_ca=ca,release_output=m,allow_network=True)
        assert len(r.parse(m.read_bytes()))==4 and origin.encode() not in m.read_bytes()
        reject(io.mirror,dict(registry,arch="arm64"),ca,token)
        reject(io.mirror,dict(registry,version="4.20.49"),ca,token)
        routes[next(iter(routes))]=("application/octet-stream",cfg+b" ")
        reject(io.mirror,registry,ca,token)
        token.chmod(0o644)
        reject(io.mirror,registry,ca,token)
        assert "/redirect" not in calls
        srv.shutdown()

    key=Ed25519PrivateKey.generate()
    sk,pk=root/"private",root/"trust.pem"
    sk.write_bytes(key.private_bytes(pem.Encoding.PEM,pem.PrivateFormat.PKCS8,pem.NoEncryption()))
    sk.chmod(0o600)
    trust=key.public_key().public_bytes(pem.Encoding.PEM,pem.PublicFormat.SubjectPublicKeyInfo)
    pk.write_bytes(trust)
    home=root/"runtime"
    home.mkdir()
    draft,packet=root/"draft.json",root/"catalog.json"
    play("assemble",graphs=[g],mirrors=[m],sequence=1,release_output=draft)
    play("sign",release_draft=draft,signing_key=sk,release_output=packet)
    inputs=dict(release_packet=packet,release_trust=pk)
    play("verify",**inputs)
    play("import",release_home=home,**inputs)
    assert "changed=0" in play("import",release_home=home,**inputs)
    os.environ.update(AEVP_RELEASE_HOME=str(home),AEVP_RELEASE_REQUIRED="1")
    data=r.center()
    assert data["status"]=="Verified" and "4.20.51" not in data["matrix"]
    reports={"payload":dict(status="Verified",platform="amd64",versions={"public":version},
                            releases={"public":ref(index)["digest"]})}
    def decision(arch="amd64",domain="public",provider="Local"):
        return r.decision(r.center(),version,arch,domain,"Agent-based",provider,reports)
    assert decision()==decision(provider="AAP")
    reject(decision,"arm64")
    reject(decision,"amd64","apsara")
    reports["payload"]["releases"]["public"]=ref(cfg)["digest"]
    reject(decision)
    body=r.parse(draft.read_bytes())
    old=packet.read_bytes()
    packet.write_bytes(old.replace(b"Active",b"Blocked"))
    play("import",fail=True,release_home=home,**inputs)
    assert (home/"catalog.json").read_bytes()==old
    reject(r.install,home,sign(dict(body,mirrors=[]),key),trust)
    reject(r.validate,dict(body,policy=dict(body["policy"],lock="0"*64)))
    reject(r.validate,dict(body,discoveries=body["discoveries"]*2))
    reject(r.validate,body,body["expires"])
    reject(r.parse,b'{"body":1,"body":2}')
    rule=dict(body["policy"]["versions"][version],warnAt=20,retireAt=30)
    assert [r.phase(rule,t) for t in (19,20,30)]==["Active","Deprecated","Retired"]
    new=deepcopy(body)
    new.update(sequence=2,mirrors=[])
    new["policy"]["versions"][version]["state"]="Blocked"
    new["policy"]["versions"]["4.20.51"]=dict(rule,warnAt=0,retireAt=0,domains=["public"],targets=["amd64"])
    new["tools"]["4.20.51"]=new["tools"][version]  # synthetic compiler input only
    r.install(home,sign(new,key),trust)
    reject(r.install,home,old,trust)
    reports.clear()
    reject(decision)
    assert field_tools.selection("4.20.51","amd64","CatalogOnly")["release"]=="4.20.51"
    for provider in ("Local","AAP"):
        r.decision(r.center(),"4.20.51","amd64","public","Assisted",provider,{})
        reject(r.decision,r.center(),"4.20.51","amd64","apsara","Agent-based",provider,{})
    (home/"catalog.json").write_bytes(b"{}")
    assert r.center()["status"]=="Rejected"
    del os.environ["AEVP_RELEASE_HOME"]
    assert r.center()["status"]=="Rejected"
print("PASS: TLS graph, registry index, offline transfer, lifecycle, replay and matrix admission")
