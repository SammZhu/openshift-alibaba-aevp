"""Opt-in isolated browser test. Decode the actual canvas in memory only."""
import io
import time
from pathlib import Path

import pyotp
import zxingcpp
from PIL import Image
from playwright.sync_api import sync_playwright


def exercise(server, keys, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width":1380,"height":920})
        page.set_default_timeout(6500)
        errors = []
        page.on("pageerror", lambda err: errors.append(type(err).__name__))
        page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(server.origin+"/") else r.abort())
        page.goto(server.origin)
        loc = page.locator
        click = page.click
        def shot(name):
            page.screenshot(path=str(out/(name+".png")), mask=[loc("#pairQR"),loc("#bindCode"),loc("#key:visible")],
                            mask_color="#e1ebfa")
        def login(role):
            click("#useToken")
            click("[data-login-role="+role+"]")
            loc("#key").fill(keys["north"][role])
            click("#login")
            click("nav [data-tab=security]")
            assert page.evaluate("model.role") == role
        def scan(role):
            click("[data-auth=start]")
            canvas = loc("#pairQR")
            raw = canvas.screenshot()
            barcode = zxingcpp.read_barcode(Image.open(io.BytesIO(raw)))
            assert barcode and barcode.text.startswith("otpauth://totp/AEVP:north-"+role+"?")
            return pyotp.parse_uri(barcode.text)
        def confirm(app):
            loc("#bindCode").fill(app.now())
            click("[data-auth=confirm]")
            loc("[data-auth=remove]").wait_for()
            loc("#pairQR").wait_for(state="detached")
        def attempt(role, value, status):
            click("#useOtp")
            click("[data-login-role="+role+"]")
            loc("#otpCode").fill(value)
            with page.expect_response(server.origin+"/api/v1/otp-login") as res:
                click("#otpEnter")
            assert res.value.status == status
            if status != 200:
                assert not res.value.headers.get("X-Portal-Session")
                loc("#otpError").wait_for()
            else:
                click("nav [data-tab=security]")
                assert page.evaluate("model.role") == role and not loc("[data-auth=start]").count()
                assert page.evaluate("""async()=> (await fetch('/api/v1/otp',{method:'POST',
                    headers:{Authorization:'Bearer '+key,'Content-Type':'application/json'},
                    body:JSON.stringify({action:'start'})})).status""") == 403
        loc("#otpForm").wait_for()
        loc("#login:enabled").wait_for(state="attached")
        shot("01-login")
        click("[data-login-role=reviewer]")
        shot("02-reviewer")
        click("#useToken")
        shot("03-token")
        apps = {}
        for role in ("engineer","reviewer"):
            login(role)
            if role=="engineer":
                shot("04-manage")
                click("[data-auth=start]")
                loc("#pairQR").wait_for()
                click("[data-auth=cancel]")
                loc("[data-auth=start]").wait_for()
            apps[role] = scan(role)
            if role=="engineer":
                page.screenshot(path=str(out/"05-scan.png"), mask=[loc("#pairQR")],mask_color="#dae7fa")
            confirm(apps[role])
            if role=="engineer":
                loc("#notice").wait_for()
                shot("06-bound")
            click("#logout")
        assert apps["engineer"].secret != apps["reviewer"].secret
        time.sleep(31-time.time()%30)
        attempt("reviewer",apps["engineer"].now(),401)
        shot("07-mismatch")
        for role,app in apps.items():
            value=app.now()
            attempt(role,value,200)
            if role=="reviewer":
                shot("08-history")
            click("#logout")
            attempt(role,value,401)
        login("engineer")
        replacement=scan("engineer")
        confirm(replacement)
        assert replacement.secret != apps["engineer"].secret
        page.once("dialog",lambda d:d.accept())
        click("[data-auth=remove]")
        loc("[data-auth=remove]").wait_for(state="detached")
        click("#logout")
        attempt("engineer",replacement.now(),401)
        login("reviewer")
        loc("[data-auth=remove]").wait_for()
        assert not errors
        browser.close()
