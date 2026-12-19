"""One live mock controller spans primary fencing and promotion by Ansible."""
from pathlib import Path
from http.client import RemoteDisconnected
import os
import time
import psycopg

from enterprise_check import scenario, mock, Shared, Controller
from executor.shared import writable_pair

root = Path(os.environ["PGHOST"])
hosts = [str(root), str(root/"secondary")]
for invalid in [hosts, ["one.invalid","one.invalid"], ["one.invalid","two.invalid"]]:
    try:
        writable_pair(invalid)
    except ValueError:
        continue
    raise AssertionError("accepted unsafe endpoint policy")


def connect():
    return writable_pair(hosts, lab=True)


def wait_for(name):
    deadline = time.monotonic()+90
    while not (root/name).exists():
        if time.monotonic() > deadline:
            raise TimeoutError(name)
        time.sleep(0.1)


with connect() as db:
    last_id, = db.execute("SELECT coalesce(max(remote),0) FROM dispatch").fetchone()
with mock(last_id=last_id) as (state, port):
    state["drop"] = True
    item, run = scenario("failover")
    adapter = Controller(None, port, shared=Shared(connect))
    try:
        adapter.step(item, lambda:run)
    except RemoteDisconnected:
        assert state["launches"] == 1
    else:
        raise AssertionError("expected ambiguous response")
    (root/"claimed").touch()
    wait_for("fenced")
    try:
        adapter.step(item, lambda:run)
    except psycopg.OperationalError:
        assert state["launches"] == 1
    else:
        raise AssertionError("accepted a read-only standby")
    (root/"blocked").touch()
    wait_for("promoted")
    with connect() as db:
        row = db.execute("SELECT remote,result FROM dispatch WHERE job=%s", (item["spec"]["jobID"],)).fetchone()
        assert db.info.host == hosts[1] and row == (None,None)
    state["jobs"][0]["status"] = "successful"
    for _ in range(2):
        receipt = Controller(None, port, shared=Shared(connect)).step(item, lambda:run)
        assert receipt["outcome"] == "Succeeded" and state["launches"] == 1
    print("PASS: replicated claim, read-only outage, promoted standby, single AAP launch")
