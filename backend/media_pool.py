"""Shared offline capacity. Only the trusted Portal can read both reservation totals."""
from contextlib import contextmanager
import os
import re
import shutil
import stat

import psycopg
from cryptography.exceptions import InvalidSignature
from psycopg.types.json import Jsonb
import releases
from media_store import require
from repository import Conflict

ENGINEER = ["request-storage", "cancel-storage", "release-storage"]
REVIEWER = ["approve-storage", "reject-storage"]
CATEGORIES = ("sha256", "staging", "partial", "restored", "archives", "other")
ERRORS = (OSError, ValueError, TypeError, KeyError, Conflict, InvalidSignature, psycopg.Error)


def policy():
    path = os.getenv("AEVP_MEDIA_POOL")
    if not path:
        return None
    cfg = releases.parse(releases.read(path))
    releases.fields(cfg, "capacity reserve warning critical retentionSeconds graceSeconds cleanup tenants")
    for k in ("capacity", "reserve", "warning", "critical", "retentionSeconds", "graceSeconds"):
        require(type(cfg[k]) is int and 0 <= cfg[k] < 2**53)
    require(cfg["reserve"] < cfg["capacity"] and 0 < cfg["warning"] < cfg["critical"] <= 100)
    require(3600 <= cfg["retentionSeconds"] <= 315360000 and 60 <= cfg["graceSeconds"] <= 2592000)
    require(type(cfg["cleanup"]) is bool)
    releases.fields(cfg["tenants"], "north south")
    for tenant in cfg["tenants"].values():
        releases.fields(tenant, "quota maintenance rollback audit")
        require(type(tenant["quota"]) is int and 0 < tenant["quota"] <= cfg["capacity"])
        for k in ("maintenance", "rollback", "audit"):
            require(type(tenant[k]) is list and all(re.fullmatch(releases.SHA, x) for x in tenant[k]))
    return cfg


@contextmanager
def transaction(space):
    from ledger import connect
    from media_db import DATABASES
    # One lock namespace even though we commit to independent tenant databases.
    # Hold through commit. Worker roles never receive a peer DSN.
    if os.getenv("AEVP_MEDIA_POOL"):
        with connect(DATABASES["north"]) as coordinator:
            coordinator.execute("SELECT pg_advisory_xact_lock(921572)")
            with connect(space.database) as db:
                yield db
    else:
        with connect(space.database) as db:
            yield db


def usage(root):
    """Charge logical bytes once per inode, including staging and unknown files."""
    sizes = dict.fromkeys(CATEGORIES, 0)
    seen = set()
    if not os.path.lexists(root):
        return sizes
    require(root.resolve(strict=True) == root and root.is_dir())
    st = root.lstat()
    require(st.st_uid == os.getuid() and not st.st_mode & 0o022)

    def visit(entry, category):
        info = entry.stat(follow_symlinks=False)
        if stat.S_ISDIR(info.st_mode):
            with os.scandir(entry.path) as children:
                for child in children:
                    visit(child, category)
        else:
            require(stat.S_ISREG(info.st_mode))
            key = (info.st_dev, info.st_ino)
            if key not in seen:
                seen.add(key)
                sizes[category] += info.st_size

    with os.scandir(root) as entries:
        for entry in sorted(entries, key=lambda p: p.name != "sha256"):
            visit(entry, entry.name if entry.name in sizes else "other")
    return sizes


def reserved(db):
    return int(db.execute("""SELECT coalesce(sum(reserved),0) FROM media_batches
        WHERE phase IN ('Queued','Running','Cancelling')""").fetchone()[0])


