"""Isolated AAP workflow simulator. Uses the controller transport, never a configured endpoint."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import secrets
import threading
import time

from psycopg.types.json import Jsonb
from executor.aap import Controller, require
from ledger import connect
import install_guard as guard
from bootstrap import digest


def describe(template):
    # The mock's template inventory is independent of what the caller requested.
    observed = json.loads((guard.ROOT/"config/install-scheduling.json").read_bytes())[str(template)]
    return dict(observed, project=json.loads(guard.delivery.LOCK.read_bytes())["source"],
                environment=guard.runtime()["digest"], jobSlicing=1, concurrent=False,
                schedules=False, prompts=False, approval=True)


def check_template(client, route):
    path = "workflow_job_templates/{}/".format(route["template"])
    require(digest(client.call(path)) == digest(route["constraints"]))


def receive(db, template, variables, path, body):
    intent = variables["aevp_job"]
    if path == f"workflow_job_templates/{template}/" and body is None:
        return describe(template)
    if path == f"workflow_job_templates/{template}/launch/":
        require(digest(body) == digest({"extra_vars":variables}))
        require(variables["compatibility"] == guard.compatibility(guard.baseline(), variables["openshift_version"],
                variables["target_arch"], "public" if template == 41 else "apsara", variables["method"], "AAP"))
        require(variables["toolchain"] == guard.select(guard.baseline(), variables["openshift_version"],
                variables["target_arch"], "public" if template == 41 else "apsara"))
        require(variables["simulation"] is True and variables["binding"] == digest(describe(template)))
        db.execute("""INSERT INTO mock_workflows(intent,template,variables,status)
                      VALUES (%s,%s,%s,'pending') ON CONFLICT(intent) DO NOTHING""",
                   (intent, template, Jsonb(variables)))
    row = db.execute("""SELECT id,status,completed,template,variables FROM mock_workflows
                        WHERE intent=%s FOR UPDATE""", (intent,)).fetchone()
    search = "workflow_jobs/?aevp_job="+intent
    if not row:
        require(path == search and body is None)
        return {"results":[]}
    ident, state, n, expected, saved = row
    require(template == expected and digest(variables) == digest(saved))
    base = f"workflow_jobs/{ident}/"
    if path == f"workflow_job_templates/{template}/launch/":
        return {"workflow_job":ident}
    if path == base+"cancel/":
        require(body == {})
        if state in ("running","pending"):
            state = "canceled"
    elif path == base:
        require(body is None)
        # Advance only the mock clock. Each poll observes one dependency becoming ready.
        require(variables["binding"] == digest(describe(template)))
        if state == "pending":
            state = "running"
        elif state == "running":
            n += 1
            if n == 6:
                state = "successful"
    else:
        require(path == search and body is None)
    db.execute("UPDATE mock_workflows SET status=%s,completed=%s WHERE id=%s", (state,n,ident))
    job = dict(id=ident, workflow_job_template=template, extra_vars=variables, status=state,
               nodes=[dict(job=ident*10+i, stage=i, status="successful") for i in range(n)])
    return {"results":[job]} if path == search else job


@contextmanager
def controller(database, template, variables):
    token = secrets.token_urlsafe(24)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.connection.settimeout(2)
            try:
                require(self.headers.get("Authorization") == "Bearer "+token)
                size = int(self.headers.get("Content-Length", 0))
                require(0 <= size <= 4096)
                body = json.loads(self.rfile.read(size)) if size else None
                path = self.path.removeprefix("/api/controller/v2/")
                require((body is None) == (self.command == "GET"))
                with connect(database) as db:
                    reply = receive(db, template, variables, path, body)
                data = json.dumps(reply).encode()
            except Exception:
                self.send_error(400)
                return
            self.send_response(200)
            self.end_headers()
            self.wfile.write(data)

        do_POST = do_GET

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            client = Controller(None, server.server_port, template, shared=True)
            client.token = token
            yield client
        finally:
            server.shutdown()
            thread.join()


def run(database, item, intent, frozen, stopped, update, recheck):
    route = item["route"]
    template = route["template"]
    variables = dict(aevp_job=intent, aevp_plan=frozen, inventory_ref=route["inventory"],
                     method=item["method"], compatibility=item["compatibility"],
                     openshift_version=item["version"], target_arch=item["targetArch"], toolchain=item["toolchain"],
                     simulation=True, binding=digest(route["constraints"]))
    if 'inputs' in item:
        variables['pipeline_inputs']=item['inputs']
    with controller(database, template, variables) as api:
        def lookup():
            matches = api.call("workflow_jobs/?aevp_job="+intent)["results"]
            require(len(matches) <= 1)
            if matches:
                job = matches[0]
                require(job["workflow_job_template"] == template and digest(job["extra_vars"]) == digest(variables))
                return job["id"]

        check_template(api, route)
        remote = lookup()
        if remote is None:
            if stopped():
                return "Cancelled"
            recheck()
            try:
                remote = api.call(f"workflow_job_templates/{template}/launch/",
                                  dict(extra_vars=variables))["workflow_job"]
            except (OSError, ValueError, KeyError):
                update(None, 0, "Reconciling")
                remote = lookup()
        require(type(remote) is int and remote > 0)
        for _ in range(15):
            cancel = stopped()
            path = f"workflow_jobs/{remote}/"
            if not cancel:
                check_template(api, route)
                recheck()
            job = api.call(path+"cancel/", {}) if cancel else api.call(path)
            require(job["id"] == remote and job["workflow_job_template"] == template
                    and digest(job["extra_vars"]) == digest(variables))
            n = len(job["nodes"])
            require(n <= 6 and job["nodes"] == [dict(job=remote*10+i, stage=i, status="successful")
                                               for i in range(n)])
            update(remote, n, "Running")
            if job["status"] == "successful":
                require(n == 6)
                return "Passed"
            if job["status"] == "canceled":
                return "Cancelled"
            require(job["status"] in ("pending","running"))
            time.sleep(.15)
        raise TimeoutError()
