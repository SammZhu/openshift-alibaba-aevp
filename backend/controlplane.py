"""Temporary loopback-only API server. Never resolve the caller's kubeconfig."""
import contextlib
import json
import socket
import ssl
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
GROUP = "aevp.sammzhu.github.io"
PREFIX = f"/apis/{GROUP}/v1alpha1/namespaces/retail-demo/"


def ports(count):
    with contextlib.ExitStack() as stack:
        sockets = [stack.enter_context(socket.socket()) for _ in range(count)]
        for sock in sockets:
            sock.bind(("127.0.0.1", 0))
        return [sock.getsockname()[1] for sock in sockets]


def request(client, path, method="GET", data=None, expected=200):
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(url + path, body, {"Content-Type": "application/json"}, method=method)
    try:
        response = client.open(req, timeout=6)
    except urllib.error.HTTPError as exc:
        response = exc
    with response:
        raw = response.read()
        if response.code != expected:
            raise AssertionError((method, path, response.code, raw[:900]))
        return json.loads(raw) if raw.startswith(b"{") else raw


def wait(check, processes):
    last = None
    deadline = time.monotonic() + 35
    while time.monotonic() < deadline:
        if any(p.poll() is not None for p in processes):
            raise RuntimeError("control plane exited")
        try:
            if check():
                return
        except (OSError, AssertionError) as exc:
            last = exc
        time.sleep(0.3)
    raise TimeoutError("API server did not become ready") from last


def established(crd):
    # The API can return null conditions before the establishing controller runs.
    conditions = (crd.get("status") or {}).get("conditions") or []
    return any(c.get("type") == "Established" and c.get("status") == "True" for c in conditions)


def install(admin, processes, namespaces, crd_dir=ROOT / 'config/crd'):
    wait(lambda: request(admin, "/readyz").strip() == b"ok", processes)
    for namespace in namespaces:
        request(admin, "/api/v1/namespaces", "POST", {"metadata": {"name": namespace}}, 201)
    base = "/apis/apiextensions.k8s.io/v1/customresourcedefinitions"
    plurals = {}
    for file in sorted(crd_dir.glob("*.yaml")):
        if file.name.endswith(".clusterserviceversion.yaml"):
            continue
        obj = yaml.safe_load(file.read_text())
        plurals[obj["spec"]["names"]["kind"]] = obj["spec"]["names"]["plural"]
        request(admin, base, "POST", obj, 201)
        path = base + "/" + obj["metadata"]["name"]
        wait(lambda: established(request(admin, path)), processes)
    return plurals


def stop(process):
    process.terminate()
    try:
        process.wait(timeout=8)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


@contextlib.contextmanager
def local_api(binary_dir, audit=False):
    global url
    with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as stack:
        log = stack.enter_context(open(Path(tmp)/"server.log", "w+"))
        def openssl(*args):
            subprocess.run(["openssl", *args], cwd=tmp, check=True, stderr=subprocess.DEVNULL)

        openssl("req", "-new", "-x509", "-nodes", "-newkey", "rsa:2048", "-keyout", "ca.key",
                "-out", "ca.pem", "-days", "1", "-subj", "/CN=TestCA", "-addext", "basicConstraints=critical,CA:TRUE",
                "-addext", "keyUsage=critical,keyCertSign,cRLSign")
        Path(tmp, "ext").write_text("subjectAltName=IP:127.0.0.1\n")
        clients = []
        for name, subject in [("server", "/CN=localhost"), ("admin", "/CN=test/O=system:masters"),
                              ("viewer", "/CN=reader")]:
            openssl("req", "-new", "-nodes", "-newkey", "rsa:2048", "-keyout", name+".key",
                    "-out", name+".csr", "-subj", subject)
            openssl("x509", "-req", "-in", name+".csr", "-CA", "ca.pem", "-CAkey", "ca.key",
                    "-CAcreateserial", "-days", "1", "-out", name+".pem", "-extfile", "ext")
            ctx = ssl.create_default_context(cafile=str(Path(tmp, "ca.pem")))
            ctx.load_cert_chain(Path(tmp, name+".pem"), Path(tmp, name+".key"))
            clients.append(urllib.request.build_opener(urllib.request.ProxyHandler({}),
                           urllib.request.HTTPSHandler(context=ctx)))
        port, etcd_port, peer_port = ports(3)
        url = f"https://127.0.0.1:{port}"
        db = f"http://127.0.0.1:{etcd_port}"
        peer = f"http://127.0.0.1:{peer_port}"
        processes = []
        def launch(name, *args):
            child = subprocess.Popen([binary_dir/name, *args], cwd=tmp, stdout=log, stderr=log)
            stack.callback(stop, child)
            processes.append(child)

        launch("etcd", "--data-dir=data", "--listen-client-urls="+db, "--advertise-client-urls="+db,
               "--listen-peer-urls="+peer, "--initial-advertise-peer-urls="+peer, "--initial-cluster=default="+peer)
        audit_args = ["--audit-policy-file="+str(ROOT/"packaging/audit-policy.yaml"),
                      "--audit-log-mode=blocking-strict", "--audit-log-path="+str(Path(tmp, "events.jsonl"))] if audit else []
        launch("kube-apiserver", *audit_args, "--etcd-servers="+db, "--secure-port="+str(port),
               "--bind-address=127.0.0.1", "--advertise-address=127.0.0.1", "--endpoint-reconciler-type=none", "--authorization-mode=RBAC",
               "--tls-cert-file=server.pem", "--tls-private-key-file=server.key", "--client-ca-file=ca.pem",
               "--service-account-issuer=https://localhost", "--service-account-key-file=server.pem",
               "--service-account-signing-key-file=server.key", "--service-cluster-ip-range=10.100.0.0/16",
               "--disable-admission-plugins=ServiceAccount", "--anonymous-auth=false")
        clients[2].profile_dir = Path(tmp)
        yield clients[1], clients[2], processes


