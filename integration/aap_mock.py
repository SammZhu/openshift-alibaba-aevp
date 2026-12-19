"""Loopback AAP API fixture. No registration or live template launch."""
import contextlib
from concurrent.futures import ThreadPoolExecutor
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from http.client import RemoteDisconnected
from pathlib import Path
import sys
from threading import Thread
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from executor.aap import Controller


@contextlib.contextmanager
def mock(*, last_id=0):
    state = dict(jobs=[], drop=False, cancels=0, launches=0)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, value, code=200):
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(value).encode())

        def do_GET(self):
            path = urlsplit(self.path)
            if self.headers.get("Authorization") != "Bearer fixture-only":
                return self.send({}, 401)
            if path.path == "/api/controller/v2/jobs/":
                query = parse_qs(path.query)
                assert query["job_template"] == ["7"]
                if query["page"] == ["1"]:
                    return self.send(dict(results=[], next="https://example.invalid/not-followed"))
                return self.send(dict(results=state["jobs"], next=None))
            for job in state["jobs"]:
                if path.path == f"/api/controller/v2/jobs/{job['id']}/":
                    return self.send(job)
            self.send({}, 404)

        def do_POST(self):
            if self.headers.get("Authorization") != "Bearer fixture-only":
                return self.send({}, 401)
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path == "/api/controller/v2/job_templates/7/launch/":
                assert set(body) == {"extra_vars"}
                assert set(body["extra_vars"]) == {"aevp_job","aevp_request","aevp_plan","aevp_namespace","aevp_run"}
                state["launches"] += 1
                job = dict(id=last_id+state["launches"], job_template=7, status="running",
                           extra_vars=json.dumps(body["extra_vars"]))
                state["jobs"].append(job)
                if state["drop"]:
                    self.close_connection = True
                    return
                return self.send({"job":job["id"], "ignored_fields":{}}, 201)
            for job in state["jobs"]:
                if self.path == f"/api/controller/v2/jobs/{job['id']}/cancel/":
                    state["cancels"] += 1
                    job["status"] = "canceled"
                    return self.send({}, 202)
            self.send({},404)

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval":0.05}, daemon=True)
        thread.start()
        try:
            yield state, server.server_port
        finally:
            server.shutdown()
            thread.join()


def exercise(directory, item, expected, revoke, read_run):
    with mock() as (state, port):
        def reconcile(active=True):
            # A new adapter reconnects to the same durable file on each pass.
            def read():
                run = read_run()
                if not active:
                    run["metadata"]["uid"] = "foreign"
                return run
            return Controller(directory, port).step(item, read)
        if expected == "Succeeded":
            state["drop"] = True
            try:
                reconcile()
                raise AssertionError("launch acknowledgement was not dropped")
            except RemoteDisconnected:
                pass
            job = state["jobs"].pop()
            assert reconcile() is None and state["launches"] == 1
            state["jobs"].extend([job, job])
            try:
                reconcile()
                raise AssertionError("ambiguous result")
            except ValueError:
                pass
            state["jobs"].pop()
        else:
            assert reconcile(False) is None and state["launches"] == 0
            assert Controller(directory,port).step(item, read_run, now=9999999999) is None
            assert state["launches"] == 0
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert list(pool.map(reconcile, [True,True])) == [None,None]
        assert len(state["jobs"]) == state["launches"] == 1
        job = state["jobs"][0]
        changed = {**item, "metadata":{**item["metadata"],"uid":"replaced"}}
        try:
            Controller(directory,port).step(changed, read_run)
            raise AssertionError("request replacement accepted")
        except ValueError:
            pass
        if expected == "Cancelled":
            revoke()
            assert reconcile() is None and state["cancels"] == 1
            job["status"] = "successful"  # late success must not override cancellation
        else:
            job["status"] = "failed" if expected == "Failed" else "successful"
        receipt = reconcile()
        assert receipt == reconcile() and state["launches"] == 1
        assert receipt["outcome"] == ("Failed" if expected in ("Failed","Cancelled") else "Succeeded")
        return receipt
