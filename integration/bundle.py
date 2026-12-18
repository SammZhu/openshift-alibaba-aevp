"""Validate the exact offline delivery boundary. No kubeconfig, registry or cluster access."""
import copy
import json
import sys
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[1]
GROUP = "aevp.sammzhu.github.io"
KINDS = ["assessments", "installationplans", "validationruns", "evidencereports"]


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
        dict(apiGroups=[GROUP], resources=[p+"/status" for p in KINDS], verbs=["update"])
    ]}], "RBAC drift")
    deployment, = install["deployments"]
    require(deployment["spec"]["replicas"] == 1 and deployment["spec"]["strategy"]["type"] == "Recreate", "single writer")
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
            {f"manifests/{k}.{GROUP}.crd.yaml" for k in KINDS}, "unexpected or missing bundle file")
    require(not any(p.is_symlink() for p in bundle.rglob("*")), "unsafe link")
    csv = yaml.safe_load((bundle / "manifests/aevp-operator.clusterserviceversion.yaml").read_text())
    check(csv, image)
    examples = json.loads(csv["metadata"]["annotations"]["alm-examples"])
    owned = csv["spec"]["customresourcedefinitions"]["owned"]
    require(len(owned) == len(examples) == len(KINDS), "incomplete owned resources")
    for kind, obj, descriptor in zip(KINDS, examples, owned):
        name = f"{kind}.{GROUP}"
        raw = (bundle / f"manifests/{name}.crd.yaml").read_bytes()
        require(raw == (ROOT / f"config/crd/{kind}.yaml").read_bytes(), "CRD mismatch")
        spec = yaml.safe_load(raw)["spec"]
        require(spec["scope"] == "Namespaced" and "status" in spec["versions"][0]["subresources"], "unsafe CRD")
        require(descriptor["name"] == name and spec["names"]["kind"] == descriptor["kind"] == obj["kind"], "kind")
        require(obj["spec"]["mode"] == "Simulation" and obj["metadata"]["labels"][GROUP+"/managed"] == "true"
                and "namespace" not in obj["metadata"] and "status" not in obj, "unsafe example")
    for change in ["cluster", "secret", "privileged", "host", "tag"]:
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
        if change == "tag":
            pod["containers"][0]["image"] = "example.invalid/operator:latest"
        try:
            check(bad, image)
        except ValueError:
            continue
        raise AssertionError(change)
    print("PASS: exact namespaced permissions, Pod security, CRD and image consistency, five negative cases")


if __name__ == "__main__":
    verify(Path(sys.argv[1]), sys.argv[2])
