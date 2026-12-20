"""One live mock controller spans primary fencing and promotion by Ansible."""
from pathlib import Path
from http.client import RemoteDisconnected
import os
import json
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
    with connect() as db:
        intent,=db.execute("SELECT intent FROM dispatch WHERE job=%s",(key,)).fetchone()
    for epoch,claim in [(2,intent),(1,"0"*64)]:
        try:
            with secondary.takeover(epoch,claim):
                raise AssertionError("accepted stale takeover evidence")
        except ValueError:
            assert secondary.epoch is None
    state["jobs"][0]["status"] = "successful"
    payload=dict(item=item,run=run,port=port,intent=intent,epoch=primary.epoch)
    (root/"handoff.tmp").write_text(json.dumps(payload))
    (root/"handoff.tmp").rename(root/"handoff.json")
    wait_for("reconciled")
    assert state["launches"]==1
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
    assert state["launches"]==1
    with psycopg.connect(host=hosts[1],dbname="postgres",user="audit_reader",port=5432) as db:
        rows=db.execute("SELECT worker,epoch,action,intent,remote,result FROM dispatch_history WHERE job=%s ORDER BY seq",(key,)).fetchall()
        assert [(r[0],r[1],r[2]) for r in rows[:3]]==[("host-a",1,"Claim"),("host-a",1,"aap_worker:INSERT"),("host-b",2,"Takeover")]
        assert rows[-1][3]==rows[1][3] and rows[-1][-1]=="Succeeded" and rows[-1][4]
        assert not db.execute("SELECT has_table_privilege('aap_worker','dispatch_history','UPDATE,INSERT,DELETE')").fetchone()[0]
    from datetime import datetime,timezone
    from executor.observer import observe
    remote=last_id+5000
    row=dict(id=remote,workflow_job_template=42,inventory=9,status="running",extra_vars="{}",
             created=datetime.now(timezone.utc).isoformat())
    policy=dict(origin="https://example.invalid",platform="gateway",organization=3,workflow=42,inventory=9,
                project=1,ee=8,credential=4,group=7,image="fixture",remote=remote)
    grant=dict(issued=int(time.time())-1,expires=int(time.time())+300)
    records=[row]
    node=dict(id=1,identifier="approval",workflow_job=remote,unified_job_template=3,job=71,
              success_nodes=[],failure_nodes=[],always_nodes=[])
    approval=dict(id=71,name="approval-test",status="successful",unified_job_template=3,timed_out=False)
    flow=dict(seal="b"*64,nodes=[dict(identifier="approval",kind="approval",reason="test",success=[])])
    def lookup(route):
        if route.endswith("/workflow_nodes/?page_size=100"):
            return dict(results=[node],count=1,next=None,previous=None)
        if route=="workflow_approvals/71/":
            return approval
        if route==f"workflow_jobs/{remote}/":
            return row
        assert route=="workflow_job_templates/42/workflow_jobs/?page_size=100&order_by=-id"
        return dict(results=records,count=len(records),next=None,previous=None)
    def watch(actor,epoch):
        return observe(connect,lookup,flow,policy,actor,epoch,grant,lambda:None)
    records.append(row)
    try:
        watch("observer-a",0)
    except ValueError:
        pass
    else:
        raise AssertionError("ambiguous workflow accepted")
    records.pop()
    observed=watch("observer-a",0)
    assert observed["epoch"]==1
    try:
        watch("observer-b",1)
    except psycopg.errors.RaiseException:
        pass
    else:
        raise AssertionError("active observer taken over")
    with psycopg.connect(host=hosts[1],dbname="postgres",user="aevp",port=5432) as db:
        db.execute("UPDATE dispatch_owner SET deadline=clock_timestamp() WHERE job=%s",(observed["job"],))
    row["status"]="successful"
    approval["timed_out"]=True
    try:
        watch("observer-b",1)
    except ValueError:
        pass
    else:
        raise AssertionError("timed out approval accepted")
    approval["timed_out"]=False
    result=watch("observer-b",1)
    assert result["verifiedNodes"]==1
    assert result["epoch"]==2 and result["status"]=="successful" and state["launches"]==1
    print("PASS: replicated claim, read-only outage, promoted standby, single AAP launch")
