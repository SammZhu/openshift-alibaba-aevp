"""Release observations must fail closed, including in the manual workflow."""
import json
from pathlib import Path
import sys
import yaml

sys.path.insert(0,str(Path("packaging").resolve()))
from preflight import evaluate, fixtures

workflow = yaml.safe_load(Path(".github/workflows/release.yml").read_text())
assert workflow["permissions"] == {"contents":"read"} and workflow["on"] == {"workflow_dispatch":None}
assert set(workflow["jobs"]) == {"prepare","indexes"}
job = workflow["jobs"]["prepare"]
assert {row["arch"] for row in job["strategy"]["matrix"]["include"]} == {"amd64","arm64"}
assert "permissions" not in workflow["jobs"]["indexes"]
assert "permissions" not in job and "environment" not in job and "refs/heads/main" in job["if"]
assert job["steps"][0]["with"]["persist-credentials"] is False
assert [step["run"] for step in job["steps"] if "run" in step] == [
    "python -m pip install ansible-core==2.18.20",
    "ansible-playbook -i localhost, rehearse-release.yml -e download_assets=true"]
output = Path(sys.argv[1])
policy = yaml.safe_load(Path("packaging/release-policy.yml").read_text())
item, event, review, objects = fixtures(output,policy,sys.argv[2])
receipt = json.loads((output/"release/preflight.json").read_text())
assert evaluate(item,event,review,objects) == receipt and receipt["releaseAuthorized"] is False
for e,r,registry in [
    ({"ref":"refs/heads/main"},{},objects),({"protected":False},{},objects),
    ({"type":"pull_request"},{},objects),({"repository":"other/repo"},{},objects),
    ({"revision":"wrong"},{},objects),({"environment":"dev"},{},objects),
    ({},{"reviewer":event["actor"]},objects),({},{"candidate":{**item,"plan":"changed"}},objects),
    ({},{"decision":"Rejected"},objects),({},{},{}),({},{},{**objects,"manager":objects["bundle"]}),
    ({},{},{**objects,"bundle":(objects["bundle"][0],b"other SPDX")})]:
    try:
        evaluate(item,{**event,**e},{**review,**r},registry)
    except ValueError:
        continue
    raise AssertionError("unsafe release observation accepted")
print("PASS: manual workflow boundary and twelve release gate refusals")
