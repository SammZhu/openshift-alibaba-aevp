"""Run authenticated HTTP requests and Chrome against a temporary loopback listener."""
import json
import os
import sys
import threading
import time
import secrets
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from server import create, runtime, execution
from bootstrap import digest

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


def wait_for(account, predicate, seconds=60):
    deadline = time.monotonic()+seconds
    while time.monotonic() < deadline:
        view = request(account=account)
        if predicate(view):
            return view
        time.sleep(0.2)
    raise AssertionError([(t["kind"], t["phase"], t["logs"][-1]) for t in view["queue"][:4]])


def finished(view):
    return not any(t["phase"] in ("Queued", "Running", "Cancelling") for t in view["queue"])


def recovery_checks():
    from ledger import connect
    from repository import Conflict
    # Roll back the fault injection before letting the queue poll again.
    space = server.spaces["north"]
    with space.worker.lock, connect(space.database) as db, db.transaction(force_rollback=True):
        for phase,expected in (("Running","Failed"), ("Cancelling","Cancelled"), ("Queued","Queued")):
            key = secrets.token_hex(12)
            execution.enqueue(db, "Review", "public-lab", key, {})
            ident = db.execute("SELECT id FROM executions WHERE request_key=%s", (key,)).fetchone()[0]
            execution.log(db, ident, phase, "restart test")
            execution.recover(db)
            assert db.execute("SELECT phase FROM executions WHERE id=%s", (ident,)).fetchone()[0] == expected
        db.execute("UPDATE registrations SET uid='other-identity' WHERE name='public-lab'")
        try:
            execution.registration.register(db, "north", "public-lab")
            raise AssertionError("cluster identity was overwritten")
        except Conflict:
            pass
    review = dict(cluster_alias="public-lab", cluster_uid="direct-public-lab",
                  version="offline", source="Fixture", operation="ReadOnly")
    release = dict(target="apsara-lab", revision="a"*40, replicas=2)
    for kind, fields in [("Shell", review), ("Review", {}), ("Review", dict(review, token="secret")),
                         ("Review", dict(review, cluster_uid="direct-apsara-lab")),
                         ("Review", dict(review, operation="Write")),
                         ("Release", dict(release, replicas=True)), ("Release", dict(release, command="skip")),
                         ("Release", dict(release, revision="{{ lookup }}"))]:
        try:
            execution.run_play(kind, fields, lambda: False, timeout=0)
            raise AssertionError("unexpected runner input accepted")
        except Conflict:
            pass
    assert execution.run_play("Review", review, lambda:False, timeout=0) == "Timed out"
    print("PASS: interrupted worker recovery, UID protection and execution deadline")


def queue_checks():
    uid = "demo-hub-main-public-lab"
    group = dict(uid=uid, label="工程验证", revision=0)
    for role in ("viewer", "reviewer"):
        request("maintenance-on", role, {}, 403)
    request("maintenance-on", "engineer", {})
    assert request()["maintenance"]["enabled"]
    assert not request(account="south")["maintenance"]["enabled"]
    request("save-group", "engineer", group, 409)
    request("maintenance-off", "engineer", {})
    assert not request()["maintenance"]["enabled"]
    request("save-group", "viewer", group, 403)
    request("save-group", "reviewer", group, 403)
    request("save-group", "engineer", dict(group,uid="outside"), 400)
    request("save-group", "engineer", dict(group,label="a"*25), 400)
    request("save-group", "engineer", group)
    request("save-group", "engineer", group, 409)
    assert uid not in request(account="south")["fleetGroups"]
    assert request()["fleetGroups"][uid] == dict(label="工程验证",revision=1)
    request("save-group", "engineer", dict(group,label="",revision=1))
    request("save-group", "engineer", group, 409)
    name = {"name":"public-lab"}
    request("register", "viewer", name, 403)
    request("register", "engineer", {**name, "server":"https://example.invalid"}, 400)
    request("register", "engineer", {"name":"../unsafe"}, 400)
    first = request("register", "engineer", name)
    assert first["registry"]["clusters"][0]["source"] == "Fixture"
    assert len(request("register", "engineer", name)["registry"]["clusters"]) == 1
    payload = dict(**name,key=secrets.token_hex(12))
    request("review-cluster", "engineer", payload, 409, "south")
    request("review-cluster", "engineer", {**payload, "playbook":"invalid"}, 400)
    regular = execution.PLAYS["Review"]
    execution.PLAYS["Review"] = ROOT / "integration/wait.yml"
    queued = request("review-cluster", "engineer", payload)["queue"][0]
    ref = {"id":queued["id"]}
    request("cancel", "viewer", ref, 403)
    request("cancel", "engineer", ref, 404, "south")
    request("review-cluster", "engineer", payload)
    running = wait_for("north", lambda v: v["queue"][0]["phase"] == "Running")
    assert running["queue"][0]["id"] == ref["id"]
    waiting = request("review-cluster", "engineer", dict(**name,key=secrets.token_hex(12)))["queue"][0]
    assert waiting["phase"] == "Queued"
    request("cancel", "engineer", {"id":waiting["id"]})
    request("backup", "engineer", {}, 409)
    request("cancel", "engineer", ref)
    done = wait_for("north", finished)
    assert all(t["phase"] == "Cancelled" for t in done["queue"][:2])
    execution.PLAYS["Review"] = regular
    request("retry", "engineer", ref)
    done = wait_for("north", finished)
    task, = [t for t in done["queue"] if t["id"] == ref["id"]]
    assert task["phase"] == "Succeeded" and "Explicit retry" in str(task["logs"])
    request("cancel", "engineer", ref, 409)
    assert not request(account="south")["registry"]["clusters"]
    print("PASS: scoped registration, queue deduplication, active and queued cancellation, retry and logs")


