"""Closed-set resource verification. The site auditor independently attests the asset boundary."""
from datetime import datetime, timezone
from decimal import Decimal
import json
import os
import re
import time

from cryptography.hazmat.primitives.serialization import load_pem_public_key
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from meter import collect, private, regular, require, digest, unique
from receipts import check_signature

# Action, request filter, response collection, primary key
KINDS={
    "ecs":("DescribeInstances","InstanceIds","Instances","Instance"),
    "disk":("DescribeDisks","DiskIds","Disks","Disk"),
    "snapshot":("DescribeSnapshots","SnapshotIds","Snapshots","Snapshot"),
    "loadbalancer":("DescribeLoadBalancers","LoadBalancerId","LoadBalancers","LoadBalancer")
}


def rpc(credentials, region, profile, action, query, service=None):
    from alibabacloud_tea_openapi.client import Client
    from alibabacloud_tea_openapi.models import Config, Params, OpenApiRequest
    from darabonba.runtime import RuntimeOptions
    require(action in [v[0] for v in KINDS.values()]+["DescribeInstanceBill","GetCallerIdentity","ListTagResources"])
    product,version=("SLB","2014-05-15") if action=="DescribeLoadBalancers" else ("ECS","2014-05-26")
    if action=="ListTagResources":
        require(service in ("SLB","ECS"))
        if service=="SLB":
            product,version="SLB","2014-05-15"
    headers={}
    if "organization" in profile:
        require(action not in ("DescribeInstanceBill","GetCallerIdentity"))
        endpoint=profile["endpoints"][product]
        headers={"x-acs-organizationid":profile["organization"],"x-acs-resourcegroupid":profile["group"],
                 "x-acs-regionid":region,"x-acs-caller-sdk-source":"apsara-rpc"}
    elif action=="GetCallerIdentity":
        endpoint,region,version="sts.cn-hangzhou.aliyuncs.com","cn-hangzhou","2015-04-01"
    elif action=="DescribeInstanceBill":
        endpoint,region,version="business.aliyuncs.com","cn-hangzhou","2017-12-14"
    else:
        require(re.fullmatch("cn-[a-z0-9-]+",region))
        endpoint=f"{product.lower()}.{region}.aliyuncs.com"
    config=Config(endpoint=endpoint,region_id=region,access_key_id=credentials["id"],
                  access_key_secret=credentials["secret"],security_token=credentials["sts"],
                  signature_algorithm="v2" if headers else "ACS3-HMAC-SHA256")
    params=Params(action=action,version=version,protocol="HTTPS",pathname="/",method="POST",
                  auth_type="AK",body_type="json",req_body_type="formData",style="RPC")
    request=OpenApiRequest(headers=headers,query=query)
    require(os.environ.get("DEBUG","").lower()!="sdk")
    ca=credentials.get("ca")
    if ca:
        regular(ca,1048576)
    result=Client(config).call_api(params,request,RuntimeOptions(read_timeout=8000,connect_timeout=4000,ca=ca))
    require(result["statusCode"]==200)
    return result["body"]


