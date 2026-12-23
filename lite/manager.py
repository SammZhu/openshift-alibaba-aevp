"""Rootless systemd adapter for one existing, immutable Podman pod."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

PODMAN = "/usr/bin/podman"
ORDER = ("portal", "engine", "ee", "pg16")


def require(value):
    if not value:
        raise ValueError("Lite instance or lifecycle check failed")


def podman(*args, timeout=30):
    return subprocess.check_output([PODMAN, *args], text=True, timeout=timeout)


def members(data, name, expected):
    require(re.fullmatch(r"aevp-(?:lite|n-[0-9a-f]{12})", name))
    require(re.fullmatch("[0-9a-f]{64}", expected))
    require(data["Id"] == expected and data["Name"] == name)
    rows = data["Containers"]
    ids = {row["Name"]: row["Id"] for row in rows if row["Id"] != data["InfraContainerID"]}
    require(len(rows) == 5 and set(ids) == {name + "-" + role for role in ORDER})
    require(len({row["Id"] for row in rows}) == 5)
    require(all(re.fullmatch("[0-9a-f]{64}", row["Id"]) for row in rows))
    return {role: ids[name + "-" + role] for role in ORDER}


def state(cid, expected):
    row, = json.loads(podman("container", "inspect", cid))
    require(row["Id"] == cid and row["Pod"] == expected)
    return row["State"]


# Keep session material in the Portal process namespace. Never print it.
PROBE = """
import json, sys, urllib.request
port = next((n for n in (38765,48765,48766,48767) if str(n).encode() in open("/proc/1/cmdline","rb").read().split(bytes([0]))),8765)
keys=json.load(open("artifacts/web/sessions.json"))
for name in ("north","south"):
    req=urllib.request.Request(f"http://127.0.0.1:{port}/api/v1/workspace",
        headers={"Authorization":"Bearer "+keys[name]["viewer"]})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=15) as response:
        v=json.load(response)
    m=v["management"]
    if not (v["account"]==name and v["liveEvidence"] is False and m["mode"]=="Podman"
            and m["postgres"]//10000==16 and m["engine"] and m["workspace"]["state"]=="Ready"):
        sys.exit(2)
    if sys.argv[1]=="idle" and "maintenance" in v and (not v["maintenance"]["enabled"] or v["maintenance"]["blockers"]):
        sys.exit(3)
    if sys.argv[1]=="idle" and any(t["phase"] in ("Queued","Running","Cancelling") for t in v["queue"]):
        sys.exit(3)
"""


def ready(cid, mode):
    result = subprocess.run([PODMAN, "exec", cid, "python", "-c", PROBE, mode],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=38)
    return result.returncode == 0


def stop(ids, expected):
    failed = []
    for role in ORDER:
        cid = ids[role]
        if state(cid, expected)["Running"]:
            podman("stop", "--time", "110", cid, timeout=125)
        status = state(cid, expected)
        print(role, status["Status"], status["ExitCode"], flush=True)
        if status["Running"] or status["ExitCode"] != 0 or status["OOMKilled"]:
            failed.append(role)
    # Stop the infra container last. Never remove or reconstruct the pod.
    podman("pod", "stop", "--time", "10", expected)
    if failed:
        raise RuntimeError("Unclean stop: " + ", ".join(failed))


def main(action, name, expected):
    require(os.getuid() != 0 and Path(PODMAN).is_file())
    require(podman("info", "--format", "{{.Host.Security.Rootless}}").strip() == "true")
    row, = json.loads(podman("pod", "inspect", expected))
    ids = members(row, name, expected)
    if action == "stop":
        stop(ids, expected)
    elif action == "start":
        if not all(state(cid, expected)["Running"] for cid in ids.values()):
            podman("pod", "start", expected, timeout=90)
        deadline = time.monotonic() + 120
        while not ready(ids["portal"], "ready"):
            require(time.monotonic() < deadline)
            time.sleep(2)
    elif action in ("idle", "ready"):
        require(ready(ids["portal"], action))
    elif action == "check":
        for cid in ids.values():
            state(cid, expected)
    else:
        raise ValueError("Unsupported lifecycle operation")


if __name__ == "__main__":
    main(*sys.argv[1:])
