"""Offline resource-server profile. Never fetch keys or issuers from a token."""
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit

import jwt


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate configuration field")
    return result


class Verifier:
    def __init__(self, path, accounts, roles):
        config = path if isinstance(path, dict) else json.loads(Path(path).read_bytes(), object_pairs_hook=unique)
        self.issuer = config["issuer"]
        parsed = urlsplit(self.issuer)
        self.audience = config["audience"]
        self.client = config["client_id"]
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None or parsed.query or parsed.fragment
                or not all(isinstance(s, str) and s for s in (self.audience, self.client))):
            raise ValueError("invalid issuer or application")
        self.groups = {}
        for group, target in config["bindings"].items():
            if not group or len(target) != 2 or target[0] not in accounts or target[1] not in roles:
                raise ValueError("invalid role binding")
            self.groups[group] = tuple(target)
        self.keys = {}
        for jwk in config["jwks"]["keys"]:
            kid = jwk["kid"]
            if (not isinstance(kid, str) or not kid or kid in self.keys or jwk["kty"] != "RSA"
                    or jwk.get("use", "sig") != "sig" or jwk.get("alg", "RS256") != "RS256"
                    or jwk.get("key_ops", ["verify"]) != ["verify"] or "d" in jwk):
                raise ValueError("invalid or duplicate verification key")
            key = jwt.PyJWK.from_dict(jwk, algorithm="RS256").key
            if key.key_size < 2048:
                raise ValueError("weak issuer key")
            self.keys[kid] = key
        if not self.keys or not self.groups:
            raise ValueError("empty identity policy")

    def authenticate(self, header, *, with_claims=False):
        if not header.startswith("Bearer ") or len(header) > 8200:
            return None
        token = header[7:]
        try:
            meta = jwt.get_unverified_header(token)
            if (meta["typ"] not in ("at+jwt", "application/at+jwt") or meta["alg"] != "RS256"
                    or set(meta) != {"alg", "typ", "kid"}):
                return None
            claims = jwt.decode(token, self.keys[meta["kid"]], algorithms=["RS256"], issuer=self.issuer,
                                audience=self.audience, options={"strict_aud":True, "require":[
                                    "iss","sub","aud","exp","iat","jti","client_id","groups","scope"]})
            groups = claims["groups"]
            if (claims["client_id"] != self.client or not isinstance(groups, list)
                    or not all(isinstance(g, str) for g in groups)
                    or not all(isinstance(claims[name],str) and claims[name] for name in ("sub","jti","scope"))
                    or not all(type(claims[name]) is int for name in ("iat","exp"))
                    or not 0 < claims["exp"] - claims["iat"] <= 900
                    or "aevp" not in claims["scope"].split()):
                return None
            targets = {self.groups[g] for g in groups if g in self.groups}
            if len(targets) != 1:
                return None
            account, role = targets.pop()
            subject = hashlib.sha256(json.dumps([self.issuer, claims["sub"]]).encode()).hexdigest()
            principal = (account, role, subject)
            return (principal, claims) if with_claims else principal
        except (KeyError, ValueError, TypeError, OverflowError, jwt.PyJWTError):
            return None