def capacity(db, root, account, cfg, include_self=True):
    from ledger import connect
    from media_db import DATABASES
    other, = set(DATABASES) - {account}
    with connect(DATABASES[other]) as peer:
        held = reserved(peer)
    own = reserved(db) if include_self else 0
    parts = usage(root/account)
    used = sum(parts.values())
    total = used + sum(usage(root/other).values())
    if os.path.lexists(root):
        require(root.is_dir() and root.resolve(strict=True) == root)
        st = root.lstat()
        require(st.st_uid == os.getuid() and not st.st_mode & 0o022)
        # Unassigned archives and temporary files also consume pool capacity.
        for path in root.iterdir():
            if path.name not in DATABASES:
                info = path.lstat()
                if stat.S_ISREG(info.st_mode):
                    total += info.st_size
                else:
                    total += sum(usage(path).values())
    free = shutil.disk_usage(root if root.exists() else root.parent).free
    quota = cfg["tenants"][account]["quota"]
    pool = cfg["capacity"]
    available = max(0, min(quota-used-own, min(pool-total, free)-cfg["reserve"]-held-own))
    pct = max((used+own)*100//quota, (total+held+own)*100//(pool-cfg["reserve"]))
    state = "Critical" if not available or pct >= cfg["critical"] else "Warning" if pct >= cfg["warning"] else "Normal"
    return dict(parts=parts, used=used, quota=quota, total=total, capacity=pool, reserve=cfg["reserve"],
                reserved=own, poolReserved=own+held, available=available, percent=pct, water=state)


def identity(st):
    return [st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size]


def record(db, dest, published):
    if os.getenv("AEVP_MEDIA_DATABASE_FILE"):
        return  # tenant-only remote worker has no usage or cleanup grants
    st = dest.lstat()
    db.execute("""INSERT INTO media_usage(digest,identity,hits,fills,reused_bytes)
        VALUES (%s,%s,%s,%s,%s) ON CONFLICT (digest) DO UPDATE SET
        identity=coalesce(excluded.identity,media_usage.identity),
        hits=media_usage.hits+excluded.hits,fills=media_usage.fills+excluded.fills,
        reused_bytes=media_usage.reused_bytes+excluded.reused_bytes,touched=clock_timestamp()""",
        (dest.name, Jsonb(identity(st)) if published else None, int(not published), int(published),
         0 if published else st.st_size))


def preview(db, space, cfg):
    import media_batch
    active = db.execute("""SELECT 1 FROM media_batches WHERE phase IN ('Running','Cancelling')
           OR (phase IN ('Requested','Queued') AND expires>clock_timestamp())
        UNION ALL SELECT 1 FROM executions WHERE phase IN ('Queued','Running','Cancelling')
        UNION ALL SELECT 1 FROM site_runs WHERE released IS NULL
        UNION ALL SELECT 1 FROM media_objects WHERE phase='Claimed' LIMIT 1""").fetchone()
    if active:
        return dict(blocked=True)
    account = space.account
    tenant = cfg["tenants"][account]
    from media_continuity import feed
    external, stamp_id = feed(db, account)
    if external["state"] == "Blocked" or (external["state"]=="Verified" and external["guard"]!="Matched"):
        return dict(blocked=True, reason="Feed")
    from media_service import dependencies
    protected = set(tenant["maintenance"] + tenant["rollback"] + tenant["audit"])
    protected.update(key for key,_ in dependencies(db))
    if media_batch.configured(account):
        protected.update(media_batch.compile_batch(account)[1])
    rows = db.execute("""SELECT m.digest,m.generation,m.size_bytes,u.identity,u.touched
        FROM media_objects m JOIN media_usage u USING (digest)
        WHERE m.store='PVC' AND m.phase='Ready' AND u.identity IS NOT NULL
        AND u.touched < clock_timestamp() - %s * interval '1 second'
        AND NOT EXISTS (SELECT FROM media_pins p WHERE p.digest=m.digest)
        ORDER BY u.touched,m.digest""", (cfg["retentionSeconds"],))
    base = space.lab/"media"/account/"sha256"
    if os.path.lexists(base):
        st = base.lstat()
        require(base.resolve(strict=True) == base and base.is_dir()
                and st.st_uid == os.getuid() and not st.st_mode & 0o022)
    item = {}
    count = size = 0
    for key, generation, length, owned, touched in rows:
        if key in protected:
            continue
        path = base/key
        st = path.lstat()
        require(path.resolve(strict=True) == path)
        if (st.st_nlink != 1 or st.st_uid != os.getuid() or not stat.S_ISREG(st.st_mode)
                or stat.S_IMODE(st.st_mode) != 0o440 or identity(st) != owned or length != st.st_size):
            continue
        count += 1
        size += length
        if not item:
            stamp = releases.digest([account, cfg, stamp_id, key, generation, owned, st.st_ctime_ns, touched.isoformat()])
            item = dict(digest=key, size=length, revision=stamp, touched=touched.isoformat())
    return dict(blocked=False, count=count, bytes=size, item=item)


def snapshot(db, space, actor):
    hits, fills, saved = map(int, db.execute("""SELECT hits,fills,saved FROM media_totals""").fetchone())
    from media_service import summary
    result = dict(status="Disabled", hits=hits, fills=fills, saved=saved, service=summary(db))
    try:
        cfg = policy()
        if cfg:
            cached = db.execute("""SELECT limits,measured FROM media_capacity_sample
                WHERE policy=%s AND measured>clock_timestamp()-interval '45 seconds'""",
                (releases.digest(cfg),)).fetchone()
            if cached:
                limits = cached[0]
                result["measured"] = cached[1].isoformat()
            else:
                limits = capacity(db, space.lab/"media", space.account, cfg)
            plan = preview(db, space, cfg)
            result.update(status="Ready", limits=limits, preview=plan, enabled=cfg["cleanup"],
                          grace=cfg["graceSeconds"], retention=cfg["retentionSeconds"])
    except ERRORS:
        result.update(status="Unavailable")
    rows = db.execute("""SELECT id,phase,preview,requester,eligible,expires,
        eligible<=clock_timestamp(),expires<=clock_timestamp() FROM media_cleanup
        ORDER BY (phase IN ('Requested','Approved')) DESC,updated DESC LIMIT 6""")
    result["tasks"] = [dict(id=i, phase="Expired" if expired and phase in ("Requested","Approved") else phase,
                            item=item, mine=owner==actor, eligible=when.isoformat() if when else None,
                            expires=end.isoformat(), due=bool(due))
                       for i, phase, item, owner, when, end, due, expired in rows]
    return result


def handle(db, space, action, data, actor):
    import secrets
    import media_batch
    require(actor and action in ENGINEER+REVIEWER)
    db.execute("LOCK TABLE media_cleanup IN SHARE ROW EXCLUSIVE MODE")
    db.execute("""UPDATE media_cleanup SET phase='Expired',updated=clock_timestamp()
        WHERE phase IN ('Requested','Approved') AND expires<=clock_timestamp()""")
    row = db.execute("""SELECT id,phase,requester,revision,eligible<=clock_timestamp(),preview
        FROM media_cleanup WHERE phase IN ('Requested','Approved') FOR UPDATE""").fetchone()
    if action != "request-storage":
        require(row and data == dict(id=row[0]))
        ident, phase, owner, revision, due, prior = row
        if action == "cancel-storage":
            require(actor == owner)
            db.execute("UPDATE media_cleanup SET phase='Cancelled',updated=clock_timestamp() WHERE id=%s", (ident,))
            return
        if action == "reject-storage":
            require(actor != owner and phase == "Requested")
            db.execute("""UPDATE media_cleanup SET phase='Rejected',reviewer=%s,updated=clock_timestamp()
                WHERE id=%s""", (actor,ident))
            return
    else:
        require(not row)
    if action == "release-storage":
        require(actor == owner and phase == "Approved" and due)
    db.execute("LOCK TABLE media_batches,executions,site_runs IN SHARE ROW EXCLUSIVE MODE")
    # Also exclude verified cache hits holding SELECT FOR SHARE until usage commits.
    db.execute("LOCK TABLE media_objects IN EXCLUSIVE MODE")
    db.execute("LOCK TABLE media_pins,media_usage,media_feed IN SHARE ROW EXCLUSIVE MODE")
    media_batch.expire(db)
    cfg = policy()
    require(cfg and cfg["cleanup"])
    root = space.lab/"media"
    capacity(db, root, space.account, cfg)
    item = preview(db, space, cfg).get("item")
    require(item)
    if action == "request-storage":
        require(data == dict(revision=item["revision"]))
        db.execute("""INSERT INTO media_cleanup(id,revision,preview,phase,requester,expires)
            VALUES (%s,%s,%s,'Requested',%s,clock_timestamp()+interval '1 day')""",
            (secrets.token_hex(12),item["revision"],Jsonb(item),actor))
        return
    require(prior == item and revision == item["revision"])
    if action == "approve-storage":
        require(actor != owner and phase == "Requested")
        db.execute("""UPDATE media_cleanup SET phase='Approved',reviewer=%s,
            eligible=clock_timestamp()+%s*interval '1 second',
            expires=clock_timestamp()+%s*interval '1 second'+interval '1 day',
            updated=clock_timestamp() WHERE id=%s""", (actor,cfg["graceSeconds"],cfg["graceSeconds"],ident))
        return
    require(action == "release-storage")
    require(db.execute("""INSERT INTO media_checks(id,state) VALUES (%s,'Queued')
        ON CONFLICT DO NOTHING RETURNING id""", (ident,)).fetchone())


def finalize(db, space, ident, item):
    """Called only by the worker in its fenced final transaction."""
    db.execute("LOCK TABLE media_batches,executions,site_runs,deployment_targets,installation_attempts IN SHARE ROW EXCLUSIVE MODE")
    db.execute("LOCK TABLE media_objects IN EXCLUSIVE MODE")
    db.execute("LOCK TABLE media_pins,media_usage,media_dependencies,media_feed IN SHARE ROW EXCLUSIVE MODE")
    cfg = policy()
    require(cfg and cfg["cleanup"])
    root = space.lab/"media"
    capacity(db, root, space.account, cfg)
    require(preview(db, space, cfg).get("item") == item)
    key = item["digest"]
    path = root/space.account/"sha256"/key
    checked = path.lstat()
    # Fail closed if a reference, policy, inode or approval changed during verification.
    require(policy() == cfg and preview(db, space, cfg).get("item") == item)
    require(db.execute("""UPDATE media_cleanup SET phase='Released',updated=clock_timestamp()
        WHERE id=%s AND phase='Approved' AND expires>clock_timestamp() RETURNING id""", (ident,)).fetchone())
    require(db.execute("DELETE FROM media_objects WHERE store='PVC' AND digest=%s RETURNING digest",
                       (key,)).fetchone())
    db.execute("UPDATE media_usage SET identity=NULL WHERE digest=%s", (key,))
    from media_continuity import feed
    external = feed(db,space.account)[0]
    require(external["state"]=="Disabled" or
            (external["state"]=="Verified" and external["guard"]=="Matched"))
    # Recheck the directory entry after the database writes as well.
    current = path.lstat()
    # A read may change atime on a shared mount. Check identity and all mutation
    # fields explicitly, including nanosecond timestamps and link count.
    require(path.resolve(strict=True) == path and identity(current)==identity(checked)
            and current.st_mode==checked.st_mode and current.st_uid==checked.st_uid
            and current.st_gid==checked.st_gid and current.st_ctime_ns==checked.st_ctime_ns
            and current.st_nlink==checked.st_nlink==1)
    path.unlink()
