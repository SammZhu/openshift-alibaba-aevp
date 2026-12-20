"""Compare immutable candidate git objects without ever substituting a release."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

import yaml

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"backend"))
from delivery import LOCK,require


def verify(root,policy):
    raw=LOCK.read_bytes()
    lock=json.loads(raw)
    projects=policy["projects"]
    require(set(policy)=={"format","live","releaseLock","projects"} and policy["live"] is False
            and policy["format"]=="aevp-source-candidate/v1" and hashlib.sha256(raw).hexdigest()==policy["releaseLock"]
            and set(projects)=={"alibaba-openshift",lock["capa"]["repo"],lock["csi"]["repo"]})
    changes=[]
    for repo,pin in projects.items():
        def git(*args):
            return subprocess.check_output(["git","-C",str(root/repo),"--no-replace-objects",*args],timeout=20)
        ref=pin["commit"]
        require(re.fullmatch("[0-9a-f]{40}",ref) and git("cat-file","-t",ref)==b"commit\n"
                and git("rev-parse",ref+"^{tree}").decode().strip()==pin["tree"])
        if repo=="alibaba-openshift":
            require(ref==lock["source"] and set(pin)=={"commit","tree"} and hashlib.sha256(git("show",ref+":ansible/vars/images.yml")).hexdigest()==lock["lock"])
            # Both installation guards must survive an update of the candidate tree.
            for path in ("playbooks/platform-managed.yml","tasks/managed_handoff.yml","tasks/worker_peak.yml","playbooks/platform-pilot.yml","tasks/pilot_network.yml","tasks/pilot_identity.yml"):
                require(git("show",ref+":ansible/"+path))
            continue
        old,=[lock[k] for k in ("capa","csi") if lock[k]["repo"]==repo]
        schema=git("show",ref+":"+old["crd"])
        require(set(pin)=={"commit","tree","schema"} and hashlib.sha256(schema).hexdigest()==pin["schema"])
        spec=yaml.safe_load(schema)["spec"]
        version,=[v for v in spec["versions"] if v["storage"]]
        require(version["served"] and spec["group"]+"/"+version["name"]==old["apiVersion"] and spec["names"]["kind"]==old["kind"])
        for path,expected in old["fields"].items():
            node=version["schema"]["openAPIV3Schema"]["properties"]["spec"]
            for part in path.split("."):
                node=node["properties"][part]
            require(node["type"]==expected)
        if pin["schema"]!=old["sha256"]:
            changes.append(repo)
    return dict(changedSchemas=changes,live=False,imageVerified=False,verdict="NOT_TESTED")


if __name__=="__main__":
    print(json.dumps(verify(Path(sys.argv[1]),json.loads(LOCK.with_name("pilot-sources.json").read_bytes()))))
