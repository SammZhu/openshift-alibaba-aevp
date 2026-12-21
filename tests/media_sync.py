"""Ansible smoke test. The fake binary has no network client and requires an isolated cache."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import yaml

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/"backend"))
from readiness import CCM_IMAGE,LOCK

pins=json.loads(LOCK.read_bytes())
companions=json.loads(LOCK.with_name("companion-lock.json").read_bytes())
versions=dict(companions["sidecars"],core=pins["core"],plugin=pins["plugin"],ccm=pins["ccm"],
              capa=pins["capa"]["tag"],csi=pins["csi"]["tag"],bundle=pins["csi"]["tag"],catalog=pins["csi"]["tag"])
entries={k:dict(version=v,digest="sha256:"+hashlib.sha256(k.encode()).hexdigest()) for k,v in dict(versions,ocp="4.20.50").items()}
for k in ("csi","capa"):
    entries[k]["digest"]=pins[k]["image"]
for k in ("bundle","catalog"):
    entries[k]["digest"]=companions[k]
entries["ccm"]["digest"]=CCM_IMAGE


def run(ok=True,**overrides):
    args=dict(params,**overrides)
    result=subprocess.run([str(Path(sys.executable).with_name("ansible-playbook")),"-i","localhost,","media-sync.yml",
                           "-e",json.dumps(args)],capture_output=True,text=True,cwd=root,timeout=60)
    assert (result.returncode==0)==ok,result.stdout[-1200:]


with tempfile.TemporaryDirectory() as tmp:
    d=Path(tmp).resolve()
    binary=d/"oc-mirror"
    binary.write_text("""#!/bin/sh
set -eu
test "$1" = --v2 && test "$2" = -c && test -s "$3" && test "$4" = --cache-dir || exit 5
test "$6" = "file://$PWD/export"
if test -f "$5/blob"; then echo reuse; else echo initial; fi >> "$5/history"
touch "$5/blob"
mkdir export
""")
    binary.chmod(0o700)
    policy=d/"policy"
    repos=d/"repos"
    policy.write_text(json.dumps(dict(platform="amd64",domains=dict(public=entries))))
    refs={k:"registry.example.test/lab/"+k for k in versions}
    repos.write_text(json.dumps(refs))
    params=dict(sync_root=str(d),media_tenant="north",readiness_policy=str(policy),media_repositories=str(repos),
                mirror_binary=str(binary),mirror_sha256=hashlib.sha256(binary.read_bytes()).hexdigest())
    run()
    data=yaml.safe_load(next(d.glob("plan-*/imageset.yaml")).read_text())["mirror"]
    assert len(data["additionalImages"])==13 and data["platform"]["architectures"]==["amd64"]
    channel,=data["platform"]["channels"]
    assert channel["minVersion"]==channel["maxVersion"]=="4.20.50"
    run(False,sync_action="mirror")
    run(False,sync_action="mirror",media_network=True,mirror_sha256="a"*64)
    assert not list(d.glob("cache-*"))
    for _ in range(2):
        run(sync_action="mirror",media_network=True)
    cache=d/"cache-north-public-amd64"
    assert (cache/"history").read_text()=="initial\nreuse\n" and len(list(d.glob("mirror-*/export")))==2
    (cache/".writer").mkdir()
    run(False,sync_action="mirror",media_network=True)
    assert (cache/".writer").exists()
    repos.write_text(json.dumps(dict(refs,ccm="unapproved:latest")))
    run(False)
    job=dict(sync_action="job",worker_namespace="north-demo",media_worker_id="audit-001")
    run(False,**job,worker_image="example.test/portal:latest")
    run(**job,worker_image="example.test/portal@sha256:"+"a"*64)
    spec=yaml.safe_load(next(d.glob("job-*/job.yaml")).read_text())["spec"]["template"]["spec"]
    assert not spec["automountServiceAccountToken"] and spec["containers"][0]["args"][0]=="audit"
print("PASS: Ansible plan, explicit network gate, binary lock, cache reuse, writer conflict and Job rendering")
