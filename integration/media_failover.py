"""Media jobs on the same disposable primary/standby pair as the AAP drill."""
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import psycopg

sys.path.insert(0,str(Path("backend").resolve()))
import media_worker
from ledger import connect
import media_service as service

stage = sys.argv[1]
root = Path(os.environ["PGHOST"])
assert str(root).startswith("/tmp/aevp-")
if stage != "seed":
    assert root.name == "secondary"
    root = root.parent
for account,database in media_worker.DATABASES.items():
    space = SimpleNamespace(account=account,database=database,lab=root)
    ident = "d"*24
    key = "e"*64
    if stage == "seed":
        with connect(database) as db:
            db.execute("""INSERT INTO media_cleanup(id,revision,preview,phase,requester,reviewer,eligible,expires)
                VALUES (%s,%s,jsonb_build_object('digest',%s::text,'size',1),'Approved','alice','bob',
                        now()-interval '1 minute',now()+interval '1 hour')""",(ident,key,key))
            db.execute("INSERT INTO media_checks(id,state) VALUES (%s,'Queued')",(ident,))
            token,_ = service.take(db,space,"old")
            if account == "south":
                db.execute("UPDATE media_checks SET state='Committing' WHERE id=%s",(ident,))
                db.execute("""INSERT INTO media_objects(store,digest,phase,generation,observed,size_bytes)
                    VALUES ('PVC',%s,'Ready',1,now(),1)""",(key,))
    elif stage == "readonly":
        try:
            service.cycle(space,"early")
        except psycopg.errors.ReadOnlySqlTransaction:
            continue
        raise AssertionError("standby accepted maintenance work")
    else:
        assert stage == "recover"
        with connect(database) as db:
            task = service.take(db,space,"new")
            if account == "north":
                assert task[0] == (ident,"new",2)
                try:
                    service.fence(db,(ident,"old",1),"Verifying",1)
                except service.pool.Conflict:
                    pass
                else:
                    raise AssertionError("stale owner")
                service.close(db,ident,"Interrupted","Recheck")
            else:
                assert not task
                assert service.summary(db)["checks"][ident]["state"] == "Interrupted"
                assert db.execute("SELECT phase FROM media_objects WHERE store='PVC' AND digest=%s",(key,)).fetchone()==("Failed",)
                assert not service.take(db,space,"third")
print("PASS: maintenance failover", stage)
