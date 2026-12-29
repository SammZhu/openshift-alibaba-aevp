"""Dedicated EE-side broker. Validate the committed job before every Bao operation."""
import re
import time
from public_read import sealed


def authorize(state, req):
    job = state.get("job", {})
    scope = ("slot", "version", "ref", "auth")
    if (req.get("mode") != "live" or req.get("auth") != "ak"
            or not re.fullmatch("[a-f0-9]{10}", req.get("task", ""))
            or not state.get("ref") or any(state.get(k) != req.get(k) for k in scope)
            or job.get("id") != req["task"] or job.get("state") != "running"
            or job.get("op") != req["op"] or job["started"] + 90 <= time.time()
            or state.get("deadline", 0) <= time.time()+30):
        raise PermissionError
    if req["op"] == "check" and state["stage"] in ("bound","checked","rejected"):
        return
    if (req["op"] == "sync" and state["stage"] == "approved"
            and state.get("reviewer") and state.get("applicant")
            and state["reviewer"] != state["applicant"] and state["expires"] > time.time()+30):
        return
    raise PermissionError


def obtain(req, current, reader):
    def guarded(method, path, body=None):
        authorize(current(), req)
        return reader(method, path, body)
    value = sealed.retrieve(req, guarded)
    authorize(current(), req)
    return value


def retire(state, cleaner):
    path = sealed.location(state["slot"], state["version"], state["ref"])
    cleaner("DELETE", path.replace("/data/", "/metadata/"))


def cleanup(db, cleaner):
    import public_gateway as gateway
    db.execute("SELECT pg_advisory_xact_lock(721025)")
    state = gateway.load(db, "live")
    if state.get("job",{}).get("state") in gateway.BUSY:
        return
    if state.get("garbage"):
        item = state["garbage"][0]
        if item["ref"] == state.get("ref"):
            raise PermissionError
        retire(item, cleaner)
        state["garbage"].pop(0)
        gateway.save(db,"live",state,"worker","cleanup","ok","system")


def serve(server, current, reader, uid):
    import json
    import socket
    import struct
    while True:
        conn, _ = server.accept()
        with conn:
            conn.settimeout(3)
            try:
                if hasattr(socket, "SO_PEERCRED"):
                    _, peer, _ = struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED,12))
                    if peer != uid:
                        raise PermissionError
                req = json.loads(conn.makefile("rb").readline(512))
                result = obtain(req, current, reader)
                conn.sendall(json.dumps(result).encode()+b"\n")
            except Exception:
                continue


def run(database, socket_path, uid, role):
    """Run separate reader and cleaner containers with distinct mounted tokens."""
    from ledger import connect
    import public_gateway as gateway
    import socket
    import os
    if role == "cleaner":
        with connect(database) as db:
            cleanup(db, sealed.call)
        return
    if role != "reader":
        raise ValueError
    def current():
        with connect(database) as db:
            return gateway.load(db, "live")
    os.umask(0o077)
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(socket_path)
        server.listen(4)
        serve(server,current,sealed.call,uid)
