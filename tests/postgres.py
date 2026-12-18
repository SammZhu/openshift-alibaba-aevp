"""Regression assertions for PostgreSQL. Run only in the dedicated synthetic lab."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "persistence"))
from ledger import (connect, contracts, prepare, advance, locked, migrate, projection,
                    fingerprint)

schemas = contracts()
sample = "apsara-lab"
key = "race-" + uuid.uuid4().hex[:12]


def queue(_):
    with connect() as db:
        prepare(db, schemas, sample, key)


def dispatch(_):
    with connect() as db:
        advance(db, schemas, sample, key, "dispatch")


def rejected(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("expected rejection")


with connect() as db:
    before = fingerprint(db)
    migrate(db)
    assert fingerprint(db) == before
    with db.transaction(force_rollback=True):
        db.execute("UPDATE schema_versions SET checksum='wrong'")
        rejected(lambda: migrate(db))
    with db.transaction(force_rollback=True):
        prepare(db, schemas, sample, key)
    assert before == fingerprint(db)

with ThreadPoolExecutor(max_workers=4) as pool:
    list(pool.map(queue, range(4)))
with connect() as db:
    uid, _, job, status = locked(db, sample, key)
    assert status == "Pending"
    rejected(lambda: advance(db, schemas, sample, key, "observe"))
    with db.transaction(force_rollback=True):
        db.execute("UPDATE runs SET plan_hash='wrong' WHERE run_uid=%s", (uid,))
        rejected(lambda: prepare(db, schemas, sample, key))
    with db.transaction(force_rollback=True):
        db.execute("UPDATE runs SET snapshot=jsonb_set(snapshot,'{assessment,spec,tenant}',to_jsonb('other'::text)) WHERE run_uid=%s", (uid,))
        rejected(lambda: locked(db, sample, key))
    advance(db, schemas, sample, key, "submit")

# Reconnect after the receiver committed its receipt, without the sender's ACK.
with ThreadPoolExecutor(max_workers=4) as pool:
    list(pool.map(dispatch, range(4)))
with connect() as db:
    assert db.execute("SELECT count(*) FROM mock_receipts WHERE job_id=%s", (job["id"],)).fetchone() == (1,)
    with db.transaction(force_rollback=True):
        db.execute("DELETE FROM mock_receipts WHERE job_id=%s", (job["id"],))
        rejected(lambda: advance(db, schemas, sample, key, "observe"))
    advance(db, schemas, sample, key, "observe", "drift")
    assert locked(db, sample, key)[2]["state"] == "Running"
    assert db.execute("SELECT release->'status'->>'phase' FROM releases WHERE job_id=%s",
                      (job["id"],)).fetchone() == ("OutOfSync",)
    advance(db, schemas, sample, key, "observe", "healthy")
    final = fingerprint(db)
    advance(db, schemas, sample, key, "observe", "degraded")
    prepare(db, schemas, sample, key)
    assert fingerprint(db) == final
    assert locked(db, sample, key)[2]["state"] == "Succeeded"
    events = db.execute("SELECT event FROM events WHERE run_uid=%s ORDER BY id", (uid,)).fetchall()
    assert [x[0] for x in events] == ["Queued", "Acknowledged", "GitOps", "GitOps", "Completed"]
    appset, app = db.execute("SELECT application_set,application FROM releases WHERE job_id=%s",
                             (job["id"],)).fetchone()
    assert appset["spec"]["syncPolicy"]["preserveResourcesOnDeletion"]
    assert app["spec"]["destination"]["name"] == sample
    assert app["metadata"]["annotations"]["aevp/hub"] == "hub-private"
    assert projection(db)["verdict"] == "NOT_TESTED"
    with db.transaction(force_rollback=True):
        prepare(db, schemas, "public-lab", key)
        advance(db, schemas, "public-lab", key, "dispatch")
        advance(db, schemas, "public-lab", key, "observe", "degraded")
        assert locked(db, "public-lab", key)[2]["state"] == "Failed"
    with db.transaction(force_rollback=True):
        prepare(db, schemas, "public-lab", key)
        db.execute("""UPDATE runs SET snapshot=jsonb_set(snapshot,'{approval,granted}','false')
                      WHERE sample='public-lab' AND request_key=%s""", (key,))
        advance(db, schemas, "public-lab", key, "dispatch")
        assert locked(db, "public-lab", key)[3] == "Cancelled"

print("PASS: migration drift, rollback, concurrent submissions, lost ACK, revocation, release drift and history")
