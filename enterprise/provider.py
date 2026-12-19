"""Synthetic OIDC provider, confined to a random loopback port."""
import base64
import hashlib
import json
import secrets
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from urllib.parse import parse_qs, urlencode, urlsplit

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa


def challenge(value):
    return base64.urlsafe_b64encode(hashlib.sha256(value.encode()).digest()).decode().rstrip("=")


def fields(query):
    parsed = parse_qs(query, strict_parsing=True, keep_blank_values=True, max_num_fields=12)
    if any(len(v) != 1 or not v[0] for v in parsed.values()):
        raise ValueError("invalid fields")
    return {k:v[0] for k,v in parsed.items()}


class Provider(HTTPServer):
    def __init__(self, callback, tls=None):
        super().__init__(("127.0.0.1", 0), Handler)
        self.host = "127.0.0.1:" + str(self.server_port)
        self.issuer = "https://id.example.invalid"
        if tls:
            from idp import serve_tls
            serve_tls(self,tls)
            self.issuer = "https://"+self.host
        self.callback = callback
        self.codes = {}
        self.revoked = set()
        self.rotate()
        self.thread = Thread(target=self.serve_forever, daemon=True)
        self.thread.start()

    def rotate(self):
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.kid = secrets.token_hex(8)

    def close(self):
        self.shutdown()
        self.thread.join()
        self.server_close()

    def redeem(self, params):
        req, until = self.codes.pop(params["code"])
        if (until < time.monotonic() or params["redirect_uri"] != self.callback
                or params["grant_type"] != "authorization_code" or params["client_id"] != "portal"
                or not secrets.compare_digest(challenge(params["code_verifier"]),req["code_challenge"])):
            raise ValueError("bad grant")
        now = int(time.time())
        base = dict(iss=self.issuer, sub="employee-01", iat=now, exp=now+300)
        access = dict(base, aud="aevp-api", scope="aevp", groups=["engineering"],
                      client_id="portal", jti=secrets.token_hex(16))
        identity = dict(base, aud="portal", nonce=req["nonce"])
        def sign(claims, typ):
            return jwt.encode(claims,self.key,algorithm="RS256",headers={"typ":typ,"kid":self.kid})
        return dict(token_type="Bearer",access_token=sign(access,"at+jwt"),id_token=sign(identity,"JWT"))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(3)

    def reply(self, value, status=200, redirect=None):
        data = json.dumps(value).encode()
        self.send_response(status)
        if redirect:
            self.send_header("Location",redirect)
        self.send_header("Content-Type","application/json")
        self.send_header("Cache-Control","no-store")
        self.send_header("Referrer-Policy","no-referrer")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        p = self.server
        if self.headers.get("Host") != p.host:
            return self.reply({},403)
        if self.path == "/.well-known/openid-configuration":
            return self.reply(dict(issuer=p.issuer,authorization_endpoint=p.issuer+"/authorize",
                              token_endpoint=p.issuer+"/token",jwks_uri=p.issuer+"/jwks",
                              introspection_endpoint=p.issuer+"/introspect",
                              code_challenge_methods_supported=["S256"],
                              id_token_signing_alg_values_supported=["RS256"]))
        if self.path == "/jwks":
            public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(p.key.public_key()))
            return self.reply(dict(keys=[dict(public,kid=p.kid,alg="RS256",use="sig")]))
        try:
            url = urlsplit(self.path)
            req = fields(url.query)
            if (url.path != "/authorize" or req["redirect_uri"] != p.callback or
                    req["response_type"] != "code" or req["client_id"] != "portal" or
                    req["scope"] != "openid aevp" or req["code_challenge_method"] != "S256"
                    or not req["nonce"] or not req["state"] or len(req["code_challenge"]) != 43):
                raise ValueError()
            code = secrets.token_urlsafe(32)
            p.codes = {k:v for k,v in p.codes.items() if v[1] > time.monotonic()}
            if len(p.codes) >= 64:
                return self.reply({},429)
            p.codes[code] = req, time.monotonic()+60
            return self.reply({},303,p.callback+"?"+urlencode(dict(state=req["state"],code=code)))
        except (ValueError, KeyError):
            self.reply({},400)

    def do_POST(self):
        p = self.server
        try:
            size = int(self.headers["Content-Length"])
            if self.headers.get("Host") != p.host or not 0 < size < 2048:
                raise ValueError()
            params = fields(self.rfile.read(size).decode())
            if self.path == "/token":
                return self.reply(p.redeem(params))
            if self.path == "/introspect":
                claims = jwt.decode(params["token"], p.key.public_key(), algorithms=["RS256"],
                                    audience="aevp-api",issuer=p.issuer)
                return self.reply({"active":claims["jti"] not in p.revoked})
            if self.path == "/active":
                return self.reply({"active":params["jti"] not in p.revoked})
        except (TypeError, KeyError, ValueError, jwt.PyJWTError):
            pass
        self.reply({},400)
