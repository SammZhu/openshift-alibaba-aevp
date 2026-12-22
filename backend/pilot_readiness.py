"""Rehearse the narrow RH Demo -> public cloud profile. No remote adapters or credentials."""
import hashlib
import json
import os
from pathlib import Path
import sys
import time

import releases as r
import media_journal as j

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT/"fixtures"


class Synthetic:
    def describe(self,slot):
        return dict(slot=slot,state="Active")


def calculate(inputs):
    import planning
    import deploy_plan
    r.fields(inputs,"version arch method budgetFen cpu memoryGiB freeGiB requiredGiB hours windowHours networks")
    for key in ("budgetFen","cpu","memoryGiB","freeGiB","requiredGiB","hours","windowHours"):
        r.check(type(inputs[key]) is int and 0<inputs[key]<2**40)
    networks = inputs["networks"]
    r.check(type(networks) is list and len(networks)<=32)
    for network in networks:
        r.check(isinstance(network,str) and str(planning.IPv4Network(network))==network)
    candidate = r.parse((FIX/"pilot-sources.json").read_bytes())
    lock = hashlib.sha256((FIX/"deployment-lock.json").read_bytes()).hexdigest()
    baseline = r.parse((FIX/"first-install.json").read_bytes())
    center = r.center()
    r.check(candidate["live"] is False and baseline["live"] is False and baseline["verdict"]=="NOT_TESTED"
            and center["lock"]==candidate["releaseLock"]==lock
            and candidate["projects"]["alibaba-openshift"]["commit"]==planning.SOURCE
            and r.parse((FIX/"delivery-index.json").read_bytes())["lock"]==lock)
    target = dict(deploy_plan.capabilities()["defaults"][0],name="public-lab",region="cn-wulanchabu",
                  version=inputs["version"],targetArch=inputs["arch"],executor="Local",method=inputs["method"],
                  network="jump",zone=2,rep=1,disk=True,nas=False,verify=1)
    plan = deploy_plan.compile_plan(dict(hubMode="isolated",clusters=[target]))
    stock = r.parse((FIX/"inventory.json").read_bytes())
    stock["pools"]["public/cn-wulanchabu"]["reserved"].extend(networks)
    result = planning.calculate(plan,stock,Synthetic())
    item, = result["targets"]
    checks = dict(QuotaOrNetwork=not result["blocked"],Budget=result["monthlyFen"]<=inputs["budgetFen"],
                  Window=inputs["windowHours"]>inputs["hours"],Space=inputs["freeGiB"]>=inputs["requiredGiB"],
                  DemoSizing=inputs["cpu"]>=4 and inputs["memoryGiB"]>=16,
                  Version=center["matrix"][inputs["version"]]["state"]=="Active")
    return dict(version=inputs["version"],arch=inputs["arch"],method=inputs["method"],
                catalog=center["revision"],lock=lock,sources=r.digest(candidate),baseline=r.digest(baseline),
                input=r.digest(inputs),monthlyFen=result["monthlyFen"],demand=item["demand"],
                blockers=[k for k,v in checks.items() if not v],live=False,verdict="NOT_TESTED")


def view(row):
    r.check(type(row["checked"]) is int and 0<=time.time()-row["checked"]<=86400
            and row["result"]==calculate(row["profile"]))
    return {k:row["result"][k] for k in ("arch","method","version","blockers","demand","monthlyFen")}


if __name__=="__main__":
    tenant,output = sys.argv[1:]
    profile = r.parse(sys.stdin.buffer.read())
    result = calculate(profile)
    r.check(tenant in ("north","south") and not os.path.lexists(output))
    j.store(Path(output),dict(format="aevp-pilot/v1",tenant=tenant,checked=int(time.time()),
                             profile=profile,result=result))
    print(json.dumps(result))
