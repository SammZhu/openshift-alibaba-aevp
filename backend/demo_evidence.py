"""Offline release witness and paired Lite observations. Never trust a client verdict."""
import hashlib
import json
from pathlib import Path
import re
import sys
import time

import appliance
import delivery
import demo_kit
import field_tools
import media_custody as custody
import media_journal as j
import releases as r


def statement(tenant,arch,revision,kit,images):
    r.check(re.fullmatch("[a-f0-9]{40}",revision) and set(images)==demo_kit.TAGS)
    for name,image in images.items():
        engine = name=="localhost/aevp-automation:dev"
        r.fields(image,"config layers source" if engine else "config layers")
        r.check(re.fullmatch(r.SHA,image["config"]) and type(image["layers"]) is list
                and 0<len(image["layers"])<=256 and all(re.fullmatch("sha256:"+r.SHA,k) for k in image["layers"]))
        if engine:
            r.check(re.fullmatch(r.SHA,image["source"]))
    r.check(images["localhost/aevp-automation:dev"]["layers"][:-1]==images["localhost/aevp-lite:ubi10-dev"]["layers"])
    base = demo_kit.report(tenant,"verify",arch,kit)
    pins = r.parse(delivery.LOCK.read_bytes())
    index = r.parse(delivery.INDEX.read_bytes())
    r.check(index["lock"]==base["lock"])
    commits = {"alibaba-openshift":pins["source"],**{pins[k]["repo"]:pins[k]["commit"] for k in ("capa","csi")}}
    return dict(format="aevp-origin/v1",tenant=tenant,arch=arch,revision=revision,kit=kit,
                images=images,delivery=index,commits=commits,manifest=base["manifest"],
                postgres=base["postgres"],platform=base["platform"],live=False)


def read(path,tenant,trust):
    data = j.load(Path(path),tenant,"evidence")
    r.fields(data,"format tenant proof")
    body = custody.verify(data["proof"],trust)
    r.check(body["tenant"]==tenant)
    return body


def save(path,body,trust,private):
    custody.create(Path(path),dict(format="aevp-evidence/v1",tenant=body["tenant"],
                                   proof=custody.sign(body,trust,private)))


def origin(tenant,config):
    body = read(config["proof"],tenant,config["builder"])
    r.check(body==statement(tenant,config["arch"],config["revision"],config["kit"],body["images"]))
    return body


def observation(raw,source,phase,prior):
    r.fields(raw,"format tenant mode live host observed postgres workspaceMiB engine verdict workspace pins installation revision")
    r.check(raw["format"]=="aevp-lite-readiness/v2" and raw["tenant"]==source["tenant"]
            and raw["mode"]=="Podman" and raw["live"] is False and raw["verdict"]=="NOT_TESTED"
            and re.fullmatch("[0-9a-f]{32}",raw["installation"]) and raw["workspace"] in ("Ready","Blocked","Missing","Permissions")
            and type(raw["postgres"]) is int and 0<raw["postgres"]<10**7
            and type(raw["observed"]) is int and 0<raw["observed"]<=time.time()
            and type(raw["workspaceMiB"]) is int and 0<=raw["workspaceMiB"]<2**53)
    host = raw["host"]
    r.fields(host,"arch cpus memoryMiB version observed")
    r.check(host["arch"] in r.ARCHES and type(host["observed"]) is int
            and 0<=raw["observed"]-host["observed"]<3600
            and all(type(host[k]) is int and 0<host[k]<2**40 for k in ("cpus","memoryMiB"))
            and re.fullmatch(r"[0-9]{1,2}\.[0-9]{1,3}\.[0-9]{1,3}",host["version"]))
    arch = source["arch"]
    engine = raw["engine"]
    checks = dict(revision=raw["revision"]==source["revision"],arch=host["arch"]==arch,
                  lock=raw["pins"]==r.parse(delivery.LOCK.read_bytes()),workspace=raw["workspace"]=="Ready",
                  database=raw["postgres"]//10000==16,podman=int(host["version"].split(".")[0])>=5,
                  engine=False,space=raw["workspaceMiB"]>0)
    if engine:
        r.fields(engine,"index toolchain play machine protocol live tools")
        try:
            appliance.tools_ok(engine["tools"])
            checks["engine"] = (engine["live"] is False and engine["index"]==source["delivery"]
                and engine["toolchain"]==field_tools.expected(arch) and field_tools.ARCH.get(engine["machine"])==arch
                and engine["play"]==appliance.play_digest(delivery.ROOT/"backend")
                and engine["protocol"]==hashlib.sha256(Path(appliance.__file__).read_bytes()).hexdigest())
        except ValueError:
            pass
    return dict(format="aevp-observation/v1",tenant=source["tenant"],phase=phase,prior=prior,
                source=r.digest(source),sample=r.digest(raw),instance=r.digest(raw["installation"]),
                observed=raw["observed"],checks=checks,postgres=raw["postgres"],podman=host["version"],
                cpus=host["cpus"],memoryMiB=host["memoryMiB"],workspaceMiB=raw["workspaceMiB"])


