"""Loopback-only AEVP demo API. Explicit static paths, local sessions, bearer verification or synthetic SSO."""
import json
import os
from platform import machine
import re
import secrets
import signal
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import appliance
import receipts
import repairs
import media_store
import media_pool
import media_service
import maintenance
import media_dispatch
import media_batch
from repository import Conflict, Repository
import bootstrap
import planning
import install_gate
import native
from controlplane import runtime

ROOT = Path(__file__).resolve().parents[1]
DEMO_FLEET = json.loads((ROOT / "fixtures/acm.json").read_text())
BASELINE = json.loads((ROOT / "src/architecture.json").read_text())
sys.path.insert(0, str(ROOT / "persistence"))
import execution
import registration
from ledger import connect, contracts, projection  # noqa: E402

DATABASES = {"north": "aevp_a1", "south": "aevp_b2"}
PERMISSIONS = {
    "viewer": [],
    "engineer": media_pool.ENGINEER + media_batch.ENGINEER + repairs.ENGINEER + install_gate.ENGINEER + planning.ENGINEER + ["maintenance-on", "maintenance-off", "save-group", "register", "review-cluster", "cancel", "retry", "discover", "initialize", "propose", "rollback", "run", "backup", "request-restore"],
    "reviewer": ["redrive-alert"] + media_pool.REVIEWER + media_batch.REVIEWER + repairs.REVIEWER + install_gate.REVIEWER + planning.REVIEWER + ["link-evidence", "accept-plan", "reject-plan", "approve", "reject", "verify-restore", "reject-restore"],
}


class Invalid(Exception):
    pass


def check(condition):
    if not condition:
        raise Invalid()


def write(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2))
    temp.chmod(0o600)
    temp.replace(path)


