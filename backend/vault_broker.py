"""Vault dynamic secrets plugin. The site mount must enforce audience-bound issuance."""
import http.client
import json
import re
import secrets
import time

from delivery import require
from readiness import fingerprint
from repository import Conflict
from secret_store import EnterpriseBroker


class VaultBroker(EnterpriseBroker):
    def __init__(self, origin, context, account, binding, grant, read_token):
        super().__init__(origin,context,account,binding,grant)
        self.read_token=read_token
        self.pending={}

    def call(self, path, body=None):
        token=self.read_token()
        require(re.fullmatch("[A-Za-z0-9._~-]{16,4096}",token))
        client=http.client.HTTPSConnection(self.host,self.port,context=self.context,timeout=5)
        try:
            if body is None:
                require(re.fullmatch("alicloud/creds/[a-zA-Z0-9_-]{1,64}",path))
            client.request("GET" if body is None else "POST","/v1/"+path,None if body is None else json.dumps(body),
                           {"X-Vault-Token":token,"Content-Type":"application/json"})
            response=client.getresponse()
            raw=response.read(16385)
            if path=="sys/leases/revoke":
                require(response.status==204)
                return
            require(response.status==200 and len(raw)<=16384 and response.headers.get_content_type()=="application/json")
            return json.loads(raw)
        except Exception:
            raise Conflict() from None
        finally:
            client.close()

    @staticmethod
    def expiry(reply, started):
        ttl=reply["lease_duration"]
        require(reply["renewable"] is True and type(ttl) is int and 31<=ttl<=300)
        return started+ttl

    def issue(self, request):
        require(self.binding["state"]=="Active" and type(request["stage"]) is int and 0<=request["stage"]<6 and
                request==dict(slot=self.binding["slot"],version=self.binding["version"],grant=self.grant,stage=request["stage"]))
        audience=fingerprint(request)
        started=int(time.time())
        result=self.call("aevp/creds/stage",dict(request,account=self.account,audience=audience))
        lease=result["lease_id"]
        require(re.fullmatch(r"aevp/creds/stage/[A-Za-z0-9_-]{1,256}",lease))
        require(lease not in (v[0] for v in self.pending.values()))
        try:
            data=result["data"]
            require(data["audience"]==audience and data["account"]==self.account)
            ident=secrets.token_hex(16)
            reply=dict(id=ident,audience=audience,expires=self.expiry(result,started),token=data["token"])
            self.pending[ident]=(lease,reply)
            return reply.copy()
        except Exception:
            self.call("sys/leases/revoke",dict(lease_id=lease,sync=True))
            raise

    def active(self, ident):
        if ident not in self.pending or self.binding["state"]!="Active":
            return False
        lease,reply=self.pending[ident]
        data=self.call("sys/leases/lookup",dict(lease_id=lease))["data"]
        return (data["id"]==lease and data["renewable"] is True and type(data["ttl"]) is int
                and 0<data["ttl"]<=300 and time.time()<reply["expires"])

    def renew(self, ident):
        require(self.active(ident))
        lease,reply=self.pending[ident]
        started=int(time.time())
        result=self.call("sys/leases/renew",dict(lease_id=lease,increment=120))
        require(result["lease_id"]==lease and not result.get("data"))
        reply["expires"]=self.expiry(result,started)
        return reply.copy()

    def revoke(self, ident):
        if ident in self.pending:
            self.call("sys/leases/revoke",dict(lease_id=self.pending[ident][0],sync=True))
            del self.pending[ident]
