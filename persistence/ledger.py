"""Single-transaction storage operations for the offline Operator."""
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "operator"))
from contract import check, contracts, load_sample, require  # noqa: E402

SCOPE = ("retail", "retail-demo")
TABLES = ("schema_versions", "runs", "jobs", "outbox", "mock_receipts", "releases", "events")


def connect(database="aevp"):
    host = os.environ["PGHOST"]
    require(host.startswith("/tmp/aevp-") and re.fullmatch(r"aevp(_[a-f0-9]+)?", database),
            "only the isolated lab is supported")
    return psycopg.connect(host=host, port=5432, dbname=database, user="aevp",
                           connect_timeout=5, options="-c search_path=public -c lock_timeout=10s")


def migrate(db):
    db.execute("SELECT pg_advisory_xact_lock(921571)")
    db.execute("CREATE TABLE IF NOT EXISTS schema_versions (version text PRIMARY KEY, checksum text NOT NULL)")
    versions = dict(db.execute("SELECT * FROM schema_versions"))
    for file in sorted((ROOT / "persistence/migrations").glob("*.sql")):
        sql = file.read_bytes()
        checksum = hashlib.sha256(sql).hexdigest()
        if file.name in versions:
            require(versions.pop(file.name) == checksum, "migration checksum drift")
        else:
            db.execute(sql.decode())
            db.execute("INSERT INTO schema_versions VALUES (%s,%s)", (file.name, checksum))
    require(not versions, "unknown migrations")


def invoke(validators, **payload):
    result = json.loads(subprocess.run(
        ["node", str(ROOT / "operator/durable.cjs")], input=json.dumps(payload),
        text=True, check=True, capture_output=True, timeout=10).stdout)
    state = result["state"]
    check(validators, [state[k] for k in ("assessment", "plan", "run", "report")])
    for key in ("delivery", "release"):
        for pair in [state["intent"], result.get("gitops", state["intent"])]:
            doc = pair[key]
            validators[{"delivery": "ApplicationDelivery", "release": "ApplicationRelease"}[key]].validate(doc)
    return result


def event(db, uid, name, phase):
    db.execute("INSERT INTO events (tenant,namespace,run_uid,event,phase) VALUES (%s,%s,%s,%s,%s)",
               (*SCOPE, uid, name, phase))


def prepare(db, validators, sample, key, revision=None, route=None):
    docs = load_sample(validators, sample)
    if route and route["fleet"] == "Direct":
        docs[0]["spec"]["target"].update(hub="direct", uid=route["uid"])
    state = invoke(validators, docs=docs, action="prepare", key=key, revision=revision, route=route)["state"]
    require(state["run"]["status"]["phase"] == "Running", "unapproved target")
    uid = state["run"]["metadata"]["uid"]
    job = state.pop("job")
    inserted = db.execute("""
        INSERT INTO runs VALUES (%s,%s,%s,%s,%s,%s,%s)
        ON CONFLICT DO NOTHING RETURNING run_uid
        """, (*SCOPE, uid, sample, key, job["planDigest"], Jsonb(state))).fetchone()
    if not inserted:
        existing = locked(db, sample, key)
        require(existing[0] == uid and existing[2]["planDigest"] == job["planDigest"],
                "idempotency key reused with changed intent")
        return existing[3] == "Pending" and existing[2]["state"] == "Running"
    db.execute("INSERT INTO jobs VALUES (%s,%s,%s,%s,%s,%s)",
               (*SCOPE, uid, job["id"], job["planDigest"], job["state"]))
    db.execute("INSERT INTO outbox VALUES (%s,'Pending')", (job["id"],))
    event(db, uid, "Queued", job["state"])
    return True


def locked(db, sample, key):
    row = db.execute("""
        SELECT r.run_uid,r.snapshot,j.job_id,j.plan_digest,j.phase,o.state,r.plan_hash
        FROM runs r JOIN jobs j USING (tenant,namespace,run_uid)
        JOIN outbox o USING (job_id)
        WHERE tenant=%s AND namespace=%s AND sample=%s AND request_key=%s FOR UPDATE
        """, (*SCOPE, sample, key)).fetchone()
    require(row, "missing run, job or outbox record")
    uid, state, job_id, plan, phase, sent, original = row
    run = state["run"]
    require(run["metadata"]["uid"] == uid and run["metadata"]["namespace"] == SCOPE[1]
            and state["assessment"]["spec"]["tenant"] == SCOPE[0]
            and run["metadata"]["name"] == sample and run["status"]["jobID"] == job_id
            and run["status"]["planDigest"] == plan == original and run["status"]["phase"] == phase,
            "inconsistent job identity")
    return uid, state, dict(id=job_id, runUID=uid, planDigest=plan, state=phase), sent


