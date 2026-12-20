"""Exercise the fixed OpenShift resources against a disposable loopback mTLS server."""
from copy import deepcopy
from datetime import datetime,timezone,timedelta
from http.server import BaseHTTPRequestHandler,HTTPServer
import json
from pathlib import Path
import socket
import ssl
import sys
from threading import Thread
import tempfile
from unittest.mock import patch
from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import ec

root=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root/"integration"),str(root/"backend"),str(root)]
import cluster_health as health
from receipts import digest
from pilot_checks import rejected

v=dict(region="cn-test",cluster_name="sample",base_domain="example.test",openshift_version="4.20.50")
proof=dict(cluster=digest("pilot"),serviceAccount=digest("sa"),workers=[digest("i-1")])
def conditions(*names):
    return [dict(type=k,status="True" if k in ("Available","Ready") else "False") for k in names]
def node(i):
    master=i<3
    role="master" if master else "worker"
    return dict(metadata=dict(uid=str(i),name=str(i),labels={"node-role.kubernetes.io/"+role:""}),
                spec=dict(providerID="alicloud://cn-test.i-1" if not master else ""),status=dict(conditions=conditions("Ready")))
operators="authentication dns ingress network storage kube-apiserver etcd machine-config".split()
data={
    health.VERSION:dict(kind="ClusterVersion",metadata=dict(name="version",resourceVersion="123"),
                       spec=dict(clusterID="pilot"),status=dict(desired=dict(version="4.20.50"),
                       history=[dict(state="Completed",version="4.20.50")],conditions=conditions("Available","Progressing","Failing"))),
    health.NODES:dict(kind="NodeList",metadata={},items=[node(i) for i in range(4)]),
    health.OPERATORS:dict(kind="ClusterOperatorList",metadata={},items=[
        dict(metadata=dict(name=k,uid=k),status=dict(conditions=conditions("Available","Progressing","Degraded"))) for k in operators]),
    health.TOKEN:dict(kind="ServiceAccount",metadata=dict(name="caworkers-client",namespace="capa-system",uid="sa"))}
for key,change in ((health.VERSION,lambda r:r["spec"].update(clusterID="foreign")),
                   (health.VERSION,lambda r:r["status"]["history"][0].update(state="Partial")),
                   (health.OPERATORS,lambda r:r["items"][0]["status"]["conditions"][2].update(status="True")),
                   (health.OPERATORS,lambda r:r["items"].pop()),
                   (health.NODES,lambda r:r["items"][-1]["status"]["conditions"][0].update(status="False")),
                   (health.NODES,lambda r:r["items"][-1]["spec"].update(providerID="alicloud://cn-other.i-1")),
                   (health.NODES,lambda r:r["metadata"].update({"continue":"opaque"})),
                   (health.TOKEN,lambda r:r["metadata"].update(uid="wrong"))):
    changed=deepcopy(data)
    change(changed[key])
    rejected(lambda:health.observe(changed.__getitem__,v,proof))

seen=[]
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        assert self.connection.getpeercert()
        seen.append(self.path)
        body=json.dumps(data[self.path]).encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(body)
    def log_message(self,*args):
        pass

with tempfile.TemporaryDirectory() as tmp,HTTPServer(("127.0.0.1",0),Handler) as http:
    folder=Path(tmp).resolve()
    host="api.sample.example.test"
    cert=folder/"ca.pem"
    key=ec.generate_private_key(ec.SECP256R1())
    name=x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME,host)])
    now=datetime.now(timezone.utc)
    pem=(x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
         .serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(minutes=5))
         .not_valid_after(now+timedelta(minutes=15)).add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]),False)
         .sign(key,hashes.SHA256()).public_bytes(serialization.Encoding.PEM))
    cert.write_bytes(pem)
    (folder/"client.pem").write_bytes(pem)
    secret=folder/"client.key"
    secret.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    secret.chmod(0o600)
    ctx=ssl.create_default_context(ssl.Purpose.CLIENT_AUTH,cafile=str(cert))
    ctx.verify_mode=ssl.CERT_REQUIRED
    ctx.load_cert_chain(cert,secret)
    http.socket=ctx.wrap_socket(http.socket,server_side=True)
    Thread(target=http.serve_forever,daemon=True).start()
    connect=socket.create_connection
    def local_only(addr,*args,**kwargs):
        assert addr==(host,6443)
        return connect(http.server_address,*args,**kwargs)
    try:
        with patch.object(socket,"create_connection",local_only):
            result=health.collect(folder,v,proof,lambda:None)
            assert result["ready"] and result["workers"]==1 and result["operators"]==8
            assert seen==[health.VERSION,health.OPERATORS,health.NODES,health.TOKEN,health.VERSION]
            def stopped():
                raise ValueError("revoked")
            rejected(lambda:health.collect(folder,v,proof,stopped))
            assert len(seen)==5
    finally:
        http.shutdown()
print("PASS: mTLS GET only, cluster and instance identity, Operator health and revocation")
