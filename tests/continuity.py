"""Deterministic task parity, pool contention and cross-hour authorization tests."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pilot_checks import rejected
from field_capacity import calculate,check_limits,reserve
from install_flow import graph
from install_transport import commands
from job_state import checked_state
from receipts import signed,digest
from site_events import validate,AUTH
from task_graph import compile_nodes


def matrix(source):
    import deploy_plan,planning,handoff
    class Store:
        def describe(self,slot):
            return dict(slot=slot,state="Active")
    pin=json.loads(Path("fixtures/deployment-lock.json").read_bytes())["source"]
    files={"alibaba-openshift/"+p for p in subprocess.check_output(
        ["git","-C",str(Path(source)/"alibaba-openshift"),"ls-tree","-r","--name-only",pin],text=True).splitlines()}
    inventory=json.loads(Path("fixtures/inventory.json").read_bytes())
    for base in deploy_plan.capabilities()["defaults"][:2]:
        methods=["Agent-based"] if base["slot"].startswith("apsara") else ["Agent-based","Assisted"]
        for method,ccm,verify in itertools.product(methods,[False,True],[0,1,None]):
            targets=[]
            for executor in ("Local","AAP"):
                case=dict(base,version="4.20.50",ccm=ccm,executor=executor,verify=verify or 0,disk=verify is not None,
                          nas=verify is None,method=method,zone=1 if verify is None else base["zone"])
                plan=deploy_plan.compile_plan(dict(hubMode="isolated",clusters=[case]))
                result=planning.calculate(plan,inventory,Store())
                targets.extend(handoff.project(dict(account="north",request=plan,result=result)))
            local,aap=targets
            if local["domain"]=="apsara" and case["zone"]==1:
                sample=dict(region="region-1",base_domain="example.net",oss_bucket="iso",aliyun_profile="site",
                            existing_vpc_id="vpc-helper",existing_vswitch_id="vsw-mirror",apsara_image_id="m-1",apsara_oss_endpoint="oss.example.net",mirror_instance_type="ecs.g7.xlarge",
                            control_plane_type="ecs.g7.xlarge",zones=["zone-a"])
                mapped=handoff.render(local,sample)
                assert mapped["zone"]==mapped["zone2"]==mapped["zone3"]=="zone-a"
                assert mapped["aevp_worker_peak"]=={"zone-a":case["rep"]+1}
            nodes=graph(aap,files,"a"*64,"b"*64)["nodes"]
            assert nodes==compile_nodes(local)
            for i in range(6):
                assert commands(local,i)==[(n["playbook"].split("/")[-1],n["variables"]) for n in nodes
                                           if n["stage"]==i and n["kind"]=="job"]
            assert ("platform-security-audit.yml",{}) in commands(local,2)
            assert (("13-csi-smoke.yml",{}) in commands(local,5))==bool(verify)
            assert not any(name.startswith(("14","15","site-apsara")) for name,_ in commands(local,5))
            assert ("platform-worker-client.yml",dict(worker_client_action="inspect")) in commands(local,4)
            for stage,bad in [(2,local["stages"][2][:-1]),(0,["99-delete"]),(4,local["stages"][4][::-1]),
                              (5,["13-csi-smoke"]+local["stages"][5])]:
                changed=deepcopy(local)
                changed["stages"][stage]=bad
                rejected(lambda:compile_nodes(changed))


def events():
    review,runner=Ed25519PrivateKey.generate(),Ed25519PrivateKey.generate()
    keys=[k.public_key() for k in (review,runner)]
    last=None
    def step(state,n,stamp,expires,ok=True,signer=None,**changes):
        nonlocal last
        body=dict(format="aevp-site/v1",scope={},state=state,completed=n,issued=stamp,expires=expires,
                  config="c"*64,evidence="a"*64,previous=digest(last) if last else None,
                  sequence=last["body"]["sequence"]+1 if last else 1)
        packet=signed(signer or (review if state in AUTH else runner),dict(body,**changes))
        if not ok:
            rejected(lambda:validate(packet,last,{},keys,stamp))
            return
        validate(packet,last,{},keys,stamp)
        last=packet
    step("Authorized",0,1,3601)
    step("Running",1,5,3601)
    prior=digest(last)
    step("Renewed",1,3500,7100,False,runner)
    step("Renewed",2,3500,7100,False)
    step("Renewed",1,3601,7100,False)
    step("Renewed",1,3500,7100,False,config="d"*64)
    step("Renewed",1,3500,7100)
    step("Running",2,3800,7100,False,previous=prior)
    step("Running",2,3800,7100)
    step("Running",3,4500,7100)
    step("Unknown",3,7200,7100)
    step("Renewed",3,7201,9500,False)
    step("Reconciled",3,7300,7100)
    step("Authorized",3,7400,10000)
    step("Running",4,7500,10000)
    step("Revoked",4,7600,10000)
    step("Running",5,7700,10000,False)
    step("Renewed",4,7700,11000,False)


def pools():
    stock=dict(owner="owner",domain="public",currency="CNY",region="cn-x",diskCategory="fast",
               reserved=[],workers={"a":5,"b":1},version=1,available=dict(ecs=40,cpu=200,GiB=500,diskGiB=10000,lb=10,snapshot=4),
               catalog=dict(small=dict(cpu=4,GiB=8,hourlyFen=15),large=dict(cpu=8,GiB=16,hourlyFen=46)),
               rates=dict(diskGiB=1,lb=1,snapshot=1,other=1))
    v=dict(aevp_profile=dict(owner="owner"),region="cn-x",zone="a",zone2="b",zone3="",worker_zone_count=1,
           replicas_per_zone=2,aevp_worker_peak={'a':3},vpc_cidr="10.0.0.0/16",system_disk_category="fast",control_plane_type="large",
           worker_instance_type="small",control_plane_count=3,mirror_enabled=True,mirror_instance_type="small",
           enable_jump_host=False,system_disk_size=120,mirror_data_disk_size=200,install_disk_size=100)
    target=dict(domain="public",diskTest=False,estimateFen=1)
    row=calculate(target,v,stock)
    assert row["demand"]["cpu"]==40 and row["monthlyFen"]-calculate(target,dict(v,control_plane_type="small"),stock)["monthlyFen"]==93*720
    assert row["workers"]=={"a":3} and row["demand"]["ecs"]==7
    assert row["monthlyFen"]==row["steadyFen"]+720*55
    smoke=calculate(dict(target,diskTest=True),v,stock)
    assert smoke["smokeGiB"]==60 and smoke["demand"]["diskGiB"]==row["demand"]["diskGiB"]+20
    rejected(lambda:calculate(dict(target,diskTest=True),dict(v,csi_nas_enabled=True),stock))
    nas=calculate(dict(target,diskTest=True),dict(v,csi_nas_enabled=True),
                  dict(stock,available=dict(stock["available"],nasGiB=20),rates=dict(stock["rates"],nasGiB=10)))
    assert nas["peakHourlyFen"]==261 and nas["demand"]["nasGiB"]==20
    stock.update(budgetFen=row["monthlyFen"])
    for bad in (dict(workers={"a":2}),dict(budgetFen=row["monthlyFen"]-1),
                dict(available=dict(stock["available"],diskGiB=row["demand"]["diskGiB"]-1))):
        rejected(lambda:check_limits(row,dict(stock,**bad),[]))
    for bad in (dict(region="x"),dict(control_plane_type="other"),dict(aevp_profile=dict(owner="other")),
                dict(zone="b",zone2="a")):
        rejected(lambda:check_limits(calculate(target,dict(v,**bad),stock),stock,[]))
    rejected(lambda:calculate(target,v,dict(stock,reserved=["10.0.0.0/24"])))
    rejected(lambda:check_limits(row,dict(stock,available=dict(stock["available"],cpu=35)),[]))
    with tempfile.TemporaryDirectory() as folder:
        root=Path(folder).resolve()
        original=dict(row,subject="alpha",account="project",authority="auditor",expires=int(time.time())+60,
                      budgetFen=row["monthlyFen"],seal="a"*64,sequence=1,captured=1,version=1)
        reserve(root,original,stock,True)
        sibling=dict(original,subject="beta",pool="second",network="10.3.0.0/16")
        rejected(lambda:reserve(root,sibling,stock,True))
        rejected(lambda:reserve(root,dict(original,authority="other",sequence=2),stock,True))
        independent=dict(sibling,account="elsewhere")
        rejected(lambda:reserve(root,dict(independent,network=original["network"]),stock,True))
        reserve(root,independent,stock,True)
    with tempfile.TemporaryDirectory() as folder:
        root=Path(folder).resolve()
        def claim(i):
            data=dict(row,subject=str(i),network=f"10.{i}.0.0/16",expires=int(time.time())+60,seal="a"*64,sequence=1,captured=1,version=1)
            try:
                reserve(root,data,stock,True)
            except ValueError:
                return 0
            reserve(root,data,stock,True)
            rejected(lambda:reserve(root,dict(data,expires=1),stock,False))
            rejected(lambda:reserve(root,data,dict(stock,budgetFen=999999),True))
            return 1
        with ThreadPoolExecutor(2) as workers:
            assert sum(workers.map(claim,[1,2]))==1


events()
pools()
for bad in (b"cluster_id: '{{ bad }}'",b"teardown_confirmed: true",b"cluster_id: one\ncluster_id: two"):
    rejected(lambda:checked_state(bad))
if len(sys.argv)>1:
    matrix(sys.argv[1])
print("PASS continuity, phase parity, admission and renewal")