def advance(db, validators, sample, key, action, observation="healthy"):
    uid, state, job, sent = locked(db, sample, key)
    if job["state"] != "Running":
        return
    job_id = job["id"]
    state["job"] = job
    if action == "observe":
        require(sent == "Sent", "job not dispatched")
    if sent == "Sent":
        require(db.execute("SELECT 1 FROM mock_receipts WHERE job_id=%s", (job_id,)).fetchone(),
                "missing executor receipt")
    result = invoke(validators, saved=state, action=action, observation=observation)
    updated = result["state"]
    current = updated.pop("job")
    require(current["id"] == job_id and current["planDigest"] == job["planDigest"], "job drift")
    phase = current["state"]
    if phase == "Running" and action in ("submit", "dispatch"):
        # The simulated receiver deduplicates retries, including after losing the acknowledgement.
        db.execute("INSERT INTO mock_receipts (job_id) VALUES (%s) ON CONFLICT DO NOTHING", (job_id,))
        if action == "dispatch" and sent == "Pending":
            db.execute("UPDATE outbox SET state='Sent' WHERE job_id=%s", (job_id,))
            event(db, uid, "Acknowledged", phase)
    if phase == "Cancelled":
        db.execute("UPDATE outbox SET state='Cancelled' WHERE job_id=%s", (job_id,))
    if "gitops" in result:
        g = result["gitops"]
        changed = db.execute("""
            INSERT INTO releases VALUES (%s,%s,%s,%s,%s)
            ON CONFLICT (job_id) DO UPDATE SET application=excluded.application, release=excluded.release
            WHERE releases.release IS DISTINCT FROM excluded.release RETURNING job_id
            """, (job_id, *(Jsonb(g[k]) for k in ("applicationSet", "application", "delivery", "release"))))
        if changed.fetchone():
            event(db, uid, "GitOps", g["release"]["status"]["phase"])
    if phase != job["state"]:
        db.execute("UPDATE jobs SET phase=%s WHERE job_id=%s", (phase, job_id))
        db.execute("UPDATE runs SET snapshot=%s WHERE tenant=%s AND namespace=%s AND run_uid=%s",
                   (Jsonb(updated), *SCOPE, uid))
        event(db, uid, "Completed", phase)


def fingerprint(db):
    rows = {}
    # Keep pre-002 archive fingerprints verifiable before applying migrations.
    tables = TABLES
    for name in ("bootstrap", "registrations", "executions", "inventories", "credential_versions", "assessments",
                 "spending_limits", "frozen_plans", "installation_attempts", "linked_evidence",
                 "deployment_targets", "mock_workflows", "deployment_confirmations", "site_events", "site_runs", "site_usage", "field_reviews", "site_agent_reports", "media_objects", "media_pins", "media_batches", "media_usage", "media_cleanup",
                 "media_checks", "media_windows", "media_alerts", "media_dependencies", "media_capacity_sample", "media_transfers",
                 "media_feed", "media_outbox", "media_totals", "media_dispatch", "media_redrives", "media_patrol", "fleet_groups"):
        if db.execute("SELECT to_regclass(%s)", ("public."+name,)).fetchone()[0]:
            tables += (name,)
    for table in tables:
        rows[table] = sorted(r[0] for r in db.execute(
            f"SELECT to_jsonb(t)::text FROM {table} t"))
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


def projection(db):
    rows = db.execute("""
        SELECT sample,request_key,job_id,j.phase,o.state,r.snapshot,l.release
        FROM runs r JOIN jobs j USING (tenant,namespace,run_uid)
        JOIN outbox o USING (job_id) LEFT JOIN releases l USING (job_id)
        WHERE tenant=%s AND namespace=%s ORDER BY sample,request_key
        """, SCOPE)
    result = []
    for sample, key, job_id, phase, outbox, snapshot, release in rows:
        result.append(dict(sample=sample, request=key, job=job_id, phase=phase, dispatch=outbox,
                           hub=snapshot["assessment"]["spec"]["target"]["hub"],
                           gitops=release["status"] if release else None))
    return dict(format="aevp-ledger/v1", tenant=SCOPE[0], namespace=SCOPE[1], jobs=result,
                verdict="NOT_TESTED", liveEvidence=False)


if __name__ == "__main__":
    action, sample, key, observation, database = sys.argv[1:]
    require(action in ("migrate", "prepare", "submit", "dispatch", "observe", "export", "fingerprint"),
            "unknown operation")
    require(re.fullmatch("[a-z][a-z0-9-]{0,30}", key) and sample in ("public-lab", "apsara-lab")
            and observation in ("healthy", "drift", "degraded"), "unsupported fixture")
    with connect(database) as db:
        if action == "migrate":
            migrate(db)
        elif action == "prepare":
            prepare(db, contracts(), sample, key)
        elif action == "export":
            print(json.dumps(projection(db)))
        elif action == "fingerprint":
            print(fingerprint(db))
        else:
            advance(db, contracts(), sample, key, action, observation)
