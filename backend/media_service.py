"""Tenant-scoped maintenance replicas. Hash outside transactions, fence every side effect."""
import os
from pathlib import Path
import re
import secrets
import threading
import time

from psycopg.types.json import Jsonb
import releases
import media_continuity as continuity
import media_gateway
import media_watch
import media_dispatch
import media_checkpoint
import media_pool as pool
from media_store import require

LOCK = 921573


def dependencies(db):
    # Keep both the current and previous successful delivery per cluster and cloud.
    # Installation history is pinned independently, even if its delivery later disappears.
    return db.execute("""WITH deliveries AS (
        SELECT d.digest, dense_rank() OVER (PARTITION BY d.domain,d.cluster_name
            ORDER BY b.updated DESC,b.id DESC) AS position
        FROM media_dependencies d JOIN media_batches b ON b.id=d.batch WHERE b.phase='Succeeded'
    ), installs AS (
        SELECT p.digest,dense_rank() OVER (PARTITION BY t.name
            ORDER BY t.updated DESC,t.execution DESC) AS position
        FROM deployment_targets t JOIN installation_attempts a ON a.execution=t.execution
        JOIN media_pins p ON p.frozen=a.frozen WHERE t.state='Succeeded'
    )
    SELECT digest,position FROM deliveries WHERE position<=2
    UNION SELECT digest,position FROM installs WHERE position<=2
    UNION SELECT unnest(maintenance),1 FROM media_feed
    UNION SELECT unnest(rollback_keys),2 FROM media_feed""").fetchall()


def event(db, kind, detail):
    ident, = db.execute("INSERT INTO media_alerts(kind,detail) VALUES (%s,%s) RETURNING id", (kind,detail)).fetchone()
    continuity.enqueue(db, kind, ident)


def transition(db, kind, detail, normal):
    prior = db.execute("SELECT detail FROM media_alerts WHERE kind=%s ORDER BY id DESC LIMIT 1", (kind,)).fetchone()
    if prior != (detail,):
        event(db, kind, detail)
        if prior and detail == normal:
            event(db, "Recovery", kind+"Restored")


def sample(db, space):
    try:
        cfg = pool.policy()
        if not cfg:
            return
        limits = pool.capacity(db, space.lab/"media", space.account, cfg)
        water = limits["water"]
        db.execute("""INSERT INTO media_capacity_sample(policy,limits) VALUES (%s,%s)
            ON CONFLICT(singleton) DO UPDATE SET policy=excluded.policy,limits=excluded.limits,
            measured=clock_timestamp()""",(releases.digest(cfg),Jsonb(limits)))
    except (ValueError,OSError,KeyError,TypeError,pool.Conflict):
        db.execute("DELETE FROM media_capacity_sample")
        water = "Unavailable"
    transition(db, "Water", water, "Normal")


def summary(db):
    windows = db.execute("""SELECT bucket,hits,fills,reused_bytes FROM media_windows
        WHERE bucket>=date_trunc('hour',clock_timestamp())-interval '23 hours' ORDER BY bucket DESC""")
    alerts = db.execute("SELECT kind,detail,created FROM media_alerts ORDER BY id DESC LIMIT 8")
    deps = dependencies(db)
    checks = db.execute("""SELECT id,state,verified,epoch FROM media_checks
        ORDER BY (state IN ('Queued','Verifying','Committing')) DESC,updated DESC LIMIT 8""")
    receipt = db.execute("SELECT receipt,verified FROM media_transfers ORDER BY verified DESC LIMIT 1").fetchone()
    return dict(continuity=continuity.status(db), handoff=dict(domains=receipt[0],verified=receipt[1].isoformat()) if receipt else None,
                windows=[dict(hour=h.isoformat(),hits=x,fills=y,saved=z) for h,x,y,z in windows],
                alerts=[dict(kind=k,detail=d,at=t.isoformat()) for k,d,t in alerts],
                current=sum(p==1 for _,p in deps),rollback=sum(p==2 for _,p in deps),
                checks={i:dict(state=s,verified=n,epoch=e) for i,s,n,e in checks})


def interrupted(db, space, ident, key):
    # An ambiguous unlink must never be retried. Invalidate stale readiness only.
    path = space.lab/"media"/space.account/"sha256"/key
    missing = not os.path.lexists(path)
    db.execute("""UPDATE media_objects SET phase='Failed',observed=NULL,size_bytes=NULL
        WHERE store='PVC' AND digest=%s AND phase='Ready'""", (key,))
    close(db, ident, "Interrupted", "CheckMissing" if missing else "CheckPresent")


def close(db, ident, state, detail):
    db.execute("""UPDATE media_cleanup SET phase='Cancelled',updated=clock_timestamp()
        WHERE id=%s AND phase='Approved'""", (ident,))
    db.execute("UPDATE media_checks SET state=%s,updated=clock_timestamp() WHERE id=%s", (state,ident))
    event(db, "Recovery", detail)