def planning_checks():
    from datetime import datetime, timedelta, timezone
    from ledger import connect
    import planning
    from repository import Conflict

    plan = json.loads((ROOT / "fixtures/plan.json").read_bytes())
    doc = json.loads((ROOT / "fixtures/inventory.json").read_bytes())
    before = request(account="south")["planning"]
    request("import-inventory", "viewer", doc, 403)
    request("import-inventory", "engineer", doc, 400, "south")
    for hours in (-25, 1):
        doc["capturedAt"] = (datetime.now(timezone.utc)+timedelta(hours=hours)).isoformat().replace("+00:00", "Z")
        request("import-inventory", "engineer", doc, 409)
    doc["capturedAt"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    request("import-inventory", "engineer", dict(doc, key="forbidden"), 400)
    inventory = request("import-inventory", "engineer", doc)["planning"]["inventory"]
    assert request("import-inventory", "engineer", doc)["planning"]["inventory"] == inventory
    body = dict(inventory=inventory["digest"], plan=plan)
    request("assess-plan", "engineer", dict(body, inventory="old"), 409)
    request("assess-plan", "engineer", dict(body, plan=dict(plan, cost=0)), 400)
    request("assess-plan", "engineer", body, 409, "south")
    for slot in ("public-lab/lab", "apsara-lab/lab"):
        previous = next(x for x in request()["planning"]["references"] if x["slot"] == slot)
        ref = dict(slot=slot, version=previous["version"])
        request("issue-reference", "engineer", ref, 403)
        request("issue-reference", "reviewer", dict(ref, secret="forbidden"), 400)
        request("issue-reference", "reviewer", ref)
        request("issue-reference", "reviewer", ref, 409)
    for key, value in (("credential", "foreign"), ("zone", True), ("rep", 10)):
        bad = dict(plan, targets=[dict(plan["targets"][0], **{key:value})])
        request("assess-plan", "engineer", dict(body, plan=bad), 400)
    got = request("assess-plan", "engineer", body)["planning"]["history"]
    assert request("assess-plan", "engineer", body)["planning"]["history"] == got
    assert got[0]["current"] and not got[0]["blocked"] and got[0]["monthlyFen"] > 0
    assert [x["peak"] for x in got[0]["targets"]] == [6, 2]
    from tempfile import TemporaryDirectory
    from unittest.mock import patch
    with TemporaryDirectory() as tmp, patch.dict(os.environ, AEVP_REFERENCE_ROOT=str(Path(tmp).resolve())):
        path = Path(tmp)/"north/public-lab/lab.json"
        path.parent.mkdir(parents=True)
        def state():
            view = request()["planning"]
            assert view["external"] and not view["history"][0]["current"]
            return next(r for r in view["references"] if r["slot"] == "public-lab/lab")["state"]
        assert state() == "Unavailable"
        request("issue-reference", "reviewer", ref, 409)
        meta = dict(account="north", target="public-lab", purpose="lab", version=7,
                    revoked=False, expires="2099-01-01T00:00:00Z")
        for delta, expected in [({}, "Active"), (dict(account="south"), "Unavailable"),
                                (dict(purpose="inspect"), "Unavailable"), (dict(value="raw"), "Unavailable"),
                                (dict(revoked=True), "Revoked"), (dict(expires="2020-01-01T00:00:00Z"), "Expired")]:
            path.write_text(json.dumps(dict(meta, **delta)))
            assert state() == expected
        path.rename(path.with_suffix(".other"))
        path.symlink_to(path.with_suffix(".other"))
        assert state() == "Unavailable"
    space = server.spaces["north"]
    with space.worker.lock, connect(space.database) as db, db.transaction(force_rollback=True):
        for table, expr in (("credential_versions", "valid_until=now()-interval '1 day'"),
                            ("inventories", "captured_at=captured_at-interval '2 days', document=jsonb_set(document,'{capturedAt}', to_jsonb('2020-01-01T00:00:00Z'::text))")):
            with db.transaction(force_rollback=True):
                db.execute(f"UPDATE {table} SET {expr}")
                assert not planning.snapshot(db, "north")["history"][0]["current"]
                try:
                    planning.handle(db, "north", "assess-plan", body)
                except Conflict:
                    continue
                raise AssertionError("expired input")
    ref["version"] += 1
    assert not request("issue-reference", "reviewer", ref)["planning"]["history"][0]["current"]
    assert request("assess-plan", "engineer", body)["planning"]["history"][0]["digest"] != got[0]["digest"]
    ref["version"] += 1
    request("revoke-reference", "reviewer", ref)
    request("assess-plan", "engineer", body, 409)
    ref["version"] += 1
    request("issue-reference", "reviewer", ref)
    fresh = request("assess-plan", "engineer", body)["planning"]["history"][0]
    from install_checks import exercise
    exercise(request, server, plan, fresh["digest"], wait_for, finished)
    request("sample-inventory", "engineer", {})
    request("import-inventory", "engineer", doc, 409)
    assert request(account="south")["planning"] == before
    print("PASS: inventory, projected metadata, expiration, revocation and idempotent calculation")


def batch_checks(browser):
    import tempfile
    sys.path.insert(0,str(ROOT/"tests"))
    from release_checks import test as signed_media
    from media_batches import fixture

    # The later synthetic signed batch covers Apsara only. Exercise the public
    # wizard against the original catalog before entering that isolated fixture.
    import pilot_readiness
    import yaml
    from unittest.mock import patch
    profile = yaml.safe_load((ROOT/"config/pilot.example.yml").read_text())["pilot_profile"]
    pilot = lab/"pilot"
    pilot.write_text(json.dumps(dict(format="aevp-pilot/v1",tenant="north",checked=int(time.time()),
                                     profile=profile,result=pilot_readiness.calculate(profile))))
    pilot.chmod(0o600)
    import demo_kit
    demo = lab/"demo"
    demo.write_text(json.dumps(demo_kit.report("north","plan","amd64",None)))
    demo.chmod(0o600)
    missing = dict(arch="amd64",revision="a"*40,kit="c"*64,proof=str(lab/"no-proof"),builder=str(lab/"no-key"))
    with patch.dict(os.environ,AEVP_CONTINUITY=json.dumps(dict(north=dict(pilot=str(pilot),demo=str(demo),evidence=missing)))):
        page=browser.new_page()
        page.goto(server.origin)
        page.locator("#key").fill(keys["north"]["engineer"])
        page.locator("#login").click()
        page.locator("nav [data-tab=management]").click()
        assert "RH Demo → 乌兰察布" in page.locator("article").inner_text()
        assert "来源或验收记录无法核实" in page.locator("article").inner_text()
        assert "部署规划" in page.locator("article").inner_text()
        assert "模拟峰值" in page.locator("article").inner_text()
        assert "pilot" not in request(account="south")["planning"]["mediaStorage"]["pool"]["service"]["continuity"]["operations"]
        page.close()

    def exercise(cfg,source,blobs):
        report = lab/"recovery-report.json"
        import time
        reconciliation = lab/"north-comparison.json"
        domain = dict(expected=3,valid=3,missing=0,extra=0,corrupt=0)
        reconciliation.write_text(json.dumps(dict(format="aevp-reconcile/v2",tenant="north",differences=dict(
            public=dict(missing=[],extra=[],corrupt=[]),apsara=dict(missing=[],extra=[],corrupt=["b"*64])),inventory="a"*64,
            checked=int(time.time()),public=domain,apsara=dict(domain,valid=2,corrupt=1),common=2,both=2,consistent=False)))
        reconciliation.chmod(0o600)
        receipts = lab/"observation"
        receipts.mkdir(mode=0o700)
        for filename,kind,values in [
                ("north.watch","watch",dict(sequence=5,sent=3,checked=int(time.time()),faults=["Stale"])),
                ("progress","copy",dict(size=60,offset=22,epoch=3,until=0,status="Paused")),
                ("route","route",dict(generation=2,checked=int(time.time()),status="Reverted",head="e"*64)),
                ("probe","shared",dict(mode="Simulation",checked=int(time.time())))]:
            path = receipts/filename
            path.write_text(json.dumps(dict(format="aevp-"+kind+"/v1",tenant="north",**values)))
            path.chmod(0o600)
        sentinel = lab/"sentinel"
        sentinel.mkdir(mode=0o700)
        alert = sentinel/"north.watch"
        alert.write_text(json.dumps(dict(format="aevp-watch/v1",tenant="north",subscription="sentinel",
            sequence=1,sent=1,checked=int(time.time()),faults=["ObserverStale"])))
        alert.chmod(0o600)
        os.environ["AEVP_CONTINUITY"] = json.dumps(dict(north=dict(reconciliation=str(reconciliation),
            share=str(receipts/"probe"),sentinel=str(sentinel),
            custody=dict(directory=str(receipts),trust=str(lab/"unknown"),anchor="f"*64),
            watch=str(receipts),transfer=str(receipts),route=str(receipts))))
        report.write_text(json.dumps(dict(format="aevp-recovery/v2",synthetic=True,files=10000,
            restoredFiles=10000,transport="local",transferSeconds=1,restoreSeconds=4,rehashSeconds=1,switchSeconds=2,restartSeconds=3,
            bytes=40960000,hardlinks=1000,writeSeconds=2,scanSeconds=1,verifySeconds=3,
            rtoSeconds=36.5,rpoSeconds=17.5,lostCanaries=2)))
        sample = json.loads(report.read_bytes())
        one = {k:sample[k] for k in ("transferSeconds","restoreSeconds","rehashSeconds","switchSeconds","restartSeconds")}
        one.update(rebuildSeconds=25,resumedBytes=8388608)
        sample.update(format="aevp-recovery/v3",rateMiB=16,parts=3,resumedBytes=8388608,rebuildSeconds=25,
                      minimum=25,median=26,maximum=27,rounds=[one,dict(one,rebuildSeconds=27)])
        report.write_text(json.dumps(sample))
        os.environ["AEVP_MEDIA_MEASUREMENTS"] = str(report)
        page=browser.new_page()
        def login(role):
            page.goto(server.origin)
            page.locator("#key").fill(keys["north"][role])
            page.locator("#login").click()
            page.locator("nav [data-tab=media]").click()
            page.locator("#mediaV2 [data-c=p6]").first.click()
        login("engineer")
        request("request-storage","viewer",{},403)
        request("approve-storage","engineer",{},403)
        request("release-storage","reviewer",{},403)
        assert "双域交接回执" in page.locator("#media-activity").inner_text()
        assert "外部集群依赖" in page.locator("#media-pool").inner_text()
        assert "离线通知" in page.locator("#media-pool").inner_text()
        assert "独立检查点" in page.locator("#media-pool").inner_text()
        assert "已确认消费" in page.locator("#media-pool").inner_text()
        assert "离线接管演练" in page.locator("#media-pool").inner_text()
        assert "36.5 秒" in page.locator("#media-pool").inner_text()
        assert "17.5 秒" in page.locator("#media-pool").inner_text()
        for label in ("观察机失联","签名或外部摘要未核实","同机演练","保留 5","切换审计摘要","心跳超时","待发送 2","任期 3","22 / 60 字节","第 2 代","已回退",
                      "全量恢复","本机传输","Portal 切换","跨域库存对账","损坏 1","检查点巡检","定位差异","重复重建","中位数 26.000"):
            assert label in page.locator("#media-pool").inner_text()
        request("redrive-alert","viewer",{},403)
        request("redrive-alert","engineer",{},403)
        report.write_text(json.dumps(dict(sample,median=0)))
        assert request()["planning"]["mediaStorage"]["pool"]["service"]["continuity"]["measurements"]=={"rejected":True}
        report.write_text(json.dumps(sample))
        for change in (dict(checked=0),dict(tenant="south"),dict(consistent=True)):
            data = json.loads(reconciliation.read_bytes())
            original = reconciliation.read_bytes()
            reconciliation.write_text(json.dumps(dict(data,**change)))
            assert request()["planning"]["mediaStorage"]["pool"]["service"]["continuity"]["reconciliation"]=={"rejected":True}
            reconciliation.write_bytes(original)
        os.environ["AEVP_CONTINUITY"] = "{}"
        report.write_text('{"untrusted":"invalid"}')
        assert request()["planning"]["mediaStorage"]["pool"]["service"]["continuity"]["measurements"]=={"rejected":True}
        os.environ.pop("AEVP_MEDIA_MEASUREMENTS")
        assert "告警与恢复事件" in page.locator("#media-activity").inner_text()
        assert "只读，回收已关闭" in page.locator("#media-pool").inner_text()
        assert not page.locator("[data-action=request-storage]").count()
        request("request-media","viewer",{},403)
        request("approve-media","engineer",{},403)
        assert "去重节省" in page.locator("#media-batches").inner_text()
        page.locator("[data-action=request-media]").click()
        page.locator("[data-media-phase=Requested]").wait_for()
        assert page.locator("[data-action=approve-media]").count()==0
        assert not request(account="south")["planning"]["mediaStorage"]["batch"]["tasks"]
        login("reviewer")
        assert page.locator("[data-action=request-media]").count()==0
        page.locator("[data-action=approve-media]").click()
        page.locator("[data-media-phase=Succeeded], [data-media-phase=Failed], [data-media-phase=Expired]").wait_for(timeout=60000)
        assert page.locator("[data-media-phase=Succeeded]").count()==1, page.locator("#media-batches").inner_text()
        panel=page.locator("#media-batches")
        assert ("Job 已准入" in panel.inner_text())==bool(mirror)
        assert panel.locator("progress").get_attribute("value")==str(len(blobs))
        assert str(source) not in panel.inner_text()
        # Other successful installations may already contribute frozen pins.
        current=request()["planning"]["mediaStorage"]["pool"]["service"]["current"]
        assert current >= len(blobs)
        assert "维护依赖 "+str(current)+" 项" in page.locator("#media-activity").inner_text()
        assert "活跃时段" in page.locator("#media-activity").inner_text()
        assert "次，入库 "+str(len(blobs))+" 次" in page.locator("#media-pool").inner_text()
        page.close()

    from unittest.mock import patch
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ):
        path=Path(tmp).resolve()/"pool.json"
        cfg=json.loads((ROOT/"backend/media-pool.example.json").read_text())
        cfg["reserve"]=1024
        path.write_text(json.dumps(cfg))
        os.environ["AEVP_MEDIA_POOL"]=str(path)
        signed_media(Path(tmp).resolve(),lambda *data:fixture(*data,exercise))
        # Keep the mutable test object outside the checkout. A second link
        # in a shared worktree correctly disqualifies even a disposable object.
        root=Path(tmp).resolve()/"cleanup-lab"
        root.mkdir(mode=0o700)
        with patch.object(server.spaces["south"], "lab", root):
            cleanup_checks(browser,root,path,cfg)


