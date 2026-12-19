"""Install the generated CRDs and CSV namespaced RBAC into envtest, with a real service account."""
import copy
from contextlib import nullcontext
from datetime import datetime, timezone, timedelta
import json
import subprocess
import sys
import urllib.parse
import urllib.request
import ssl
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))
import controlplane as cp
from controlplane import request, wait
from aap_mock import exercise

ns = "operator-lab"
base = f"/apis/{cp.GROUP}/v1alpha1/namespaces/{ns}/"


def verify(admin, viewer, processes, bundle):
    tmp = viewer.profile_dir
    manifests = bundle / "manifests"
    csv = yaml.safe_load((manifests / "aevp-operator.clusterserviceversion.yaml").read_text())
    kinds = cp.install(admin, processes, [ns, "outside"], manifests)
    assert len(kinds) == 13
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
    wait(lambda: all("items" in request(client, base+p) for p in kinds.values() if p not in {"approvalrecords", "executionrequests"}), processes)
    for url in [base.replace(ns, "outside")+"assessments", f"/api/v1/namespaces/{ns}/secrets",
                "/apis/security.openshift.io/v1/securitycontextconstraints", "/api/v1/nodes", rbac+"roles"]:
        request(client, url, expected=403)
    docs = json.loads(csv["metadata"]["annotations"]["alm-examples"])
    for obj in docs:
        request(admin, base+kinds[obj["kind"]], "POST", obj, 201)
    maps = f"/api/v1/namespaces/{ns}/configmaps"
    approvals = maps+"/aevp-approvals"
    request(admin, maps, "POST", {"metadata":{"name":"aevp-approvals"}}, 201)
    request(client, approvals, "PUT", request(admin, approvals), 403)
    request(client, maps+"/another", expected=403)
    request(client, maps, expected=403)
    request(client, f"/apis/coordination.k8s.io/v1/namespaces/{ns}/leases/other", expected=403)
    reviewer = yaml.safe_load((ROOT/"packaging/reviewer.yaml").read_text())
    request(admin, rbac+"roles", "POST", reviewer, 201)
    request(admin, rbac+"rolebindings", "POST", {"metadata":{"name":"review"},
            "subjects":[{"kind":"User","name":"reader","apiGroup":"rbac.authorization.k8s.io"}],
            "roleRef":{"apiGroup":"rbac.authorization.k8s.io","kind":"Role","name":"aevp-reviewer"}}, 201)
    wait(lambda: request(viewer, approvals)["metadata"]["uid"], processes)
    request(viewer, maps+"/other", expected=403)
    private_key = tmp/"review.key"
    subprocess.run(["openssl","genpkey","-algorithm","RSA","-pkeyopt","rsa_keygen_bits:3072",
                    "-out",private_key], check=True, stderr=subprocess.DEVNULL)
    public = subprocess.check_output(["openssl","pkey","-in",private_key,"-pubout"], text=True)
    trust = request(admin, maps, "POST", {"metadata":{"name":"aevp-reviewers"},"data":{"reader":public}}, 201)
    request(viewer, maps+"/aevp-reviewers", "PUT", trust, 403)
    request(client, maps+"/aevp-reviewers", "PUT", trust, 403)

    def decide(target, action, expires=300, forge=False):
        obj = request(admin, target)
        uid = obj["metadata"]["uid"]
        now = datetime.now(timezone.utc)
        decision = dict(namespace=ns, uid=uid, kind=obj["kind"], decision=action,
                        planDigest=obj["spec"].get("planDigest") or obj["status"]["planDigest"],
                        issuedAt=(now-timedelta(seconds=5)).isoformat(),
                        expiresAt=(now+timedelta(seconds=expires)).isoformat())
        cm = request(viewer, approvals)
        decision.update(reviewer="reader", sourceUID=cm["metadata"]["uid"])
        signed = subprocess.check_output(["node",ROOT/"operator/reviewer.cjs",private_key],
            input=json.dumps(decision),text=True).strip()
        cm.setdefault("data", {})[uid] = signed.replace('"reader"', '"untrusted"') if forge else signed
        request(viewer, approvals, "PUT", cm)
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
    def cycle(*args):
        cmd = ["node", ROOT/"integration/manager.cjs", str(urllib.parse.urlsplit(cp.url).port), tmp, ns, *args]
        if not args:
            cmd.append(leader)
        result = subprocess.run(cmd, text=True, capture_output=True, timeout=25)
        if args and args[-1] == "drop":
            assert result.returncode == 1 and result.stderr.strip() == "504", result.stderr
            return
        assert result.returncode == 0, result.stderr
        return int(result.stdout)
    request(viewer, run+"/status", "PUT", initial, 403)
    # Race two fresh processes against a missing Lease. Exactly one may write.
    cmd = ["node", ROOT/"integration/manager.cjs", str(urllib.parse.urlsplit(cp.url).port), tmp, ns]
    contenders = [subprocess.Popen(cmd+[identity], text=True, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE) for identity in ["first", "standby"]]
    results = [proc.communicate(timeout=25) for proc in contenders]
    assert all(proc.returncode == 0 for proc in contenders), results
    counts = [int(out) for out, err in results]
    assert min(counts) == -1 and max(counts) > 0, counts
    leader, standby = ("first","standby") if counts[0] > 0 else ("standby","first")
    assert cycle(standby) == -1
    assert request(admin, run)["status"]["phase"] == "Pending"
    request(client, run+"/status", "PUT", initial, 409)
    assert cycle() > 0
    assert request(admin, run)["status"]["phase"] == "AwaitingApproval"
    assert request(admin, resource("assessments"))["status"]["phase"] == "Ready"
    assert cycle() == 0
    assert "status" not in request(admin, foreign_path)
    platform = request(admin, base+"aevpplatforms/lab")["status"]
    assert platform["phase"] == "Ready"
    for path in ["platformintegrations/fleet","credentialbindings/fleet-access","platformhealthchecks/health",
                 "applicationdeliveries/storefront"]:
        assert request(admin, base+path)["status"]["phase"] == "Ready", path
    init = base + "platforminitializations/"
    assert request(admin, init+"initialize")["status"]["phase"] == "Blocked"
    fresh = copy.deepcopy(docs[8])
    fresh["metadata"]["name"] = "current"
    fresh["spec"]["planDigest"] = platform["activePlan"]
    request(admin, init, "POST", fresh, 201)
    cycle()
    assert request(admin, init+"current")["status"]["phase"] == "AwaitingApproval"
    decide(init+"current", "Approve")
    decide(run, "Approve", -1)
    if shared:
        from enterprise.stream import checkpoint
        def streaming():
            if follower.error:
                raise follower.error
            try:
                return checkpoint()[0]["count"] >= 2
            except ValueError:
                return False
        wait(streaming, processes)
    cycle()
    audit = base+"approvalrecords"
    records = request(admin, audit)["items"]
    assert {(r["spec"]["targetKind"], r["spec"]["result"]) for r in records} == {
        ("PlatformInitialization", "Approve"), ("ValidationRun", "Expired")}
    assert all(r["spec"]["reviewer"] == "reader" and len(r["spec"]["keyHash"]) == 64 for r in records)
    assert cycle() == 0 and len(request(admin, audit)["items"]) == 2
    entry = next(r for r in records if r["spec"]["result"] == "Expired")
    saved = audit + "/" + entry["metadata"]["name"]
    request(client, audit, expected=403)
    request(client, saved, "DELETE", expected=403)
    request(client, saved, "PUT", entry, 403)
    request(viewer, audit, "POST", entry, 403)
    changed = copy.deepcopy(entry)
    changed["spec"]["result"] = "Approve"
    request(admin, saved, "PUT", changed, 422)
    assert request(admin, init+"current")["status"]["phase"] == "Complete"
    assert request(admin, run)["status"]["conditions"][0]["reason"] == "ApprovalExpired"
    decide(run, "Approve", forge=True)
    cycle()
    assert request(admin, run)["status"]["conditions"][0]["reason"] == "ApprovalInvalid"
    invalid = next(r for r in request(admin,audit)["items"] if r["spec"]["result"] == "Invalid")
    assert "reviewer" not in invalid["spec"]
    # An unrelated update must not change the actor of an earlier signed entry.
    extra = request(admin, approvals)
    extra["data"]["unrelated"] = "REDACT-ME"
    request(admin, approvals, "PUT", extra)
    cycle()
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
    # A fresh chain proves the delivery was part of the approved plan.
    release = base+"applicationreleases/storefront-v2"
    assert request(admin, release)["status"]["phase"] == "Blocked"
    request(admin, release, "DELETE")
    request(admin, base+"applicationreleases", "POST", next(d for d in docs if d["kind"] == "ApplicationRelease"), 201)
    request(admin, report, "DELETE")
    request(admin, base+"evidencereports", "POST", docs[3], 201)
    cycle()
    assert request(admin, saved)["spec"] == entry["spec"]
    decide(run, "Approve")
    cycle()
    started = request(admin, run)["status"]
    assert started["phase"] == "Running"
    assert cycle(standby, "advance") > 0
    assert cycle() == -1
    assert cycle(standby) == 0
    assert request(admin, run)["status"]["jobID"] == started["jobID"]
    assert request(admin, release)["status"]["phase"] == "Healthy"
    proof = request(admin, report)["status"]
    assert proof["outcome"] == "Succeeded" and not proof["liveEvidence"] and proof["verdict"] == "NOT_TESTED"
    other = base+"validationruns/apsara-lab"
    decide(other, "Approve")
    cycle(standby)
    assert request(admin, other)["status"]["phase"] == "Running"
    decide(other, "Revoke")
    cycle(standby)
    assert request(admin, other)["status"]["phase"] == "Cancelled"
    request(admin, other, "DELETE")
    request(admin, base+"validationruns", "POST", private[2], 201)
    cycle(standby)
    cycle(standby)
    assert request(admin, other)["status"]["phase"] == "AwaitingApproval"
    decide(other, "Reject")
    cycle(standby)
    assert request(admin, other)["status"]["phase"] == "Cancelled"
    request(admin, base+"credentialbindings/fleet-access", "DELETE")
    cycle(standby)
    assert request(admin, base+"platformhealthchecks/health")["status"]["phase"] == "Blocked"
    assert request(admin, init+"current")["status"]["phase"] == "Blocked"
    assert {"Reject", "Revoke", "Approve", "Expired"} <= {
        r["spec"]["result"] for r in request(admin, audit)["items"]}

    # A third identity may write only the receipt. No jobs run on this host.
    role = yaml.safe_load((ROOT/"packaging/executor.yaml").read_text())
    actor = role["metadata"]["name"]
    request(admin, service, "POST", {"metadata":{"name":actor}}, 201)
    token = request(admin, service+"/"+actor+"/token", "POST",
                    {"apiVersion":"authentication.k8s.io/v1","kind":"TokenRequest",
                     "spec":{"audiences":["https://localhost"],"expirationSeconds":600}}, 201)
    executor = urllib.request.build_opener(urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=str(tmp/"ca.crt"))))
    executor.addheaders = [("Authorization", "Bearer "+token["status"]["token"])]
    request(admin, rbac+"roles", "POST", role, 201)
    request(admin, rbac+"rolebindings", "POST", {"metadata":{"name":actor},
            "subjects":[{"kind":"ServiceAccount","namespace":ns,"name":actor}],
            "roleRef":{"apiGroup":"rbac.authorization.k8s.io","kind":"Role","name":actor}}, 201)
    queue = base+"executionrequests"
    wait(lambda: "items" in request(executor, queue), processes)
    request(executor, approvals, expected=403)
    request(executor, audit, expected=403)
    request(executor, base+"validationruns", expected=403)
    request(executor, run+"/status", "PUT", initial, 403)
    request(client, queue, expected=403)
    for index, expected in enumerate(["Succeeded", "Failed", "Cancelled", "InvalidReceipt"], 1):
        sample = copy.deepcopy(private[2])
        sample["metadata"]["name"] = f"external-{index}"
        sample["spec"]["executor"] = "ExternalSimulation"
        target = base+"validationruns/"+sample["metadata"]["name"]
        created = request(admin, base+"validationruns", "POST", sample, 201)
        del created["spec"]["executor"]
        request(admin, target, "PUT", created, 422)
        cycle(standby)
        cycle(standby)
        decide(target, "Approve")
        cycle(standby)
        assert request(admin, target)["status"]["phase"] == "Running"
        if index == 1:
            cycle(standby, "drop")
            assert "requestUID" not in request(admin, target)["status"]
            lost, = request(executor, queue)["items"]
            cycle(leader, "advance")
            leader, standby = standby, leader
            assert cycle(leader) == -1
            assert request(admin, target)["status"]["requestUID"] == lost["metadata"]["uid"]
        else:
            cycle(standby)
        status = request(admin, target)["status"]
        assert status["conditions"][0]["reason"] == "WaitingForReceipt"
        assert cycle(standby) == 0
        requests = request(executor, queue)["items"]
        assert len(requests) == index
        item = next(r for r in requests if r["metadata"]["uid"] == status["requestUID"])
        assert item["spec"]["jobID"] == status["jobID"] and item["spec"]["approval"] == status["approvalRef"]
        path = queue+"/"+item["metadata"]["name"]
        request(client, path+"/status", "PUT", item, 403)
        request(viewer, path+"/status", "PUT", item, 403)
        request(executor, queue, "POST", item, 403)
        request(executor, path, "DELETE", expected=403)
        def revoke():
            decide(target, "Revoke")
            cycle(standby)
        def read_run():
            return request(executor, base+"validationruns/"+item["spec"]["runName"])
        item["status"] = exercise(tmp / sample["metadata"]["name"], item, expected, revoke, read_run)
        if expected == "InvalidReceipt":
            item["status"]["requestUID"] = "foreign"
        acknowledged = request(executor, path+"/status", "PUT", item)
        request(executor, path+"/status", "PUT", item, 409)
        acknowledged["status"]["outcome"] = "Succeeded" if item["status"]["outcome"] == "Failed" else "Failed"
        request(executor, path+"/status", "PUT", acknowledged, 422)
        del acknowledged["status"]
        request(executor, path+"/status", "PUT", acknowledged, 422)
        cycle(standby)
        result = request(admin, target)["status"]
        assert result["phase"] == ("Failed" if expected == "InvalidReceipt" else expected), result
        assert result["requestUID"] == status["requestUID"] and cycle(standby) == 0
    if len(sys.argv) > 3:
        from audit import snapshot
        evidence = snapshot(tmp/"events.jsonl", request(admin, audit)["items"], ns)
        assert any(e["actor"] == e["reviewer"] == "reader" for e in evidence["observations"])
        assert all(e["actor"] == "reader" for e in evidence["observations"])
        assert any(e["actor"] == "test" for e in evidence["updates"])
        assert "signature" not in json.dumps(evidence) and "REDACT-ME" not in json.dumps(evidence)
        if shared:
            # Flush and replay from byte zero to exercise duplicate delivery.
            from enterprise.stream import Follower
            Follower(tmp/"events.jsonl").poll()
            mark, rows = checkpoint()
            assert rows == evidence["updates"]
            evidence["stream"] = mark
        Path(sys.argv[3]).write_text(json.dumps(evidence, sort_keys=True))
    print("PASS: 11 business CRDs + 2 immutable ledgers, reviewer and executor isolation, "
          "signed reviews, AAP lost acknowledgement and cancellation, 403/409/422, expiry, rejection, revocation, takeover, durable receipts and late results")


shared = sys.argv[4:] == ["--stream"]
if shared:
    from enterprise.stream import Follower
with cp.local_api(Path(sys.argv[1]), audit=True) as (admin, viewer, processes):
    with (Follower(viewer.profile_dir/"events.jsonl") if shared else nullcontext()) as follower:
        verify(admin, viewer, processes, Path(sys.argv[2]))
