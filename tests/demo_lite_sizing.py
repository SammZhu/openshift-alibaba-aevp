"""Exercise the documented local sizing playbook with no SSH or Podman."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import yaml

example = yaml.safe_load(Path("docs/rh-demo-70g.example.yml").read_text())["lite_sizing"]
gib = 1024**3


def check(ok,rows=None,**values):
    profile = deepcopy(example)
    profile.update(values)
    if rows is not None:
        profile["filesystems"] = [dict(device=dev,roles=roles.split(),available_bytes=size)
                                  for dev,roles,size in rows]
    run = subprocess.run([Path(sys.executable).with_name("ansible-playbook"),"-i","localhost,",
                          "demo-lite-sizing.yml","-e",json.dumps(dict(lite_sizing=profile))],
                         capture_output=True,text=True,timeout=45)
    assert (run.returncode==0)==ok,run.stdout[-700:]+run.stderr[-200:]
    if ok:
        assert "NOT_TESTED" in run.stdout and "changed=0" in run.stdout
    return run.stdout


all_roles = "system kit graph volumes temp"
assert '"requiredGiB": 32' in check(True)
check(True,[("1",all_roles,32*gib)],source="observed")
check(False,[("1",all_roles,32*gib-1)])
check(False,[("1",all_roles,32*gib)],scope="one-version")
assert '"requiredGiB": 37' in check(True,[("1",all_roles,37*gib)],scope="one-version")
check(False,[("1",all_roles,32*gib)],kit_bytes=2*gib+1)
check(True,[("1","system temp",15*gib),("2","kit graph volumes",22*gib)])
check(False,[("1","system temp",50*gib),("2","kit graph volumes",21*gib)])
check(False,[("1","system temp",50*gib),("1","kit graph volumes",50*gib)])
check(False,[("1","system temp graph kit kit",70*gib)])
check(False,memory_available_kib=8*1024**2-1)
check(False,memory_total_kib=13*1024**2)
check(False,cpus=4)
check(False,scope="payload")
check(False,[("01","system temp",50*gib),("1","kit graph volumes",50*gib)])
check(False,filesystems={"1":[]})
print("PASS: local RH Demo sizing, margins, split volumes, duplicate roles, RAM and scope")
