"""Per-tenant database fencing and immutable references. Never persist access material."""
import re

from repository import Conflict

STORES = ("PVC", "OCI", "OSS", "S3")


def require(value):
    if not value:
        raise Conflict()


def digests(doc):
    result = set()
    plan = doc["result"].get("deployment", {})
    for item in plan.get("items", []):
        result.update(pair[0] for pair in item["toolchain"]["archives"].values())
        mirror = item["compatibility"]["mirror"]
        if mirror:
            result.add(mirror.removeprefix("sha256:"))
        for report in plan["gate"]["reports"].values():
            release = report.get("releases", {}).get(item["route"]["domain"])
            if report.get("inventory"):
                from readiness import inventory
                stamp,graph=inventory(report)
                require(stamp==report["inventory"])
                result.update(graph[item["route"]["domain"]])
            if release:
                result.add(release.removeprefix("sha256:"))
    return result


def pin(db, frozen, doc):
    for digest in sorted(digests(doc)):
        db.execute("INSERT INTO media_pins VALUES (%s,%s) ON CONFLICT DO NOTHING", (frozen,digest))


def verify_pins(db, frozen, doc):
    expected = digests(doc)
    if expected:
        require(expected == {row[0] for row in db.execute(
            "SELECT digest FROM media_pins WHERE frozen=%s", (frozen,))})


def claim(db, store, digest, holder, refresh=False):
    require(store in STORES and re.fullmatch("[a-f0-9]{64}", digest)
            and re.fullmatch("[a-z0-9-]{1,64}", holder))
    row = db.execute("""
        INSERT INTO media_objects(store,digest,phase,generation,holder,deadline)
        VALUES (%s,%s,'Claimed',1,%s,clock_timestamp()+interval '90 seconds')
        ON CONFLICT (store,digest) DO UPDATE SET
            phase='Claimed',generation=media_objects.generation+1,holder=excluded.holder,
            deadline=clock_timestamp()+interval '90 seconds',observed=NULL,size_bytes=NULL
        WHERE media_objects.phase='Failed' OR media_objects.deadline<=clock_timestamp()
           OR (%s AND media_objects.phase='Ready')
           OR media_objects.observed<=clock_timestamp()-interval '1 hour'
        RETURNING generation""", (store,digest,holder,refresh)).fetchone()
    if row:
        return (store,digest,holder,row[0])
    return None


def locked(db, token):
    require(db.execute("""SELECT 1 FROM media_objects WHERE store=%s AND digest=%s AND holder=%s
        AND generation=%s AND deadline>clock_timestamp() AND phase='Claimed' FOR UPDATE""",token).fetchone())


def renew(db, token):
    locked(db, token)
    db.execute("""UPDATE media_objects SET deadline=clock_timestamp()+interval '90 seconds'
        WHERE store=%s AND digest=%s""",token[:2])


def finish(db, token, size=None, publish=None, manifest=False):
    locked(db, token)
    require(not manifest or (token[0]=='OCI' and size is None))
    require(size is None or (token[0]!='OCI' and type(size) is int and size>0))
    ready = manifest or bool(size)
    if publish:
        require(size and token[0] == "PVC")
        publish()  # Atomic, immutable link under the row lock. Never wait for a download here.
    require(db.execute("""UPDATE media_objects SET phase=%s,size_bytes=%s,holder=NULL,deadline=NULL,
        observed=CASE WHEN %s THEN clock_timestamp() END
        WHERE store=%s AND digest=%s AND generation=%s AND deadline>clock_timestamp() RETURNING 1""",
        ("Ready" if ready else "Failed",size,ready,token[0],token[1],token[3])).fetchone())


def snapshot(db):
    rows = db.execute("""SELECT store, count(*),
        count(*) FILTER(WHERE phase='Ready' AND observed>clock_timestamp()-interval '1 hour'),
        count(*) FILTER(WHERE deadline>clock_timestamp()),
        count(*) FILTER(WHERE phase='Failed'),
        COALESCE(sum(size_bytes) FILTER(WHERE observed>clock_timestamp()-interval '1 hour'),0)
        FROM media_objects GROUP BY store""")
    stats = {s:dict(total=n,ready=r,active=a,failed=f,stale=n-r-a-f,bytes=int(b)) for s,n,r,a,f,b in rows}
    count,plans = db.execute("SELECT count(DISTINCT digest),count(DISTINCT frozen) FROM media_pins").fetchone()
    return dict(stores={k:stats.get(k,dict(total=0,ready=0,active=0,failed=0,stale=0,bytes=0)) for k in STORES},
                protected=count,plans=plans)


def estimate(db, graph, free):
    # Manifest-only OCI probes and remote GET receipts cannot satisfy local file needs.
    ready=dict(db.execute("""SELECT digest,size_bytes FROM media_objects
        WHERE store='PVC' AND phase='Ready' AND digest=ANY(%s)
        AND observed>statement_timestamp()-interval '1 hour'""", (list(graph),)))
    missing={key:size for key,(size,_) in graph.items() if ready.get(key)!=size}
    needed=sum(missing.values())
    reserve=max(missing.values(),default=0)
    return dict(objects=len(graph),missing=len(missing),bytes=needed,scratch=reserve,
                free=free,shortfall=max(0,needed+reserve-free),
                examples=[graph[k][1].rsplit("/",1)[0] for k in sorted(missing,key=missing.get,reverse=True)[:3]])


def preflight(db, wizard, volume):
    from cryptography.exceptions import InvalidSignature
    import shutil
    import readiness
    report=wizard["gate"]["reports"]["payload"]
    if "inventory" not in report:
        return dict(status=report["status"] if report["status"]=="Rejected" else "Missing")
    try:
        stamp,graphs=readiness.inventory(report)
        require(stamp==report["inventory"])
        free=shutil.disk_usage(volume).free
    except (InvalidSignature, ValueError, KeyError, OSError, Conflict):
        return dict(status="Rejected")
    return dict(status="Verified",arch=report["platform"],versions=report["versions"],
                domains={d:estimate(db,g,free) for d,g in graphs.items()})