class Workspace:
    def __init__(self, lab, account, mirror):
        self.mirror = mirror
        self.lab, self.account = lab, account
        self.folder = lab / account
        self.folder.mkdir(mode=0o700, exist_ok=True)
        self.repository = Repository(self.folder / "git")
        self.database = DATABASES[account]
        with connect(self.database) as db:
            self.signer = receipts.signer(self.folder, db)
            if self.mirror:
                self.mirror.reconcile(bootstrap.load(db, account)["resources"])

    def archive(self, action, key):
        cli = Path(sys.executable).parent / "ansible-playbook"
        params = dict(portal_lab=self.lab.name, account=self.account, metadata_action=action,
                      request_key=key, restore_nonce=secrets.token_hex(12))
        completed = subprocess.run([cli, "-i", "localhost,", "backend/archive.yml", "-e", json.dumps(params)],
                       cwd=ROOT, timeout=100, capture_output=True, text=True)
        if completed.returncode:
            (self.folder / "archive-error.log").write_text(completed.stdout + completed.stderr)
            raise Conflict()

    def snapshot(self, role, actor=None):
        with connect(self.database) as db:
            # Queue state, receipts and holds must describe the same committed instant.
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            platform = bootstrap.load(db, self.account)
            platform["architecture"] = {
                "recommended": BASELINE["recommended"], "supported": BASELINE["supported"],
                "server": BASELINE["aliases"].get(machine().lower(), "unsupported"),
            }
            platform["runtime"] = "Operator" if self.mirror else "Standalone"
            assessment = planning.snapshot(db, self.account)
            assessment['mediaStorage'] = media_store.snapshot(db)
            assessment['mediaStorage']['pool'] = media_pool.snapshot(db,self,actor)
            assessment['mediaStorage']['batch'] = media_batch.snapshot(db,self,actor)
            assessment['mediaStorage']['preflight'] = media_store.preflight(
                db, assessment['wizard'], self.lab/'media' if (self.lab/'media').is_dir() else self.lab)
            if self.mirror:
                assessment['mediaStorage']['volume'] = self.mirror.volume(self.account)
            install_gate.decorate(db, self, assessment, actor)
            management = appliance.readiness(db, assessment["wizard"]["gate"])
            management["workspace"] = repairs.snapshot(db, self)
            if management["workspace"] and management["workspace"]["state"] != "Ready":
                assessment["wizard"]["gate"]["rehearsal"] = False
            groups = {uid: dict(label=label, revision=rev) for uid,label,rev in
                      db.execute("SELECT uid,label,revision FROM fleet_groups")}
            upkeep = maintenance.status(db, self)
            registry = registration.inventory(db, self.account)
            queue = execution.list_tasks(db)
            jobs = projection(db)["jobs"]
            releases = db.execute("""
                SELECT job_id,release->'spec'->>'revision' FROM releases
                JOIN jobs USING(job_id) WHERE tenant='retail' AND namespace='retail-demo'
                """).fetchall()
            events = db.execute("""
                SELECT event,phase,recorded_at FROM events
                WHERE tenant='retail' AND namespace='retail-demo' ORDER BY id DESC LIMIT 12
                """).fetchall()
            routes = dict(db.execute("""
                SELECT job_id,snapshot->'route' FROM runs JOIN jobs USING(tenant,namespace,run_uid)
                WHERE tenant='retail' AND namespace='retail-demo'
                """))
        revisions = dict(releases)
        for job in jobs:
            route = routes.get(job["job"]) or {}
            job["revision"] = route.get("revision") or revisions.get(job["job"])
            job["route"] = route
        archives = [json.loads(f.read_text()) for f in sorted(self.folder.glob("*.record"))]
        archives.sort(key=lambda row: row["created"], reverse=True)
        return dict(maintenance=upkeep, fleetGroups=groups, demoFleet=DEMO_FLEET, management=management, planning=assessment, registry=registry, queue=queue, platform=platform, account=self.account, role=role, permissions=PERMISSIONS[role],
                    repository=self.repository.view(), jobs=jobs, backups=archives,
                    events=[[e, p, t.isoformat()] for e, p, t in events],
                    verdict="NOT_TESTED", liveEvidence=False)

    def route(self, db, sample, revision, validators):
        repo = self.repository
        if revision != repo.head():
            raise Conflict()
        plan = bootstrap.check_delivery(db, self.account, validators)
        if self.mirror:
            self.mirror.reconcile(bootstrap.documents(self.account, plan))
        route = {s["component"]: s["provider"] if s["strategy"] not in ("Disabled", "Mock")
                 else s["strategy"] for s in plan["steps"]}
        route.update(revision=revision, plan=plan["digest"])
        if route["fleet"] == "Direct":
            route["uid"] = native.Direct.inventory()[sample]["uid"]
        overlay = native.Manual.render(repo, sample, revision)
        route["replicas"] = overlay["spec"]["replicas"]
        route["manifest"] = bootstrap.digest(overlay)
        return route

    def handle(self, action, data, validators, actor):
        if (action in ("run-deployment", "retry", "confirm-deployment") and os.environ.get("AEVP_APPLIANCE") == "1"
                and repairs.guard.report(self.account)["state"] != "Ready"):
            raise Conflict()
        if action == "save-group":
            check(set(data) == {"uid","label","revision"})
            uid, label, rev = data["uid"], data["label"], data["revision"]
            check(isinstance(uid,str) and uid in {
                row["metadata"]["uid"] for mode in ("shared","isolated")
                for hub in DEMO_FLEET[mode] for row in hub["items"] if row["kind"]=="ManagedCluster"})
            check(isinstance(label,str) and label == label.strip() and label.isprintable() and len(label)<=24)
            check(type(rev) is int and 0 <= rev < 2**63-1)
            with connect(self.database) as db:
                if rev == 0:
                    result = db.execute("""INSERT INTO fleet_groups(uid,label,revision,actor)
                        VALUES (%s,%s,1,%s) ON CONFLICT DO NOTHING""",(uid,label,actor))
                else:
                    result = db.execute("""UPDATE fleet_groups SET label=%s,revision=revision+1,
                        actor=%s,updated=now() WHERE uid=%s AND revision=%s""",(label,actor,uid,rev))
                if result.rowcount != 1:
                    raise Conflict()
            return
        if action == "redrive-alert":
            with connect(self.database) as db:
                return media_dispatch.redrive(db,self.account,data,actor)
        if action in media_pool.ENGINEER + media_pool.REVIEWER:
            with media_pool.transaction(self) as db:
                return media_pool.handle(db,self,action,data,actor)
        if action in media_batch.ENGINEER + media_batch.REVIEWER:
            with media_pool.transaction(self) as db:
                return media_batch.handle(db,self,action,data,actor)
        if action in repairs.ENGINEER + repairs.REVIEWER:
            with connect(self.database) as db:
                return repairs.handle(db, self, action, data, actor)
        if action == "link-evidence":
            with connect(self.database) as db:
                return receipts.link(db, self, data, actor)
        if action in install_gate.ENGINEER + install_gate.REVIEWER:
            with connect(self.database) as db:
                return install_gate.handle(db, self, action, data, actor)
        if action in planning.ENGINEER + planning.REVIEWER:
            with connect(self.database) as db:
                return planning.handle(db, self.account, action, data)
        if action in ("register", "review-cluster", "cancel", "retry"):
            with connect(self.database) as db:
                if action in ("cancel", "retry"):
                    check(set(data) == {"id"} and isinstance(data["id"], str) and re.fullmatch("[a-f0-9]{24}", data["id"]))
                    if action == "cancel":
                        execution.cancel(db, data["id"])
                    else:
                        install_gate.before_retry(db, self, data["id"], actor)
                        execution.retry(db, data["id"])
                elif action == "register":
                    check(set(data) == {"name"})
                    registration.register(db, self.account, data["name"])
                else:
                    check(set(data) == {"name", "key"} and isinstance(data["name"], str))
                    execution.review(db, data["name"], data["key"])
            return
        if action in bootstrap.ACTIONS:
            with connect(self.database) as db:
                plan = bootstrap.execute(db, self.account, action, data, validators)
                if self.mirror:
                    self.mirror.reconcile(bootstrap.documents(self.account, plan))
            return
        repo = self.repository
        fields = {"propose": {"head", "replicas"}, "rollback": {"head"},
                  "approve": {"head", "proposal"}, "reject": {"head", "proposal"},
                  "run": {"head", "sample"}, "backup": set()}
        check(set(data) == fields.get(action, {"id"}))
        if action in ("propose", "rollback"):
            replicas = data.get("replicas")
            if action == "propose":
                check(type(replicas) is int and 1 <= replicas <= 10)
            repo.propose(data["head"], replicas)
        elif action in ("approve", "reject"):
            repo.review(data["head"], data["proposal"], action == "approve")
        elif action == "run":
            sample = data["sample"]
            check(sample in ("public-lab", "apsara-lab"))
            revision = repo.head()
            if revision != data["head"]:
                raise Conflict()
            with connect(self.database) as db:
                route = self.route(db, sample, revision, validators)
                key = "git-" + bootstrap.digest([self.account, route])[:24]
                if route["automation"] == "Local":
                    if not db.execute("SELECT 1 FROM runs WHERE sample=%s AND request_key=%s",
                                      (sample, key)).fetchone():
                        execution.enqueue(db, "Release", sample, "release-"+sample+"-"+key, route)
                else:
                    execution.record_release(db, validators, sample, key, route)
        elif action == "backup":
            key = "b" + secrets.token_hex(12)[:23]
            self.archive("backup", key)
            manifest = json.loads((self.folder / (key+".dump.json")).read_text())
            write(self.folder / (key+".record"), dict(id=key, created=int(time.time()),
                  state="Ready", sha256=manifest["sha256"], bytes=(self.folder / (key+".dump")).stat().st_size))
        else:
            key = data["id"]
            check(isinstance(key, str) and re.fullmatch("[0-9a-f]{24}", key))
            path = self.folder / (key+".record")
            if not path.is_file():
                raise FileNotFoundError()
            record = json.loads(path.read_text())
            if action == "request-restore":
                if record["state"] not in ("Ready", "Rejected"):
                    raise Conflict()
                record["state"] = "Requested"
            else:
                if record["state"] != "Requested":
                    raise Conflict()
                if action == "reject-restore":
                    record["state"] = "Rejected"
                else:
                    record["state"] = "Verifying"
                    write(path, record)
                    try:
                        self.archive("restore", key)
                    except (OSError, subprocess.SubprocessError, Conflict):
                        record["state"] = "Failed"
                        write(path, record)
                        raise Conflict()
                    record["state"] = "Verified"
            write(path, record)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def reply(self, code, content, mime="application/json", headers=()):
        body = content if isinstance(content, bytes) else json.dumps(content).encode()
        self.send_response(code)
        for key, value in headers:
            self.send_header(key, value)
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header("Content-Type", mime)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def process(self):
        server = self.server
        if self.headers.get("Host") != server.host or self.headers.get("Origin", server.origin) != server.origin:
            return self.reply(403, {"error": "origin"})
        assets = {"/": ("backend/portal.html", "text/html; charset=utf-8"),
                  "/acm.js": ("src/acm.js", "text/javascript; charset=utf-8"),
                  "/fleet.js": ("backend/fleet.js", "text/javascript; charset=utf-8"),
                  "/deploy.js": ("backend/deploy.js", "text/javascript; charset=utf-8"),
                  "/wizard.js": ("backend/wizard.js", "text/javascript; charset=utf-8"),
                  "/app.js": ("backend/app.js", "text/javascript; charset=utf-8"),
                  "/theme.css": ("src/theme.css", "text/css; charset=utf-8"),
                  "/console.css": ("backend/console.css", "text/css; charset=utf-8")}
        if self.command == "GET" and self.path in assets:
            path, mime = assets[self.path]
            return self.reply(200, (ROOT/path).read_bytes(), mime)
        if self.command == "GET" and self.path == "/auth-mode":
            return self.reply(200, {"sso":bool(server.sso)})
        if server.sso:
            try:
                principal = server.sso.handle(self)
            except Exception:
                return self.reply(401, {"error":"sso"})
            if principal is None:
                return
        else:
            token = self.headers.get("Authorization", "")
            if len(self.headers.get_all("Authorization", [])) != 1:
                return self.reply(401, {"error":"session"})
            principal = server.oidc.authenticate(token) if server.oidc else server.identities.get(token)
        if not principal or time.monotonic() >= server.expires:
            return self.reply(401, {"error": "session"})
        account, role = principal[:2]
        actor = principal[2] if len(principal) > 2 else bootstrap.digest(["lab", account, role])
        workspace = server.spaces[account]
        if self.command == "POST":
            action = self.path.removeprefix("/api/v1/")
            if not self.path.startswith("/api/v1/") or action not in PERMISSIONS[role]:
                return self.reply(403, {"error": "permission"})
            size = int(self.headers.get("Content-Length", "0"))
            check(0 < size <= (262144 if action == "link-evidence" else 16384 if action in planning.ENGINEER or action in ("site-agent","site-progress","site-authorization","site-usage","site-release","site-review") else 1024) and self.headers.get_content_type() == "application/json")
            data = json.loads(self.rfile.read(size), object_pairs_hook=planning.unique)
            check(isinstance(data, dict))
            with workspace.worker.lock:
                if action.startswith("maintenance-"):
                    check(not data)
                    with connect(workspace.database) as db:
                        maintenance.authorize(db, workspace, action)
                elif action == "backup":
                    with connect(workspace.database) as db:
                        # Hold the maintenance lock across dump AND fingerprint capture.
                        if not db.execute("SELECT pg_try_advisory_xact_lock(%s)", (media_service.LOCK,)).fetchone()[0]:
                            raise Conflict()
                        # Dispatchers lock this row only for claims and acknowledgements.
                        # Keep the dump and row fingerprint on the same side of both.
                        db.execute("SELECT singleton FROM media_dispatch FOR UPDATE")
                        maintenance.authorize(db, workspace, action)
                        workspace.handle(action, data, server.validators, actor)
                else:
                    if (workspace.folder / ".maintenance").exists():
                        with connect(workspace.database) as db:
                            maintenance.authorize(db, workspace, action)
                    workspace.handle(action, data, server.validators, actor)
            workspace.worker.wake.set()
        elif self.path != "/api/v1/workspace":
            return self.reply(404, {"error": "path"})
        result = workspace.snapshot(role, actor)
        if server.oidc or server.sso:
            result["identity"] = {"provider":"SSO" if server.sso else "OIDC", "subjectHash":principal[2]}
        self.reply(200, result)

    def do_GET(self):
        try:
            self.process()
        except (Invalid, ValueError, TypeError, RecursionError, KeyError, IndexError):
            self.reply(400, {"error": "invalid"})
        except FileNotFoundError:
            self.reply(404, {"error": "missing"})
        except Conflict:
            self.reply(409, {"error": "conflict"})
        except Exception as error:
            print("Service error:", type(error).__name__, file=sys.stderr)
            self.reply(500, {"error": "internal"})

    do_POST = do_GET


