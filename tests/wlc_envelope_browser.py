"""Synthetic loopback page. No live Portal, OpenBao or Alibaba connections."""
import base64
import hashlib
import json
from pathlib import Path
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from playwright.sync_api import sync_playwright

private = rsa.generate_private_key(public_exponent=65537,key_size=3072)
der = private.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
info = {"spki":base64.b64encode(der).decode(),"fingerprint":hashlib.sha256(der).hexdigest()}
requests = []


def respond(route):
    if route.request.url == "http://localhost/":
        return route.fulfill(content_type="text/html",body="<main>test</main>")
    assert route.request.url == "http://localhost/api/v1/wlc-envelope"
    assert route.request.headers["x-portal-expected-role"] == "reviewer"
    raw = route.request.post_data
    assert "example-secret" not in raw and "example-id" not in raw
    requests.append(json.loads(raw))
    route.fulfill(json=info if raw=="{}" else {"bound":True})


with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="chrome")
    page = browser.new_page()
    page.route("**/*",respond)
    page.goto("http://localhost/")
    page.add_script_tag(content=(Path("backend/cloud.js").read_text()))
    page.evaluate("""() => {window.key='synthetic';window.model={role:'engineer'};
        window.notify=()=>{};window.request=()=>{} }""")
    page.evaluate("sealedBinding({rev:0,version:0},'primary')")
    assert not requests
    page.evaluate("model.role='reviewer'")
    for cancel in (True, False):
        page.evaluate("() => {window.done=sealedBinding({rev:0,version:0},'primary')}")
        page.locator("dialog input").nth(0).fill("example-id")
        page.locator("dialog input").nth(1).fill("example-secret")
        if cancel:
            page.keyboard.press("Escape")
        else:
            page.locator("dialog button").last.click()
            assert page.locator("dialog").is_visible()
            page.locator("dialog input").last.check()
            page.locator("dialog button").last.click()
        page.evaluate("window.done")
        assert not page.locator("dialog").count()
    assert len(requests)==3
    body=requests[-1]
    assert set(body)=={"slot","rev","ref","box"}
    plain=json.loads(private.decrypt(base64.b64decode(body["box"]),padding.OAEP(
        mgf=padding.MGF1(hashes.SHA256()),algorithm=hashes.SHA256(),label=None)))
    assert plain["secret"]=="example-secret" and plain["ref"]==body["ref"]
    browser.close()
print("browser-envelope-pass")
