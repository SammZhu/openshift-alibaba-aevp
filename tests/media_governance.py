"""Two real, disposable tenant databases and private files. No registry or customer PVC."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from threading import Barrier
from types import SimpleNamespace

sys.path.insert(0, str(Path("backend").resolve()))
import media_worker as worker
import media_pool as pool
import media_batch as batch
from ledger import connect
from repository import Conflict

lab = Path(sys.argv[1]).resolve()
assert lab.name.startswith("media-regression-")
root = lab/"media"
north, south = [SimpleNamespace(account=k, database=v, lab=lab) for k,v in worker.DATABASES.items()]
cache = root/"south"/"sha256"


def deny(fn, *args):
    try:
        fn(*args)
    except (Conflict, ValueError, OSError):
        return
    raise AssertionError("unsafe operation accepted")


def state(space=south):
    with connect(space.database) as db:
        return pool.snapshot(db, space, "alice")


def act(action, data, actor="alice", space=south):
    with pool.transaction(space) as db:
        pool.handle(db, space, action+"-storage", data, actor)


def seed(data):
    key = sha256(data).hexdigest()
    path = lab/key
    path.write_bytes(data)
    spec = dict(store="PVC", digest=key, source=str(path))
    return (cache/key, ("south", root, spec, "drill"))


initial = state()
assert initial["status"] == "Disabled"
target, args = seed(b"unique reclaimable item")
assert worker.execute(*args) == "Published"
assert worker.execute(*args) == "Reused"
stats = state()
assert stats["hits"] == initial["hits"]+1 and stats["fills"] == initial["fills"]+1
assert stats["saved"] == initial["saved"]+target.stat().st_size
with connect(south.database) as db:
    db.execute("UPDATE media_usage SET touched=now()-interval '90 days' WHERE digest=%s", (target.name,))
usage = pool.usage(root/"south")
link = root/"south"/"staging"/"hold"
os.link(target, link)
assert pool.usage(root/"south") == usage
policy = json.loads(Path("backend/media-pool.example.json").read_text())
source = lab/"pool.json"
os.environ["AEVP_MEDIA_POOL"] = str(source)


def save():
    source.write_text(json.dumps(policy))


save()
assert not state()["preview"]["count"]
link.unlink()
item = state()["preview"]["item"]
assert item["digest"] == target.name
request = dict(revision=item["revision"])
deny(act,"request",request)
policy["cleanup"] = True
save()
deny(act,"request",request)
for kind in ("maintenance","audit","rollback"):
    policy["tenants"]["south"][kind] = [target.name]
    save()
    assert not state()["preview"]["count"]
    policy["tenants"]["south"][kind] = []
save()
request = dict(revision=state()["preview"]["item"]["revision"])
act("request",request)
ref = dict(id=state()["tasks"][0]["id"])
deny(act,"approve",ref)
deny(act,"approve",ref,"bob",north)
act("reject",ref,"bob")
assert state()["tasks"][0]["phase"] == "Rejected"
act("request",request)
ref = dict(id=state()["tasks"][0]["id"])
act("approve",ref,"bob")
deny(act,"release",ref)
act("cancel",ref)
deny(act,"release",ref)
act("request",request)
ref = dict(id=state()["tasks"][0]["id"])
act("approve",ref,"bob")
with connect(south.database) as db:
    db.execute("UPDATE media_cleanup SET eligible=now()-interval '1 second' WHERE id=%s",(ref["id"],))
deny(act,"release",ref,"carol")
with pool.transaction(south) as db, db.transaction(force_rollback=True):
    db.execute("INSERT INTO inventories(digest,captured_at,document) VALUES ('demo',now(),'{}')")
    db.execute("INSERT INTO assessments(digest,inventory,request,result) VALUES ('demo','demo','{}','{}')")
    db.execute("INSERT INTO frozen_plans(digest,assessment,manifest,author) VALUES ('demo','demo','{}','alice')")
    db.execute("INSERT INTO media_pins VALUES ('demo',%s)", (target.name,))
    deny(pool.handle,db,south,"release-storage",ref,"alice")
    assert target.exists()
with pool.transaction(south) as db, db.transaction(force_rollback=True):
    worker.claim(db,"PVC",target.name,"other",refresh=True)
    deny(pool.handle,db,south,"release-storage",ref,"alice")
assert target.exists()
# Even a byte-identical replacement must invalidate the approved inode.
replacement = target.with_suffix(".new")
replacement.write_bytes(target.read_bytes())
replacement.chmod(0o440)
target.rename(lab/"original")
replacement.rename(target)
deny(act,"release",ref)
assert target.exists()
target.rename(lab/"replacement")
(lab/"original").rename(target)
act("cancel",ref)
request = dict(revision=state()["preview"]["item"]["revision"])
act("request",request)
ref = dict(id=state()["tasks"][0]["id"])
act("approve",ref,"bob")
with connect(south.database) as db:
    db.execute("UPDATE media_cleanup SET eligible=now()-interval '1 second' WHERE id=%s",(ref["id"],))
policy["tenants"]["south"]["rollback"] = [target.name]
save()
deny(act,"release",ref)
policy["tenants"]["south"]["rollback"] = []
save()
act("release",ref)
assert not target.exists() and state()["tasks"][0]["phase"] == "Released"
deny(act,"release",ref)
deny(worker.execute,*args)
print("PASS: retention, rollback, audit, hardlinks, frozen plans, leases, grace, independent approval, one-shot release")

# Size the pool for exactly one reservation. The peer must observe the first commit.
total = state()["limits"]["total"]
policy.update(capacity=total+1100,reserve=100)
for tenant in policy["tenants"].values():
    tenant["quota"] = total+1100
save()
barrier = Barrier(2)


def compete(space):
    barrier.wait()
    with pool.transaction(space) as db:
        cfg = dict(capacity=total+5000,reserve=0,tenant=space.account)
        need = batch.budget(db,root,cfg,{"f"*64:400})
        if need["shortfall"]:
            return False
        db.execute("""INSERT INTO media_batches(id,revision,requester,reviewer,phase,summary,reserved,expires)
            VALUES (repeat('f',24),repeat('f',64),'alice','bob','Queued','{}',800,now()+interval '1 day')""")
        return True


with ThreadPoolExecutor(2) as executor:
    assert sum(executor.map(compete,[north,south])) == 1
assert state()["limits"]["poolReserved"] == 800 and state()["limits"]["water"] == "Critical"
for space in [north,south]:
    with connect(space.database) as db:
        db.execute("DELETE FROM media_batches WHERE id=repeat('f',24)")
policy["capacity"] = total*10
for tenant in policy["tenants"].values():
    tenant["quota"] = total*10
policy["tenants"]["south"]["quota"] = sum(usage.values())+1
save()
assert state()["limits"]["available"] < 100
policy["tenants"]["south"]["quota"] = state()["limits"]["used"]*5//4
save()
assert state()["limits"]["water"] == "Warning"
policy["critical"] = policy["warning"]
save()
assert state()["status"] == "Unavailable"
policy["critical"] = 90
save()
link.symlink_to(source)
assert state()["status"] == "Unavailable"
link.unlink()
print("PASS: cross-database serialization, peak reservation, quotas, watermarks, fail closed on unsafe paths")

# Rebuild a lost row and detect corruption without adopting files or overwriting bytes.
with connect(south.database) as db:
    db.execute("DELETE FROM media_objects WHERE digest=%s",(target.name,))
foreign = b"external cache"
orphan = cache/sha256(foreign).hexdigest()
orphan.write_bytes(foreign)
orphan.chmod(0o440)
before = state()
assert not worker.reconcile("south",root,"audit")["Failed"]
assert before["hits"] == state()["hits"] and not state()["preview"]["count"]
with connect(south.database) as db:
    assert db.execute("SELECT phase FROM media_objects WHERE digest=%s",(orphan.name,)).fetchone()==("Ready",)
    assert not db.execute("SELECT 1 FROM media_usage WHERE digest=%s",(orphan.name,)).fetchone()
orphan.chmod(0o600)
orphan.write_bytes(b"wrong")
assert worker.reconcile("south",root,"audit")["Failed"] == 1
assert orphan.read_bytes() == b"wrong"
orphan.write_bytes(foreign)
assert not worker.reconcile("south",root,"audit")["Failed"]
# Leave a missing owned link for the next Ansible rebuild step, using the clean tenant.
with connect(south.database) as db:
    db.execute("""INSERT INTO media_batches(id,revision,requester,reviewer,phase,summary,expires)
        VALUES (repeat('c',24),repeat('c',64),'alice','bob','Succeeded','{}',now())""")
tree = root/"south"/"restored"/("c"*24)
tree.mkdir(parents=True,mode=0o750)
owned = next(p for p in cache.iterdir() if p!=orphan and p.stat().st_mode & 0o777 == 0o440)
os.link(owned,tree/"payload")
owned.unlink()
assert worker.reconcile("south",root,"audit")["Failed"] == 1
print("PASS: rebuild after metadata loss, foreign ownership isolation and corrupted storage. One link missing.")
