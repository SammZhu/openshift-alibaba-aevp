"""Race independent PostgreSQL transactions while the local consumer is paused."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch

from bootstrap import digest
from ledger import connect
import capacity
import execution
import install_gate
import native
import planning
import receipts
from repository import Conflict


def races(request, space, limit, wait_for, finished):
    view = request()["planning"]
    assert [(x["receipt"]["attempt"], x["receipt"]["outcome"], bool(x["proof"]))
            for x in view["receipts"][:2]] == [(2, "Succeeded", True), (1, "Failed", False)]
    for slot in ("public-east/lab", "apsara-east/lab"):
        version = next(x["version"] for x in view["references"] if x["slot"] == slot)
        request("issue-reference", "reviewer", dict(slot=slot, version=version))
    multi = json.loads((native.ROOT/"fixtures/plan-multi.json").read_bytes())
    targets = multi["targets"]
    actor = digest(["lab", "north", "engineer"])

    def assess(rows):
        data = dict(plan=dict(multi, targets=rows), inventory=view["inventory"]["digest"])
        return next(r for r in request("assess-plan", "engineer", data)["planning"]["history"] if [t["name"] for t in r["targets"]]==[t["name"] for t in rows])

    def approve(row):
        frozen = request("freeze-install", "engineer", dict(digest=row["digest"]))["planning"]["reviews"][0]
        key = dict(digest=frozen["digest"])
        request("approve-install", "reviewer", key)
        return key

    def race(rows, accepted, delta=0):
        cost = sum(r["monthlyFen"] for r in rows)
        limit(cost+delta)
        keys = [approve(r) for r in rows]
        barrier = Barrier(2)

        def run(key):
            try:
                with connect(space.database) as db:
                    barrier.wait(timeout=10)
                    install_gate.handle(db, space, "run-install", key, actor)
                return True
            except Conflict:
                return False

        with space.worker.lock, ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(run, keys))
            assert sum(results) == accepted
            with connect(space.database) as db:
                winner = keys[results.index(True)]
                install_gate.handle(db, space, "run-install", winner, actor)
                summary, errors = capacity.totals(capacity.active(db))
                assert not errors and summary["active"] == accepted
                assert summary["monthlyFen"] == sum(r["monthlyFen"] for r, ok in zip(rows, results) if ok)
                for action in ("set-budget", "collect-inventory"):
                    try:
                        with db.transaction():
                            if action == "set-budget":
                                install_gate.handle(db, space, action, install_gate.budget(db), actor)
                            else:
                                planning.handle(db, "north", action, {})
                    except Conflict:
                        continue
                    raise AssertionError(action)
                ids = [x[0] for x in db.execute("SELECT execution FROM installation_attempts WHERE released IS NULL")]
                assert db.execute("SELECT count(*) FROM executions WHERE phase='Queued'").fetchone()[0] == accepted
                if accepted == 2:
                    execution.log(db, ids[0], "Running", "test restart")
                    execution.cancel(db, ids[0])
                    assert len(capacity.active(db)) == 2
                    execution.recover(db)
                    assert len(capacity.active(db)) == 1
                execution.cancel(db, ids[-1])
                assert not capacity.active(db)
        snapshot = request()["planning"]
        assert snapshot["reserved"]["active"] == 0
        assert all(not e["proof"] and e["receipt"]["outcome"] == "Cancelled" for e in snapshot["receipts"][:accepted])

    full = assess(targets)
    assert not full["blocked"] and full["monthlyFen"] <= 8000000
    limit(8000000)
    request("freeze-install","engineer",dict(digest=full["digest"]),409)
    key = approve(assess(targets[3:4]))
    with patch.object(execution, "run_play", return_value="Timed out"):
        request("run-install", "engineer", key)
        failed = wait_for("north", finished)["planning"]
    assert failed["reserved"]["active"] == 0
    assert failed["receipts"][0]["frozen"] == key["digest"]
    assert failed["receipts"][0]["receipt"]["outcome"] == "Failed"
    request("retry", "engineer", dict(id=failed["receipts"][0]["receipt"]["execution"]))
    done = wait_for("north", finished)["planning"]["receipts"][0]
    assert done["proof"] and done["receipt"]["attempt"] == 2 and done["frozen"] == key["digest"]
    with connect(space.database) as db, TemporaryDirectory() as tmp:
        receipts.signer(space.folder, db)
        try:
            receipts.signer(Path(tmp), db)
        except Conflict:
            assert not list(Path(tmp).iterdir())
        else:
            raise AssertionError("signing identity was replaced")

    race([assess([targets[i]]) for i in (0, 1)], 1, -1)
    race([assess([targets[i]]) for i in (0, 2)], 2)
    heavy = deepcopy(targets[::2])
    for row in heavy:
        row["run"].update(scale=1, max=1)
    blocked = assess(heavy)
    assert blocked["blocked"] and "分区 Worker 超额" in str(blocked)
    race([assess([row]) for row in heavy], 1)
    overlap = deepcopy(targets[::2])
    overlap[1]["net"] = overlap[0]["net"]
    assert assess(overlap)["blocked"]
    print("PASS: four targets, concurrent budget and zonal limits, deduplication, cancellation and restart")