class Portal(HTTPServer):
    def server_close(self):
        if getattr(self,'sso',None):
            self.sso.provider.close()
        spaces = list(getattr(self, "spaces", {}).values())
        for space in spaces:
            if os.environ.get("AEVP_APPLIANCE") == "1":
                space.worker.draining.set()
            else:
                space.worker.shutdown.set()
            space.worker.wake.set()
        for space in spaces:
            for replica in getattr(space,"replicas",[]):
                replica.shutdown.set()
            # Finish a claimed task before disconnecting the engine/database.
            # Leave queued work untouched for the next process.
            space.worker.join(timeout=80)
            if space.worker.is_alive():
                space.worker.shutdown.set()
                space.worker.wake.set()
                space.worker.join()
            for replica in getattr(space,"replicas",[]):
                replica.join()
        super().server_close()


def create(lab, port, mirror=None, oidc_config=None, sso=False, tls=None):
    if tls and not sso:
        raise ValueError("HTTPS requires SSO lab")
    if sso and (oidc_config is not None or os.environ.get("AEVP_CONTAINER")):
        raise ValueError("SSO requires an isolated source lab")
    verifier = None
    if oidc_config is not None:
        from oidc import Verifier
        verifier = Verifier(oidc_config, DATABASES, PERMISSIONS)
    bind = "0.0.0.0" if os.environ.get("AEVP_CONTAINER") == "1" else "127.0.0.1"
    server = Portal((bind, port), Handler)
    server.oidc = verifier
    server.timeout = 0.5
    server.host = "127.0.0.1:" + str(server.server_port)
    server.origin = "http://" + server.host
    if tls:
        from idp import serve_tls
        serve_tls(server,tls)
        server.origin = "https://"+server.host
    server.sso = None
    if sso:
        from sso import SessionBroker
        server.sso = SessionBroker(server, DATABASES, PERMISSIONS, tls=tls)
    server.validators = contracts()
    server.spaces = {name: Workspace(lab, name, mirror) for name in DATABASES}
    for space in server.spaces.values():
        space.worker = execution.Worker(space, server.validators)
        count = int(os.environ.get("AEVP_MEDIA_REPLICAS","2"))
        check(1 <= count <= 4)
        space.replicas = [media_service.Replica(space) for _ in range(count)] if os.getenv("AEVP_MEDIA_POOL") else []
        if space.replicas and media_service.continuity.settings(space.account).get("gateway"):
            space.replicas.extend(media_dispatch.Dispatcher(space) for _ in range(2))
        for replica in space.replicas:
            replica.start()
        space.worker.start()
        space.worker.wake.set()
    server.expires = time.monotonic() + 3600
    if verifier or sso:
        (lab / "sessions.json").unlink(missing_ok=True)
        return server
    rotate(server, lab)
    return server


