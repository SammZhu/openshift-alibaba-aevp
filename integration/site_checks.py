"""Project-local signed event chains. No real site keys, operations or remote APIs."""
import json
import os
from pathlib import Path
import tempfile
import time
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from handoff import scope
import handoff
import install_transport
from receipts import digest, signed


def exercise_site(space,page,login,request,body,private_body):
    approval,runner = Ed25519PrivateKey.generate(),Ed25519PrivateKey.generate()
    wanted = scope(body,body["handoff"][0])
    now = int(time.time())
    previous = None

    def setup(index,root):
        target=body["handoff"][index]
        site=dict(base_domain="example.net",region=target["variables"]["region"],zones=["zone-a","zone-b","zone-c"],
                  oss_bucket="example-iso",aliyun_profile="site",control_plane_type="ecs.g7.xlarge")
        if target["domain"]=="apsara":
            site.update(region="private-site",existing_vpc_id="vpc-helper",existing_vswitch_id="vsw-mirror",apsara_image_id="m-example",mirror_instance_type="ecs.g7.xlarge",
                        apsara_oss_endpoint="oss.example.net")
        site["profile"]=dict(owner="tenant1")
        if target["domain"]=="apsara":
            services=["ROS","ECS","VPC","RAM","CLOUDDNS"]
            if target["variables"]["ccm_enabled"]:
                services.append("SLB")
            if target["variables"]["csi_nas_enabled"]:
                services.append("NAS")
            site["profile"].update(organization="org1",group="group1",endpoints={k:k.lower()+".example.net" for k in services})
        values=handoff.render(target,site)
        folder=root/digest(wanted)
        (folder/"group_vars").mkdir(parents=True)
        (folder/"inventory.yml").write_bytes(b"fixture")
        config=digest([wanted,handoff.INVENTORY,values])
        (folder/"group_vars/all.yml").write_text(json.dumps(values))
        (folder/"request.json").write_text(json.dumps(dict(scope=wanted,config=config,live=False,verdict="NOT_TESTED",
                                                            playbooks=target["playbooks"],source=target["source"])))
        return config

    def wait(index,expected):
        for _ in range(160):
            p=request()["planning"]
            run=p["site"]["targets"][index].get("run")
            if run and run["state"] not in ("Running","Queued"):
                assert run["state"]==expected,run
                return run
            time.sleep(.25)
        raise AssertionError("site worker did not stop")

    def packet(state,n,**changes):
        data = dict(format="aevp-site/v1",scope=wanted,state=state,completed=n,issued=now,expires=now+600,
                    config=config,evidence="b"*64,sequence=previous["body"]["sequence"]+1 if previous else 1,
                    previous=digest(previous) if previous else None)
        data.update(changes)
        return signed(approval if state in ("Authorized","Renewed","Revoked") else runner,data)

    def add(state,n,**kwargs):
        nonlocal previous
        approve = state in ("Authorized","Renewed","Revoked")
        event=packet(state,n,**kwargs)
        result=request("site-authorization" if approve else "site-progress","reviewer" if approve else "engineer",event)
        previous=event
        assert result["planning"]["site"]["targets"][0]["state"]==state
        assert result["planning"]["reserved"]["active"]==0

    import hashlib
    with tempfile.TemporaryDirectory() as directory,patch.dict(os.environ),patch.object(
            handoff,"INVENTORY",hashlib.sha256(b"fixture").hexdigest()):
        root=Path(directory).resolve()
        os.environ["AEVP_SITE_REVIEWS"]=str(root)
        # Stage a synthetic target without modifying the real deployment receipt.
        config=setup(0,root)
        token=packet("Authorized",0)
        request("site-authorization","engineer",token,403)
        request("site-authorization","reviewer",token,409)
        for role,key in (("APPROVAL",approval),("RUNNER",runner)):
            path=Path(directory).resolve()/role
            path.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
            os.environ["AEVP_SITE_"+role+"_TRUST"]=str(path)
        request("site-authorization","reviewer",token,409,account="south")
        request("site-authorization","reviewer",signed(runner,token["body"]),409)
        request("site-authorization","reviewer",packet("Authorized",0,issued=now-100,expires=now-5),409)
        add("Authorized",0)
        assert request()["planning"]["site"]["targets"][0]["latestDigest"]==digest(previous)
        request("site-authorization","reviewer",token,409)
        for bad in (packet("Running",2),packet("Running",1,config="b"*64),packet("Running",1,previous=None),
                    packet("Running",1,scope=dict(wanted,name="other"))):
            request("site-progress","engineer",bad,409)
        preview=request(role="engineer")["planning"]["site"]["targets"][0]["preview"]
        launch=dict(execution=wanted["execution"],attempt=wanted["attempt"],name=wanted["name"],preview=preview)
        request("site-check-start","reviewer",launch,403)
        request("site-check-start","engineer",dict(launch,live=True),400)
        request("site-check-start","engineer",dict(launch,preview="0"*64),409)
        original=(root/digest(wanted)/"inventory.yml")
        original.write_bytes(b"changed")
        request("site-check-start","engineer",launch,409)
        original.write_bytes(b"fixture")
        login("engineer")
        page.locator('[data-deploy=site]').click()
        page.locator('[data-deploy=intake]').first.click()
        with page.expect_download() as download:
            page.locator('[data-deploy=ticket]').click()
        ticket=json.loads(download.value.path().read_bytes())
        assert ticket["subject"]==digest(wanted) and ticket["grant"]==digest(previous)
        from task_graph import compile_nodes
        target=body["handoff"][0]
        estimate=target["estimateFen"]
        price=dict(estimateFen=estimate,steadyFen=estimate,peakHourlyFen=1,smokeGiB=60*int(target['diskTest']),monthlyFen=estimate+720,deltaFen=720,expires=now+500,
                   tasks=digest(compile_nodes(target)),capacity="c"*64,version=2,verdict="NOT_TESTED",
                   demand=dict(ecs=7,cpu=28,GiB=112,diskGiB=1340,lb=2,snapshot=1,nasGiB=20*int(target["diskTest"] and target["variables"]["csi_nas_enabled"])))
        price["demand"].update({k:target["footprint"][k] for k in ("ecs","diskGiB","lb","snapshot","nasGiB")})
        report=dict(ticket=ticket,pricing=price,issued=now,expires=now+500,seal="a"*64,inventory="f"*64,flow=None,
                    stages=list(range(6)),count=4,verdict="NOT_TESTED")
        observation=signed(runner,report)
        request("site-agent","reviewer",observation,403)
        request("site-agent","engineer",observation,409,account="south")
        for bad in (dict(pricing=dict(price,deltaFen=10)),dict(pricing=dict(price,tasks="b"*64)),dict(stages=[0]),dict(expires=now-1),dict(ticket=dict(ticket,live=True))):
            request("site-agent","engineer",signed(runner,dict(report,**bad)),409)
        for title in ("库存对账","Local 隔离","回传与归档"):
            page.locator('[data-deploy=intakeNext]').click()
            assert title in page.locator(".intake h3").inner_text()
        page.locator("#agentFile").set_input_files(dict(name="agent.json",mimeType="application/json",buffer=json.dumps(observation).encode()))
        with page.expect_response("**/site-agent") as response:
            page.locator('[data-deploy=agentImport]').click()
        assert response.value.ok
        page.get_by_text("已核验代理签名",exact=False).first.wait_for()
        page.get_by_text("现场复算 · 库存 v2",exact=False).first.wait_for()
        page.get_by_text("临时 Worker +1",exact=False).first.wait_for()
        request("site-agent","engineer",observation,409)
        page.locator(".dispatchCheck summary").first.click()
        with page.expect_response("**/site-check-start") as response:
            page.locator('[data-deploy=verifySite]').first.click()
        assert response.value.ok
        request("site-check-start","engineer",launch,409)
        run=wait(0,"Passed")
        assert run["completed"]==6 and len(run["logs"])==19 and run["logs"][-1]["status"]=="Passed" and not run["heldFen"]
        page.locator('#console[aria-busy="false"]').wait_for()
        page.locator("#logout").click()
        add("Running",1,evidence=digest(1))
        assert "agent" not in request()["planning"]["site"]["targets"][0]
        request("site-agent","engineer",observation,409)
        request("site-authorization","reviewer",packet("Renewed",2,expires=now+900),409)
        add("Renewed",1,issued=int(time.time()),expires=now+900)
        now=previous["body"]["issued"]
        assert "preview" not in request()["planning"]["site"]["targets"][0]
        add("Unknown",1,expires=previous["body"]["expires"])
        request("site-progress","engineer",packet("Running",2),409)
        request("site-authorization","reviewer",packet("Authorized",1),409)
        add("Reconciled",1,expires=previous["body"]["expires"])
        add("Authorized",1)
        add("Failed",1)
        add("Reconciled",1)
        add("Authorized",1)
        login("engineer")
        page.locator('[data-deploy=site]').click()
        event=packet("Running",2,evidence=digest(2))
        page.locator("#siteFile").set_input_files(dict(name="progress.json",mimeType="application/json",buffer=json.dumps(event).encode()))
        with page.expect_response("**/site-progress") as response:
            page.locator('[data-deploy=siteImport]').click()
        assert response.value.ok
        previous=event
        page.locator('#console[aria-busy="false"]').wait_for()
        first=page.locator(".fieldBaseline").first
        first.locator("summary").click()
        assert "NOT_TESTED" in first.inner_text() and "CSI" in first.inner_text()
        assert page.locator(".siteTarget").first.locator(".done").count()==2
        page.locator("#logout").click()
        for n in range(3,6):
            add("Running",n,evidence=digest(n))
        from field_review import CHECKS
        checks={k:digest(k) for k in CHECKS if k!="dual-sign-release"}
        proof=signed(runner,dict(format="aevp-checkpoints/v1",subject=digest(wanted),config=config,
                     grant=digest(previous),tasks=digest(compile_nodes(target)),seal=report["seal"],boundaries=[digest(i) for i in range(1,7)],
                     jobs=sum(n["kind"]=="job" for n in compile_nodes(target)),cluster=digest("cluster"),serviceAccount=digest("sa"),
                     workers=[digest(i) for i in range(target["variables"]["worker_zone_count"]*target["variables"]["replicas_per_zone"])],
                     components={k:"sha256:"+digest(k) for k in ("capa","csi","ccm")},authority=digest("auditor"),
                     installation=digest("installation"),issued=now,verdict="NOT_TESTED"))
        add("Completed",6,evidence=digest([proof,checks]))
        request("site-progress","engineer",packet("Running",6),409)
        usage=dict(format="aevp-usage/v1",scope=wanted,event=digest(previous),captured=now,
                   monthlyFen=100,demand=[1,2,4,50,0,0],workers=[0]*body["handoff"][0]["variables"]["worker_zone_count"],
                   sequence=1,previous=None,evidence="a"*64,released=False)
        observed=signed(runner,usage)
        request("site-usage","engineer",observed)
        release=dict(usage,previous=digest(observed),sequence=2,monthlyFen=0,demand=[0]*6,released=True)
        cleared=dict(signed(runner,release),approval=signed(approval,release)["signature"])
        request("site-release","reviewer",cleared)
        checks["dual-sign-release"]=digest(cleared)
        evidence=dict(format="aevp-review/v2",proof=proof,subject=digest(wanted),event=digest(previous),usage=digest(cleared),
                      config=config,checks=checks,issued=now,mode="EvidenceOnly")
        report=dict(signed(runner,evidence),approval=signed(approval,evidence)["signature"])
        request("site-review","engineer",report,403)
        bad=dict(evidence,proof=signed(runner,dict(proof["body"],jobs=0)))
        request("site-review","reviewer",dict(signed(runner,bad),approval=signed(approval,bad)["signature"]),409)
        request("site-review","reviewer",dict(report,approval=report["signature"]),409)
        request("site-review","reviewer",report,409,account="south")
        login("reviewer")
        page.locator("nav [data-tab=planning]").click()
        page.get_by_text("现场授权与双签验收",exact=True).click()
        page.locator("#siteFile").set_input_files(dict(name="review.json",mimeType="application/json",buffer=json.dumps(report).encode()))
        with page.expect_response("**/site-review") as response:
            page.locator('[data-deploy=siteReview]').click()
        assert response.value.ok
        page.locator('#console[aria-busy="false"]').wait_for()
        closed=page.locator('details:not([open]) > summary').filter(has_text="现场授权与双签验收")
        if closed.count():
            closed.click()
        page.get_by_text("已复核 9 项双签证据",exact=False).first.wait_for()
        page.locator("#logout").click()
        request("site-review","reviewer",report,409)
        body=private_body
        wanted=scope(body,body["handoff"][0])
        previous=None
        config=setup(0,root)
        add_second=packet("Authorized",0)
        request("site-authorization","reviewer",add_second)
        previous=add_second
        second=request(role="engineer")["planning"]["site"]["targets"][1]
        launch.update(execution=wanted["execution"],attempt=wanted["attempt"],name=wanted["name"],preview=second["preview"])
        # A complete AAP rehearsal does not advance the independent field chain.
        original_call=install_transport.LabController.call
        posted=[]
        def lose_response(client,path,body=None):
            result=original_call(client,path,body)
            if path.endswith("launch/"):
                posted.append(path)
                if len(posted)==1:
                    raise ConnectionResetError()
            return result
        with patch.object(install_transport.LabController,"call",lose_response):
            request("site-check-start","engineer",launch)
            passed=wait(1,"Passed")
        assert len(posted)==6 and any(e["status"]=="Recovered" for e in passed["logs"])
        jobs=[e["remote"] for e in passed["logs"] if e["status"]=="Accepted"]
        assert len(set(jobs))==6 and all(jobs)
        for state in ("Unknown","Reconciled","Authorized"):
            previous=packet(state,0)
            approval_event=state=="Authorized"
            result=request("site-authorization" if approval_event else "site-progress",
                           "reviewer" if approval_event else "engineer",previous)
        launch.update(preview=request(role="engineer")["planning"]["site"]["targets"][1]["preview"])
        with patch.object(install_transport.LabController,"call",side_effect=TimeoutError()):
            request("site-check-start","engineer",launch)
            assert wait(1,"Unknown")["heldFen"]>0
        assert request()["planning"]["reserved"]["active"]==1
        request("site-check-start","engineer",launch,409)
        previous=packet("Revoked",0)
        request("site-authorization","reviewer",previous)
        usage=dict(format="aevp-usage/v1",scope=wanted,event=digest(previous),captured=now,
                   monthlyFen=9900000,demand=[4,16,64,500,1,0],workers=[1]*body["handoff"][0]["variables"]["worker_zone_count"],
                   sequence=1,previous=None,evidence="a"*64,released=False)
        usage["meter"]=dict(domain="apsara",cycle=time.strftime("%Y-%m",time.gmtime(now)),resources=6,pages=3)
        request("site-usage","engineer",signed(runner,dict(usage,meter=dict(usage["meter"],domain="public"))),409)
        request("site-usage","engineer",signed(runner,dict(usage,meter=dict(usage["meter"],source="AlibabaSDK"))),409)
        usage["meter"].update(source="ApsaraRPC",pages=7)
        observed=signed(runner,usage)
        request("site-usage","engineer",signed(approval,usage),409)
        response=request("site-usage","engineer",observed)
        assert response["planning"]["reserved"]["monthlyFen"]==9900000
        login("engineer")
        page.locator('[data-deploy=site]').click()
        page.get_by_text("ApsaraRPC · apsara",exact=False).first.wait_for(timeout=4000)
        page.locator("#logout").click()
        from ledger import connect
        from receipts import history
        with connect(space.database) as db:
            assert history(db,limit=0)[0]["receipt"]["execution"]==wanted["execution"]
        request("site-usage","engineer",observed,409)
        release=dict(usage,monthlyFen=0,demand=[0]*6,workers=[0]*len(usage["workers"]),sequence=2,
                     previous=digest(observed),released=True)
        del release["meter"]
        record=signed(runner,release)
        request("site-release","reviewer",record,409)
        record["approval"]=signed(approval,release)["signature"]
        request("site-release","reviewer",record)
        assert request()["planning"]["reserved"]["active"]==0
        terminal=request()["planning"]["site"]["targets"][1]
        assert terminal["state"]=="Revoked"
        from receipts import check_signature
        assert check_signature(space.signer.public_key(),terminal["usage"]["ack"])["release"]==digest(record)
        # Test crash recovery and stop ownership in a rolled-back transaction.
        import site_control
        with connect(space.database) as db:
            ident=passed["id"]
            db.execute("UPDATE site_runs SET state='Running',released=NULL,claim='test' WHERE id=%s",(ident,))
            assert history(db,limit=0)[0]["receipt"]["execution"]==wanted["execution"]
            site_control.recover(db)
            assert db.execute("SELECT state,claim,released FROM site_runs WHERE id=%s",(ident,)).fetchone()==("Unknown",None,None)
            db.execute("UPDATE site_runs SET state='Queued' WHERE id=%s",(ident,))
            site_control.stop(db,dict(id=ident),body["actor"])
            assert db.execute("SELECT state,released FROM site_runs WHERE id=%s",(ident,)).fetchone()==("Stopped",None)
            db.rollback()
    print("PASS: independent site roles, sequence, progress, recovery, terminal states and browser import")
