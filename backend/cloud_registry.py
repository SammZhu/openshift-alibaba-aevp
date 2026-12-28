"""Tenant-local simulator. Never accepts keys or makes network calls."""
import re
import cloud_read
import time
from psycopg.types.json import Jsonb
from repository import Conflict

REGIONS = {"public": ["cn-wulanchabu", "cn-hangzhou"], "apsara": ["apsara-lab"]}
METHODS = ["STS", "RAM Role", "Secret Store"]
ACTIONS = {
    "engineer": {"create", "edit", "test", "sync", "submit", "retire"},
    "reviewer": {"issue", "revoke", "approve", "reject", "pause", "resume", "remove", "keep", "test", "sync"},
}
SERVICES = ["DNS", "HTTPS / TLS", "STS 身份", "ECS", "VPC", "SLB / NLB", "OSS", "NAS", "费用查询"]


def require(condition):
    if not condition:
        raise Conflict()


def usable(row):
    return row["expires"] > time.time()


def snapshot(db, actor):
    rows = []
    for slug, state in db.execute("SELECT slug,state FROM cloud_environments ORDER BY slug"):
        state["self"] = state.pop("author") == actor
        state["valid"] = usable(state)
        state["events"] = [[op, int(t)] for op, t in db.execute(
            "SELECT operation,extract(epoch from happened) FROM cloud_events WHERE slug=%s ORDER BY revision DESC LIMIT 8", (slug,))]
        rows.append(state)
    return dict(rows=rows, regions=REGIONS, methods=METHODS)


def handle(db, role, actor, data, account):
    op, slug, rev = data["op"], data["slug"], data["rev"]
    if op not in ACTIONS[role]:
        raise PermissionError()
    require(re.fullmatch("[a-z][a-z0-9-]{1,21}[a-z0-9]", slug) and type(rev) is int)
    extra = {"create": {"name", "cloud", "region"}, "edit": {"name", "cloud", "region"},
             "issue": {"method"}, "test": {"fault"}, "reject": {"reason"}}
    require(set(data) == {"op", "slug", "rev"} | extra.get(op, set()))
    db.execute("SELECT pg_advisory_xact_lock(774091)")
    result = db.execute("SELECT state FROM cloud_environments WHERE slug=%s FOR UPDATE", (slug,)).fetchone()
    if op == "create":
        require(not result and rev == 0)
        row = dict(slug=slug, version=0, author=actor, status="draft")
    else:
        require(result and result[0]["rev"] == rev)
        row = result[0]
    status = row["status"]
    if op in ("create", "edit"):
        require(status in ("draft", "rejected"))
        require(data["region"] in REGIONS[data["cloud"]] and
                re.fullmatch(r"[\u4e00-\u9fffA-Za-z0-9][\u4e00-\u9fffA-Za-z0-9 ._-]{1,39}", data["name"]))
        row.update(name=data["name"], cloud=data["cloud"], region=data["region"],
                   method="", expires=0, checks=[], inventory={}, synced=0, tested=0, status="draft", author=actor, reason="")
    elif op in ("issue", "revoke"):
        require(status not in ("removed", "retiring"))
        if op == "issue":
            require(data["method"] in METHODS)
            row.update(method=data["method"], expires=int(time.time()) + 28800, version=row["version"]+1)
        else:
            require(row["expires"])
            row.update(method="", expires=0)
        row.update(status="draft", checks=[], inventory={}, reason="", synced=0, tested=0)
    elif op in ("test", "sync"):
        require(usable(row) and status in (("draft", "rejected", "active") if op == "sync" else ("draft", "rejected")))
        if op == "test":
            fault = data["fault"]
            require(fault in ("", "DNS", "STS 身份", "VPC"))
            row.update(checks=[[x, "失败" if x == fault else "跳过" if fault in SERVICES and
                       SERVICES.index(fault) < i < 9 and fault != "VPC" else "通过"]
                       for i, x in enumerate(SERVICES)], tested=int(time.time()), inventory={}, synced=0, status="draft")
        else:
            require(passed(row))
            now = int(time.time())
            region = row["cloud"] + "/" + row["region"]
            pool = cloud_read.normalize(region, cloud_read.Catalog(account).read(region, now))
            names = ("ECS", "vCPU", "内存 GiB", "磁盘 GiB", "负载均衡", "快照")
            inventory = dict(zip(names, pool["available"], strict=True))
            inventory.update({"可用区":len(pool["workersByZone"]), "已占用 VPC 网段":len(pool["reserved"]),
                              "各区 Worker 余量":" / ".join(map(str,pool["workersByZone"])),
                              "ECS 元 / 小时":f'{pool["fenPerHour"][0] / 100:.2f}'})
            if status == "active" and inventory != row["inventory"]:
                row["status"] = "draft"
            row.update(inventory=inventory, synced=now)
    elif op == "submit":
        require(status in ("draft", "rejected") and passed(row) and row["inventory"] and usable(row))
        row.update(status="pending", author=actor, reason="")
    elif op in ("approve", "reject"):
        require(status == "pending" and row["author"] != actor)
        if op == "approve":
            require(usable(row) and passed(row) and row["inventory"])
            row.update(status="active")
        else:
            require(data["reason"] in ("请复核地域", "请重新核验权限", "请重新同步库存"))
            row.update(status="rejected", reason=data["reason"])
    elif op == "pause":
        require(status == "active")
        row.update(status="paused")
    elif op == "resume":
        require(status == "paused" and usable(row))
        row.update(status="active")
    elif op == "retire":
        require(status == "paused")
        row.update(status="retiring", author=actor)
    elif op in ("remove", "keep"):
        require(status == "retiring" and row["author"] != actor)
        row.update(status="paused")
        if op == "remove":
            row.update(status="removed", expires=0, method="")
    row["rev"] = rev + 1
    db.execute("""INSERT INTO cloud_environments VALUES (%s,%s,%s)
        ON CONFLICT(slug) DO UPDATE SET revision=excluded.revision,state=excluded.state""",
               (slug, rev+1, Jsonb(row)))
    db.execute("INSERT INTO cloud_events(slug,revision,actor,operation) VALUES (%s,%s,%s,%s)",
               (slug, rev+1, actor, op))


def passed(row):
    return len(row["checks"]) == len(SERVICES) and all(x[1] == "通过" for x in row["checks"])


def validate_binding(db, binding, wizard):
    state, = db.execute("SELECT state FROM cloud_environments WHERE slug=%s FOR SHARE",
                        (binding["slug"],)).fetchone() or (None,)
    require(state and state["status"] == "active" and usable(state) and state["rev"] == binding["rev"])
    target, = wizard["clusters"]
    slot = "apsara-lab" if state["cloud"] == "apsara" else ("public-east" if state["region"] == "cn-hangzhou" else "public-lab")
    require(target["slot"] == slot and target["region"] == state["region"] and target["executor"] == "Local")
