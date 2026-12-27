"""Read-only browser regression against a Lite loopback rehearsal."""
import os
from playwright.sync_api import sync_playwright

url = "http://127.0.0.1:" + str(int(os.environ["COURSE_PORT"])) + "/"
with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="chrome")
    page = browser.new_page()
    blocked = []

    def guard(route):
        if route.request.method == "GET" and route.request.url.startswith(url):
            return route.continue_()
        blocked.append(True)
        route.abort()

    def login(role):
        page.fill("#key", os.environ["COURSE_" + role])
        page.click("#login")
        page.wait_for_selector("#logout")

    page.route("**/*", guard)
    page.goto(url + "#public-lab-42050")
    login("ENGINEER")
    page.wait_for_selector("[data-deploy=assess]")
    page.route(url + "api/v1/workspace", lambda r: r.continue_(
        headers={"Authorization": "Bearer expired-test"}), times=1)
    page.click("[data-refresh]")
    page.wait_for_selector("#key")
    assert "草稿已保留" in page.inner_text("#notice")
    login("REVIEWER")
    assert "ocp-wlc-01" not in page.inner_text("article")
    page.click("#logout")
    login("ENGINEER")
    page.wait_for_selector("[data-deploy=assess]")
    for _ in range(3):
        page.click("[data-deploy=back]")
    page.fill("#dep-name", "edited-01")
    page.reload()
    login("ENGINEER")
    assert page.input_value("#dep-name") == "edited-01"
    page.click("#logout")
    assert not page.evaluate("Object.keys(sessionStorage).some(k=>k.startsWith('aevp.wizard'))")
    assert not blocked
    browser.close()
