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
    def do_POST(self):
        assert self.headers["X-Vault-Token"]==TOKEN
        body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        handle="aevp/creds/stage/probe"
        if self.path=="/v1/aevp/creds/stage":
            data=dict(lease_id=handle,lease_duration=100,renewable=True,
                      data=dict(account=body["account"],audience=body["audience"],token=TOKEN))
        elif self.path=="/v1/sys/leases/lookup":
            assert body["lease_id"]==handle
            data=dict(data=dict(id=handle,ttl=100,renewable=True))
        else:
            assert self.path=="/v1/sys/leases/revoke" and body["lease_id"]==handle
            self.send_response(204)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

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


def exercise_acceptance(parent,field,invoke):
    import hashlib
    from field_review import CHECKS
    from receipts import signed
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    runner,approval=[load_pem_private_key((parent/path).read_bytes(),None) for path in ("runner","approval")]
    chain=list(field["event_chain"])
    latest=json.loads(Path(chain[0]).read_bytes())
    scope=latest["body"]["scope"]
    index={}
    for name in CHECKS[:-1]:
        raw=("fixture "+name).encode()
        (parent/(name+".evidence")).write_bytes(raw)
        record=dict(subject=digest(scope),config=field["expected_config"],check=name,result="Passed",
                    observed=int(time.time()),sha256=hashlib.sha256(raw).hexdigest())
        index[name]=digest(record)
        (parent/(name+".json")).write_text(json.dumps(record))
    for stage in range(1,7):
        if stage==6:
            verify=dict(field,field_action="evidence",evidence_dir=str(parent),event_chain=chain,latest_digest=digest(latest))
            assert digest(index) in invoke(verify,True)
        latest=signed(runner,dict(latest["body"],issued=int(time.time()),evidence=digest(index),
                      sequence=stage+1,completed=stage,state="Completed" if stage==6 else "Running",previous=digest(latest)))
        path=parent/("step-"+str(stage))
        path.write_text(json.dumps(latest))
        chain.append(str(path))
    release=dict(format="aevp-usage/v1",scope=scope,event=digest(latest),released=True,sequence=2,previous="a"*64,
                 demand=[0]*6,workers=[0],monthlyFen=0,captured=int(time.time()),evidence="b"*64)
    cleared=parent/"cleared.json"
    cleared.write_text(json.dumps(dict(signed(runner,release),approval=signed(approval,release)["signature"])))
    draft=parent/"draft.json"
    sign=dict(verify,field_action="attest",event_chain=chain,latest_digest=digest(latest),release_file=str(cleared),
              site_key=str(parent/"runner"),acceptance_output=str(draft))
    invoke(sign,True)
    review=dict(sign,field_action="countersign",acceptance_draft=str(draft),acceptance_output=str(parent/"accepted.json"))
    invoke(review,False)
    review.update(site_key=str(parent/"approval"))
    invoke(review,True)
    archive=parent/"evidence.tar"
    pack=dict(review,field_action="pack",acceptance_pack=str(archive),acceptance_file=review["acceptance_output"])
    invoke(pack,True)
    assert b"fixture worker" not in archive.read_bytes() and b"docs/CLOSURE.md" in archive.read_bytes()
    verify_pack=dict(pack,field_action="verify-pack")
    invoke(verify_pack,True)
    archive.write_bytes(archive.read_bytes()+b"tamper")
    invoke(verify_pack,False)
    (parent/(CHECKS[0]+".evidence")).write_text("changed")
    invoke(dict(pack,acceptance_pack=str(parent/"tampered.tar")),False)
    invoke(dict(review,acceptance_output=str(parent/"tampered.json")),False)


