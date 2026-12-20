"""Single task grammar for planning, Local batches and Controller graphs."""
import re
from delivery import require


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


def compile_nodes(target,files=None):
    stages=target["stages"]
    private=target["domain"]=="apsara"
    v=target["variables"]
    smoke=target["diskTest"]
    require(target["domain"] in ("public","apsara") and type(smoke) is bool and (not smoke or v["csi_disk_enabled"]))
    require(v["installation_method"] in (("Agent-based",) if private else ("Agent-based","Assisted")))
    require(v["oadp_enabled"] is False)
    expected=[[] for _ in range(6)]
    run=dict(sync=1,source=0,checks=int(v["csi_disk_enabled"]))
    for item in schedule(private,v,run,0,5,False,smoke,False):
        if item["kind"]!="acm":
            expected[item["stage"]].append(item["kind"])
    require(stages==expected)
    nodes=[]
    def add(stage,kind,**fields):
        nodes.append(dict(identifier=f"s{stage}-{len(nodes):02d}",kind=kind,stage=stage,**fields))
    for stage,tasks in enumerate(stages):
        add(stage,"approval",reason="stage")
        for task in tasks:
            args={}
            if task.startswith("apsara/"):
                _,start,end=task.split("/")
                require(target["domain"]=="apsara" and (start,end) in {
                    ("00a","00"),("mirror-build","05"),("08b","08c"),("08b","08d"),
                    ("06","07"),("08a","08"),("10","10"),("12","12")})
                task="site-apsara"
                args=dict(apsara_from=start,apsara_to=end,apsara_skip=[])
            elif task.startswith("platform-regression/"):
                task,mode=task.split("/")
                require(mode=="inspect")
                args=dict(regression_mode=mode)
            elif task=="platform-worker-client":
                add(stage,"approval",reason="worker-identity")
                args=dict(worker_client_action="create")
            require(re.fullmatch("[a-z0-9-]+",task) and not task.startswith(("99","teardown")))
            path="ansible/playbooks/"+task+".yml"
            require(files is None or "alibaba-openshift/"+path in files)
            add(stage,"job",playbook=path,variables=args)
        if stage==4:
            add(stage,"job",playbook="ansible/playbooks/platform-worker-client.yml",
                variables=dict(worker_client_action="inspect"))
    require(stages[4]==(["apsara/10/10","platform-worker-client","apsara/12/12"] if target["domain"]=="apsara"
                        else ["10-prepare-worker-bootimage","platform-worker-client","12-capa-machinedeployment"]))
    require("platform-security-audit" in stages[2] and "platform-acceptance" in stages[5])
    for i,node in enumerate(nodes):
        node["success"]=[nodes[i+1]["identifier"]] if i+1<len(nodes) else []
    return nodes
