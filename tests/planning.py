"""Compare independent backend outputs, including ordered tasks, to offline Portal exports."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path("backend").resolve()))
from planning import calculate


class Store:
    def describe(self, slot):
        assert slot in ("public-lab/lab", "apsara-lab/lab")
        return {"state": "Active"}


folder = Path("artifacts/evidence-test")
inventory = json.loads(Path("fixtures/inventory.json").read_bytes())


def compare(plan, report):
    result = calculate(plan, inventory, Store())
    for row, expected in zip(result["targets"], report["targets"], strict=True):
        for key in ("demand", "peak"):
            assert row[key] == expected[key], (key, row, expected)
        assert row["tasks"] == [dict(stage=t["stage"], kind=t["kind"]) for t in expected["tasks"]]
    return result


plans = json.loads((folder / "inputs.json").read_bytes())
reports = (folder / "plans.jsonl").read_bytes().splitlines()
assert len(plans) == 360
for i, input_plan in enumerate(plans):
    compare(input_plan, json.loads(reports[i]))
plan = json.loads((folder / "plan.json").read_bytes())
assert plan == json.loads(Path("fixtures/plan.json").read_bytes())
result = compare(plan, json.loads((folder / "browser.json").read_bytes()))
assert not result["blocked"]
assert result["monthlyFen"] == sum(
    sum(n * rate for n, rate in zip(t["demand"], inventory["pools"][t["pool"]]["fenPerHour"]))
    for t in result["targets"]) * 720
pool = inventory["pools"]["public/cn-wulanchabu"]
pool.update(reserved=["10.0.0.0/24"], workersByZone=[1], available=[0]*6)
blocked = calculate(plan, inventory, Store())
assert blocked["blocked"] and len(blocked["targets"][0]["errors"]) == 8
print("PASS: 360 schedules, dual-cloud browser import, cost, CIDR, zonal and quota checks")
