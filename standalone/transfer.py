"""Read OCI archive and Skopeo dir metadata and hash blobs without loading images."""
import hashlib
import json
from pathlib import Path
import re
import sys
import tarfile

from evidence import require, unique


def digest(stream, size):
    h = hashlib.sha256()
    payload = bytearray() if size <= 8 * 1024 * 1024 else None
    while chunk := stream.read(1024 * 1024):
        h.update(chunk)
        if payload is not None:
            payload.extend(chunk)
    return (h.hexdigest(), size, payload)


def decode(data):
    require(data is not None, "oversized image metadata")
    return json.loads(data, object_pairs_hook=unique)


def inspect(manifest, blobs, arch):
    require(manifest["schemaVersion"] == 2 and manifest["layers"], "invalid manifest")
    used = set()

    def content(ref):
        key = ref["digest"]
        require(re.fullmatch("sha256:[0-9a-f]{64}", key) and not ref.get("urls"), "invalid descriptor")
        value = blobs[key[7:]]
        require(value[0] == key[7:] and value[1] == ref["size"], "blob digest or length mismatch")
        used.add(key[7:])
        return value[2]

    config = decode(content(manifest["config"]))
    require(config["architecture"] == arch and config["os"] == "linux", "incorrect image platform")
    for ref in manifest["layers"]:
        content(ref)
    return config["config"], used


def portal(path, arch, image, base):
    require(path.is_file() and not path.is_symlink(), "invalid Portal archive")
    members = {}
    with tarfile.open(path, "r|") as archive:
        for item in archive:
            name = item.name.removeprefix("./")
            if item.isdir() and name in ("", ".", "blobs", "blobs/sha256"):
                continue
            require(item.isfile() and not item.issparse() and name not in members and
                    (name in ("index.json", "oci-layout") or re.fullmatch("blobs/sha256/[0-9a-f]{64}", name)),
                    "unexpected or duplicate OCI member")
            members[name] = digest(archive.extractfile(item), item.size)
    require(decode(members.pop("oci-layout")[2])["imageLayoutVersion"] == "1.0.0", "unknown OCI layout")
    index = decode(members.pop("index.json")[2])
    require(index["schemaVersion"] == 2 and len(index["manifests"]) == 1, "expected one Portal manifest")
    ref = index["manifests"][0]
    require(ref["annotations"]["org.opencontainers.image.ref.name"] == image, "unexpected Portal tag")
    require(re.fullmatch("sha256:[0-9a-f]{64}", ref["digest"]), "invalid manifest reference")
    raw = members.pop("blobs/sha256/" + ref["digest"][7:])
    require(raw[:2] == (ref["digest"][7:], ref["size"]), "Portal manifest mismatch")
    blobs = {key.split("/")[-1]: val for key, val in members.items()}
    cfg, used = inspect(decode(raw[2]), blobs, arch)
    require(used == blobs.keys(), "unreferenced OCI blobs")
    labels = cfg["Labels"]
    require(cfg["User"] == "1001:1001" and labels["name"] == "aevp/standalone" and
            labels["org.opencontainers.image.base.name"] == "registry.access.redhat.com/ubi10/ubi" and
            labels["org.opencontainers.image.base.digest"] == base, "unexpected Portal identity")


def postgres(folder, arch, locked):
    require(folder.is_dir() and not folder.is_symlink(), "invalid database directory")
    blobs = {}
    for path in folder.iterdir():
        require(not path.is_symlink() and path.is_file(), "non-regular database entry")
        if path.name == "version" or re.fullmatch("signature-[1-9][0-9]*", path.name):
            continue
        require(path.name == "manifest.json" or re.fullmatch("[0-9a-f]{64}", path.name),
                "unexpected database file")
        with path.open("rb") as stream:
            blobs[path.name] = digest(stream, path.stat().st_size)
    raw = blobs.pop("manifest.json")
    require("sha256:" + raw[0] == locked, "incorrect database manifest")
    cfg, used = inspect(decode(raw[2]), blobs, arch)
    require(used == blobs.keys() and cfg["Labels"]["name"] == "rhel9/postgresql-16" and
            cfg["Labels"]["com.redhat.component"] == "postgresql-16-container" and
            "POSTGRESQL_VERSION=16" in cfg["Env"], "unexpected database content")


if __name__ == "__main__":
    try:
        kind, path, arch, ref = sys.argv[1:]
        require(arch in ("amd64", "arm64"), "unsupported architecture")
        if kind == "portal":
            base = next(line.split("@")[1] for line in Path("Containerfile").read_text().splitlines()
                        if line.startswith("FROM registry.access.redhat.com/ubi10/ubi@"))
            portal(Path(path), arch, ref, base)
        elif kind == "postgres":
            postgres(Path(path), arch, ref)
        else:
            raise ValueError("unsupported image")
    except (ValueError, KeyError, TypeError, AttributeError, OSError, IndexError, StopIteration,
            RecursionError, tarfile.TarError) as exc:
        sys.exit(str(exc) if type(exc) is ValueError else "Missing or malformed offline image metadata or blob")
