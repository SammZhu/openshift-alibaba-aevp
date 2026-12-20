"""Read pinned Git blobs only. Derive small field contracts from the two controller CRDs."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import yaml

ROOT = Path(__file__).resolve().parents[1]


def extract(sources):
    def read(repo, commit, path):
        return subprocess.check_output(["git", "-C", str(sources/repo), "show", commit+":"+path])

    catalog = json.loads((ROOT/"src/catalog.json").read_bytes())
    rev = catalog["version"]
    lock = read("alibaba-openshift", rev, "ansible/vars/images.yml")
    pins = yaml.safe_load(lock)
    sys.path.insert(0,str(ROOT/"backend"))
    from readiness import CCM_IMAGE, CCM_REVISION
    assert pins["ccm_release_digest"] == CCM_IMAGE and pins["ccm_apsara_sha"] == CCM_REVISION
    assert json.loads((ROOT/"fixtures/companion-lock.json").read_bytes()) == dict(
        bundle=pins["csi_bundle_release_digest"],catalog=pins["csi_catalog_release_digest"],sidecars=pins["csi_mirror_sidecars"])
    from task_graph import compile_nodes,schedule
    paths=set()
    for domain,method in (("public","Assisted"),("public","Agent-based"),("apsara","Agent-based")):
        variables=dict(installation_method=method,ccm_enabled=True,csi_disk_enabled=True,oadp_enabled=False)
        stages=[[] for _ in range(6)]
        for row in schedule(domain=="apsara",variables,dict(sync=1,source=0,checks=1),0,5,False,True,False):
            if row["kind"]!="acm":
                stages[row["stage"]].append(row["kind"])
        target=dict(domain=domain,variables=variables,stages=stages,diskTest=True)
        paths.update(n["playbook"] for n in compile_nodes(target) if n["kind"]=="job")
    for path in paths:
        assert read("alibaba-openshift",rev,path)
    from handoff import INVENTORY
    assert hashlib.sha256(read("alibaba-openshift",rev,"ansible/inventory.yml")).hexdigest() == INVENTORY
    result = dict(source=rev, lock=hashlib.sha256(lock).hexdigest(), core=pins["capi_core_tag"],
                  plugin=pins["csi_driver_tag"], ccm=pins["ccm_image_tag"])
    for key, repo, tag, resource, manifest in [
            ("capa", "openshift-capi-alicloud", "capa_image_tag",
             "infrastructure.cluster.x-k8s.io_alibabacloudmachinetemplates", "capa-worker-machinedeployment"),
            ("csi", "alibaba-cloud-csi-operator", "csi_operator_image_tag",
             "csi.alibabacloud.com_alibabacloudcsidrivers", "04-csi-driver-cr")]:
        commit = pins[key+"_release_sha"]
        assert commit == pins[key+"_apsara_sha"]
        path = "config/crd/bases/"+resource+".yaml"
        raw = read(repo, commit, path)
        spec = yaml.safe_load(raw)["spec"]
        version, = [v for v in spec["versions"] if v["storage"]]
        sample = read("alibaba-openshift", rev, "custom_manifests/"+manifest+".yaml")
        api = spec["group"]+"/"+version["name"]
        kind = spec["names"]["kind"]
        assert ("apiVersion: "+api+"\nkind: "+kind).encode() in sample
        properties = version["schema"]["openAPIV3Schema"]["properties"]["spec"]
        fields = (["template.spec.instanceType", "template.spec.regionID"] if key == "capa"
                  else ["disk.enabled", "nas.enabled", "disk.defaultStorageClass"])
        types = {}
        for name in fields:
            field = properties
            for part in name.split("."):
                field = field["properties"][part]
            types[name] = field["type"]
        result[key] = dict(repo=repo, commit=commit, tag=pins[tag], image=pins[key+"_release_digest"],
                           crd=path, sha256=hashlib.sha256(raw).hexdigest(), apiVersion=api,
                           kind=kind, fields=types, template=hashlib.sha256(sample).hexdigest())
    return result


if __name__ == "__main__":
    print(json.dumps(extract(Path(sys.argv[1])), indent=2))
