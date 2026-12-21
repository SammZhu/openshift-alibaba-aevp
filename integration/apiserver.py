"""Check real admission, status writes and RBAC against an isolated API server."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from controlplane import GROUP, PREFIX, established, install, local_api, request, wait


def verify(admin, viewer, processes):
    for conditions in [None, [], [{"type":"NamesAccepted","status":"True"}],
                       [{"type":"Established","status":"False"}]]:
        assert not established({"status":{"conditions":conditions}})
    assert not established({}) and not established({"status":None})
    assert established({"status":{"conditions":[{"type":"Established","status":"True"}]}})
    plurals = install(admin, processes, ["retail-demo"])
    from media_volume import provision, inspect, claim
    from repository import Conflict
    uid = provision(admin,"retail-demo")
    assert inspect(admin,"retail-demo",uid)["phase"] != "Bound"
    try:
        inspect(admin,"retail-demo","stale")
    except Conflict:
        pass
    else:
        raise AssertionError("adopted a foreign PVC")
    path = "/api/v1/namespaces/retail-demo/persistentvolumeclaims"
    request(admin,path,"POST",claim("retail-demo"),409)
    request(viewer,path,expected=403)
    assert request(admin, "/api/v1/namespaces/retail-demo/pods")["items"] == []
    from media_volume import job
    jobs="/apis/batch/v1/namespaces/retail-demo/jobs"
    image="example.invalid/aevp/portal@sha256:"+"a"*64
    request(admin,"/api/v1/namespaces/retail-demo/serviceaccounts","POST",
            dict(apiVersion="v1",kind="ServiceAccount",metadata=dict(name="aevp-media-import"),
                 automountServiceAccountToken=False),201)
    for action in ("audit","fetch","import"):
        body=job("retail-demo","north",image,"worker-"+action,action,action=="fetch")
        result=request(admin,jobs,"POST",body,201)
        actual=request(admin,jobs+"/"+body["metadata"]["name"])
        assert actual["metadata"]["uid"]==result["metadata"]["uid"]
        spec=actual["spec"]["template"]["spec"]
        assert not spec["automountServiceAccountToken"] and spec["containers"][0]["image"]==image
        mounts=spec["containers"][0]["volumeMounts"]
        assert mounts[0]["subPath"]=="data"
        assert all(m["readOnly"] and "subPath" not in m for m in mounts if m["name"] in ("media-db","media-auth"))
        if action=="fetch":
            assert spec["volumes"][-1]["secret"]["secretName"]=="worker-fetch-auth"
        if action=="import":
            assert any(v["value"]=="/media/source/index" for v in spec["containers"][0]["env"])
        assert any(m.get("subPath")=="source" and m.get("readOnly") for m in mounts)==(action=="import")
        assert spec["volumes"][2]["secret"]["secretName"]=="aevp-media-db-north"
        request(admin,jobs,"POST",body,409)
        request(viewer,jobs,"POST",body,403)
    print("PASS: RWX claim identity, import/reader dry-run and denied viewer")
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
    lite = {}
    run(lite, "retail", "discover", {"profile":"Lite"}, validators)
    for doc in documents("retail", lite["plan"]):
        if doc["kind"] != "PlatformIntegration":
            continue
        path = PREFIX + plurals[doc["kind"]]
        assert "credentialRef" not in doc["spec"]
        request(admin, path, "POST", doc, 201)
        doc["metadata"]["name"] += "-invalid"
        doc["spec"]["credentialRef"] = "unexpected"
        request(admin, path, "POST", doc, 422)
        del doc["spec"]["credentialRef"]
        doc["spec"]["strategy"] = "Install"
        request(admin, path, "POST", doc, 422)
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
    import controlplane
    import registration
    from repository import Conflict
    folder = viewer.profile_dir / "profiles" / "north" / "temporary"
    folder.mkdir(parents=True)
    os.environ["AEVP_PROFILES"] = str(folder.parents[1])
    for src,dst in (("ca.pem","ca.pem"), ("viewer.pem","client.pem"), ("viewer.key","client.key")):
        shutil.copyfile(viewer.profile_dir / src, folder / dst)
    (folder / "client.key").chmod(0o600)
    (folder / "server").write_text(controlplane.url)
    try:
        registration.probe("north", "temporary")
        raise AssertionError("reader lacks namespace access")
    except Conflict:
        pass
    rbac = "/apis/rbac.authorization.k8s.io/v1/"
    request(admin, rbac+"clusterroles", "POST", {"metadata":{"name":"aevp-read"}, "rules":[
        {"apiGroups":[""],"resources":["namespaces"],"resourceNames":["kube-system"],"verbs":["get"]},
        {"nonResourceURLs":["/version"],"verbs":["get"]}]}, 201)
    request(admin, rbac+"clusterrolebindings", "POST", {"metadata":{"name":"aevp-read"},
            "roleRef":{"apiGroup":"rbac.authorization.k8s.io","kind":"ClusterRole","name":"aevp-read"},
            "subjects":[{"kind":"User","name":"reader","apiGroup":"rbac.authorization.k8s.io"}]}, 201)
    wait(lambda: request(viewer, "/api/v1/namespaces/kube-system")["metadata"]["uid"], processes)
    data = registration.probe("north", "temporary")
    assert data["uid"] == request(admin, "/api/v1/namespaces/kube-system")["metadata"]["uid"]
    assert data["version"].startswith("v1.33.") and data["source"] == "Kubernetes"
    request(viewer, "/api/v1/namespaces", expected=403)
    request(viewer, "/api/v1/namespaces/kube-system/secrets", expected=403)
    (folder / "client.key").chmod(0o644)
    try:
        registration.probe("north", "temporary")
        raise AssertionError("insecure permissions")
    except Conflict:
        pass
    print("PASS: mTLS read-only registration, denied namespace list and Secret access")
    print("PASS: eleven CRDs and platform statuses, Apsara reconcile, CEL, status isolation, 409 conflict, namespace RBAC and viewer denial")


with local_api(Path(sys.argv[1])) as args:
    verify(*args)