def rotate(server, lab):
    server.expires = time.monotonic() + 3600
    keys = {name: {role: secrets.token_urlsafe(32) for role in PERMISSIONS} for name in DATABASES}
    server.identities = {"Bearer "+value: (name, role)
                         for name, group in keys.items() for role, value in group.items()}
    write(lab / "sessions.json", keys)


if __name__ == "__main__":
    os.umask(0o077)
    lab = Path(sys.argv[1])
    stopping = False

    def stop(signum, frame):
        global stopping
        stopping = True

    if os.getenv("AEVP_APPLIANCE") == "1":
        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
    sentinel = lab / "stop"
    sentinel.unlink(missing_ok=True)
    mode = sys.argv[4] if len(sys.argv) > 4 else None
    with runtime(sys.argv[3]) as mirror, create(lab, int(sys.argv[2]), mirror,
            None if mode == "--sso" else mode, sso=mode == "--sso",
            tls=Path(sys.argv[5]) if len(sys.argv) == 6 else None) as server:
        try:
            while not stopping and not sentinel.exists():
                if time.monotonic() >= server.expires:
                    if os.environ.get("AEVP_APPLIANCE") != "1" or server.oidc or server.sso:
                        break
                    rotate(server, lab)
                server.handle_request()
        finally:
            (lab / "sessions.json").unlink(missing_ok=True)
            # Consume the stop marker only on next start, after the writer has exited.
