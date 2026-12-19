"""One reconcile step for a local AAP controller API simulator. No cloud credentials."""
from datetime import datetime
from contextlib import closing, contextmanager
import hashlib
import json
from pathlib import Path
import sqlite3
import time
from urllib import request


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def require(value):
    if not value:
        raise ValueError("ambiguous or mismatched execution identity")


class Controller:
    def __init__(self, directory, port, template=7, shared=None):
        require(type(port) is int and 0 < port < 65536 and type(template) is int and template > 0)
        self.token = "fixture-only"
        self.template = template
        self.port = port
        self.root = f"http://127.0.0.1:{port}/api/controller/v2/"
        self.client = request.build_opener(request.ProxyHandler({}), NoRedirect())
        self.shared = shared
        if shared is not None:
            return
        Path(directory).mkdir(mode=0o700, exist_ok=True)
        self.path = Path(directory)/"aap.db"
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS dispatch (
                job TEXT PRIMARY KEY, intent TEXT NOT NULL, remote INTEGER UNIQUE,
                result TEXT, cancelled INTEGER NOT NULL DEFAULT 0)""")

    @contextmanager
    def transaction(self, key):
        if self.shared is not None:
            with self.shared.transaction(key) as execute:
                yield execute
        else:
            with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                yield db.execute

    def call(self, route, body=None):
        raw = None if body is None else json.dumps(body).encode()
        req = request.Request(self.root+route, data=raw,
                              headers={"Content-Type":"application/json", "Authorization":"Bearer "+self.token})
        with self.client.open(req, timeout=4) as response:
            data = response.read(1048577)
            require(len(data) <= 1048576)
            return json.loads(data or b"{}")

    def lookup(self, variables):
        matches = []
        for page in range(1, 21):
            # Never follow a server-supplied URL.
            data = self.call(f"jobs/?job_template={self.template}&page_size=100&page={page}&order_by=id")
            for row in data["results"]:
                extra = row["extra_vars"]
                extra = json.loads(extra) if isinstance(extra, str) else extra
                if extra.get("aevp_job") == variables["aevp_job"]:
                    require(row["job_template"] == self.template and extra == variables)
                    matches.append(row["id"])
            if not data["next"]:
                require(len(matches) <= 1)
                return matches[0] if matches else None
        raise ValueError("incomplete AAP search")

    @staticmethod
    def active(item, run):
        m, spec, status = run["metadata"], item["spec"], run.get("status", {})
        return (run["kind"] == "ValidationRun" and m["name"] == spec["runName"] and
                m["namespace"] == item["metadata"]["namespace"] and m["uid"] == spec["runUID"] and
                m.get("labels", {}).get("aevp.sammzhu.github.io/managed") == "true" and
                not m.get("deletionTimestamp") and not run["spec"]["cancel"] and
                run["spec"].get("executor") == "ExternalSimulation" and
                status.get("phase") == "Running" and status.get("requestUID") == item["metadata"]["uid"] and
                status.get("approvalRef") == spec["approval"] and status.get("jobID") == spec["jobID"] and
                status.get("planDigest") == spec["planDigest"])

    def step(self, item, read_run, now=None):
        spec, meta = item["spec"], item["metadata"]
        key = spec["jobID"]
        canonical = lambda value: json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
        uid = [meta["namespace"], spec["runUID"]]
        require(item["kind"] == "ExecutionRequest" and spec["mode"] == "Simulation" and
                key == hashlib.sha256(canonical(uid+[spec["planDigest"]])).hexdigest() and
                meta["name"] == "job-"+hashlib.sha256(canonical(uid)).hexdigest())
        variables = dict(aevp_job=key, aevp_request=meta["uid"], aevp_plan=spec["planDigest"],
                         aevp_namespace=meta["namespace"], aevp_run=spec["runUID"])
        intent = hashlib.sha256(canonical([self.port, self.template, meta["uid"], spec])).hexdigest()
        deadline = datetime.fromisoformat(spec["expiresAt"]).timestamp()
        allowed = self.active(item, read_run()) and not meta.get("deletionTimestamp") and (time.time() if now is None else now) < deadline
        if item.get("status"):
            require(item["status"]["requestUID"] == meta["uid"] and item["status"]["jobID"] == key)
            return item["status"]
        with self.transaction(key) as execute:
            existing = execute("SELECT intent,remote,result,cancelled FROM dispatch WHERE job=?", (key,)).fetchone()
            if existing:
                require(existing[0] == intent)
                remote, result, cancelled = existing[1:]
                if result:
                    return self.receipt(variables, result)
                if not allowed:
                    execute("UPDATE dispatch SET cancelled=1 WHERE job=? AND cancelled=0", (key,))
            else:
                if not allowed:
                    return None
                remote = self.lookup(variables)
                cancelled = False
                execute("INSERT INTO dispatch(job,intent,remote) VALUES (?,?,?)", (key,intent,remote))
        # Claim commits before launch. A timeout or process death permits lookup only.
        if not existing and remote is None:
            if not self.active(item, read_run()) or (now is None and time.time() >= deadline):
                return None
            launch = self.call(f"job_templates/{self.template}/launch/", {"extra_vars":variables})
            require(not launch.get("ignored_fields"))
            remote = launch["job"]
        if remote is None:
            remote = self.lookup(variables)
            if remote is None:
                return None
        require(type(remote) is int and remote > 0)
        job = self.call(f"jobs/{remote}/")
        extra = job["extra_vars"]
        require(job["id"] == remote and job["job_template"] == self.template and
                (json.loads(extra) if isinstance(extra,str) else extra) == variables)
        with self.transaction(key) as execute:
            row = execute("SELECT remote,result,cancelled FROM dispatch WHERE job=?", (key,)).fetchone()
            require(row[0] in (None,remote))
            if row[1]:
                return self.receipt(variables, row[1])
            execute("UPDATE dispatch SET remote=? WHERE job=?", (remote,key))
            status = job["status"]
            stopped = (row[2] or cancelled or not allowed or not self.active(item, read_run())
                       or (now is None and time.time() >= deadline))
            if status in ("new","pending","waiting","running"):
                if stopped and row[2] != 2:
                    self.call(f"jobs/{remote}/cancel/", {})
                    execute("UPDATE dispatch SET cancelled=2 WHERE job=?", (key,))
                return None
            require(status in ("successful","failed","error","canceled"))
            result = "Succeeded" if status == "successful" and not stopped else "Failed"
            execute("UPDATE dispatch SET result=? WHERE job=?", (result,key))
            return self.receipt(variables, result)

    @staticmethod
    def receipt(variables, result):
        return dict(jobID=variables["aevp_job"],requestUID=variables["aevp_request"],outcome=result)
