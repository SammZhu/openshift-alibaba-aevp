"""Local Portal authorization code client. No remote endpoint or redirect overrides."""
from http.client import HTTPConnection
from http.cookies import SimpleCookie
import json
import secrets
import time
from urllib.parse import urlencode, urlsplit

import jwt
from oidc import Verifier
from enterprise.provider import Provider, challenge, fields


class SessionBroker:
    issuer = "https://id.example.invalid"
    client = "portal"

    def __init__(self, server, accounts, roles):
        self.provider = Provider(server.origin+"/sso/callback")
        self.accounts, self.roles = accounts, roles
        self.pending, self.sessions = {}, {}
        self.name = "aevp"+str(server.server_port)

    def call(self, path, params=None):
        conn = HTTPConnection("127.0.0.1", self.provider.server_port, timeout=3)
        try:
            conn.request("GET" if params is None else "POST", path,
                         None if params is None else urlencode(params),
                         {"Content-Type":"application/x-www-form-urlencoded"})
            response = conn.getresponse()
            if response.status != 200:
                raise ValueError("provider rejected")
            return json.loads(response.read(16384))
        finally:
            conn.close()

    def verifier(self):
        policy = dict(issuer=self.issuer, client_id=self.client, audience="aevp-api",
                      bindings={"engineering":["north","engineer"]}, jwks=self.call("/jwks"))
        return Verifier(policy,self.accounts,self.roles)

    def start(self):
        now = time.monotonic()
        self.pending = {k:v for k,v in self.pending.items() if v[0] > now}
        if len(self.pending) >= 64:
            raise ValueError("too many requests")
        state, nonce, verifier, binding = (secrets.token_urlsafe(32) for _ in range(4))
        self.pending[state] = now+60, nonce, verifier, binding
        params = dict(response_type="code", client_id=self.client, scope="openid aevp",
                      redirect_uri=self.provider.callback, state=state, nonce=nonce,
                      code_challenge=challenge(verifier), code_challenge_method="S256")
        return "http://"+self.provider.host+"/authorize?"+urlencode(params), binding

    def validate(self, pair, nonce):
        verifier = self.verifier()
        head = jwt.get_unverified_header(pair["id_token"])
        if (pair["token_type"] != "Bearer" or head.get("typ") != "JWT"
                or set(head) != {"typ","alg","kid"} or head["alg"] != "RS256"):
            raise ValueError("token profile")
        claims = jwt.decode(pair["id_token"], verifier.keys[head["kid"]], algorithms=["RS256"],
                            issuer=self.issuer, audience=self.client, options={"strict_aud":True,
                            "require":["sub","iss","aud","exp","iat","nonce"]})
        token = "Bearer "+pair["access_token"]
        verified = verifier.authenticate(token,with_claims=True)
        if (not verified or not secrets.compare_digest(nonce,claims["nonce"])
                or claims["sub"] != verified[1]["sub"] or claims.get("azp", self.client) != self.client):
            raise ValueError("identity mismatch")
        return token, min(claims["exp"],verified[1]["exp"])

    def finish(self, query, binding):
        params = fields(query)
        if set(params) != {"state","code"}:
            raise ValueError("callback")
        until, nonce, verifier, expected = self.pending.pop(params["state"])
        if until <= time.monotonic() or not secrets.compare_digest(expected, binding):
            raise ValueError("expired or unbound state")
        pair = self.call("/token",dict(code=params["code"], grant_type="authorization_code",
                         client_id=self.client, redirect_uri=self.provider.callback, code_verifier=verifier))
        token, expires = self.validate(pair,nonce)
        self.sessions = {k:v for k,v in self.sessions.items() if v[1] > time.time()}
        if len(self.sessions) >= 128:
            raise ValueError("too many sessions")
        sid = secrets.token_urlsafe(32)
        self.sessions[sid] = token, expires
        return sid

    def principal(self, sid):
        if sid not in self.sessions:
            return None
        token, expires = self.sessions[sid]
        if expires > time.time():
            result = self.verifier().authenticate(token,with_claims=True)
            if result and self.call("/active",{"jti":result[1]["jti"]})["active"] is True:
                return result[0]
        self.sessions.pop(sid, None)
        return None

    def handle(self, handler):
        cookies = SimpleCookie(handler.headers.get("Cookie",""))
        def get(suffix):
            key = self.name+suffix
            return cookies[key].value if key in cookies else ""
        def cookie(suffix, value, path, ttl):
            return f"{self.name}{suffix}={value}; HttpOnly; SameSite=Lax; Path={path}; Max-Age={ttl}"
        method, url = handler.command, urlsplit(handler.path)
        if method == "GET" and handler.path == "/sso/start":
            location, binding = self.start()
            return handler.reply(303, {}, headers=[("Location",location),
                ("Set-Cookie",cookie("flow",binding,"/sso/callback",60))])
        if method == "GET" and url.path == "/sso/callback":
            sid = self.finish(url.query, get("flow"))
            return handler.reply(303, {}, headers=[("Location","/"),
                ("Set-Cookie",cookie("flow","","/sso/callback",0)),
                ("Set-Cookie",cookie("sid",sid,"/api/",300))])
        if method == "POST" and handler.headers.get("Origin") != handler.server.origin:
            return handler.reply(403, {"error":"origin"})
        if method == "POST" and handler.path == "/api/logout":
            self.sessions.pop(get("sid"),None)
            return handler.reply(200, {}, headers=[("Set-Cookie",cookie("sid","","/api/",0))])
        if handler.headers.get_all("Authorization") or not url.path.startswith("/api/v1/"):
            return False
        return self.principal(get("sid")) or False
