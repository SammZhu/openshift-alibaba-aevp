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
from receipts import digest, signed


def exercise_site(space,page,login,request,body):
    approval,runner = Ed25519PrivateKey.generate(),Ed25519PrivateKey.generate()
    wanted = scope(body,body["handoff"][0])
    now = int(time.time())
    previous = None

    def packet(state,n,**changes):
        data = dict(format="aevp-site/v1",scope=wanted,state=state,completed=n,issued=now,expires=now+600,
                    config="a"*64,evidence="b"*64,sequence=previous["body"]["sequence"]+1 if previous else 1,
                    previous=digest(previous) if previous else None)
        data.update(changes)
        return signed(approval if state in ("Authorized","Revoked") else runner,data)

    def add(state,n):
        nonlocal previous
        approve = state in ("Authorized","Revoked")
        event=packet(state,n)
        result=request("site-authorization" if approve else "site-progress","reviewer" if approve else "engineer",event)
        previous=event
        assert result["planning"]["site"]["targets"][0]["state"]==state
        assert result["planning"]["reserved"]["active"]==0

    with tempfile.TemporaryDirectory() as directory,patch.dict(os.environ):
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
        add("Running",1)
        add("Unknown",1)
        request("site-progress","engineer",packet("Running",2),409)
        request("site-authorization","reviewer",packet("Authorized",1),409)
        add("Reconciled",1)
        add("Authorized",1)
        add("Failed",1)
        add("Reconciled",1)
        add("Authorized",1)
        login("engineer")
        page.locator('[data-deploy=site]').click()
        event=packet("Running",2)
        page.locator("#siteFile").set_input_files(dict(name="progress.json",mimeType="application/json",buffer=json.dumps(event).encode()))
        with page.expect_response("**/site-progress") as response:
            page.locator('[data-deploy=siteImport]').click()
        assert response.value.ok
        previous=event
        page.wait_for_function("!busy")
        assert page.locator(".siteTarget").first.locator(".done").count()==2
        page.locator("#logout").click()
        for n in range(3,6):
            add("Running",n)
        add("Completed",6)
        request("site-progress","engineer",packet("Running",6),409)
        wanted=scope(body,body["handoff"][1])
        previous=None
        add_second=packet("Authorized",0)
        request("site-authorization","reviewer",add_second)
        previous=add_second
        request("site-authorization","reviewer",packet("Revoked",0))
        assert request()["planning"]["site"]["targets"][1]["state"]=="Revoked"
    print("PASS: independent site roles, sequence, progress, recovery, terminal states and browser import")
