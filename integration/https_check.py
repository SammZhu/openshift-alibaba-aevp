"""No browser trust changes. Verify HTTPS and exchange a single flow across brokers."""
from http.client import HTTPSConnection
import json
from pathlib import Path
import ssl
import sys
import threading
from urllib.parse import urlsplit

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"backend"))
from server import create, DATABASES, PERMISSIONS
from sso import SessionBroker
from executor.shared import lab_connection


def request(url, cookie="", post=False, context=None):
    address = urlsplit(url)
    assert address.scheme == "https" and address.hostname == "127.0.0.1"
    conn = HTTPSConnection(address.hostname,address.port,context=context,timeout=12)
    try:
        path = address.path+("?"+address.query if address.query else "")
        conn.request("POST" if post else "GET",path,headers={"Cookie":cookie,"Origin":"https://"+address.netloc})
        response = conn.getresponse()
        return response.status,response.headers,response.read()
    finally:
        conn.close()


lab = Path(sys.argv[1])
trusted = ssl.create_default_context(cafile=str(lab/"tls.pem"))
with create(lab,0,sso=True,tls=lab) as portal:
    thread = threading.Thread(target=portal.serve_forever,daemon=True)
    thread.start()
    try:
        try:
            request(portal.origin+"/")
        except ssl.SSLCertVerificationError:
            pass
        else:
            raise AssertionError("unexpected trust")
        first = portal.sso
        other = SessionBroker(portal,DATABASES,PERMISSIONS,tls=lab,provider=first.provider)
        for bad in [{"issuer":"https://other.invalid"},{"jwks_uri":"https://other.invalid/jwks"},
                    {"token_endpoint":"http://127.0.0.1/token"},{"code_challenge_methods_supported":["plain"]}]:
            try:
                first.discovery.validate({**first.discovery.endpoints,**bad})
            except ValueError:
                continue
            raise AssertionError("unsafe discovery")
        def login():
            portal.sso = first
            status, headers,_ = request(portal.origin+"/sso/start",context=trusted)
            assert status == 303 and "Secure" in headers["Set-Cookie"]
            binding = headers["Set-Cookie"].split(";")[0]
            status, redirect,_ = request(headers["Location"],context=trusted)
            assert status == 303
            portal.sso = other
            callback = redirect["Location"]
            status, response,_ = request(callback,binding,context=trusted)
            assert status == 303
            sid = response.get_all("Set-Cookie")[-1]
            assert "Secure" in sid and "HttpOnly" in sid
            portal.sso = first
            assert request(callback,binding,context=trusted)[0] == 401
            return sid.split(";")[0]

        workspace = portal.origin+"/api/v1/workspace"
        cookie = login()
        status,_,body = request(workspace,cookie,context=trusted)
        assert status == 200 and json.loads(body)["identity"]["provider"] == "SSO"
        with lab_connection("session_broker") as db:
            key, payload = db.execute("SELECT id,ciphertext FROM portal_sessions").fetchone()
            assert cookie.split("=")[1] != key and b"Bearer" not in payload
        portal.sso = other
        assert request(portal.origin+"/api/logout",cookie,True,trusted)[0] == 200
        portal.sso = first
        assert request(workspace,cookie,context=trusted)[0] == 401
        cookie = login()
        token = first.shared.fetch(cookie.split("=")[1])[0]
        first.provider.revoked.add(first.verifier().authenticate(token,with_claims=True)[1]["jti"])
        assert request(workspace,cookie,context=trusted)[0] == 401
        print("PASS: HTTPS trust, pinned discovery, shared encrypted sessions, replay, logout and revocation")
    finally:
        portal.shutdown()
        thread.join()
