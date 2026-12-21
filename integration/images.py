"""Verify offline Skopeo dir content against independently approved platform manifests or indexes."""
from pathlib import Path
import re
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"standalone"))
import transfer
from delivery import require
from readiness import CCM_IMAGE, CCM_REVISION


def scan(folder, arch, locked, manifest_only=False, inventory=None):
    require(folder.is_dir() and not folder.is_symlink())
    blobs = {}
    for path in folder.iterdir():
        require(not path.is_symlink() and path.is_file())
        if path.name == "version":
            continue
        require(path.name in ("manifest.json","index.json") or re.fullmatch("[a-f0-9]{64}",path.name))
        with path.open("rb") as stream:
            blobs[path.name] = transfer.digest(stream,path.stat().st_size)
    manifest = blobs.pop("manifest.json")
    index = blobs.pop("index.json",None)
    require("sha256:"+(index or manifest)[0] == locked)
    if index:
        obj = transfer.decode(index[2])
        require(obj["schemaVersion"] == 2)
        ref, = [r for r in obj["manifests"] if r["platform"]["os"] == "linux"
                and r["platform"]["architecture"] == arch]
        require(not ref.get("urls") and ref["digest"] == "sha256:"+manifest[0] and ref["size"] == manifest[1])
    document = transfer.decode(manifest[2])
    cfg, used = transfer.inspect(document,blobs,arch)
    require(used == blobs.keys())
    if inventory is not None:
        files = dict(blobs, **{"manifest.json":manifest})
        if index:
            files["index.json"] = index
        objects = inventory.setdefault(folder.name, {})
        for name,(digest,size,_) in files.items():
            objects[name] = [digest,size]
    if manifest_only:
        return document
    return cfg.get("Labels") or {}


def verify(media, arch, domains, pins, inventory=None):
    require(arch in ("amd64","arm64") and media.is_absolute() and media.resolve(strict=True) == media)
    public = dict(capa=pins["capa"]["image"],csi=pins["csi"]["image"],ccm=CCM_IMAGE)
    revisions = dict(capa=pins["capa"]["commit"],csi=pins["csi"]["commit"],ccm=CCM_REVISION)
    from field_tools import catalog
    versions = dict(core=pins["core"],plugin=pins["plugin"],
                    capa=pins["capa"]["tag"],csi=pins["csi"]["tag"],ccm=pins["ccm"])
    common = {}
    for domain, entries in domains.items():
        release = entries["ocp"]["version"]
        require(release in catalog())
        versions["ocp"] = release
        folder = media/domain
        require(not folder.is_symlink() and set(entries) == set(versions))
        require(len({row["digest"] for row in entries.values()}) == len(versions))
        for name,row in entries.items():
            require(set(row) == {"version","digest"} and row["version"] == versions[name])
            locked = row["digest"]
            labels = scan(folder/name,arch,locked,inventory=inventory.setdefault(domain, {}) if inventory is not None else None)
            if name == "ocp":
                continue
            if name not in public:
                require(common.setdefault(name,locked) == locked)
            elif domain == "public":
                require(locked == public[name])
            else:
                require(locked not in public.values() and
                        labels.get("org.opencontainers.image.revision") == revisions[name])
