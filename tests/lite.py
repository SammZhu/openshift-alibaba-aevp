"""End-to-end API test through the published loopback port. Never print sessions."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import urllib.request

if not __debug__:
    raise RuntimeError("Rehearsal safety checks require assertions")
pod, action, folder = sys.argv[1:]
assert re.fullmatch(r"aevp-n-[a-z0-9-]+", pod)
single = os.getenv("AEVP_TRIAL_VERSION")
if single:
    assert re.fullmatch(r"aevp-n-[0-9a-f]{12}", pod)
    assert single in json.loads(Path("backend/ocp-tools.json").read_bytes())
    assert Path(folder).name == pod
    assert Path(folder,"id").read_text() == subprocess.check_output(
        ["podman","pod","inspect","--format","{{.Id}}",pod],text=True).strip()
    assert subprocess.check_output(["podman","inspect","--format","{{.Config.Image}}",pod+"-portal"],
                                   text=True).strip()=="localhost/aevp-lite:ubi10-dev-trial"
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
if action=="run" and single:
    assert not marker.exists() and not state.exists() and not view["queue"] and not view["planning"]["deployments"]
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
if single:
    releases = planning["wizard"]["releases"]
    assert releases[single]=="Ready"
    assert all(v=="Missing" for k,v in releases.items() if k!=single)
elif sys.platform=="linux":
    assert planning["wizard"]["media"]["status"]=="Verified" and planning["wizard"]["media"]["sequence"]==1
if not single:
    assert all(planning["wizard"]["releases"][v] == "Ready" for v in ("4.20.49","4.20.50")), planning["wizard"]["releases"]
if action == "restart" and single and Path(folder,"recovered").exists():
    # Replay the audit assertions below after a cold start.
    action = "restored"
if action == "restart":
    assert m["workspace"]["history"][0]["phase"] == "Applied"
    assert planning["deployments"][0]["id"] == state.read_text()
    assert planning["deployments"][0]["phase"] == "Succeeded"
    assert m["host"]["arch"] in ("amd64", "arm64")
    if single:
        assert len(planning["deployments"])==1
        assert [t["completed"] for t in planning["deployments"][0]["targets"]]==[6]
    print("Restart preserved completed deployment")
    sys.exit()
assert action in ("run","interrupt","restored")
assert single or m["host"] is None
def asset(path):
    req = urllib.request.Request("http://127.0.0.1:18765/"+path, headers={"Host":"127.0.0.1:8765"})
    with opener.open(req, timeout=5) as response:
        return response.read().decode()


shell = asset("")
assert 'src="/wizard.js" data-portal-boot' in shell
boot = asset("wizard.js")
assert boot.encode() == Path("backend/wizard.js").read_bytes()
for script in ("automation.js", "acm.js", "fleet.js", "deploy.js", "app.js", "media-center.js", "multi.js", "alerts.js", "scans.js", "performance.js"):
    assert f"'{script[:-3]}'" in boot
    assert asset(script).encode() == Path("src" if script=="acm.js" else "backend",script).read_bytes()
assert "环境就绪" in asset("fleet.js")

def denied(name, role, body, code=409):
    try:
        request(name, role, body)
    except urllib.error.HTTPError as exc:
        assert exc.code == code, (name, exc.code)
    else:
        raise AssertionError(name)


def fault_drill():
    # Only on the dedicated single-version trial. A second request exercises
    # recovery without overwriting the successful baseline execution.
    assert single and marker.read_text()==m["installation"]
    assert len(planning["deployments"])==1 and planning["deployments"][0]["id"]==state.read_text()
    assert planning["deployments"][0]["phase"]=="Succeeded" and not planning["reserved"]["active"]
    cluster=dict(planning["wizard"]["defaults"][0], name="recovery-lab", version=single, executor="Local")
    form=dict(hubMode="isolated",clusters=[cluster])
    data=dict(inventory=planning["inventory"]["digest"],wizard=form)
    digest=request("plan-deployment","engineer",data)["planning"]["history"][0]["digest"]
    reviewed=request("freeze-install","engineer",dict(digest=digest))["planning"]["reviews"][0]
    key=dict(digest=reviewed["digest"])
    assert reviewed["manifest"]["result"]["deployment"]["items"][0]["route"]["executor"]=="Local"
    request("approve-install","reviewer",key)

    def confirm():
        review=next(x for x in request(role="engineer")["planning"]["reviews"] if x["digest"]==key["digest"])
        request("confirm-deployment","engineer",dict(key,preview=review["preview"]["digest"]))

    def poll(ident,phase):
        for _ in range(100):
            current=request()["planning"]
            job=next(j for j in current["deployments"] if j["id"]==ident)
            if job["phase"]==phase:
                return current
            assert job["phase"] in ("Queued","Running"),job["phase"]
            time.sleep(.25)
        raise RuntimeError("Timed out waiting for the rehearsal")

    confirm()
    ee=pod+"-ee"
    pod_id=Path(folder,"id").read_text()
    def inspect():
        row,=json.loads(subprocess.check_output(["podman","inspect",ee]))
        assert row["Pod"]==pod_id and row["Config"]["Image"]=="localhost/aevp-field-ee:dev-trial"
        return row["Id"]
    cid=inspect()
    job=request("run-deployment","engineer",key)["planning"]["deployments"][0]
    ident=job["id"]
    assert ident!=state.read_text()
    poll(ident,"Running")
    assert inspect()==cid
    subprocess.run(["podman","kill","--signal","KILL",cid],check=True,stdout=subprocess.DEVNULL)
    try:
        idle=poll(ident,"Failed")
        assert idle["reserved"]["active"]==0
        assert not idle["wizard"]["gate"]["rehearsal"]
        denied("retry","engineer",dict(id=ident))
        assert request()["planning"]["reserved"]["active"]==0
    finally:
        subprocess.run(["podman","start",cid],check=True,stdout=subprocess.DEVNULL)
    for _ in range(40):
        restored=request()
        if restored["management"]["engine"] and restored["planning"]["wizard"]["releases"].get(single)=="Ready":
            break
        time.sleep(1)
    else:
        raise RuntimeError("EE did not recover")
    denied("retry","engineer",dict(id=ident))
    confirm()
    request("retry","engineer",dict(id=ident))
    restored=poll(ident,"Succeeded")
    check_recovery(restored,ident)
    Path(folder,"recovered").write_text(ident)
    print("Active EE loss -> Failed, reservation released, dispatch denied, new confirmation, same job 6/6")


def check_recovery(plan,ident):
    assert len(plan["deployments"])==2 and plan["reserved"]["active"]==0
    assert {j["id"] for j in plan["deployments"]}=={ident,state.read_text()}
    for job in plan["deployments"]:
        assert job["phase"]=="Succeeded"
        assert [(t["completed"],t["provider"]) for t in job["targets"]]==[(6,"Local")]
    assert len(plan["receipts"])==3
    baseline,=[r["receipt"] for r in plan["receipts"] if r["receipt"]["execution"]==state.read_text()]
    assert (baseline["attempt"],baseline["outcome"],baseline["verdict"],baseline["mode"])==(1,"Succeeded","NOT_TESTED","Simulation")
    rows=[r for r in plan["receipts"] if r["receipt"]["execution"]==ident]
    assert sorted((r["receipt"]["attempt"],r["receipt"]["outcome"]) for r in rows)==[(1,"Failed"),(2,"Succeeded")]
    assert all(r["receipt"]["mode"]=="Simulation" and r["receipt"]["verdict"]=="NOT_TESTED" for r in rows)
    assert next(r for r in rows if r["receipt"]["attempt"]==2)["proof"]


if action=="interrupt":
    fault_drill()
    sys.exit()
if action=="restored":
    check_recovery(planning,Path(folder,"recovered").read_text())
    assert m["host"]["arch"] in ("amd64","arm64")
    print("Both jobs, cached tools and retry receipts survived restart")
    sys.exit()
assert m["workspace"]["state"] == "Ready"
marker.write_text(m["installation"])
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
for slot in (("public-lab/lab",) if single else ("public-lab/lab", "apsara-lab/lab")):
    ref = next(r for r in planning["references"] if r["slot"] == slot)
    request("issue-reference", "reviewer", dict(slot=slot, version=ref["version"]))
request("set-budget", "reviewer", dict(version=planning["budget"]["version"], monthlyFen=8000000))
p = request("collect-inventory", "engineer", {})["planning"]
wizard = dict(hubMode="isolated", clusters=p["wizard"]["defaults"][:2])
if single:
    wizard["clusters"] = wizard["clusters"][:1]
    wizard["clusters"][0].update(version=single,executor="Local")
else:
    wizard["clusters"][0]["version"] = "4.20.49"
    wizard["clusters"][1].update(version="4.20.50",executor="AAP")
for cluster in wizard["clusters"]:
    item = request("plan-deployment", "engineer", dict(inventory=p["inventory"]["digest"], wizard=dict(wizard,clusters=[cluster])))["planning"]["history"][0]
    review = request("freeze-install", "engineer", dict(digest=item["digest"]))["planning"]["reviews"][0]
    compiled = review["manifest"]["result"]["deployment"]["items"]
    assert [i["toolchain"]["release"] for i in compiled] == [cluster["version"]]
    assert all(i["toolchain"]["mode"] == "Cache" for i in compiled)
    key = dict(digest=review["digest"])
    request("approve-install", "reviewer", key)
    preview = request(role="engineer")["planning"]["reviews"][0]["preview"]["digest"]
    request("confirm-deployment", "engineer", dict(key, preview=preview))
    # An operator-side drift after approval must block dispatch before any reservation.
    def flip(tool, old, new):
        base = "/opt/ocp/{release}/{arch}/{digest}/".format(**tool)
        subprocess.run(["podman","run","--rm","--network=none","--pull=never","--cap-drop=all",
                        "-v",pod+"-tools:/opt/ocp","--entrypoint=/usr/bin/mv","localhost/aevp-field-ee:dev"+("-trial" if single else ""),
                        base+old,base+new],check=True)

    for target in compiled:
        flip(target["toolchain"],"oc","held")
        try:
            denied("run-deployment","engineer",key)
            assert request()["planning"]["reserved"]["active"] == 0
        finally:
            flip(target["toolchain"],"held","oc")
    job = request("run-deployment", "engineer", key)["planning"]["deployments"][0]
    state.write_text(job["id"])
    for attempt in range(90):
        job = request()["planning"]["deployments"][0]
        if job["phase"] not in ("Queued", "Running"):
            break
        time.sleep(1)
    assert job["phase"] == "Succeeded", job["phase"]
    assert [row["completed"] for row in job["targets"]] == [6]
if single:
    assert job["targets"][0]["provider"]=="Local"
    print(single, "Local 6/6, approval and cache drift protection · NOT_TESTED")
else:
    print("Local public + AAP Apsara via Portal, engine and EE · NOT_TESTED")
