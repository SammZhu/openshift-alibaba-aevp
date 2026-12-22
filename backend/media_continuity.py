"""Authenticated cluster inventory and durable tenant-scoped offline notifications."""
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import statistics
import sys
import tempfile
import time

from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

import releases as r
import media_checkpoint
import media_gateway

REJECT = (OSError, ValueError, TypeError, KeyError, InvalidSignature, UnsupportedAlgorithm,
          OverflowError, RecursionError, RuntimeError, IndexError, AttributeError)
TOPICS = {"Water", "Feed", "Recovery", "Cleanup", "Checkpoint", "Backlog"}


def settings(account):
    return json.loads(os.getenv("AEVP_CONTINUITY") or "{}").get(account, {})


def validate(receiver=False):
    cfg = r.parse(os.environ["AEVP_CONTINUITY"])
    r.check(type(cfg) is dict and set(cfg) <= {"north", "south"})
    for account,row in cfg.items():
        r.check(type(row) is dict and set(row) <= {"feed", "subscriptions", "spool", "acm", "checkpoint", "gateway", "retentionDays", "perSecond", "offsite", "reconciliation", "backlog", "historyDigest", "heartbeat", "watch", "transfer", "route", "share", "pilot", "sentinel", "shareTrust", "custody", "demo", "evidence"})
        for name in ("heartbeat","watch","transfer","route","share","pilot","sentinel","shareTrust","demo"):
            if name in row:
                r.check(Path(row[name]).is_absolute())
        if "custody" in row:
            vault = row["custody"]
            r.fields(vault,"directory trust anchor ledger" if "ledger" in vault else "directory trust anchor")
            if "ledger" in vault:
                r.check(Path(vault["ledger"]).is_absolute())
            r.check(all(Path(vault[k]).is_absolute() for k in ("directory","trust"))
                    and re.fullmatch(r.SHA,vault["anchor"]))
        if "evidence" in row:
            proof = row["evidence"]
            r.check(set(proof) in (set("arch revision kit proof builder".split()),
                set("arch revision kit proof builder witness before baseline".split()),
                set("arch revision kit proof builder witness before baseline after observation".split())))
            r.check(all(Path(proof[k]).is_absolute() for k in ("builder","proof","before","after","witness") if k in proof))
        if "feed" in row:
            f = row["feed"]
            r.fields(f, "path trust clusters")
            r.check(all(Path(f[k]).is_absolute() for k in ("path","trust")))
            r.check(type(f["clusters"]) is list and 0 < len(f["clusters"]) <= 4096
                    and len(f["clusters"]) == len(set(f["clusters"]))
                    and all(re.fullmatch("(public|apsara)/[a-z0-9][a-z0-9.-]{0,127}", v)
                            for v in f["clusters"]))
        if "acm" in row:
            import media_acm
            media_acm.mapping(row["acm"])
            r.check(set(row["acm"]["bindings"])==set(row["feed"]["clusters"]) and "checkpoint" in row)
        if "reconciliation" in row:
            r.check(Path(row["reconciliation"]).is_absolute())
        if "offsite" in row:
            r.check("checkpoint" in row and Path(row["offsite"]).is_absolute()
                    and row["offsite"]!=row["checkpoint"]["directory"])
        if "checkpoint" in row:
            r.check("feed" in row)
            r.fields(row["checkpoint"],"directory trust")
            if receiver:
                media_checkpoint.validate(row["checkpoint"])
        subs = row.get("subscriptions", {})
        r.check(type(subs) is dict and len(subs) <= 16 and int("spool" in row)+int("gateway" in row)==int(bool(subs)))
        for name, topics in subs.items():
            r.check(re.fullmatch("[a-z][a-z0-9-]{0,31}", name) and type(topics) is list
                    and topics and len(topics)==len(set(topics)) and set(topics) <= TOPICS)
        if "gateway" in row:
            r.check(subs)
            media_gateway.validate(row["gateway"])
        if "historyDigest" in row:
            r.check("checkpoint" in row and re.fullmatch(r.SHA,row["historyDigest"]))
        if "backlog" in row:
            limits = row["backlog"]
            r.fields(limits,"ageSeconds pending attempts")
            r.check("gateway" in row and all(type(i) is int for i in limits.values())
                    and 60<=limits["ageSeconds"]<=604800 and 1<=limits["pending"]<=100000
                    and 2<=limits["attempts"]<=100)
        if "perSecond" in row:
            r.check("gateway" in row and type(row["perSecond"]) is int and 1<=row["perSecond"]<=10)
        if "retentionDays" in row:
            r.check("gateway" in row and type(row["retentionDays"]) is int and 1<=row["retentionDays"]<=3650)
        if "spool" in row:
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
    acm = settings(account).get("acm")
    r.check(body["format"] == ("aevp-acm/v1" if acm else "aevp-clusters/v1") and body["tenant"] == account)
    r.check(all(type(body[k]) is int for k in ("revision","issued","expires"))
            and 0 < body["revision"] < 2**63
            and body["issued"] <= time.time() < body["expires"] <= body["issued"]+3600)
    clusters = body["clusters"]
    r.check(type(clusters) is dict and set(clusters) == set(cfg["clusters"]))
    if acm:
        import media_acm
        media_acm.compare(acm,clusters)
    refs = [set(), set()]
    for cluster in clusters.values():
        r.fields(cluster, "uid arch maintenance rollback" if acm else "maintenance rollback")
        for dest, field in zip(refs, ("maintenance", "rollback")):
            entry = cluster[field]
            r.fields(entry, "version digests inventory release" if acm else "version digests")
            keys = entry["digests"]
            r.check(re.fullmatch(r.VERSION, entry["version"]) and type(keys) is list
                    and keys and all(re.fullmatch(r.SHA, k) for k in keys))
            dest.update(keys)
    return (body["revision"], r.digest(body), body["expires"], len(clusters),
            sorted(refs[0]), sorted(refs[1]), r.digest(clusters))


