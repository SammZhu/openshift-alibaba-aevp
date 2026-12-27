"""Test the authenticated plan freeze, review and worker boundaries across tenant databases."""
from datetime import datetime, timezone
from unittest.mock import patch

import cloud_read
import execution
import install_gate
from ledger import connect
from repository import Conflict
from secret_store import SecretReader, SyntheticGateway


def refused(fn):
    try:
        fn()
    except Conflict:
        return
    raise AssertionError("stale or unauthorized installation accepted")


def exercise(request, server, plan, imported, wait_for, finished):
    space = server.spaces["north"]
    budget = request()["planning"]["budget"]

    def limit(amount):
        update = dict(version=request()["planning"]["budget"]["version"], monthlyFen=amount)
        request("set-budget", "engineer", update, 403)
        request("set-budget", "reviewer", update)
        request("set-budget", "reviewer", update, 409)

    request("set-budget", "reviewer", dict(version=budget["version"], monthlyFen=True), 400)
    limit(4000000)
    request("freeze-install", "engineer", dict(digest=imported), 409)
    request("collect-inventory", "engineer", dict(endpoint="forbidden"), 400)
    view = request("collect-inventory", "engineer", {})["planning"]
    assert view["inventory"]["collected"] and view["inventory"]["rates"]["public/cn-wulanchabu"] == [20,8,2,1,15,3]
    row = request("assess-plan", "engineer", dict(inventory=view["inventory"]["digest"], plan=plan))["planning"]["history"][0]
    cost = row["monthlyFen"]
    assert cost == 3118320
    request("freeze-install","engineer",dict(digest=row["digest"]),409)
    plan=dict(plan,targets=plan["targets"][:1])
    row=request("assess-plan","engineer",dict(inventory=view["inventory"]["digest"],plan=plan))["planning"]["history"][0]
    cost=row["monthlyFen"]
    assert cost==row["targets"][0]["hourlyFen"]*720
    assessment = dict(digest=row["digest"])
    limit(cost-1)
    request("freeze-install", "engineer", assessment, 409)

    def freeze():
        value = request("freeze-install", "engineer", assessment)["planning"]["reviews"][0]
        assert value["state"] == "Pending"
        return dict(digest=value["digest"])

    limit(cost)
    rejected = freeze()
    assert freeze() == rejected
    request("reject-install", "reviewer", rejected)
    request("approve-install", "reviewer", rejected, 409)
    request("run-install", "engineer", rejected, 409)
    limit(cost)
    key = freeze()
    request("approve-install", "engineer", key, 403)
    request("approve-install", "reviewer", key, 409, "south")
    request("run-install", "engineer", key, 409)
    request("approve-install", "reviewer", dict(key, cost=0), 400)
    with space.worker.lock, connect(space.database) as db:
        author = db.execute("SELECT author FROM frozen_plans WHERE digest=%s", (key["digest"],)).fetchone()[0]
        refused(lambda: install_gate.handle(db, space, "approve-install", key, author))
    request("approve-install", "reviewer", key)
    request("approve-install", "reviewer", key, 409)
    with patch.object(space.repository, "head", return_value="0"*40):
        request("run-install", "engineer", key, 409)
    read_region = cloud_read.Catalog.read
    def changed(self, region, now):
        reply = read_region(self, region, now)
        if region.startswith("public/"):
            reply["hourCNY"][0] = "0.21"
        return reply
    with patch.object(cloud_read.Catalog, "read", changed):
        request("run-install", "engineer", key, 409)
    payload = dict(frozen=key["digest"])
    with space.worker.lock, connect(space.database) as db, db.transaction(force_rollback=True):
        args = install_gate.prepare(db, space, payload)
        assert execution.allowed_fields("Installation", args)
        assert not execution.allowed_fields("Installation", dict(args, token="forbidden"))
        with db.transaction(force_rollback=True):
            db.execute("UPDATE frozen_plans SET submitted_at=now()-interval '1 hour' WHERE digest=%s", (key["digest"],))
            refused(lambda: install_gate.prepare(db, space, payload))
        with db.transaction(force_rollback=True):
            db.execute("UPDATE credential_versions SET revoked=true")
            refused(lambda: install_gate.prepare(db, space, payload))
        db.execute("UPDATE assessments SET result='{}' WHERE digest=%s", (row["digest"],))
        refused(lambda: install_gate.prepare(db, space, payload))

    binding = row["targets"][0]["binding"]
    client = SyntheticGateway("north", [binding])
    reader = SecretReader(client, "north")
    reader.probe(binding)
    assert client.issued == {}
    for change in (dict(SecretName="foreign"), dict(VersionId="old"), dict(VersionStages=["ACSPrevious"]),
                   dict(SecretData="substituted"), dict(SecretType="RAMCredentials")):
        original = client.get_secret_value
        with patch.object(client, "get_secret_value", side_effect=lambda **kw: dict(original(**kw), **change)):
            refused(lambda: reader.probe(binding))
    for delta in (dict(currency="USD"), dict(period="Month"), dict(hourCNY=["0.001"]*6)):
        public = cloud_read.Catalog("north").read(cloud_read.REGIONS[0], datetime.now(timezone.utc))
        refused(lambda: cloud_read.normalize(cloud_read.REGIONS[0], dict(public, **delta)))
    with patch.object(SyntheticGateway, "get_secret_value", side_effect=RuntimeError("secret-canary")):
        request("run-install", "engineer", key)
        view = wait_for("north", finished)
        assert view["queue"][0]["phase"] == "Failed" and "secret-canary" not in str(view)
    ident = view["queue"][0]["id"]
    with patch.object(cloud_read.Catalog, "read", changed):
        request("retry", "engineer", dict(id=ident), 409)
    request("retry", "engineer", dict(id=ident))
    done = wait_for("north", finished)
    assert done["queue"][0]["phase"] == "Succeeded", done["queue"][0]
    assert request("run-install", "engineer", key)["queue"] == done["queue"]
    assert request()["planning"]["reserved"]["active"] == 0
    limit(cost+1)
    request("run-install", "engineer", key, 409)
    from reservation_checks import races
    races(request, space, limit, wait_for, finished)
    print("PASS: trusted inventory, exact budget, frozen versions, split review, one-use secret and local execution")
