"""Assertions for the Ansible-only, disposable two-tenant takeover drill."""
import json
import os
from pathlib import Path
import shutil
import sys
import time
from threading import Thread
from urllib.request import build_opener, ProxyHandler, Request
from urllib.error import HTTPError

sys.path.insert(0,str(Path("backend").resolve()))
import server
import media_worker
import receipts
from ledger import connect

os.umask(0o077)
source = Path(sys.argv[2]).resolve()
assert source.parent == Path.cwd()/"artifacts" and source.name.startswith("media-regression-")
assert not os.getenv("AEVP_CONTAINER")
assert os.environ["PGHOST"].startswith("/tmp/aevp-")
for key in list(os.environ):
    if key.startswith("AEVP_") and key != "AEVP_PG_BIN":
        del os.environ[key]


def safe(db):
    assert not db.execute("""SELECT 1 FROM executions WHERE phase IN ('Queued','Running','Cancelling')
        UNION ALL SELECT 1 FROM site_runs WHERE released IS NULL
        UNION ALL SELECT 1 FROM media_batches WHERE phase IN ('Requested','Queued','Running','Cancelling')
        UNION ALL SELECT 1 FROM media_cleanup WHERE phase IN ('Requested','Approved')
        UNION ALL SELECT 1 FROM media_checks WHERE state IN ('Queued','Verifying','Committing')
        UNION ALL SELECT 1 FROM media_objects WHERE phase='Claimed' LIMIT 1""").fetchone()


def canary(stage):
    for database in server.DATABASES.values():
        with connect(database) as db:
            db.execute("INSERT INTO media_alerts(kind,detail) VALUES ('Drill',%s)", (stage,))
    (source/stage).write_text(str(time.monotonic_ns()))


def freeze():
    for account,database in server.DATABASES.items():
        workspace = server.Workspace(source,account,None)
        repo = workspace.repository
        repo.propose(repo.head(),3)
        repo.review(repo.head(),repo.view()["proposal"],True)
        with connect(database) as db:
            safe(db)
            # The two independent copies may be incomplete. Never silently adopt missing data.
            keys = [key for key, in db.execute("SELECT digest FROM media_objects WHERE store='PVC' AND phase='Ready'")]
        vault = source/"vault"/account
        vault.mkdir(parents=True)
        for name in ("preflight.key","preflight.pem"):
            shutil.copyfile(workspace.folder/name,vault/name)
        backup = vault/"sha256"
        backup.mkdir()
        for key in keys:
            path = source/"media"/account/"sha256"/key
            media_worker.verify_file(path,key,lambda:None)
            shutil.copyfile(path,backup/key)
        assert keys
        record = receipts.signed(workspace.signer,dict(tenant=account,head=repo.head(),objects=sorted(keys)))
        (vault/"proof").write_text(json.dumps(record))
    canary("checkpoint-time")
    print("PASS: froze both identities, Git heads and complete Ready PVC sets")


