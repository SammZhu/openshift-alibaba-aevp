"""Real HTTP token verification and concurrent worker tests against disposable services."""
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone, timedelta
from http.client import HTTPConnection, RemoteDisconnected
import hashlib
import json
import multiprocessing
import os
from pathlib import Path
import sys
import tempfile
import threading
import time

import jwt
import psycopg
from cryptography.hazmat.primitives.asymmetric import rsa

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT/"backend"))
from aap_mock import mock
from executor.aap import Controller
from executor.shared import Shared, lab_connection
from server import create


def identity(lab):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    config = dict(issuer="https://id.example.invalid", audience="aevp-api", client_id="portal",
                  bindings={"team-a":["north","viewer"], "team-b":["south","reviewer"]},
                  jwks={"keys":[dict(jwk, kid="lab",alg="RS256",use="sig")]})
    policy = lab/"oidc.json"
    policy.write_text(json.dumps(config))
    now = int(time.time())
    claims = dict(iss=config["issuer"], aud=config["audience"], sub="employee-01", client_id="portal",
                  iat=now, exp=now+300, jti="test-session", groups=["team-a"], scope="aevp",
                  tenant="south", role="reviewer")

    def token(signer=key, typ="at+jwt", kid="lab", **changes):
        return jwt.encode({**claims, **changes}, signer, algorithm="RS256", headers={"typ":typ,"kid":kid})

    with create(lab,0,oidc_config=policy) as server:
        thread = threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            def call(value, expected=401, action=None):
                conn = HTTPConnection("127.0.0.1", server.server_port, timeout=10)
                conn.request("POST" if action else "GET", "/api/v1/"+(action or "workspace"),
                             body=b"{}" if action else None, headers={"Authorization":"Bearer "+value,
                             "Content-Type":"application/json"})
                response = conn.getresponse()
                raw = response.read()
                conn.close()
                assert response.status == expected and value.encode() not in raw
                return json.loads(raw)
            assert not (lab/"sessions.json").exists()
            first = call(token(),200)
            assert first["account"] == "north" and first["role"] == "viewer" and first["identity"]["provider"] == "OIDC"
            call(token(),403,"approve")
            second = call(token(groups=["team-b"]),200)
            assert second["account"] == "south" and second["role"] == "reviewer"
            for invalid in [token(other),token(typ="JWT"),token(kid="unknown"),token(iss="https://other.invalid"),
                            token(aud="wrong"),token(exp=now-1),token(exp=now+901),token(nbf=now+90),
                            token(scope="openid"),token(groups=["team-a","team-b"]),token(groups=[]),
                            token(client_id="other"),"local-session"]:
                call(invalid)
        finally:
            server.shutdown()
            thread.join()
    print("PASS: Portal OIDC bearer verification, two tenants, role denial, no fallback")


def worker(port, item, run):
    adapter = Controller(None, port, shared=Shared(lambda:lab_connection("aap_worker")))
    try:
        return os.getpid(), adapter.step(item,lambda:run)
    except RemoteDisconnected:
        return os.getpid(), "lost"


def scenario(run_id):
    def digest(value):
        return hashlib.sha256(json.dumps(value,separators=(",",":")).encode()).hexdigest()
    uid = ["operator-lab",run_id]
    job = digest(uid+["a"*64])
    item = dict(kind="ExecutionRequest",metadata=dict(name="job-"+digest(uid),namespace=uid[0],uid="req"),
                spec=dict(mode="Simulation",runUID=uid[1],runName="lab",jobID=job,planDigest="a"*64,
                          approval="review-"+"b"*64,expiresAt=(datetime.now(timezone.utc)+timedelta(minutes=5)).isoformat()))
    run = dict(kind="ValidationRun",metadata=dict(name="lab",namespace=uid[0],uid=uid[1],
               labels={"aevp.sammzhu.github.io/managed":"true"}),spec=dict(cancel=False,executor="ExternalSimulation"),
               status=dict(phase="Running", requestUID="req",approvalRef=item["spec"]["approval"],jobID=job,planDigest="a"*64))
    return item, run