def feed(db, account, refresh=False):
    old = db.execute("SELECT revision,stamp,clusters,expires FROM media_feed").fetchone()
    state = "Disabled"
    scope = None
    row = settings(account)
    checkpoint = row.get("checkpoint")
    guard = "Missing" if checkpoint else "Disabled"
    try:
        new = authenticate(account)
        if new:
            if checkpoint:
                r.check(media_checkpoint.current(account,checkpoint)==new[:2])
                if "offsite" in row:
                    mirror = dict(checkpoint,directory=row["offsite"])
                    r.check(not Path(row["offsite"]).samefile(checkpoint["directory"]))
                    r.check(media_checkpoint.current(account,mirror)==new[:2])
                patrol = media_checkpoint.health(db,row)
                r.check(patrol["state"]=="Healthy" and patrol["revision"]==new[0])
                guard = "Matched"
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
    return dict(state=state, guard=guard, offsite="offsite" in row, source="ACM" if "acm" in row else "File",
                revision=old[0] if old else 0, clusters=old[2] if old else 0,
                expires=old[3].isoformat() if old else None), scope


def tenant(db):
    return {"aevp_a1":"north", "aevp_b2":"south"}[db.execute("SELECT current_database()").fetchone()[0]]


def enqueue(db, kind, ident):
    cfg = settings(tenant(db))
    route = cfg.get("gateway",{}).get("origin")
    for name, topics in cfg.get("subscriptions", {}).items():
        if kind in topics:
            db.execute("INSERT INTO media_outbox(alert,subscription,gateway) VALUES (%s,%s,%s)",
                       (ident,name,r.digest(route) if route else None))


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
    if "gateway" in cfg:
        return  # Dedicated dispatchers own HTTPS.
    pairs = [(name,kind) for name,topics in cfg["subscriptions"].items() for kind in topics]
    rows = db.execute("""WITH first_pending AS (
        SELECT DISTINCT ON (o.subscription) o.alert,o.subscription
        FROM media_outbox o JOIN media_alerts a ON a.id=o.alert
        JOIN unnest(%s::text[],%s::text[]) s(name,topic)
          ON (o.subscription,a.kind)=(s.name,s.topic)
        WHERE delivered IS NULL AND gateway IS NULL ORDER BY o.subscription,o.alert
    )
    SELECT o.alert,o.subscription,a.kind,a.detail,a.created
    FROM first_pending f JOIN media_outbox o USING(alert,subscription)
    JOIN media_alerts a ON a.id=o.alert
    WHERE o.delivered IS NULL AND o.due<=statement_timestamp()
    FOR UPDATE OF o SKIP LOCKED""", tuple(map(list,zip(*pairs))))
    for ident,name,kind,detail,created in rows:
        try:
            packet = dict(format="aevp-event/v1", tenant=account, subscription=name, id=ident,
                          kind=kind, detail=detail, created=created.isoformat())
            publish(Path(cfg["spool"])/account/name,packet)
        except REJECT:
            db.execute("""UPDATE media_outbox SET attempts=attempts+1,
                due=clock_timestamp()+interval '5 seconds' * power(2,least(6,attempts))
                WHERE alert=%s AND subscription=%s""", (ident,name))
        else:
            db.execute("""UPDATE media_outbox SET delivered=clock_timestamp()
                WHERE alert=%s AND subscription=%s""", (ident,name))


