"""Per-tenant, single-consumer durable queue for fixed local playbooks."""
import json
import os
import re
import secrets
import signal
import subprocess
import tempfile
import threading
import time

from psycopg.types.json import Jsonb
from ledger import connect, prepare, advance
import media_batch
import native
import install_gate
import receipts
import registration
import deployment
import site_control
import install_guard as guard
from repository import Conflict


def log(db, ident, phase, message, signer=None):
    if phase in ("Succeeded","Failed","Cancelled"):
        if phase != "Succeeded":
            deployment.finish(db, ident, phase)
        receipts.close(db, ident, phase, signer)
    db.execute("""UPDATE executions SET phase=%s,updated_at=clock_timestamp(),
                 logs=array_append(logs, to_char(clock_timestamp() AT TIME ZONE 'UTC','HH24:MI:SS') || ' UTC ' || %s)
                 WHERE id=%s""", (phase, message, ident))


def list_tasks(db):
    return [dict(id=i, kind=k, target=t, phase=p, logs=lines, created=created.isoformat(), updated=updated.isoformat())
            for i,k,t,p,lines,created,updated in db.execute("""
                SELECT id,kind,target,phase,logs,created_at,updated_at FROM executions
                ORDER BY (phase IN ('Queued','Running','Cancelling')) DESC,created_at DESC LIMIT 60""")]


def enqueue(db, kind, target, key, payload):
    old = db.execute("SELECT id,kind,target,payload FROM executions WHERE request_key=%s", (key,)).fetchone()
    if old:
        if (kind, target, payload) != old[1:]:
            raise Conflict()
        # Only review callers need the existing ID. Replays must not reserve capacity again.
        return old[0] if kind == "Review" else None
    if db.execute("SELECT count(*) FROM executions WHERE phase IN ('Queued','Running','Cancelling')").fetchone()[0] >= 20:
        raise Conflict()
    ident = secrets.token_hex(12)
    db.execute("""INSERT INTO executions(id,request_key,kind,target,payload,phase)
                  VALUES (%s,%s,%s,%s,%s,'Queued')""", (ident,key,kind,target,Jsonb(payload)))
    log(db, ident, "Queued", "Queued")
    return ident


def review(db, target, key):
    if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{24}", key):
        raise ValueError("invalid request key")
    row = db.execute("SELECT uid,source FROM registrations WHERE name=%s", (target,)).fetchone()
    if not row:
        raise Conflict()
    return enqueue(db, "Review", target, "check-"+key, dict(uid=row[0], source=row[1]))


def retry(db, ident):
    row = db.execute("SELECT phase,cardinality(logs) FROM executions WHERE id=%s FOR UPDATE", (ident,)).fetchone()
    if not row:
        raise FileNotFoundError()
    if row[0] not in ("Cancelled","Failed") or row[1] >= 40:
        raise Conflict()
    if db.execute("SELECT count(*) FROM executions WHERE phase IN ('Queued','Running','Cancelling')").fetchone()[0] >= 20:
        raise Conflict()
    log(db, ident, "Queued", "Explicit retry")


def cancel(db, ident):
    row = db.execute("SELECT phase FROM executions WHERE id=%s FOR UPDATE", (ident,)).fetchone()
    if not row:
        raise FileNotFoundError()
    if row[0] == "Queued":
        log(db, ident, "Cancelled", "Cancelled before start")
    elif row[0] == "Running":
        log(db, ident, "Cancelling", "Cancellation requested")
    elif row[0] not in ("Cancelling","Cancelled"):
        raise Conflict()


def terminate(child):
    try:
        os.killpg(child.pid, signal.SIGTERM)
        child.wait(timeout=2)
    except subprocess.TimeoutExpired:
        os.killpg(child.pid, signal.SIGKILL)
        child.wait()
    except ProcessLookupError:
        child.wait()


PLAYS = {"Installation": install_gate.PLAY, "Review": native.ROOT/"backend/review.yml", "Release": native.PLAY}


