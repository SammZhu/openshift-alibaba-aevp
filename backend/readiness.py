"""Optional administrator attestations. No paths, URL, credentials or raw API data in the plan."""
from hashlib import sha256
import json
import os
import re
import time

from cryptography.hazmat.primitives.serialization import load_pem_public_key
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from field_tools import catalog
from delivery import LOCK, regular, require

KINDS = ("images", "aap", "payload")
DOMAINS = ("public","apsara")
CCM_IMAGE = "sha256:75c6d232be78c1ccdf1db87c75ec4afa268eef97bfd9cf0cb14f0178de8a6ee2"
CCM_REVISION = "2d9b5dc04b7c050e8cb321c698f78464640d9484"


def encode(data):
    return json.dumps(data,sort_keys=True,separators=(",",":"),allow_nan=False).encode()


def fingerprint(data):
    return sha256(encode(data)).hexdigest()


def record(kind, checks, platform, key, inventory=None):
    body = dict(kind=kind, lock=sha256(LOCK.read_bytes()).hexdigest(), platform=platform,
                checks={domain:fingerprint(values) for domain,values in checks.items()}, issued=int(time.time()))
    if kind in ("images","payload"):
        body["releases"] = {domain:(row["ocp"]["digest"] if kind=="images" else row["release"])
                            for domain,row in checks.items()}
        body["versions"] = {domain:(row["ocp"] if kind=="images" else row)["version"]
                            for domain,row in checks.items()}
    if kind=="payload":
        if inventory is not None:
            body["inventory"]=fingerprint(inventory)
        body["summary"] = checks
        body["companions"] = sha256(LOCK.with_name("companion-lock.json").read_bytes()).hexdigest()
    return encode(dict(body=body,signature=key.sign(encode(body)).hex()))


def verify(kind, path, trust):
    key = load_pem_public_key(regular(trust,4096))
    require(isinstance(key,Ed25519PublicKey))
    raw = regular(path,8192)
    packet = json.loads(raw)
    require(raw == encode(packet) and set(packet) == {"body","signature"})
    body = packet["body"]
    key.verify(bytes.fromhex(packet["signature"]),encode(body))
    fields = {"kind","checks","issued","lock","platform"}
    if kind in ("images","payload"):
        fields.update(("versions","releases"))
        require(body["releases"].keys()==body["checks"].keys() and
                all(re.fullmatch("sha256:[a-f0-9]{64}",v) for v in body["releases"].values()))
        require(body["versions"].keys()==body["checks"].keys() and all(v in catalog() for v in body["versions"].values()))
    if kind=="payload":
        fields.update(("summary","companions"))
        if "inventory" in body:
            fields.add("inventory")
            require(re.fullmatch("[a-f0-9]{64}",body["inventory"]))
        require(body["companions"] == sha256(LOCK.with_name("companion-lock.json").read_bytes()).hexdigest())
        require(body["summary"].keys() == body["checks"].keys())
        for domain,row in body["summary"].items():
            parts=row["components"]
            pins=json.loads(LOCK.read_bytes())
            public={"capa":pins["capa"]["image"],"csi":pins["csi"]["image"],"ccm":CCM_IMAGE}
            require(set(parts)==set(public) and len(set(parts.values()))==3
                    and all(re.fullmatch("sha256:[a-f0-9]{64}",s) for s in parts.values())
                    and (parts==public if domain=="public" else not set(parts.values()).intersection(public.values())))
            require(row["release"]==body["releases"][domain] and row["version"]==body["versions"][domain] and row.keys()=={"version","lock","images","references","release","provenance","components"}
                    and fingerprint(row)==body["checks"][domain] and type(row["images"]) is int and row["images"]>0
                    and re.fullmatch("sha256:[a-f0-9]{64}",row["release"])
                    and all(re.fullmatch("[a-f0-9]{64}",row[k]) for k in ("lock","references"))
                    and (re.fullmatch("[a-f0-9]{64}",row["provenance"]) if domain=="apsara" else row["provenance"] is None))
    require(set(body) == fields and kind == body["kind"])
    require(sha256(LOCK.read_bytes()).hexdigest() == body["lock"])
    require(body["platform"] in (("amd64","arm64") if kind!="aap" else ("gateway","controller")))
    require(type(body["issued"]) is int and 0 <= time.time()-body["issued"] < 3600)
    require(body["checks"] and body["checks"].keys() <= set(DOMAINS)
            and all(re.fullmatch("[a-f0-9]{64}",v) for v in body["checks"].values()))
    return dict(status="Verified",platform=body["platform"],expires=body["issued"]+3600,
                domains=sorted(body["checks"]),digest=fingerprint(packet),
                **({"inventory":body["inventory"]} if "inventory" in body else {}),
                **({"versions":body["versions"],"releases":body["releases"]} if "versions" in body else {}),**({"summary":body["summary"]} if kind=="payload" else {}))