def take(db, space, node):
    row = db.execute("""SELECT c.id,c.state,a.preview,a.phase,a.expires>clock_timestamp()
        FROM media_checks c JOIN media_cleanup a USING(id)
        WHERE c.state IN ('Queued','Verifying','Committing')
        ORDER BY (c.state='Committing') DESC,c.updated LIMIT 1 FOR UPDATE OF a,c""").fetchone()
    if not row:
        return None
    ident,state,item,phase,valid = row
    require(re.fullmatch(releases.SHA,item["digest"]) and type(item["size"]) is int and item["size"]>0)
    if state == "Committing":
        interrupted(db, space, ident, item["digest"])
        return None
    if phase != "Approved" or not valid:
        close(db, ident, "Interrupted", "Revoked")
        return None
    epoch, = db.execute("""UPDATE media_checks SET state='Verifying',verified=0,worker=%s,
        epoch=epoch+1,updated=clock_timestamp() WHERE id=%s RETURNING epoch""", (node,ident)).fetchone()
    return (ident,node,epoch),item


def fence(db, token, stage, count):
    require(db.execute("""UPDATE media_checks c SET verified=%s,updated=clock_timestamp()
        FROM media_cleanup a WHERE c.id=a.id AND c.id=%s AND worker=%s AND epoch=%s AND state=%s
        AND a.phase='Approved' AND a.eligible<=clock_timestamp() AND a.expires>clock_timestamp()
        RETURNING c.id""", (count,*token,stage)).fetchone())


def process(db, space, node, stopped=lambda: False):
    """Caller owns this dedicated autocommit session until completion or disconnect."""
    import media_worker
    with db.transaction():
        task = take(db, space, node)
    if not task:
        return
    token,item = task
    ident = token[0]
    path = space.lab/"media"/space.account/"sha256"/item["digest"]
    count = 0

    def pulse():
        nonlocal count
        require(not stopped())
        count = min(item["size"], count+1024**2)
        if count == item["size"] or count % (16*1024**2) == 0:
            fence(db, token, "Verifying", count)

    try:
        size = media_worker.verify_file(path, item["digest"], pulse)
        require(size == item["size"] and not stopped())
        with db.transaction():
            fence(db, token, "Verifying", size)
            db.execute("UPDATE media_checks SET state='Committing' WHERE id=%s", (ident,))
        # Durable boundary. From here any takeover only reconciles, never unlinks.
        with db.transaction():
            db.execute("LOCK TABLE media_cleanup IN SHARE ROW EXCLUSIVE MODE")
            fence(db, token, "Committing", size)
            pool.finalize(db, space, ident, item)
            db.execute("UPDATE media_checks SET state='Completed',updated=clock_timestamp() WHERE id=%s", (ident,))
            event(db, "Cleanup", "Released")
    except (OSError, ValueError, KeyError, TypeError, pool.Conflict, pool.InvalidSignature):
        with db.transaction():
            if db.execute("""SELECT 1 FROM media_checks WHERE id=%s AND worker=%s AND epoch=%s
                    AND state IN ('Verifying','Committing') FOR UPDATE""", token).fetchone():
                close(db, ident, "Failed", "Recheck")
    # Database errors propagate. The next session inspects the durable boundary.


def cycle(space, node, monitor=False, stopped=lambda: False):
    from ledger import connect
    with connect(space.database) as db:
        db.autocommit = True
        if not db.execute("SELECT pg_try_advisory_lock(%s)", (LOCK,)).fetchone()[0]:
            return False
        if monitor:
            with db.transaction():
                media_checkpoint.patrol(db,space.account,transition)
                backlog = media_dispatch.evaluate(db,space.account,transition)
                state = continuity.feed(db,space.account,True)[0]["state"]
                if state != "Disabled":
                    transition(db,"Feed",state,"Verified")
                sample(db, space)
            heartbeat = continuity.settings(space.account).get("heartbeat")
            if heartbeat:
                try:
                    media_watch.pulse(db,space.account,Path(heartbeat),backlog,state)
                except continuity.REJECT as error:
                    print("Media heartbeat unavailable:",type(error).__name__,flush=True)
        process(db, space, node, stopped)
        with db.transaction():
            continuity.deliver(db, space.account)
            if monitor:
                media_gateway.expire(db,continuity.settings(space.account).get("retentionDays"))
        return True


class Replica(threading.Thread):
    def __init__(self, space):
        super().__init__(daemon=True)
        self.space = space
        self.node = secrets.token_hex(8)
        self.shutdown = threading.Event()

    def run(self):
        next_sample = 0
        while not self.shutdown.is_set():
            try:
                due = time.monotonic() >= next_sample
                if cycle(self.space, self.node, due, self.shutdown.is_set) and due:
                    next_sample = time.monotonic()+30
            except Exception as error:
                print("Media scheduler unavailable:", type(error).__name__, flush=True)
            self.shutdown.wait(2)
