"""One live mock controller spans primary fencing and promotion by Ansible."""
from pathlib import Path
from http.client import RemoteDisconnected
import os
import time
import psycopg

from enterprise_check import scenario, mock, Shared, Controller
from executor.shared import writable_pair, Worker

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
    key = item["spec"]["jobID"]
    primary = Worker(connect,key,"host-a",ttl=3)
    secondary = Worker(connect,key,"host-b")
    primary.heartbeat()
    primary.heartbeat()
    try:
        secondary.heartbeat()
    except psycopg.errors.RaiseException:
        assert secondary.epoch is None
    else:
        raise AssertionError("took over a live lease")
    adapter = Controller(None, port, shared=primary)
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
    time.sleep(3.1)
    secondary.heartbeat()
    assert secondary.epoch == 2
    try:
        primary.heartbeat()
    except psycopg.errors.RaiseException:
        pass
    else:
        raise AssertionError("old epoch revived")
    try:
        with connect() as db:
            db.execute("UPDATE dispatch SET cancelled=1 WHERE job=%s",(key,))
    except psycopg.errors.RaiseException:
        pass
    else:
        raise AssertionError("accepted a stale writer")
    state["jobs"][0]["status"] = "successful"
    for _ in range(2):
        receipt = Controller(None, port, shared=secondary).step(item, lambda:run)
        assert receipt["outcome"] == "Succeeded" and state["launches"] == 1
    with psycopg.connect(host=hosts[1],dbname="postgres",user="audit_reader",port=5432) as db:
        rows=db.execute("SELECT worker,epoch,action,intent,remote,result FROM dispatch_history WHERE job=%s ORDER BY seq",(key,)).fetchall()
        assert [(r[0],r[1],r[2]) for r in rows[:3]]==[("host-a",1,"Claim"),("host-a",1,"aap_worker:INSERT"),("host-b",2,"Takeover")]
        assert rows[-1][3]==rows[1][3] and rows[-1][-1]=="Succeeded" and rows[-1][4]
        assert not db.execute("SELECT has_table_privilege('aap_worker','dispatch_history','UPDATE,INSERT,DELETE')").fetchone()[0]
    print("PASS: replicated claim, read-only outage, promoted standby, single AAP launch")
