"""Rootless Lite health publisher. Never forwards a raw OpenBao response."""
import http.client
import json
import ssl
import subprocess
import sys
import time


def read():
    ctx = ssl.create_default_context(cafile="probe/ca.pem")
    ctx.load_cert_chain("probe/client.pem", "probe/client.key")
    c = http.client.HTTPSConnection("127.0.0.1", 8200, context=ctx, timeout=3)
    c.request("GET", "/v1/sys/health")
    response = c.getresponse()
    if response.status not in (200, 429, 501, 503):
        raise ValueError
    h = json.load(response)
    c.close()
    c.request("GET", "/v1/sys/seal-status")
    response = c.getresponse()
    if response.status != 200:
        raise ValueError
    d = json.load(response)
    if any(h[k] != d[k] for k in ("initialized", "sealed")):
        raise ValueError
    return dict(initialized=h["initialized"], sealed=h["sealed"], standby=h["standby"],
                n=d["n"], t=d["t"], progress=d["progress"], observed=int(time.time()))


if __name__ == "__main__":
    publish = """import os,sys,tempfile
from pathlib import Path
p=Path('artifacts/web/.login')
with tempfile.NamedTemporaryFile(dir=p,delete=False) as f:
    f.write(sys.stdin.buffer.read())
os.replace(f.name,p/'bao-status.json')"""
    subprocess.run(["podman","exec","-i",sys.argv[1],"python","-c",publish],
                   input=json.dumps(read()).encode(),check=True,timeout=6)
