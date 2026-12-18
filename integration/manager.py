"""Install the generated CRDs and CSV namespaced RBAC into envtest, with a real service account."""
import copy
import json
import subprocess
import sys
import urllib.parse
import urllib.request
import ssl
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
import controlplane as cp
from controlplane import request, wait

ns = "operator-lab"
base = f"/apis/{cp.GROUP}/v1alpha1/namespaces/{ns}/"


def verify(admin, tmp, processes, bundle):
    manifests = bundle / "manifests"
    csv = yaml.safe_load((manifests / "aevp-operator.clusterserviceversion.yaml").read_text())
    kinds = cp.install(admin, processes, [ns, "outside"], manifests)
    assert len(kinds) == 4
    grant, = csv["spec"]["install"]["spec"]["permissions"]
    name = grant["serviceAccountName"]
    service = f"/api/v1/namespaces/{ns}/serviceaccounts"
    request(admin, service, "POST", {"metadata": {"name": name}}, 201)
    token = request(admin, service + "/" + name + "/token", "POST",
                    {"apiVersion": "authentication.k8s.io/v1", "kind": "TokenRequest",
                     "spec": {"audiences": ["https://localhost"], "expirationSeconds": 600}}, 201)
    path = tmp / "token"
    path.write_text(token["status"]["token"])
    path.chmod(0o600)
    (tmp / "ca.crt").write_bytes((tmp / "ca.pem").read_bytes())
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=str(tmp / "ca.crt"))))
    client.addheaders = [("Authorization", "Bearer " + path.read_text())]
    rbac = f"/apis/rbac.authorization.k8s.io/v1/namespaces/{ns}/"
    request(admin, rbac+"roles", "POST", {"metadata": {"name": name}, "rules": grant["rules"]}, 201)
    request(admin, rbac+"rolebindings", "POST", {"metadata": {"name": name},
            "subjects": [{"kind": "ServiceAccount", "namespace": ns, "name": name}],
            "roleRef": {"apiGroup": "rbac.authorization.k8s.io", "kind": "Role", "name": name}}, 201)
    wait(lambda: all("items" in request(client, base+p) for p in kinds.values()), processes)
    for url in [base.replace(ns, "outside")+"assessments", f"/api/v1/namespaces/{ns}/secrets",
                "/apis/security.openshift.io/v1/securitycontextconstraints", "/api/v1/nodes", rbac+"roles"]:
        request(client, url, expected=403)
    docs = json.loads(csv["metadata"]["annotations"]["alm-examples"])
    for obj in docs:
        request(admin, base+kinds[obj["kind"]], "POST", obj, 201)
    def resource(kind):
        return base + kind + "/public-lab"

    run = resource("validationruns")
    report = resource("evidencereports")
    initial = request(admin, run)
    request(client, run, expected=403)
    request(client, run, "PUT", initial, 403)
    request(client, run, "DELETE", expected=403)
    request(client, base+"validationruns", "POST", docs[2], 403)
    foreign = copy.deepcopy(docs[2])
    foreign["metadata"] = {"name": "unmanaged"}
    foreign_path = base + "validationruns/unmanaged"
    request(admin, base+"validationruns", "POST", foreign, 201)
    def cycle():
        cmd = ["node", ROOT/"integration/manager.cjs", str(urllib.parse.urlsplit(cp.url).port), tmp, ns]
        result = subprocess.run(cmd, text=True, capture_output=True, timeout=25)
        assert result.returncode == 0, result.stderr
        return int(result.stdout)
    assert cycle() > 0
    assert request(admin, run)["status"]["phase"] == "Pending"
    request(client, run+"/status", "PUT", initial, 409)
    assert cycle() > 0
    assert request(admin, run)["status"]["phase"] == "AwaitingApproval"
    assert request(admin, resource("assessments"))["status"]["phase"] == "Ready"
    assert cycle() == 0
    assert "status" not in request(admin, foreign_path)
    obj = request(admin, run)
    obj["spec"]["cancel"] = True
    request(admin, run, "PUT", obj)
    assert cycle() == 2 and cycle() == 0
    status = request(admin, report)["status"]
    assert status["outcome"] == "Cancelled" and status["verdict"] == "NOT_TESTED"
    assert not status["liveEvidence"] and status["runUID"] == initial["metadata"]["uid"]
    assert request(admin, run)["status"]["observedGeneration"] == 2
    request(admin, run, "DELETE")
    request(admin, base+"validationruns", "POST", docs[2], 201)
    cycle()
    cycle()
    assert request(admin, report)["status"] == status
    private = list(yaml.safe_load_all((ROOT / "config/samples/apsara-lab.yaml").read_text()))
    for obj in private:
        obj["metadata"] = {"name": "apsara-lab", "labels": {cp.GROUP+"/managed": "true"}}
        request(admin, base+kinds[obj["kind"]], "POST", obj, 201)
    cycle()
    cycle()
    pending = base + "evidencereports/apsara-lab"
    original = request(admin, pending)["status"]["runUID"]
    assert request(admin, base+"validationruns/apsara-lab")["status"]["phase"] == "AwaitingApproval"
    request(admin, base+"validationruns/apsara-lab", "DELETE")
    request(admin, base+"validationruns", "POST", private[2], 201)
    cycle()
    cycle()
    replaced = request(admin, pending)["status"]
    assert replaced["conditions"][0]["reason"] == "RunReplaced" and replaced["runUID"] == original
    assert cycle() == 0
    print("PASS: real service account, four bundled CRDs, status only, 403/409, opt-in, restart, cancellation and UID binding")


with cp.local_api(Path(sys.argv[1])) as (admin, viewer, processes):
    verify(admin, viewer.profile_dir, processes, Path(sys.argv[2]))
