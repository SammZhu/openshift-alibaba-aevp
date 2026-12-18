"""Offline bootstrap state machine. All connections terminate in adapters.mock_server."""
import copy
import native
from datetime import datetime, timezone
import hashlib
import json
import secrets
from urllib.error import URLError

from psycopg.types.json import Jsonb
from adapters import PROVIDERS, REQUIRED, OPTIONAL, STRATEGIES, SCENARIOS, VERSIONS, mock_server
from repository import Conflict

API = "aevp.sammzhu.github.io/v1alpha1"
ACTIONS = ("discover", "accept-plan", "reject-plan", "initialize")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def validate_choices(selection, scenario):
    if not isinstance(selection, dict) or set(selection) != set(PROVIDERS) or scenario not in SCENARIOS:
        raise ValueError("invalid component set")
    for component, choice in selection.items():
        if (not isinstance(choice, dict) or set(choice) != {"provider", "strategy"} or
                choice["provider"] not in PROVIDERS[component] or choice["strategy"] not in STRATEGIES or
                (choice["strategy"] == "Native") != (choice["provider"] == native.NATIVE[component].name)):
            raise ValueError("invalid provider or strategy")


def expected_uid(account, component, provider):
    return "sim-" + digest([account, component, provider])[:24]


def observed(component, choice, scenario, inventory):
    # Always consult durable state first. Changing scenarios cannot hide an owned object.
    if component in inventory:
        return inventory[component]
    if scenario in ("empty", "interrupt"):
        return None
    return dict(owner="other" if scenario == "foreign" else "customer",
                uid="existing-" + component, provider=choice["provider"])


def probe(component, choice, client, account, uid):
    strategy, provider = choice["strategy"], choice["provider"]
    row = dict(component=component, provider=provider, strategy=strategy, blockers=[], warnings=[],
               version="", capabilities=[], path="", operation="Skip", resource=None)
    if strategy == "Native":
        row.update(native.discover(component), operation="Local")
        if not row["healthy"]:
            row["blockers"].append("unhealthy")
        return row
    if strategy == "Disabled":
        row["warnings"].append("disabled")
        return row
    info = client.discover()
    resource = client.inspect()
    row.update(info, resource=resource)
    if info["provider"] != provider or info["version"].split(".")[:2] != VERSIONS[provider].split(".")[:2]:
        row["blockers"].append("version")
    if not info["healthy"]:
        row["blockers"].append("unhealthy")
    row["blockers"] += sorted(set(REQUIRED[component]) - set(info["capabilities"]))
    row["warnings"] += sorted(set(OPTIONAL[component]) - set(info["capabilities"]))
    if resource and (resource["provider"] != provider or not resource["uid"]):
        row["blockers"].append("identity")
    if resource and resource["owner"] not in ("customer", account):
        row["blockers"].append("foreign")
    if strategy == "Install":
        row["operation"] = "Ensure"
        if resource and resource != dict(owner=account, uid=uid, provider=provider):
            row["blockers"].append("ownership")
    elif strategy in ("Existing", "External"):
        row["operation"] = "Observe"
        if not resource:
            row["blockers"].append("missing")
    else:
        row["operation"] = "Preview"
    return row


def documents(account, plan):
    docs = []
    suffix = plan["digest"][:12]
    platform = "platform-" + suffix
    refs = [c+"-"+suffix for c in PROVIDERS]
    health = "health-" + suffix
    phase = plan["phase"]

    def add(kind, name, fields, stage, **status):
        condition = dict(type="Ready", status="True" if stage in ("Ready", "Complete") else "False",
                         observedGeneration=1, lastTransitionTime=plan.get("transitionTime", "1970-01-01T00:00:00Z"),
                         reason=stage, message="Offline simulation: " + stage)
        docs.append(dict(apiVersion=API, kind=kind, metadata=dict(namespace=account+"-demo", name=name),
                         spec=dict(mode="Simulation", **fields),
                         status=dict(phase=stage, observedGeneration=1, conditions=[condition], **status)))

    add("AEVPPlatform", platform, dict(tenant=account, integrationRefs=refs), phase, activePlan=plan["digest"])
    for step, ref in zip(plan["steps"], refs):
        c = step["component"]
        local = step["strategy"] == "Native"
        binding = "access-" + ref
        skipped = step["strategy"] == "Disabled"
        stage = "Skipped" if skipped else "Blocked" if step["blockers"] else "Ready"
        uid = step.get("resultUID") or (step["resource"] or {}).get("uid")
        add("PlatformIntegration", ref, dict(platformRef=platform, component=c, provider=step["provider"],
            strategy=step["strategy"], **({} if local else {"credentialRef": binding})), stage,
            version=step["version"], capabilities=step["capabilities"], **({"resourceUID": uid} if uid else {}))
        if local:
            continue
        add("CredentialBinding", binding, dict(platformRef=platform, integrationRef=ref,
            secretRef="fixture-"+c, access="Initialize" if step["strategy"] == "Install" else "Observe"),
            stage, bindingUID="mock-"+ref)
    add("PlatformHealthCheck", health, dict(platformRef=platform, integrationRefs=refs),
        "Blocked" if plan["blockers"] else "Ready", blockers=plan["blockers"], warnings=plan["warnings"])
    add("PlatformInitialization", "init-"+suffix, dict(platformRef=platform, healthRef=health,
        planDigest=plan["digest"]), phase, attempts=plan["attempts"], completed=plan["completed"])
    return docs


