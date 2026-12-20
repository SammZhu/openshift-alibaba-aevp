"""Server-side simulation. Only validated declarative inputs enter the assessment ledger."""
from datetime import datetime, timedelta, timezone
from ipaddress import IPv4Network
import json
from pathlib import Path
import re

from psycopg.types.json import Jsonb
import cloud_read
import capacity
import deploy_plan as deploy
import native
from bootstrap import digest
from repository import Conflict
from secret_store import ProjectStore, SecretStore

ROOT = Path(__file__).resolve().parents[1]
POLICY = json.loads((ROOT / "src/installation.json").read_bytes())
SOURCE = json.loads((ROOT / "src/catalog.json").read_bytes())["version"]
OPTIONS = json.loads((ROOT / "src/plan-options.json").read_bytes())
TARGETS = native.installation_targets()
POOLS = {cloud["id"] + "/" + region for cloud in POLICY["clouds"] for region in cloud["regions"]}
MODEL = digest([POLICY, SOURCE, OPTIONS, "capacity-cost/v2"])
ENGINEER = ["plan-deployment", "import-inventory", "sample-inventory", "collect-inventory", "assess-plan"]
REVIEWER = ["issue-reference", "revoke-reference"]
UNITS = ["ECS", "vCPU", "内存", "磁盘", "负载均衡", "快照"]


def require(ok):
    if not ok:
        raise ValueError("invalid planning input")


def unique(pairs):
    require(len(pairs) == len(dict(pairs)))
    return dict(pairs)


def fields(obj, keys):
    require(type(obj) is dict and set(obj) == set(keys.split()))


def integer(n, low, high):
    require(type(n) is int and low <= n <= high)


