"""Compile a bounded wizard request into the same resource model used by the offline planner."""
import json
from pathlib import Path
import re
from bootstrap import digest
import install_guard as guard
from repository import Conflict

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT/"fixtures/deployment-lock.json"
PLAY = ROOT/"backend/deploy-local.yml"
CATALOG = json.loads((ROOT/"src/catalog.json").read_bytes())
SAMPLES = json.loads((ROOT/"fixtures/plan-multi.json").read_bytes())
FORMAT = "aevp-deployment/v1"
STAGES = ["准备环境", "准备镜像", "安装控制面", "配置云组件", "接入 Worker", "验证平台"]


def compile_plan(form):
    import planning as p
    p.fields(form, "hubMode clusters")
    p.require(form["hubMode"] in ("isolated", "shared"))
    p.require(type(form["clusters"]) is list and 1 <= len(form["clusters"]) <= 4)
    targets = []
    for values in form["clusters"]:
        p.fields(values, "slot name version targetArch executor method region zone rep net domain disk nas ccm size model verify network")
        p.require(type(values["version"]) is str and values["version"] in guard.releases.center()["matrix"])
        p.require(values["targetArch"] in guard.ARCH["supported"])
        slot, name = values["slot"], values["name"]
        p.require(slot in p.TARGETS and type(name) is str and re.fullmatch("[a-z][a-z0-9-]{0,22}[a-z0-9]", name))
        p.require(name not in p.TARGETS or name == slot)
        p.require(values["executor"] in ("Local", "AAP"))
        item = next(t for t in SAMPLES["targets"] if t["name"] == slot)
        cloud = item["cloud"]
        p.require(values["network"] in (("helper","peering") if cloud else ("jump",)))
        p.integer(values["zone"], 1, 2 if cloud else 3)
        p.require(values["region"] in p.POLICY["clouds"][cloud]["regions"])
        p.require(values["method"] in (["Agent-based"] if cloud else ["Assisted","Agent-based"]))
        p.integer(values["model"], 1, 1 if cloud else 2)
        p.integer(values["verify"], 0, 1)
        p.require(not values["verify"] or values["disk"])
        config = dict(item["config"], cluster_name=name, openshift_version=values["version"], region=values["region"],
                      base_domain=values["domain"], installation_method=values["method"],
                      system_disk_size=values["size"], ccm_enabled=values["ccm"],
                      csi_disk_enabled=values["disk"], csi_nas_enabled=values["nas"])
        run = dict(item["run"], override=0, smoke=values["verify"], checks=int(bool(values["disk"])),
                   model=0 if cloud else values["model"], privateModel=cloud, sync=1)
        targets.append(dict(item, name=name, config=config, run=run, net=values["net"],
                            zone=values["zone"], rep=values["rep"]))
    p.require(len({x["slot"] for x in form["clusters"]}) == len(targets))
    return dict(SAMPLES, format=FORMAT, targets=targets, hubMode=form["hubMode"], wizard=form)


def contract(pin, spec):
    for path, kind in pin["fields"].items():
        value = spec
        for part in path.split("."):
            value = value[part]
        if type(value) is not {"boolean":bool, "string":str}[kind]:
            raise Conflict()
    return dict(apiVersion=pin["apiVersion"], kind=pin["kind"], spec=spec)


def workflow(plan, rows):
    pins = json.loads(LOCK.read_bytes())
    if pins["source"] != CATALOG["version"] or plan != compile_plan(plan["wizard"]):
        raise Conflict()
    gate = guard.baseline()
    guard.admit("Simulation", gate)
    available = guard.catalog(gate)
    items = []
    for t, row, form in zip(plan["targets"], rows, plan["wizard"]["clusters"], strict=True):
        private = t["cloud"]
        v = t["config"]
        instance = "ecs.g7x-k25-c1m2.2xlarge" if private else ["ecs.g7.xlarge","ecs.g7.2xlarge"][form["model"]-1]
        machine = contract(pins["capa"], dict(template=dict(spec=dict(instanceType=instance, regionID=v["region"]))))
        driver = contract(pins["csi"], dict(disk=dict(enabled=v["csi_disk_enabled"],
                          defaultStorageClass=v["csi_disk_enabled"]), nas=dict(enabled=v["csi_nas_enabled"])))
        stages = [[] for _ in STAGES]
        for task in row["tasks"]:
            name = task["kind"]
            book = "site-apsara" if name.startswith("apsara/") else name.split("/")[0]
            if book not in CATALOG["books"]:
                raise Conflict()
            stages[task["stage"]].append(name)
        cloud = "apsara" if private else "public"
        route = dict(executor=form["executor"], domain=cloud, inventory=cloud+"-lab",
                     template=(42 if private else 41) if form["executor"] == "AAP" else None)
        guard.check(guard.readiness.covers(gate,cloud,route["executor"]))
        if route["executor"] == "AAP":
            route["constraints"] = guard.binding(cloud, pins, gate["environment"])
        items.append(dict(name=t["name"], route=route, stages=stages, region=v["region"],
                          targetArch=form["targetArch"],
                          compatibility=guard.compatibility(gate, v["openshift_version"], form["targetArch"], cloud,
                                                            v["installation_method"], form["executor"]),
                          toolchain=guard.select(gate, v["openshift_version"], form["targetArch"], cloud, available),
                          version=v["openshift_version"], method=v["installation_method"],
                          vpc="10.%d.0.0/16" % t["net"], domain=v["base_domain"], ccm=v["ccm_enabled"],
                          network=form["network"], peak=row["footprint"], systemDisk=v["system_disk_size"], machine=machine, driver=driver,
                          pools=[dict(name="caworkers-"+z, replicas=t["rep"]) for z in "abc"[:t["zone"]]],
                          workers=row["target"], diskTest=bool(form["verify"])))
    return dict(gate=gate, pins=pins, items=items, localPlay=digest([PLAY.read_text(), PLAY.with_name("deploy-stage.yml").read_text()]), mode="Simulation")


def capabilities():
    gate = guard.baseline()
    return dict(gate=gate, media=guard.releases.center(), releases=guard.catalog(gate), architectures=guard.ARCH["supported"], stages=STAGES, pins=json.loads(LOCK.read_bytes()), defaults=[
        dict(slot=t["name"], name=t["name"], version="", targetArch=guard.ARCH["recommended"], executor="Local", method=t["config"]["installation_method"],
             region=t["config"]["region"], zone=t["zone"], rep=t["rep"], net=t["net"], domain="example.test",
             network="helper" if t["cloud"] else "jump", disk=True, nas=not t["cloud"], ccm=True, size=120, model=1, verify=0)
        for t in SAMPLES["targets"]])
