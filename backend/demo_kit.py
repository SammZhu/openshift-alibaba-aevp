"""Offline checks for a frozen Lite export. Never extract or execute archive members."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tarfile
import time

import media_journal as j
import releases as r

ROOT = Path(__file__).resolve().parents[1]
FILES = ("aevp-lite.yaml","README.md","lite.tar")
TAGS = {"localhost/aevp-field-ee:dev","localhost/aevp-automation:dev","localhost/aevp-lite:ubi10-dev"}


def report(tenant,action,arch,kit):
    import yaml
    r.check(arch in r.ARCHES and tenant in ("north","south") and action in ("plan","stage","verify"))
    r.check(kit is None if action=="plan" else re.fullmatch(r.SHA,kit))
    lock = hashlib.sha256((ROOT/"fixtures/deployment-lock.json").read_bytes()).hexdigest()
    sources = r.parse((ROOT/"fixtures/pilot-sources.json").read_bytes())
    r.check(sources["live"] is False and sources["releaseLock"]==lock)
    db = yaml.safe_load((ROOT/"standalone/postgresql.yml").read_bytes())
    postgres = db["repository"]+"@"+db["index"]
    manifest = (ROOT/"lite/aevp-lite.yaml").read_bytes()
    pod = yaml.safe_load(manifest)
    spec = pod["spec"]
    r.check(pod["kind"]=="Pod" and pod["metadata"]["name"]=="aevp-lite"
            and db["repository"]=="registry.redhat.io/rhel9/postgresql-16"
            and [c["image"] for c in spec["initContainers"]]==[postgres]
            and len(spec["containers"])==4 and {c["image"] for c in spec["containers"]}==TAGS|{postgres}
            and [p for c in spec["containers"] for p in c.get("ports",[])]==[
                dict(hostIP="127.0.0.1",containerPort=8765,hostPort=8765)])
    return dict(format="aevp-demo/v1",tenant=tenant,action=action,checked=int(time.time()),arch=arch,
                lock=lock,sources=r.digest(sources),kit=kit,manifest=hashlib.sha256(manifest).hexdigest(),
                postgres=postgres,platform=db["platforms"][arch],live=False)


def view(row):
    r.fields(row,"format tenant action checked arch lock sources kit manifest postgres platform live")
    r.check(row["live"] is False and row["arch"] in r.ARCHES and type(row["checked"]) is int
            and 0<=time.time()-row["checked"]<86400 and row["action"] in ("plan","stage","verify")
            and (row["kit"] is None if row["action"]=="plan" else re.fullmatch(r.SHA,row["kit"]))
            and all(re.fullmatch(r.SHA,row[k]) for k in ("lock","sources","manifest"))
            and re.fullmatch("sha256:"+r.SHA,row["platform"])
            and re.fullmatch(r"registry\.redhat\.io/rhel9/postgresql-16@sha256:"+r.SHA,row["postgres"]))
    return {k:row[k] for k in ("action","arch","kit","checked")}


def images(stream,arch,revision=None):
    evidence = {}
    hashes = {}
    members = {}
    with tarfile.open(fileobj=stream,mode="r:") as tar:
        for m in tar:
            # Podman includes legacy layer aliases alongside manifest.json.
            # Accept only a single hop to an existing regular root-level layer.
            if m.issym():
                r.check(re.fullmatch(r.SHA+r"/layer\.tar",m.name)
                        and re.fullmatch(r"\.\./"+r.SHA+r"\.tar",m.linkname)
                        and members[m.linkname[3:]].isfile())
            r.check(len(members)<10000 and m.name not in members and (m.isfile() or m.isdir() or m.issym())
                    and not m.name.startswith("/") and ".." not in m.name.split("/") and not m.sparse)
            members[m.name] = m
        def read(name):
            member = members[name]
            r.check(member.isfile() and 0<member.size<=4*1024**2)
            return r.parse(tar.extractfile(member).read())
        items = read("manifest.json")
        r.check(type(items) is list and len(items)==3)
        tags = set()
        for entry in items:
            names = entry["RepoTags"]
            r.check(type(names) is list and len(names)==1 and names[0] in TAGS)
            tags.add(names[0])
            cfg = read(entry["Config"])
            layers = entry["Layers"]
            r.check(cfg["architecture"]==arch and cfg["os"]=="linux" and type(layers) is list and layers
                    and all(members[k].isfile() and members[k].size>0 for k in layers))
            if revision:
                evidence[names[0]] = prove_image(tar,members,entry,cfg,revision,hashes,names[0])
        r.check(tags==TAGS)
        if revision:
            portal = evidence["localhost/aevp-lite:ubi10-dev"]
            engine = evidence["localhost/aevp-automation:dev"]
            r.check(engine["layers"][:-1]==portal["layers"])
    return evidence


def prove_image(tar,members,entry,cfg,revision,hashes,tag):
    import delivery
    r.check(cfg["config"]["Labels"]["io.aevp.revision"]==revision)
    config = hashlib.sha256(tar.extractfile(members[entry["Config"]]).read()).hexdigest()
    layers = []
    for name in entry["Layers"]:
        if name not in hashes:
            digest = hashlib.sha256()
            with tar.extractfile(members[name]) as stream:
                while data:=stream.read(1024*1024):
                    digest.update(data)
            hashes[name] = "sha256:"+digest.hexdigest()
        layers.append(hashes[name])
    r.check(cfg["rootfs"]["type"]=="layers" and cfg["rootfs"]["diff_ids"]==layers)
    proof = dict(config=config,layers=layers)
    if tag=="localhost/aevp-automation:dev":
        layer = members[entry["Layers"][-1]]
        r.check(layer.size<=delivery.LIMIT+1024*1024)
        with tarfile.open(fileobj=tar.extractfile(layer),mode="r:") as archive:
            files = [m for m in archive if not m.isdir()]
            r.check(len(files)==1 and files[0].name=="opt/lite/source.tar"
                    and files[0].isfile() and not files[0].sparse and files[0].size<=delivery.LIMIT)
            content = archive.extractfile(files[0]).read()
            r.check(delivery.fingerprint(content)==r.parse(delivery.INDEX.read_bytes()))
            proof["source"] = hashlib.sha256(content).hexdigest()
    return proof


def verify(source,expected,arch,revision=None):
    j.private(source)
    r.check({p.name for p in source.iterdir()}==set(FILES)|{"SHA256SUMS"})
    sums = r.read(source/"SHA256SUMS",1024)
    r.check(hashlib.sha256(sums).hexdigest()==expected)
    lines = []
    for name in FILES:
        path = source/name
        st = path.lstat()
        r.check(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and not st.st_mode & 0o022)
        if name=="lite.tar":
            with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),"rb") as stream:
                digest = hashlib.sha256()
                while chunk:=stream.read(1024*1024):
                    digest.update(chunk)
                r.check(sums.decode().splitlines()==lines+[digest.hexdigest()+"  "+name])
                stream.seek(0)
                proof = images(stream,arch,revision)
                end = os.fstat(stream.fileno())
                r.check(os.path.samestat(st,end) and st.st_mtime_ns==end.st_mtime_ns and st.st_size==end.st_size)
        else:
            data = r.read(path)
            r.check(data==(ROOT/"lite"/name).read_bytes())
            lines.append(hashlib.sha256(data).hexdigest()+"  "+name)
    return proof


if __name__=="__main__":
    tenant,action,arch,dest,*args = sys.argv[1:]
    row = report(tenant,action,arch,args[0] if args else None)
    if action!="plan":
        verify(Path(args[1]),args[0],arch)
    if dest!="-":
        path = Path(dest)
        with j.locked(path.parent):
            r.check(not os.path.lexists(path))
            j.store(path,row)
    print(json.dumps(row))
