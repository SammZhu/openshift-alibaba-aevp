"""Run authenticated HTTP requests and Chrome against a temporary loopback listener."""
import json
import os
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from server import create, runtime

os.umask(0o077)
lab = Path(sys.argv[1])
plane = runtime(sys.argv[3])
mirror = plane.__enter__()
server = create(lab, 0, mirror)
keys = json.loads((lab / "sessions.json").read_text())
thread = threading.Thread(target=server.serve_forever, daemon=True)
thread.start()


def request(action="workspace", role="viewer", data=None, status=200, account="north", origin=None):
    headers = {"Content-Type": "application/json"}
    if role:
        headers["Authorization"] = "Bearer " + keys[account][role]
    if origin:
        headers["Origin"] = origin
    req = urllib.request.Request(server.origin + "/api/v1/" + action,
                                 None if data is None else json.dumps(data).encode(), headers)
    try:
        response = urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=110)
    except urllib.error.HTTPError as exc:
        response = exc
    with response:
        assert response.code == status, (action, response.code, status)
        return json.load(response)


def tests():
    request(role=None, status=401)
    request(origin="https://example.invalid", status=403)
    request("workspace?account=south", status=404)
    request("backup", "viewer", {}, 403)
    request("backup", "reviewer", {}, 403)
    request("backup", "engineer", {"account": "south"}, 400)
    request("request-restore", "engineer", {"id": "../path"}, 400)
    assert request()["platform"]["runtime"] == sys.argv[3]
    lite = {"profile": "Lite"}
    request("discover", "viewer", lite, 403, "south")
    request("discover", "engineer", {**lite, "runtime": "Operator"}, 400, "south")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page()
        page.set_default_timeout(8000)
        page.goto(server.origin)
        page.locator("#key").fill(keys["south"]["engineer"])
        page.locator("#login").click()
        page.locator("nav [data-tab=quick]").click()
        if request(account="south")["platform"]["plan"] is None:
            page.locator("[data-action=lite]").click()
            page.get_by_text("演练完成", exact=True).first.wait_for()
        page.locator("nav [data-tab=platform]").click()
        assert page.locator("#strategy-fleet").is_disabled()
        page.locator("#provider-fleet").select_option("ACM")
        assert page.locator("#strategy-fleet").input_value() == "Existing"
        page.locator("[data-action=preset][data-value=lite]").click()
        assert page.locator("#strategy-fleet").input_value() == "Native"
        browser.close()
    setup = request(account="south")["platform"]
    assert setup["profile"] == "Lite" and setup["plan"]["phase"] == "Complete"
    assert setup["creates"] == 0 and len(setup["resources"]) == 6
    assert request("discover", "engineer", lite, account="south")["platform"] == setup
    if mirror:
        assert len([p for p in mirror.owned if "/south-demo/" in p]) == 6
        path = next(p for p in mirror.owned if "/south-demo/" in p)
        uid = mirror.owned[path]
        mirror.owned[path] = "replaced"
        request("initialize", "engineer", {"digest":setup["plan"]["digest"]}, 409, "south")
        mirror.owned[path] = uid
        assert request(account="south")["platform"] == setup
    revision = request(account="south")["repository"]["head"]
    for sample in ("public-lab", "apsara-lab"):
        payload = dict(head=revision, sample=sample)
        request("run", "engineer", {**payload, "route":{}}, 400, "south")
        first = request("run", "engineer", payload, account="south")["jobs"]
        again = request("run", "engineer", payload, account="south")["jobs"]
        assert first == again
        job, = [j for j in first if j["sample"] == sample and j["route"].get("plan") == setup["plan"]["digest"]]
        assert job["phase"] == "Succeeded" and job["hub"] == "direct" and not job["gitops"]
        assert job["route"]["automation"] == "Local" and job["route"]["delivery"] == "Manual"
        assert job["route"]["replicas"] == 2 and job["revision"] == revision
    print("PASS: Lite, direct inventory, manual delivery, local Ansible and idempotency", sys.argv[3])
    south = request(account="south")
    # Independently combine native inventory with GitOps and a remote fleet with manual delivery.
    for component, provider in (("delivery", "ArgoCD"), ("fleet", "OCM")):
        mixed = dict(setup["native"])
        mixed[component] = dict(provider=provider, strategy="Existing")
        config = {"selection": mixed, "scenario": "ready"}
        plan = request("discover", "engineer", config)["platform"]["plan"]
        ref = {"digest":plan["digest"]}
        request("accept-plan", "reviewer", ref)
        request("initialize", "engineer", ref)
        args = {"head":request()["repository"]["head"], "sample":"apsara-lab"}
        results = request("run", "engineer", args)["jobs"]
        job, = [j for j in results if j["route"].get("plan") == plan["digest"]]
        assert job["phase"] == "Succeeded" and bool(job["gitops"]) == (component == "delivery")
        assert (job["hub"] == "direct") == (component == "delivery")
    blocked = request("discover", "engineer", {**config, "scenario":"unhealthy"})["platform"]
    assert blocked["plan"]["phase"] == "Blocked" and not blocked["deliveryEnabled"]
    request("run", "engineer", args, 409)
    switch = request("discover", "engineer", lite)["platform"]["plan"]
    assert switch["phase"] == "AwaitingApproval"
    request("initialize", "engineer", {"digest":switch["digest"]}, 409)
    request("run", "engineer", args, 409)
    components = {"fleet":"OCM", "delivery":"ArgoCD", "automation":"AWX"}
    spec = {"scenario": "interrupt", "selection": {
            name: {"provider": provider, "strategy": "Install"} for name, provider in components.items()}}
    request("discover", "viewer", spec, 403)
    request("discover", "engineer", {**spec, "credential":"raw"}, 400)
    old = request("discover", "engineer", spec)["platform"]["plan"]
    plan = request("discover", "engineer", spec)["platform"]["plan"]
    review = {"digest": plan["digest"]}
    request("accept-plan", "reviewer", {"digest": old["digest"]}, 409)
    request("accept-plan", "engineer", review, 403)
    request("accept-plan", "reviewer", review, 409, "south")
    request("initialize", "engineer", review, 409)
    request("run", "engineer", {"head":request()["repository"]["head"], "sample":"apsara-lab"}, 409)
    request("accept-plan", "reviewer", review)
    partial = request("initialize", "engineer", review)["platform"]
    assert partial["plan"]["phase"] == "Failed" and partial["plan"]["completed"] == ["fleet"]
    complete = request("initialize", "engineer", review)["platform"]
    assert not partial["deliveryEnabled"] and complete["deliveryEnabled"]
    assert complete["creates"] == 3 and complete["plan"]["phase"] == "Complete"
    assert request("initialize", "engineer", review)["platform"] == complete
    assert request(account="south") == south
    print("PASS: scoped plan approvals, durable checkpoint, recovery and no duplicate creates")
    start = request()["repository"]
    head = start["head"]
    if start["proposal"]:
        request("reject", "reviewer", {"head":head, "proposal": start["proposal"]})
    replicas = 4 if "to 4" not in start["history"][0] else 5
    # Return to baseline after each run so the same commands are repeatable.
    for n in (replicas, 3, 6):
        try:
            view = request("propose", "engineer", {"head":head, "replicas":n})
            break
        except AssertionError as exc:
            if "409" not in str(exc):
                raise
    else:
        raise AssertionError("no valid proposal")
    repo = view["repository"]
    assert "replicas" in repo["diff"] and head == repo["head"]
    review = {"head":head, "proposal":repo["proposal"]}
    request("approve", "engineer", review, 403)
    request("approve", "reviewer", {**review, "head":"wrong"}, 409)
    request("approve", "reviewer", review, 409, "south")
    new = request("approve", "reviewer", review)["repository"]["head"]
    assert new == review["proposal"]
    args = {"head":new, "sample":"public-lab"}
    request("run", "engineer", {**args, "head":head}, 409)
    request("run", "engineer", args)
    jobs = request("run", "engineer", args)["jobs"]
    assert len([j for j in jobs if j["revision"] == new and j["phase"] == "Succeeded"]) == 1
    assert request(account="south") == south
    proposal = request("rollback", "engineer", {"head":new})["repository"]["proposal"]
    request("approve", "reviewer", {"head":new, "proposal":proposal})
    ident = request("backup", "engineer", {})["backups"]
    item = next(i for i in ident if i["state"] == "Ready")
    backup = {"id":item["id"]}
    request("request-restore", "engineer", backup, 404, "south")
    request("verify-restore", "reviewer", backup, 409)
    request("request-restore", "engineer", backup)
    request("verify-restore", "engineer", backup, 403)
    restored = request("verify-restore", "reviewer", backup)
    assert any(b["id"] == backup["id"] and b["state"] == "Verified" for b in restored["backups"])
    assert restored["jobs"] == jobs and request(account="south") == south
    request("verify-restore", "reviewer", backup, 409)
    wrong = request("backup", "engineer", {})["backups"]
    tamper = next(row["id"] for row in wrong if row["state"] == "Ready")
    request("request-restore", "engineer", {"id": tamper})
    (lab / "north" / (tamper + ".dump")).write_bytes(b"invalid archive")
    request("verify-restore", "reviewer", {"id": tamper}, 409)
    assert any(b["id"] == tamper and b["state"] == "Failed" for b in request()["backups"])
    assert request()["jobs"] == jobs
    print("PASS: tenant databases, scoped roles, version review, rollback, replay and isolated restore")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page()
        page.set_default_timeout(5000)
        page.goto(server.origin)
        for role in ("viewer","engineer","reviewer"):
            page.locator("#key").fill(keys["north"][role])
            page.locator("#login").click()
            page.locator("nav [data-tab=platform]").click()
            assert page.locator("[data-action=discover]").count() == int(role=="engineer")
            if role == "engineer":
                page.locator("[data-value=community]").click()
                assert page.locator("#provider-automation").input_value() == "AWX"
                page.locator("#scenario").select_option("unsupported")
                page.locator("[data-action=discover]").click()
                page.get_by_text("不在样例版本范围", exact=True).first.wait_for()
                page.locator("[data-tab=jobs]").click()
                page.get_by_text("请完成平台初始化", exact=False).wait_for()
                assert not page.locator("[data-action=run]").count()
            page.locator("[data-tab=repository]").click()
            assert page.locator("[data-action=propose]").count() == int(role=="engineer")
            page.locator("[data-tab=backups]").click()
            page.get_by_text("已验证", exact=True).first.wait_for()
            assert page.locator("[data-action=backup]").count() == int(role=="engineer")
            page.locator("#logout").click()
            assert not page.locator("#key").input_value()
        # Review and execute a read-only community plan using the actual role controls.
        for role, action, result in (("engineer", "discover", "待复核"),
                                     ("reviewer", "accept-plan", "已批准"),
                                     ("engineer", "initialize", "演练完成")):
            page.locator("#key").fill(keys["north"][role])
            page.locator("#login").click()
            page.locator("nav [data-tab=platform]").click()
            if action == "discover":
                page.locator("#scenario").select_option("ready")
                for c in components:
                    page.locator("#strategy-"+c).select_option("Existing")
            page.locator(f"[data-action={action}]").click()
            page.get_by_text(result, exact=True).first.wait_for()
            page.get_by_text("资源归属 · 当前租户 north", exact=False).first.wait_for()
            page.locator("#logout").click()
        browser.close()
    server.expires = 0
    request(status=401)
    print("PASS: portal role controls, backup history, logout and expiry")


try:
    tests()
finally:
    server.shutdown()
    server.server_close()
    (lab / "sessions.json").unlink(missing_ok=True)
    plane.__exit__(None, None, None)
