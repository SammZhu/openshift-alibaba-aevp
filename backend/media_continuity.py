"""Authenticated cluster inventory and durable tenant-scoped offline notifications."""
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import time

from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

import releases as r
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

REJECT = (OSError, ValueError, TypeError, KeyError, InvalidSignature, UnsupportedAlgorithm,
          OverflowError, RecursionError, RuntimeError)
TOPICS = {"Water", "Feed", "Recovery", "Cleanup"}


def settings(account):
    return json.loads(os.getenv("AEVP_CONTINUITY") or "{}").get(account, {})


def validate(receiver=False):
    cfg = r.parse(os.environ["AEVP_CONTINUITY"])
    r.check(type(cfg) is dict and set(cfg) <= {"north", "south"})
    for account,row in cfg.items():
        r.check(type(row) is dict and set(row) <= {"feed", "subscriptions", "spool"})
        if "feed" in row:
            f = row["feed"]
            r.fields(f, "path trust clusters")
            r.check(all(Path(f[k]).is_absolute() for k in ("path","trust")))
            r.check(type(f["clusters"]) is list and 0 < len(f["clusters"]) <= 4096
                    and len(f["clusters"]) == len(set(f["clusters"]))
                    and all(re.fullmatch("(public|apsara)/[a-z0-9][a-z0-9.-]{0,127}", v)
                            for v in f["clusters"]))
        subs = row.get("subscriptions", {})
        r.check(type(subs) is dict and len(subs) <= 16 and bool(subs) == ("spool" in row))
        for name, topics in subs.items():
            r.check(re.fullmatch("[a-z][a-z0-9-]{0,31}", name) and type(topics) is list
                    and topics and len(topics)==len(set(topics)) and set(topics) <= TOPICS)
        if subs:
            root = Path(row["spool"])
            r.check(root.is_absolute())
            if receiver:
                for folder in [root, root/account, *(root/account/name for name in subs)]:
                    r.check(folder.resolve()==folder and not folder.is_symlink())
                    if folder.exists():
                        st = folder.lstat()
                        r.check(stat.S_ISDIR(st.st_mode) and st.st_uid==os.getuid()
                                and stat.S_IMODE(st.st_mode)==0o700)
                r.check(root.exists())


def authenticate(account):
    cfg = settings(account).get("feed")
    if cfg is None:
        return None
    return verify(account, cfg, r.parse(r.read(cfg["path"], 8*1024**2)))


def verify(account, cfg, packet):
    r.fields(packet, "body signature")
    key = serialization.load_pem_public_key(r.read(cfg["trust"], 8192))
    r.check(isinstance(key, Ed25519PublicKey))
    body = packet["body"]
    key.verify(bytes.fromhex(packet["signature"]), r.encode(body))
    r.fields(body, "format tenant revision issued expires clusters")
    r.check(body["format"] == "aevp-clusters/v1" and body["tenant"] == account)
    r.check(all(type(body[k]) is int for k in ("revision","issued","expires"))
            and 0 < body["revision"] < 2**63
            and body["issued"] <= time.time() < body["expires"] <= body["issued"]+3600)
    clusters = body["clusters"]
    r.check(type(clusters) is dict and set(clusters) == set(cfg["clusters"]))
    refs = [set(), set()]
    for cluster in clusters.values():
        r.fields(cluster, "maintenance rollback")
        for dest, field in zip(refs, ("maintenance", "rollback")):
            entry = cluster[field]
            r.fields(entry, "version digests")
            keys = entry["digests"]
            r.check(re.fullmatch(r.VERSION, entry["version"]) and type(keys) is list
                    and keys and all(re.fullmatch(r.SHA, k) for k in keys))
            dest.update(keys)
    return (body["revision"], r.digest(body), body["expires"], len(clusters),
            sorted(refs[0]), sorted(refs[1]), r.digest(clusters))


def feed(db, account, refresh=False):
    old = db.execute("SELECT revision,stamp,clusters,expires,maintenance,rollback_keys FROM media_feed").fetchone()
    state = "Disabled"
    scope = None
    try:
        new = authenticate(account)
        if new:
            if refresh and (not old or new[0] > old[0]):
                db.execute("""INSERT INTO media_feed(revision,stamp,expires,clusters,maintenance,rollback_keys)
                    VALUES (%s,%s,to_timestamp(%s),%s,%s,%s) ON CONFLICT(singleton) DO UPDATE SET
                    revision=excluded.revision,stamp=excluded.stamp,expires=excluded.expires,
                    clusters=excluded.clusters,maintenance=excluded.maintenance,rollback_keys=excluded.rollback_keys
                    WHERE excluded.revision>media_feed.revision""", new[:6])
                return feed(db, account)
            state = "Verified" if old and old[:2] == new[:2] else "Blocked"
            scope = new[6]
        elif old:
            state = "Blocked"
    except REJECT:
        state = "Blocked"
    return dict(state=state, revision=old[0] if old else 0, clusters=old[2] if old else 0,
                expires=old[3].isoformat() if old else None), scope


