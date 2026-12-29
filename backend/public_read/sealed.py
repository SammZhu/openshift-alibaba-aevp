"""Separate OpenBao identities. No plaintext or decrypt privilege in Portal."""
import base64
import hashlib
import http.client
import json
import os
import re
import ssl
import time
from pathlib import Path

ROOT = Path("/run/wlc")
REGION = "cn-wulanchabu"


def call(method, path, payload=None, *, root=ROOT, host="bao.internal", port=8200):
    # Mounted identity is reread per operation so atomic rotation needs no restart.
    context = ssl.create_default_context(cafile=str(root / "ca.pem"))
    connection = http.client.HTTPSConnection(host, port, context=context, timeout=4)
    try:
        token = (root / "token").read_text().strip()
        connection.request(method, "/v1/" + path, None if payload is None else json.dumps(payload),
                           {"X-Vault-Token": token, "Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status == 204 and method == "DELETE":
            return {}
        if response.status != 200:
            raise PermissionError
        return json.loads(response.read(16384))["data"]
    finally:
        connection.close()


def public():
    if os.getenv("AEVP_WLC_INTAKE")=="yes":
        return ingress({})
    der = (ROOT / "public.der").read_bytes()
    fingerprint = hashlib.sha256(der).hexdigest()
    if fingerprint != os.environ["WLC_SPKI_SHA256"]:
        raise ValueError
    return dict(spki=base64.b64encode(der).decode(), fingerprint=fingerprint)


def location(slot, version, ref):
    if slot not in ("primary", "standby") or type(version) is not int or version < 1:
        raise ValueError
    if not isinstance(ref, str) or not re.fullmatch("[a-f0-9]{32}", ref):
        raise ValueError
    return f"wlc/data/north/{slot}/{version}/{ref}"


def store(slot, version, ref, box):
    if not isinstance(box, str) or len(box) != 512 or len(base64.b64decode(box, validate=True)) != 384:
        raise ValueError
    if os.getenv("AEVP_WLC_INTAKE")=="yes":
        return ingress(dict(slot=slot,version=version,ref=ref,box=box))
    call("POST", location(slot, version, ref),
         {"data": {"box": "vault:v1:" + box}, "options": {"cas": 0}})


def retrieve(req, transport=None):
    transport = transport or call
    path = location(req["slot"], req["version"], req["ref"])
    row = transport("GET", path)
    if row["metadata"]["version"] != 1:
        raise ValueError
    result = transport("POST", "transit/decrypt/wlc", {"ciphertext": row["data"]["box"]})
    data = json.loads(base64.b64decode(result["plaintext"], validate=True))
    if (data.pop("ref") != req["ref"] or data.pop("slot") != req["slot"]
            or data["region"] != REGION or type(data["version"]) is not int
            or data["version"] != req["version"] or type(data["expires"]) is not int
            or not time.time()+30 < data["expires"] <= time.time()+3600):
        raise ValueError
    return data


def from_broker(req):
    import socket
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(10)
        sock.connect(str(ROOT / "grant.sock"))
        sock.sendall(json.dumps(req).encode()+b"\n")
        return json.loads(sock.makefile("rb").readline(2048))


def ingress(body):
    import socket
    with socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(12)
        conn.connect("/run/aevp-control/wlc.sock")
        conn.sendall(json.dumps(body).encode()+b"\n")
        reply=json.loads(conn.makefile("rb").readline(2048))
    if body:
        if reply != {"bound":True}:
            raise PermissionError
    elif (set(reply) != {"spki","fingerprint"} or
          hashlib.sha256(base64.b64decode(reply["spki"],validate=True)).hexdigest()!=reply["fingerprint"]):
        raise PermissionError
    return reply
