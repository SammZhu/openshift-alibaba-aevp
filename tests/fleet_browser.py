"""Chrome rehearsal for a fresh, isolated local UI pod. Read tokens only from stdin."""
import json
from pathlib import Path
import sys
from playwright.sync_api import sync_playwright

import argparse
parser = argparse.ArgumentParser()
mode = parser.add_mutually_exclusive_group()
mode.add_argument("--delivery", action="store_true")
mode.add_argument("--recheck", action="store_true")
mode.add_argument("--maintenance",choices=["on","off"])
mode.add_argument("--recover", action="store_true")
mode.add_argument("--resume", action="store_true")
parser.add_argument("--pod-port", type=int, choices=[38765,48765,48766,48767], default=38765)
parser.add_argument("--lab-port", type=int)
parser.add_argument("--screenshots", type=Path)
args = parser.parse_args()
origin = f"http://127.0.0.1:{args.lab_port or args.pod_port}"
if not __debug__:
    raise RuntimeError("Checks must be enabled")
sessions = json.load(sys.stdin)
keys = sessions["north"]
recheck = args.recheck
with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="chrome")
    page = browser.new_page(viewport={"width":1440,"height":960})
    page.set_default_timeout(15000)
    errors = []
    page.on("pageerror", lambda x: errors.append(str(x)))
    page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(origin+"/") else r.abort())
    page.goto(origin)
    def click(selector):
        page.locator(selector).first.click()
    def nav(name):
        if name=="repository":
            click("nav [data-tab=multi]")
            return click('[data-replica=open]')
        click("nav [data-tab="+name+"]")
    def read_scope(scope):
        with page.expect_response(origin+"/api/v1/live/"+scope) as result:
            click("article .liveBar [data-now]")
        assert result.value.ok
        last.update(result.value.json())
        return last["planning"]

    def send(action, selector=None):
        with page.expect_response(origin+"/api/v1/"+action) as result:
            click(selector or "[data-action="+action+"]")
        assert result.value.ok,(action,result.value.status)
        page.locator('#console[aria-busy="false"]').wait_for()
        doc=result.value.json()
        assert not doc["liveEvidence"] and doc["verdict"]=="NOT_TESTED"
        global last
        last=result.value.json()
        print(action,flush=True)
        return doc["planning"]
    if args.lab_port:
        page.locator("#login:enabled").wait_for()
        click("[data-login-role=reviewer]")
        page.locator("#key").fill(keys["engineer"])
        with page.expect_response(origin+"/api/v1/workspace") as mismatch:
            click("#login")
        assert mismatch.value.status == 403 and mismatch.value.json() == {"error":"role_mismatch"}
        assert not mismatch.value.headers.get("x-portal-session")
        page.get_by_text("令牌与所选身份不符",exact=False).wait_for()
        assert page.locator("#console").is_hidden() and not page.locator("#key").input_value()
    def login(role):
        if page.locator("#logout").count():
            click("#logout")
        if args.lab_port:
            click("[data-login-role="+role+"]" if role in ("engineer","reviewer") else "#autoRole")
        page.locator("#key").fill(keys[role])
        p=send("workspace","#login")
        assert last["role"] == role
        assert not p["external"] and p["wizard"]["releases"]["4.20.50"]==("CatalogOnly" if args.lab_port else "Ready")
        assert not errors, errors
        nav("fleet")
        assert page.locator(".cluster").count()==6
        return p
    def shot(name):
        if args.screenshots and not recheck:
            page.screenshot(path=str(args.screenshots/(name+".png")))
    def delivery():
        import time
        login("engineer")
        assert not last["jobs"] and not last["repository"]["proposal"]
        if not last["platform"]["deliveryEnabled"]:
            nav("quick")
            send("discover","[data-action=lite]")
            login("reviewer")
            nav("platform")
            send("accept-plan")
            login("engineer")
            nav("platform")
            send("initialize")
        nav("repository")
        start=last["repository"]["head"]
        for action in ("propose","rollback"):
            page.check('tr[data-target="apsara-lab"] .dcPick')
            for sample in ("public-lab","apsara-lab"):
                page.select_option(f'tr[data-target="{sample}"] select',"4" if action=="propose" else "2")
            click('[data-dc="preview"]')
            send("propose")
            assert last["repository"]["head"]==start and last["repository"]["proposal"]
            login("reviewer")
            nav("repository")
            send("approve")
            revision=last["repository"]["head"]
            assert revision!=start
            start=revision
            login("engineer")
            nav("jobs")
            for sample in ("public-lab","apsara-lab"):
                send("run",f'[data-action=run][data-value="{sample}"]')
            for _ in range(25):
                read_scope("jobs")
                jobs=[j for j in last["jobs"] if j["revision"]==revision]
                if len(jobs)==2 and all(j["phase"]=="Succeeded" for j in jobs):
                    break
                time.sleep(1)
            assert {j["sample"] for j in jobs if j["phase"]=="Succeeded"}=={"public-lab","apsara-lab"}
            if action=="propose":
                assert all(j["route"]["replicas"]==4 for j in jobs)
            nav("repository")
        print("PASS application rollout and rollback")
    if args.maintenance:
        assert args.pod_port in (48765,48766,48767) and not args.lab_port
        for tenant in ("north","south"):
            if tenant=="south":
                keys=sessions[tenant]
            login("engineer")
            assert last["account"]==tenant
            nav("backups")
            if last["maintenance"]["enabled"]!=(args.maintenance=="on"):
                send("maintenance-"+args.maintenance)
            assert last["maintenance"]==dict(enabled=args.maintenance=="on",blockers=[])
            if args.maintenance=="on":
                nav("planning")
                with page.expect_response(origin+"/api/v1/collect-inventory") as denial:
                    click("[data-action=collect-inventory]")
                assert denial.value.status==409
                page.locator('#console[aria-busy="false"]').wait_for()
        browser.close()
        print("PASS tenant maintenance",args.maintenance)
        sys.exit()
    if args.delivery:
        delivery()
        browser.close()
        sys.exit()
    if recheck:
        p=login("viewer")
        assert len(p["deployments"])==1 and p["reserved"]["active"]==0
        assert not page.locator("[data-config]").count()
        if args.lab_port or last["jobs"]:
            assert len(last["jobs"])==4
            assert all(j["phase"]=="Succeeded" for j in last["jobs"])
            current=[j for j in last["jobs"] if j["revision"]==last["repository"]["head"]]
            assert len(current)==2
            print("Restored replica counts", [j["route"]["replicas"] for j in current])
            assert all(j["route"]["replicas"]==2 for j in current)
        nav("groups")
        page.locator("#groupCenter").get_by_text("demo", exact=True).first.wait_for()
        click("[data-act=page][data-i='1']")
        assert page.locator("[data-act=preview]").first.is_disabled()
        nav("runs")
        assert page.locator(".depRun .done").count()==6
        nav("reports")
        assert "NOT_TESTED" in page.inner_text("article")
        with page.expect_download() as download:
            click("[data-download=receipt]")
        packet=json.loads(download.value.path().read_bytes())
        assert packet["proof"] and packet["receipt"]["execution"]==p["deployments"][0]["id"]
        assert packet["receipt"]["mode"]=="Simulation" and packet["receipt"]["outcome"]=="Succeeded"
        assert not errors, errors
        browser.close()
        print("PASS viewer and single completed target")
        sys.exit()
    def resume():
        import time
        nav("runs")
        for _ in range(45):
            plan=read_scope("runs")
            job=plan["deployments"][0]
            if job["phase"]=="Failed":
                break
            time.sleep(1)
        assert job["phase"]=="Failed" and not plan["reserved"]["active"]
        assert any(0<t["completed"]<6 for t in job["targets"])
        print("Durable checkpoints", [t["completed"] for t in job["targets"]])
        assert not page.locator("[data-action=retry]").count()
        send("confirm-deployment")
        send("retry")
        page.locator(".depRun .done").nth(5).wait_for(timeout=180000)
        plan=read_scope("runs")
        assert job["id"]==plan["deployments"][0]["id"]
        for target in plan["deployments"][0]["targets"]:
            for stage in range(1,7):
                assert sum(line.endswith(f"{target['name']} · {stage}/6") for line in plan["deployments"][0]["logs"])==1
        assert not plan["reserved"]["active"]
        assert sorted(r["receipt"]["outcome"] for r in plan["receipts"])==["Failed","Succeeded"]
        print("PASS recovery from partial progress")
    if args.resume:
        login("engineer")
        resume()
        browser.close()
        sys.exit()
    p=login("reviewer")
    assert not p["deployments"]
    nav("planning")
    for slot in ["public-lab","apsara-lab"]:
        if not any(r["slot"]==slot+"/lab" and r["state"]=="Active" for r in p["references"]):
            send("issue-reference",'[data-action=issue-reference][data-value="'+slot+'/lab"]')
    if p["budget"]["monthlyFen"]!=8000000:
        page.fill("#cap","80000")
        send("set-budget")
    login("engineer")
    shot("fleet")
    click("[data-axis='2']")
    nav("groups")
    click("[data-act=page][data-i='1']")
    page.locator("[data-member]").first.check()
    page.locator("#groupCenter #new").fill("demo")
    click("[data-act=preview]")
    click("[data-act=commit]")
    page.locator("#groupCenter").get_by_text("当前版本",exact=True).wait_for()
    click("[data-axis='4']")
    assert "demo" in page.inner_text(".board")
    nav("snapshot")
    click("#acmCenter + details > summary")
    def capture_review(name):
        if args.screenshots:
            page.locator("article").screenshot(path=str(args.screenshots/(name+".png")))
    capture_review("comparison")
    assert page.locator(".polar svg text").count()==6
    assert page.locator(".dimensionList span",has_text="未评估").count()==4
    click('[data-dimension="4"]')
    assert "CPU" in page.inner_text(".assessment")
    page.locator(".acmReview").get_by_role("button",name="apsara-dev",exact=True).click()
    assert "apsara-dev" in page.inner_text(".assessment")
    assert "未评估" in page.locator("[data-dimension='0']").inner_text()
    page.select_option('[data-compare="1"]',label="public-lab")
    assert "public-lab" in page.inner_text(".compareRow")
    click('[data-dimension="3"]')
    capture_review("stale")
    page.select_option('[data-compare="1"]',value="-1")
    assert page.locator(".compareRow").count()==0
    assert page.locator(".metrics strong").all_text_contents()==["2","6","5","5","4"]
    assert page.locator("[data-review]").all_text_contents()==["候选 ⌄"]*2+["排除 ⌄"]*3+["仅展示 ⌄"]
    click('[data-review-filter="1"]')
    assert page.locator(".acmReview tbody:visible").count()==3
    dev=page.locator(".acmReview tbody").filter(has_text="apsara-dev")
    assert "未确认" in dev.inner_text() and "已过期" in dev.inner_text()
    dev.locator("[data-review]").click()
    assert "缺少有效绑定" in dev.inner_text()
    click('[data-review-filter="-1"]')
    nav("fleet")
    assert page.locator("[data-config]").is_disabled()
    click('[data-pick="demo-hub-main-apsara-lab"]')
    assert page.locator('[data-pick]:checked').count()==1
    click("[data-config]")
    send("collect-inventory")
    click("[data-deploy=next]")
    page.select_option("#dep-version","4.20.50")
    page.select_option("#dep-executor","Local")
    shot("wizard")
    assert page.locator(".deployPath span").count()==9
    for _ in range(4):
        click("[data-deploy=next]")
    send("plan-deployment","[data-deploy=assess]")
    review=send("freeze-install","[data-deploy=freeze]")["reviews"][0]
    login("reviewer")
    nav("inbox")
    click('[data-ref="'+review["digest"]+'"]')
    send("approve-install","dialog [data-yes]")
    login("engineer")
    nav("deploy")
    send("confirm-deployment")
    send("run-deployment")
    if args.recover:
        resume()
    nav("runs")
    page.locator(".depRun .done").nth(5).wait_for(timeout=180000)
    page.locator(".depRun [data-download=receipt]").first.wait_for()
    shot("runs")
    nav("reports")
    with page.expect_download() as dl:
        click("[data-download=receipt]")
    packet=json.loads(dl.value.path().read_bytes())
    assert packet["proof"] and packet["receipt"]["outcome"]=="Succeeded"
    assert packet["receipt"]["verdict"]=="NOT_TESTED"
    for name in ("repository","jobs","queue","clusters","management","media","platform","overview","quick","backups"):
        nav(name)
        assert page.locator("article h1").count()==1
    assert not errors, errors
    print("PASS single-cluster simulation, signed receipt and navigation")
    browser.close()
