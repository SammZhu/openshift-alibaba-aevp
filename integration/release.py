"""Check the contents of a Cosign-verified attestation against the build evidence."""
import base64
import hashlib
import json
from pathlib import Path
import sys


def check(role):
    root = Path("release")
    name = role + ".manifest.json"
    raw = (root/name).read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    source = json.loads(Path("supply-chain", role+".json").read_bytes())
    sbom = Path("supply-chain", role+".spdx.json").read_bytes()
    bundle = json.loads((root/(role+".spdx.sigstore.json")).read_bytes())
    body = json.loads(base64.b64decode(bundle["dsseEnvelope"]["payload"], validate=True))
    if (source["image"] != role or source["manifest"] != "sha256:"+digest
            or source["hashes"][role+".spdx.json"] != "sha256:"+hashlib.sha256(sbom).hexdigest()
            or body["subject"] != [{"name":name, "digest":{"sha256":digest}}]
            or body["predicateType"] != "https://spdx.dev/Document"
            or body["predicate"] != json.loads(sbom)):
        raise ValueError("release subject or SBOM mismatch")
    return source["manifest"]


if __name__ == "__main__":
    print(check(sys.argv[1]))
