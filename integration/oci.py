"""Inspect one local OCI archive without extracting or executing image contents."""
import hashlib
import json
import sys
import tarfile
from pathlib import Path


def require(ok, message):
    if not ok:
        raise ValueError(message)


def checksum(stream):
    return "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()


def image_digest(archive, image_id):
    with tarfile.open(archive) as tar:
        members = tar.getmembers()
        files = {m.name: m for m in members if m.isfile()}
        require(len(files) == sum(m.isfile() for m in members) and
                all(m.isfile() or m.isdir() for m in members), "ambiguous archive")

        def blob(desc):
            algorithm, value = desc["digest"].split(":")
            require(algorithm == "sha256" and len(value) == 64, "invalid digest")
            member = files["blobs/sha256/" + value]
            with tar.extractfile(member) as data:
                require(member.size == desc["size"] and checksum(data) == desc["digest"], "blob mismatch")
            return member

        descriptor, = json.load(tar.extractfile(files["index.json"]))["manifests"]
        manifest = json.load(tar.extractfile(blob(descriptor)))
        require(manifest["schemaVersion"] == 2 and manifest["config"]["digest"] == image_id, "image mismatch")
        blob(manifest["config"])
        for layer in manifest["layers"]:
            blob(layer)
        return descriptor["digest"]


def statement(image, image_id):
    require(image in ("manager", "bundle"), "unknown image")
    image_id = "sha256:" + image_id.removeprefix("sha256:")
    archive = Path("archives", image + ".tar")
    manifest = image_digest(archive, image_id)
    hashes = {}
    for suffix, key, value, entries in [("spdx", "spdxVersion", "SPDX-", "packages"),
                                        ("cdx", "bomFormat", "CycloneDX", "components")]:
        path = Path("supply-chain", f"{image}.{suffix}.json")
        raw = path.read_bytes()
        doc = json.loads(raw)
        require(doc[key].startswith(value), "wrong SBOM format")
        if suffix == "spdx":
            roots = [pkg for pkg in doc["packages"] if pkg.get("primaryPackagePurpose") == "CONTAINER"]
            require(len(roots) == 1 and roots[0]["versionInfo"] == manifest, "SPDX image mismatch")
        else:
            require(doc["metadata"]["component"]["version"] == manifest, "CycloneDX image mismatch")
        if image == "manager":
            require(any(pkg.get("name") == "nodejs" for pkg in doc[entries]), "missing Node.js RPM")
        hashes[path.name] = "sha256:" + hashlib.sha256(raw).hexdigest()
    with archive.open("rb") as stream:
        hashes[archive.name] = checksum(stream)
    return dict(scope="AEVP-local-OCI-v1", image=image, config=image_id, manifest=manifest, hashes=hashes)


if __name__ == "__main__":
    role, identity = sys.argv[1:3]
    content = json.dumps(statement(role, identity), sort_keys=True)
    if sys.argv[3:] in (["--verify"], ["--manifest"]):
        signed = Path("supply-chain", role + ".json").read_text()
        require(signed.rstrip("\n") == content, "signed artifact mismatch")
        if sys.argv[3:] == ["--manifest"]:
            with tarfile.open(Path("archives",role+".tar")) as tar:
                digest = json.loads(content)["manifest"].split(":")[1]
                raw = tar.extractfile("blobs/sha256/"+digest).read()
                require(hashlib.sha256(raw).hexdigest() == digest, "manifest drift")
                Path("release", role+".manifest.json").write_bytes(raw)
                config = json.loads(raw)["config"]["digest"]
                data = tar.extractfile("blobs/sha256/"+config.split(":")[1]).read()
                require("sha256:"+hashlib.sha256(data).hexdigest() == config, "config drift")
                Path("release", role+".config.json").write_bytes(data)
    else:
        print(content)