def allowed_fields(kind, fields):
    if type(fields) is not dict:
        return False
    if kind == "Installation":
        if set(fields) != {"frozen","revision","monthly_fen","limit_fen","targets","sequences"}:
            return False
        names, stages = fields["targets"], fields["sequences"]
        return (type(names) is list and 1 <= len(names) <= 4 and all(type(n) is str and n in native.installation_targets() for n in names)
                and len(set(names)) == len(names) and type(stages) is list and len(stages) == len(names)
                and all(type(seq) is list and 1 <= len(seq) <= 64 and all(type(j) is int and 0 <= j <= 5 for j in seq)
                        and sorted(seq) == seq for seq in stages)
                and type(fields["frozen"]) is str and bool(re.fullmatch("[0-9a-f]{64}", fields["frozen"]))
                and type(fields["revision"]) is str and bool(re.fullmatch("[0-9a-f]{40}", fields["revision"]))
                and type(fields["monthly_fen"]) is type(fields["limit_fen"]) is int
                and 0 < fields["monthly_fen"] <= fields["limit_fen"] <= 10**12)
    if kind == "Release" and set(fields) == {"target", "revision", "replicas"}:
        return (fields["target"] in ("public-lab", "apsara-lab")
                and type(fields["revision"]) is str and bool(re.fullmatch("[0-9a-f]{40}", fields["revision"]))
                and type(fields["replicas"]) is int and 1 <= fields["replicas"] <= 10)
    if kind != "Review" or set(fields) != {"cluster_alias", "cluster_uid", "source", "version", "operation"}:
        return False
    if not all(type(v) is str for v in fields.values()) or fields["operation"] != "ReadOnly":
        return False
    alias, uid = fields["cluster_alias"], fields["cluster_uid"]
    if not re.fullmatch("[a-z][a-z0-9-]{0,39}", alias) or not re.fullmatch("[a-z0-9-]{8,64}", uid):
        return False
    if fields["source"] == "Fixture":
        return fields["version"] == "offline" and native.Direct.inventory().get(alias, {}).get("uid") == uid
    return fields["source"] == "Kubernetes" and bool(re.fullmatch(
        r"v[0-9]+\.[0-9]+\.[0-9]+[.a-zA-Z0-9+-]{0,64}", fields["version"]))


def run_play(kind, fields, stopped, timeout=60):
    if not allowed_fields(kind, fields):
        raise Conflict()
    return subprocess_play(PLAYS[kind], fields, stopped, timeout)


def run_local(item, intent, count, stopped, update, work, gate, expected_play):
    # Only the compiler's frozen, server-validated target may reach this private entry.
    from deploy_plan import PLAY
    if item["route"]["executor"] != "Local" or not re.fullmatch("[a-f0-9]{64}", intent):
        raise Conflict()
    guard.admit("Simulation", gate)
    sources = [PLAY, PLAY.with_name("deploy-stage.yml")]
    content = [src.read_text() for src in sources]
    if guard.digest(content) != expected_play:
        raise Conflict()
    for src, text in zip(sources, content, strict=True):
        (work/src.name).write_text(text)
    fields = dict(simulation=True, intent=intent, cluster=item, checkpoint=count,
                  runtime_digest=gate["environment"]["digest"])
    if "appliance" in gate["environment"]:
        import appliance
        return appliance.dispatch(dict(fields, play=expected_play), stopped, update, gate["environment"]["appliance"])
    if gate["environment"]["image"]:
        import ee
        env = gate["environment"]
        return ee.run(env["image"],env["arch"],dict(fields,play=expected_play),stopped,update)
    return subprocess_play(work/PLAY.name, fields, stopped, 60, update, work, gate)


