"""Render a non-executable registry signing plan from verified local subjects."""
import hashlib
import json
from pathlib import Path
import re
import sys

import yaml


def require(value):
    if not value:
        raise ValueError("invalid signing policy or artifact binding")


def plan(policy, subjects):
    require(policy.keys() == {"repository","tag","registry","kms","issuer","workflow"})
    require(policy["repository"] == "SammZhu/openshift-alibaba-aevp" and policy["workflow"] == "release.yml")
    require(policy["issuer"] == "https://token.actions.githubusercontent.com")
    require(re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", policy["tag"]))
    require(policy["registry"] == "registry.example.invalid/aevp")
    require(re.fullmatch(r"hashivault://[a-z0-9-]{1,64}", policy["kms"]))
    require(subjects.keys() == {"manager","bundle"} and len(set(subjects.values())) == 2)
    identity = ("https://github.com/"+policy["repository"]+"/.github/workflows/"+
                policy["workflow"]+"@refs/tags/"+policy["tag"])
    plans = {}
    for method in ("kms","oidc"):
        signing = ["--key",policy["kms"]] if method == "kms" else []
        trust = signing if method == "kms" else ["--certificate-identity",identity,
                                                "--certificate-oidc-issuer",policy["issuer"]]
        jobs = []
        for image, digest in sorted(subjects.items()):
            require(re.fullmatch("sha256:[a-f0-9]{64}", digest))
            ref = policy["registry"]+"/"+image+"@"+digest
            predicate = ["--type","spdxjson"]
            jobs.extend([["cosign","sign",*signing,"--yes",ref],
                         ["cosign","verify",*trust,ref],
                         ["cosign","attest",*signing,*predicate,"--predicate",
                          "supply-chain/"+image+".spdx.json","--yes",ref],
                         ["cosign","verify-attestation",*trust,*predicate,ref]])
        plans[method] = dict(commands=jobs, idTokenPermission="write" if method == "oidc" else "none")
    return dict(rehearsal=True, releaseAuthorized=False, subjects=subjects, alternatives=plans,
                required=["protected tag","independent environment approval","match registry bytes",
                          "trusted issuer or pinned KMS key","transparency and timestamp verification"])


def check(result):
    for image, digest in result["subjects"].items():
        manifest = Path("release",image+".manifest.json").read_bytes()
        statement = json.loads(Path("supply-chain",image+".json").read_bytes())
        require("sha256:"+hashlib.sha256(manifest).hexdigest() == digest == statement["manifest"])
        sbom = image+".spdx.json"
        require("sha256:"+hashlib.sha256(Path("supply-chain",sbom).read_bytes()).hexdigest() == statement["hashes"][sbom])
    return result


if __name__ == "__main__":
    policy = yaml.safe_load(Path(sys.argv[1]).read_text())
    result = check(plan(policy, json.loads(sys.argv[2])))
    print(json.dumps(result,sort_keys=True))