def measurements():
    path = os.getenv("AEVP_MEDIA_MEASUREMENTS")
    if not path:
        return None
    try:
        doc = r.parse(r.read(path,4096))
        schema = "format synthetic files bytes hardlinks writeSeconds scanSeconds verifySeconds rtoSeconds rpoSeconds lostCanaries"
        timings = ["writeSeconds","scanSeconds","verifySeconds","rtoSeconds","rpoSeconds"]
        if doc["format"] in ("aevp-recovery/v2","aevp-recovery/v3"):
            extra = ["transferSeconds","restoreSeconds","rehashSeconds","switchSeconds","restartSeconds"]
            schema += " restoredFiles transport "+" ".join(extra)
            timings += extra
            r.check(doc["transport"] in ("local","ssh") and type(doc["restoredFiles"]) is int
                    and doc["restoredFiles"]==doc["files"] and doc["hardlinks"]==(doc["files"]+9)//10)
        else:
            r.check(doc["format"]=="aevp-recovery/v1")
        if doc["format"]=="aevp-recovery/v3":
            schema += " rateMiB parts resumedBytes rebuildSeconds rounds minimum median maximum"
            timings += ["rebuildSeconds","minimum","median","maximum"]
            r.check(type(doc["rateMiB"]) is int and 1<=doc["rateMiB"]<=512 and type(doc["parts"]) is int
                    and doc["parts"]==(doc["bytes"]+16777215)//16777216)
            rows = doc["rounds"]
            r.check(type(rows) is list and 1<=len(rows)<=5)
            for row in rows:
                r.fields(row,"resumedBytes rebuildSeconds "+" ".join(extra))
                r.check(type(row["resumedBytes"]) is int and 0<=row["resumedBytes"]<=doc["bytes"])
                r.check(all(type(row[k]) in (float,int) and 0<=row[k]<10**8 for k in extra+["rebuildSeconds"]))
            times = [s["rebuildSeconds"] for s in rows]
            r.check(all(doc[k]==v for k,v in rows[0].items()) and type(doc["resumedBytes"]) is int
                    and [min(times),statistics.median(times),max(times)]==[doc["minimum"],doc["median"],doc["maximum"]])
        r.fields(doc,schema)
        r.check(doc["synthetic"] is True)
        for field in ("files","bytes","hardlinks","lostCanaries"):
            r.check(type(doc[field]) is int and 0<=doc[field]<2**53)
        for field in timings:
            r.check(type(doc[field]) in (float,int) and 0<=doc[field]<10**8)
        r.check(10000<=doc["files"]<=100000 and doc["bytes"]==4096*doc["files"])
        return doc
    except REJECT:
        return {"rejected":True}


def reconciliation(account,cfg):
    if "reconciliation" not in cfg:
        return None
    try:
        row = r.parse(r.read(cfg["reconciliation"],16*1024**2,private=True))
        schema = "format tenant inventory checked public apsara common both consistent"
        if row["format"]=="aevp-reconcile/v2":
            schema += " differences"
            r.fields(row["differences"],"public apsara")
            for domain,diffs in row["differences"].items():
                r.fields(diffs,"missing extra corrupt")
                for key,items in diffs.items():
                    r.check(type(items) is list and len(items)==row[domain][key] and items==sorted(set(items))
                            and all(re.fullmatch(("(?:name:)?" if key=="extra" else "")+r.SHA,i) for i in items))
                    diffs[key]=items[:5]
        else:
            r.check(row["format"]=="aevp-reconcile/v1")
        r.fields(row,schema)
        r.check(row["tenant"]==account
                and re.fullmatch(r.SHA,row["inventory"]) and type(row["checked"]) is int
                and 0<=time.time()-row["checked"]<3600)
        for key in ("common","both"):
            r.check(type(row[key]) is int and 0<=row[key]<2**53)
        ok = row["common"]==row["both"]
        for domain in ("public","apsara"):
            d = row[domain]
            r.fields(d,"expected valid missing extra corrupt")
            r.check(all(type(n) is int and 0<=n<2**53 for n in d.values())
                    and d["expected"]==d["valid"]+d["missing"]+d["corrupt"]>0
                    and row["both"]<=row["common"]<=d["expected"] and row["both"]<=d["valid"])
            ok = ok and not (d["missing"]+d["extra"]+d["corrupt"])
        r.check(row["consistent"] is ok)
        return row
    except REJECT:
        return {"rejected":True}


def operations(account,cfg):
    import media_watch
    import media_transfer
    import media_route
    import media_journal
    import media_share
    import media_custody
    import demo_kit
    import pilot_readiness
    from repository import Conflict
    result = {}
    for name,file,kind,view in (("watch",account+".watch","watch",media_watch.view),
                                ("sentinel",account+".watch","watch",lambda data: media_watch.view(data,"sentinel")),
                                ("transfer","progress","copy",media_transfer.view),
                                ("route","route","route",media_route.view)):
        if name in cfg:
            try:
                result[name] = view(media_journal.load(Path(cfg[name])/file,account,kind))
            except REJECT:
                result[name] = dict(rejected=True)
    if "evidence" in cfg:
        import demo_evidence
        try:
            result["evidence"] = demo_evidence.view(account,cfg["evidence"])
        except REJECT:
            result["evidence"] = dict(rejected=True)
    if "custody" in cfg:
        vault = cfg["custody"]
        try:
            seal = media_custody.archive_view(Path(vault["directory"]),account,vault["trust"],
                                               vault["anchor"],head_only=True)
            if "ledger" in vault:
                import media_ledger
                try:
                    seal["sequence"] = media_ledger.state(Path(vault["ledger"]),account,vault["anchor"],seal["key"])
                except REJECT:
                    seal["sequence"] = 0
            result["custody"] = dict(seal,matched=seal["head"]==result.get("route",{}).get("head"))
        except REJECT:
            result["custody"] = dict(rejected=True)
    for name,kind,view in (("demo","demo",demo_kit.view),("share","shared",media_share.view),("pilot","pilot",pilot_readiness.view)):
        if name in cfg:
            try:
                data = media_journal.load(Path(cfg[name]),account,kind)
                if name=="share" and data["mode"]=="Pair":
                    data = media_custody.pair(Path(cfg[name]),account,cfg["shareTrust"])
                result[name] = view(data)
            except REJECT+(Conflict,):
                result[name] = dict(rejected=True)
    return result


def status(db):
    import media_dispatch
    account = tenant(db)
    cfg = settings(account)
    pending,retry,sent,acked = db.execute("""SELECT count(*) FILTER(WHERE delivered IS NULL),
        count(*) FILTER(WHERE delivered IS NULL AND attempts>0 AND (lease IS NULL OR due<=now() OR attempts>1)),count(delivered),count(acknowledgement) FROM media_outbox""").fetchone()
    return dict(operations=operations(account,cfg),patrol=media_checkpoint.health(db,cfg),feed=feed(db,account)[0], subscriptions=settings(account).get("subscriptions", {}),
                pending=pending,retry=retry,sent=sent,acked=acked,gateway="gateway" in cfg,
                retentionDays=cfg.get("retentionDays"),measurements=measurements(),
                reconciliation=reconciliation(account,cfg),dispatch=media_dispatch.monitor(db),perSecond=cfg.get("perSecond",2) if "gateway" in cfg else None)


def sign(account, source, key_file, serial):
    cfg = settings(account)["feed"]
    dest = Path(cfg["path"])
    st = dest.parent.stat()
    r.check(dest.parent.resolve(strict=True) == dest.parent and not st.st_mode & 0o022 and st.st_uid == os.getuid())
    r.check(all(dest != Path(p).resolve(strict=True) for p in (source, key_file, cfg["trust"])))
    key = serialization.load_pem_private_key(r.read(key_file,8192,private=True),password=None)
    r.check(isinstance(key,Ed25519PrivateKey))
    now = int(time.time())
    body = dict(format="aevp-acm/v1" if settings(account).get("acm") else "aevp-clusters/v1",
                tenant=account, revision=int(serial),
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
