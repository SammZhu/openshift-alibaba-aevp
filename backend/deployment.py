"""Tenant-local deployment checkpoints and fixed offline executor dispatch."""
from bootstrap import digest
from ledger import connect
from repository import Conflict
import install_gate
import install_guard as guard


def enqueue(db, ident, frozen, doc):
    for item in doc["result"]["deployment"]["items"]:
        intent = digest([doc["account"], ident, frozen, item])
        db.execute("""INSERT INTO deployment_targets(execution,name,intent,provider,state)
                      VALUES (%s,%s,%s,%s,'Queued')""",
                   (ident, item["name"], intent, item["route"]["executor"]))


def results(db, ident):
    return [dict(name=name, provider=provider, state=state, completed=n, intent=intent, workflow=remote,
                 jobs=[remote*10+i for i in range(n)] if remote else [],
                 started=start.isoformat() if start else None, updated=end.isoformat(), worker=node)
            for name,provider,state,n,intent,remote,start,end,node in db.execute("""
                SELECT name,provider,state,completed,intent,remote,started,updated,worker
                FROM deployment_targets WHERE execution=%s ORDER BY name""", (ident,))]


def history(db):
    return [dict(id=ident, phase=phase, frozen=frozen, targets=results(db, ident), logs=logs,
                 plan=doc["result"]["deployment"], monthlyFen=doc["result"]["monthlyFen"])
            for ident,phase,frozen,logs,doc in db.execute("""
                SELECT e.id,e.phase,f.digest,e.logs,f.manifest FROM executions e
                JOIN frozen_plans f ON e.request_key='install-'||f.digest
                WHERE EXISTS (SELECT 1 FROM deployment_targets t WHERE t.execution=e.id)
                ORDER BY (e.phase IN ('Running','Queued','Cancelling')) DESC,e.created_at DESC LIMIT 20""")]


def finish(db, ident, phase):
    # Leave completed siblings untouched. Cancel the receiver too, including after a restart.
    db.execute("""UPDATE mock_workflows SET status='canceled' WHERE status IN ('pending','running')
                  AND intent IN (SELECT intent FROM deployment_targets WHERE execution=%s)""", (ident,))
    db.execute("""UPDATE deployment_targets SET state=%s,updated=clock_timestamp()
                  WHERE execution=%s AND state IN ('Queued','Running','Reconciling')""", (phase,ident))


def prepare_retry(db, ident):
    # Only a confirmed cancellation/failure can start a new mock workflow.
    for row in results(db, ident):
        if row["state"] == "Succeeded":
            continue
        if row["provider"] == "AAP":
            old = db.execute("SELECT status FROM mock_workflows WHERE intent=%s", (row["intent"],)).fetchone()
            if old and old[0] not in ("canceled","failed","successful"):
                raise Conflict()
            if old and old[0] != "successful":
                # Keep the receiver history; the new attempt uses a new durable intent.
                db.execute("""UPDATE deployment_targets SET remote=NULL,completed=0,
                              intent=%s WHERE execution=%s AND name=%s""",
                           (digest([row["intent"], "retry"]), ident, row["name"]))
        db.execute("""UPDATE deployment_targets SET state='Queued',updated=clock_timestamp()
                      WHERE execution=%s AND name=%s""", (ident,row["name"]))


def perform(worker, ident, frozen, doc):
    from execution import run_local
    from automation_lab import dispatch, capture
    space = worker.space
    failed = False
    plan = doc["result"]["deployment"]
    if len(plan["items"]) != 1:
        raise Conflict()
    guard.admit(plan["mode"], plan["gate"])
    for item in plan["items"]:
        if worker.cancelled(ident):
            return "Cancelled"
        name = item["name"]
        with worker.lock, connect(space.database) as db:
            worker.owned(db, ident)
            install_gate.check_hold(db, space, ident, frozen)
            row = next(r for r in results(db, ident) if r["name"] == name)
            if row["provider"] != item["route"]["executor"]:
                raise Conflict()
            if row["state"] == "Succeeded":
                continue
            db.execute("""UPDATE deployment_targets SET state='Running',worker=%s,started=clock_timestamp(),
                          updated=clock_timestamp() WHERE execution=%s AND name=%s""", (worker.node,ident,name))

        def update(remote, count, state):
            with worker.lock, connect(space.database) as db:
                if worker.owned(db, ident) == "Running":
                    install_gate.check_hold(db, space, ident, frozen)
                changed = db.execute("""UPDATE deployment_targets SET completed=%s,state=%s,
                        remote=coalesce(remote,%s),updated=clock_timestamp()
                        WHERE execution=%s AND name=%s AND completed<=%s AND (remote IS NULL OR remote=%s)""",
                        (count,state,remote,ident,name,count,remote))
                if changed.rowcount != 1:
                    raise Conflict()
                if row["provider"] == "Local":
                    db.execute("""UPDATE executions SET logs=array_append(logs,
                        to_char(clock_timestamp() AT TIME ZONE 'UTC','HH24:MI:SS') || ' UTC ' || %s),
                        updated_at=clock_timestamp() WHERE id=%s""", (f"{name} · {count}/6",ident))

        def recheck():
            with worker.lock, connect(space.database) as db:
                if worker.owned(db, ident) != "Running":
                    raise Conflict()
                install_gate.check_hold(db, space, ident, frozen)

        def stopped():
            return worker.cancelled(ident)

        try:
            guard.validate_route(item, plan["gate"], plan["pins"])
            with guard.workspace(space, item, frozen, ident) as work:
                update.capture = capture(space, row['intent'], work)
                def local_run():
                    if row["completed"] == 6:
                        return "Passed"
                    def start(cancel):
                        return run_local(item, row["intent"], row["completed"], cancel, update,
                                         work, plan["gate"], plan["localPlay"])
                    from pathlib import Path
                    if space.account == "north" and Path(__file__).with_name("lite-linked").exists():
                        from task_lease import linked
                        return linked(connect, space, ident, worker.claim, row["intent"], stopped, start)
                    return start(stopped)
                outcome = dispatch(space,item,row["intent"],frozen,stopped,update,recheck,local_run)
        except Exception:
            outcome = "Failed"
        if stopped():
            return "Cancelled"
        with worker.lock, connect(space.database) as db:
            worker.owned(db, ident)
            install_gate.check_hold(db, space, ident, frozen)
            if outcome == "Passed":
                updated = db.execute("""UPDATE deployment_targets SET state='Succeeded',updated=clock_timestamp()
                                      WHERE execution=%s AND name=%s AND completed=6
                                      AND (provider='Local' OR remote IS NOT NULL)""", (ident,name))
                if updated.rowcount != 1:
                    raise Conflict()
            else:
                failed = True
                db.execute("""UPDATE deployment_targets SET state='Failed',updated=clock_timestamp()
                              WHERE execution=%s AND name=%s""", (ident,name))
    return "Deployment check failed" if failed else "Passed"
