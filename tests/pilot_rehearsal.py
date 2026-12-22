"""Compile only synthetic inputs and reject stale, changed or out-of-scope profiles."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import yaml

sys.path.insert(0,str(Path.cwd()/"backend"))
import pilot_readiness as pilot

profile = yaml.safe_load(Path("config/pilot.example.yml").read_text())["pilot_profile"]


def rehearse(dest,expected,**changes):
    args = dict(pilot_output=str(dest),pilot_profile=dict(profile,**changes))
    run = subprocess.run([Path(sys.executable).with_name("ansible-playbook"),"-i","localhost,",
                          "pilot-readiness.yml","-e","@config/pilot.example.yml","-e",json.dumps(args)],
                         capture_output=True,text=True,timeout=75)
    assert (run.returncode==0)==expected,run.stdout[-900:]+run.stderr[-300:]


with tempfile.TemporaryDirectory() as temp:
    root = Path(temp).resolve()
    report = root/"assessment"
    rehearse(report,True)
    initial = json.loads(report.read_bytes())
    assert pilot.view(initial)["blockers"]==[] and initial["result"]["live"] is False
    assert "NOT_TESTED"==initial["result"]["verdict"] and initial["result"]["demand"][0]==8
    rehearse(report,False)
    rehearse(root/"bad",False,networks=["10.0.0.0/24"],budgetFen=1,freeGiB=1,windowHours=1,cpu=1)
    assert set(pilot.view(json.loads((root/"bad").read_bytes()))["blockers"])=={
        "QuotaOrNetwork","Budget","Space","Window","DemoSizing"}
    rehearse(root/"unsupported",False,executor="AAP")
    assert not (root/"unsupported").exists()
    for update in (dict(checked=int(time.time())-86401),dict(result=dict(initial["result"],live=True))):
        try:
            pilot.view(dict(initial,**update))
        except ValueError:
            continue
        raise AssertionError("invalid report")
    assert pilot.calculate(dict(profile,arch="arm64",method="Agent-based"))["arch"]=="arm64"
    print("PASS: synthetic RH Demo, public Local wizard, quota, budget, window, drift and closed gates")
