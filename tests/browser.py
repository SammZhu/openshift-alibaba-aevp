"""Click the built page with an isolated, offline Chrome profile."""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

with sync_playwright() as play:
    browser = play.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(offline=True, viewport={"width": 1440, "height": 980})
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.set_default_timeout(5000)
    page.goto(Path("index.html").resolve().as_uri())

    def click(name):
        page.locator(f'[data-action="{name}"]:visible').first.click()

    def field(name):
        return page.locator(f'[data-field="{name}"]')

    field("mode").select_option("1")
    click("nav:snapshot")
    for term in ["hub-private", "NonCompliant", "Search", "storefront"]:
        assert term in page.locator("article").inner_text(), term
    click("nav:groups")
    field("binding:hub-private:0").uncheck()
    click("nav:fleet")
    assert field("pick:2").is_disabled()
    click("nav:groups")
    field("binding:hub-private:0").check()
    click("matchInstall")
    note = page.locator("[data-architecture]").inner_text()
    assert "AMD64（推荐） / ARM64" in note and "未探测服务端" in note
    click("review")
    assert "请选择样例凭据" in page.locator("article").inner_text()
    assert page.locator('[data-action="launch"]').is_disabled()
    click("revise")
    field("opt-profile").select_option("2")
    click("target:2")
    field("opt-profile").select_option("1")
    click("review")
    assert "只读身份不能" in page.locator("article").inner_text()
    click("revise")
    field("opt-profile").select_option("2")
    click("target:0")
    click("step:4")
    field("run-override").select_option("3")
    click("review")
    assert page.locator("[data-assessment]").count() == 2
    field("quota").select_option("2")
    field("approve").check()
    assert page.locator('[data-action="launch"]').is_disabled()
    field("quota").select_option("0")
    assert not field("approve").is_checked()
    with page.expect_download() as plan:
        click("exportPlan")
    Path("artifacts/evidence-test/plan.json").write_bytes(plan.value.path().read_bytes())
    field("scenario").select_option("1")
    field("approve").check()
    click("launch")
    for step in range(100):
        if page.locator('article [data-action="nav:reports"].primary').count():
            break
        click("ack" if page.locator('[data-action="ack"]').count() else "fast")
    else:
        raise AssertionError("run did not finish")
    click("nav:reports")
    with page.expect_download() as download:
        click("export")
    report = json.loads(download.value.path().read_text())
    output = Path("artifacts/evidence-test")
    output.mkdir(parents=True, exist_ok=True)
    (output / "browser.json").write_bytes(download.value.path().read_bytes())
    assert "未签名" in page.locator("[data-evidence]").inner_text()
    assert all(x not in json.dumps(report) for x in ["public-lab", "apsara-lab", "fixture://", "events", "params", "10.0."])
    assert report["state"] == "passed" and report["mode"] == "simulation"
    assert not report["liveEvidence"] and report["verdict"] == "NOT_TESTED"
    public, private = report["targets"]
    assert (public["workers"], private["workers"]) == (6, 2)
    assert public["acm"]["hub"] == "hub-main" and private["acm"]["hub"] == "hub-private"
    assert any(t["attempts"] == 2 for t in public["tasks"])
    assert all(c["real"] == "NOT_TESTED" for x in report["targets"] for c in x["checks"])
    click("nav:delivery")
    click("gitopsScene:1")
    assert "OutOfSync" in page.locator("article").inner_text()
    click("gitopsScene:2")
    assert "Degraded" in page.locator("article").inner_text()
    click("nav:ledger")
    field("ledgerFile").set_input_files({"name": "invalid.json", "mimeType": "application/json",
                                        "buffer": b'{"liveEvidence":true}'})
    page.get_by_text("无法读取此快照", exact=False).wait_for()
    recovered = Path("artifacts/regression/restored.json")
    if recovered.exists():
        field("ledgerFile").set_input_files(recovered)
        page.locator("article").get_by_text("Succeeded", exact=True).first.wait_for()
        assert "NOT_TESTED" in page.locator("article").inner_text()
        click("clearLedger")
    assert not errors, errors
    print("PASS: browser navigation, isolated binding, retry and JSON export")
    browser.close()
