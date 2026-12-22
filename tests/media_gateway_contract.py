"""Loopback only. A crash after consumer acknowledgement must reuse the same key."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import ssl
from threading import Thread
from unittest.mock import patch

import media_continuity as flow
import media_gateway
import media_service
import releases
from ledger import connect


def exercise(lab):
    calls = []
    class Consumer(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass
        def do_POST(self):
            assert self.path=="/v1/media-events" and self.headers["Authorization"]=="Bearer synthetic"
            packet = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            key = self.headers["Idempotency-Key"]
            assert key==releases.digest(packet)
            calls.append(key)
            receipt = dict(tenant="north" if len(calls)==1 else "south",subscription="ops",event=key,status="Consumed")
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
        with connect("aevp_b2") as db:
            media_service.event(db,"Water","Warning")
            media_service.event(db,"Water","Normal")
            first,last = [row[0] for row in db.execute("SELECT alert FROM media_outbox WHERE subscription='ops' ORDER BY alert")]
        with connect("aevp_b2") as db:
            flow.deliver(db,"south")
            assert flow.status(db)["acked"]==0
            db.execute("UPDATE media_outbox SET due=now() WHERE subscription='ops'")
        with connect("aevp_b2") as db,db.transaction(force_rollback=True):
            flow.deliver(db,"south")
            assert flow.status(db)["acked"]==1
        with connect("aevp_b2") as db:
            flow.deliver(db,"south")
            assert len(calls)==3 and len(set(calls))==1
            media_gateway.expire(db,7)
            assert flow.status(db)["acked"]==1
            db.execute("UPDATE media_outbox SET delivered=now()-interval '8 days' WHERE alert=%s",(first,))
            media_gateway.expire(db,7)
            assert not db.execute("SELECT id FROM media_alerts WHERE id=%s",(first,)).fetchone()
            assert db.execute("SELECT 1 FROM media_outbox WHERE alert=%s AND delivered IS NULL",(last,)).fetchone()
        with connect("aevp_b2") as db:
            flow.deliver(db,"south")
            assert flow.status(db)["acked"]==1 and len(calls)==4 and len(set(calls))==2
            db.execute("UPDATE media_outbox SET delivered=now()-interval '8 days' WHERE alert=%s",(last,))
            media_gateway.expire(db,7)
            assert flow.status(db)["acked"]==1
        server.shutdown()
    print("PASS: HTTPS receipt binding, crash redelivery, ordered ack and pending/latest retention")