def native(scope, values, event, anchor, proof, credentials, call=rpc):
    now=int(time.time())
    profile=values["aevp_profile"]
    region=values["region"]
    domain=scope["domain"]
    public=domain=="public"
    subject=digest(scope)
    cycle=datetime.fromtimestamp(now,timezone.utc).strftime("%Y-%m")
    owner=profile["owner"]
    require(type(credentials["expires"]) is int and type(proof["captured"]) is int)
    require(public==("organization" not in profile) and credentials["profile"]==profile
            and credentials["region"]==region and credentials["subject"]==subject
            and all(type(credentials[k]) is str and credentials[k] for k in ("id","secret","sts")))
    require(proof["subject"]==subject and proof["anchor"]==anchor and proof["config"]==event["config"]
            and proof["complete"] is True and proof["cycle"]==cycle and proof["currency"]=="CNY"
            and event["issued"]<=proof["captured"]<=now and now-proof["captured"]<900)
    require(type(proof["assets"]) is list and 1<=len(proof["assets"])<=60)
    resources=[]
    fees=[]
    hashes=[digest(proof)]
    seen=set()

    def read(action, **query):
        require(time.time()<credentials["expires"] and time.time()-proof["captured"]<900)
        result=call(credentials,region,profile,action,query)
        hashes.append(digest(result))
        return result

    for asset in proof["assets"]:
        ident,kind=asset["id"],asset["kind"]
        require(re.fullmatch("[A-Za-z0-9_-]{1,128}",ident) and ident not in seen)
        seen.add(ident)
        action,param,group,key=KINDS[kind]
        result=read(action,RegionId=region,**{param:ident if kind=="loadbalancer" else json.dumps([ident])})
        require(type(result["TotalCount"]) is int and result["TotalCount"]==1 and not result.get("NextToken"))
        item,=result[group][key]
        require(item[key+"Id"]==ident and item.get("RegionId",region)==region)
        if not public:
            require(item.get("ResourceGroupId",profile["group"])==profile["group"])
        ids=dict(id=ident,subject=subject,owner=owner)
        row=dict(ids,kind=kind)
        if kind=="ecs":
            require(type(item["Memory"]) is int and item["Memory"]%1024==0)
            row.update(cpu=item["Cpu"],memoryGiB=item["Memory"]//1024,zone=item["ZoneId"],role=asset["role"])
        elif kind=="disk":
            row.update(sizeGiB=item["Size"])
        resources.append(row)
        if public:
            bill=read("DescribeInstanceBill",BillingCycle=cycle,InstanceID=ident,IsHideZeroCharge="false",MaxResults="20")
            data=bill["Data"]
            require(bill["Code"]=="Success" and bill["Success"] is True and data["AccountID"]==owner
                    and data["BillingCycle"]==cycle and type(data["TotalCount"]) is int and data["TotalCount"]==1 and not data.get("NextToken"))
            line,=data["Items"]
            require(line["BillAccountID"]==owner and line["InstanceID"]==ident and line["Currency"]=="CNY")
            amount=Decimal(str(line["PretaxAmount"]))
            require(amount.is_finite() and 0<=amount<=10**10 and amount==amount.quantize(Decimal(".01")))
            fees.append(dict(ids,amountCNY=format(amount,".2f")))
        else:
            fees.append(dict(ids,amountFen=asset["amountFen"]))
    require(time.time()-proof["captured"]<900 and time.time()<credentials["expires"])
    selector=dict(subject=subject,account=scope["account"],region=region,cluster=scope["name"],domain=domain,owner=owner)
    if not public:
        selector.update(organization=profile["organization"],group=profile["group"])

    def page(path):
        return dict(selector=selector,cycle=cycle,currency="CNY",snapshot=digest(hashes),captured=now,
                    complete=True,total=len(resources),items=resources if "/resources?" in path else fees,next=None)

    report=collect(page,scope,values,event)
    report["meter"].update(source="AlibabaSDK" if public else "ApsaraRPC",pages=len(hashes))
    return report


def protect_transport():
    """Install redirect refusal before the first SDK client in the dedicated collector process."""
    import darabonba.core as core
    from requests import Session

    class DirectSession(Session):
        def send(self,request,**kwargs):
            require(request.url.startswith("https://") and kwargs.get("verify"))
            kwargs["allow_redirects"]=False
            response=super().send(request,**kwargs)
            require(not 300<=response.status_code<400)
            return response

    require(not core.DaraCore._sessions and core.Session is Session)
    core.Session=DirectSession


def read_native(scope,values,event,args,manifest,trust,token):
    key=load_pem_public_key(regular(trust,4096))
    require(isinstance(key,Ed25519PublicKey) and all(key.public_bytes_raw()!=
            load_pem_public_key(regular(args[i],4096)).public_bytes_raw() for i in (1,8,9)))
    proof=check_signature(key,json.loads(regular(manifest,65536),object_pairs_hook=unique))
    protect_transport()
    return native(scope,values,event,args[-1],proof,json.loads(private(token),object_pairs_hook=unique))
