"""Authenticated deployment wizard, dispatch and restart tests in both Portal modes."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import threading
import install_gate
from bootstrap import digest
from unittest.mock import patch
from ledger import connect
import execution
import workflow
import receipts


def exercise(page, server, request, keys, wait_for, finished):
    space = server.spaces["north"]
    budget = request()["planning"]["budget"]
    request("set-budget", "reviewer", dict(version=budget["version"], monthlyFen=8000000))
    p = request("collect-inventory", "engineer", {})["planning"]
    wizard = dict(hubMode="isolated", clusters=p["wizard"]["defaults"][:2])
    assert all(c["version"] == "" for c in wizard["clusters"])
    for target in wizard["clusters"]:
        target["version"] = "4.20.50"
    data = dict(inventory=p["inventory"]["digest"], wizard=wizard)
    request("plan-deployment", "viewer", data, 403)
    for delta in [dict(version=""),dict(version="latest"),dict(targetArch="other"),dict(executor="Shell"), dict(name="../path"), dict(extra_vars={}), dict(model=True),
                  dict(region="apsara-lab"), dict(slot="arbitrary"), dict(verify=2), dict(rep=0)]:
        bad = deepcopy(data)
        bad["wizard"]["clusters"][0].update(delta)
        request("plan-deployment", "engineer", bad, 400)

    def login(role):
        page.locator("#key").fill(keys["north"][role])
        page.locator("#login").click()
        page.locator("nav [data-tab=inbox]" if role=="reviewer" else "nav [data-tab=deploy]").click()

    def send(action, selector=None):
        with page.expect_response("**/"+action) as result:
            page.locator(selector or f"[data-action={action}]").first.click()
        assert result.value.ok, (action,result.value.status)
        page.locator('#console[aria-busy="false"]').wait_for()
        return result.value.json()["planning"]

    login("engineer")
    current_gate = page.locator("article #liveContent > .depGate")
    current_gate.get_by_text("实机执行已锁定",exact=True).wait_for()
    if p["wizard"]["gate"]["material"]["status"] == "Verified":
        current_gate.get_by_text(f"已验签 · {p['wizard']['gate']['material']['files']} 个源码文件",exact=True).wait_for()
    page.locator("[data-deploy=new]").click()
    page.locator("[data-deploy=next]").click()
    assert page.locator("#dep-version").input_value() == ""
    page.locator("#dep-version").select_option("4.20.49")
    page.locator("[data-deploy=next]").click()
    page.locator("#dep-name").fill("new-public")
    page.locator("#dep-method").select_option("Agent-based")
    assert page.locator("#dep-name").input_value() == "new-public"
    page.locator("#dep-rep").select_option("2")
    page.locator("[data-deploy=next]").click()
    page.locator("#dep-verify").select_option("1")
    for _ in range(2):
        page.locator("[data-deploy=next]").click()
    view = send("plan-deployment","[data-deploy=assess]")
    planned = view["history"][0]
    local, = planned["deployment"]["items"]
    private=dict(wizard["clusters"][1],name="new-private",executor="AAP",verify=1)
    isolated=dict(wizard,clusters=[private])
    other=request("plan-deployment","engineer",dict(data,wizard=isolated))["planning"]["history"][0]
    aap,=other["deployment"]["items"]
    wizard["clusters"]=wizard["clusters"][:1]
    assert [i["toolchain"]["release"] for i in (local,aap)] == ["4.20.49","4.20.50"]
    assert local["workers"] == 4 and local["name"] == "new-public" and local["route"]["executor"] == "Local"
    assert "07-install-cluster-agent" in local["stages"][2]
    assert aap["name"] == "new-private" and "apsara/12/12" in aap["stages"][4]
    assert aap["route"]["template"] == 42 and aap["diskTest"]
    assert all("acm" not in i["stages"][5] and "gitops" not in i["stages"][5] for i in (local,aap))
    page.locator("[data-deploy=freeze]").wait_for()
    frozen = send("freeze-install","[data-deploy=freeze]")["reviews"][0]["digest"]
    storage = request()["planning"]["mediaStorage"]
    assert storage["plans"] >= 1 and storage["protected"] >= 2
    with connect(space.database) as db:
        pins = {v[0] for v in db.execute("SELECT digest FROM media_pins WHERE frozen=%s",(frozen,))}
        assert pins == {p[0] for item in (local,) for p in item["toolchain"]["archives"].values()}
    payload = dict(digest=frozen)
    request("run-deployment","engineer",payload,409)
    request("approve-install","engineer",payload,403)
    page.locator("#logout").click()
    login("reviewer")
    page.locator(f'[data-ref="{frozen}"]').click()
    send("approve-install","dialog [data-yes]")
    request("run-install","engineer",payload,409)
    request("run-deployment","reviewer",payload,403)
    request("run-deployment","engineer",payload,409,"south")
    request("run-deployment","engineer",dict(payload, executor="Local"),400)
    request("run-deployment","engineer",dict(payload, simulation=False),400)
    request("run-live","engineer",payload,403)
    import os
    with patch.dict(os.environ, {"AEVP_DELIVERY_SIG":"/missing.sig"}):
        assert request()["planning"]["wizard"]["gate"]["material"]["status"] == "Rejected"
        request("run-deployment","engineer",payload,409)
        assert request()["planning"]["reserved"]["active"] == 0
    page.locator("#logout").click()
    login("engineer")

    def confirm(key):
        reviews = request(role="engineer")["planning"]["reviews"]
        value = next(r["preview"] for r in reviews if r["digest"] == key["digest"])
        request("confirm-deployment","engineer",dict(key, preview=value["digest"]))

    request("run-deployment","engineer",payload,409)
    request("confirm-deployment","engineer",dict(payload,preview="0"*64),409)
    request("confirm-deployment","reviewer",dict(payload,preview="0"*64),403)
    send("confirm-deployment",f'[data-action=confirm-deployment][data-value="{frozen}"]')
    with connect(space.database) as db:
        db.execute("UPDATE deployment_confirmations SET confirmed=now()-interval '6 minutes' WHERE frozen=%s",(frozen,))
    request("run-deployment","engineer",payload,409)
    page.locator("article .liveBar [data-now]").click()
    page.locator("article .liveBar [data-now]:enabled").wait_for()
    send("confirm-deployment",f'[data-action=confirm-deployment][data-value="{frozen}"]')

    # Lose the first HTTP response after the mock inbox has committed the workflow.
    call = workflow.Controller.call
    launches = []
    def drop(client, path, body=None):
        result = call(client, path, body)
        if path.endswith("/launch/"):
            launches.append(result)
            raise ConnectionResetError()
        return result

    import hashlib
    import handoff
    ref=request("freeze-install","engineer",dict(digest=other["digest"]))["planning"]["reviews"][0]
    second=dict(digest=ref["digest"])
    request("approve-install","reviewer",second)
    confirm(second)
    with patch.object(workflow.Controller,"call",drop),patch.object(handoff,"INVENTORY",hashlib.sha256(b"fixture").hexdigest()):
        request("run-deployment","engineer",second)
        private_done=wait_for("north",finished,95)["planning"]
        private_body=private_done["receipts"][0]["receipt"]
        assert private_body["outcome"]=="Succeeded" and len(private_body["deployment"][0]["jobs"])==6
    with patch.object(workflow.Controller, "call", drop), patch.object(
            handoff,"INVENTORY",hashlib.sha256(b"fixture").hexdigest()):
        queued = send("run-deployment",f'[data-action=run-deployment][data-value="{frozen}"]')
        ident = queued["deployments"][0]["id"]
        assert request("run-deployment","engineer",payload)["planning"]["deployments"][0]["id"] == ident
        page.reload()
        done = wait_for("north", finished, 95)["planning"]
    assert len(launches) == 1
    row = done["deployments"][0]
    assert row["phase"] == "Succeeded" and all(r["completed"] == 6 for r in row["targets"]), row["targets"]
    assert len(row["targets"])==1 and row["targets"][0]["provider"]=="Local"
    assert done["reserved"]["active"] == 0
    login("engineer")
    page.locator(".depRun").first.get_by_text(ident, exact=True).wait_for()
    with page.expect_download() as download:
        page.locator(".depRun [data-download=receipt]").first.click()
    artifact = space.folder/"deployment.json"
    download.value.save_as(artifact)
    signed = json.loads(artifact.read_bytes())
    body = receipts.check_signature(space.signer.public_key(), dict(body=signed["receipt"],signature=signed["proof"]))
    assert body["verdict"] == "NOT_TESTED" and body["deployment"] == row["targets"]
    assert len(body["handoff"])==1
    page.locator('[data-deploy=site]').click()
    page.locator(".siteTarget").nth(1).wait_for(timeout=4000)
    targets=page.locator(".siteTarget").filter(has_text=ident[:8])
    assert targets.count()==1
    locked=page.locator(".siteView .deployHero button")
    assert locked.is_disabled() and locked.inner_text()=="启动实机安装 · 尚未开放"
    assert locked.evaluate("b=>getComputedStyle(b).color!==getComputedStyle(b).backgroundColor")
    assert targets.locator(".done").count()==0
    page.locator("#logout").click()
    from site_checks import exercise_site
    exercise_site(space,page,login,request,body,private_body)
    assert body["gate"]["live"] is False and body["gate"] == planned["deployment"]["gate"]
    assert body["confirmation"]["preview"] and all(t["worker"] for t in body["deployment"])
    assert body["play"] == planned["deployment"]["localPlay"]
    args = dict(artifact_type="deployment", bundle_file=str(artifact.resolve()),
                trust_file=str((space.folder/"preflight.pem").resolve()), expected_frozen=frozen,
                expected_execution=ident, expected_attempt=str(body["attempt"]))
    check = subprocess.run([str(Path(sys.executable).parent/"ansible-playbook"), "-i", "localhost,",
                            "verify-linked.yml", "-e", json.dumps(args)], capture_output=True, text=True)
    assert check.returncode == 0 and "NOT_TESTED" in check.stdout, check.stdout[-500:]
    from verify_linked import verify_deployment
    from repository import Conflict
    tampered = deepcopy(signed)
    tampered["receipt"]["deployment"][0]["completed"] = 5
    corrupt = space.folder/"tampered-deployment.json"
    corrupt.write_text(json.dumps(tampered))
    try:
        verify_deployment(str(corrupt.resolve()),args["trust_file"],frozen,ident,args["expected_attempt"])
    except Conflict:
        pass
    else:
        raise AssertionError("tampered deployment was accepted")
    print("PASS: independent installation plans, RBAC, reload, signed results, lost launch response and lookup")

    def submit(form):
        result = request("plan-deployment","engineer",dict(data,wizard=form))["planning"]["history"][0]
        review = request("freeze-install","engineer",dict(digest=result["digest"]))["planning"]["reviews"][0]
        key = dict(digest=review["digest"])
        request("approve-install","reviewer",key)
        confirm(key)
        return key

    key = submit(wizard)
    with patch.object(workflow, "run", side_effect=AssertionError("Local must not contact AAP")), \
            patch.object(execution, "run_local", side_effect=["Failed"]) as runner:
        request("run-deployment","engineer",key)
        failed = wait_for("north",finished)["planning"]["deployments"][0]
        assert failed["phase"] == "Failed" and runner.call_count == 1
    assert failed["targets"][0]["state"]=="Failed"
    with patch.object(workflow, "run", side_effect=AssertionError("duplicate dispatch")) as duplicate:
        request("retry","engineer",dict(id=failed["id"]),409)
        confirm(key)
        request("retry","engineer",dict(id=failed["id"]))
        assert wait_for("north",finished)["planning"]["deployments"][0]["phase"] == "Succeeded"
        assert not duplicate.called
    with connect(space.database) as db:
        assert db.execute("SELECT count(*) FROM mock_workflows WHERE intent=%s",
                          (private_body["deployment"][0]["intent"],)).fetchone()[0] == 1
    print("PASS: Local isolation, single failure, no duplicate successful target on retry")

    key = submit(dict(hubMode="shared", clusters=[dict(wizard["clusters"][0], name="resume-public")]))
    with space.worker.lock, connect(space.database) as db:
        install_gate.handle(db,space,"run-deployment",key,digest(["lab","north","engineer"]))
        ident = db.execute("SELECT id FROM executions WHERE request_key=%s",
                           ("install-"+key["digest"],)).fetchone()[0]
        execution.log(db, ident, "Running", "Interrupted rehearsal")
        db.execute("UPDATE deployment_targets SET state='Running',completed=2 WHERE execution=%s", (ident,))
        execution.recover(db)
    state = request()["planning"]
    assert state["reserved"]["active"] == 0 and state["deployments"][0]["phase"] == "Failed"
    confirm(key)
    import copy
    other = copy.copy(space)
    other.folder = space.folder/"second-node"
    other.folder.mkdir(mode=0o700,exist_ok=True)
    second = execution.Worker(other,server.validators)
    with space.worker.lock, patch.object(execution,"run_local",wraps=execution.run_local) as runner:
        space.handle("retry",dict(id=ident),server.validators,digest(["lab","north","engineer"]))
        with connect(space.database) as first:
            first.execute("SELECT pg_advisory_lock(871401)")
            assert not second.take_one()
        assert second.take_one()
        assert runner.call_args.args[2] == 2
    resumed = wait_for("north",finished)["planning"]["deployments"][0]
    assert resumed["phase"] == "Succeeded" and resumed["targets"][0]["worker"] == second.node
    assert space.worker.cancelled(ident)
    print("PASS: second execution node resumes PostgreSQL checkpoint only after lock release")

    key = submit(dict(hubMode="shared", clusters=[dict(wizard["clusters"][0], executor="AAP", name="cancel-public")]))
    launched, release = threading.Event(), threading.Event()
    cancelled = []
    def pause(client, path, body=None):
        result = call(client, path, body)
        if path.endswith("/launch/"):
            launched.set()
            assert release.wait(20)
        if path.endswith("/cancel/"):
            cancelled.append(result["status"])
        return result

    with patch.object(workflow.Controller, "call", pause):
        row = request("run-deployment","engineer",key)["planning"]["deployments"][0]
        try:
            assert launched.wait(20)
            assert not second.take_one()
            with connect(space.database) as watcher:
                execution.recover(watcher)
                assert watcher.execute("SELECT phase FROM executions WHERE id=%s",(row["id"],)).fetchone()[0] == "Running"
            request("cancel","engineer",dict(id=row["id"]))
        finally:
            release.set()
        state = wait_for("north",finished)["planning"]
    assert cancelled == ["canceled"] and state["reserved"]["active"] == 0
    assert state["deployments"][0]["targets"][0]["state"] == "Cancelled"
    print("PASS: checkpoint recovery and confirmed AAP workflow cancellation")

    # Drift on a queued workflow must terminate locally, never fall back to Local.
    for after in (False, True):
        key = submit(dict(hubMode="shared", clusters=[dict(wizard["clusters"][0], executor="AAP",
                                                           name="drift-late" if after else "drift-early")]))
        seen = []
        def drift(client, path, body=None):
            result = call(client,path,body)
            if path.endswith("/launch/"):
                seen.append(result["workflow_job"])
            if path == "workflow_job_templates/41/" and (seen or not after):
                result["instanceGroup"] = "apsara-isolated"
            return result
        with patch.object(workflow.Controller,"call",drift), patch.object(execution,"run_local") as fallback:
            request("run-deployment","engineer",key)
            view = wait_for("north",finished)["planning"]
            assert not fallback.called and view["reserved"]["active"] == 0
        target = view["deployments"][0]["targets"][0]
        assert target["state"] == "Failed" and target["completed"] == 0 and len(seen) == int(after)
        if after:
            with connect(space.database) as db:
                assert db.execute("SELECT status FROM mock_workflows WHERE id=%s",(seen[0],)).fetchone()[0] == "canceled"
    print("PASS: rejected live overrides, untrusted delivery, AAP drift before and after dispatch")