def plan_hash(account, plan):
    # Freeze the observed input. Runtime UID results do not change the approved digest.
    rows = [{k: v for k, v in row.items() if k != "resultUID"} for row in plan["steps"]]
    return digest([account, plan["selection"], plan["scenario"], rows, plan["nonce"]])


def run(record, account, action, data, validators):
    if action not in ACTIONS:
        raise ValueError("unknown operation")
    plan = record.get("plan")
    previous = plan["phase"] if plan else None
    if action == "discover":
        if data == {"profile": "Lite"}:
            if plan and plan["phase"] == "Complete" and plan["selection"] == native.defaults():
                return run(record, account, "initialize", {"digest": plan["digest"]}, validators)
            data = {"selection": native.defaults(), "scenario": "ready"}
        if set(data) != {"selection", "scenario"}:
            raise ValueError("unexpected inputs")
        selection, scenario = data["selection"], data["scenario"]
        validate_choices(selection, scenario)
    else:
        if set(data) != {"digest"} or not plan or data["digest"] != plan["digest"]:
            raise Conflict()
        if plan_hash(account, plan) != plan["digest"]:
            raise Conflict()
        selection, scenario = plan["selection"], plan["scenario"]
        validate_choices(selection, scenario)
        if action == "reject-plan":
            if plan["phase"] != "AwaitingApproval":
                raise Conflict()
            plan["phase"] = "Rejected"
            plan["transitionTime"] = datetime.now(timezone.utc).isoformat()
            return
        if action == "accept-plan" and plan["phase"] != "AwaitingApproval":
            raise Conflict()
        if action == "initialize" and plan["phase"] not in ("Approved", "Failed", "Complete"):
            raise Conflict()

    inventory = record.setdefault("inventory", {})
    source = {c: observed(c, selection[c], scenario, inventory) for c in PROVIDERS}
    uid = lambda c: expected_uid(account, c, selection[c]["provider"])
    with mock_server(selection, scenario, account, source, uid) as adapters:
        steps = [probe(c, selection[c], adapters.get(c), account, uid(c)) for c in PROVIDERS]
        if action == "discover":
            blockers = [s["component"]+"-"+b for s in steps for b in s["blockers"]]
            warnings = [s["component"]+"-"+w for s in steps for w in s["warnings"]]
            if all(s["strategy"] == "Disabled" for s in steps):
                blockers.append("no-components")
            plan = dict(selection=selection, scenario=scenario, steps=steps, completed=[], attempts=0,
                        phase="Blocked" if blockers else "AwaitingApproval", blockers=blockers, warnings=warnings,
                        nonce=secrets.token_hex(12))
            # Only the first, wholly local setup has no prior policy to replace.
            if previous is None and selection == native.defaults() and scenario == "ready" and not blockers:
                plan.update(phase="Complete", completed=list(PROVIDERS), attempts=1)
            plan["digest"] = plan_hash(account, plan)
            record["plan"] = plan
        else:
            for now, old in zip(steps, plan["steps"]):
                expected = copy.deepcopy(old)
                c = old["component"]
                if "resultUID" in expected:
                    expected["resource"] = dict(owner=account, uid=expected.pop("resultUID"), provider=old["provider"])
                if now != expected or now["blockers"]:
                    raise Conflict()
            if action == "accept-plan":
                plan["phase"] = "Approved"
            elif plan["phase"] != "Complete":
                plan["attempts"] += 1
                for step in plan["steps"]:
                    c = step["component"]
                    if c in plan["completed"] or step["operation"] == "Skip":
                        continue
                    if step["operation"] == "Ensure":
                        try:
                            result = adapters[c].install(account, uid(c))
                        except URLError:
                            plan["phase"] = "Failed"
                            break
                        if result != dict(owner=account, uid=uid(c), provider=step["provider"]):
                            raise Conflict()
                        if inventory.get(c) != result:
                            record["creates"] = record.get("creates", 0) + 1
                        inventory[c] = result
                        step["resultUID"] = result["uid"]
                    plan["completed"].append(c)
                    if scenario == "interrupt" and plan["attempts"] == 1:
                        plan["phase"] = "Failed"
                        break
                else:
                    plan["phase"] = "Complete"
    if action == "discover" or plan["phase"] != previous:
        plan["transitionTime"] = datetime.now(timezone.utc).isoformat()
    for doc in documents(account, plan):
        validators[doc["kind"]].validate(doc)


