"""Loopback-only AEVP demo API. Explicit static paths, local sessions, bearer verification or synthetic SSO."""
import portal_otp
import review_log
import multi_delivery
import acm_review
import identity_review
import group_review
import media_center
import ops_alerts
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
from repository import Conflict, Repository, TARGETS
import bootstrap
import cloud_registry
import planning
import install_gate
import native
from controlplane import runtime

ROOT = Path(__file__).resolve().parents[1]
import base64, hashlib
from cryptography.hazmat.primitives import serialization
VERIFY_PAGE = (ROOT / "backend/verify.html").read_text()
VERIFY_SCRIPT = VERIFY_PAGE.split("<script>", 1)[1].split("</script>", 1)[0]
VERIFY_HASH = base64.b64encode(hashlib.sha256(VERIFY_SCRIPT.encode()).digest()).decode()

DEMO_FLEET = json.loads((ROOT / "fixtures/acm.json").read_text())
BASELINE = json.loads((ROOT / "src/architecture.json").read_text())
sys.path.insert(0, str(ROOT / "persistence"))
import execution
import registration
import cluster_scan
import recovery
from ledger import connect, contracts, projection  # noqa: E402
import public_gateway

DATABASES = {"north": "aevp_a1", "south": "aevp_b2"}
PERMISSIONS = {
    "viewer": [],
    "maintainer": ["multi"],
    "engineer": ["public-read","cloud-change","task-drill","cluster-scan","ops-policy","transfer","vault","multi","platform-dr","custody"] + media_pool.ENGINEER + media_batch.ENGINEER + repairs.ENGINEER + install_gate.ENGINEER + planning.ENGINEER + ["maintenance-on", "maintenance-off", "save-group", "register", "review-cluster", "cancel", "retry", "discover", "initialize", "delivery-lab", "propose", "rollback", "run", "retain-db", "request-retirement", "backup", "request-restore"],
    "reviewer": ["public-read","cloud-change","multi","redrive-alert","custody"] + media_pool.REVIEWER + media_batch.REVIEWER + repairs.REVIEWER + install_gate.REVIEWER + planning.REVIEWER + ["link-evidence", "accept-plan", "reject-plan", "approve", "reject", "approve-retirement", "reject-retirement", "verify-restore", "reject-restore"],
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


DRILL_SCENES = ("queue", "timeout", "restart", "heartbeat")
DRILL_STEPS = ("inject", "diagnose", "assess", "repair", "retry", "verify")


def task_drills(folder, data=None):
    """Tenant-local, bounded rehearsal history. Mutations run under the worker lock."""
    path = folder / "task-drills-v2.json"
    state = json.loads(path.read_text()) if path.exists() else {"revision": 0, "runs": []}
    if data is None:
        return state
    check(set(data) == {"scene", "step", "revision", "confirmed"})
    scene, step = data["scene"], data["step"]
    check(scene in DRILL_SCENES and step in DRILL_STEPS)
    check(type(data["revision"]) is int and data["confirmed"] is (step == "retry"))
    if state["revision"] != data["revision"]:
        raise Conflict()
    runs = state["runs"]
    current = next((r for r in runs if r["scene"] == scene), None)
    if current is None or len(current["events"]) == len(DRILL_STEPS):
        current = {"scene": scene, "id": state["revision"] + 1, "events": []}
        runs.insert(0, current)
    if DRILL_STEPS[len(current["events"])] != step:
        raise Conflict()
    current["events"].append({"step": step, "at": time.time()})
    state["revision"] += 1
    # Keep the last 25 attempts per scene, including an unfinished exercise.
    state["runs"] = [r for r in runs if r["scene"] != scene or r in
                     [a for a in runs if a["scene"] == scene][:25]]
    write(path, state)
    return state


# Read-only view projections. Always derive actor and tenant from the authenticated session.
LIVE_FIELDS = {
    "queue": "queue opsClock scans taskDrills ops opsPolicy",
    "health": "queue opsClock ops opsPolicy scans",
    "scanCenter": "scans queue opsClock",
    "overview": "ops opsClock opsPolicy queue scans backups reviewIndex reviewAlerts planning registry platform repository multi",
    "inbox": "reviewIndex planning platform repository backups multi registry management",
    "risks": "reviewAlerts reviewIndex queue backups registry planning",
    "decisions": "reviewIndex",
    "capacity": "planning registry queue",
    "backups": "maintenance backups",
    "security": "security",
    "management": "management planning",
    "platform": "platform management",
    "multi": "multi deliveryLab jobs",
    "jobs": "jobs events queue",
    "repository": "repository jobs",
    "quick": "platform repository jobs",
    "fleet": "fleetGroups demoFleet registry planning",
    "clusters": "registry fleetGroups",
    **dict.fromkeys(("cloudPage", "runs", "deploy", "planning", "media", "reports"), "planning"),
}


class Workspace:
    def __init__(self, lab, account, mirror):
        self.mirror = mirror
        self.lab, self.account = lab, account
        self.folder = lab / account
        self.folder.mkdir(mode=0o700, exist_ok=True)
        self.multi = multi_delivery.Store(self)
        self.repository = Repository(self.folder / "git")
        self.database = DATABASES[account]
        with connect(self.database) as db:
            self.signer = receipts.signer(self.folder, db)
            if self.mirror:
                self.mirror.reconcile(bootstrap.load(db, account)["resources"])

    def archive(self, action, key, nonce=None):
        cli = Path(sys.executable).parent / "ansible-playbook"
        params = dict(portal_lab=self.lab.name, account=self.account, metadata_action=action,
                      request_key=key, restore_nonce=nonce or secrets.token_hex(12))
        completed = subprocess.run([cli, "-i", "localhost,", "backend/archive.yml", "-e", json.dumps(params)],
                       cwd=ROOT, timeout=100, capture_output=True, text=True)
        if completed.returncode:
            (self.folder / "archive-error.log").write_text(completed.stdout + completed.stderr)
            raise Conflict()

    def delivery_state(self):
        path = self.folder / "delivery-lab.json"
        if path.exists():
            return json.loads(path.read_text())
        return dict(version=0, events=[], targets={
            t: dict(live=n, auto=False, heal=False, online=True, broken=False)
            for t,n in self.repository.counts().items()})

    def delivery_event(self, state, target, operation):
        row = state["targets"][target]
        desired = self.repository.counts()[target]
        if operation == "drift":
            row["live"] = 4 if desired != 4 else 5
        elif operation == "sync":
            row["live"] = desired
        elif operation == "reset":
            row.update(live=desired, online=True, broken=False, auto=False, heal=False)
        elif operation in ("auto", "heal", "online", "broken"):
            if operation == "heal" and not row["auto"]:
                raise Conflict()
            row[operation] = not row[operation]
            if not row["auto"]:
                row["heal"] = False
        elif operation != "merge":
            raise Conflict()
        if row["auto"] and row["online"] and (row["heal"] or operation in ("merge","auto","online")):
            row["live"] = desired
        state["version"] += 1
        state["events"].insert(0, [int(time.time()), target, operation, desired, dict(row)])
        del state["events"][30:]
        write(self.folder / "delivery-lab.json", state)

    @staticmethod
    def live_queue(db):
        queue = execution.list_tasks(db)
        links = {row[0]: row[1:] for row in db.execute("""
            SELECT e.id, j.job_id, e.payload->>'revision', e.payload->>'replicas',
                   e.payload->>'automation', e.payload->>'delivery'
            FROM executions e
            LEFT JOIN runs r ON e.request_key='release-'||r.sample||'-'||r.request_key
               AND e.target=r.sample AND r.tenant='retail' AND r.namespace='retail-demo'
            LEFT JOIN jobs j ON (r.tenant,r.namespace,r.run_uid)=(j.tenant,j.namespace,j.run_uid)
            WHERE e.kind='Release' AND e.id=ANY(%s::text[])
            """, ([t["id"] for t in queue if t["kind"] == "Release"],))}
        for task in queue:
            if task["id"] in links:
                task["release"] = dict(zip(("job", "revision", "replicas", "automation", "delivery"),
                                           links[task["id"]]))
        return queue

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
            if role in cloud_registry.ACTIONS:
                assessment["cloudRegistry"] = cloud_registry.snapshot(db, actor)
                if self.account == "north":
                    assessment["publicRead"] = public_gateway.snapshot(db)
                    if role in ("engineer", "reviewer"):
                        import ee_history
                        assessment["eeHistory"] = ee_history.read(self.folder)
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
            queue = self.live_queue(db)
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
        if self.account == 'north' and role in ('engineer','reviewer') and os.getenv('AEVP_DISK_IPC'):
            assessment['diskGuard']=True
        return dict(multi=self.multi.view(),maintenance=upkeep, fleetGroups=groups, demoFleet=DEMO_FLEET, management=management, planning=assessment, registry=registry, queue=queue, platform=platform, account=self.account, role=role, permissions=PERMISSIONS[role],
                    deliveryLab=self.delivery_state(), repository=self.repository.view(), jobs=jobs, backups=archives,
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
        if action == "task-drill":
            task_drills(self.folder, data)
            return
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
                group_review.process(db,DEMO_FLEET,actor,dict(op="legacy",changes={uid:label},rev=rev))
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
                    return execution.review(db, data["name"], data["key"])
            return
        if action in bootstrap.ACTIONS:
            with connect(self.database) as db:
                plan = bootstrap.execute(db, self.account, action, data, validators)
                if self.mirror:
                    self.mirror.reconcile(bootstrap.documents(self.account, plan))
            return plan
        repo = self.repository
        if action == "delivery-lab":
            check(set(data) == {"sample","op","version","head"} and data["sample"] in TARGETS and data["op"] != "merge")
            state = self.delivery_state()
            if (state["version"] != data["version"] or data["head"] != repo.head()
                    or not state["targets"][data["sample"]]["online"] and data["op"] not in ("online","reset")):
                raise Conflict()
            self.delivery_event(state, data["sample"], data["op"])
            return
        fields = {"retain-db":{"id","days"}, "propose": {"head", "replicas"}, "rollback": {"head"},
                  "approve": {"head", "proposal"}, "reject": {"head", "proposal"},
                  "run": {"head", "sample"}, "backup": set()}
        check(set(data) == fields.get(action, {"id"}))
        if action in ("propose", "rollback"):
            replicas = data.get("replicas")
            if action == "propose":
                check(isinstance(replicas, dict) or type(replicas) is int and 1 <= replicas <= 10)
            repo.propose(data["head"], replicas)
        elif action in ("approve", "reject"):
            old = repo.counts()
            state = self.delivery_state()
            repo.review(data["head"], data["proposal"], action == "approve")
            if action == "approve":
                for target, n in repo.counts().items():
                    if n != old[target]:
                        self.delivery_event(state, target, "merge")
                        if state["targets"][target]["auto"] and state["targets"][target]["online"]:
                            try:
                                with connect(self.database) as db:
                                    if bootstrap.load(db, self.account)["profile"] != "Lite" or self.mirror:
                                        continue
                                    route = self.route(db, target, repo.head(), validators)
                                    if route["automation"] == "Local" and route["delivery"] == "Manual":
                                        key = "git-" + bootstrap.digest([self.account, route])[:24]
                                        execution.enqueue(db, "Release", target, "release-"+target+"-"+key, route)
                            except Exception:
                                state["events"].insert(0, [int(time.time()),target,"blocked",n,dict(state["targets"][target])])
                                write(self.folder / "delivery-lab.json", state)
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
            if action in ("retain-db","request-retirement","approve-retirement","reject-retirement"):
                recovery.retention(self, record, data, actor, action)
            elif action == "request-restore":
                if record["state"] not in ("Ready", "Rejected"):
                    raise Conflict()
                record.update(state="Requested",requested=int(time.time()))
            else:
                if record["state"] != "Requested":
                    raise Conflict()
                if action == "reject-restore":
                    record["state"] = "Rejected"
                else:
                    nonce = secrets.token_hex(12)
                    target = "aevp_" + hashlib.sha256((os.environ["PGHOST"]+nonce).encode()).hexdigest()[:16]
                    record.update(state="Verifying",approved=int(time.time()),restoreDb=target)
                    write(path, record)
                    try:
                        self.archive("restore", key, nonce)
                    except (OSError, subprocess.SubprocessError, Conflict):
                        record["state"] = "Failed"
                        write(path, record)
                        raise Conflict()
                    record.update(state="Verified",verified=int(time.time()))
            write(path, record)


def repository_view(space, role, request=None):
    if space.account!='north' or role!='engineer':
        raise PermissionError()
    directory=Path(os.getenv('AEVP_VAULT_DIR',str(ROOT/'artifacts/web/vault-exchange')))
    path=directory/'vault.json'
    data=json.loads(path.read_text()) if path.exists() else dict(at=0,stores={})
    q=directory/'vault-request'
    fresh=data.get('protocol')==1 and abs(time.time()-data['at'])<150
    pending=q.exists() or (directory/'active').exists()
    if request is None:
        return dict(data,pending=pending,fresh=fresh,mac=mac_status())
    if not fresh or pending:
        raise Conflict()
    k=request.get('store')
    op=request.get('op')
    if k not in ('lab','nas','usb','linux') or k not in data['stores']:raise ValueError()
    st=data['stores'][k]
    body=dict(store=k,op=op,protocol=1,id=secrets.token_hex(16))
    if op=='policy':
        for name,limit in [('keep',99),('days',3650)]:
            val=request[name]
            if type(val)!=int or not 1<=val<=limit:raise ValueError()
            body[name]=val
        if type(request['auto'])!=bool:raise ValueError()
        body['auto']=request['auto']
    elif op in ('copy','verify','repair','pause','cancel'):
        batch=request['batch']
        if not st['configured'] or not st['online'] or batch not in data.get('sizes',{}):
            raise ValueError()
        body['batch']=batch
    else:raise ValueError()
    tmp=directory/body['id']
    try:
        tmp.write_text(json.dumps(body))
        os.link(tmp,q)
    except FileExistsError:
        raise Conflict()
    finally:
        tmp.unlink(missing_ok=True)
    return dict(pending=True,id=body['id'])


def transfers(space,role,command=None):
    if space.account!='north' or role!='engineer':
        raise PermissionError()
    if command is not None:
        repository_view(space,role,command)
    v=repository_view(space,role)
    sizes=v.get('sizes',{})
    dr=recovery.platform_dr(space,role) if Path("/tmp/dr-status").exists() else {}
    downloadable=[r['batch'] for r in dr.get('catalog',{}).get('rows',[])
                  if (r.get('portable') or {}).get('phase')=='已签名']
    return dict(v,sizes=sizes,downloadable=downloadable)

def mac_status():
    path=Path('/tmp/mac-progress.json')
    return json.loads(path.read_text()) if path.exists() else {}

_zip_tags={}
def portable_path(batch,meta):
    if not re.fullmatch('dr-[0-9a-f]{24}',batch):
        raise PermissionError()
    pool=Path('/opt/aevp-archives')
    bundle=(pool if pool.is_dir() else Path('/tmp'))/(batch+'.zip')
    if bundle.is_symlink() or not bundle.is_file() or bundle.stat().st_size!=meta['size']:
        raise PermissionError()
    return bundle


def download_kit(handler,stream,size):
    import hashlib,shutil
    stat=os.fstat(stream.fileno())
    if stat.st_size!=size:raise PermissionError()
    ident=(stat.st_ino,stat.st_mtime_ns,stat.st_size)
    if ident not in _zip_tags:
        h=hashlib.sha256()
        for block in iter(lambda:stream.read(1048576),b''):h.update(block)
        _zip_tags[ident]='"'+h.hexdigest()+'"'
    tag=_zip_tags[ident]
    rng=handler.headers.get('Range')
    lo,hi=0,size-1
    if rng:
        m=re.fullmatch(r'bytes=(\d{1,16})-(\d{0,16})',rng)
        if not m or int(m[1])>=size or (m[2] and int(m[2])<int(m[1])):
            return handler.reply(416,b'',headers=[('Content-Range','bytes */'+str(size))])
        if handler.headers.get('If-Range',tag)!=tag:
            return handler.reply(412,b'')
        lo=int(m[1])
        hi=min(hi,int(m[2])) if m[2] else hi
    stream.seek(lo)
    buf=stream.read(hi-lo+1) if hi-lo<8388608 else None
    handler.send_response(206 if rng else 200)
    handler.send_header('ETag',tag)
    handler.send_header('Accept-Ranges','bytes')
    handler.send_header('Cache-Control','no-store')
    handler.send_header('Content-Type','application/zip')
    handler.send_header('Content-Length',str(hi-lo+1))
    if rng:handler.send_header('Content-Range',f'bytes {lo}-{hi}/{size}')
    if buf is not None:handler.send_header('X-Chunk-SHA256',hashlib.sha256(buf).hexdigest())
    handler.end_headers()
    if buf is not None:handler.wfile.write(buf)
    else:
        remaining=hi-lo+1
        while remaining:
            chunk=stream.read(min(remaining,1048576))
            if not chunk:break
            handler.wfile.write(chunk)
            remaining-=len(chunk)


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
        self.send_header("Content-Security-Policy", f"default-src 'self'; script-src 'self' 'sha256-{VERIFY_HASH}'; style-src 'self' 'unsafe-inline'; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def process(self):
        server = self.server
        if self.headers.get("Host") != server.host or self.headers.get("Origin", server.origin) != server.origin:
            return self.reply(403, {"error": "origin"})
        assets = {"/automation.js": ("backend/automation.js","text/javascript; charset=utf-8"),"/alerts.js": ("backend/alerts.js","text/javascript; charset=utf-8"),"/performance.js": ("backend/performance.js","text/javascript; charset=utf-8"),
                  "/scans.js": ("backend/scans.js","text/javascript; charset=utf-8"),
                  "/multi.js": ("backend/multi.js", "text/javascript; charset=utf-8"),
                  "/multi.css": ("backend/multi.css","text/css; charset=utf-8"),"/": ("backend/portal.html", "text/html; charset=utf-8"),
                  "/acm.js": ("src/acm.js", "text/javascript; charset=utf-8"),
                  "/fleet.js": ("backend/fleet.js", "text/javascript; charset=utf-8"),
                  "/media-center.js": ("backend/media-center.js","text/javascript; charset=utf-8"),
                  "/deploy.js": ("backend/deploy.js", "text/javascript; charset=utf-8"),
                  "/wizard.js": ("backend/wizard.js", "text/javascript; charset=utf-8"),
                  "/explorer.js": ("backend/explorer.js","text/javascript; charset=utf-8"),
                  "/cloud.js": ("backend/cloud.js", "text/javascript; charset=utf-8"),
                  "/app.js": ("backend/app.js", "text/javascript; charset=utf-8"),
                  "/theme.css": ("src/theme.css", "text/css; charset=utf-8"),
                  "/console.css": ("backend/console.css", "text/css; charset=utf-8")}
        if self.command == "GET" and self.path in assets:
            path, mime = assets[self.path]
            return self.reply(200, (ROOT/path).read_bytes(), mime)
        if self.command == "GET" and self.path == "/auth-mode":
            return self.reply(200, {"sso":bool(server.sso), "otp":hasattr(server,"otp")})
        leases = getattr(server, "leases", None)
        otp = getattr(server, "otp", None)
        def otp_data():
            size = int(self.headers.get("Content-Length", 0))
            check(0 < size <= 256 and self.headers.get_content_type() == "application/json")
            obj = json.loads(self.rfile.read(size), object_pairs_hook=planning.unique)
            check(type(obj) is dict)
            return obj

        if otp and self.path == "/api/v1/otp-login" and self.command == "POST":
            data = otp_data()
            check(set(data) == {"role","code"})
            role = data["role"]
            status, result = otp.act(role, "login", value=data["code"])
            if status != 200:
                return self.reply(status, result)
            lease = leases.issue(("north", role), time.monotonic(), otp=True)
            if not lease:
                return self.reply(503, {})
            return self.reply(200, {}, headers=[("X-Portal-Session", lease)])
        leased = None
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
            if leases and not principal:
                leased = leases.lookup(token, time.monotonic())
                principal = leased
        if not principal or (not leased and time.monotonic() >= server.expires):
            return self.reply(401, {"error": "session"})
        if self.path == "/api/v1/browser-session" and self.command == "POST":
            if not leased:
                return self.reply(401, {"error":"session"})
            if self.headers.get("X-Portal-Session") == "logout":
                leases.entries.pop(token, None)
                return self.reply(200, {})
            touch = self.headers.get("X-Portal-Session") == "activity"
            now = time.monotonic()
            if not leases.lookup(token, now, touch):
                return self.reply(401, {"error":"session"})
            _, idle, limit = leases.entries[token]
            return self.reply(200, dict(remaining=idle-now, limit=limit-now))
        account, role = principal[:2]
        if self.command == "GET" and self.path == "/api/v1/workspace" and not server.sso:
            expected = self.headers.get_all("X-Portal-Expected-Role", [])
            if expected and expected != [role]:
                return self.reply(403, {"error": "role_mismatch"})
        actor = principal[2] if len(principal) > 2 else bootstrap.digest(["lab", account, role])
        enabled = otp and account == "north" and role in portal_otp.ROLES
        if self.path=="/api/v1/desk":
            if (not enabled or not leased or token not in leases.otp or self.command!="POST"
                    or self.headers.get_all("Origin",[])!=[server.origin]
                    or self.headers.get_all("X-Portal-Expected-Role",[])!=[role]):
                return self.reply(403,{})
            import custody_gate
            try:
                path=os.environ.get('AEVP_DESK_SOCKET','/run/aevp-control/desk.sock')
                status,result=custody_gate.desk(path,token,role,self.headers,otp_data())
                return self.reply(status,result)
            except (OSError,ValueError,TypeError,KeyError):
                return self.reply(503,{})
        if self.path in ("/api/v1/custody-approval", "/api/v1/custody-status"):
            if not enabled or not leased or token not in leases.otp or self.command!="POST":
                return self.reply(403,{})
            import custody_gate
            try:
                data = otp_data()
                folder = otp.file.parent
                if self.path.endswith("-status"):
                    if data or self.headers.get_all("X-Portal-Expected-Role", []) != [role]:
                        return self.reply(403, {})
                    try:
                        return self.reply(200, custody_gate.snapshot(folder))
                    except (OSError, ValueError, TypeError, KeyError):
                        return self.reply(503, {})
                managed = (folder/"bao-status.json").exists()
                if managed:
                    initialized = custody_gate.snapshot(folder)["initialized"]
                    if data and initialized:
                        return self.reply(409, {})
                result=custody_gate.act(folder,role,actor,data)
                if managed:
                    result["initialized"] = initialized
            except (OSError,ValueError,TypeError,KeyError):
                return self.reply(403,{})
            return self.reply(200,result)
        if self.path == "/api/v1/otp" and self.command == "POST":
            if not enabled or not leased or token in leases.otp:
                return self.reply(403, {})
            data = otp_data()
            op = data.get("action")
            check(op in ("start","cancel","confirm","remove"))
            check(set(data) == ({"action","code"} if op == "confirm" else {"action"}))
            status, result = otp.act(role, op, token, data.get("code"))
            if status == 200 and op in ("confirm","remove"):
                for other, entry in list(leases.entries.items()):
                    if entry[0] == principal and other != token:
                        leases.entries.pop(other)
                        leases.otp.discard(other)
            return self.reply(status, result)
        workspace = server.spaces[account]
        if self.path == "/api/v1/disk-guard":
            self.close_connection = True
            path = os.getenv('AEVP_DISK_IPC')
            if (not path or account!='north' or role not in ('engineer','reviewer')
                    or self.command not in ('GET','POST')
                    or self.headers.get_all('X-Portal-Expected-Role',[])!=[role]
                    or (self.command=='POST' and self.headers.get_all('Origin',[])!=[server.origin])):
                return self.reply(403,{})
            import disk_api
            return self.reply(*disk_api.dispatch(path, workspace.mirror, role, bootstrap.digest([actor]),
                                                  otp_data() if self.command=='POST' else None))
        if self.path == "/api/v1/wlc-envelope":
            self.close_connection = True
            if (not enabled or role != "reviewer" or not leased or token not in leases.otp
                    or not public_gateway.sealed("live") or self.command != "POST"
                    or self.headers.get_all("Origin", []) != [server.origin]
                    or self.headers.get_all("X-Portal-Expected-Role", []) != [role]
                    or self.headers.get_content_type() != "application/json"):
                return self.reply(403, {})
            try:
                from public_read import sealed as vault
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size <= 1024:
                    raise ValueError
                body = json.loads(self.rfile.read(size), object_pairs_hook=planning.unique)
                if body == {}:
                    return self.reply(200, vault.public())
                if not isinstance(body, dict) or set(body) != {"slot","rev","ref","box"}:
                    raise ValueError
                public_gateway.handle(workspace, role, actor,
                    dict(mode="live", op="bind", auth="ak", slot=body["slot"], rev=body["rev"]),
                    envelope=(body["ref"],body["box"]))
            except Exception:
                return self.reply(409, {})
            return self.reply(200, {"bound": True})
        if self.path == "/api/v1/key-lab":
            import credential_lab
            check(account=="north" and self.command=="POST" and self.server.server_port==49187)
            size=int(self.headers.get("Content-Length","0"))
            check(0<size<=2048 and self.headers.get_content_type()=="application/json")
            body=json.loads(self.rfile.read(size),object_pairs_hook=planning.unique)
            result=credential_lab.rpc(workspace.folder.parent,role,body)
            return self.reply(403 if "error" in result else 200,result)
        if self.path == "/api/v1/automation":
            import automation_lab
            if role not in ("engineer","reviewer"):
                raise PermissionError()
            body=None
            if self.command=="POST":
                if role!="engineer":
                    raise PermissionError()
                size=int(self.headers.get("Content-Length","0"))
                check(0<size<=2048 and self.headers.get_content_type()=="application/json")
                body=json.loads(self.rfile.read(size),object_pairs_hook=planning.unique)
                check(type(body) is dict)
            else:
                check(self.command=="GET")
            return self.reply(200,automation_lab.api(workspace,role,actor,body))
        if self.path == "/api/v1/explorer":
            import explorer
            if role not in ("engineer","reviewer") or self.command != "POST":
                raise PermissionError()
            size=int(self.headers.get("Content-Length","0"))
            check(0<size<=131072 and self.headers.get_content_type()=="application/json")
            body=json.loads(self.rfile.read(size),object_pairs_hook=planning.unique)
            security=otp.view(role, token not in leases.otp) if enabled and leased else None
            return self.reply(200,explorer.query(body,check,workspace,DEMO_FLEET,actor,role,server,security))
        if self.path in ("/api/v1/media-lab","/api/v1/media-lab.zip","/api/v1/media-manifest.zip"):
            export=self.path.endswith(".zip")
            cmd=None
            if self.command=="POST":
                if role!="engineer" or export:
                    raise PermissionError()
                size=int(self.headers.get("Content-Length","0"))
                check(0<size<=1024 and self.headers.get_content_type()=="application/json")
                cmd=json.loads(self.rfile.read(size),object_pairs_hook=planning.unique)
                check(isinstance(cmd,dict) and type(cmd.get("rev")) is int)
            with workspace.worker.lock, connect(workspace.database) as db:
                if cmd is None:
                    db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                elif (workspace.folder/".maintenance").exists():
                    raise Conflict()
                snapshot=media_center.process(db,workspace,actor,cmd)
                if export:
                    kind='教学清单' if 'manifest' in self.path else '验收报告'
                    if kind=='教学清单' and snapshot['status']!='已验签': raise Conflict()
                    storage=media_store.snapshot(db)
                    wizard=planning.snapshot(db,account)['wizard']
                    storage['preflight']=media_store.preflight(db,wizard,workspace.lab/'media' if (workspace.lab/'media').is_dir() else workspace.lab)
                    storage['reports']={k:wizard['gate']['reports'][k]['status'] for k in ('images','payload')}
                    content=media_center.archive(workspace,snapshot,storage,kind)
            if export:
                return self.reply(200,content,"application/zip")
            return self.reply(200,snapshot)
        if self.path in ("/api/v1/group-review","/api/v1/group-review.zip"):
            archive = self.path.endswith(".zip")
            command = None
            if self.command == "POST":
                if role != "engineer" or archive:
                    raise PermissionError()
                size = int(self.headers.get("Content-Length","0"))
                check(0 < size <= 16384 and self.headers.get_content_type()=="application/json")
                command = json.loads(self.rfile.read(size), object_pairs_hook=planning.unique)
                check(isinstance(command,dict) and command.get("op") in ("manual","auto","move","restore","create","rename","delete"))
            with workspace.worker.lock, connect(workspace.database) as db:
                if command is None:
                    db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                elif (workspace.folder / ".maintenance").exists():
                    raise Conflict()
                snapshot = group_review.process(db,DEMO_FLEET,actor,command)
            if archive:
                return self.reply(200,group_review.archive(workspace,snapshot),"application/zip")
            return self.reply(200,snapshot)
        if self.path in ("/api/v1/identity-review","/api/v1/identity-review.zip"):
            archive = self.path.endswith(".zip")
            if self.command == "POST":
                if role != "engineer" or archive:
                    raise PermissionError()
                size = int(self.headers.get("Content-Length","0"))
                check(0 < size <= 512 and self.headers.get_content_type()=="application/json")
                data = json.loads(self.rfile.read(size),object_pairs_hook=planning.unique)
                with workspace.worker.lock:
                    if (workspace.folder / ".maintenance").exists():
                        raise Conflict()
                    state = identity_review.drills(workspace,data,write)
                return self.reply(200,state)
            with connect(workspace.database) as db:
                db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                snapshot = identity_review.evidence(workspace,db)
            if archive:
                return self.reply(200,identity_review.archive(workspace,snapshot),"application/zip")
            return self.reply(200,snapshot)
        review = re.fullmatch(r"/api/v1/acm-review/(shared|isolated)([.]zip)?", self.path)
        if review:
            mode, archive = review.groups()
            if self.command == "POST":
                if role != "engineer" or archive:
                    raise PermissionError()
                size = int(self.headers.get("Content-Length", "0"))
                check(0 < size <= 512 and self.headers.get_content_type() == "application/json")
                data = json.loads(self.rfile.read(size), object_pairs_hook=planning.unique)
                with workspace.worker.lock:
                    if (workspace.folder / ".maintenance").exists():
                        raise Conflict()
                    state = acm_review.advance(workspace, mode, data, write)
            else:
                _, state = acm_review.load(workspace, mode)
            if archive:
                return self.reply(200, acm_review.export(workspace, mode, state), "application/zip")
            payload = {k:v for k,v in state.items() if k != "snapshots"}
            if self.command == "GET":
                payload["pack"] = acm_review.PACK[mode]
            return self.reply(200, payload)
        if self.path == '/api/v1/monitor-alerts':
            if account!='north' or role!='engineer' or not getattr(server,'monitor_enabled',False):
                raise PermissionError()
            payload=None
            if self.command=='POST':
                size=int(self.headers.get('Content-Length','0'))
                check(0<size<=1024 and self.headers.get_content_type()=='application/json')
                payload=json.loads(self.rfile.read(size),object_pairs_hook=planning.unique)
                check(type(payload) is dict)
            else:
                check(self.command=='GET')
            return self.reply(200,ops_alerts.process(payload))
        if self.command == 'GET' and self.path.startswith('/api/v1/performance/'):
            if account != 'north' or role != 'engineer':
                raise PermissionError()
            window = self.path.split('/')[-1]
            check(window in ('900','3600','21600','86400','604800','2592000','15552000'))
            def perf_read(name):
                return json.loads(Path('/tmp/ae-perf-'+name+'.json').read_text())
            if window == '3600' and self.headers.get('X-Portal-Chart') == 'alerts':
                samples = perf_read(window)['samples']
                return self.reply(200, dict(samples=[{k:r.get(k) for k in ('t','cpu','mem','disk','db','wait','free')}
                                                     for r in samples], events=perf_read('events')))
            payload = perf_read(window)
            payload['forecast'] = perf_read('15552000')['forecast']
            payload['events'] = perf_read('events')
            payload['now'] = int(time.time())
            return self.reply(200, payload)
        if self.command == "POST":
            action = self.path.removeprefix("/api/v1/")
            if not self.path.startswith("/api/v1/") or action not in PERMISSIONS[role]:
                return self.reply(403, {"error": "permission"})
            size = int(self.headers.get("Content-Length", "0"))
            check(0 < size <= (262144 if action == "link-evidence" else 16384 if action in ("multi","custody") or action in planning.ENGINEER or action in ("site-agent","site-progress","site-authorization","site-usage","site-release","site-review") else 1024) and self.headers.get_content_type() == "application/json")
            data = json.loads(self.rfile.read(size), object_pairs_hook=planning.unique)
            check(isinstance(data, dict))
            if action == "public-read":
                public_gateway.handle(workspace,role,actor,data)
            with workspace.worker.lock:
                if action == "public-read":
                    pass
                elif action == "cloud-change":
                    with connect(workspace.database) as db:
                        maintenance.authorize(db, workspace, action)
                        cloud_registry.handle(db, role, actor, data, account)
                elif action.startswith("maintenance-"):
                    check(not data)
                    with connect(workspace.database) as db:
                        maintenance.authorize(db, workspace, action)
                elif action == "cluster-scan":
                    with connect(workspace.database) as db:
                        maintenance.authorize(db, workspace, action)
                    workspace.scans.submit(data)
                elif action == "ops-policy":
                    if account != 'north' or role != 'engineer':
                        raise PermissionError()
                    path = Path('/tmp/ops09-policy.json')
                    cfg = json.loads(path.read_text()) if path.exists() else {}
                    if set(data) == {'minutes'}:
                        check(type(data['minutes']) is int and data['minutes'] in (5, 15, 60))
                        cfg['minutes'] = data['minutes']
                    else:
                        check(data == {'inspect': True} and data['inspect'] is True)
                        if time.time() - cfg.get('requested', 0) < 60:
                            raise Conflict()
                        cfg['requested'] = time.time()
                    write(path, cfg)
                elif action == "transfer":
                    return self.reply(202,transfers(workspace,role,data))
                elif action == "vault":
                    return self.reply(202,repository_view(workspace,role,data))
                elif action == "custody":
                    return self.reply(200,recovery.custody(workspace,role,actor,data))
                elif action == "platform-dr":
                    return self.reply(202,recovery.platform_dr(workspace,role,data))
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
                    if action=="multi":
                        review_log.decide(workspace,action,data,actor,lambda: workspace.multi.handle(role,actor,data),write)
                    else:
                        submitted = review_log.decide(workspace, action, data, actor,
                            lambda: workspace.handle(action, data, server.validators, actor), write)
            if action != "task-drill":
                workspace.worker.wake.set()
        elif self.path == "/api/v1/transfer":
            return self.reply(200,transfers(workspace,role))
        elif self.path == "/api/v1/vault":
            return self.reply(200,repository_view(workspace,role))
        elif self.path == "/api/v1/custody":
            return self.reply(200,recovery.custody(workspace,role,actor))
        elif re.fullmatch(r"/api/v1/custody/[0-9a-f]{16}",self.path):
            return self.reply(200,recovery.custody(workspace,role,actor,report=self.path.split("/")[-1]))
        elif re.fullmatch(r"/api/v1/platform-dr/portable(?:/dr-[0-9a-f]{24})?",self.path):
            import shutil
            state=recovery.platform_dr(workspace,role)
            batch=self.path.split('/')[-1] if self.path.count('/')==5 else state['batch']
            row=next((x for x in state.get('catalog',{}).get('rows',[]) if x['batch']==batch),{})
            meta=row.get('portable',{})
            if not state['online'] or meta.get('phase')!='已签名' or meta.get('batch')!=batch:
                raise PermissionError()
            bundle=portable_path(batch,meta)
            with bundle.open('rb') as stream:
                return download_kit(self,stream,meta["size"])
        elif self.path in ("/api/v1/platform-dr","/api/v1/platform-dr.zip"):
            export=self.path.endswith(".zip")
            return self.reply(200,recovery.platform_dr(workspace,role,export=export),"application/zip" if export else "application/json")
        elif self.path.startswith("/api/v1/recovery/"):
            match = re.fullmatch(r"/api/v1/recovery/([a-f0-9]{24})([.]zip)?",self.path)
            if not match:
                return self.reply(404, {"error":"path"})
            if role not in ("engineer","reviewer"):
                raise PermissionError()
            with workspace.worker.lock:
                if match[2]:
                    return self.reply(200,recovery.report(workspace,match[1]),"application/zip")
                return self.reply(200,recovery.compare(workspace,match[1]))
        elif self.path.startswith("/api/v1/engineering/"):
            import engineering_archive
            match = re.fullmatch(r"/api/v1/engineering/([a-f0-9]{24})/([1-9][0-9]{0,8})/([0-9])[.]zip", self.path)
            if not match:
                return self.reply(404, {"error": "path"})
            with connect(workspace.database) as db:
                bundle = engineering_archive.export(db, workspace.signer, match[1], int(match[2]), int(match[3]))
            return self.reply(200, bundle, "application/zip")
        elif self.path == "/api/v1/verifier":
            public = workspace.signer.public_key()
            fmt = serialization.PublicFormat.SubjectPublicKeyInfo
            pin = dict(name=account + " / Portal", active=True,
                       fp=hashlib.sha256(public.public_bytes(serialization.Encoding.DER, fmt)).hexdigest(),
                       pem=public.public_bytes(serialization.Encoding.PEM, fmt).decode())
            value = base64.b64encode(json.dumps(pin).encode()).decode()
            page = VERIFY_PAGE.replace('data-project-key=""', f'data-project-key="{value}"', 1)
            return self.reply(200, page.encode(), "application/octet-stream")
        elif self.path.startswith("/api/v1/acceptance/"):
            match = re.fullmatch(r"/api/v1/acceptance/([1-9][0-9]{0,9})([.]zip)?", self.path)
            if not match:
                return self.reply(404, {"error":"path"})
            batch = int(match[1])
            report = workspace.multi.acceptance(batch)
            if match[2]:
                if role not in ("engineer","reviewer"):
                    return self.reply(403, {"error":"permission"})
                return self.reply(200, multi_delivery.archive(report, workspace.signer), "application/zip")
            return self.reply(200, report)
        elif self.path.startswith("/api/v1/live/") and self.command == "GET":
            pass
        elif self.path != "/api/v1/workspace":
            return self.reply(404, {"error": "path"})
        scope = self.path.removeprefix("/api/v1/live/") if self.path.startswith("/api/v1/live/") else None
        if scope is not None and scope not in LIVE_FIELDS:
            return self.reply(404, {"error": "path"})
        if scope in ("overview", "queue", "health", "scanCenter") and role == "engineer":
            with connect(workspace.database) as db:
                db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                result = dict(queue=workspace.live_queue(db))
            if scope == "overview":
                result["backups"] = sorted((json.loads(f.read_text()) for f in workspace.folder.glob("*.record")),
                                           key=lambda row: row["created"], reverse=True)
        else:
            result = workspace.snapshot(role, actor)
        if role == "reviewer":
            index = review_log.read(workspace)
            for item in index["open"].values():
                item["self"] = item["author"] == actor
                item["author"] = item["author"][:12]
            result["reviewIndex"] = index
            if account == "north" and getattr(server, "monitor_enabled", False):
                live = ops_alerts.process()["live"]
                result["reviewAlerts"] = review_log.alert_summary(live, time.time())
            for item in result["planning"]["reviews"]:
                item["self"] = item["author"] == actor
            if result["repository"]["proposal"]:
                result["repository"]["proposed"] = workspace.repository.counts("proposal")
        if self.path == "/api/v1/review-cluster" and self.command == "POST":
            result["reviewTaskId"] = submitted
        if role == 'engineer':
            result['monitorEnabled'] = getattr(server,'monitor_enabled',False)
            result['scans'] = workspace.scans.view()
            result['taskDrills'] = task_drills(workspace.folder)
        now = time.time()
        worker = workspace.worker
        result['opsClock'] = dict(now=now, alive=worker.is_alive(), poll=getattr(worker,'last_poll',None))
        if account == "north" and role == "engineer":
            if result.get('monitorEnabled'):
                live=ops_alerts.process()['live']
                if 'runtime' in live:
                    result['podRuntime']=live['runtime'] if now-live.get('heartbeat',0)<=45 else {'stale':True}
            for field, name in (('ops','ops09'), ('opsPolicy','ops09-policy')):
                try:
                    result[field] = json.loads(Path('/tmp/'+name+'.json').read_text())
                except (OSError, ValueError):
                    result[field] = None
        if server.oidc or server.sso:
            result["identity"] = {"provider":"SSO" if server.sso else "OIDC", "subjectHash":principal[2]}
        if enabled and leased:
            result["security"] = otp.view(role, token not in leases.otp)
        if (leases and not leased and self.command == "GET" and self.path == "/api/v1/workspace"
                and self.headers.get("X-Portal-Session") == "login"):
            lease = leases.issue(principal, time.monotonic())
            if not lease:
                return self.reply(503, {"error":"busy"})
            if enabled:
                otp.act(role, "token")
                result["security"] = otp.view(role, True)
            return self.reply(200, result, headers=[("X-Portal-Session", lease)])
        if leased and self.path == "/api/v1/workspace" and self.headers.get("X-Portal-Session") == "login":
            return self.reply(200, result, headers=[("X-Portal-Leased", "1")])
        if scope:
            result = {k: result[k] for k in LIVE_FIELDS[scope].split() if k in result}
        self.reply(200, result)

    def do_GET(self):
        try:
            self.process()
        except (Invalid, ValueError, TypeError, RecursionError, KeyError, IndexError):
            self.reply(400, {"error": "invalid"})
        except PermissionError:
            self.reply(403, {"error":"scope"})
        except FileNotFoundError:
            self.reply(404, {"error": "missing"})
        except Conflict:
            self.reply(409, {"error": "conflict"})
        except Exception as error:
            print("Service error:", type(error).__name__, file=sys.stderr)
            self.reply(500, {"error": "internal"})

    do_POST = do_GET


class BrowserSessions:
    """Per-login bearer leases, independent of appliance bootstrap rotation."""
    def __init__(self):
        self.entries = {}
        self.otp = set()

    def issue(self, principal, now, otp=False):
        self.entries = {k:v for k,v in self.entries.items() if v[1] > now}
        self.otp.intersection_update(self.entries)
        if len(self.entries) >= 512:
            return None
        key = secrets.token_urlsafe(32)
        if otp:
            self.otp.add("Bearer "+key)
        self.entries["Bearer "+key] = (principal, now+1800, now+28800)
        return key

    def lookup(self, token, now, touch=False):
        entry = self.entries.get(token)
        if not entry:
            return None
        principal, idle, limit = entry
        if now >= idle:
            del self.entries[token]
            return None
        if touch:
            self.entries[token] = (principal, min(now+1800, limit), limit)
        return principal


class Portal(HTTPServer):
    def server_close(self):
        if getattr(self,'sso',None):
            self.sso.provider.close()
        spaces = list(getattr(self, "spaces", {}).values())
        for space in spaces:
            if hasattr(space, 'scans'):
                space.scans.stop.set()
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
        space.scans = cluster_scan.Scans(space)
        space.scans.start()
        space.worker.start()
        space.worker.wake.set()
    server.expires = time.monotonic() + 3600
    if verifier or sso:
        (lab / "sessions.json").unlink(missing_ok=True)
        return server
    if os.getenv("AEVP_APPLIANCE") == "1" and int(port) == 58769:
        server.leases = BrowserSessions()
        server.otp = portal_otp.TeachingOTP(lab)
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
        public_gateway.start(server.spaces["north"])
        server.monitor_enabled=os.getenv('AEVP_APPLIANCE')=='1' and int(sys.argv[2])==58769
        if server.monitor_enabled:
            ops_alerts.PATH=lab/'north'/'ops-alerts-v1.json'
            ops_alerts.start()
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
