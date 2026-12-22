"""Offline proof of feed fencing, durable notifications, and real PG process contention."""
import hashlib
import json
import multiprocessing
import os
from pathlib import Path
import sys
import subprocess
import time
from types import SimpleNamespace
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0,str(Path("backend").resolve()))
import media_worker
from ledger import connect
import media_continuity as flow
import media_service as service
import media_store
import media_pool
import releases as r

lab = Path(sys.argv[1]).resolve()
assert lab.name.startswith("media-regression-")
space = SimpleNamespace(account="south",database="aevp_b2",lab=lab)
os.environ["AEVP_MEDIA_POOL"] = str(lab/"pool.json")


def contention(barrier, results):
    with connect(space.database) as db:
        barrier.wait(30)
        won = db.execute("SELECT pg_try_advisory_xact_lock(%s)", (service.LOCK,)).fetchone()[0]
        barrier.wait(30)
        results.put(won)
    with connect(space.database) as db:
        for _ in range(50):
            media_pool.record(db,lab/("d"*64),False)


def scale():
    n = 25000
    with connect(space.database) as db, db.transaction(force_rollback=True):
        start = time.monotonic()
        db.execute("""INSERT INTO media_objects(store,digest,phase,generation,size_bytes,observed)
            SELECT 'PVC',lpad(to_hex(i),64,'0'),'Ready',1,100,now() FROM generate_series(1,%s) i""",(n,))
        db.execute("""INSERT INTO media_usage(digest,hits,reused_bytes)
            SELECT lpad(to_hex(i),64,'0'),1,100 FROM generate_series(1,%s) i""",(n,))
        seed = time.monotonic()-start
        graph = {f"{i:064x}":(100,"media/object") for i in range(n-999,n+2)}
        start = time.monotonic()
        assert media_store.estimate(db,graph,0)["missing"] == 1
        assert media_store.snapshot(db)["stores"]["PVC"]["ready"] >= n
        assert media_pool.snapshot(db,space,None)["hits"] >= n
        elapsed = time.monotonic()-start
    key = lab/("d"*64)
    key.write_bytes(b"hot")
    ctx = multiprocessing.get_context("spawn")
    barrier,results = ctx.Barrier(4),ctx.Queue()
    with connect(space.database) as db:
        before, = db.execute("SELECT hits FROM media_totals").fetchone()
    children = [ctx.Process(target=contention,args=(barrier,results)) for _ in range(4)]
    for child in children:
        child.start()
    for child in children:
        child.join(50)
        assert child.exitcode == 0
    assert sum(results.get(timeout=5) for _ in children) == 1
    with connect(space.database) as db:
        totals = db.execute("SELECT hits,fills,saved FROM media_totals").fetchone()
        assert totals[0] == before+200
        assert totals == db.execute("SELECT sum(hits),sum(fills),sum(reused_bytes) FROM media_usage").fetchone()
    evidence = dict(synthetic=True,objects=n,graph=len(graph),seedSeconds=round(seed,4),
                    readSeconds=round(elapsed,4),processes=4,leaders=1,committedHits=200)
    (lab.parent/"media-benchmark.json").write_bytes(r.encode(evidence))
    print(json.dumps(evidence))


