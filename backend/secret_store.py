"""Versioned authorization metadata and one-use identity checks against an offline secret gateway."""
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import re
from typing import Protocol

from repository import Conflict


class SecretStore(Protocol):
    def describe(self, slot: str) -> dict: ...
    def change(self, slot: str, version: int, revoke: bool) -> None: ...


class MountedMetadata:
    """Read a projected, admin-owned metadata document, never a Secret or a value endpoint."""
    def __init__(self, root, account, now):
        self.root, self.account, self.now = root, account, now

    def describe(self, slot):
        if self.account not in ("north", "south") or not re.fullmatch("(public-lab|apsara-lab|public-east|apsara-east)/(inspect|lab)", slot):
            raise ValueError("unsupported scope")
        target, purpose = slot.split("/")
        path = self.root / self.account / target / (purpose + ".json")
        unavailable = dict(slot=slot, version=0, state="Unavailable", expires=None, reference=None)
        try:
            if (path.resolve() != path or not path.is_file() or path.stat().st_size > 1024
                    or path.stat().st_mode & 0o022):
                return unavailable
            raw = path.read_bytes()
            if not raw.lstrip().startswith(b"{"):
                return unavailable
            pairs = json.loads(raw.decode("utf8"), object_pairs_hook=list)
            doc = dict(pairs)
            if (len(pairs) != len(doc) or set(doc) != {"account","target","purpose","version","expires","revoked"}
                    or (doc["account"], doc["target"], doc["purpose"]) != (self.account, target, purpose)
                    or type(doc["version"]) is not int or not 1 <= doc["version"] < 2**31
                    or type(doc["revoked"]) is not bool
                    or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", doc["expires"])):
                return unavailable
            expires = datetime.fromisoformat(doc["expires"])
            state = "Revoked" if doc["revoked"] else "Expired" if expires <= self.now else "Active"
            return dict(slot=slot, state=state, expires=expires.isoformat(), version=doc["version"],
                        reference=f"projected://{self.account}/{slot}/v{doc['version']}")
        except (ValueError, TypeError, OSError, RuntimeError):
            return unavailable


class ProjectStore:
    def __init__(self, db, account, now, targets):
        self.db, self.account, self.now = db, account, now
        root = os.environ.get("AEVP_REFERENCE_ROOT")
        self.provider = MountedMetadata(Path(root), account, now) if root is not None else None
        self.slots = {name + "/" + role for name in targets for role in ("lab", "inspect")}

    def describe(self, slot):
        if slot not in self.slots:
            raise ValueError()
        if self.provider:
            return self.provider.describe(slot)
        row = self.db.execute("""
            SELECT version, valid_until, revoked FROM credential_versions
            WHERE slot=%s ORDER BY version DESC LIMIT 1""", (slot,)).fetchone()
        version, until, revoked = row or (0, None, False)
        state = ("Missing" if not row else "Revoked" if revoked else
                 "Expired" if until <= self.now else "Active")
        return dict(slot=slot, version=version, state=state, expires=until.isoformat() if until else None,
                    reference=f"fixture://{self.account}/{slot}/v{version}" if version else None)

    def change(self, slot, version, revoke):
        if self.provider:
            raise Conflict()
        self.db.execute("LOCK TABLE credential_versions IN SHARE ROW EXCLUSIVE MODE")
        old = self.describe(slot)
        if version != old["version"] or (revoke and old["state"] != "Active"):
            raise Conflict()
        self.db.execute("INSERT INTO credential_versions VALUES (%s,%s,%s,%s)",
                        (slot, version + 1, self.now + timedelta(hours=8), revoke))


class SecretReader:
    """GetSecretValue adapter for versioned generic text secrets. Never return a value to the caller."""
    def __init__(self, gateway, account):
        self.gateway, self.account = gateway, account

    def probe(self, binding):
        slot, version = binding["slot"], binding["version"]
        name = f"aevp/{self.account}/{slot}"
        if (binding["state"] != "Active" or binding["reference"] not in
                (f"fixture://{self.account}/{slot}/v{version}", f"projected://{self.account}/{slot}/v{version}")):
            raise Conflict()
        try:
            reply = self.gateway.get_secret_value(SecretName=name, VersionStage="ACSCurrent")
            if (reply["SecretName"] != name or reply["SecretType"] != "Generic"
                    or reply["SecretDataType"] != "text" or reply["VersionId"] != f"{version:032d}"
                    or reply["VersionStages"] != ["ACSCurrent"] or not isinstance(reply["SecretData"], str)
                    or not 1 <= len(reply["SecretData"]) <= 4096
                    or not self.gateway.check_identity(name, reply["SecretData"])):
                raise Conflict()
        except Exception:
            raise Conflict() from None


class SyntheticGateway:
    """Offline one-use credentials with a separate identity probe. No live KMS connection."""
    def __init__(self, account, bindings):
        self.account = account
        self.versions = {f"aevp/{account}/" + b["slot"]: b["version"] for b in bindings}
        self.issued = {}
        self.tokens = set()

    def get_secret_value(self, SecretName, VersionStage):
        import secrets
        if (VersionStage != "ACSCurrent" or not SecretName.startswith(f"aevp/{self.account}/")
                or SecretName not in self.versions):
            raise Conflict()
        value = secrets.token_urlsafe(32)
        self.issued[SecretName] = value
        return dict(SecretName=SecretName, VersionId=f"{self.versions[SecretName]:032d}",
                    VersionStages=["ACSCurrent"], SecretType="Generic", SecretDataType="text", SecretData=value)

    def check_identity(self, name, value):
        import secrets
        return secrets.compare_digest(self.issued.pop(name), value)


    def exchange(self, ident, audience):
        import secrets
        import time
        self.tokens.add(ident)
        return dict(id=ident,audience=audience,expires=int(time.time())+120,token=secrets.token_urlsafe(32))

    def active(self, ident):
        return ident in self.tokens

    def revoke(self, ident):
        self.tokens.discard(ident)


class StageBroker:
    """Exchange a checked provider value for an audience-bound, revocable stage token."""
    def __init__(self, gateway, account, binding, authorization):
        self.gateway,self.account,self.binding,self.authorization=gateway,account,binding,authorization
        self.leases={}

    def issue(self, request):
        import secrets
        import time
        from readiness import fingerprint
        if (set(request)!={"grant","slot","version","stage"} or request["grant"]!=self.authorization
                or request["slot"]!=self.binding["slot"] or request["version"]!=self.binding["version"]
                or type(request["stage"]) is not int or not 0<=request["stage"]<6):
            raise Conflict()
        SecretReader(self.gateway,self.account).probe(self.binding)
        ident=secrets.token_hex(16)
        audience=fingerprint(request)
        result=self.gateway.exchange(ident,audience)
        if result["id"]!=ident or result["audience"]!=audience:
            self.gateway.revoke(ident)
            raise Conflict()
        self.leases[ident]=min(result["expires"],time.time()+300)
        return result

    def active(self, ident):
        import time
        return self.leases.get(ident,0)>time.time() and self.gateway.active(ident)

    def revoke(self, ident):
        self.leases.pop(ident,None)
        self.gateway.revoke(ident)


class EnterpriseBroker:
    """mTLS protocol for a site-managed credential exchange. Never configured by a Portal request."""
    def __init__(self, origin, context, account, binding, grant):
        import ssl
        from urllib.parse import urlsplit
        url=urlsplit(origin)
        if (url.scheme!="https" or not re.fullmatch(r"[a-zA-Z0-9.-]+(:[0-9]+)?",url.netloc)
                or url.path not in ("","/") or url.query or url.fragment or context.verify_mode!=ssl.CERT_REQUIRED
                or not context.check_hostname or binding["state"]!="Active"):
            raise Conflict()
        self.host,self.port,self.context=url.hostname,url.port,context
        self.account,self.binding,self.grant=account,binding,grant

    def exchange(self,action,data):
        import http.client
        if action not in ("issue","active","revoke"):
            raise Conflict()
        client=http.client.HTTPSConnection(self.host,self.port,context=self.context,timeout=5)
        try:
            client.request("POST","/v1/leases/"+action,json.dumps(dict(account=self.account,**data)),
                           {"Content-Type":"application/json"})
            response=client.getresponse()
            raw=response.read(16385)
            if response.status!=200 or len(raw)>16384 or response.headers.get_content_type()!="application/json":
                raise Conflict()
            return json.loads(raw)
        except Exception:
            raise Conflict() from None
        finally:
            client.close()

    def issue(self, request):
        if request!=dict(slot=self.binding["slot"],version=self.binding["version"],grant=self.grant,stage=request["stage"]):
            raise Conflict()
        if type(request["stage"]) is not int or not 0<=request["stage"]<6:
            raise Conflict()
        result=self.exchange("issue",request)
        if not re.fullmatch("[a-f0-9]{32}",result["id"]):
            raise Conflict()
        return result

    def active(self, ident):
        reply=self.exchange("active",dict(id=ident,grant=self.grant))
        return reply==dict(active=True,id=ident) and reply["active"] is True

    def revoke(self, ident):
        reply=self.exchange("revoke",dict(id=ident,grant=self.grant))
        if reply!=dict(revoked=True,id=ident) or reply["revoked"] is not True:
            raise Conflict()
