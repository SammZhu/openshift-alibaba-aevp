"""Exercise vendor request construction below the SDK signing boundary. No HTTP."""
from datetime import datetime,timezone
import sys
import time
from pathlib import Path
from unittest.mock import patch

root=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root/"integration"),str(root/"backend"),str(root)]
from cloud_rpc import native,rpc,digest
from handoff import validate_meter


def rejected(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("invalid scope or billing admitted")


def reply(credentials,region,profile,action,query):
    if action=="DescribeInstanceBill":
        return dict(Code="Success",Success=True,Data=dict(AccountID="1234",BillingCycle=cycle,TotalCount=1,
            Items=[dict(InstanceID=query["InstanceID"],Currency="CNY",BillAccountID="1234",PretaxAmount=1.15)]))
    if action=="DescribeInstances":
        return dict(TotalCount=1,Instances=dict(Instance=[dict(InstanceId="i",Cpu=4,Memory=8192,ZoneId="a")]))
    if action=="DescribeSnapshots":
        return dict(TotalCount=1,Snapshots=dict(Snapshot=[dict(SnapshotId="s")]))
    if action=="DescribeLoadBalancers":
        return dict(TotalCount=1,LoadBalancers=dict(LoadBalancer=[dict(LoadBalancerId="l")]))
    assert action=="DescribeDisks"
    return dict(TotalCount=1,Disks=dict(Disk=[dict(DiskId="d",Size=80)]))


now=int(time.time())
cycle=datetime.fromtimestamp(now,timezone.utc).strftime("%Y-%m")
for domain in ["public","apsara"]:
    profile=dict(owner="1234")
    if domain=="apsara":
        profile.update(organization="org",group="rg",endpoints=dict(ECS="ecs.example.net",SLB="slb.example.net"))
    scope=dict(account="north",domain=domain,name="lab")
    values=dict(aevp_profile=profile,region="cn-hangzhou",zone="a",zone2="b",zone3="c",worker_zone_count=1)
    creds=dict(profile=profile,region=values["region"],subject=digest(scope),id="test",secret="test",sts="test",expires=now+300)
    assets=[dict(id=k,kind=v,amountFen=115,role="worker") for k,v in zip("idsl",["ecs","disk","snapshot","loadbalancer"])]
    proof=dict(subject=digest(scope),config="cfg",anchor="anchor",captured=now,assets=assets,complete=True,cycle=cycle,currency="CNY")
    def run(signed=proof,identity=creds,call=reply):
        return native(scope,values,dict(config="cfg",issued=now-1),"anchor",signed,identity,call)
    result=run()
    assert result["monthlyFen"]==460 and result["demand"]==[1,4,8,80,1,1] and result["workers"]==[1]
    validate_meter(result["meter"],scope,now,result["demand"])
    for bad in [dict(anchor="old"),dict(assets=assets+assets),dict(complete=False),dict(captured=now-902),dict(subject="another")]:
        rejected(lambda:run(dict(proof,**bad)))
    rejected(lambda:run(identity=dict(creds,profile={})))
    rejected(lambda:run(call=lambda *a:dict(reply(*a),TotalCount=2)))
    if domain=="public":
        def unpaid(*a):
            row=reply(*a)
            if "Data" in row:
                row["Data"]["Items"]=[]
            return row
        rejected(lambda:run(call=unpaid))
    if "--sdk" in sys.argv:
        from darabonba.core import DaraCore
        class Captured(BaseException):
            pass
        with patch.object(DaraCore,"do_action",side_effect=Captured) as wire:
            actions=["DescribeInstances","DescribeDisks","DescribeSnapshots","DescribeLoadBalancers"]
            for action in actions+["ListTagResources"]+([] if domain=="apsara" else ["DescribeInstanceBill","GetCallerIdentity"]):
                try:
                    rpc(creds,values["region"],profile,action,{"InstanceID":"i"},"SLB" if action=="ListTagResources" else None)
                except Captured:
                    request=wire.call_args.args[0]
                    assert request.protocol.upper()=="HTTPS" and request.method=="POST"
                    if domain=="apsara":
                        assert request.headers["x-acs-organizationid"]=="org" and request.headers["x-acs-resourcegroupid"]=="rg"
                        assert request.query["Action"]==action and request.query["Signature"]
                    else:
                        assert request.headers["x-acs-action"]==action and request.headers["Authorization"]
                else:
                    raise AssertionError("missing intercepted SDK request")
if "--sdk" in sys.argv:
    from cloud_rpc import protect_transport
    from requests import Response
    protect_transport()
    response=Response()
    response.status_code=307
    response.headers["Location"]="https://elsewhere.invalid/"
    response._content=b"{}"
    with patch("requests.adapters.HTTPAdapter.send",return_value=response) as adapter:
        try:
            rpc(creds,values["region"],profile,"DescribeInstances",{"RegionId":values["region"]})
        except Exception:
            assert adapter.call_count==1
        else:
            raise AssertionError("followed redirect")
    response.status_code=200
    response.headers={"Content-Type":"application/json"}
    response._content=b'{"TotalCount":1}'
    with patch("requests.adapters.HTTPAdapter.send",return_value=response) as adapter:
        assert rpc(creds,values["region"],profile,"DescribeInstances",{"RegionId":values["region"]})=={"TotalCount":1}
        assert adapter.call_count==1
    from discovery import discover
    from types import SimpleNamespace
    import json
    def transport(request,**kwargs):
        assert request.url.startswith("https://") and kwargs["verify"]
        action=request.headers["x-acs-action"]
        if action=="GetCallerIdentity":
            payload={"AccountId":"1234","Arn":"actor"}
        else:
            assert action=="ListTagResources" and "Tag.1.Value=" in request.url
            payload={"TagResources":{"TagResource":[]},"NextToken":""}
        response._content=json.dumps(payload).encode()
        return response
    reader=SimpleNamespace(public=True,region="cn-hangzhou",profile=dict(owner="1234"),cfg=dict(arn="actor"),
                           get=lambda:creds,guard=lambda:None,subject="a"*64,event=dict(config="b"*64),anchor="c"*64)
    with patch("requests.adapters.HTTPAdapter.send",side_effect=transport) as adapter:
        report=discover(reader)
        assert report["assets"]==[] and not report["complete"] and adapter.call_count==5
print("PASS native inventory, authority, billing and read-only request checks")
