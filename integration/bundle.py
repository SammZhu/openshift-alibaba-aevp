"""Validate the exact offline delivery boundary. No kubeconfig, registry or cluster access."""
import copy
import json
import sys
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[1]
GROUP = "aevp.sammzhu.github.io"
KINDS = ["assessments","installationplans","validationruns","evidencereports","aevpplatforms","platformintegrations","credentialbindings","platformhealthchecks","platforminitializations","applicationdeliveries","applicationreleases"]
INTERNAL = ["approvalrecords", "executionrequests"]


def require(condition, hint):
    if not condition:
        raise ValueError(hint)


def check(csv, image):
    spec = csv["spec"]
    annotations = csv["metadata"]["annotations"]
    require(annotations["containerImage"] == image and
            spec["relatedImages"] == [dict(name="manager", image=image)], "image reference drift")
    require([m["type"] for m in spec["installModes"] if m["supported"]] == ["OwnNamespace"], "scope")
    install = spec["install"]["spec"]
    require(set(install) == {"permissions", "deployments"}, "unexpected privileges")
    require(install["permissions"] == [{"serviceAccountName": "aevp-operator", "rules": [
        dict(apiGroups=[GROUP], resources=KINDS, verbs=["list"]),
        dict(apiGroups=[GROUP], resources=[p+"/status" for p in KINDS], verbs=["update"]),
        dict(apiGroups=[""], resources=["configmaps"], resourceNames=["aevp-approvals","aevp-reviewers"], verbs=["get"]),
        dict(apiGroups=["coordination.k8s.io"], resources=["leases"], verbs=["create"]),
        dict(apiGroups=["coordination.k8s.io"], resources=["leases"], resourceNames=["aevp-operator"], verbs=["get","update"]),
        dict(apiGroups=[GROUP], resources=INTERNAL, verbs=["get","create"])
    ]}], "RBAC drift")
    deployment, = install["deployments"]
    require(deployment["spec"]["replicas"] == 2 and deployment["spec"]["strategy"]["type"] == "RollingUpdate", "replica policy")
    pod = deployment["spec"]["template"]["spec"]
    require(set(pod) == {"containers", "serviceAccountName", "automountServiceAccountToken",
                         "terminationGracePeriodSeconds", "securityContext"}, "additional pod access")
    require(pod["serviceAccountName"] == "aevp-operator" and pod["automountServiceAccountToken"] is True, "service account")
    require(pod["securityContext"] == {"runAsNonRoot": True, "seccompProfile": {"type": "RuntimeDefault"}}, "pod context")
    container, = pod["containers"]
    require(container["image"] == image, "manager image drift")
    require(container["securityContext"] == {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                                             "capabilities": {"drop": ["ALL"]}}, "container context")
    require(container["readinessProbe"]["httpGet"] == {"path": "/readyz", "port": 8081} and
            container["livenessProbe"]["httpGet"] == {"path": "/livez", "port": 8081}, "probes")


def verify(bundle, image):
    require({p.relative_to(bundle).as_posix() for p in bundle.rglob("*") if not p.is_dir()} ==
            {"manifests/aevp-operator.clusterserviceversion.yaml", "metadata/annotations.yaml"} |
            {f"manifests/{k}.{GROUP}.crd.yaml" for k in KINDS + INTERNAL}, "unexpected or missing bundle file")
    require(not any(p.is_symlink() for p in bundle.rglob("*")), "unsafe link")
    csv = yaml.safe_load((bundle / "manifests/aevp-operator.clusterserviceversion.yaml").read_text())
    check(csv, image)
    examples = json.loads(csv["metadata"]["annotations"]["alm-examples"])
    owned = csv["spec"]["customresourcedefinitions"]["owned"]
    require(len(owned) == len(KINDS + INTERNAL) and
            json.loads(csv["metadata"]["annotations"]["operators.operatorframework.io/internal-objects"]) ==
            [k+"."+GROUP for k in INTERNAL] and
            {o["kind"] for o in examples} == {o["kind"] for o in owned[:len(KINDS)]},
            "incomplete owned resources")
    for kind, descriptor in zip(KINDS + INTERNAL, owned):
        name = f"{kind}.{GROUP}"
        raw = (bundle / f"manifests/{name}.crd.yaml").read_bytes()
        folder = "packaging/records" if kind in INTERNAL else "config/crd"
        require(raw == (ROOT / folder / f"{kind}.yaml").read_bytes(), "CRD mismatch")
        spec = yaml.safe_load(raw)["spec"]
        require(spec["scope"] == "Namespaced" and ("status" in spec["versions"][0].get("subresources", {})) == (kind != "approvalrecords"), "unsafe CRD")
        require(descriptor["name"] == name and spec["names"]["kind"] == descriptor["kind"], "kind")
    for obj in examples:
        require(obj["spec"]["mode"] == "Simulation" and obj["metadata"]["labels"][GROUP+"/managed"] == "true"
                and "namespace" not in obj["metadata"] and "status" not in obj, "unsafe example")
    for change in ["cluster", "secret", "privileged", "host", "tag", "approval", "lease", "ledger", "replicas"]:
        bad = copy.deepcopy(csv)
        install = bad["spec"]["install"]["spec"]
        pod = install["deployments"][0]["spec"]["template"]["spec"]
        if change == "cluster":
            install["clusterPermissions"] = install["permissions"]
        if change == "secret":
            install["permissions"][0]["rules"][0]["resources"].append("secrets")
        if change == "privileged":
            pod["containers"][0]["securityContext"]["privileged"] = True
        if change == "host":
            pod["hostNetwork"] = True
        if change == "approval":
            install["permissions"][0]["rules"][2]["verbs"].append("update")
        if change == "lease":
            del install["permissions"][0]["rules"][4]["resourceNames"]
        if change == "ledger":
            install["permissions"][0]["rules"][5]["verbs"].append("delete")
        if change == "replicas":
            install["deployments"][0]["spec"]["replicas"] = 1
        if change == "tag":
            pod["containers"][0]["image"] = "example.invalid/operator:latest"
        try:
            check(bad, image)
        except ValueError:
            continue
        raise AssertionError(change)
    print("PASS: exact namespaced permissions, Pod security, CRD and image consistency, nine negative cases")


if __name__ == "__main__":
    verify(Path(sys.argv[1]), sys.argv[2])
