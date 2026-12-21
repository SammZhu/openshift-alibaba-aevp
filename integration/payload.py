"""Check the release's own ImageStream and every referenced platform image without extracting files."""
from hashlib import sha256
import json
import re
import tarfile

from cryptography.hazmat.primitives.serialization import load_pem_public_key
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from delivery import LOCK, regular, require
from readiness import CCM_REVISION, encode, fingerprint
import images

COMPANIONS = json.loads(LOCK.with_name("companion-lock.json").read_bytes())



def metadata(directory, manifest, version):
    # Supported profile: regular files, unambiguous release metadata, uncompressed or gzip layers.
    wanted = {"image-references","release-metadata"}
    result = {}
    for layer in manifest["layers"]:
        require(layer.get("mediaType","") in ("","application/vnd.oci.image.layer.v1.tar",
                "application/vnd.oci.image.layer.v1.tar+gzip","application/vnd.docker.image.rootfs.diff.tar.gzip",
                "application/vnd.docker.image.rootfs.diff.tar"))
        path = directory/layer["digest"][7:]
        with tarfile.open(path,mode="r|*") as tar:
            for entry in tar:
                name = entry.name.removeprefix("./")
                require(not name.startswith("/") and ".." not in name.split("/"))
                if name in ("","."):
                    continue
                require(not name.startswith("./") and "//" not in name and "/./" not in name)
                if name in (".wh.release-manifests",".wh..wh..opq"):
                    raise ValueError()
                if name=="release-manifests":
                    require(entry.isdir())
                if not name.startswith("release-manifests/"):
                    continue
                part = name.split("/",1)[1]
                require(not part.startswith(".wh.") and not entry.issym() and not entry.islnk())
                if part in wanted:
                    require(part not in result and entry.isfile() and not entry.sparse and 0<entry.size<=4194304)
                    result[part] = images.transfer.decode(tar.extractfile(entry).read())
        # Recheck the bytes read for metadata against the already approved manifest.
        with path.open("rb") as stream:
            require(images.transfer.digest(stream,path.stat().st_size)[:2] == (layer["digest"][7:],layer["size"]))
    release = result["release-metadata"]
    stream = result["image-references"]
    require(release["version"] == version and stream["metadata"]["name"] == version
            and stream["kind"] == "ImageStream" and stream["apiVersion"] == "image.openshift.io/v1")
    refs = {}
    for tag in stream["spec"]["tags"]:
        name, source = tag["name"],tag["from"]
        require(re.fullmatch("[a-z0-9][a-z0-9._-]{0,126}",name) and name not in refs)
        require(source["kind"] == "DockerImage" and re.fullmatch(r"[\w./:-]+@sha256:[a-f0-9]{64}",source["name"]))
        refs[name] = source["name"]
    require(refs)
    return refs


def provenance(root, arch, entries, pins, trust, report_key, builder, files=None):
    key = load_pem_public_key(regular(trust,4096))
    require(isinstance(key,Ed25519PublicKey) and key.public_bytes_raw()!=report_key.public_bytes_raw())
    require(re.fullmatch("[a-z0-9][a-z0-9._-]{1,80}",builder))
    proof = root/"provenance"
    subjects = {"capa":pins["capa"]["repo"],"csi":pins["csi"]["repo"],"ccm":"cloud-provider-alibaba-cloud"}
    exact(proof,{k+".json" for k in subjects})
    for name,repo in subjects.items():
        data=regular(proof/(name+".json"),8192)
        packet=images.transfer.decode(data)
        if files is not None:
            files.setdefault("provenance",{})[name+".json"]=[sha256(data).hexdigest(),len(data)]
        body = packet["body"]
        require(set(packet)=={"body","signature"})
        key.verify(bytes.fromhex(packet["signature"]),encode(body))
        expected = dict(format="aevp-rebuild/v1",builder=builder,domain="apsara",component=name,
                        repository=repo,revision=CCM_REVISION if name=="ccm" else pins[name]["commit"],
                        platform=arch,version=entries[name]["version"],digest=entries[name]["digest"])
        require(body==expected)
    return sha256(key.public_bytes_raw()).hexdigest()


def exact(folder,names):
    require(folder.is_dir() and not folder.is_symlink() and {f.name for f in folder.iterdir()} == set(names))


def verify(media, arch, domains, pins, trust, report_key, builder, inventory=None):
    summary = {}
    base = {"ocp","core","plugin","capa","csi","ccm"}
    companions = dict(COMPANIONS["sidecars"],bundle=pins["csi"]["tag"],catalog=pins["csi"]["tag"])
    require(all(row.keys()==base|companions.keys() for row in domains.values()))
    images.verify(media,arch,{k:{n:v[n] for n in base} for k,v in domains.items()},pins,inventory)
    common = {}
    for domain,entries in domains.items():
        folder = media/domain
        files = inventory[domain] if inventory is not None else None
        private = domain=="apsara"
        exact(folder,entries.keys()|{"payload"}|({"provenance"} if private else set()))
        for name,version in companions.items():
            row = entries[name]
            require(row.keys()=={"digest","version"} and row["version"]==version)
            locked = row["digest"]
            require(common.setdefault(name,locked)==locked and (name not in ("bundle","catalog") or locked==COMPANIONS[name]))
            images.scan(folder/name,arch,locked,inventory=files)
        require(len({v["digest"] for v in entries.values()})==len(entries))
        manifest = images.scan(folder/"ocp",arch,entries["ocp"]["digest"],manifest_only=True)
        refs = metadata(folder/"ocp",manifest,entries["ocp"]["version"])
        exact(folder/"payload",refs)
        tags = files.setdefault("payload",{}) if files is not None else None
        for name,ref in refs.items():
            images.scan(folder/"payload"/name,arch,ref.split("@")[1],inventory=tags)
        signer = provenance(folder,arch,entries,pins,trust,report_key,builder,files) if private else None
        summary[domain] = dict(version=entries["ocp"]["version"],lock=fingerprint(entries),images=len(refs),references=fingerprint(refs),
                               release=entries["ocp"]["digest"],provenance=signer,
                               components={k:entries[k]["digest"] for k in ("capa","csi","ccm")})
    return summary
