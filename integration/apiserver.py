"""Temporary loopback-only API server. Never resolve the caller's kubeconfig."""
import contextlib
import json
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

import yaml

BIN = Path(sys.argv[1])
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


def verify(admin, viewer, processes):
    wait(lambda: request(admin, "/readyz").strip() == b"ok", processes)
    request(admin, "/api/v1/namespaces", "POST", {"metadata": {"name": "retail-demo"}}, 201)
    base = "/apis/apiextensions.k8s.io/v1/customresourcedefinitions"
    plurals = {}
    for file in sorted((ROOT / "config/crd").glob("*.yaml")):
        obj = yaml.safe_load(file.read_text())
        plurals[obj["spec"]["names"]["kind"]] = file.stem
        request(admin, base, "POST", obj, 201)
        path = base + "/" + obj["metadata"]["name"]
        wait(lambda: any(c["type"] == "Established" and c["status"] == "True"
                         for c in request(admin, path)["status"]["conditions"]), processes)
    docs = list(yaml.safe_load_all((ROOT / "config/samples/public-lab.yaml").read_text()))
    docs.extend(json.loads((ROOT / "gitops/storefront.json").read_text()).values())
    sys.path.insert(0, str(ROOT / "backend"))
    sys.path.insert(0, str(ROOT / "operator"))
    from bootstrap import run, documents, PROVIDERS
    from contract import contracts
    record = {}
    validators = contracts()
    selection = {c: dict(provider=pair[1], strategy="Install") for c, pair in PROVIDERS.items()}
    run(record, "retail", "discover", {"selection": selection, "scenario": "empty"}, validators)
    for action in ("accept-plan", "initialize"):
        run(record, "retail", action, {"digest": record["plan"]["digest"]}, validators)
    docs.extend(documents("retail", record["plan"]))
    assert len(plurals) == len(set(d["kind"] for d in docs)) == 11
    for doc in docs:
        collection = PREFIX + plurals[doc["kind"]]
        wait(lambda: "items" in request(admin, collection), processes)
        status = doc.pop("status", None)
        obj = request(admin, collection, "POST", doc, 201)
        path = collection + "/" + obj["metadata"]["name"]
        if status:
            obj["status"] = status
            obj = request(admin, path+"/status", "PUT", obj)
            assert obj["status"]["phase"] == status["phase"]
        if doc["kind"] == "PlatformIntegration":
            wrong = json.loads(json.dumps(doc))
            wrong["metadata"]["name"] = "wrong-" + doc["spec"]["component"]
            wrong["spec"]["provider"] = "AWX" if doc["spec"]["component"] == "fleet" else "ACM"
            request(admin, collection, "POST", wrong, 422)
        if doc["kind"] == "ValidationRun":
            original = obj.copy()
            obj["spec"] = {**obj["spec"], "cancel": True}
            updated = request(admin, path, "PUT", obj)
            assert updated["metadata"]["generation"] == 2
            request(admin, path, "PUT", original, 409)
            updated["spec"]["cancel"] = False
            request(admin, path, "PUT", updated, 422)
        else:
            key = {"Assessment": "tenant", "InstallationPlan": "workers", "EvidenceReport": "runRef",
                   "ApplicationDelivery": "project", "ApplicationRelease": "runRef",
                   "AEVPPlatform": "tenant"}.get(doc["kind"], "platformRef")
            obj["spec"][key] = 3 if key == "workers" else "replaced"
            request(admin, path, "PUT", obj, 422)
    # Exercise the real reconciler with server-assigned UIDs and generations.
    private = list(yaml.safe_load_all((ROOT / "config/samples/apsara-lab.yaml").read_text()))
    objects = [request(admin, PREFIX + plurals[d["kind"]], "POST", d, 201) for d in private]
    names = ["assessment", "plan", "run", "report"]
    state = dict(zip(names, objects))
    state["now"] = "2026-10-20T10:00:00Z"
    for action in ["reconcile", "reconcile", "approve", "reconcile", "success"]:
        output = subprocess.run(["node", ROOT / "operator/step.cjs", action],
                                input=json.dumps(state), capture_output=True, text=True,
                                check=True, timeout=10)
        state = json.loads(output.stdout)
        for name in names:
            current = state[name]
            if "status" not in current:
                continue
            status_path = PREFIX + plurals[current["kind"]] + "/apsara-lab/status"
            state[name] = request(admin, status_path, "PUT", current)
    report = request(admin, PREFIX + "evidencereports/apsara-lab")["status"]
    assert report["outcome"] == "Succeeded" and report["verdict"] == "NOT_TESTED"
    assert report["runUID"] == objects[2]["metadata"]["uid"]
    assert report["jobID"] == state["job"]["id"]
    run = PREFIX + "validationruns/public-lab"
    obj = request(admin, run)
    obj["status"] = {"phase": "Cancelled", "observedGeneration": 2, "conditions": [{
        "type": "Ready", "status": "False", "reason": "Cancelled", "message": "test",
        "lastTransitionTime": "2026-10-20T10:00:00Z", "observedGeneration": 2}]}
    saved = request(admin, run + "/status", "PUT", obj)
    assert saved["status"] == obj["status"] and saved["metadata"]["generation"] == 2
    saved["status"]["phase"] = "Succeeded"
    assert request(admin, run, "PUT", saved)["status"]["phase"] == "Cancelled"
    rbac = "/apis/rbac.authorization.k8s.io/v1/namespaces/retail-demo/"
    request(admin, rbac+"roles", "POST", {"metadata": {"name": "observer"}, "rules": [
        {"verbs": ["get"], "apiGroups": [GROUP], "resources": ["validationruns"]}]}, 201)
    request(admin, rbac+"rolebindings", "POST", {"metadata": {"name": "reader"},
            "roleRef": {"apiGroup": "rbac.authorization.k8s.io", "kind": "Role", "name": "observer"},
            "subjects": [{"kind": "User", "name": "reader", "apiGroup": "rbac.authorization.k8s.io"}]}, 201)
    wait(lambda: request(viewer, run)["metadata"]["name"] == "public-lab", processes)
    request(viewer, run + "/status", "PUT", saved, 403)
    request(viewer, run.replace("retail-demo", "default"), expected=403)
    print("PASS: eleven CRDs and platform statuses, Apsara reconcile, CEL, status isolation, 409 conflict, namespace RBAC and viewer denial")


def stop(process):
    process.terminate()
    try:
        process.wait(timeout=8)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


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
        child = subprocess.Popen([BIN/name, *args], cwd=tmp, stdout=log, stderr=log)
        stack.callback(stop, child)
        processes.append(child)

    launch("etcd", "--data-dir=data", "--listen-client-urls="+db, "--advertise-client-urls="+db,
           "--listen-peer-urls="+peer, "--initial-advertise-peer-urls="+peer, "--initial-cluster=default="+peer)
    launch("kube-apiserver", "--etcd-servers="+db, "--secure-port="+str(port),
           "--bind-address=127.0.0.1", "--advertise-address=127.0.0.1", "--endpoint-reconciler-type=none", "--authorization-mode=RBAC",
           "--tls-cert-file=server.pem", "--tls-private-key-file=server.key", "--client-ca-file=ca.pem",
           "--service-account-issuer=https://localhost", "--service-account-key-file=server.pem",
           "--service-account-signing-key-file=server.key", "--service-cluster-ip-range=10.100.0.0/16",
           "--disable-admission-plugins=ServiceAccount", "--anonymous-auth=false")
    try:
        verify(clients[1], clients[2], processes)
    except Exception:
        print(Path(tmp, "server.log").read_text()[-1600:], file=sys.stderr)
        raise
