"""Exercise both gateway contracts, torn snapshots and strict ownership over loopback TLS."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler,HTTPServer
import json
from pathlib import Path
import ssl
import subprocess
import sys
from threading import Thread
import time
from urllib.parse import urlsplit,parse_qsl

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"integration"),str(ROOT/"backend"),str(ROOT)]
from meter import collect,reader
from receipts import digest

TOKEN="metering-test-token-only"


def page(path,fault=None):
    url=urlsplit(path)
    query=dict(parse_qsl(url.query,keep_blank_values=True))
    cursor=query.pop("cursor")
    cycle=query.pop("cycle")
    snap=query.pop("snapshot",None)
    resources=url.path.endswith("/resources")
    assert url.path=="/v1/"+query["domain"]+("/resources" if resources else "/charges")
    assert snap==("snap" if cursor or not resources else None)
    ids=dict(subject=query["subject"],owner=query["owner"])
    if resources:
        rows=[dict(ids,id="i",kind="ecs",role="worker",zone="zone-a",cpu=4,memoryGiB=16),
              dict(ids,id="d",kind="disk",sizeGiB=120),dict(ids,id="s",kind="snapshot"),
              dict(ids,id="l",kind="loadbalancer")]
    else:
        charge=dict(amountCNY="1.25") if query["domain"]=="public" else dict(amountFen=125)
        rows=[dict(ids,id=key,**charge) for key in ("i","d","s","l")]
    if fault=="owner":
        rows[0]["owner"]="another"
    if fault=="duplicate":
        rows[2]["id"]="i"
    if fault=="unbilled" and not resources:
        rows.pop()
    if fault=="zone" and resources:
        rows[0]["zone"]="zone-b"
    return dict(snapshot="changed" if cursor and fault=="snapshot" else "snap",
                selector=query,currency="USD" if fault=="currency" else "CNY",cycle=cycle,
                complete=fault!="partial",captured=captured-(901 if fault=="stale" else 0),
                total=len(rows),items=rows[2:] if cursor else rows[:2],
                next="more" if not cursor or fault=="loop" else None)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        assert self.headers["Authorization"]=="Bearer "+TOKEN
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.end_headers()
        self.wfile.write(json.dumps(page(self.path)).encode())

    def log_message(self,*args):
        pass


@contextmanager
def gateway(root):
    global captured
    captured=int(time.time())
    subprocess.run([sys.executable,"enterprise/cert.py",root],check=True)
    ca=root/"tls.pem"
    token=root/"token"
    token.write_text(TOKEN)
    token.chmod(0o600)
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(ca,root/"tls.key")
    with HTTPServer(("127.0.0.1",0),Handler) as server:
        server.socket=ctx.wrap_socket(server.socket,server_side=True)
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            yield dict(usage_gateway="https://127.0.0.1:"+str(server.server_port),
                       gateway_ca=str(ca),gateway_token_file=str(token))
        finally:
            server.shutdown()


def exercise(cmd,parent,field):
    def invoke(inputs,ok):
        out=subprocess.run(cmd[:3]+["site-field.yml","-e",json.dumps(inputs)],capture_output=True,text=True)
        assert TOKEN not in out.stdout+out.stderr
        assert (not out.returncode)==ok,out.stdout[-1100:]
    invoke(field,True)
    invoke(dict(field,latest_digest="a"*64),False)
    invoke(dict(field,event_chain=field["event_chain"]*2),False)
    with gateway(parent) as adapter:
        output=parent/"auto.json"
        request=dict(field,field_action="collect",**adapter,site_key=str(parent/"runner"),
                     observation_output=str(parent/"meter.json"),usage_output=str(output))
        invoke(request,True)
        assert json.loads(output.read_bytes())["body"]["monthlyFen"]==500
        invoke(request,False)
        for domain in ("public","apsara"):
            wanted=dict(domain=domain,account="north",name="lab")
            profile=dict(owner="tenant1",organization="org1",group="group1")
            values=dict(region="region1",aevp_profile=profile,zone="zone-a",zone2="",zone3="",worker_zone_count=1)
            args=(wanted,values,dict(issued=captured))
            data=collect(reader(*adapter.values()),*args)
            assert data["workers"]==[1] and data["demand"]==[1,4,16,120,1,1] and data["monthlyFen"]==500
            assert data["meter"]["pages"]==4 and data["meter"]["domain"]==domain
            for fault in ("owner","duplicate","snapshot","loop","stale","zone","currency","unbilled","partial"):
                try:
                    collect(lambda path:page(path,fault),*args)
                except ValueError:
                    continue
                raise AssertionError(fault)
