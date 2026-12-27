"""Bind a single offline rehearsal to an independently approved, reproducible manifest."""
import hashlib
import re
from datetime import timedelta
from psycopg.types.json import Jsonb

from bootstrap import digest
import cloud_read
import capacity
import confirmation
import receipts
import site_events
import native
import planning as p
import media_store
from repository import Conflict
from secret_store import ProjectStore, SecretReader, SyntheticGateway

ENGINEER = ["site-agent", "site-check-stop", "site-check-start", "site-usage", "site-progress", "confirm-deployment", "freeze-install", "run-install", "run-deployment"]
REVIEWER = ["site-review", "site-release", "site-authorization", "set-budget", "approve-install", "reject-install"]
PLAY = native.ROOT / "backend/installation-check.yml"


def check(ok):
    if not ok:
        raise Conflict()


def budget(db):
    row = db.execute("SELECT version,monthly_fen FROM spending_limits ORDER BY version DESC LIMIT 1").fetchone()
    return dict(version=row[0], monthlyFen=row[1]) if row else dict(version=0, monthlyFen=0)


def manifest(db, space, key, now):
    cap = budget(db)
    inventory = p.latest(db)
    row = db.execute("SELECT inventory,request,result FROM assessments WHERE digest=%s", (key,)).fetchone()
    check(row and inventory and inventory[3] and inventory[0] == row[0] == digest(inventory[2]))
    check(len(row[2].get("targets", [])) == 1)
    p.check_inventory(inventory[2], space.account, now)
    fresh = cloud_read.collect(cloud_read.Catalog(space.account), space.account, now)
    p.check_inventory(fresh, space.account, now)
    check(fresh["pools"] == inventory[2]["pools"])
    store = ProjectStore(db, space.account, now, p.TARGETS)
    # A projected metadata file cannot grant access to the synthetic value service.
    check(store.provider is None)
    result = p.calculate(row[1], inventory[2], store)
    check(digest([space.account, dict(inventory=row[0], plan=row[1]), result]) == key and result == row[2])
    check(not result["blocked"] and 0 < result["monthlyFen"] <= cap["monthlyFen"])
    targets = native.installation_targets()
    return dict(account=space.account, assessment=key, inventory=row[0], budget=cap,
                revision=space.repository.head(), policy=p.POLICY["version"], source=p.SOURCE,
                play=result["deployment"]["localPlay"] if "deployment" in result else hashlib.sha256(PLAY.read_bytes()).hexdigest(),
                request=row[1], result=result,
                prices={r["pool"]:fresh["pools"][r["pool"]]["fenPerHour"] for r in result["targets"]},
                identities={t["name"]:targets[t["binding"]["slot"].split("/")[0]]["uid"] for t in result["targets"]})


def read(db, frozen, lock=True):
    row = db.execute("""SELECT manifest,author,decision,submitted_at FROM frozen_plans
                        WHERE digest=%s""" + (" FOR UPDATE" if lock else ""), (frozen,)).fetchone()
    check(row and digest([row[0], row[1]]) == frozen)
    return row


def recheck(db, space, frozen, decision, lock=True):
    doc, author, status, submitted = read(db, frozen, lock)
    now = db.execute("SELECT clock_timestamp()").fetchone()[0]
    check(status == decision and submitted <= now < submitted + timedelta(hours=1))
    check(digest(manifest(db, space, doc["assessment"], now)) == digest(doc))
    media_store.verify_pins(db, frozen, doc)
    return doc, author


def handle(db, space, action, data, actor):
    capacity.lock(db)
    if action=="site-agent":
        from agent_report import ingest
        return ingest(db,space,data,actor)
    if action=="site-review":
        from field_review import review
        return review(db,space,data,actor)
    if action in ("site-check-stop","site-check-start","site-usage","site-release"):
        import site_control
        if action=="site-check-stop":
            return site_control.stop(db,data,actor)
        if action=="site-check-start":
            return site_control.start(db,space,data,actor)
        return site_control.usage(db,space,data,actor,action=="site-release")
    if action in ("site-progress","site-authorization"):
        return site_events.ingest(db,space,data,actor,action=="site-authorization")
    if action == "set-budget":
        p.fields(data, "version monthlyFen")
        p.integer(data["version"], 0, 2147483646)
        p.integer(data["monthlyFen"], 1, 10**12)
        check(not capacity.active(db))
        db.execute("LOCK TABLE spending_limits IN SHARE ROW EXCLUSIVE MODE")
        check(data["version"] == budget(db)["version"])
        db.execute("INSERT INTO spending_limits(version,monthly_fen,reviewer) VALUES (%s,%s,%s)",
                   (data["version"]+1, data["monthlyFen"], actor))
        return
    p.fields(data, "digest preview" if action == "confirm-deployment" else "digest")
    key = data["digest"]
    p.require(type(key) is str and re.fullmatch("[0-9a-f]{64}", key))
    if action == "freeze-install":
        doc = manifest(db, space, key, db.execute("SELECT clock_timestamp()").fetchone()[0])
        db.execute("""INSERT INTO frozen_plans(digest,assessment,manifest,author)
                      VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING""", (digest([doc, actor]), key, Jsonb(doc), actor))
        media_store.pin(db, digest([doc, actor]), doc)
        return
    if action in ("run-install", "run-deployment", "confirm-deployment"):
        from execution import enqueue
        doc, _ = recheck(db, space, key, "Approved")
        check((action != "run-install") == ("deployment" in doc["result"]))
        reviewer = db.execute("SELECT reviewer FROM frozen_plans WHERE digest=%s", (key,)).fetchone()[0]
        check(reviewer != actor)
        if action == "confirm-deployment":
            previous = db.execute("SELECT phase FROM executions WHERE request_key=%s", ("install-"+key,)).fetchone()
            check(not previous or previous[0] in ("Failed","Cancelled"))
            return confirmation.confirm(db, key, doc, actor, data["preview"])
        if action == "run-deployment":
            from install_guard import admit
            plan = doc["result"]["deployment"]
            admit(plan["mode"], plan["gate"])
        ident = enqueue(db, "Installation", "plan-"+key[:12], "install-"+key, dict(frozen=key))
        if ident:
            reserve(db, ident, key, doc, actor)
            if action == "run-deployment":
                from deployment import enqueue as schedule
                schedule(db, ident, key, doc)
        return
    check(action in ("approve-install", "reject-install"))
    _, author, status, _ = read(db, key)
    check(actor != author and status is None)
    if action == "approve-install":
        recheck(db, space, key, None)
    db.execute("""UPDATE frozen_plans SET decision=%s,reviewer=%s,decided_at=clock_timestamp()
                  WHERE digest=%s""", ("Approved" if action == "approve-install" else "Rejected", actor, key))


