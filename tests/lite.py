"""End-to-end API test through the published loopback port. Never print sessions."""
import json
from pathlib import Path
import re
import subprocess
import sys
import time
import urllib.request

pod, action, folder = sys.argv[1:]
assert re.fullmatch(r"aevp-n-[a-z0-9-]+", pod)
state = Path(folder) / "execution"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def request(name="workspace", role="viewer", data=None):
    headers = {"Content-Type": "application/json", "Host": "127.0.0.1:8765",
               "Authorization": "Bearer " + keys[role]}
    url = "http://127.0.0.1:18765/api/v1/" + name
    req = urllib.request.Request(url, None if data is None else json.dumps(data).encode(), headers)
    with opener.open(req, timeout=45) as response:
        doc = json.load(response)
    assert doc["verdict"] == "NOT_TESTED" and doc["liveEvidence"] is False
    return doc


def read_sessions():
    raw = subprocess.check_output(["podman", "exec", pod+"-portal", "cat",
                                   "artifacts/web/sessions.json"], stderr=subprocess.DEVNULL, timeout=15)
    return json.loads(raw)["north"]


for attempt in range(45):
    try:
        keys = read_sessions()
        view = request()
        if action == "down" or view["management"]["engine"]:
            break
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    time.sleep(2)
else:
    raise RuntimeError("Portal or engine unavailable")

m = view["management"]
assert m["mode"] == "Podman" and m["live"] is False and m["postgres"] // 10000 == 16
assert re.fullmatch("[a-f0-9]{32}",m["installation"])
marker = Path(folder)/"installation"
if action=="run":
    marker.write_text(m["installation"])
if action in ("down","restart"):
    assert m["installation"]==marker.read_text()
planning = view["planning"]
gate = planning["wizard"]["gate"]
assert gate["live"] is False
if action == "down":
    assert m["engine"] is None and not gate["rehearsal"]
    print("No fallback when EE is down")
    sys.exit()
assert m["engine"]["index"] == json.loads(Path("fixtures/delivery-index.json").read_bytes())
assert m["engine"]["tools"]["ansible-playbook"] and m["engine"]["tools"]["aliyun"]
assert m["engine"]["toolchain"]["versions"] == json.loads(Path("backend/field-tools.json").read_bytes())["version"]
assert m["engine"]["toolchain"]["live"] is False
assert gate["rehearsal"] and gate["environment"]["appliance"] == m["engine"]
if action == "empty":
    assert planning["wizard"]["media"]["status"]=="Builtin"
    assert set(planning["wizard"]["releases"].values()) == {"Missing"}
    assert all(not m["engine"]["tools"][key] for key in ("oc","kubectl","openshift-install"))
    sys.exit()
if sys.platform=="linux":
    assert planning["wizard"]["media"]["status"]=="Verified" and planning["wizard"]["media"]["sequence"]==1
assert all(planning["wizard"]["releases"][v] == "Ready" for v in ("4.20.49","4.20.50")), planning["wizard"]["releases"]
if action == "restart":
    assert m["workspace"]["history"][0]["phase"] == "Applied"
    assert planning["deployments"][0]["id"] == state.read_text()
    assert planning["deployments"][0]["phase"] == "Succeeded"
    assert m["host"]["arch"] in ("amd64", "arm64")
    print("Restart preserved completed deployment")
    sys.exit()
assert action == "run"
assert m["host"] is None
assert "环境就绪中心" in opener.open(urllib.request.Request(
    "http://127.0.0.1:18765/app.js", headers={"Host":"127.0.0.1:8765"}), timeout=5).read().decode()

def denied(name, role, body, code=409):
    try:
        request(name, role, body)
    except urllib.error.HTTPError as exc:
        assert exc.code == code, (name, exc.code)
    else:
        raise AssertionError(name)


assert m["workspace"]["state"] == "Ready"
subprocess.run(["podman","exec",pod+"-portal","chmod","0755","artifacts/web/north/deployments"],check=True)
drift = request()
assert not drift["planning"]["wizard"]["gate"]["rehearsal"]
workspace = drift["management"]["workspace"]
assert workspace["state"] == "Permissions"
proposal = dict(digest=workspace["digest"])
denied("request-repair", "viewer", proposal, 403)
denied("request-repair", "engineer", dict(proposal, path="/tmp"))
denied("request-repair", "engineer", dict(digest="0"*64))
for review_action in ("reject-repair", "approve-repair"):
    row = request("request-repair","engineer",proposal)["management"]["workspace"]["history"][0]
    ticket = dict(ticket=row["ticket"])
    denied("apply-repair","engineer",ticket)
    denied("approve-repair","engineer",ticket,403)
    request(review_action,"reviewer",ticket)
    if review_action == "reject-repair":
        denied("apply-repair","engineer",ticket)
repaired = request("apply-repair","engineer",ticket)["management"]["workspace"]
assert repaired["state"] == "Ready" and repaired["history"][0]["phase"] == "Applied"
denied("apply-repair","engineer",ticket)
for slot in ("public-lab/lab", "apsara-lab/lab"):
    ref = next(r for r in planning["references"] if r["slot"] == slot)
    request("issue-reference", "reviewer", dict(slot=slot, version=ref["version"]))
request("set-budget", "reviewer", dict(version=planning["budget"]["version"], monthlyFen=8000000))
p = request("collect-inventory", "engineer", {})["planning"]
wizard = dict(hubMode="isolated", clusters=p["wizard"]["defaults"][:2])
wizard["clusters"][0]["version"] = "4.20.49"
wizard["clusters"][1].update(version="4.20.50",executor="AAP")
item = request("plan-deployment", "engineer", dict(inventory=p["inventory"]["digest"], wizard=wizard))["planning"]["history"][0]
review = request("freeze-install", "engineer", dict(digest=item["digest"]))["planning"]["reviews"][0]
compiled = review["manifest"]["result"]["deployment"]["items"]
assert [i["toolchain"]["release"] for i in compiled] == ["4.20.49","4.20.50"]
assert all(i["toolchain"]["mode"] == "Cache" for i in compiled)
key = dict(digest=review["digest"])
request("approve-install", "reviewer", key)
preview = request(role="engineer")["planning"]["reviews"][0]["preview"]["digest"]
request("confirm-deployment", "engineer", dict(key, preview=preview))
# An operator-side drift after approval must block dispatch before any reservation.
def flip(tool, old, new):
    base = "/opt/ocp/{release}/{arch}/{digest}/".format(**tool)
    subprocess.run(["podman","run","--rm","--network=none","--pull=never","--cap-drop=all",
                    "-v",pod+"-tools:/opt/ocp","--entrypoint=/usr/bin/mv","localhost/aevp-field-ee:dev",
                    base+old,base+new],check=True)

for target in compiled:
    flip(target["toolchain"],"oc","held")
    denied("run-deployment","engineer",key)
    assert request()["planning"]["reserved"]["active"] == 0
    flip(target["toolchain"],"held","oc")
job = request("run-deployment", "engineer", key)["planning"]["deployments"][0]
state.write_text(job["id"])
for attempt in range(90):
    job = request()["planning"]["deployments"][0]
    if job["phase"] not in ("Queued", "Running"):
        break
    time.sleep(1)
assert job["phase"] == "Succeeded", job["phase"]
assert [row["completed"] for row in job["targets"]] == [6, 6]
print("Local public + AAP Apsara via Portal, engine and EE · NOT_TESTED")