class Mirror:
    """Reconcile only objects created by this ephemeral control plane session."""
    def __init__(self, admin, processes):
        self.admin = admin
        self.kinds = install(admin, processes, ["north-demo", "south-demo"])
        self.owned = {}
        import media_volume
        self.volumes = {ns:media_volume.provision(admin,ns) for ns in ("north-demo","south-demo")}
        self.media_accounts={}
        for ns in self.volumes:
            path=f"/api/v1/namespaces/{ns}/serviceaccounts"
            account=request(admin,path,"POST",dict(apiVersion="v1",kind="ServiceAccount",
                metadata=dict(name="aevp-media-import"),automountServiceAccountToken=False),201)
            self.media_accounts[ns]=account["metadata"]["uid"]

    def volume(self, account):
        import media_volume
        ns = account+"-demo"
        return media_volume.inspect(self.admin, ns, self.volumes[ns])

    def admit_media(self,account,ident,node):
        # No scheduler in envtest. Never enable a second writer alongside the lab worker.
        import media_volume
        from media_store import require
        namespace=account+"-demo"
        self.volume(account)
        identity=request(self.admin,f"/api/v1/namespaces/{namespace}/serviceaccounts/aevp-media-import")
        require(identity["metadata"]["uid"]==self.media_accounts[namespace]
                and not identity["metadata"].get("deletionTimestamp")
                and identity.get("automountServiceAccountToken") is False)
        name="restore-"+ident
        image="example.invalid/aevp/portal@sha256:"+"0"*64
        body=media_volume.job(namespace,account,image,name,"import")
        body["spec"]["suspend"]=True
        spec=body["spec"]["template"]["spec"]
        container=spec["containers"][0]
        container["command"]=["/opt/venv/bin/ansible-playbook","-i","localhost,","backend/media-restore.yml"]
        container["args"]=["-e",json.dumps(dict(media_tenant=account,media_batch_id=ident,
            media_volume="/media/data",media_node=node))]
        container["env"].append(dict(name="AEVP_MEDIA_BATCH_"+account.upper(),value="/media/source/batch.json"))
        collection=f"/apis/batch/v1/namespaces/{namespace}/jobs"
        obj=request(self.admin,collection,"POST",body,201)
        actual=request(self.admin,collection+"/"+name)
        pod=actual["spec"]["template"]["spec"]
        require(actual["metadata"]["uid"]==obj["metadata"]["uid"] and actual["spec"]["suspend"]
                and not actual["metadata"].get("deletionTimestamp") and not pod["automountServiceAccountToken"]
                and pod["serviceAccountName"]=="aevp-media-import"
                and pod["containers"][0]["image"]==image and pod["containers"][0]["args"]==container["args"])
        return actual["metadata"]["uid"]

    def reconcile(self, documents):
        from repository import Conflict
        for doc in documents:
            metadata = doc["metadata"]
            ns = metadata["namespace"]
            collection = f"/apis/{GROUP}/v1alpha1/namespaces/{ns}/" + self.kinds[doc["kind"]]
            path = collection + "/" + metadata["name"]
            if path not in self.owned:
                obj = request(self.admin, collection, "POST", doc, 201)
                self.owned[path] = obj["metadata"]["uid"]
            obj = request(self.admin, path)
            if (obj["metadata"]["uid"] != self.owned[path] or obj["spec"] != doc["spec"]
                    or obj["metadata"].get("deletionTimestamp")):
                raise Conflict()
            if obj.get("status") != doc["status"]:
                obj["status"] = doc["status"]
                obj = request(self.admin, path+"/status", "PUT", obj)
            if obj["metadata"]["uid"] != self.owned[path] or obj["status"] != doc["status"]:
                raise Conflict()


@contextlib.contextmanager
def runtime(mode):
    if mode == "Standalone":
        yield None
    elif mode == "Operator":
        with local_api(ROOT / ".ansible/envtest/controller-tools/envtest") as (admin, _, processes):
            yield Mirror(admin, processes)
    else:
        raise ValueError("Unknown runtime")
