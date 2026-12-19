"""Pinned HTTPS discovery profile for a public PKCE client."""
from http.client import HTTPSConnection
import json
import ssl
from urllib.parse import urlencode, urlsplit

from oidc import unique


def serve_tls(server, directory):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(directory/"tls.pem",directory/"tls.key")
    server.socket = ctx.wrap_socket(server.socket,server_side=True)


class Discovery:
    def __init__(self, issuer, client, audience, bindings, ca):
        url = urlsplit(issuer)
        if (url.scheme != "https" or not url.hostname or url.username is not None or url.query or url.fragment
                or issuer.endswith("/") or not client or not audience or not bindings):
            raise ValueError("invalid trusted issuer policy")
        self.issuer, self.client, self.audience, self.bindings = issuer,client,audience,bindings
        self.context = ssl.create_default_context(cafile=str(ca))
        self.context.minimum_version = ssl.TLSVersion.TLSv1_2
        self.url = url
        meta = self.request(issuer+"/.well-known/openid-configuration")
        self.validate(meta)
        self.endpoints = meta

    def validate(self, meta):
        if (meta["issuer"] != self.issuer or "S256" not in meta["code_challenge_methods_supported"]
                or "RS256" not in meta["id_token_signing_alg_values_supported"]):
            raise ValueError("unexpected discovery profile")
        for key in ["authorization_endpoint","token_endpoint","jwks_uri","introspection_endpoint"]:
            url = urlsplit(meta[key])
            if (url.scheme != "https" or url.netloc != self.url.netloc or not url.path.startswith("/")
                    or url.path.startswith("//") or url.query or url.fragment or url.username is not None):
                raise ValueError("endpoint outside pinned issuer")

    def request(self, endpoint, params=None):
        conn = HTTPSConnection(self.url.hostname,self.url.port,context=self.context,timeout=4)
        try:
            conn.request("GET" if params is None else "POST",urlsplit(endpoint).path,
                         None if params is None else urlencode(params),
                         {"Content-Type":"application/x-www-form-urlencoded"})
            response = conn.getresponse()
            body = response.read(65537)
            if response.status != 200 or len(body)>65536 or response.headers.get_content_type() != "application/json":
                raise ValueError("identity service unavailable")
            return json.loads(body,object_pairs_hook=unique)
        finally:
            conn.close()