def reports():
    trust = os.environ.get("AEVP_READINESS_TRUST")
    result = {}
    for kind in KINDS:
        path = os.environ.get("AEVP_"+kind.upper()+"_REPORT")
        try:
            result[kind] = verify(kind,path,trust) if path is not None else dict(status="Missing")
            if kind=="payload" and (os.environ.get("AEVP_MEDIA_INDEX") or "inventory" in result[kind]):
                inventory(result[kind])
        except Exception:
            result[kind] = dict(status="Rejected")
    return result


def covers(gate, domain, executor):
    return all(r["status"] == "Missing" or domain in r.get("domains",[])
               for k,r in gate["reports"].items() if k != "aap" or executor == "AAP")


def inventory(report, paths=None, *, index=None, trust=None):
    """Only accept the detached file graph paired with this exact verified report."""
    require(report["status"]=="Verified" and report["expires"]>time.time())
    raw=regular(index or os.environ["AEVP_MEDIA_INDEX"],16*1024**2)
    packet=json.loads(raw)
    body=packet["body"]
    require(encode(packet)==raw and packet.keys()=={"body","signature"} and
            body.keys()=={"format","report","files"} and body["format"]=="aevp-media/v1"
            and body["report"]==report["digest"] and set(body["files"])==set(report["domains"]))
    key=load_pem_public_key(regular(trust or os.environ["AEVP_READINESS_TRUST"],4096))
    require(isinstance(key,Ed25519PublicKey))
    key.verify(bytes.fromhex(packet["signature"]),encode(body))
    require(fingerprint(body["files"])==report["inventory"])
    result={}
    for domain,images in body["files"].items():
        expected={"core","plugin","capa","csi","ccm","bundle","catalog","ocp","payload"}
        expected.update(json.loads(LOCK.with_name("companion-lock.json").read_bytes())["sidecars"])
        if domain=="apsara" and "provenance" in images:
            expected.add("provenance")
            require(images["provenance"].keys()=={"capa.json","csi.json","ccm.json"})
        require(images.keys()==expected and len(images["payload"])==report["summary"][domain]["images"])
        parts={k:v for k,v in images.items() if k!="payload"}
        parts.update({"payload/"+k:v for k,v in images["payload"].items()
                      if re.fullmatch("[a-z0-9][a-z0-9._-]{0,126}",k)})
        require(len(parts)==len(expected)-1+len(images["payload"]))
        unique={}
        for name,files in parts.items():
            for file,(digest,size) in files.items():
                require(re.fullmatch("[a-f0-9]{64}",digest) and type(size) is int and size>0
                        and (name=="provenance" or file in (digest,"manifest.json","index.json")))
                if paths is not None:
                    paths[domain+"/"+name+"/"+file]=digest
                require(unique.setdefault(digest,(size,domain+"/"+name+"/"+file))[0]==size)
            if name=="provenance":
                continue
            ref=files.get("index.json",files["manifest.json"])[0]
            if name=="ocp" or name in report["summary"][domain]["components"]:
                require("sha256:"+ref==(report["releases"][domain] if name=="ocp"
                                         else report["summary"][domain]["components"][name]))
        result[domain]=unique
    return report["inventory"],result
