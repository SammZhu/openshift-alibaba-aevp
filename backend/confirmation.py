"""Final offline change review, distinct from plan approval and site authorization."""
from bootstrap import digest
from repository import Conflict


def preview(key, doc):
    plan = doc["result"]["deployment"]
    targets = [dict(name=t["name"], domain=t["route"]["domain"], executor=t["route"]["executor"],
                    compatibility=t.get("compatibility"), version=t["version"], targetArch=t.get("targetArch"), toolchain=t.get("toolchain"),
                    region=t["region"], vpc=t["vpc"], workers=t["workers"], ccm=t["ccm"],
                    disk=t["driver"]["spec"]["disk"]["enabled"], nas=t["driver"]["spec"]["nas"]["enabled"])
               for t in plan["items"]]
    changes = dict(frozen=key, targets=targets, monthlyFen=doc["result"]["monthlyFen"],
                   mode="Simulation", writes=0, live=False)
    return dict(changes, digest=digest(changes))


def current(db, key, doc, actor):
    value = preview(key, doc)
    attempt = db.execute("SELECT count(*)+1 FROM installation_attempts WHERE frozen=%s",(key,)).fetchone()[0]
    value["attempt"] = attempt
    value["digest"] = digest([value["digest"],attempt])
    row = db.execute("""SELECT confirmed + interval '5 minutes' FROM deployment_confirmations
        WHERE frozen=%s AND attempt=%s AND actor=%s AND preview=%s AND consumed IS NULL
          AND clock_timestamp() BETWEEN confirmed AND confirmed + interval '5 minutes'""",
        (key,attempt,actor,value["digest"])).fetchone()
    return dict(value, expires=row[0].isoformat() if row else None)


def confirm(db, key, doc, actor, expected):
    value = current(db,key,doc,actor)
    if expected != value["digest"]:
        raise Conflict()
    db.execute("""INSERT INTO deployment_confirmations(frozen,attempt,actor,preview)
        VALUES (%s,%s,%s,%s) ON CONFLICT (frozen,attempt) DO UPDATE
        SET confirmed=clock_timestamp(), actor=excluded.actor, preview=excluded.preview
        WHERE deployment_confirmations.consumed IS NULL""", (key,value["attempt"],actor,expected))


def consume(db, key, doc, actor):
    value = current(db,key,doc,actor)
    if not value["expires"]:
        raise Conflict()
    result = db.execute("""UPDATE deployment_confirmations SET consumed=clock_timestamp()
        WHERE frozen=%s AND attempt=%s AND actor=%s AND preview=%s AND consumed IS NULL
        AND confirmed + interval '5 minutes' > clock_timestamp()""",(key,value["attempt"],actor,value["digest"]))
    if result.rowcount != 1:
        raise Conflict()
