"""Trusted release snapshot and compatibility rules shared by Portal and EE."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import time
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

HERE = Path(__file__).resolve().parent
BUILTIN = json.loads((HERE/"ocp-tools.json").read_bytes())
POLICY = json.loads((HERE/"release-policy.json").read_bytes())
ARCHES = ("amd64","arm64")
METHODS = {"public":["Agent-based","Assisted"], "apsara":["Agent-based"]}
STATES = ("Active","Deprecated","Blocked","Retired")
SHA = r"[a-f0-9]{64}"
VERSION = r"4\.(?:[1-9][0-9]?)\.(?:0|[1-9][0-9]{0,3})"
LIMIT = 524288


def check(ok):
    if not ok:
        raise ValueError("invalid release or media policy")


def encode(data):
    return json.dumps(data, sort_keys=True, separators=(",",":"), allow_nan=False).encode()


def digest(data):
    return hashlib.sha256(encode(data)).hexdigest()


def unique(pairs):
    check(len(dict(pairs)) == len(pairs))
    return dict(pairs)


def read(path, limit=LIMIT, private=False):
    path = Path(path)
    check(path.is_absolute() and path.resolve(strict=True) == path)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        st = os.fstat(f.fileno())
        check(stat.S_ISREG(st.st_mode) and 0 < st.st_size <= limit and not st.st_mode & 0o022)
        if private:
            check(st.st_uid == os.getuid() and not st.st_mode & 0o077)
        data = f.read(limit+1)
        check(len(data)==st.st_size)
        return data


def parse(raw):
    return json.loads(raw, object_pairs_hook=unique)


def fields(row, names):
    check(type(row) is dict and set(row)==set(names.split()))


def valid_policy(policy, tools):
    fields(policy,"lock versions")
    check(hashlib.sha256((HERE.parent/"fixtures/deployment-lock.json").read_bytes()).hexdigest()==POLICY["lock"])
    check(policy["lock"] == POLICY["lock"] and type(tools) is dict and 0<len(tools)<=32)
    check(type(policy["versions"]) is dict and policy["versions"].keys()==tools.keys())
    for v, row in policy["versions"].items():
        check(re.fullmatch(VERSION,v))
        fields(row,"state warnAt retireAt targets domains")
        check(row["state"] in STATES)
        warn, end = row["warnAt"],row["retireAt"]
        check(type(warn) is type(end) is int and (warn==end==0 or 0<warn<end<=4102444800))
        for values, allowed in ((row["targets"], ARCHES),(row["domains"], METHODS)):
            check(type(values) is list and values and len(set(values))==len(values) and set(values)<=set(allowed))
        data = tools[v]
        fields(data,"kubectl amd64 arm64")
        check(re.fullmatch(r"v1\.[0-9]{1,3}\.[0-9]{1,4}",data["kubectl"]))
        for arch in ARCHES:
            fields(data[arch],"oc openshift-install")
            for pair in data[arch].values():
                check(type(pair) is list and len(pair)==2 and all(re.fullmatch(SHA,x) for x in pair))


def validate(body, now=None):
    fields(body,"format sequence issued expires policy tools discoveries mirrors")
    check(body["format"]=="aevp-releases/v1" and type(body["sequence"]) is int and 0<body["sequence"]<2**53)
    issued,expires=body["issued"],body["expires"]
    check(type(issued) is type(expires) is int and 0 < expires-issued <= 30*86400 and issued>0)
    if now is not None:
        check(issued<=now<expires)
    valid_policy(body["policy"],body["tools"])
    for key in ("discoveries","mirrors"):
        rows=body[key]
        check(type(rows) is list and len(rows)<=512)
        seen=set()
        for r in rows:
            fields(r,"version arch digest "+("channel" if key=="discoveries" else "domain"))
            check(re.fullmatch(VERSION,r["version"]) and r["arch"] in ARCHES and re.fullmatch("sha256:"+SHA,r["digest"]))
            if key=="discoveries":
                check(r["version"].startswith(r["channel"].split("-")[-1]+"."))
                check(re.fullmatch(r"(stable|fast|eus|candidate)-4\.[0-9]{1,2}",r["channel"]))
            else:
                rule=body["policy"]["versions"][r["version"]]
                check(r["domain"] in rule["domains"] and r["arch"] in rule["targets"])
            identity=(r["version"],r["arch"],r.get("domain"))
            check(identity not in seen)
            seen.add(identity)
    return body


def verify(raw, trust, current=True):
    packet=parse(raw)
    fields(packet,"body signature")
    key=serialization.load_pem_public_key(trust)
    check(isinstance(key,Ed25519PublicKey))
    key.verify(bytes.fromhex(packet["signature"]),encode(packet["body"]))
    return validate(packet["body"],int(time.time()) if current else None)


def install(home, raw, trust):
    """First explicit admin import pins the key. Never roll back or overwrite an equal revision."""
    home=Path(home)
    check(home.resolve(strict=True)==home and home.is_dir())
    incoming=verify(raw,trust)
    with os.fdopen(os.open(home/".lock",os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW,0o600),"a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        anchor=home/"trust.pem"
        path=home/"catalog.json"
        if anchor.exists():
            check(read(anchor,4096)==trust)
        else:
            check(not path.exists())
            with anchor.open("xb") as out:
                out.write(trust)
        if path.exists():
            old=verify(read(path),trust,False)
            if incoming==old:
                return False
            check(incoming["sequence"]>old["sequence"] and incoming["issued"]>=old["issued"])
        with tempfile.NamedTemporaryFile(dir=home,delete=False) as tmp:
            tmp.write(raw)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp.name,path)
    return True


def snapshot():
    home=os.getenv("AEVP_RELEASE_HOME")
    check(home or os.getenv("AEVP_RELEASE_REQUIRED")!="1")
    if home:
        root=Path(home)
        check(root.resolve(strict=True)==root and root.is_dir())
        if any(os.path.lexists(root/name) for name in ("trust.pem","catalog.json",".lock")) or os.getenv("AEVP_RELEASE_REQUIRED")=="1":
            return verify(read(root/"catalog.json"),read(root/"trust.pem",4096))
    return dict(sequence=0,issued=0,expires=0,policy=POLICY,tools=BUILTIN,discoveries=[],mirrors=[])


def phase(row, now=None):
    now=int(time.time()) if now is None else now
    if row["retireAt"] and now>=row["retireAt"]:
        return "Retired"
    if row["state"]=="Active" and row["warnAt"] and now>=row["warnAt"]:
        return "Deprecated"
    return row["state"]


def center():
    try:
        doc=snapshot()
        valid_policy(doc["policy"],doc["tools"])
        rows={v:dict(rule,state=phase(rule),kubectl=doc["tools"][v]["kubectl"])
              for v,rule in doc["policy"]["versions"].items()}
        return dict(status="Verified" if doc["sequence"] else "Builtin",sequence=doc["sequence"],
                    revision=digest(doc),issued=doc["issued"],expires=doc["expires"],matrix=rows,methods=METHODS,
                    discoveries=doc["discoveries"],mirrors=doc["mirrors"],lock=doc["policy"]["lock"])
    except Exception:
        return dict(status="Rejected",sequence=None,matrix={},methods=METHODS,discoveries=[],mirrors=[])


def decision(data, version, arch, domain, method, executor, reports):
    rule=data["matrix"].get(version)
    check(rule and rule["state"] in ("Active","Deprecated") and domain in rule["domains"]
          and method in METHODS[domain] and arch in rule["targets"] and executor in ("Local","AAP"))
    mirror=None
    if data["mirrors"]:
        mirror,=[r["digest"] for r in data["mirrors"] if (r["version"],r["arch"],r["domain"])==(version,arch,domain)]
    for kind in ("images","payload"):
        report=reports.get(kind, {"status":"Missing"})
        check(report["status"] in ("Missing","Verified"))
        if report["status"]=="Verified":
            check(report["platform"]==arch and report["versions"].get(domain)==version)
            if mirror:
                check(report["releases"][domain]==mirror)
    return dict(revision=data["revision"],sequence=data["sequence"],lock=data["lock"],rule=digest(rule),
                state=rule["state"],mirror=mirror,expires=data["expires"])
