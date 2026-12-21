"""Validate a reviewed source mapping and compile a single-version oc-mirror v2 input."""
import json
from pathlib import Path
import re
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"backend"))
from delivery import LOCK
from readiness import CCM_IMAGE
from releases import center, check, decision, fields, parse, read, SHA


def plan(policy, repositories, domain):
    data=parse(read(policy))
    fields(data,"platform domains")
    entries=data["domains"][domain]
    arch=data["platform"]
    repos=parse(read(repositories))
    pins=json.loads(LOCK.read_bytes())
    companions=json.loads(LOCK.with_name("companion-lock.json").read_bytes())
    versions=dict(companions["sidecars"],core=pins["core"],plugin=pins["plugin"],ccm=pins["ccm"],
                  capa=pins["capa"]["tag"],csi=pins["csi"]["tag"],bundle=pins["csi"]["tag"],catalog=pins["csi"]["tag"])
    check(entries.keys()==versions.keys()|{"ocp"} and repos.keys()==versions.keys())
    version=entries["ocp"]["version"]
    decision(center(),version,arch,domain,"Agent-based","Local",{})
    public=dict(capa=pins["capa"]["image"],csi=pins["csi"]["image"],ccm=CCM_IMAGE)
    extra=[]
    seen=set()
    for name,row in sorted(entries.items()):
        fields(row,"version digest")
        ref=row["digest"]
        check(re.fullmatch("sha256:"+SHA,ref) and ref not in seen)
        seen.add(ref)
        if name=="ocp":
            continue
        check(versions[name]==row["version"])
        if name in ("bundle","catalog"):
            check(ref==companions[name])
        if name in public:
            check(ref==public[name] if domain=="public" else ref not in public.values())
        repo=repos[name]
        check(re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+(?::[0-9]+)?(?:/[a-z0-9][a-z0-9._-]*)+",repo))
        extra.append(dict(name=repo+"@"+ref))
    channel=dict(name="stable-"+version.rsplit(".",1)[0],type="ocp",minVersion=version,maxVersion=version)
    return dict(apiVersion="mirror.openshift.io/v2alpha1",kind="ImageSetConfiguration",
                mirror=dict(platform=dict(architectures=[arch],channels=[channel]),additionalImages=extra))


if __name__=="__main__":
    try:
        if sys.argv[1]=="job":
            from media_volume import job
            namespace,tenant,image,name,action,network,domain=sys.argv[2:]
            result=job(namespace,tenant,image,name,action,network=="yes",domain)
        else:
            result=plan(*sys.argv[2:])
        print(json.dumps(result))
    except Exception:
        sys.exit("Rejected media request. Check lifecycle, architecture, lock, digest and source mapping.")
