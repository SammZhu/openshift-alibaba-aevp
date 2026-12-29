"""Single scoped EE. No arbitrary playbook, shell, URL or credential input."""
import json
import os
import socket
import subprocess
import tempfile
from pathlib import Path

MODE = os.getenv("READ_MODE", "off")
PATH = Path("/run/read/ee.sock")


def run(req):
    if MODE not in ("fixture", "live") or req.get("mode") != MODE:
        raise ValueError
    req.setdefault("slot","primary")
    if req.setdefault("auth","sts") not in ("sts","ak"):
        raise ValueError
    if req["slot"] not in ("primary","standby"):
        raise ValueError
    sealed = MODE == "live" and req["auth"] == "ak" and os.getenv("WLC_BAO") == "yes"
    if set(req) != ({"ref","task"} if sealed else set()) | {"mode", "op", "scenario", "version", "slot", "auth"} or req["op"] not in ("check", "sync"):
        raise ValueError
    if req["scenario"] not in ("normal", "denied", "wrong", "expired", "delta", "broken"):
        raise ValueError
    if MODE == "live" and (req["scenario"] != "normal" or os.getenv("WLC_READ_ENABLED") != "yes"):
        raise ValueError
    if type(req["version"]) is not int or req["version"] < 1:
        raise ValueError
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, READ_JOB=tmp)
        Path(tmp, "input").write_text(json.dumps(req))
        subprocess.run(["ansible-playbook", "-i", "localhost,", "inspect.yml"], env=env,
                       timeout=85, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return json.loads(Path(tmp, "result").read_text())


if __name__ == "__main__":
    os.umask(0o077)
    with socket.socket(socket.AF_UNIX) as server:
        PATH.unlink(missing_ok=True)
        server.bind(str(PATH))
        server.listen(3)
        while True:
            conn, _ = server.accept()
            with conn:
                conn.settimeout(5)
                try:
                    result = run(json.loads(conn.makefile("rb").readline(512)))
                except Exception:
                    result = {"error": "unavailable"}
                try:
                    conn.sendall(json.dumps(result).encode()+b"\n")
                except OSError:
                    pass
