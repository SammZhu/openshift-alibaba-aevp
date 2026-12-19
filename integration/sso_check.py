"""Portal authorization code round trip through a separate loopback origin."""
from pathlib import Path
import sys
import threading
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"backend"))
from server import create
from enterprise.provider import fields


def denied(action):
    try:
        action()
    except (ValueError, KeyError):
        return
    raise AssertionError("invalid grant accepted")


with create(Path(sys.argv[1]), 0, sso=True) as portal:
    thread = threading.Thread(target=portal.serve_forever,daemon=True)
    thread.start()
    try:
        broker = portal.sso
        provider = broker.provider
        def flow():
            url, binding = broker.start()
            args = fields(urlsplit(url).query)
            assert "code_verifier" not in url and args["code_challenge_method"] == "S256"
            response = client.get(url,max_redirects=0)
            assert response.status == 303
            query = urlsplit(response.headers["location"]).query
            return query, binding, args["state"]
        with sync_playwright() as pw:
            client = pw.request.new_context()
            browser = pw.chromium.launch(channel="chrome",headless=True)
            query,binding,state = flow()
            denied(lambda:broker.finish(query,"wrong"))
            denied(lambda:broker.finish(query,binding))
            query,binding,state = flow()
            denied(lambda:broker.finish(query+"&state=extra",binding))
            until,nonce,verifier,cookie = broker.pending[state]
            broker.pending[state] = until,nonce,"wrong",cookie
            denied(lambda:broker.finish(query,binding))
            query,binding,state = flow()
            until,nonce,verifier,cookie = broker.pending[state]
            broker.pending[state] = until,"wrong",verifier,cookie
            denied(lambda:broker.finish(query,binding))
            query,binding,state = flow()
            sid = broker.finish(query,binding)
            denied(lambda:broker.finish(query,binding))
            broker.sessions.pop(sid)
            client.dispose()
            page = browser.new_page()
            page.set_default_timeout(15000)
            page.goto(portal.origin)
            def login():
                page.locator("#authorize").click()
                page.locator("#logout").wait_for()
                assert "north / 工程师 · SSO" in page.locator("header").inner_text()
                assert page.url == portal.origin+"/" and len(broker.sessions) == 1
                assert not page.evaluate("document.cookie") and not (Path(sys.argv[1])/"sessions.json").exists()
                return next(iter(broker.sessions))
            sid = login()
            assert page.request.post(portal.origin+"/api/v1/backup",data={}).status == 403
            provider.rotate()
            page.reload()
            page.locator("#authorize").wait_for()
            assert sid not in broker.sessions
            sid = login()
            _, claims = broker.verifier().authenticate(broker.sessions[sid][0], with_claims=True)
            provider.revoked.add(claims["jti"])
            page.reload()
            page.locator("#authorize").wait_for()
            assert sid not in broker.sessions
            sid = login()
            page.locator("#logout").click()
            page.locator("#authorize").wait_for()
            assert sid not in broker.sessions
            browser.close()
        print("PASS: SSO code, PKCE, nonce, state replay, key rollover, revocation and logout")
    finally:
        portal.shutdown()
        thread.join()