def tenant(db):
    return {"aevp_a1":"north", "aevp_b2":"south"}[db.execute("SELECT current_database()").fetchone()[0]]


def enqueue(db, kind, ident):
    for name, topics in settings(tenant(db)).get("subscriptions", {}).items():
        if kind in topics:
            db.execute("INSERT INTO media_outbox(alert,subscription) VALUES (%s,%s)", (ident,name))


def publish(folder, packet):
    st = folder.lstat()
    r.check(folder.resolve(strict=True) == folder and stat.S_ISDIR(st.st_mode)
            and st.st_uid == os.getuid() and not st.st_mode & 0o077)
    path = folder / (r.digest(packet)+".json")
    data = r.encode(packet)
    if not os.path.lexists(path):
        with tempfile.NamedTemporaryFile(dir=folder) as tmp:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
            os.link(tmp.name, path)
    r.check(r.read(path, private=True) == data)
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def deliver(db, account):
    cfg = settings(account)
    if not cfg.get("subscriptions"):
        return
    pairs = [(name,kind) for name,topics in cfg["subscriptions"].items() for kind in topics]
    rows = db.execute("""WITH first_pending AS (
        SELECT DISTINCT ON (o.subscription) o.alert,o.subscription
        FROM media_outbox o JOIN media_alerts a ON a.id=o.alert
        JOIN unnest(%s::text[],%s::text[]) s(name,topic)
          ON (o.subscription,a.kind)=(s.name,s.topic)
        WHERE delivered IS NULL ORDER BY o.subscription,o.alert
    )
    SELECT o.alert,o.subscription,a.kind,a.detail,a.created
    FROM first_pending f JOIN media_outbox o USING(alert,subscription)
    JOIN media_alerts a ON a.id=o.alert
    WHERE o.delivered IS NULL AND o.due<=statement_timestamp()
    FOR UPDATE OF o SKIP LOCKED""", tuple(map(list,zip(*pairs))))
    for ident,name,kind,detail,created in rows:
        try:
            publish(Path(cfg["spool"])/account/name,
                    dict(format="aevp-event/v1", tenant=account, subscription=name, id=ident,
                         kind=kind, detail=detail, created=created.isoformat()))
        except REJECT:
            db.execute("""UPDATE media_outbox SET attempts=attempts+1,
                due=clock_timestamp()+interval '5 seconds' * power(2,least(6,attempts))
                WHERE alert=%s AND subscription=%s""", (ident,name))
        else:
            db.execute("""UPDATE media_outbox SET delivered=clock_timestamp()
                WHERE alert=%s AND subscription=%s""", (ident,name))


def status(db):
    account = tenant(db)
    pending,retry,sent = db.execute("""SELECT count(*) FILTER(WHERE delivered IS NULL),
        count(*) FILTER(WHERE delivered IS NULL AND attempts>0),count(delivered) FROM media_outbox""").fetchone()
    return dict(feed=feed(db,account)[0], subscriptions=settings(account).get("subscriptions", {}),
                pending=pending, retry=retry, sent=sent)


def sign(account, source, key_file, serial):
    cfg = settings(account)["feed"]
    dest = Path(cfg["path"])
    st = dest.parent.stat()
    r.check(dest.parent.resolve(strict=True) == dest.parent and not st.st_mode & 0o022 and st.st_uid == os.getuid())
    r.check(all(dest != Path(p).resolve(strict=True) for p in (source, key_file, cfg["trust"])))
    key = serialization.load_pem_private_key(r.read(key_file,8192,private=True),password=None)
    r.check(isinstance(key,Ed25519PrivateKey))
    now = int(time.time())
    body = dict(format="aevp-clusters/v1", tenant=account, revision=int(serial),
                issued=now, expires=now+3600, clusters=r.parse(r.read(source, 8*1024**2)))
    packet = dict(body=body,signature=key.sign(r.encode(body)).hex())
    verify(account,cfg,packet)
    lock = os.open(dest.parent,os.O_DIRECTORY | os.O_RDONLY)
    try:
        fcntl.flock(lock,fcntl.LOCK_EX)
        replace_snapshot(dest,packet)
    finally:
        os.close(lock)


def replace_snapshot(dest,packet):
    account,serial = packet["body"]["tenant"],packet["body"]["revision"]
    if os.path.lexists(dest):
        previous = r.parse(r.read(dest,8*1024**2))["body"]
        r.check(previous["tenant"] == account and previous["revision"] < int(serial))
    data = r.encode(packet)
    r.check(len(data) <= 8*1024**2)
    with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as tmp:
        tmp.write(data)
        tmp.flush()
        os.fsync(tmp.fileno())
    try:
        os.replace(tmp.name,dest)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


if __name__ == "__main__":
    validate(receiver=len(sys.argv)==1)
    if len(sys.argv)>1:
        sign(*sys.argv[1:])
