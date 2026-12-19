"""Aggregate installation demand and serialize admission within one tenant database."""
from repository import Conflict


def lock(db):
    db.execute("SELECT pg_advisory_xact_lock(187604)")


def reservation(plan, result):
    rows = []
    for item, row in zip(plan["targets"], result["targets"], strict=True):
        zones = item["zone"]
        rows.append(dict(target=row["name"], pool=row["pool"], demand=row["demand"],
                         net=item["net"], cloud=item["cloud"], isolated=plan["hubMode"] == "isolated",
                         workers=[row["peak"] // zones]*zones))
    return dict(targets=rows, monthlyFen=result["monthlyFen"])


def totals(holds):
    pools, targets, networks = {}, set(), []
    errors = []
    for hold in holds:
        for row in hold["targets"]:
            name = row["target"]
            if name in targets:
                errors.append("目标已预留")
            targets.add(name)
            for net, cloud, isolated in networks:
                if row["net"] == net and (cloud == row["cloud"] or not (row["isolated"] and isolated)):
                    errors.append("预留 VPC 重叠")
            networks.append((row["net"], row["cloud"], row["isolated"]))
            pool = pools.setdefault(row["pool"], dict(demand=[0]*6, workers=[0]*3))
            for field in ("demand", "workers"):
                for i, count in enumerate(row[field]):
                    pool[field][i] += count
    return dict(pools=pools, monthlyFen=sum(h["monthlyFen"] for h in holds),
                targets=sorted(targets), active=len(holds)), errors


def issues(summary, inventory, cap):
    errors = []
    if summary["monthlyFen"] > cap:
        errors.append("累计预算超额")
    for name, used in summary["pools"].items():
        pool = inventory["pools"].get(name)
        if not pool or any(x > y for x,y in zip(used["demand"], pool["available"], strict=True)):
            errors.append(name + " 合计需求超额")
        if not pool or any(x > y for x,y in zip(used["workers"], pool["workersByZone"] + [0]*3)):
            errors.append(name + " 分区 Worker 超额")
    return errors


def active(db):
    return [row[0] for row in db.execute("SELECT reservation FROM installation_attempts WHERE released IS NULL")]


def admit(db, doc, inventory):
    hold = reservation(doc["request"], doc["result"])
    summary, errors = totals(active(db) + [hold])
    if errors or issues(summary, inventory, doc["budget"]["monthlyFen"]):
        raise Conflict()
    return hold
