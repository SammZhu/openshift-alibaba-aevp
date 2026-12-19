"""Compose unpublished OCI index descriptors from two native CI builds."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def sha(data):
    return "sha256:"+hashlib.sha256(data).hexdigest()


def require(ok):
    if not ok:
        raise ValueError("inconsistent architecture evidence")


def descriptor(raw, config, arch, expected):
    manifest = json.loads(raw)
    platform = json.loads(config)
    require(manifest["schemaVersion"] == 2 and manifest["mediaType"] == "application/vnd.oci.image.manifest.v1+json")
    require(sha(raw) == expected and sha(config) == manifest["config"]["digest"]
            and len(config) == manifest["config"]["size"])
    require(platform["architecture"] == arch and platform["os"] == "linux")
    return dict(mediaType=manifest["mediaType"], digest=expected, size=len(raw),
                platform=dict(os="linux",architecture=arch))


def assemble(root, revision, cosign, trusted):
    images = {"manager":[], "bundle":[]}
    for arch in ("amd64","arm64"):
        source = root/("operator-arch-"+arch)
        release = source/"release"
        # Temporary public keys only establish consistency within a CI evidence set.
        subprocess.run([cosign,"verify-blob","--key","cosign.pub","--trusted-root",trusted,
                        "--rekor-threshold=0","--timestamp-threshold=0","--bundle","preflight.sigstore.json",
                        "preflight.json"],check=True,cwd=release)
        receipt = json.loads((release/"preflight.json").read_bytes())
        item = receipt["candidate"]
        require(receipt["environment"] == "OFFLINE_FIXTURE" and receipt["releaseAuthorized"] is False
                and receipt["published"] is False and item["revision"] == revision
                and item["repository"] == "SammZhu/openshift-alibaba-aevp")
        for role, manifests in images.items():
            raw = (release/(role+".manifest.json")).read_bytes()
            config = (release/(role+".config.json")).read_bytes()
            sbom = (source/"supply-chain"/(role+".spdx.json")).read_bytes()
            require(sha(sbom) == item["spdx"][role])
            manifests.append(descriptor(raw,config,arch,item["subjects"][role]))
            wrong = "arm64" if arch == "amd64" else "amd64"
            for data, cpu in [(config,wrong),(config+b" ",arch)]:
                try:
                    descriptor(raw,data,cpu,item["subjects"][role])
                except ValueError:
                    continue
                raise AssertionError("platform substitution accepted")
    summary = dict(revision=revision,published=False,certification="NOT_SUBMITTED",indexes={},plannedChecks=[])
    for role, manifests in images.items():
        require(len({m["digest"] for m in manifests}) == 2)
        index = dict(schemaVersion=2,mediaType="application/vnd.oci.image.index.v1+json",manifests=manifests)
        data = json.dumps(index,sort_keys=True,separators=(",",":")).encode()
        (root/(role+".index.json")).write_bytes(data)
        summary["indexes"][role] = sha(data)
    for entry in images["manager"]:
        summary["plannedChecks"].append(["preflight","check","container","--platform",
            entry["platform"]["architecture"],"registry.example.invalid/aevp/manager@"+entry["digest"]])
    summary["plannedChecks"].append(["preflight","check","operator",
        "registry.example.invalid/aevp/bundle@"+summary["indexes"]["bundle"]])
    (root/"index-plan.json").write_text(json.dumps(summary,indent=2))
    print("PASS: amd64 and arm64 evidence, two OCI indexes, no push or submission")


if __name__ == "__main__":
    root = Path("artifacts/multiarch").resolve()
    (root/"index-plan.json").unlink(missing_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        trusted = str(Path(tmp)/"root.json")
        subprocess.run([sys.argv[2],"trusted-root","create","--out",trusted],check=True)
        assemble(root,sys.argv[1],sys.argv[2],trusted)