def prepare(db, space, payload, gateway=None):
    p.fields(payload, "frozen")
    doc, _ = recheck(db, space, payload["frozen"], "Approved")
    rows = doc["result"]["targets"]
    client = gateway or SyntheticGateway(space.account, [row["binding"] for row in rows])
    reader = SecretReader(client, space.account)
    for row in rows:
        reader.probe(row["binding"])
    return dict(frozen=payload["frozen"], revision=doc["revision"], monthly_fen=doc["result"]["monthlyFen"],
                limit_fen=doc["budget"]["monthlyFen"], targets=[r["name"] for r in rows],
                sequences=[[t["stage"] for t in r["tasks"]] for r in rows])


def reserve(db, ident, frozen, doc, actor):
    if "deployment" in doc["result"]:
        confirmation.consume(db, frozen, doc, actor)
    hold = capacity.admit(db, doc, p.latest(db)[2])
    db.execute("""INSERT INTO installation_attempts(execution,attempt,frozen,reservation,actor)
                  SELECT %s, COALESCE(max(attempt),0)+1,%s,%s,%s FROM installation_attempts
                  WHERE execution=%s""", (ident, frozen, Jsonb(hold), actor, ident))


def check_hold(db, space, ident, frozen):
    doc, _ = recheck(db, space, frozen, "Approved")
    row = db.execute("""SELECT reservation FROM installation_attempts
                        WHERE execution=%s AND frozen=%s AND released IS NULL""", (ident, frozen)).fetchone()
    check(row and row[0] == capacity.reservation(doc["request"], doc["result"]))
    if "deployment" in doc["result"]:
        check(db.execute("""SELECT 1 FROM installation_attempts a JOIN deployment_confirmations c
                     USING(frozen,attempt,actor) WHERE a.execution=%s AND a.frozen=%s
                     AND a.released IS NULL AND c.consumed IS NOT NULL""",(ident,frozen)).fetchone())
    summary, errors = capacity.totals(capacity.active(db))
    check(not errors and not capacity.issues(summary, p.latest(db)[2], doc["budget"]["monthlyFen"]))
    return doc


def before_retry(db, space, ident, actor):
    capacity.lock(db)
    row = db.execute("SELECT kind,payload FROM executions WHERE id=%s FOR UPDATE", (ident,)).fetchone()
    if row and row[0] == "Installation":
        frozen = row[1]["frozen"]
        doc, _ = recheck(db, space, frozen, "Approved")
        check(db.execute("SELECT reviewer FROM frozen_plans WHERE digest=%s", (frozen,)).fetchone()[0] != actor)
        reserve(db, ident, frozen, doc, actor)
        if "deployment" in doc["result"]:
            from deployment import prepare_retry
            prepare_retry(db, ident)


def decorate(db, space, view, actor=None):
    cap = view["budget"] = budget(db)
    view["reviews"] = []
    view["receipts"] = receipts.history(db)
    view["site"] = site_events.view(db,space,view["receipts"])
    import site_control
    site_control.describe(db,space,view["site"]["targets"],actor)
    from deployment import history
    view["deployments"] = history(db)
    view["reserved"] = capacity.totals(capacity.active(db))[0]
    now, head = db.execute("SELECT clock_timestamp()").fetchone()[0], space.repository.head()
    for key, doc, author, state, reviewer, submitted, decided, job in db.execute("""
            SELECT f.digest,manifest,author,decision,reviewer,submitted_at,decided_at,e.phase
            FROM frozen_plans f LEFT JOIN executions e ON e.request_key='install-' || f.digest
            ORDER BY submitted_at DESC LIMIT 20"""):
        deadline = submitted + timedelta(hours=1)
        active = (len(doc["result"]["targets"])==1 and not view["external"] and submitted <= now < deadline and cap == doc["budget"] and head == doc["revision"]
                  and ("deployment" not in doc["result"] or doc["result"]["deployment"].get("gate") == view["wizard"]["gate"])
                  and any(r["digest"] == doc["assessment"] and r["current"] for r in view["history"]))
        if "deployment" in doc["result"]:
            active = active and all(view["wizard"]["releases"].get(i["version"]) in ("Ready","CatalogOnly")
                                    and "toolchain" in i for i in doc["result"]["deployment"]["items"])
        preview = confirmation.current(db,key,doc,actor) if "deployment" in doc["result"] else None
        view["reviews"].append(dict(preview=preview, digest=key, manifest=doc, author=author, reviewer=reviewer, job=job,
                                    submitted=submitted.isoformat(), decided=decided.isoformat() if decided else None,
                                    state=state or "Pending", current=active, expires=deadline.isoformat()))
