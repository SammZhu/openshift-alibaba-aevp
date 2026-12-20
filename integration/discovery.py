"""Grant-scoped read-only discovery. Candidates never authorize billing, cleanup or deployment."""
from datetime import datetime
import json
import os
from pathlib import Path
import re
import ssl
import sys
import time

from field import verify
from cloud_rpc import protect_transport,rpc
from delivery import require,regular
from probe import private
from receipts import digest,encode
from src.evidence import unique
from vault_broker import VaultBroker


class Identity:
    def __init__(self,scope,values,event,anchor,cfg):
        self.profile=values["aevp_profile"]
        self.region=values["region"]
        self.event,self.cfg,self.anchor=event,cfg,anchor
        self.subject=digest(scope)
        require((cfg["subject"],cfg["region"],cfg["profile"],cfg["grant"])==
                (self.subject,self.region,self.profile,anchor))
        self.public=scope["domain"]=="public"
        self.broker=None
        self.lease=None
        self.creds=None
        if cfg["provider"]=="VaultAliCloud":
            require(self.public and re.fullmatch("[a-zA-Z0-9_-]{1,64}",cfg["role"]))
            tls=ssl.create_default_context(cadata=regular(cfg["ca"],1048576).decode())
            private(cfg["client_key"])
            tls.load_cert_chain(cfg["client_cert"],cfg["client_key"])
            self.broker=VaultBroker(cfg["origin"],tls,scope["account"],dict(state="Active"),anchor,
                                    lambda:private(cfg["token"]).decode().strip())
        else:
            require(cfg["provider"]=="ProjectedSTS")

    def guard(self):
        require(self.event["state"] in ("Authorized","Renewed") and self.event["completed"]==0
                and self.event["expires"]>time.time() and private(self.cfg["current"]).decode().strip()==self.anchor)

    def close(self):
        if self.lease:
            self.broker.call("sys/leases/revoke",dict(lease_id=self.lease,sync=True))
            self.lease=None
        self.creds=None

    def get(self):
        self.guard()
        if self.broker:
            if self.lease:
                status=self.broker.call("sys/leases/lookup",dict(lease_id=self.lease))["data"]
                require(status["id"]==self.lease and type(status["ttl"]) is int and status["ttl"]>0)
                if status["ttl"]<=60 or self.creds["expires"]<=time.time()+60:
                    self.close()
            if not self.lease:
                self.guard()
                path="alicloud/creds/"+self.cfg["role"]
                result=self.broker.call(path)
                require(re.fullmatch(re.escape(path)+"/[a-zA-Z0-9_-]+",result["lease_id"]))
                self.lease=result["lease_id"]
                data=result["data"]
                expiry=datetime.fromisoformat(data["expiration"])
                require(expiry.tzinfo and type(result["lease_duration"]) is int)
                self.creds=dict(id=data["access_key"],secret=data["secret_key"],sts=data["security_token"],
                                expires=min(int(expiry.timestamp()),int(time.time())+result["lease_duration"]))
        else:
            self.creds=json.loads(private(self.cfg["file"]),object_pairs_hook=unique)
            require((self.creds["subject"],self.creds["region"],self.creds["profile"])==
                    (self.subject,self.region,self.profile))
        require(type(self.creds["expires"]) is int and time.time()+60<self.creds["expires"]
                and all(type(self.creds[k]) is str and self.creds[k] for k in ("id","secret","sts")))
        self.guard()
        return self.creds


def discover(identity,call=rpc):
    region,profile=identity.region,identity.profile
    started=int(time.time())
    pages=[]
    objects={}
    previous=None
    kinds=[("ECS","instance","ecs"),("ECS","disk","disk"),("ECS","snapshot","snapshot")]
    if identity.public or "SLB" in profile["endpoints"]:
        kinds.append(("SLB","instance","loadbalancer"))
    for service,resource,kind in kinds:
        cursor=""
        cursors=set()
        while True:
            require(cursor not in cursors and len(cursors)<64 and time.time()-started<600)
            cursors.add(cursor)
            credentials=identity.get()
            if identity.public and previous!=digest(credentials):
                who=call(credentials,region,profile,"GetCallerIdentity",{})
                require(who["AccountId"]==profile["owner"] and who["Arn"]==identity.cfg["arn"])
                previous=digest(credentials)
            query={"RegionId":region,"ResourceType":resource,"Tag.1.Key":"aevp-subject","Tag.1.Value":identity.subject}
            if cursor:
                query["NextToken"]=cursor
            identity.guard()
            page=call(credentials,region,profile,"ListTagResources",query,service)
            pages.append(digest(page))
            rows=page["TagResources"]["TagResource"]
            require(type(rows) is list)
            for row in rows:
                ident=row["ResourceId"]
                require(row["ResourceType"]==resource and row["TagKey"]=="aevp-subject"
                        and row["TagValue"]==identity.subject and re.fullmatch("[a-zA-Z0-9_-]{1,128}",ident)
                        and ident not in objects and len(objects)<10000)
                objects[ident]=kind
            cursor=page.get("NextToken")
            if not cursor:
                require(cursor in ("",None))
                break
            require(type(cursor) is str and len(cursor)<=2048)
    identity.guard()
    require(time.time()-started<600 and time.time()<credentials["expires"])
    return dict(format="aevp-discovery/v1",subject=identity.subject,config=identity.event["config"],anchor=identity.anchor,
                captured=started,queryDigest=digest(pages),coverage=[k for _,_,k in kinds],
                identity="STS" if identity.public else "ScopedRPC",complete=False,live=False,
                assets=[dict(id=i,kind=objects[i]) for i in sorted(objects)])


def run(args,config,output,expiry):
    scope,values,event=verify(*args)
    require(time.time()<int(expiry)<=event['expires'])
    event=dict(event,expires=int(expiry))
    cfg=json.loads(private(config),object_pairs_hook=unique)
    protect_transport()
    identity=Identity(scope,values,event,args[-1],cfg)
    try:
        report=discover(identity)
    finally:
        identity.close()
    identity.guard()
    path=Path(output)
    require(path.is_absolute() and path.parent.resolve(strict=True)==path.parent)
    with os.fdopen(os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),"wb") as stream:
        stream.write(encode(report))
    print(json.dumps(dict(digest=digest(report),candidates=len(report["assets"]),complete=False,live=False)))


if __name__=="__main__":
    try:
        run(sys.argv[1:13],*sys.argv[13:])
    except Exception:
        sys.exit("Discovery rejected")
