"""Disposable, network-isolated OpenBao dev instance only. Synthetic data."""
import base64
import http.client
import json
import os
import time
import sys
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

sys.path.insert(0, "backend/public_read")
import sealed
import adapter

assert os.environ.get("WLC_ISOLATED_TEST") == "yes"
admin = "synthetic-test-only"


def api(path, body=None, token=admin):
    c = http.client.HTTPConnection("127.0.0.1", 8200, timeout=4)
    c.request("GET" if body is None else "POST", "/v1/"+path,
              json.dumps(body) if body is not None else None, {"X-Vault-Token":token})
    r = c.getresponse()
    payload = r.read()
    c.close()
    if r.status == 403:
        raise PermissionError
    assert r.status in (200,204), (path,r.status)
    return json.loads(payload) if payload else {}


def denied(fn):
    try:
        fn()
    except (PermissionError, ValueError):
        return
    raise AssertionError("unexpected success")


api("sys/mounts/wlc", {"type":"kv","options":{"version":"2"}})
api("sys/mounts/transit", {"type":"transit"})
api("transit/keys/wlc", {"type":"rsa-3072"})
pub = api("transit/keys/wlc")["data"]["keys"]["1"]["public_key"]
key = serialization.load_pem_public_key(pub.encode())
for name in ("writer","reader"):
    api("sys/policies/acl/"+name, {"policy":open("backend/public_read/"+name+".hcl").read()})


def new(name):
    return api("auth/token/create", {"policies":[name],"no_default_policy":True,"ttl":"5m"})["auth"]["client_token"]


writer, reader = new("writer"), new("reader")
ref = "ab"*16
req = dict(mode="live", slot="primary", version=1, auth="ak", ref=ref)
data = dict(id="synthetic",secret="only-test",region=sealed.REGION,expires=int(time.time())+600,
            slot="primary",version=1,ref=ref)
box = base64.b64encode(key.encrypt(json.dumps(data).encode(),padding.OAEP(
    mgf=padding.MGF1(hashes.SHA256()),algorithm=hashes.SHA256(),label=None))).decode()
active = writer
sealed.call = lambda method,path,payload=None: api(path,payload,active)["data"]
sealed.store("primary",1,ref,box)
denied(lambda: sealed.retrieve(req))
denied(lambda: api("transit/decrypt/wlc", {"ciphertext":"vault:v1:"+box},writer))
denied(lambda: sealed.store("primary",1,ref,box))
active = reader
denied(lambda: sealed.store("primary",2,ref,box))
assert sealed.retrieve(req)["secret"] == data["secret"]
api(sealed.location("standby",1,ref), {"data":{"box":"vault:v1:"+box}})
denied(lambda: sealed.retrieve(dict(req,slot="standby")))
os.environ.update(WLC_READ_ENABLED="yes",WLC_BAO="yes",WLC_AK_ENABLED="yes",
                  WLC_AK_OWNER="demo",WLC_AK_ARN="acs:ram::demo:user/test")
import unittest.mock
with unittest.mock.patch("runpy.run_path",return_value={"from_broker":sealed.retrieve}):
    assert adapter.credential(req)["id"] == data["id"]
    api("auth/token/revoke", {"token":reader})
    denied(lambda: adapter.credential(req))
print("sealed-isolation-pass")