def cleanup_checks(browser,root,path,cfg):
    from unittest.mock import patch
    # A disposable south workspace has no deployments. Age one published test object.
    import media_worker
    from ledger import connect
    from hashlib import sha256
    item=root/"object"
    item.write_bytes(b"test cleanup")
    key=sha256(item.read_bytes()).hexdigest()
    with patch.dict(os.environ,AEVP_MEDIA_POOL=""):
        media_worker.execute("south",root/"media",dict(store="PVC",digest=key,source=str(item)),"test")
    with connect(media_worker.DATABASES["south"]) as db:
        db.execute("UPDATE media_usage SET touched=now()-interval '40 days' WHERE digest=%s",(key,))
    cfg["cleanup"]=True
    path.write_text(json.dumps(cfg))
    os.environ["AEVP_MEDIA_POOL"]=str(path)
    # A link appearing after submission must invalidate approval. Removing
    # it changes ctime: cancel the old request and obtain a fresh preview.
    def pool():
        return request(account="south")["planning"]["mediaStorage"]["pool"]
    original=root/"media"/"south"/"sha256"/key
    alias=root/"held"
    revision=pool()["preview"]["item"]["revision"]
    request("request-storage","engineer",dict(revision=revision),200,"south")
    task=dict(id=pool()["tasks"][0]["id"])
    os.link(original,alias)
    try:
        assert not pool()["preview"]["item"]
        request("approve-storage","reviewer",task,409,"south")
        assert original.samefile(alias) and pool()["tasks"][0]["phase"]=="Requested"
    finally:
        alias.unlink()
    request("cancel-storage","engineer",task,200,"south")
    assert original.stat().st_nlink==1
    def transition(action,phase):
        with page.expect_response(lambda r: r.url.endswith("/"+action+"-storage")) as reply:
            page.locator("[data-action="+action+"-storage]").click()
        assert reply.value.status == 200, (action, reply.value.status)
        from playwright.sync_api import expect
        assert reply.value.json()["planning"]["mediaStorage"]["pool"]["tasks"][0]["phase"] == phase
        expect(page.locator("[data-cleanup]").first).to_have_attribute("data-cleanup",phase)

    page=browser.new_page()
    for role,action,phase in [("engineer","request","Requested"),("reviewer","approve","Approved"),
                              ("engineer","cancel","Cancelled")]:
        page.goto(server.origin)
        page.locator("#key").fill(keys["south"][role])
        page.locator("#login").click()
        page.locator("nav [data-tab=media]").click()
        page.locator("#mediaV2 [data-c=p6]").first.click()
        assert key in page.locator("#media-pool").inner_text()
        button=page.locator("[data-action="+action+"-storage]")
        if not button.count():
            details=request(role=role,account="south")["planning"]["mediaStorage"]["pool"]
            raise AssertionError((role,action,details["status"],details.get("preview"),details["tasks"]))
        transition(action,phase)
        assert not page.locator("[data-action=release-storage]").count()
    from media_service import Replica
    group = [Replica(server.spaces["south"]) for _ in range(2)]
    for replica in group:
        replica.start()
    try:
        for role,action,phase in [("engineer","request","Requested"),("reviewer","approve","Approved")]:
            page.goto(server.origin)
            page.locator("#key").fill(keys["south"][role])
            page.locator("#login").click()
            page.locator("nav [data-tab=media]").click()
            page.locator("#mediaV2 [data-c=p6]").first.click()
            transition(action,phase)
        with connect(media_worker.DATABASES["south"]) as db:
            db.execute("UPDATE media_cleanup SET eligible=now()-interval '1 second' WHERE phase='Approved'")
        page.goto(server.origin)
        page.locator("#key").fill(keys["south"]["engineer"])
        page.locator("#login").click()
        page.locator("nav [data-tab=media]").click()
        page.locator("#mediaV2 [data-c=p6]").first.click()
        page.once("dialog",lambda dialog: dialog.accept())
        page.locator("[data-action=release-storage]").click()
        page.locator("[data-verification=Completed]").wait_for(timeout=30000)
        assert "已回收" in page.locator("#media-activity").inner_text()
        assert not (root/"media"/"south"/"sha256"/key).exists()
    finally:
        for replica in group:
            replica.shutdown.set()
            replica.join()
    page.close()


