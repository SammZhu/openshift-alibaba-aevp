"""Versioned, offline-only Ansible check protocol. No command or path in the request."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import yaml

ROOT = Path(__file__).resolve().parent / "automation"
OP = "pipeline-check-v1"


def signature():
    return hashlib.sha256(b"".join((ROOT / f).read_bytes() for f in
                                   ("probe.yml", "events.py", "versions.json"))).hexdigest()


def envelope(values):
    return dict(op=OP, signature=signature(), values=values)


def verify(packet):
    if set(packet) != {"op","signature","values"} or packet["op"] != OP or packet["signature"] != signature():
        raise ValueError()
    v=packet["values"]
    if set(v)!=set("simulation target domain stage pipeline_inputs workers fault operations state_before state_after".split()):
        raise ValueError()
    raw=json.dumps(v,allow_nan=False)
    if len(raw)>32768 or any(k in raw for k in ("{{","{%","{#")):
        raise ValueError()
    i=v["stage"]
    if (v["simulation"] is not True or type(i)!=int or not 0<=i<6 or type(v["fault"])!=bool
            or v["domain"] not in ("public","apsara") or not re.fullmatch("[a-z][a-z0-9-]{1,23}",v["target"])
            or type(v["workers"])!=int or not 1<=v["workers"]<=9):
        raise ValueError()
    for j,s in enumerate((v["state_before"],v["state_after"])):
        if (s["target"]!=v["target"] or s["domain"]!=v["domain"] or s["completed"]!=i+j or
                s["simulation"] is not True or s["provider"]!="Local" or
                any(s.get(k)!=v["state_before"].get(k) for k in ("run","plan","source","inputs_sha256"))):
            raise ValueError()
    books=json.loads((ROOT/"versions.json").read_text())["books"]
    allowed=["ansible/playbooks/"+b+".yml" for b in books if not b.startswith("99")]
    if not 1<=len(v["operations"])<=16:
        raise ValueError()
    for n in v["operations"]:
        if n["playbook"] not in allowed or n["stage"]!=i or not re.fullmatch(f"s{i}-[0-9]+",n["identifier"]):
            raise ValueError()
    return dict(v,allowed=allowed)


def execute(packet, command):
    values=verify(packet)
    with tempfile.TemporaryDirectory(prefix="check-") as tmp:
        home=Path(tmp)
        # The direct launcher imports its verified distribution from cwd/packages.
        if command and command[-1].endswith("/isolated.py"):
            (home/"packages").symlink_to(Path(command[-1]).parent/"packages",target_is_directory=True)
        (home/"callbacks").mkdir()
        (home/"callbacks/portal_events.py").write_bytes((ROOT/"events.py").read_bytes())
        (home/"probe.yml").write_bytes((ROOT/"probe.yml").read_bytes())
        (home/"ansible.cfg").write_text("[defaults]\ncallbacks_enabled=portal_events\ncallback_plugins=./callbacks\n")
        env=dict(HOME=tmp,TMPDIR=tmp,PATH="/usr/bin:/bin",ANSIBLE_CONFIG=tmp+"/ansible.cfg",
                 LANG="en_US.UTF-8" if sys.platform=="darwin" else "C.UTF-8",
                 ANSIBLE_LIBRARY=tmp+"/lib",ANSIBLE_COLLECTIONS_PATH=tmp+"/collections",
                 ANSIBLE_PYTHON_INTERPRETER=sys.executable,ANSIBLE_LOCAL_TEMP=tmp+"/tmp",ANSIBLE_REMOTE_TEMP=tmp+"/remote")
        result=subprocess.run([*command,"-i","localhost,","probe.yml","-e",json.dumps(values)],
                              cwd=tmp,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL,timeout=60)
        events=list(map(json.loads,(home/"events.jsonl").read_text().splitlines()))
        state=None if result.returncode else yaml.safe_load((home/"state.yml").read_text())
        return dict(op=OP,signature=packet["signature"],events=events,state=state,passed=result.returncode==0)


def dispatch(values, environment, stopped, command=None):
    packet=envelope(values)
    verify(packet)
    if "appliance" in environment:
        import appliance
        result=appliance.exchange(appliance.ENGINE,dict(op=OP,fields=packet,binding=environment["appliance"]),
                                  stopped=stopped,timeout=75)
    elif environment.get("image"):
        import ee
        result=ee.run(environment["image"],environment["arch"],packet,stopped,None)
    else:
        result=execute(packet,command)
    if (not isinstance(result,dict) or result["op"]!=OP or result["signature"]!=packet["signature"]
            or result["passed"] is not True and result["state"] is not None):
        raise ValueError()
    return result
