"""Offline compiler test. No service, controller, or cloud access required."""
from copy import deepcopy
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path("backend").resolve()))
import deploy_plan
import planning
import capacity
from repository import Conflict


class Store:
    def describe(self, slot):
        return dict(slot=slot, state="Active")


def assess(wizard):
    return planning.calculate(deploy_plan.compile_plan(wizard), inventory, Store())


inventory = json.loads(Path("fixtures/inventory.json").read_bytes())
samples = deploy_plan.capabilities()["defaults"]
assert all(t["version"] == "" for t in samples)
for sample in samples:
    sample["version"] = "4.20.50"
assert set(planning.OPTIONS["config"]["openshift_version"]) == set(deploy_plan.guard.field_tools.OCP)
for release in deploy_plan.guard.field_tools.OCP:
    for target_arch in ("amd64","arm64"):
        def compiled(executor):
            target = dict(samples[0], version=release, targetArch=target_arch, executor=executor)
            return assess(dict(hubMode="isolated",clusters=[target]))["deployment"]["items"][0]
        local, remote = compiled("Local"), compiled("AAP")
        assert local["compatibility"] == remote["compatibility"]
        assert local["toolchain"] == remote["toolchain"]
        assert local["targetArch"] == target_arch and local["toolchain"]["release"] == release
        assert local["toolchain"]["mode"] == "CatalogOnly"

for index, method in [(0, "Assisted"), (0, "Agent-based"), (1, "Agent-based")]:
    for disk in (True, False):
        target = dict(samples[index], name="new-lab", method=method, disk=disk, nas=not disk)
        local, aap = [assess(dict(hubMode="isolated", clusters=[dict(target, executor=executor)]))
                      for executor in ("Local", "AAP")]
        assert local["targets"] == aap["targets"] and not local["blocked"]
        left, right = [r["deployment"]["items"][0] for r in (local,aap)]
        assert left.pop("route")["template"] is None and right.pop("route")["template"] == 41+index
        assert left == right and all(left["stages"]) and left["workers"] == target["zone"]*target["rep"]
        assert left["driver"]["spec"]["disk"]["enabled"] == disk
        assert left["machine"]["spec"]["template"]["spec"]["regionID"] == target["region"]
        assert left["stages"][4][-2] == "platform-worker-client"
        assert left["stages"][5][-1] == "platform-acceptance"

assert assess(dict(hubMode="isolated", clusters=samples))["blocked"]  # six peak Workers vs five
assert not assess(dict(hubMode="isolated", clusters=samples[:3]))["blocked"]
assert assess(dict(hubMode="isolated",clusters=[samples[0]]))["targets"][0]["footprint"]["workers"]==[2,1]
# Different names and networks cannot reserve the same authorization twice.
holds = []
for n in (1,2):
    form = dict(hubMode="isolated", clusters=[dict(samples[0],name=f"new-{n}",net=n)])
    holds.append(capacity.reservation(deploy_plan.compile_plan(form), assess(form)))
assert capacity.totals(holds)[1] == ["目标已预留"]
assert assess(dict(hubMode="shared", clusters=[samples[0],dict(samples[1],net=0)]))["blocked"]
for invalid in [dict(network="helper"), dict(executor="AWX"), dict(method="Shell"), dict(name="{{lookup}}"), dict(zone=True),
                dict(version="latest"), dict(targetArch="s390x"), dict(version=""), dict(name="a/b"), dict(model=0), dict(ccm=1), dict(template=40), dict(nas="true"),
                dict(disk=False,verify=1), dict(domain="arbitrary"), dict(rep=30), dict(slot="apsara-lab")]:
    try:
        assess(dict(hubMode="isolated",clusters=[dict(samples[0],**invalid)]))
    except (Conflict,ValueError):
        continue
    raise AssertionError(invalid)

plan = deploy_plan.compile_plan(dict(hubMode="isolated",clusters=deepcopy(samples)))
plan["targets"][0]["run"]["checks"] = 2
try:
    planning.calculate(plan,inventory,Store())
except ValueError:
    pass
else:
    raise AssertionError("forged real regression accepted")
# Exercise both dispatch routes with a newly approved (synthetic) release, then withdraw it.
from unittest.mock import patch
guard=deploy_plan.guard
doc=deepcopy(guard.releases.snapshot())
doc["sequence"]=9
added="4.20.51"
doc["tools"][added]=doc["tools"]["4.20.50"]
rule=doc["policy"]["versions"][added]=dict(doc["policy"]["versions"]["4.20.50"],domains=["public"])
with patch.object(guard.releases,"snapshot",return_value=doc):
    frozen=[]
    for executor in ("Local","AAP"):
        form=dict(hubMode="isolated",clusters=[dict(samples[0],version=added,executor=executor)])
        compiled=assess(form)["deployment"]
        item=compiled["items"][0]
        guard.validate_route(item,compiled["gate"],compiled["pins"])
        assert item["compatibility"]["sequence"]==9
        frozen.append((form,item,compiled))
    doc["sequence"]=10
    for form,item,compiled in frozen:
        assert not guard.current(item,compiled["gate"])
    rule["state"]="Retired"
    for form,item,compiled in frozen:
        for attempt in (lambda: assess(form),lambda: guard.validate_route(item,compiled["gate"],compiled["pins"])):
            try:
                attempt()
            except Conflict:
                continue
            raise AssertionError("retired release passed a deployment gate")
print("PASS: three source contracts, two executors, four targets and forged input rejection")