def tests():
    request(role=None, status=401)
    request(origin="https://example.invalid", status=403)
    request("workspace?account=south", status=404)
    request("backup", "viewer", {}, 403)
    request("backup", "reviewer", {}, 403)
    request("backup", "engineer", {"account": "south"}, 400)
    request("request-restore", "engineer", {"id": "../path"}, 400)
    planning_checks()
    queue_checks()
    recovery_checks()
    assert request()["platform"]["runtime"] == sys.argv[3]
    lite = {"profile": "Lite"}
    request("discover", "viewer", lite, 403, "south")
    request("discover", "engineer", {**lite, "runtime": "Operator"}, 400, "south")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page()
        page.set_default_timeout(8000)
        page.goto(server.origin)
        page.locator("#key").fill(keys["south"]["reviewer"])
        page.locator("#login").click()
        page.locator("nav [data-tab=media]").click()
        page.locator("#mediaV2 [data-c=p6]").first.click()
        assert "兼容性矩阵" in page.locator("article").inner_text()
        assert page.locator("[data-release-row]").count() == 2
        storage = page.locator("#media-storage").inner_text()
        assert "载荷文件清单" in storage
        estimate=page.evaluate("""() => {
          const preflight={arch:'arm64',versions:{apsara:'4.20.50'},domains:{apsara:{
            missing:2,objects:8,bytes:4194304,scratch:2097152,free:1048576,shortfall:5242880,examples:['ocp']}}}
          const p={mediaStorage:{preflight}}, x={version:'4.20.50',targetArch:'arm64'}
          return [mediaNeed(p,x,'apsara'),mediaNeed(p,x,'public')]
        }""")
        assert "空间不足 5 MiB" in estimate[0] and "缺 2 / 8" in estimate[0] and "待核实" in estimate[1]
        assert all(s in storage for s in ("OCI","OSS","S3","冻结计划"))
        assert ("RWX 20Gi" in storage) == bool(mirror)
        page.locator("#media-domain").select_option("apsara")
        assert "Assisted" not in page.locator("#release-matrix").inner_text()
        page.locator("nav [data-tab=management]").click()
        assert "未接入" in page.locator("article").inner_text()
        actions = page.evaluate("""() => workspaceActions({state:'Permissions',history:[
            {phase:'Requested',issue:'Permissions',ticket:'123456789abcdef',valid:true,expires:0}]})""")
        assert 'approve-repair' in actions and 'reject-repair' in actions and 'apply-repair' not in actions
        assert 'data-action' not in page.evaluate("() => workspaceActions({state:'Blocked',history:[]})")
        with page.expect_download() as download:
            page.locator("[data-host-report]").click()
        summary = json.loads(download.value.path().read_text())
        assert summary["format"]=="aevp-lite-readiness/v2" and summary["tenant"]=="south"
        assert summary["mode"] == "Development" and summary["engine"] is None
        assert summary["live"] is False and summary["verdict"] == "NOT_TESTED"
        assert "references" not in summary and "account" not in summary
        page.locator("nav [data-tab=planning]").click()
        for slot in ("public-lab/lab", "apsara-lab/lab"):
            with page.expect_response("**/issue-reference") as response:
                page.locator(f'[data-action=issue-reference][data-value="{slot}"]').click()
            assert response.value.ok
            page.locator(f'[data-action=revoke-reference][data-value="{slot}"]').wait_for()
            page.locator('#console[aria-busy="false"]').wait_for()
        page.locator("#cap").fill("40000")
        with page.expect_response("**/set-budget") as cap:
            page.locator("[data-action=set-budget]").click()
        assert cap.value.ok
        page.locator('#console[aria-busy="false"]').wait_for()
        page.locator("#logout").click()
        page.locator("#key").fill(keys["south"]["engineer"])
        page.locator("#login").click()
        page.locator("nav [data-tab=planning]").click()
        with page.expect_response("**/collect-inventory") as sample:
            page.locator("[data-action=collect-inventory]").click()
        assert sample.value.ok
        page.locator('#console[aria-busy="false"]').wait_for()
        one=json.loads((ROOT/"fixtures/plan.json").read_bytes())
        one["targets"]=one["targets"][:1]
        page.locator("#plan").set_input_files(dict(name="single.json",mimeType="application/json",buffer=json.dumps(one).encode()))
        with page.expect_response("**/assess-plan") as assessed:
            page.locator("[data-action=assess-plan]").click()
        assert assessed.value.ok, assessed.value.status
        assert assessed.value.json()["planning"]["history"][0]["current"]
        page.get_by_text("离线可容纳", exact=True).first.wait_for()
        page.get_by_text("复核任务顺序", exact=True).first.click()
        page.get_by_text("设置安装范围 · platform-versions", exact=True).first.wait_for()
        with page.expect_response("**/freeze-install") as frozen:
            page.locator("[data-action=freeze-install]").first.click()
        assert frozen.value.ok
        page.get_by_text("核对冻结清单与任务", exact=True).first.wait_for()
        page.locator('#console[aria-busy="false"]').wait_for()
        for role, action in [("reviewer","approve-install"), ("engineer","run-install")]:
            page.locator("#logout").click()
            page.locator("#key").fill(keys["south"][role])
            page.locator("#login").click()
            page.locator("nav [data-tab=planning]").click()
            with page.expect_response("**/"+action) as resp:
                page.locator(f"[data-action={action}]").first.click()
            assert resp.value.ok
            page.locator('#console[aria-busy="false"]').wait_for()
        assert wait_for("south", finished)["queue"][0]["phase"] == "Succeeded"
        from link_checks import exercise as check_links
        check_links(page, request, server, keys, ROOT, lab)
        page.locator("nav [data-tab=quick]").click()
        arch = request(account="south")["platform"]["architecture"]
        assert arch["recommended"] == "amd64" and arch["supported"] == ["amd64", "arm64"]
        note = page.locator("[data-architecture]").inner_text()
        assert "AMD64（推荐） / ARM64" in note and "服务端 · " + arch["server"].upper() in note
        assert "随 Podman 宿主机自动选择" in note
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
        request("run", "engineer", payload, account="south")
        first = wait_for("south", finished)["jobs"]
        again = request("run", "engineer", payload, account="south")["jobs"]
        assert first == again
        job, = [j for j in first if j["sample"] == sample and j["route"].get("plan") == setup["plan"]["digest"]
                and j["request"] == "git-" + digest(["south", j["route"]])[:24]]
        assert job["phase"] == "Succeeded" and job["hub"] == "direct" and not job["gitops"]
        assert job["route"]["automation"] == "Local" and job["route"]["delivery"] == "Manual"
        assert job["route"]["replicas"] == 2 and job["revision"] == revision
    print("PASS: Lite, direct inventory, manual delivery, local Ansible and idempotency", sys.argv[3])
    def south_snapshot():
        value = request(account="south")
        # Heartbeat timestamps advance independently of tenant mutations.
        clock = value["opsClock"]
        observed, poll = clock.pop("now"), clock.pop("poll")
        assert clock["alive"] and 0 < poll <= observed
        return value

    south = south_snapshot()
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
        request("run", "engineer", args)
        results = wait_for("north", finished)["jobs"]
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
    assert south_snapshot() == south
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
    assert south_snapshot() == south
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
    assert restored["jobs"] == jobs and south_snapshot() == south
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
            page.locator("nav [data-tab=clusters]").click()
            assert page.locator("[data-action=register]").count() == int(role=="engineer")
            page.get_by_text("离线样例", exact=True).first.wait_for()
            page.locator("nav [data-tab=queue]").click()
            page.locator('[data-tv=page][data-i="3"]').click()
            page.get_by_text("执行日志 · 原文", exact=True).first.click()
            page.get_by_text("UTC", exact=False).first.wait_for()
            assert bool(page.locator("[data-action=retry]").count()) == (role == "engineer")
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
            page.locator("nav [data-tab=multi]").click()
            page.locator("[data-replica=open]").click()
            preview = page.locator("[data-dc=preview]")
            assert preview.count() == int(role == "engineer")
            if role == "engineer":
                count = request()["repository"]["targets"]["public-lab"]
                page.get_by_label("public-lab 拟议副本").select_option("2" if count == 3 else "3")
                preview.click()
                assert "overlays/public-lab/" in page.locator("#dcDiff").inner_text()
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
        from deploy_checks import exercise as exercise_deployment
        exercise_deployment(page, server, request, keys, wait_for, finished)
        batch_checks(browser)
        browser.close()
    server.expires = 0
    request(status=401)
    print("PASS: portal role controls, backup history, logout and expiry")


