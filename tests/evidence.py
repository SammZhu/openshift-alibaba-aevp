"""Reject inconsistent, identifying or upgraded exports before they reach OpenSSL."""
from copy import deepcopy
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path("src").resolve()))
from evidence import validate

if sys.argv[1:] == ["--plans"]:
    rows = Path("artifacts/evidence-test/plans.jsonl").read_bytes().splitlines()
    states = {validate(row)["state"] for row in rows}
    assert len(rows) >= 365 and {"cancelled", "approval", "passed", "failed", "blocked"} <= states
    print("Verified", len(rows), "exported simulation reports")
    sys.exit(0)

raw = Path("artifacts/evidence-test/browser.json").read_bytes()
doc = validate(raw)
legacy = validate(Path("tests/evidence-v1.json").read_bytes())
assert legacy["format"] == "aevp-evidence/v1" and doc["format"] == "aevp-evidence/v2"
assert legacy["targets"] == doc["targets"] and legacy["verdict"] == doc["verdict"] == "NOT_TESTED"
assert doc["state"] == "passed" and {r["cloud"] for r in doc["targets"]} == {"public", "apsara"}


def reject(data):
    try:
        validate(data)
    except (KeyError, ValueError, TypeError):
        return
    raise AssertionError("invalid evidence accepted")


reject(b'{"quota":0,' + raw[1:])
reject(b" " * 2097153)
for path, value in [
    ("format", "aevp-evidence/v3"), ("policyDigest", "0"*64), ("format", "aevp-evidence/v1"),
    ("verdict", "PASS"), ("liveEvidence", True), ("source", "0"*40), ("mode", "live"),
    ("targets.0.credential", "secret"), ("targets.0.tasks.1.command", "raw"),
    ("targets.0.tasks.1.kind", "99-teardown"), ("targets.0.tasks.0.state", "failed"),
    ("targets.0.phases.1.state", "blocked"), ("targets.0.checks.14.grade", "E2"),
    ("targets.1.checks.0.real", "PASS"), ("targets.1.checks.0.task", 0),
    ("targets.0.checks.9.state", "passed"), ("targets.0.demand.0", True),
    ("targets.1.acm.hub", "hub-main"), ("targets.1.target", 1), ("state", "cancelled")
]:
    data = deepcopy(doc)
    obj = data
    *parents, field = path.split(".")
    for part in parents:
        obj = obj[int(part) if part.isdigit() else part]
    obj[int(field) if field.isdigit() else field] = value
    reject(json.dumps(data).encode())
print("PASS: redaction, simulation boundaries, stage, task and check consistency")
