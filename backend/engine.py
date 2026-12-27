"""Two processes in separate containers. EE has no database or Portal mount."""
import hashlib
import importlib.metadata
import io
import json
import os
from pathlib import Path
import platform
import select
import shutil
import signal
import socket
import socketserver
import subprocess
import sys
import tarfile
import threading
import time

import appliance as api
import field_tools

IS_EE = sys.argv[1:] == ["ee"]
LIMIT = threading.BoundedSemaphore(2)
FIELD = None


def stamp():
    return tuple((st.st_dev, st.st_ino, st.st_mode, st.st_size, st.st_ctime_ns)
                 for name in field_tools.NAMES for st in [(field_tools.BIN/name).lstat()])


def checked_tools():
    api.require(FIELD is not None and FIELD[0] == stamp())
    return FIELD[1]


_cache_lock = threading.Lock()
_verified = {}


def releases():
    arch = field_tools.ARCH[platform.machine()]
    result = {}
    with _cache_lock:
        for release in field_tools.catalog():
            path = field_tools.directory(release, arch)
            def fingerprint():
                api.require(path.resolve(strict=True) == path and set(os.listdir(path)) == set(field_tools.CLIENTS))
                return (path,) + tuple((s.st_dev, s.st_ino, s.st_mode, s.st_size, s.st_ctime_ns)
                             for name in (".", *field_tools.CLIENTS) for s in [(path/name).lstat()])
            try:
                before = fingerprint()
                if _verified.get(release) != before:
                    field_tools.verify(release)
                    api.require(before == fingerprint())
                    _verified[release] = before
                result[release] = "Ready"
            except FileNotFoundError:
                result[release] = "Invalid" if path.is_symlink() or path.exists() else "Missing"
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
                result[release] = "Invalid"
    return result


def identity():
    folder = Path(__file__).resolve().parent
    return dict(play=api.play_digest(folder), machine=platform.machine(), live=False,
                protocol=hashlib.sha256(Path(api.__file__).read_bytes()).hexdigest(),
                core=importlib.metadata.version("ansible-core"))


def content():
    import delivery
    raw = delivery.regular("/opt/lite/source.tar", delivery.LIMIT)
    expected = api.binding()
    api.require(delivery.fingerprint(raw) == expected["index"])
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as archive:
        # Consume the locked upstream check as data only. Drift requires explicit review.
        book = archive.extractfile("alibaba-openshift/ansible/playbooks/00a-prepare-operator.yml").read()
        api.require(("for t in " + " ".join(api.BASE_TOOLS[:-1])).encode() in book
                    and b"else ' openshift-install'" in book)
    return expected


def execute(conn, fields):
    with subprocess.Popen([sys.executable, "-I", "-B", "/opt/check/ee_entry.py"],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, start_new_session=True) as child:
        data = json.dumps(fields).encode()
        deadline = time.monotonic() + 65
        try:
            while True:
                api.require(time.monotonic() < deadline and not select.select([conn], [], [], 0)[0])
                try:
                    raw, _ = child.communicate(data, timeout=.25)
                    break
                except subprocess.TimeoutExpired:
                    data = None
            api.require(child.returncode == 0)
            return json.loads(raw)
        finally:
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGKILL)


def handle(conn, request):
    if request == {"op":"catalog"}:
        if IS_EE:
            checked_tools()
            return releases()
        return api.exchange(api.EE, request, timeout=40)
    if request.get("op")=="pipeline-check-v1":
        import check_protocol
        check_protocol.verify(request["fields"])
        if IS_EE:
            checked_tools()
            api.require(set(request)=={"op","fields"})
            return execute(conn,request["fields"])
        api.require(set(request)=={"op","binding","fields"} and request["binding"]==handle(conn,{"op":"probe"}))
        return api.exchange(api.EE,dict(op=request["op"],fields=request["fields"]),timeout=70,
                            stopped=lambda:bool(select.select([conn],[],[],0)[0]))
    check = request == {"op": "probe"}
    if not check:
        fields = request["fields"]
        api.require(request["op"] == "run" and fields["simulation"] is True
                    and fields["cluster"]["route"]["executor"] == "Local")
    if IS_EE:
        verified = checked_tools()
        if check:
            return dict(identity(), toolchain=verified, tools={tool: shutil.which(tool, path="/opt/ee/bin:/usr/bin:/bin") is not None for tool in api.TOOLS})
        api.require(set(request) == {"op", "fields"})
        item = fields["cluster"]
        arch = field_tools.ARCH[platform.machine()]
        api.require(item["toolchain"] == field_tools.selection(item["version"], arch, "Cache"))
        return execute(conn, dict(fields, lite_step=True))
    expected = content()
    response = api.exchange(api.EE, {"op": "probe"})
    expected["tools"] = response.pop("tools")
    api.tools_ok(expected["tools"])
    api.require(response.pop("toolchain") == expected["toolchain"])
    api.require(response == dict(identity(), core="2.18.20"))
    if check:
        return expected
    api.require(set(request) == {"op", "fields", "binding"} and request["binding"] == expected
                and fields["play"] == expected["play"])
    return api.exchange(api.EE, dict(op="run", fields=fields), timeout=70,
                        stopped=lambda: bool(select.select([conn], [], [], 0)[0]))


class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        try:
            request = api.receive(self.request)
            if request == {"op": "probe"}:
                result = handle(self.request, request)
            else:
                if not LIMIT.acquire(blocking=False):
                    return
                try:
                    result = handle(self.request, request)
                finally:
                    LIMIT.release()
            api.send(self.request, result)
        except Exception:
            # No payloads, paths or tenant details in logs.
            print("Lite request rejected", flush=True)


if __name__ == "__main__":
    api.require(IS_EE or sys.argv[1:] == ["engine"])
    api.require(os.getuid() == 1001 and identity()["core"] == "2.18.20")
    if IS_EE:
        FIELD = (stamp(), field_tools.verify())
        checked_tools()
    else:
        content()
    path = Path(api.EE if IS_EE else api.ENGINE)
    os.umask(0o077)
    path.unlink(missing_ok=True)
    with socketserver.ThreadingUnixStreamServer(str(path), Handler) as server:
        # PID 1 must explicitly handle TERM. Closing the threaded server waits
        # for accepted handlers, including a bounded in-flight EE invocation.
        stopping = False

        def stop(signum, frame):
            global stopping
            stopping = True

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        server.timeout = 0.25
        while not stopping:
            server.handle_request()
