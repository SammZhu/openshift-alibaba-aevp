"""Loopback only. A crash after consumer acknowledgement must reuse the same key."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import ssl
import subprocess
import time
from threading import Thread, Event
from types import SimpleNamespace
import media_dispatch as dispatch
from unittest.mock import patch

import media_continuity as flow
import media_gateway
import media_service
import releases
from ledger import connect


def exercise(lab):
    calls = []
    started, resume = Event(), Event()
    class Consumer(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass
        def do_POST(self):
            assert self.path=="/v1/media-events" and self.headers["Authorization"]=="Bearer synthetic"
            packet = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            key = self.headers["Idempotency-Key"]
            assert key==releases.digest(packet)
            if packet["subscription"]=="slow":
                started.set()
                resume.wait(6)
            calls.append(key)
            receipt = dict(tenant="north" if len(calls)==1 else "south",subscription=packet["subscription"],event=key,status="Consumed")
            self.send_response(200)
            self.send_header("Content-Type","application/json")
            self.end_headers()
            self.wfile.write(releases.encode(receipt))

    token = lab/"gateway.token"
    token.write_text("synthetic")
    token.chmod(0o600)
    with ThreadingHTTPServer(("127.0.0.1",0),Consumer) as server, patch.dict(os.environ):
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(lab/"tls.pem",lab/"tls.key")
        server.socket = tls.wrap_socket(server.socket,server_side=True)
        Thread(target=server.serve_forever,daemon=True).start()
        cfg = dict(gateway=dict(origin="https://127.0.0.1:"+str(server.server_port),
                                ca=str(lab/"tls.pem"),token=str(token)),
                   subscriptions={"ops":["Water"]},retentionDays=7)
        os.environ["AEVP_CONTINUITY"] = json.dumps(dict(south=cfg))
        flow.validate(True)
        with patch.object(subprocess,"run",side_effect=subprocess.TimeoutExpired("fixture",8)):
            assert dispatch.transmit(cfg["gateway"],{})=="Timeout"
        for invalid in (0,11,True,"1"):
            with patch.dict(os.environ,AEVP_CONTINUITY=json.dumps(dict(south=dict(cfg,perSecond=invalid)))):
                try:
                    flow.validate(True)
                except ValueError:
                    continue
                raise AssertionError("unbounded dispatch setting")
        def reserve():
            with connect("aevp_b2") as db:
                db.execute("UPDATE media_dispatch SET next_slot=now()")
                return dispatch.claim(db,"south")
        def send(job):
            return dispatch.transmit(cfg["gateway"],job[1])
        with connect("aevp_b2") as db:
            media_service.event(db,"Water","Warning")
            media_service.event(db,"Water","Normal")
            first,last = [row[0] for row in db.execute("SELECT alert FROM media_outbox WHERE subscription='ops' ORDER BY alert")]
        with connect("aevp_b2") as backup,connect("aevp_b2") as contender:
            backup.execute("SELECT singleton FROM media_dispatch FOR UPDATE")
            assert dispatch.claim(contender,"south") is None
        job = reserve()
        assert job[1]["id"]==first and send(job)=="Receipt"
        with connect("aevp_b2") as db:
            assert dispatch.complete(db,job,"Receipt")
            head, = flow.status(db)["dispatch"]
            assert head["failure"]=="Receipt" and head["waitSeconds"]>0 and head["pending"]==2
            db.execute("UPDATE media_outbox SET due=now() WHERE subscription='ops'")
        lost = reserve()
        assert send(lost) is None
        with connect("aevp_b2") as db:
            assert dispatch.claim(db,"south") is None
            db.execute("UPDATE media_outbox SET due=now() WHERE subscription='ops'")
        retried = reserve()
        assert send(retried) is None and len(calls)==3 and len(set(calls))==1
        with connect("aevp_b2") as db:
            assert not dispatch.complete(db,lost)
            assert dispatch.complete(db,retried)
            media_gateway.expire(db,7)
            assert flow.status(db)["acked"]==1
            db.execute("UPDATE media_outbox SET delivered=now()-interval '8 days' WHERE alert=%s",(first,))
            media_gateway.expire(db,7)
            assert not db.execute("SELECT id FROM media_alerts WHERE id=%s",(first,)).fetchone()
            assert db.execute("SELECT 1 FROM media_outbox WHERE alert=%s AND delivered IS NULL",(last,)).fetchone()
        job = reserve()
        assert send(job) is None
        with connect("aevp_b2") as db:
            assert dispatch.complete(db,job)
            db.execute("UPDATE media_outbox SET delivered=now()-interval '8 days' WHERE alert=%s",(last,))
            media_gateway.expire(db,7)
            assert flow.status(db)["acked"]==1
        cfg.update(perSecond=1,subscriptions={"slow":["Water"],"zsecond":["Water"]})
        os.environ["AEVP_CONTINUITY"] = json.dumps(dict(south=cfg))
        with connect("aevp_b2") as db:
            media_service.event(db,"Water","Critical")
            db.execute("UPDATE media_dispatch SET next_slot=now()")
            slow = dispatch.claim(db,"south")
            assert slow and dispatch.claim(db,"south") is None
        # Hold one real HTTP request open. Another replica must still acquire maintenance.
        space = SimpleNamespace(database="aevp_b2",account="south",lab=lab)
        with connect(space.database) as db:
            db.execute("UPDATE media_outbox SET due=now(),lease=NULL WHERE subscription IN ('slow','zsecond')")
            db.execute("UPDATE media_dispatch SET next_slot=now()")
        workers = [dispatch.Dispatcher(space) for _ in range(2)]
        try:
            for worker in workers:
                worker.start()
            assert started.wait(5)
            assert media_service.cycle(space,"parallel")
            for _ in range(50):
                with connect(space.database) as db:
                    if flow.status(db)["acked"]==2:
                        break
                time.sleep(.08)
            else:
                raise AssertionError("second subscription stalled")
            with connect(space.database) as db:
                assert any(row["active"] for row in dispatch.monitor(db))
        finally:
            resume.set()
            for worker in workers:
                worker.shutdown.set()
                worker.join(12)
        with connect(space.database) as db:
            assert flow.status(db)["acked"]==3
        cfg.update(backlog=dict(ageSeconds=60,pending=2,attempts=2))
        for limits in (dict(ageSeconds=59,pending=1,attempts=3),dict(ageSeconds=60,pending=0,attempts=2),
                       dict(ageSeconds=60,pending=2,attempts=True)):
            with patch.dict(os.environ,AEVP_CONTINUITY=json.dumps(dict(south=dict(cfg,backlog=limits)))):
                try:
                    flow.validate(True)
                except ValueError:
                    continue
                raise AssertionError("invalid backlog limits")
        os.environ["AEVP_CONTINUITY"]=json.dumps(dict(south=cfg))
        with connect(space.database) as db:
            media_service.event(db,"Water","Alert")
            db.execute("UPDATE media_alerts SET created=now()-interval '1 day' WHERE detail='Alert'")
            dispatch.evaluate(db,"south",media_service.transition)
            assert all(row["overdue"] for row in dispatch.monitor(db))
            db.execute("UPDATE media_outbox SET attempts=2 WHERE delivered IS NULL")
            dispatch.evaluate(db,"south",media_service.transition)
            dispatch.evaluate(db,"south",media_service.transition)
            assert db.execute("SELECT count(*) FROM media_alerts WHERE detail='Stalled'").fetchone()==(1,)
            db.execute("UPDATE media_dispatch SET next_slot=now()")
            assert dispatch.claim(db,"south") is None
            held = dispatch.monitor(db)
            assert len(held)==2 and all(row["held"] for row in held)
            for row in held:
                control = dict(id=row["redrive"])
                dispatch.redrive(db,"south",control,"fixture-reviewer")
                from repository import Conflict
                try:
                    dispatch.redrive(db,"south",control,"fixture-reviewer")
                except Conflict:
                    pass
                else:
                    raise AssertionError("replayed redrive")
            assert db.execute("SELECT count(*) FROM media_redrives").fetchone()==(2,)
            for _ in held:
                db.execute("UPDATE media_dispatch SET next_slot=now()")
                job = dispatch.claim(db,"south")
                assert dispatch.complete(db,job,send(job))
            dispatch.evaluate(db,"south",media_service.transition)
            assert db.execute("SELECT count(*) FROM media_alerts WHERE detail='BacklogRestored'").fetchone()==(1,)
        import media_watch as watch
        source,out = lab/"beats",lab/"monitor"
        source.mkdir(mode=0o700)
        out.mkdir(mode=0o700)
        gate = cfg["gateway"]
        calls.clear()
        assert watch.inspect("south",source,out,gate)["faults"]==["Missing"]
        assert watch.notify("south",out,gate)["pending"]==1
        assert watch.inspect("south",source,out,gate)["pending"]==1
        assert watch.notify("south",out,gate)["pending"]==0 and calls[0]==calls[1]
        with connect(space.database) as db:
            media_service.event(db,"Water","Normal")
            watch.pulse(db,"south",source,"Stalled","Blocked")
            assert watch.read_pulse("south",source)==["Backlog","Feed"]
            watch.pulse(db,"south",source,"Clear","Disabled")
        assert watch.inspect("south",source,out,gate)["pending"]==1
        assert watch.notify("south",out,gate)["pending"]==0
        assert json.loads((out/"south-2.event").read_bytes())["kind"]=="Recovery"
        with patch.dict(os.environ,AEVP_CONTINUITY=json.dumps(dict(south=dict(cfg,heartbeat=str(source))))):
            flow.validate(True)
            (source/"south.pulse").unlink()
            assert media_service.cycle(space,"observer",True)
            with connect(space.database) as db:
                expected = ["Backlog"]
                if flow.feed(db,"south")[0]["state"]=="Blocked":
                    expected.append("Feed")
                if db.execute("SELECT detail FROM media_alerts WHERE kind='Water' ORDER BY id DESC LIMIT 1").fetchone()!=("Normal",):
                    expected.append("Water")
                actual = watch.read_pulse("south",source)
                assert actual==expected,(actual,expected)
        server.shutdown()
    print("PASS: paced claims, independent HTTPS, held heads, audited redrive and backlog recovery")
