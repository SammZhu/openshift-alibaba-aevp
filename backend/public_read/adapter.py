"""One region, four inventory operations. No raw response or cloud IDs leave the EE."""
import hashlib
import json
import os
import stat
import ipaddress
import re
import sys
import time
from pathlib import Path

REGION = "cn-wulanchabu"
SERVICES = {
    "ECS": ("ecs", "2014-05-26", "DescribeInstances", "Instances", "Instance", "InstanceId"),
    "VPC": ("vpc", "2016-04-28", "DescribeVpcs", "Vpcs", "Vpc", "VpcId"),
    "VSwitch": ("vpc", "2016-04-28", "DescribeVSwitches", "VSwitches", "VSwitch", "VSwitchId"),
    "SLB": ("slb", "2014-05-15", "DescribeLoadBalancers", "LoadBalancers", "LoadBalancer", "LoadBalancerId"),
}


def credential(req):
    if req["mode"] == "fixture":
        return dict(owner="demo", arn="demo-read", expires=int(time.time())+(-1 if req["scenario"]=="expired" else 3600))
    if req["mode"] != "live" or os.getenv("WLC_READ_ENABLED") != "yes":
        raise ValueError
    slot = req["slot"]
    ak = req.get("auth","sts") == "ak"
    path = Path({"primary":"/run/secrets/wlc-sts.json","standby":"/run/secrets/wlc-standby.json"}[slot])
    if ak:
        if os.getenv("WLC_AK_ENABLED") != "yes":
            raise ValueError
        path = Path({"primary":"/run/secrets/wlc-ak.json","standby":"/run/secrets/wlc-ak-standby.json"}[slot])
    if ak and os.getenv("WLC_BAO") == "yes":
        import runpy
        data = runpy.run_path(str(Path(__file__).with_name("sealed.py")))["from_broker"](req)
    elif "ref" in req:
        raise ValueError
    else:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise ValueError
            data = json.loads(stream.read(16384))
    if data["version"] != req["version"] or data["region"] != REGION:
        raise ValueError
    if ak:
        if set(data) != {"id","secret","version","region","expires"} or type(data["expires"]) is not int:
            raise ValueError
        owner, arn = os.environ["WLC_AK_OWNER"], os.environ["WLC_AK_ARN"]
        if not arn.startswith(f"acs:ram::{owner}:user/"):
            raise ValueError
        if not all(isinstance(data[k],str) and data[k].strip() for k in ("id","secret")):
            raise ValueError
        return dict(data, owner=owner, arn=arn)
    if not all(isinstance(data[k], str) and data[k].strip() for k in ("id","secret","sts")):
        raise ValueError
    return dict(data, owner=os.environ["WLC_OWNER"], arn=os.environ["WLC_ARN"])


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest() if value else ""


def detail(kind, row, rid):
    net = row.get("VpcAttributes") or row
    zone = row.get("ZoneId") or row.get("MasterZoneId") or ""
    cidr = row.get("CidrBlock","")
    if cidr:
        cidr=str(ipaddress.ip_network(cidr))
    status = row.get("Status") or row.get("LoadBalancerStatus") or ""
    return dict(id=digest(rid), vpc=digest(net.get("VpcId","")) if kind!="VPC" else "",
                switch=digest(net.get("VSwitchId","")) if kind in ("ECS","SLB") else "",
                zone=zone if re.fullmatch(r"cn-wulanchabu-[a-z0-9]+",zone) else "",
                cidr=cidr, state=status if status.lower() in ("running","stopped","available","active","inactive","pending","starting","stopping","creating") else "")


