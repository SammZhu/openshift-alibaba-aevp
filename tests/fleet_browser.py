"""Chrome rehearsal for a fresh, isolated local UI pod. Read tokens only from stdin."""
import json
from pathlib import Path
import sys
from playwright.sync_api import sync_playwright

origin = "http://127.0.0.1:28765"
if not __debug__:
    raise RuntimeError("Checks must be enabled")
keys = json.load(sys.stdin)["north"]
recheck = "--recheck" in sys.argv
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
        click("nav [data-tab="+name+"]")
    def send(action, selector=None):
        with page.expect_response(origin+"/api/v1/"+action) as result:
            click(selector or "[data-action="+action+"]")
        assert result.value.ok,(action,result.value.status)
        page.locator('#console[aria-busy="false"]').wait_for()
        doc=result.value.json()
        assert not doc["liveEvidence"] and doc["verdict"]=="NOT_TESTED"
        print(action,flush=True)
        return doc["planning"]
    def login(role):
        if page.locator("#logout").count():
            click("#logout")
        page.locator("#key").fill(keys[role])
        p=send("workspace","#login")
        assert not p["external"] and p["wizard"]["releases"]["4.20.50"]=="Ready"
        assert not errors, errors
        assert page.locator(".cluster").count()==6
        return p
    def shot(name):
        if len(sys.argv)>1 and not recheck:
            page.screenshot(path=str(Path(sys.argv[1])/(name+".png")))
    if recheck:
        p=login("viewer")
        assert len(p["deployments"])==1 and p["reserved"]["active"]==0
        assert not page.locator("[data-config]").count()
        nav("runs")
        assert page.locator(".depRun .done").count()==12
        nav("reports")
        assert "NOT_TESTED" in page.inner_text("article")
        assert not errors, errors
        browser.close()
        print("PASS viewer and two completed targets")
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
    page.locator("[data-group]").first.fill("demo")
    page.keyboard.press("Tab")
    click("[data-axis='4']")
    assert "demo" in page.inner_text(".board")
    nav("snapshot")
    nav("fleet")
    click("[data-config]")
    send("collect-inventory")
    click("[data-deploy=next]")
    for i in range(2):
        if i:
            click('[data-deploy=target][data-id="1"]')
        page.select_option("#dep-version","4.20.50")
        page.select_option("#dep-executor","Local")
    shot("wizard")
    send("plan-deployment","[data-deploy=assess]")
    review=send("freeze-install","[data-deploy=freeze]")["reviews"][0]
    login("reviewer")
    nav("deploy")
    send("approve-install",'[data-action=approve-install][data-value="'+review["digest"]+'"]')
    login("engineer")
    nav("deploy")
    send("confirm-deployment")
    send("run-deployment")
    nav("runs")
    page.locator(".depRun .done").nth(11).wait_for(timeout=100000)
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
    print("PASS dual-domain simulation, signed receipt and navigation")
    browser.close()