def exercise(cmd,parent,field):
    def invoke(inputs,ok):
        out=subprocess.run(cmd[:3]+["site-field.yml","-e",json.dumps(inputs)],capture_output=True,text=True)
        assert TOKEN not in out.stdout+out.stderr
        assert (not out.returncode)==ok,out.stdout[-1100:]
        return out.stdout
    invoke(field,True)
    exercise_acceptance(parent,field,invoke)
    paths=dict(delivery_tar="source.tar",delivery_sig="source.sig",delivery_trust="release.pem",
               payload_report="payload",payload_trust="media.pem",freeze_file="frozen.json",freeze_trust="freeze.pem")
    review=dict(field,field_action="inspect",**{k:str(parent/v) for k,v in paths.items()})
    freeze=dict(review,field_action="freeze",freeze_key=str(parent/"freeze"))
    invoke(freeze,True)
    invoke(freeze,False)
    invoke(review,True)
    flow=parent/"install.json"
    compile_flow=dict(review,field_action="flow",install_flow=str(flow))
    invoke(compile_flow,True)
    compiled=json.loads(flow.read_bytes())
    assert compiled["launch"] is False and compiled["seal"]==digest(json.loads((parent/"frozen.json").read_bytes()))
    assert any(n.get("reason")=="worker-identity" for n in compiled["nodes"])
    invoke(compile_flow,False)
    from pilot_checks import controller_fixture
    policy,data,rows=controller_fixture(compiled)
    original_get=Handler.do_GET
    def lookup(self):
        assert self.headers["Authorization"]=="Bearer "+TOKEN
        route=self.path.removeprefix("/api/controller/v2/")
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.end_headers()
        self.wfile.write(json.dumps(data[route]).encode())
    Handler.do_GET=lookup
    (parent/'aap').mkdir()
    with gateway(parent/'aap') as adapter:
        policy.update(origin=adapter["usage_gateway"],ca=adapter["gateway_ca"],
                      platform="gateway",token=adapter["gateway_token_file"])
        config_file=parent/"controller.json"
        config_file.write_text(json.dumps(policy))
        config_file.chmod(0o600)
        inspect=dict(compile_flow,field_action="check-flow",controller_policy=str(config_file))
        (parent/"latest").write_text(field["latest_digest"])
        inspect["current_grant"]=str(parent/"latest")
        invoke(inspect,True)
        from closure_checks import exercise_agent,provision_lab
        limits=exercise_agent(parent,inspect,invoke)
        provision_lab(parent,compiled,dict(compile_flow,**limits),invoke,adapter,Handler,TOKEN)
        # Renew against the same seal after progress and independently refresh the payload report.
        from cryptography.hazmat.primitives.serialization import load_pem_private_key
        import readiness
        from receipts import signed
        auth=json.loads(Path(field["event_chain"][0]).read_bytes())
        runner,approval,issuer=[load_pem_private_key((parent/k).read_bytes(),None) for k in ("runner","approval","media")]
        first=signed(runner,dict(auth["body"],state="Running",completed=1,previous=digest(auth),sequence=2))
        now=int(time.time())
        renewal=signed(approval,dict(first["body"],state="Renewed",previous=digest(first),sequence=3,issued=now,expires=now+3600))
        chain=list(field["event_chain"])
        for i,p in enumerate((first,renewal)):
            path=parent/("renew-"+str(i))
            path.write_text(json.dumps(p))
            chain.append(str(path))
        media=parent/"new-report"
        summaries=json.loads((parent/"payload").read_bytes())["body"]["summary"]
        media.write_bytes(readiness.record("payload",summaries,"amd64",issuer))
        renewed=dict(inspect,event_chain=chain,latest_digest=digest(renewal),payload_report=str(media),
                     current_grant=str(parent/"latest"))
        invoke(renewed,False)
        (parent/"latest").write_text(digest(renewal))
        invoke(renewed,True)
        invoke(dict(renewed,field_action="plan-flow",**limits),False)
        summaries["public"]["images"]+=1
        media.write_bytes(readiness.record("payload",summaries,"amd64",issuer))
        invoke(renewed,False)
        (parent/"latest").write_text(digest(auth))
        rows[0]["success_nodes"]=[]
        invoke(inspect,False)
    Handler.do_GET=original_get
    invoke(dict(review,field_action="discover",discovery_config=str(parent/"absent"),
                discovery_output=str(parent/"not-created")),False)
    invoke(dict(review,payload_trust=review["delivery_trust"]),False)
    frozen=parent/"frozen.json"
    doc=json.loads(frozen.read_bytes())
    assert doc["body"]["verdict"]=="NOT_TESTED" and "foreign-ecs-preserved" in doc["body"]["acceptance"]["accept"]
    doc["body"]["live"]=True
    frozen.write_text(json.dumps(doc))
    invoke(review,False)
    invoke(dict(field,latest_digest="a"*64),False)
    invoke(dict(field,event_chain=field["event_chain"]*2),False)
    with gateway(parent) as adapter:
        latest=parent/"grant"
        latest.write_text(field["latest_digest"])
        latest.chmod(0o600)
        scope=json.loads(Path(field["event_chain"][0]).read_bytes())["body"]["scope"]
        config=parent/"vault.json"
        config.write_text(json.dumps(dict(origin=adapter["usage_gateway"],ca=adapter["gateway_ca"],
            client_key=str(parent/"tls.key"),client_cert=adapter["gateway_ca"],token=adapter["gateway_token_file"],
            account=scope["account"],domain=scope["domain"],binding=dict(slot="lab",state="Active",version=2),
            current=str(latest),grant=field["latest_digest"])))
        config.chmod(0o600)
        (parent/"tls.key").chmod(0o600)
        probe=dict(field,field_action="lease-check",vault_config=str(config),lease_confirm="PROBE_AND_REVOKE")
        invoke(probe,True)
        latest.write_text("revoked")
        invoke(probe,False)
        output=parent/"auto.json"
        request=dict(field,field_action="collect",**adapter,site_key=str(parent/"runner"),
                     observation_output=str(parent/"meter.json"),usage_output=str(output))
        invoke(dict(request,collector="native",asset_manifest=str(parent/"auth.json"),
                    asset_trust=str(parent/"approval.pem"),sts_file=str(config)),False)
        assert not output.exists()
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