def sample(kind,key,i):
    switch=i%6
    vpc=switch%2
    row={key:f"sample-{kind}-{i}", "VpcId":f"sample-VPC-{vpc}", "Status":"Available"}
    if kind=="VPC":
        row["CidrBlock"]=f"10.{vpc}.0.0/16"
    else:
        row["ZoneId"]="cn-wulanchabu-"+"abc"[switch//2]
        if kind=="VSwitch":
            row["CidrBlock"]=f"10.{vpc}.{switch+1}.0/24"
        else:
            row["VSwitchId"]=f"sample-VSwitch-{switch}"
            row["Status"]="Running" if kind=="ECS" else "Active"
    return row


def call(req, cred, kind, page=1):
    from alibabacloud_tea_openapi.client import Client
    from alibabacloud_tea_openapi.models import Config, Params, OpenApiRequest
    from darabonba.runtime import RuntimeOptions
    if time.time()+30 >= cred["expires"]:
        raise TimeoutError
    if kind == "STS":
        product, version, action, region = "sts","2015-04-01","GetCallerIdentity","cn-hangzhou"
        query = {}
    else:
        product,version,action,outer,inner,key = SERVICES[kind]
        region = REGION
        query = dict(RegionId=region, PageNumber=str(page), PageSize="10")
    params = Params(action=action,version=version,protocol="HTTPS",pathname="/",method="POST",
                    auth_type="AK",body_type="json",req_body_type="formData",style="RPC")
    request = OpenApiRequest(query=query)
    if req["mode"] == "fixture":
        scenario = req["scenario"]
        if kind == "STS":
            return dict(AccountId="demo",Arn="other" if scenario=="wrong" else "demo-read")
        if kind=="VPC" and scenario=="denied":
            raise PermissionError
        total = {"ECS":13 if scenario=="delta" else 12,"VPC":2,"VSwitch":6,"SLB":3}[kind]
        if scenario=="broken" and page==2:
            return {}
        return {"TotalCount":total,outer:{inner:[sample(kind,key,i) for i in range((page-1)*10,min(page*10,total))]}}
    if req["mode"]!="live" or os.getenv("WLC_READ_ENABLED")!="yes" or os.getenv("DEBUG"):
        raise ValueError
    config=Config(endpoint=f"{product}.{region}.aliyuncs.com",region_id=region,
                  access_key_id=cred["id"],access_key_secret=cred["secret"],security_token=cred.get("sts"),
                  signature_algorithm="ACS3-HMAC-SHA256")
    try:
        result=Client(config).call_api(params, request, RuntimeOptions(read_timeout=5000,connect_timeout=3000,autoretry=False))
    except Exception as exc:
        if str(getattr(exc,"status_code",""))=="403":
            raise PermissionError from None
        raise
    if result["statusCode"]!=200:
        raise ValueError
    return result["body"]


def inspect(req, phase):
    result=dict(mode=req["mode"], auth=req.get("auth","sts"), version=req["version"], status="failed", checks={}, items={})
    try:
        cred=credential(req)
        result["expires"]=cred["expires"]
        identity=call(req,cred,"STS")
        if not cred["owner"] or not cred["arn"] or (identity["AccountId"],identity["Arn"])!=(cred["owner"],cred["arn"]):
            return dict(result,status="mismatch")
        result["checks"]["STS"]="ok"
        if phase=="identity":
            return dict(result,status="matched")
        result["details"]={}
        for kind,(_,_,_,outer,inner,key) in SERVICES.items():
            ids=set()
            details=[]
            total=None
            try:
                for page in range(1,51):
                    if time.time()+30 >= cred["expires"]:
                        return dict(result,status="expired")
                    body=call(req,cred,kind,page)
                    count=body["TotalCount"]
                    rows=body[outer][inner]
                    if type(count)!=int or count<0 or total not in (None,count) or not isinstance(rows,list):
                        raise ValueError
                    total=count
                    for item in rows:
                        rid=item[key]
                        if not isinstance(rid,str) or not rid or rid in ids:
                            raise ValueError
                        ids.add(rid)
                        details.append(detail(kind,item,rid))
                    if len(ids)>count or (not rows and count):
                        raise ValueError
                    if req["op"]=="check" or len(ids)==count:
                        break
                else:
                    raise ValueError
                result["checks"][kind]="ok"
                if req["op"]=="sync":
                    result["details"][kind]=details
                    result["items"][kind]=sorted(hashlib.sha256(v.encode()).hexdigest() for v in ids)
            except PermissionError:
                result["checks"][kind]="denied"
        if "denied" in result["checks"].values():
            return dict(result,status="denied",items={})
        return dict(result,status="ok")
    except TimeoutError:
        return dict(result,status="expired",items={})
    except Exception:
        return dict(result,items={})


if __name__=="__main__":
    job=Path(os.environ["READ_JOB"])
    result=inspect(json.loads((job/"input").read_text()),sys.argv[1])
    (job/"result").write_text(json.dumps(result))
    print(result["status"])