def dispatch():
    item, run = scenario("run-123")
    with mock() as (state,port):
        state["drop"] = True
        ctx = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(2, mp_context=ctx, max_tasks_per_child=1) as pool:
            results = [pool.submit(worker,port,item,run) for _ in range(2)]
            values = [f.result(timeout=30) for f in results]
        assert len({pid for pid,_ in values}) == 2 and {x for _,x in values} == {None,"lost"}
        assert state["launches"] == 1
        state["jobs"][0]["status"] = "successful"
        _, receipt = worker(port,item,run)
        assert receipt["outcome"] == "Succeeded" and state["launches"] == 1
        try:
            worker(port,{**item,"spec":{**item["spec"],"runName":"foreign"}},run)
            raise AssertionError("accepted changed intent")
        except ValueError:
            pass
    print("PASS: independent PostgreSQL workers, one launch, lost response and takeover")


def recovery():
    from executor.recovery import close_orphan
    item, run = scenario("orphan")
    job = item["spec"]["jobID"]
    with mock() as (state,port):
        adapter = Controller(None,port,shared=Shared(lambda:lab_connection("aap_worker")))
        def interrupted(*args):
            raise ConnectionError("worker stopped before launch")
        original = adapter.call
        def intercept(route,body=None):
            return interrupted() if body is not None else original(route)
        adapter.call = intercept
        try:
            adapter.step(item,lambda:run)
        except ConnectionError:
            pass
        else:
            raise AssertionError("expected interruption")
        with lab_connection("recovery_reviewer") as db:
            intent, = db.execute("SELECT intent FROM dispatch WHERE job=%s",(job,)).fetchone()
        def close(role="recovery_reviewer", expected=intent, fenced=True, absent=True):
            with lab_connection(role) as db:
                close_orphan(db,job,expected,"AEVP-1300",fenced=fenced,remote_absent=absent)
        def refuse(**changes):
            try:
                close(**changes)
            except (psycopg.errors.InsufficientPrivilege,psycopg.errors.RaiseException,ValueError):
                return
            raise AssertionError("unsafe recovery")
        refuse()
        run["spec"]["cancel"] = True
        adapter.call = original
        assert adapter.step(item,lambda:run) is None
        for options in [{"role":"aap_worker"},{"expected":"wrong"},{"fenced":False},{"absent":False}]:
            refuse(**options)
        close()
        refuse()
        assert adapter.step(item,lambda:run)["outcome"] == "Failed" and not state["launches"]
        with lab_connection("recovery_reviewer") as db:
            assert db.execute("SELECT job,intent,reviewer FROM recovery_log").fetchall() == [(job,intent,"recovery_reviewer")]
    print("PASS: cancelled orphan closure, independent reviewer, terminal replay without launch")


def permissions():
    from enterprise.stream import Follower, append, checkpoint

    mark, rows = checkpoint()
    append([rows[0]])
    try:
        append([{**rows[0], "actor": "altered"}])
    except psycopg.errors.RaiseException as exc:
        assert "audit replay mismatch" in str(exc)
    else:
        raise AssertionError("accepted altered replay")
    assert checkpoint() == (mark, rows)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "audit.log"
        path.write_bytes(b"{}\n")
        follower = Follower(path)
        follower.poll()
        path.write_bytes(b"")
        try:
            follower.poll()
        except RuntimeError as exc:
            assert "truncated" in str(exc)
        else:
            raise AssertionError("ignored truncated source")
    for role in ["audit_sink","aap_worker","audit_reader"]:
        for sql in ["DELETE FROM audit_stream","TRUNCATE audit_stream","UPDATE audit_stream SET digest='bad'",
                    "DROP TABLE audit_stream","INSERT INTO audit_stream DEFAULT VALUES","DELETE FROM dispatch"]:
            try:
                with lab_connection(role) as db:
                    db.execute(sql)
            except psycopg.errors.InsufficientPrivilege:
                continue
            raise AssertionError("unexpected privilege")
    with lab_connection("aap_worker") as db:
        assert db.execute("SELECT result FROM dispatch").fetchall() == [("Succeeded",)]
    print("PASS: audit mutation denied and AAP state retained after PostgreSQL restart")


if __name__ == "__main__":
    if sys.argv[1] == "permissions":
        permissions()
        recovery()
    else:
        identity(Path(sys.argv[1]))
        dispatch()