try:
    if os.getenv("AEVP_LIST_TEST"):
        from list_browser import exercise
        from server import BrowserSessions, portal_otp
        server.leases = BrowserSessions()
        server.otp = portal_otp.TeachingOTP(lab)
        exercise(server,keys,request,os.environ["AEVP_LIST_TEST"])
    elif os.getenv("AEVP_DESK_TEST"):
        from reviewer_browser import exercise
        from server import BrowserSessions, portal_otp
        server.leases = BrowserSessions()
        server.otp = portal_otp.TeachingOTP(lab)
        exercise(server,keys,request,os.environ["AEVP_DESK_TEST"])
    elif os.getenv("AEVP_OTP_TEST"):
        from server import BrowserSessions, portal_otp
        from otp_browser import exercise
        server.leases = BrowserSessions()
        server.otp = portal_otp.TeachingOTP(lab)
        exercise(server, keys, os.environ["AEVP_OTP_TEST"])
    elif os.getenv("AEVP_FLEET_TEST")=="1":
        import subprocess
        for flags in ([], ["--delivery"], ["--recheck"]):
            subprocess.run([sys.executable, str(ROOT/"tests/fleet_browser.py"),
                            "--lab-port", str(server.server_port), *flags],
                           input=json.dumps(keys), text=True, check=True, timeout=360)
    else:
        tests()
finally:
    server.shutdown()
    server.server_close()
    (lab / "sessions.json").unlink(missing_ok=True)
    plane.__exit__(None, None, None)
