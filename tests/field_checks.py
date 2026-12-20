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


def exercise_acceptance(parent,field,invoke,portal,runner,asset,v,state):
    from field_review import CHECKS
    from receipts import signed,encode
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    from delivery import LOCK
    from pilot_checks import rejected
    from field_material import projections
    from pilot_output import image_lock
    import re
    approval_file=Path(field["approval_trust"]).with_suffix("")
    approval=load_pem_private_key(approval_file.read_bytes(),None)
    chain=list(field["event_chain"])
    latest=json.loads(Path(chain[-1]).read_bytes())
    scope=latest["body"]["scope"]
    proof=json.loads(Path(field["job_proof"]).read_bytes())["body"]
    pins=json.loads(LOCK.read_bytes())
    now=int(time.time())
    def save(name,data):
        path=parent/name
        path.write_bytes(encode(data))
        return str(path)
    report=dict(run="ali-reg-abcdefghijkl",platform=scope["domain"],installer=pins["source"],mode="live",passed=True,failed_task="",
                worker_pool_uid="pool-test",worker_machine_uid="test-machine",worker_ecs="i-test",cluster="ocp-id",
                ocp=v["openshift_version"],fingerprint=proof["installation"],utc=time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime(now)),
                images={k:dict(tag=pins[k]["tag"],sha=pins[k]["commit"],published=pins[k]["image"],digest=proof["components"][k])
                        for k in ("capa","csi")},
                checks=dict(worker=dict(scale="0-1-0",source_unchanged=True,node="node-test",ecs="i-test",infra_uid="test-machine",
                                       reserved_tag_rejected=True,ecs_removed=True),
                            storage=dict(volumes=["vol-1","vol-2"],snapshot_content="content",point_in_time=True,
                                         disable_blocked=True,uninstall_guard_rejected=True,driver_uid="driver",recovered=True)))
    # Compare the independent projection with the real pinned installer filter.
    import importlib.util
    source=Path(sys.argv[1])/"alibaba-openshift"
    import subprocess
    raw=subprocess.check_output(["git","-C",str(source),"show",pins["source"]+":ansible/playbooks/filter_plugins/acceptance.py"])
    original=parent/"upstream_filter.py"
    original.write_bytes(raw)
    spec=importlib.util.spec_from_file_location("upstream_acceptance",original)
    upstream=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(upstream)
    import base64
    check=upstream.summarize(base64.b64encode(encode(report)),report["run"],image_lock(field["delivery_tar"]),
                             scope["domain"],state,{},pins["source"])
    assert check["status"]=="passed",check
    health=dict(proof=digest(proof),cluster=digest("ocp-id"),version=v["openshift_version"],account=digest("sa-1"),
                captured=now,ready=True,operators=30,masters=3,workers=len(proof["workers"]))
    facts=dict(format="aevp-measurements/v1",proof=digest(proof),health=digest(health),regression=digest(report),captured=now,
               dns=True,ingress=True,identity=True,foreignBefore=digest("foreign"),foreignAfter=digest("foreign"),
               sourceChecksum=digest("original"),restoredChecksum=digest("original"),changedChecksum=digest("changed"),
               billing=digest("billing"),inventory=digest("inventory"),residuals=[],monthlyFen=100)
    for patch in (dict(mode="inspect"),dict(cluster="other"),dict(ocp="4.0.0"),dict(fingerprint="b"*64),dict(passed=False)):
        bad=dict(report,**patch)
        rejected(lambda:projections(proof,v,bad,health,signed(asset,dict(facts,regression=digest(bad))),asset.public_key(),now))
    for patch in (dict(ingress=False),dict(foreignAfter=digest("wrong")),dict(restoredChecksum=digest("changed")),dict(residuals=["i-x"])):
        rejected(lambda:projections(proof,v,report,health,signed(asset,dict(facts,**patch)),asset.public_key(),now))
    save("regression.json",report)
    save("health.json",health)
    data={k:v for k,v in facts.items() if k not in ("format","proof","health","regression")}
    sign_facts=dict(field,field_action="sign-measurements",site_key=str(parent/"assetsigner"),observation_dir=str(parent),
                    measurements_input=save("raw.json",data))
    invoke(dict(sign_facts,site_key=str(parent/"runner")),False)
    invoke(sign_facts,True)
    assert json.loads((parent/"measurements.json").read_bytes())==signed(asset,facts)
    verify=dict(field,field_action="index-evidence",evidence_dir=str(parent/"indexes"),observation_dir=str(parent))
    invoke(verify,True)
    verify.update(field_action="evidence")
    index=re.search(r'"evidence": "([0-9a-f]{64})"',invoke(verify,True))[1]
    latest=signed(runner,dict(latest["body"],issued=int(time.time()),evidence=index,
                  sequence=len(chain)+1,completed=6,state="Completed",previous=digest(latest)))
    chain.append(save("step-6",latest))
    usage=dict(format="aevp-usage/v1",scope=scope,event=digest(latest),released=False,sequence=1,previous=None,
               demand=[1,1,1,1,0,0],workers=[0]*v["worker_zone_count"],monthlyFen=100,captured=int(time.time()),evidence="b"*64)
    prior=signed(runner,usage)
    release=dict(usage,released=True,sequence=2,previous=digest(prior),monthlyFen=0,demand=[0]*6)
    cleared=dict(signed(runner,release),approval=signed(approval,release)["signature"])
    ack=signed(portal,dict(format="aevp-release-ack/v1",subject=digest(scope),event=digest(latest),release=digest(cleared),sequence=2))
    draft=parent/"draft.json"
    sign=dict(verify,field_action="attest",event_chain=chain,latest_digest=digest(latest),release_file=save("cleared.json",cleared),
              previous_usage=save("prior.json",prior),portal_ack=save("ack-proof",ack),
              site_key=str(parent/"runner"),acceptance_output=str(draft))
    invoke(dict(sign,portal_ack=sign["release_file"]),False)
    invoke(sign,True)
    review=dict(sign,field_action="countersign",acceptance_draft=str(draft),acceptance_output=str(parent/"accepted.json"))
    invoke(review,False)
    review.update(site_key=str(approval_file))
    invoke(review,True)
    archive=parent/"evidence.tar"
    pack=dict(review,field_action="pack",acceptance_pack=str(archive),acceptance_file=review["acceptance_output"])
    invoke(pack,True)
    assert b"i-test" not in archive.read_bytes() and b"docs/CLOSURE.md" in archive.read_bytes()
    verify_pack=dict(pack,field_action="verify-pack")
    invoke(verify_pack,True)
    archive.write_bytes(archive.read_bytes()+b"tamper")
    invoke(verify_pack,False)
    (parent/"indexes"/(CHECKS[0]+".evidence")).write_text("changed")
    invoke(dict(pack,acceptance_pack=str(parent/"tampered.tar")),False)
    invoke(dict(review,acceptance_output=str(parent/"tampered.json")),False)


def exercise(cmd,parent,field,portal):
    def invoke(inputs,ok):
        out=subprocess.run(cmd[:3]+["site-field.yml","-e",json.dumps(inputs)],capture_output=True,text=True)
        assert TOKEN not in out.stdout+out.stderr
        assert (not out.returncode)==ok,out.stdout[-1100:]
        return out.stdout
    invoke(field,True)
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
        limits=exercise_agent(parent,inspect,invoke,portal)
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