def baseline(tenant,config,source):
    r.check(custody.key(config["builder"]).public_bytes_raw()!=custody.key(config["witness"]).public_bytes_raw())
    before = read(config["before"],tenant,config["witness"])
    r.check(before["phase"]=="before" and before["prior"] is None and before["source"]==r.digest(source)
            and before["format"]=="aevp-observation/v1" and all(v is True for v in before["checks"].values())
            and r.digest(before)==config["baseline"])
    return before


def compare(before,after):
    r.check(after["format"]==before["format"] and after["phase"]=="after" and after["prior"]==r.digest(before)
            and after["source"]==before["source"] and before["instance"]!=after["instance"]
            and type(before["observed"]) is type(after["observed"]) is int
            and 0<before["observed"]<after["observed"]<=time.time()
            and set(before["checks"])==set(after["checks"])==set("revision arch lock workspace database podman engine space".split()))
    delta = {}
    for k in ("cpus","memoryMiB","workspaceMiB"):
        r.check(all(type(row[k]) is int and 0<=row[k]<2**53 for row in (before,after)))
        delta[k] = after[k]-before[k]
    blockers = [k for k,v in after["checks"].items() if v is not True]
    changes = [k for k in ("postgres","podman") if before[k]!=after[k]]
    return dict(status="Blocked" if blockers else "Review" if changes or min(delta.values())<0 else "Consistent",
                blockers=blockers,versions=changes,delta=delta,elapsed=after["observed"]-before["observed"],
                live=False)


def view(tenant,config):
    source = origin(tenant,config)
    result = dict(revision=source["revision"],arch=source["arch"],kit=source["kit"])
    if "before" in config:
        before = baseline(tenant,config,source)
        result["status"] = "Baseline"
        if "after" in config:
            after = read(config["after"],tenant,config["witness"])
            r.check(r.digest(after)==config["observation"])
            result.update(compare(before,after))
    return result


def execute(action,tenant,cfg):
    if action in ("attest","verify"):
        images = demo_kit.verify(Path(cfg["directory"]),cfg["kit"],cfg["arch"],cfg["revision"])
        body = statement(tenant,cfg["arch"],cfg["revision"],cfg["kit"],images)
        if action=="attest":
            save(cfg["proof"],body,cfg["builder"],cfg["private"])
        r.check(body==origin(tenant,cfg))
        return dict(origin=r.digest(body),revision=body["revision"],kit=body["kit"])
    source = origin(tenant,cfg)
    r.check(custody.key(cfg["builder"]).public_bytes_raw()!=custody.key(cfg["witness"]).public_bytes_raw())
    if action=="compare":
        return view(tenant,cfg)
    r.check(action in ("before","after"))
    data = r.read(cfg["report"],65536,private=True)
    raw = r.parse(data)
    r.check(hashlib.sha256(data).hexdigest()==cfg["approved"] and 0<=time.time()-raw["observed"]<3600)
    row = observation(raw,source,action,None if action=="before" else cfg["baseline"])
    if action=="before":
        r.check(all(row["checks"].values()))
        result = dict(baseline=r.digest(row))
    else:
        result = dict(compare(baseline(tenant,cfg,source),row),observation=r.digest(row))
    save(cfg[action],row,cfg["witness"],cfg["private"])
    return result


if __name__=="__main__":
    action,tenant = sys.argv[1:]
    print(json.dumps(execute(action,tenant,r.parse(sys.stdin.buffer.read()))))