def check_inventory(doc, account, now):
    fields(doc, "format account capturedAt pools")
    require(doc["format"] == "aevp-inventory/v1" and doc["account"] == account)
    require(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z", doc["capturedAt"]))
    captured = datetime.fromisoformat(doc["capturedAt"].replace("Z", "+00:00"))
    if not captured <= now < captured + timedelta(days=1):
        raise Conflict()
    require(type(doc["pools"]) is dict and 0 < len(doc["pools"]) and set(doc["pools"]) <= POOLS)
    for pool in doc["pools"].values():
        fields(pool, "available workersByZone reserved fenPerHour")
        for key in ("available", "workersByZone", "fenPerHour"):
            values = pool[key]
            require(type(values) is list and (1 <= len(values) <= 3 if key == "workersByZone" else len(values) == 6))
            for n in values:
                integer(n, 0, 1000000)
        require(type(pool["reserved"]) is list and len(pool["reserved"]) <= 32)
        for cidr in pool["reserved"]:
            require(type(cidr) is str and str(IPv4Network(cidr)) == cidr)
    return captured


def schedule(private, v, run, start, end, gitops, disk, lb):
    """Rebuild task identities, never commands, from the validated choices."""
    agent = v["installation_method"] == "Agent-based"
    if private:
        phases = [
            ["apsara/00a/00", "platform-versions"],
            ["apsara/mirror-build/05", "apsara/08b/" + ("08d" if v["ccm_enabled"] else "08c")],
            ["apsara/06/07"], ["apsara/08a/08"],
            ["apsara/10/10", "platform-worker-client", "apsara/12/12"], [],
        ]
    else:
        phases = [
            ([] if run["sync"] else ["platform-sync"]) + ["platform-versions", "00-preflight"],
            ([] if run["source"] == 2 else ["mirror-build"])
            + ([] if agent else ["01-prepare-iso", "02-import-image"])
            + ["03-create-mirror-stack", "04-prepare-mirror", "05-verify-mirror"],
            ["06-create-cluster-stack"] + (["06a-build-agent-iso", "06b-reimage-masters",
                                             "07-install-cluster-agent"] if agent else ["07-install-cluster"]),
            ["08a-capi-core", "08-deploy-post-install"],
            ["10-prepare-worker-bootimage", "platform-worker-client", "12-capa-machinedeployment"], [],
        ]
    phases[2].append("platform-security-audit")
    if v["oadp_enabled"]:
        phases[3][:0] = ["platform-oadp", "approval"]
    if start in (3, 4):
        phases[start].insert(0, "platform-security-audit")
    if disk:
        phases[5].append("13-csi-smoke")
    if lb:
        phases[5].extend(["14-ccm-smoke", "15-ccm-dataplane"])
    phases[5].append("platform-compatibility")
    if v["csi_disk_enabled"] and run["checks"]:
        phases[5].append("platform-regression/" + ("live" if run["checks"] == 2 else "inspect"))
    phases[5].extend(["platform-acceptance", "acm"])
    if gitops:
        phases[5].append("gitops")
    return [dict(stage=j, kind=k) for j in range(start, end+1) for k in phases[j]]


def calculate(plan, inventory, store: SecretStore):
    deploying = plan["format"] == deploy.FORMAT
    fields(plan, "format policy source hubMode gitops targets" + (" wizard" if deploying else ""))
    require(plan["format"] in ("aevp-plan/v1", deploy.FORMAT) and plan["source"] == SOURCE and plan["policy"] == POLICY["version"])
    require(plan["hubMode"] in ("shared", "isolated") and type(plan["gitops"]) is bool)
    require(type(plan["targets"]) is list and 1 <= len(plan["targets"]) <= len(TARGETS))
    rows, networks, names = [], {}, set()
    if deploying:
        require(digest(plan) == digest(deploy.compile_plan(plan['wizard'])))
    for index, item in enumerate(plan["targets"]):
        fields(item, "cloud name config zone rep net run")
        name, cloud, v, r = (item[k] for k in ("name", "cloud", "config", "run"))
        integer(cloud, 0, 1)
        slot = plan["wizard"]["clusters"][index]["slot"] if deploying else name
        require(slot in TARGETS and name not in names and TARGETS[slot]["cloud"] == cloud)
        names.add(name)
        policy = POLICY["clouds"][cloud]
        require(type(v) is dict and set(v) == set(OPTIONS["config"]) | {"cluster_name"} and v["cluster_name"] == name)
        for k, choices in OPTIONS["config"].items():
            require(any(type(v[k]) is type(x) and v[k] == x for x in choices))
        require(v["region"] in policy["regions"] and (not cloud or v["installation_method"] == "Agent-based"))
        require(v["profile"] and v["worker_renew_before_seconds"] < v["worker_warn_before_seconds"])
        require(type(r) is dict and r.keys() == OPTIONS["run"].keys())
        for k, size in OPTIONS["run"].items():
            integer(r[k], 0, size - 1)
        start, end = [0, 2, 3, 4, 5][r["start"]], r["end"]
        require(end >= max(1, start) and not r["model" if cloud else "privateModel"])
        zones, rep, net = item["zone"], item["rep"], item["net"]
        integer(zones, 1, 3)
        integer(rep, 1, 3)
        integer(net, 0, 15)
        pool_id = policy["id"] + "/" + v["region"]
        if pool_id not in inventory["pools"]:
            raise Conflict()
        pool = inventory["pools"][pool_id]
        live = int(end == 5 and v["csi_disk_enabled"] and r["checks"] == 2)
        disk = int(end == 5 and v["csi_disk_enabled"] and r["smoke"] in (1, 3))
        lb = int(end == 5 and v["ccm_enabled"] and r["smoke"] in (2, 3))
        role = "lab" if v["profile"] == 2 else "inspect"
        require(role == "lab" or not (start < 5 or live or disk or lb))
        binding = store.describe(slot + "/" + role)
        if binding["state"] != "Active":
            raise Conflict()
        workers = start <= 4 <= end
        target = zones * ((r["override"] or rep) if workers else rep)
        scale = workers and r["scale"]
        peak = zones * [3, 5, 8][r["max"]] if scale else target
        cpu, ram = (8, 16) if cloud else (8, 32) if r["model"] == 2 else (4, 16)
        jump = 1 - cloud
        hosts = 4 + jump + peak + live
        demand = [hosts, 16 + jump*2 + (peak+live)*cpu, 64 + jump*4 + (peak+live)*ram,
                  hosts*v["system_disk_size"] + v["mirror_data_disk_size"] + 3*v["install_disk_size"]
                  + (live*2+disk)*20, 2+lb, 1-r["snapshot"]+live+disk]
        errors, warnings = [], []
        network = IPv4Network(f"10.{net}.0.0/16")
        if any(network.overlaps(IPv4Network(x)) for x in policy["reserved"] + pool["reserved"]):
            errors.append("VPC 与保留地址重叠")
        if net in networks:
            if cloud in networks[net]:
                errors.append("同云 VPC 重叠")
            else:
                (warnings if plan["hubMode"] == "isolated" else errors).append("跨云 VPC 重叠")
        networks.setdefault(net, set()).add(cloud)
        if zones > min(policy["zones"], len(pool["workersByZone"])) or any(
                peak // zones > n for n in pool["workersByZone"][:zones]):
            errors.append("可用区或 Worker 容量不足")
        if scale and (not zones*r["min"] <= target <= peak or
                      (cpu, ram) != [(4, 16), (8, 16), (8, 32)][r["capacity"]]):
            errors.append("伸缩范围或规格不一致")
        if v["install_disk_size"] > v["system_disk_size"]:
            errors.append("系统盘不足")
        if zones == 1:
            warnings.append("单区无冗余")
        for unit, used, left in zip(UNITS, demand, pool["available"]):
            if used > left:
                errors.append(unit + " 超额")
            elif used*5 >= left*4:
                warnings.append(unit + " 已达 80%")
        hourly = sum(n*p for n, p in zip(demand, pool["fenPerHour"]))
        tasks = schedule(cloud, v, r, start, end, plan["gitops"], disk, lb)
        if deploying:
            tasks = [task for task in tasks if task["kind"] != "acm"]
        rows.append(dict(name=name, pool=pool_id, tasks=tasks, target=target, peak=peak,
                         demand=demand, binding=binding, errors=errors, warnings=warnings, hourlyFen=hourly))
    monthly = sum(row["hourlyFen"] for row in rows)*720
    total, _ = capacity.totals([capacity.reservation(plan, dict(targets=rows, monthlyFen=monthly))])
    for error in capacity.issues(total, inventory, monthly):
        members = [row for row in rows if error.startswith(row["pool"] + " ")]
        if len(members) > 1:
            for row in members:
                row["errors"].append(error)
    result = dict(targets=rows, monthlyFen=monthly,
                  blocked=any(row["errors"] for row in rows), model=MODEL, verdict="NOT_TESTED")
    if deploying:
        result["deployment"] = deploy.workflow(plan, rows)
    return result


def latest(db):
    return db.execute("SELECT digest,captured_at,document,collected FROM inventories ORDER BY captured_at DESC LIMIT 1").fetchone()


def handle(db, account, action, data):
    now = db.execute("SELECT clock_timestamp()").fetchone()[0]
    store = ProjectStore(db, account, now, TARGETS)
    if action not in ENGINEER + REVIEWER:
        raise ValueError("unknown operation")
    if action in REVIEWER:
        capacity.lock(db)
        fields(data, "slot version")
        integer(data["version"], 0, 2147483646)
        return store.change(data["slot"], data["version"], action == "revoke-reference")
    capacity.lock(db)
    db.execute("LOCK TABLE inventories IN SHARE ROW EXCLUSIVE MODE")
    current = latest(db)
    if action in ("sample-inventory", "import-inventory", "collect-inventory"):
        collected = action == "collect-inventory"
        if collected:
            fields(data, "")
            data = cloud_read.collect(cloud_read.Catalog(account), account, now)
        if action == "sample-inventory":
            fields(data, "")
            data = json.loads((ROOT / "fixtures/inventory.json").read_bytes())
            data.update(account=account, capturedAt=now.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"))
        captured = check_inventory(data, account, now)
        key = digest(data)
        if current and current[0] == key:
            return
        if current and captured <= current[1]:
            raise Conflict()
        if capacity.active(db):
            raise Conflict()
        db.execute("INSERT INTO inventories VALUES (%s,%s,%s,%s)", (key, captured, Jsonb(data), collected))
        return
    if action == "plan-deployment":
        fields(data, "inventory wizard")
        data = dict(inventory=data["inventory"], plan=deploy.compile_plan(data["wizard"]))
    else:
        require(data["plan"]["format"] == "aevp-plan/v1")
    fields(data, "inventory plan")
    if not current or data["inventory"] != current[0]:
        raise Conflict()
    check_inventory(current[2], account, now)
    db.execute("LOCK TABLE credential_versions IN SHARE MODE")
    result = calculate(data["plan"], current[2], store)
    key = digest([account, data, result])
    # Refresh the list position on repeat evaluation, without changing frozen content.
    db.execute("""INSERT INTO assessments(digest,inventory,request,result) VALUES (%s,%s,%s,%s)
                  ON CONFLICT (digest) DO UPDATE SET recorded_at=clock_timestamp()
                  WHERE assessments.request->>'format'='aevp-deployment/v1'""",
               (key, current[0], Jsonb(data["plan"]), Jsonb(result)))


def snapshot(db, account):
    now = db.execute("SELECT clock_timestamp()").fetchone()[0]
    store = ProjectStore(db, account, now, TARGETS)
    current = latest(db)
    inventory = None
    if current:
        expires = current[1] + timedelta(days=1)
        inventory = dict(available={k:v["available"] for k,v in current[2]["pools"].items()},
                         zones={k:v["workersByZone"] for k,v in current[2]["pools"].items()}, digest=current[0], collected=current[3], capturedAt=current[1].isoformat(), expires=expires.isoformat(),
                         rates={name:pool["fenPerHour"] for name,pool in current[2]["pools"].items()},
                         pools=list(current[2]["pools"]), fresh=current[1] <= now < expires)
    refs = {s: store.describe(s) for s in sorted(store.slots)}
    wizard = deploy.capabilities()
    history = []
    for key, source, result, created, plan in db.execute(
            "SELECT digest,inventory,result,recorded_at,request FROM assessments ORDER BY recorded_at DESC LIMIT 20"):
        valid = (inventory and inventory["fresh"] and source == inventory["digest"] and result["model"] == MODEL
                 and all(refs.get(t["binding"]["slot"]) == t["binding"] for t in result["targets"]))
        if "deployment" in result:
            valid = valid and result["deployment"].get("gate") == wizard["gate"]
            result["wizard"] = plan["wizard"]
        history.append(dict(digest=key, inventory=source, current=bool(valid), recorded=created.isoformat(), **result))
    return dict(wizard=wizard, external=bool(store.provider), inventory=inventory, references=list(refs.values()), history=history)