def subprocess_play(play, fields, stopped, timeout, update=None, work=None, gate=None):
    from contextlib import nullcontext
    from pathlib import Path
    # No caller-provided command, inventory, environment, callbacks or remote credentials.
    with (tempfile.TemporaryDirectory() if work is None else nullcontext(str(work))) as home:
        env = dict(PATH=os.environ["PATH"], HOME=home, LANG="en_US.UTF-8" if os.uname().sysname == "Darwin" else "C.UTF-8",
                   ANSIBLE_NOCOLOR="1", ANSIBLE_LOCAL_TEMP=home+"/tmp",
                   ANSIBLE_REMOTE_TEMP=home+"/remote")
        command = [native.RUNNER]
        if work is not None:
            command = guard.isolated_command(home, gate["environment"])
            guard.admit("Simulation", gate)
            if stopped():
                return "Cancelled"
            config="[defaults]\nretry_files_enabled=False\n"
            if getattr(update,"capture",None):
                (work/"callbacks").mkdir()
                plugin=Path(__file__).parent/"automation/events.py"
                (work/"callbacks/portal_events.py").write_bytes(plugin.read_bytes())
                config+="callbacks_enabled=portal_events\ncallback_plugins=./callbacks\n"
                env['PORTAL_CHECKPOINT']=str(fields['checkpoint'])
            (work/"ansible.cfg").write_text(config)
            env.update(PATH="/usr/bin:/bin", TMPDIR=home, ANSIBLE_CONFIG=home+"/ansible.cfg",
                       ANSIBLE_COLLECTIONS_PATH=home+"/collections", ANSIBLE_LIBRARY=home+"/library",
                       ANSIBLE_PYTHON_INTERPRETER=command[0])
        cmd = [*command, "-i", "localhost,", play, "-e", json.dumps(fields)]
        child = subprocess.Popen(cmd, env=env, cwd=home, start_new_session=True,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.monotonic()+timeout
        try:
            count = fields.get("checkpoint", 0)
            while True:
                status = child.poll()
                if getattr(update,"capture",None):
                    update.capture()
                if update:
                    while count < 6 and (marker := Path(home)/("stage-"+str(count))).is_file():
                        if marker.read_text().strip() != fields["intent"]:
                            raise Conflict()
                        count += 1
                        update(None, count, "Running")
                if status is not None:
                    break
                if stopped():
                    return "Cancelled"
                if time.monotonic() >= deadline:
                    return "Timed out"
                time.sleep(0.15)
            return "Passed" if child.returncode == 0 and (not update or count == 6) else "Playbook failed"
        finally:
            if child.poll() is None:
                terminate(child)


def recover(db):
    if not db.execute("SELECT pg_try_advisory_xact_lock(871401)").fetchone()[0]:
        return
    site_control.recover(db)
    for ident,phase in db.execute("SELECT id,phase FROM executions WHERE phase IN ('Running','Cancelling') FOR UPDATE"):
        log(db, ident, "Cancelled" if phase == "Cancelling" else "Failed", "Interrupted on restart")


class Worker(threading.Thread):
    def __init__(self, space, validators):
        super().__init__(daemon=True)
        self.space, self.validators = space, validators
        self.shutdown = threading.Event()
        self.draining = threading.Event()
        self.wake = threading.Event()
        self.lock = threading.Lock()
        self.node = secrets.token_hex(8)
        self.claim = None

    def run(self):
        while not self.shutdown.is_set() and not self.draining.is_set():
            self.wake.wait(timeout=2)
            self.wake.clear()
            while not self.shutdown.is_set() and not self.draining.is_set():
                try:
                    taken = self.take_one()
                    self.last_poll = time.time()
                    if not taken:
                        break
                except Exception as error:
                    print("Queue unavailable:", type(error).__name__, flush=True)
                    break

    def take_one(self):
        # Keep a session lock through dispatch, across the short checkpoint transactions.
        with connect(self.space.database) as owner:
            owner.autocommit = True
            with self.lock, owner.transaction():
                if self.draining.is_set() or not owner.execute("SELECT pg_try_advisory_lock(871401)").fetchone()[0]:
                    return False
                recover(owner)
                row = owner.execute("""SELECT id,kind,target,request_key,payload FROM executions
                    WHERE phase='Queued' ORDER BY created_at,id LIMIT 1 FOR UPDATE SKIP LOCKED""").fetchone()
                if row:
                    self.claim = secrets.token_hex(16)
                    owner.execute("UPDATE executions SET claim=%s WHERE id=%s",(self.claim,row[0]))
                    log(owner, row[0], "Running", "Claimed by "+self.node)
                else:
                    site_job=site_control.take(owner)
                    if not site_job:
                        batch=media_batch.take(owner,self.node)
                        if not batch:
                            return False
            if row:
                self.perform(*row)
            elif not site_job:
                media_batch.run(self,batch[0],owner)
            else:
                site_control.run(self,site_job)
            return True

    def owned(self, db, ident):
        row = db.execute("""SELECT phase FROM executions WHERE id=%s AND claim=%s
                         AND phase IN ('Running','Cancelling') FOR UPDATE""", (ident,self.claim)).fetchone()
        if not row:
            raise Conflict()
        return row[0]

    def cancelled(self, ident):
        with connect(self.space.database) as db:
            return self.shutdown.is_set() or not db.execute(
                "SELECT 1 FROM executions WHERE id=%s AND claim=%s AND phase='Running'",
                (ident,self.claim)).fetchone()

    def perform(self, ident, kind, target, key, payload):
        space = self.space
        try:
            if kind == "Installation":
                with self.lock, connect(space.database) as db:
                    if key != "install-"+payload["frozen"]:
                        raise Conflict()
                    doc = install_gate.check_hold(db, space, ident, payload["frozen"])
                    args = install_gate.prepare(db, space, payload)
            elif kind == "Review":
                info = registration.probe(space.account, target)
                if any(info[k] != payload[k] for k in ("uid","source")):
                    raise Conflict()
                args = dict(cluster_alias=target, cluster_uid=info["uid"], version=info["version"],
                            source=info["source"], operation="ReadOnly")
            else:
                with self.lock, connect(space.database) as db:
                    if space.route(db, target, payload["revision"], self.validators) != payload:
                        raise Conflict()
                args = dict(target=target, revision=payload["revision"], replicas=payload["replicas"])
            deploying = kind == "Installation" and "deployment" in doc["result"]
            with connect(space.database) as db:
                if self.owned(db, ident) == "Running":
                    log(db, ident, "Running", "Starting approved offline deployment" if deploying
                        else "Identity verified. Starting fixed Ansible check")
            if deploying:
                result = deployment.perform(self, ident, payload["frozen"], doc)
            else:
                result = run_play(kind, args, lambda: self.cancelled(ident)) if not self.cancelled(ident) else "Cancelled"
            with self.lock, connect(space.database) as db:
                phase = self.owned(db, ident)
                if self.shutdown.is_set() or phase == "Cancelling":
                    log(db, ident, "Cancelled", "Stopped before commit")
                elif result != "Passed":
                    log(db, ident, "Failed", result)
                else:
                    if kind == "Installation":
                        install_gate.check_hold(db, space, ident, payload["frozen"])
                    elif kind == "Release":
                        if space.route(db, target, payload["revision"], self.validators) != payload:
                            raise Conflict()
                        record_release(db, self.validators, target, key.removeprefix("release-"+target+"-"), payload)
                    else:
                        registration.register(db, space.account, target)
                    log(db, ident, "Succeeded", "Simulation completed. NOT_TESTED" if deploying
                        else "Ansible checks passed. No cluster writes", space.signer)
        except Exception as error:
            with self.lock, connect(space.database) as db:
                phase = self.owned(db, ident)
                log(db, ident, "Cancelled" if phase == "Cancelling" else "Failed",
                    "Identity or plan changed" if isinstance(error, Conflict) else "Local execution error")


def record_release(db, validators, sample, key, route):
    prepare(db, validators, sample, key, revision=route["revision"], route=route)
    for event in ("dispatch","observe"):
        advance(db, validators, sample, key, event)
