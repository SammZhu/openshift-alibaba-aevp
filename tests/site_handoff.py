"""Exercise the documented projection against the upstream inventory at the pinned Git object."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import yaml
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"backend"),str(ROOT/"persistence")]
from delivery import LOCK
from handoff import project,render,scope
import deploy_plan
import planning
import receipts


class Store:
    def describe(self,slot):
        return dict(slot=slot,state="Active")


os.umask(0o077)
pins=json.loads(LOCK.read_bytes())
samples=deploy_plan.capabilities()["defaults"]
form=dict(hubMode="isolated",clusters=[dict(samples[0],version="4.20.50",executor="Local",verify=1),dict(samples[1],version="4.20.50",executor="AAP",verify=1)])
plan=deploy_plan.compile_plan(form)
result=planning.calculate(plan,json.loads(Path("fixtures/inventory.json").read_bytes()),Store())
targets=project(dict(account="north",request=plan,result=result))
body=dict(format="aevp-receipt/v1",mode="Simulation",verdict="NOT_TESTED",outcome="Succeeded",
          author="a",reviewer="b",actor="a",execution="a"*24,attempt=1,frozen="b"*64,handoff=targets,
          deployment=[dict(name=t["name"],state="Succeeded",completed=6,provider=t["executor"],
                           workflow=41 if t["executor"]=="AAP" else None,jobs=list(range(1,7)) if t["executor"]=="AAP" else []) for t in targets])
signer=Ed25519PrivateKey.generate()
with tempfile.TemporaryDirectory() as tmp:
    parent=Path(tmp).resolve()
    inventory=parent/"upstream.yml"
    inventory.write_bytes(subprocess.check_output(["git","-C",str(Path(sys.argv[1])/"alibaba-openshift"),
        "show",pins["source"]+":ansible/inventory.yml"]))
    sys.path.insert(0,str(ROOT/"integration"))
    import material,delivery,readiness
    for name in ("release","media","freeze","assetsigner"):
        key=Ed25519PrivateKey.generate()
        (parent/name).write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
        (parent/(name+".pem")).write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
        if name=="media":
            summaries={t["domain"]:dict(version=t["variables"]["openshift_version"],lock="a"*64,images=12,references="b"*64,release="sha256:"+"d"*64,
                       components=({k:"sha256:"+str(i)*64 for i,k in enumerate(("capa","csi","ccm"),1)}
                                   if t["domain"]=="apsara" else dict(capa=pins["capa"]["image"],csi=pins["csi"]["image"],ccm=readiness.CCM_IMAGE)),
                       provenance="e"*64 if t["domain"]=="apsara" else None) for t in targets}
            (parent/"payload").write_bytes(readiness.record("payload",summaries,"amd64",key))
    package,signature,release=[str(parent/n) for n in ("source.tar","source.sig","release.pem")]
    material.main("build",sys.argv[1],package)
    material.main("sign",package,parent/"release",signature)
    payload=readiness.verify("payload",parent/"payload",parent/"media.pem")
    body["toolchains"]={i["name"]:dict(targetArch=i["targetArch"], tools=i["toolchain"], compatibility=i["compatibility"])
                        for i in result["deployment"]["items"]}
    body["gate"]=dict(material=delivery.verify(package,signature,release),
                      environment=dict(arch=result["deployment"]["gate"]["environment"]["arch"]),
                      live=False,rehearsal=True,reasons=["NoLiveAdapter"],reports=dict(payload=payload))
    bundle=parent/"receipt.json"
    bundle.write_text(json.dumps(dict(receipt=body,digest=receipts.digest(body),proof=receipts.signed(signer,body)["signature"])))
    trust=parent/"public.pem"
    trust.write_bytes(signer.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    placement=parent/"placement.json"
    prepared=[]
    for target in targets:
        site=dict(region=target["variables"]["region"],base_domain="example.net",oss_bucket="test-bucket",
                  zones=["zone-a","zone-b","zone-c"],control_plane_type="ecs.g7.xlarge",aliyun_profile="site")
        if target["domain"]=="apsara":
            site.update(region="private-test",existing_vpc_id="vpc-helper",existing_vswitch_id="vsw-mirror",apsara_image_id="m-site",apsara_oss_endpoint="oss.example.net",
                        mirror_instance_type="ecs.g7.xlarge")
        for bad in (dict(extra_vars={}),dict(aliyun_profile="{{lookup}}"),dict(zones=["a","a"]),dict(ssh_priv_key_file="x")):
            try:
                render(target,dict(site,**bad))
            except ValueError:
                continue
            raise AssertionError("unsafe placement accepted")
        site["profile"]=dict(owner="tenant1")
        if target["domain"]=="apsara":
            services=["ROS","ECS","VPC","RAM","CLOUDDNS"]
            if target["variables"]["ccm_enabled"]:
                services.append("SLB")
            if target["variables"]["csi_nas_enabled"]:
                services.append("NAS")
            site["profile"].update(organization="org1",group="group1",endpoints={k:k.lower()+".example.net" for k in services})
            from pilot_checks import rejected
            peer=dict(target,network="peering")
            rejected(lambda:render(peer,site))
            alternate={k:v for k,v in site.items() if not k.startswith("existing_")}
            rejected(lambda:render(target,alternate))
            alternate.update(apsara_peer_operator_vpc_id="vpc-peer")
            assert render(peer,alternate)["aevp_network"]=="peering"
        placement.write_text(json.dumps(site))
        args=dict(bundle_file=str(bundle),trust_file=str(trust),expected_execution=body["execution"],expected_attempt=1,
                  expected_frozen=body["frozen"],target_name=target["name"],site_placement=str(placement),
                  site_inventory=str(inventory),site_parent=str(parent),review_root=str(parent))
        cmd=[str(Path(sys.executable).with_name("ansible-playbook")),"-i","localhost,","site-handoff.yml","-e",json.dumps(args)]
        result=subprocess.run(cmd,capture_output=True,text=True)
        assert result.returncode==0 and "NOT_TESTED" in result.stdout,result.stdout[-1400:]
        directory,=parent.glob(target["name"]+"-*")
        assert inventory.read_bytes()==(directory/"inventory.yml").read_bytes()
        assert all(word in (directory/"README.md").read_text() for word in ("docs/PILOT.md","docs/ACCESS.md","docs/CLOSURE.md","docs/CONTINUITY.md","approve-flow","approve-capacity","verify-pack","field_action=prove-jobs","cluster-health","sign-measurements","index-evidence","field_action=evidence"))
        variables=yaml.safe_load((directory/"group_vars/all.yml").read_bytes())
        request=json.loads((directory/"request.json").read_bytes())
        prepared.append((args,directory,request))
        indexed=parent/receipts.digest(request["scope"])
        for name in ("request.json","inventory.yml","group_vars/all.yml","README.md"):
            assert (indexed/name).read_bytes()==(directory/name).read_bytes()
        assert request["scope"]==scope(body,target) and not request["live"]
        assert request["config"]==receipts.digest([request["scope"],target["inventory"],variables])
        sample="all.yml.apsara.example" if target["domain"]=="apsara" else "all.yml.example"
        schema=yaml.safe_load(subprocess.check_output(["git","-C",str(Path(sys.argv[1])/"alibaba-openshift"),
              "show",pins["source"]+":ansible/group_vars/"+sample]))
        assert not set(schema)-variables.keys() and not set(schema["cloud_env"])-variables["cloud_env"].keys()
        assert variables==render(target,site) and not variables["teardown_confirmed"]
    for name in ("approval","runner"):
        key=Ed25519PrivateKey.generate()
        (parent/name).write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
        (parent/(name+".pem")).write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    event_args=dict(review_dir=str(directory),expected_config=request["config"],approval_trust=str(parent/"approval.pem"),
                    runner_trust=str(parent/"runner.pem"),site_key=str(parent/"approval"),site_event="Authorized",
                    completed=0,evidence_digest="c"*64,event_output=str(parent/"auth.json"))
    def sign(ok):
        run=subprocess.run(cmd[:3]+["site-event.yml","-e",json.dumps(event_args)],capture_output=True,text=True)
        assert (run.returncode==0)==ok,run.stdout[-700:]
    sign(True)
    sign(False)
    from field_checks import exercise
    field=dict(args,field_action="verify",review_dir=str(directory),expected_config=request["config"],
               approval_trust=event_args["approval_trust"],runner_trust=event_args["runner_trust"],
               event_chain=[str(parent/"auth.json")],latest_digest=receipts.digest(json.loads((parent/"auth.json").read_bytes())))
    from closure_checks import local_agent
    local_agent(cmd,parent,prepared[0],event_args,signer)
    exercise(cmd,parent,field,signer)
    event_args.update(previous_event=str(parent/"auth.json"),site_event="Renewed",event_output=str(parent/"renewed.json"))
    sign(True)
    renewed=json.loads((parent/"renewed.json").read_bytes())["body"]
    assert renewed["completed"]==0 and renewed["expires"]>json.loads((parent/"auth.json").read_bytes())["body"]["expires"]
    event_args.update(site_key=str(parent/"runner"),previous_event=str(parent/"auth.json"),
                      completed=1,site_event="Running",event_output=str(parent/"running.json"))
    sign(True)
    packet=json.loads((parent/"running.json").read_bytes())
    assert packet["body"]["previous"]==receipts.digest(json.loads((parent/"auth.json").read_bytes()))
    event_args.update(previous_event=str(parent/"running.json"),site_event="Revoked",site_key=str(parent/"approval"),
                      event_output=str(parent/"revoked.json"))
    sign(True)
    import time
    observation=dict(captured=int(time.time()),demand=[3,12,64,256,0,0],workers=[0]*variables["worker_zone_count"],monthlyFen=10000,evidence="a"*64)
    source=parent/"observation.json"
    source.write_text(json.dumps(observation))
    usage=dict(usage_action="observe",usage_input=str(source),current_event=str(parent/"revoked.json"),
               runner_trust=str(parent/"runner.pem"),approval_trust=str(parent/"approval.pem"),
               site_key=str(parent/"runner"),usage_output=str(parent/"usage.json"))
    def record(ok=True):
        run=subprocess.run(cmd[:3]+["site-usage.yml","-e",json.dumps(usage)],capture_output=True,text=True)
        assert (run.returncode==0)==ok,run.stdout[-600:]
    record()
    usage.update(usage_action="release",previous_usage=usage["usage_output"],usage_output=str(parent/"release.json"))
    record(False)
    source.write_text(json.dumps(dict(observation,demand=[0]*6,monthlyFen=0)))
    record()
    usage.update(usage_action="approve",usage_input=usage["usage_output"],usage_output=str(parent/"approved.json"))
    record(False)
    usage.update(site_key=str(parent/"approval"))
    record()
    assert "approval" in json.loads(Path(usage["usage_output"]).read_bytes())
    latest=receipts.digest(json.loads((parent/"revoked.json").read_bytes()))
    (parent/"latest").write_text("")
    (parent/"audit").write_text(latest)
    release=json.loads((parent/"approved.json").read_bytes())
    ack=receipts.signed(signer,dict(format="aevp-release-ack/v1",subject=receipts.digest(request["scope"]),event=latest,
                                  release=receipts.digest(release),sequence=2))
    (parent/"ack").write_text(json.dumps(ack))
    drop=dict(field,field_action="release-hold",audit_anchor=str(parent/"audit"),previous_usage=str(parent/"usage.json"),
              portal_ack=str(parent/"ack"),current_grant=str(parent/"latest"),capacity_root=str(parent/"ledger"),
              latest_digest=latest,event_chain=field["event_chain"]+[str(parent/"running.json"),str(parent/"revoked.json")])
    import sqlite3
    with sqlite3.connect(parent/"ledger/field.sqlite") as db:
        db.execute("INSERT INTO leases VALUES(?,?,?,?)",(receipts.digest(request["scope"]),2,field["latest_digest"],"fixture"))
        db.execute("INSERT INTO job_bindings VALUES(?,?,?,?)",(receipts.digest(request["scope"]),2,"c"*64,"d"*64))
    for changes in ({},{"previous_usage":str(parent/"release.json")},{"portal_ack":str(parent/"usage.json")}):
        action=dict(drop,release_file=str(parent/"approved.json"),**changes)
        run=subprocess.run(cmd[:3]+["site-field.yml","-e",json.dumps(action)],capture_output=True,text=True)
        assert run.returncode
        if not changes:
            def close(mode,key,ok=True,proof="b"*64):
                inputs=dict(drop,field_action=mode,site_key=str(parent/key),close_evidence=proof,
                            close_draft=str(parent/"draft-close"),close_approval=str(parent/"review-close"))
                result=subprocess.run(cmd[:3]+["site-field.yml","-e",json.dumps(inputs)],capture_output=True,text=True)
                assert (result.returncode==0)==ok,result.stdout[-850:]
            close("reconcile-job","runner")
            close("approve-close","runner",False)
            close("approve-close","approval")
            close("close-job","",False,"a"*64)
            close("close-job","")
            close("close-job","")
            with sqlite3.connect(parent/"ledger/field.sqlite") as db:
                assert db.execute("SELECT count(*) FROM closures").fetchone()==(1,)
                assert db.execute("SELECT count(*) FROM holds WHERE released IS NULL").fetchone()==(1,)
    for name,ok in (("release.json",False),("approved.json",True),("approved.json",True)):
        action=dict(drop,release_file=str(parent/name))
        run=subprocess.run(cmd[:3]+["site-field.yml","-e",json.dumps(action)],capture_output=True,text=True)
        assert (run.returncode==0)==ok,run.stdout[-950:]
    event_args.update(site_key=str(parent/"runner"),previous_event=str(parent/"running.json"),site_event="Unknown",event_output=str(parent/"unknown.json"))
    (directory/"group_vars/all.yml").write_text("changed: true")
    sign(False)
    inventory.write_bytes(b"forged")
    assert subprocess.run(cmd,capture_output=True).returncode
print("PASS: receipt to both upstream inventories and per-site overlays, mutations denied")