def delivery_enabled(plan):
    # A first release provisions Lite inside the tenant transaction.
    return plan is None or (plan["phase"] == "Complete" and all(
        plan["selection"][c]["strategy"] in ("Existing", "External", "Install", "Native")
        for c in ("fleet", "delivery")))


def check_delivery(db, account, validators):
    row = db.execute("SELECT record FROM bootstrap WHERE account=%s FOR UPDATE", (account,)).fetchone()
    if not row:
        execute(db, account, "discover", {"profile": "Lite"}, validators)
        return check_delivery(db, account, validators)
    record = row[0]
    plan = record["plan"]
    if not delivery_enabled(plan):
        raise Conflict()
    # Complete plans re-probe all observations without writing or creating anything.
    run(record, account, "initialize", {"digest": plan["digest"]}, validators)
    return plan


def profile(selection):
    for i, name in enumerate(("Enterprise", "Community")):
        if all(selection[c]["provider"] == pair[i] and selection[c]["strategy"] in
               ("External", "Existing", "Install") for c, pair in PROVIDERS.items()):
            return name
    return "Lite" if selection == native.defaults() else "Custom"


def capabilities(plan):
    selection = plan["selection"] if plan else native.defaults()
    rows = []
    for c in PROVIDERS:
        choice = selection[c]
        strategy = choice["strategy"]
        step = next((s for s in plan["steps"] if s["component"] == c), None) if plan else None
        available = step["capabilities"] if step else []
        if strategy == "Native":
            available = native.discover(c)["capabilities"]
        if strategy in ("Mock", "Disabled"):
            state = "Preview" if strategy == "Mock" else "Disabled"
        elif (step and step["blockers"]) or not available:
            state = "Blocked"
        elif plan and plan["phase"] != "Complete":
            state = "Pending"
        else:
            state = "Basic" if strategy == "Native" else "Enhanced"
        rows.append(dict(component=c, provider=choice["provider"], state=state,
                         features=available if state in ("Basic", "Enhanced") else [],
                         missing=sorted(set(REQUIRED[c]+OPTIONAL[c])-set(available))))
    return rows


def load(db, account):
    row = db.execute("SELECT record FROM bootstrap WHERE account=%s", (account,)).fetchone()
    record = row[0] if row else {}
    plan = record.get("plan")
    rows = capabilities(plan)
    enabled = delivery_enabled(plan) and all(row["state"] != "Blocked" for row in rows)
    return dict(plan=plan, profile=profile(plan["selection"] if plan else native.defaults()),
                capabilities=rows, native=native.defaults(), deliveryEnabled=enabled, inventory=record.get("inventory", {}), creates=record.get("creates", 0),
                resources=documents(account, plan) if plan else [], providers=PROVIDERS,
                strategies=STRATEGIES, scenarios=SCENARIOS)


def execute(db, account, action, data, validators):
    db.execute("INSERT INTO bootstrap VALUES (%s,'{}') ON CONFLICT DO NOTHING", (account,))
    record = db.execute("SELECT record FROM bootstrap WHERE account=%s FOR UPDATE", (account,)).fetchone()[0]
    run(record, account, action, data, validators)
    db.execute("UPDATE bootstrap SET record=%s WHERE account=%s", (Jsonb(record), account))
    return record["plan"]