def exercise():
    key = Ed25519PrivateKey.generate()
    trust = lab/"signer.pem"
    trust.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,
                                                   serialization.PublicFormat.SubjectPublicKeyInfo))
    packet = lab/"external.json"
    output = lab/"spool"/"south"/"oncall"
    feed = dict(trust=str(trust),path=str(packet),clusters=["public/a","apsara/b"])
    os.environ["AEVP_CONTINUITY"] = json.dumps({"south":dict(feed=feed,subscriptions={"oncall":["Feed","Recovery"]},
                                                           spool=str(lab/"spool"))})
    import media_checkpoint
    witness = Ed25519PrivateKey.generate()
    checkpoint = lab/"independent"
    checkpoint.mkdir(mode=0o700)
    signer,public = lab/"witness.key",lab/"witness.pem"
    signer.write_bytes(witness.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,
                                             serialization.NoEncryption()))
    signer.chmod(0o600)
    public.write_bytes(witness.public_key().public_bytes(serialization.Encoding.PEM,
                                                        serialization.PublicFormat.SubjectPublicKeyInfo))
    conf = json.loads(os.environ["AEVP_CONTINUITY"])
    conf["south"]["checkpoint"] = dict(directory=str(checkpoint),trust=str(public))
    os.environ["AEVP_CONTINUITY"] = json.dumps(conf)
    def approve(revision):
        media_checkpoint.advance("south",signer,revision,hashlib.sha256(packet.read_bytes()).hexdigest())
    flow.validate()
    data = b"reserved external media"
    digest = hashlib.sha256(data).hexdigest()
    target = lab/"media"/"south"/"sha256"/digest
    target.write_bytes(data)
    target.chmod(0o440)
    cfg = media_pool.policy()
    with connect(space.database) as db:
        db.execute("""INSERT INTO media_objects(store,digest,phase,generation,size_bytes,observed)
            VALUES ('PVC',%s,'Ready',1,%s,now())""",(digest,len(data)))
        media_pool.record(db,target,True)
        db.execute("UPDATE media_usage SET touched=now()-interval '4000 days' WHERE digest=%s",(digest,))
        assert media_pool.preview(db,space,cfg)["blocked"]
    now = int(time.time())
    one = dict(maintenance=dict(version="4.20.5",digests=["a"*64]),
               rollback=dict(version="4.20.4",digests=[digest]))
    def sign(**change):
        body = dict(format="aevp-clusters/v1",tenant="south",revision=2,issued=now,expires=now+1800,
                    clusters={name:one for name in feed["clusters"]})
        body.update(change)
        packet.write_bytes(r.encode(dict(body=body,signature=key.sign(r.encode(body)).hex())))
    def cycle():
        assert service.cycle(space,"local",True)
        with connect(space.database) as db:
            return flow.status(db)
    source, private = lab/"collected.json",lab/"producer.key"
    source.write_bytes(r.encode({name:one for name in feed["clusters"]}))
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                          serialization.NoEncryption()))
    private.chmod(0o600)
    args = dict(media_continuity=json.loads(os.environ["AEVP_CONTINUITY"]),media_tenant="south",
                cluster_source=str(source),cluster_signer=str(private),cluster_revision=2)
    cli = Path(sys.executable).with_name("ansible-playbook")
    for expected in (True,False):
        result = subprocess.run([cli,"-i","localhost,","media-dependencies.yml","-e",json.dumps(args)],
                                env=dict(os.environ,LC_ALL="C.UTF-8"),capture_output=True,timeout=45)
        assert (result.returncode==0) == expected, result.stdout[-600:]
    private.unlink()
    approve(2)
    with patch.dict(os.environ,AEVP_CONTINUITY=json.dumps({"south":{"feed":feed}})), connect(space.database) as db, db.transaction(force_rollback=True):
        assert flow.feed(db,"south",True)[0]["guard"]=="Disabled"
        assert media_pool.preview(db,space,cfg)["blocked"]
    # Establish a normal baseline before registering the subscription.
    with patch.dict(os.environ,AEVP_CONTINUITY="{}"), connect(space.database) as db:
        service.sample(db,space)
    initial = cycle()
    assert initial["retry"] == 1 and initial["feed"]["state"] == "Verified"
    output.mkdir(parents=True,mode=0o700)
    with connect(space.database) as db:
        db.execute("UPDATE media_outbox SET due=now()")
    # Crash after publishing a file but before the transaction commits.
    with connect(space.database) as db, db.transaction(force_rollback=True):
        flow.deliver(db,"south")
    assert cycle()["sent"] == 1 and len(list(output.iterdir())) == 1
    with connect(space.database) as db:
        assert (digest,2) in service.dependencies(db)
        assert media_pool.preview(db,space,cfg)["item"].get("digest") != digest
    for changes in (dict(revision=1),dict(issued=now-40,expires=now-1),dict(tenant="north"),
                    dict(clusters={"public/a":one}),dict(expires=now+1600)):
        sign(**changes)
        assert cycle()["feed"]["state"] == "Blocked"
    packet.write_bytes(packet.read_bytes().replace(b"4.20.4",b"4.20.3"))
    assert cycle()["feed"]["state"] == "Blocked"
    with patch.dict(os.environ,AEVP_CONTINUITY="{}"), connect(space.database) as db:
        assert media_pool.preview(db,space,cfg)["blocked"] and (digest,2) in service.dependencies(db)
    sign(revision=3)
    assert cycle()["feed"]["guard"]=="Missing"
    approve(3)
    cycle()
    assert cycle()["pending"] == 0
    messages = sorted([json.loads(p.read_bytes()) for p in output.iterdir()],key=lambda x:x["id"])
    assert [m["detail"] for m in messages] == ["Verified","Blocked","Verified","FeedRestored"]
    with connect(space.database) as db:
        service.transition(db,"Water","Critical","Normal")
        service.transition(db,"Water","Normal","Normal")
        service.transition(db,"Water","Normal","Normal")
    with connect(space.database) as db:
        flow.deliver(db,"south")
    assert [json.loads(p.read_bytes())["detail"] for p in output.iterdir()].count("WaterRestored")==1
    # Revoke an approved candidate by publishing a new maintenance reference.
    trial = b"fresh maintenance dependency"
    key2 = hashlib.sha256(trial).hexdigest()
    victim = target.with_name(key2)
    victim.write_bytes(trial)
    victim.chmod(0o440)
    with connect(space.database) as db:
        db.execute("""INSERT INTO media_objects(store,digest,phase,generation,size_bytes,observed)
            VALUES ('PVC',%s,'Ready',1,%s,now())""",(key2,len(trial)))
        media_pool.record(db,victim,True)
        db.execute("UPDATE media_usage SET touched=now()-interval '4001 days' WHERE digest=%s",(key2,))
        item = media_pool.preview(db,space,cfg)["item"]
        assert item["digest"]==key2
        media_pool.handle(db,space,"request-storage",dict(revision=item["revision"]),"alice")
        job, = db.execute("SELECT id FROM media_cleanup WHERE phase='Requested'").fetchone()
        media_pool.handle(db,space,"approve-storage",dict(id=job),"bob")
        db.execute("UPDATE media_cleanup SET eligible=now()-interval '1 second' WHERE id=%s",(job,))
        media_pool.handle(db,space,"release-storage",dict(id=job),"alice")
    # A one-hour signature renewal must not reset the default 24-hour grace.
    sign(revision=4)
    approve(4)
    with connect(space.database) as db:
        assert media_pool.preview(db,space,cfg)["blocked"]
        assert flow.feed(db,"south",True)[0]["state"]=="Blocked"
        media_checkpoint.patrol(db,"south",service.transition)
        assert flow.feed(db,"south",True)[0]["state"]=="Verified"
        assert media_pool.preview(db,space,cfg)["item"]==item
    one["maintenance"]["digests"].append(key2)
    sign(revision=5)
    approve(5)
    historical = packet.read_bytes()
    cycle()
    with connect(space.database) as db:
        assert (key2,1) in service.dependencies(db)
        assert db.execute("SELECT state FROM media_checks WHERE id=%s",(job,)).fetchone()==("Failed",)
        assert victim.read_bytes()==trial
    assert all(m["tenant"]=="south" and "path" not in m for m in messages)
    with connect("aevp_a1") as db:
        assert not flow.status(db)["sent"] and flow.status(db)["feed"]["state"] == "Disabled"
    # Keep an older, still correctly signed snapshot and its backup for the takeover drill.
    def witness(action,revision=6,success=True,digest="",target="recovered"):
        opts = dict(media_continuity=conf,media_tenant="south",cluster_revision=revision,
                    witness_action=action,witness_copy=str(lab/"offsite"),witness_digest=digest,
                    witness_restore=str(lab/target))
        result = subprocess.run([cli,"-i","localhost,","media-witness.yml","-e",json.dumps(opts)],
                                env=dict(os.environ,LC_ALL="C.UTF-8"),capture_output=True,timeout=45)
        assert (result.returncode==0)==success,result.stdout[-900:]
    sign(revision=6)
    approve(6)
    witness("archive")
    witness("archive",success=False)
    witness("inspect")
    witness("inspect",7,False)
    remote = dict(conf["south"]["checkpoint"],directory=str(lab/"offsite"))
    seal = media_checkpoint.snapshot("south",remote)["sha256"]
    os.environ["AEVP_CONTINUITY"] = json.dumps(dict(south=dict(feed=feed,checkpoint=conf["south"]["checkpoint"],
                                                              offsite=str(lab/"offsite"))))
    oldest = min((lab/"offsite").iterdir())
    good = oldest.read_bytes()
    oldest.write_bytes(b"broken")
    witness("inspect",success=False)
    oldest.write_bytes(good)
    checkpoint.rename(lab/"failed-drive")
    with connect(space.database) as db:
        assert flow.feed(db,"south",True)[0]["state"]=="Blocked"
    witness("recover",success=False,digest="0"*64)
    witness("recover",digest=seal)
    conf["south"]["checkpoint"]["directory"]=str(lab/"recovered")
    guard = dict(south=dict(feed=feed,checkpoint=conf["south"]["checkpoint"],offsite=str(lab/"offsite"),historyDigest=seal))
    (lab/"guard-config.json").write_bytes(r.encode(guard))
    with patch.dict(os.environ,AEVP_CONTINUITY=json.dumps(guard)), connect(space.database) as db, db.transaction(force_rollback=True):
        def patrol():
            media_checkpoint.patrol(db,"south",service.transition)
            return flow.status(db)["patrol"]["state"]
        assert patrol()=="Healthy"
        assert flow.feed(db,"south",True)[0]["guard"]=="Matched"
        db.execute("UPDATE media_patrol SET inspected=now()-interval '121 seconds'")
        assert flow.status(db)["patrol"]["state"]=="Stale"
        assert flow.feed(db,"south",True)[0]["state"]=="Blocked"
        oldest.write_bytes(b"invalid")
        assert patrol()==patrol()=="ReplicaFault"
        assert flow.feed(db,"south",True)[0]["state"]=="Blocked"
        oldest.write_bytes(good)
        assert patrol()=="Healthy"
        assert db.execute("SELECT count(*) FROM media_alerts WHERE detail='CheckpointRestored'").fetchone()==(1,)
        with patch.dict(os.environ,AEVP_CONTINUITY=json.dumps(dict(south=dict(guard["south"],historyDigest="0"*64)))):
            assert patrol()=="HistoryFault"
        assert patrol()=="Healthy"
        newest = max((lab/"offsite").iterdir())
        newest.rename(lab/"missing")
        assert flow.feed(db,"south",True)[0]["state"]=="Blocked"
        (lab/"missing").rename(newest)
    packet.rename(lab/"latest.json")
    packet.write_bytes(historical)
    signer.unlink()
    print("PASS: signed full inventory, retained pins, replay refusal, ordered retries and recovery")


if __name__ == "__main__":
    scale()
    exercise()
    from media_gateway_contract import exercise as gateway
    gateway(lab)
