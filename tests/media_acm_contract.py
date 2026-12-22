"""Use real producer and witness playbooks with a loopback-only read fixture."""
import hashlib
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
import json
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import sys
from threading import Thread

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


def exercise(lab,env):
    for name in ("media-dependencies.yml","media-checkpoint.yml"):
        shutil.copyfile(name,lab/name)
    subprocess.run([sys.executable,"enterprise/cert.py",lab],check=True)
    prefix = "aevp.sammzhu.github.io/"
    calls = []
    report = json.loads((lab/"receipt").read_bytes())["body"]
    class Hub(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass
        def do_GET(self):
            calls.append(self.path)
            domain = self.path.split("/")[-1]
            assert self.path=="/apis/cluster.open-cluster-management.io/v1/managedclusters/"+domain
            assert self.headers["Authorization"]=="Bearer fixture"
            release = report["releases"][domain]
            labels = {prefix+"tenant":"north",prefix+"domain":domain,prefix+"arch":"amd64"}
            annotations = {prefix+"maintenance-release":release,prefix+"rollback-release":release}
            conditions = [dict(type=k,status="True") for k in ("ManagedClusterJoined","ManagedClusterConditionAvailable")]
            meta = dict(name=domain,uid="uid-"+domain,labels=labels,annotations=annotations)
            data = dict(apiVersion="cluster.open-cluster-management.io/v1",kind="ManagedCluster",
                        metadata=meta,spec=dict(hubAcceptsClient=True),status=dict(conditions=conditions,
                            clusterClaims=[dict(name="version.openshift.io",value="4.20.50")]))
            self.send_response(200)
            self.send_header("Content-Type","application/json")
            self.end_headers()
            self.wfile.write(json.dumps(data).encode())
    packet = lab/"acm-feed"
    token = lab/"hub-token"
    token.write_text("fixture")
    token.chmod(0o600)
    directory = lab/"checkpoint"
    directory.mkdir(mode=0o700)
    pair = dict(report=str(lab/"receipt"),index=str(lab/"index"))
    bindings = {d+"/"+d:dict(uid="uid-"+d,arch="amd64",maintenance=pair,rollback=pair)
                for d in ("public","apsara")}
    cfg = dict(feed=dict(path=str(packet),trust=str(lab/"trust"),clusters=list(bindings)),
               acm=dict(trust=str(lab/"report"),bindings=bindings),
               checkpoint=dict(directory=str(directory),trust=str(lab/"witness.pem")))
    def play(name,success=True,**args):
        cli = Path(sys.executable).with_name("ansible-playbook")
        options = dict(media_tenant="north",media_continuity=dict(north=cfg),**args)
        run = subprocess.run([cli,"-i","localhost,",name+".yml","-e",json.dumps(options)],
                             env=env,cwd=lab,text=True,capture_output=True,timeout=80)
        assert (run.returncode==0)==success,run.stdout[-1050:]+run.stderr[-200:]
    with ThreadingHTTPServer(("127.0.0.1",0),Hub) as server:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(lab/"tls.pem",lab/"tls.key")
        server.socket = ctx.wrap_socket(server.socket,server_side=True)
        Thread(target=server.serve_forever,daemon=True).start()
        reader = dict(origin="https://127.0.0.1:"+str(server.server_port),ca=str(lab/"tls.pem"),token=str(token))
        args = dict(acm_reader=reader,cluster_signer=str(lab/"key"))
        play("media-dependencies",cluster_revision=1,**args)
        assert len(calls)==2
        assert sorted(p.rsplit("/",1)[-1] for p in calls)==["apsara","public"]
        bindings["public/public"]["uid"]="other"
        play("media-dependencies",False,cluster_revision=2,**args)
        bindings["public/public"]["uid"]="uid-public"
        server.shutdown()
    witness = Ed25519PrivateKey.generate()
    private = lab/"witness.key"
    private.write_bytes(witness.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,
                                               serialization.NoEncryption()))
    private.chmod(0o600)
    (lab/"witness.pem").write_bytes(witness.public_key().public_bytes(serialization.Encoding.PEM,
                                                                   serialization.PublicFormat.SubjectPublicKeyInfo))
    def approve(success):
        play("media-checkpoint",success,checkpoint_signer=str(private),cluster_revision=1,
             approved_sha256=hashlib.sha256(packet.read_bytes()).hexdigest())
    approve(True)
    data = json.loads(packet.read_bytes())
    keys = data["body"]["clusters"]["apsara/apsara"]["rollback"]["digests"]
    assert len(keys)>15
    keys.pop()
    from releases import encode
    producer = serialization.load_pem_private_key((lab/"key").read_bytes(),password=None)
    data["signature"] = producer.sign(encode(data["body"])).hex()
    packet.write_bytes(encode(data))
    # Use a new empty witness so rejection must come from graph validation.
    empty = lab/"second"
    empty.mkdir(mode=0o700)
    cfg["checkpoint"]["directory"]=str(empty)
    approve(False)
    assert not any(empty.iterdir())
    print("PASS: ACM GET scope, domain and UID, independent checkpoint and signed incomplete rollback refusal")
