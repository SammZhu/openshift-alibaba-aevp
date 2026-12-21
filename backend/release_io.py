"""Bounded HTTPS reads and detached administrator approval for the Ansible plays."""
import hashlib
import http.client
import json
from pathlib import Path
import re
import ssl
import sys
from urllib.parse import urlsplit, urlencode
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import releases as r
from releases import check, read, encode, parse

MANIFEST = ("application/vnd.oci.image.manifest.v1+json", "application/vnd.docker.distribution.manifest.v2+json")
INDEX = ("application/vnd.oci.image.index.v1+json", "application/vnd.docker.distribution.manifest.list.v2+json")


def get(origin, path, accept, ca="", token="", limit=8388608):
    url=urlsplit(origin)
    check(url.scheme=="https" and url.hostname and re.fullmatch(r"[A-Za-z0-9.-]+",url.hostname)
          and not url.username and not url.password and not url.path and not url.query and not url.fragment
          and origin=="https://"+url.netloc and "@" not in origin)
    headers={"Accept":", ".join(accept)}
    if token:
        credential=read(token,8192,True).decode().strip()
        check(re.fullmatch(r"[A-Za-z0-9._~+/=-]+",credential))
        headers["Authorization"]="Bearer "+credential
    ctx=ssl.create_default_context(cadata=read(ca,131072).decode() if ca else None)
    conn=http.client.HTTPSConnection(url.hostname,url.port or 443,timeout=20,context=ctx)
    try:
        conn.request("GET",path,headers=headers)
        res=conn.getresponse()
        kind=res.getheader("Content-Type","").split(";")[0].strip()
        check(res.status==200 and kind in accept and not res.getheader("Content-Encoding"))
        data=res.read(limit+1)
        check(0<len(data)<=limit)
        return data,kind,res.getheader("Docker-Content-Digest")
    finally:
        conn.close()


def graph(origin,channel,arch,ca):
    check(arch in r.ARCHES and re.fullmatch(r"(stable|fast|eus|candidate)-4\.[0-9]{1,2}",channel))
    path="/api/upgrades_info/v1/graph?"+urlencode(dict(channel=channel,arch=arch))
    rows=parse(get(origin,path,["application/json"],ca)[0])["nodes"]
    check(type(rows) is list and 0<len(rows)<=4096)
    seen={}
    for node in rows:
        version=node["version"]
        if not re.fullmatch(r.VERSION,version) or not version.startswith(channel.split("-")[1]+"."):
            continue
        match=re.fullmatch(r"[A-Za-z0-9.:/_-]+@(sha256:[a-f0-9]{64})",node["payload"])
        check(match and version not in seen)
        seen[version]=dict(version=version,arch=arch,channel=channel,digest=match[1])
    check(0<len(seen)<=512)
    return sorted(seen.values(),key=lambda x:int(x["version"].split(".")[-1]),reverse=True)


def mirror(config, ca, token):
    r.fields(config,"origin repository domain version arch digest")
    repo,arch=config["repository"],config["arch"]
    check(re.fullmatch(r"[a-z0-9]+(?:[._/-][a-z0-9]+)*",repo) and len(repo)<256)
    check(arch in r.ARCHES and config["domain"] in r.METHODS and re.fullmatch(r.VERSION,config["version"]))
    def fetch(digest, accepted, size=None, resource="manifests"):
        check(re.fullmatch("sha256:"+r.SHA,digest))
        raw,kind,header=get(config["origin"],f"/v2/{repo}/{resource}/{digest}",accepted,ca,token)
        check((not header or header==digest) and "sha256:"+hashlib.sha256(raw).hexdigest()==digest)
        check(size is None or (type(size) is int and size==len(raw)))
        data=parse(raw)
        if resource=="manifests":
            check(data["schemaVersion"]==2 and data.get("mediaType",kind)==kind)
        return data,kind
    manifest,kind=fetch(config["digest"],MANIFEST+INDEX)
    if kind in INDEX:
        child,=[entry for entry in manifest["manifests"] if entry.get("platform",{}).get("os")=="linux"
                and entry["platform"].get("architecture")==arch]
        check(not child.get("urls"))
        manifest,_=fetch(child["digest"],MANIFEST,child["size"])
    cfg=manifest["config"]
    check(not cfg.get("urls") and manifest["layers"])
    data,_=fetch(cfg["digest"],("application/octet-stream","application/json","application/vnd.oci.image.config.v1+json",
                 "application/vnd.docker.container.image.v1+json"),cfg["size"],"blobs")
    check(data["os"]=="linux" and data["architecture"]==arch)
    labels=data.get("config",{}).get("Labels") or {}
    for key in ("io.openshift.release","org.opencontainers.image.version"):
        check(key not in labels or labels[key]==config["version"])
    return {k:config[k] for k in ("version","arch","domain","digest")}


def write(path,data):
    path=Path(path)
    check(path.is_absolute() and path.parent.resolve(strict=True)==path.parent)
    raw=encode(data)
    check(len(raw)<=r.LIMIT)
    with path.open("xb") as out:
        out.write(raw)


def main(action,*args):
    if action=="graph":
        write(args[0],graph(*args[1:]))
    elif action=="registry":
        file,out,ca,token=args
        write(out,mirror(parse(read(file)),ca,token))
    elif action=="assemble":
        policy,tools,graphs,mirrors,sequence,lifetime,dest=args
        now=int(r.time.time())
        rows=[row for src in json.loads(graphs) for row in parse(read(src))]
        data=dict(format="aevp-releases/v1",sequence=int(sequence),issued=now,expires=now+int(lifetime),
                  policy=parse(read(policy)),tools=parse(read(tools)),discoveries=rows,
                  mirrors=[parse(read(src)) for src in json.loads(mirrors)])
        write(dest,r.validate(data,now))
    elif action=="sign":
        draft,key,dest=args
        body=r.validate(parse(read(draft)),int(r.time.time()))
        signer=serialization.load_pem_private_key(read(key,4096,True),password=None)
        check(isinstance(signer,Ed25519PrivateKey))
        write(dest,dict(body=body,signature=signer.sign(encode(body)).hex()))
    elif action=="tools":
        print(json.dumps(r.verify(read(args[0]),read(args[1],4096))["tools"]))
    elif action in ("verify","import"):
        packet,trust,home=args
        raw,key=read(packet),read(trust,4096)
        body=r.verify(raw,key)
        changed=action=="import" and r.install(home,raw,key)
        print(json.dumps(dict(changed=changed,sequence=body["sequence"],expires=body["expires"],
                              versions=list(body["tools"]),digest=r.digest(body))))
    else:
        raise ValueError()


if __name__=="__main__":
    try:
        main(*sys.argv[1:])
    except Exception:
        sys.exit("Release operation failed. Check source, TLS, digest, platform, signature, sequence and output path.")