def verify():
    root = Path(sys.argv[3]).resolve()
    assert root == Path(os.environ["PGHOST"]).resolve() and root.name.startswith("aevp-recovery-")
    assert not (source/"data/postmaster.pid").exists() and not (root/"sessions.json").exists()
    import media_continuity as flow
    os.environ["AEVP_CONTINUITY"] = (source/"guard-config.json").read_text()
    with connect(server.DATABASES["south"]) as db:
        previous = db.execute("SELECT revision,stamp FROM media_feed").fetchone()
        packet = source/"external.json"
        assert flow.authenticate("south")[:2]==previous
        assert flow.feed(db,"south",True)[0]["state"]=="Blocked"
        assert db.execute("SELECT revision,stamp FROM media_feed").fetchone()==previous
        original = packet.read_bytes()
        packet.write_bytes((source/"latest.json").read_bytes())
        import media_service
        flow.media_checkpoint.patrol(db,"south",media_service.transition)
        restored = flow.feed(db,"south",True)[0]
        assert restored["state"]=="Verified" and restored["guard"]=="Matched" and restored["revision"]==6
    packet.write_bytes(original)
    del os.environ["AEVP_CONTINUITY"]
    heads = {}
    for account,database in server.DATABASES.items():
        with connect(database) as db:
            safe(db)
            keys = sorted(k for k, in db.execute("SELECT digest FROM media_objects WHERE store='PVC' AND phase='Ready'"))
            assert db.execute("SELECT detail FROM media_alerts WHERE kind='Drill'").fetchall()==[("checkpoint-time",)]
            # Old remote receipts and old file identities must not imply local availability.
            db.execute("UPDATE media_objects SET observed=now()-interval '2 hours' WHERE phase='Ready'")
            db.execute("UPDATE media_usage SET identity=NULL")
            db.execute("DELETE FROM media_capacity_sample")
        vault = source/"vault"/account
        workspace = server.Workspace(root,account,None)
        head = heads[account] = workspace.repository.head()
        proof = json.loads((vault/"proof").read_bytes())
        assert receipts.check_signature(workspace.signer.public_key(), proof) == dict(tenant=account,head=head,objects=keys)
        cache = root/"media"/account/"sha256"
        cache.mkdir(parents=True)
        for key in keys:
            shutil.copyfile(vault/"sha256"/key,cache/key)
            (cache/key).chmod(0o440)
            media_worker.verify_file(cache/key,key,lambda:None)
            assert media_worker.execute(account,root/"media",dict(store="PVC",digest=key,source=str(cache/key)),
                                        "takeover",refresh=True,audit=True) == "Reused"
    assert (root/"recovered-inventory").is_dir()
    previous = None
    switch_start = time.monotonic_ns()
    for restart in (False,True):
        portal = server.create(root,0)
        thread = Thread(target=portal.serve_forever,daemon=True)
        thread.start()
        sessions = json.loads((root/"sessions.json").read_text())
        def call(tenant,role="viewer",action="workspace",data=None,token=None,status=200):
            request = Request(portal.origin+"/api/v1/"+action,json.dumps(data).encode() if data is not None else None,
                              {"Authorization":"Bearer "+(token or sessions[tenant][role]),"Content-Type":"application/json"})
            try:
                response = build_opener(ProxyHandler({})).open(request,timeout=30)
            except HTTPError as error:
                response = error
            with response:
                assert response.status == status, (action,response.status)
                return json.load(response)
        try:
            if previous:
                call("north",token=previous,status=401)
            for tenant in heads:
                row = call(tenant)
                assert row["account"] == tenant and row["repository"]["head"] == heads[tenant]
                media = row["planning"]["mediaStorage"]
                assert media["stores"]["PVC"]["ready"] > 0
                assert bool(media["pool"]["service"]["handoff"]) == (tenant=="north")
                feed = media["pool"]["service"]["continuity"]["feed"]
                if tenant=="south":
                    assert feed["revision"]>0 and feed["state"]=="Blocked"
                else:
                    assert feed["revision"]==0 and feed["state"]=="Disabled"
            if restart:
                restarted = time.monotonic_ns()
            else:
                ready = time.monotonic_ns()
                data = dict(head=heads["north"],replicas=4)
                call("north","viewer","propose",data,status=403)
                proposal = call("north","engineer","propose",data)["repository"]["proposal"]
                assert proposal and not call("south")["repository"]["proposal"]
                approved = call("north","reviewer","approve",dict(head=heads["north"],proposal=proposal))
                assert approved["repository"]["head"] == proposal
                heads["north"] = proposal
                previous = sessions["north"]["viewer"]
                restart_start = time.monotonic_ns()
        finally:
            portal.shutdown()
            thread.join()
            portal.server_close()
    start = int((source/"outage").read_text())
    marker = int((source/"checkpoint-time").read_text())
    assert ready>start>marker
    metrics = json.loads((root/"full.json").read_text())
    metrics.update(synthetic=True,lostCanaries=2,
                   switchSeconds=round((ready-switch_start)/1e9,4),restartSeconds=round((restarted-restart_start)/1e9,4),
                   rpoSeconds=round((start-marker)/1e9,3))
    metrics["rebuildSeconds"] = round((ready-int((source/"round-start").read_text()))/1e9,4)
    metrics["rtoSeconds"] = round((ready-start)/1e9,3) if sys.argv[4]=="1" else None
    (source/("round-"+sys.argv[4]+".json")).write_text(json.dumps(metrics))
    print(json.dumps(metrics))
    print("PASS: source fenced, dual PG, stale signed feed refused, signed identities, PVC rehash, Portal roles, Git review, restart and session rotation")


if sys.argv[1] == "freeze":
    freeze()
elif sys.argv[1]=="outage":
    canary("outage")
else:
    assert sys.argv[1] == "verify"
    verify()
