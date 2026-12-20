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
        return execute(conn, fields)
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
        server.serve_forever()
