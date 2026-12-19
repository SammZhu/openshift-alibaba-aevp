"""Strict reader for the Portal's redacted simulation export. No signing keys here."""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import sys

SRC = Path(__file__).resolve().parent
POLICY = json.loads((SRC / "installation.json").read_bytes())
SOURCE = json.loads((SRC / "catalog.json").read_bytes())["version"]
STATES = {"pending", "running", "paused", "approval", "blocked", "failed", "cancelled", "passed"}
# The same task may supply several simulated checks. Identity and cleanup remain untested.
LIVE = "platform-regression/live"
BINDINGS = [
    ["07-install-cluster", "07-install-cluster-agent", "apsara/06/07"],
    ["platform-versions", "platform-compatibility"], ["platform-security-audit"],
    ["08-deploy-post-install", "apsara/08a/08"], ["platform-worker-client"],
    ["12-capa-machinedeployment", "apsara/12/12", LIVE], [LIVE], ["13-csi-smoke", LIVE],
    [LIVE], [], ["15-ccm-dataplane"], ["platform-regression/inspect", LIVE], ["acm"], ["gitops"], []
]


def require(ok):
    if not ok:
        raise ValueError("invalid simulation evidence")


def unique(pairs):
    row = dict(pairs)
    require(len(row) == len(pairs))
    return row


def keys(row, fields):
    require(type(row) is dict and set(row) == set(fields.split()))


def integer(x, low, high):
    return type(x) is int and low <= x <= high


def state_of(tasks):
    return next((x["state"] for x in tasks if x["state"] != "passed"), "passed" if tasks else "skipped")


def validate_target(row, number, mode):
    keys(row, "target cloud workers acm demand peak phases tasks checks")
    require(type(row["target"]) is int and row["target"] == number)
    require(row["cloud"] in ("public", "apsara"))
    private = row["cloud"] == "apsara"
    hub = "hub-private" if private and mode == "isolated" else "hub-main"
    require(row["acm"] == {"hub": hub})
    require(integer(row["peak"], 1, 24))
    require(row["workers"] is None or integer(row["workers"], 1, row["peak"]))
    demand = row["demand"]
    require(type(demand) is list and len(demand) == 6 and all(integer(n, 0, 10000) for n in demand))
    tasks = row["tasks"]
    require(type(tasks) is list and 1 <= len(tasks) <= 64)
    kinds = []
    for t in tasks:
        keys(t, "stage kind state attempts")
        j, kind = t["stage"], t["kind"]
        require(integer(j, 0, 5) and t["state"] in STATES and integer(t["attempts"], 0, 10000))
        require(t["state"] not in ("passed", "running", "failed", "blocked", "paused") or t["attempts"] > 0)
        require(t["state"] != "pending" or not t["attempts"])
        spec = POLICY["stages"][j]
        allowed = {f for f in spec["files"] if not private or j == 5 or f.startswith("platform-")}
        if private:
            allowed.update("apsara/" + k for k in spec["apsara"])
        if j == 5:
            allowed.discard("platform-regression")
            allowed.update(["acm", "gitops", "platform-regression/inspect", LIVE])
        if j == 3:
            allowed.add("approval")
        require(kind in allowed and kind not in kinds)
        kinds.append(kind)
    require(not (LIVE in kinds and "platform-regression/inspect" in kinds))
    require(demand[0] == 4 + int(not private) + row["peak"] + int(LIVE in kinds))
    stages = [t["stage"] for t in tasks]
    require(stages == sorted(stages) and (4 in stages) == (row["workers"] is not None))
    require(type(row["phases"]) is list and len(row["phases"]) == 6)
    for j, phase in enumerate(row["phases"]):
        require(type(phase["stage"]) is int and phase == dict(stage=j, state=state_of([t for t in tasks if t["stage"] == j])))
    require(type(row["checks"]) is list and len(row["checks"]) == len(BINDINGS))
    for name, refs, check in zip(POLICY["checks"], BINDINGS, row["checks"], strict=True):
        index = next((kinds.index(k) for k in refs if k in kinds), -1)
        state = tasks[index]["state"] if index >= 0 else "skipped"
        grade = "E0" if state in ("pending", "skipped") else "E2" if state == "passed" else "E1"
        require(type(check["task"]) is int and check == dict(name=name, state=state, task=index, grade=grade, real="NOT_TESTED"))
    return tasks


def validate(raw):
    require(0 < len(raw) <= 2097152)
    doc = json.loads(raw.decode("utf8"), object_pairs_hook=unique)
    common = "format policy createdAt mode hubMode liveEvidence verdict source runId state quota targets"
    if doc["format"] == "aevp-evidence/v1":
        keys(doc, common)
        require(doc["source"] == "a88301c806e1f3fc21fd3d132b3f039624a9ec9a" and doc["policy"] == "aevp-install/v1")
    else:
        if doc["format"] == "aevp-evidence/v3":
            keys(doc, common + " policyDigest receiptDigest inputDigest")
            require(all(re.fullmatch("[0-9a-f]{64}", doc[k]) for k in ("receiptDigest","inputDigest")))
        else:
            keys(doc, common + " policyDigest")
            require(doc["format"] == "aevp-evidence/v2")
        require(doc["source"] == SOURCE)
        require(doc["policyDigest"] == hashlib.sha256((SRC / "installation.json").read_bytes()).hexdigest())
    require(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z", doc["createdAt"]))
    datetime.fromisoformat(doc["createdAt"])
    require(doc["policy"] == POLICY["version"])
    require(doc["mode"] == "simulation" and doc["liveEvidence"] is False)
    require(doc["verdict"] == "NOT_TESTED" and doc["hubMode"] in ("shared", "isolated"))
    require(re.fullmatch("LAB-[0-9]{3,10}", doc["runId"]) and integer(doc["quota"], 0, 1))
    require(type(doc["targets"]) is list and 1 <= len(doc["targets"]) <= 100)
    tasks = []
    for i, row in enumerate(doc["targets"], 1):
        tasks.extend(validate_target(row, i, doc["hubMode"]))
    require(state_of(tasks) == doc["state"])
    for i, t in enumerate(tasks):
        if t["state"] != "passed":
            expected = "cancelled" if t["state"] == "cancelled" else "pending"
            require(all(x["state"] == expected for x in tasks[i+1:]))
            break
    return doc


def read(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 2097152)
    raw = path.read_bytes()
    validate(raw)
    return raw


if __name__ == "__main__":
    try:
        raw = read(Path(sys.argv[1]))
        if len(sys.argv) == 3:
            # Sign a private, validated snapshot, never the mutable input path.
            with Path(sys.argv[2]).open("xb") as out:
                out.write(raw)
        print(hashlib.sha256(raw).hexdigest())
    except (ValueError, TypeError, KeyError, RecursionError, OSError, IndexError):
        sys.exit("Rejected invalid, unredacted or inconsistent simulation evidence")
