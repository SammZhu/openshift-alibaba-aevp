"""Private, bounded Lite transport. Only the adjacent service mounts each socket."""
import field_tools
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import select
import socket
import time

ENGINE = "/run/aevp-engine/service"
EE = "/run/aevp-ee/service"
ROOT = Path(__file__).resolve().parents[1]
MAX = 65536
BASE_TOOLS = ("git", "curl", "jq", "tar", "skopeo", "podman", "oc", "openshift-install")
TOOLS = BASE_TOOLS + ("ansible-playbook", "ssh", "rsync", "gzip", "kubectl", "aliyun", "apsara-rpc", "apsara-oss")


def tools_ok(tools):
    require(isinstance(tools, dict) and set(tools) == set(TOOLS)
            and all(type(value) is bool for value in tools.values())
            and all(tools[name] for name in TOOLS if name not in ("apsara-rpc", "apsara-oss", "podman", *field_tools.CLIENTS)))


def require(valid):
    if not valid:
        raise ValueError("Lite contract rejected")


def send(conn, value):
    raw = json.dumps(value, separators=(",", ":"), allow_nan=False).encode()
    require(len(raw) <= MAX)
    conn.sendall(raw + b"\n")


def receive(conn, stopped=lambda: False, timeout=3):
    deadline = time.monotonic() + timeout
    raw = bytearray()
    while not raw.endswith(b"\n"):
        require(time.monotonic() < deadline and not stopped())
        if select.select([conn], [], [], .3)[0]:
            chunk = conn.recv(8192)
            require(chunk and len(raw) + len(chunk) <= MAX + 1)
            raw.extend(chunk)
    value = json.loads(raw)
    require(isinstance(value, dict))
    return value


def exchange(path, data, **kwargs):
    with socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(2)
        conn.connect(path)
        send(conn, data)
        return receive(conn, **kwargs)


def play_digest(folder):
    content = [(folder / n).read_text() for n in ("deploy-local.yml", "deploy-stage.yml")]
    return hashlib.sha256(json.dumps(content, separators=(",", ":")).encode()).hexdigest()


def binding():
    index = json.loads((ROOT / "fixtures/delivery-index.json").read_bytes())
    require(index["lock"] == hashlib.sha256((ROOT / "fixtures/deployment-lock.json").read_bytes()).hexdigest())
    return dict(index=index, toolchain=field_tools.expected(field_tools.ARCH[platform.machine()]), play=play_digest(ROOT / "backend"), machine=platform.machine(),
                protocol=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), live=False)


def probe():
    result = exchange(ENGINE, {"op": "probe"})
    base = binding()
    tools_ok(result.get("tools"))
    require(result == dict(base, tools=result["tools"]))
    return result


def dispatch(fields, stopped, update, expected):
    if stopped():
        return "Cancelled"
    try:
        start = fields.get("checkpoint", 0)
        require(type(start) is int and 0 <= start < 6)
        for stage in range(start, 6):
            if stopped():
                return "Cancelled"
            result = exchange(ENGINE, dict(op="run", binding=expected,
                              fields=dict(fields, checkpoint=stage)), stopped=stopped, timeout=75)
            require(result == dict(intent=fields["intent"], completed=stage+1, simulation=True)
                    and type(result["completed"]) is int)
            if stopped():
                return "Cancelled"
            update(None, stage+1, "Running")
        return "Passed"
    except (OSError, ValueError):
        return "Cancelled" if stopped() else "Playbook failed"


def record_host():
    """Import a minimal, operator-supplied Podman summary. Never accept full info JSON."""
    import sys
    raw = sys.stdin.buffer.read(257)
    match = re.fullmatch(rb"linux (amd64|arm64) ([1-9][0-9]{0,4}) ([0-9]{6,16}) true ([0-9]{1,2}\.[0-9]{1,3}\.[0-9]{1,3})\n?", raw)
    require(match and int(match[4].split(b".")[0]) >= 5)
    arch = json.loads((ROOT / "src/architecture.json").read_text())["aliases"][platform.machine()]
    require(match[1].decode() == arch)
    report = dict(arch=arch, cpus=int(match[2]), memoryMiB=int(match[3]) // 1048576,
                  version=match[4].decode(), observed=int(time.time()))
    path = ROOT / "artifacts/host.json"
    import tempfile
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w") as temp:
        json.dump(report, temp)
    os.replace(temp.name, path)


def installation():
    # A fresh emptyDir gets a new random marker. A restart reuses it.
    path = ROOT / "artifacts/installation.id"
    try:
        with os.fdopen(os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),"w") as out:
            out.write(os.urandom(16).hex())
    except FileExistsError:
        pass
    marker = path.read_text()
    require(re.fullmatch("[0-9a-f]{32}",marker))
    return marker


def readiness(db, gate):
    import shutil
    active = os.environ.get("AEVP_APPLIANCE") == "1"
    summary = None
    if active:
        try:
            value = json.loads((ROOT / "artifacts/host.json").read_text())
            if (set(value) == {"observed", "arch", "cpus", "memoryMiB", "version"}
                    and value["arch"] in ("amd64", "arm64")
                    and all(type(value[k]) is int and value[k] > 0 for k in ("observed", "cpus", "memoryMiB"))
                    and re.fullmatch(r"[0-9]{1,2}\.[0-9]{1,3}\.[0-9]{1,3}", value["version"])
                    and 0 <= time.time() - value["observed"] < 3600):
                summary = value
        except (OSError, ValueError, TypeError, KeyError):
            pass
    return dict(installation=installation() if active else None,
                revision=os.getenv("AEVP_REVISION","development") if active else None,
                mode="Podman" if active else "Development", live=False, host=summary,
                observed=int(time.time()) if active else None, postgres=db.info.server_version,
                workspaceMiB=shutil.disk_usage(ROOT / "artifacts").free // 1048576 if active else None,
                engine=(gate["environment"] or {}).get("appliance"), verdict="NOT_TESTED")


if __name__ == "__main__":
    record_host()
