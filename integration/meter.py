"""Read-only field metering. Gateway by default, native SDK only with local operator inputs."""
from datetime import datetime,timezone
from decimal import Decimal
import http.client
import json
import os
from pathlib import Path
import re
import ssl
import sys
import time
from urllib.parse import urlencode,urlsplit

from field import verify
from delivery import regular,require
from probe import private
from receipts import digest,encode
from src.evidence import unique


def reader(origin,ca,token):
    url=urlsplit(origin)
    require(url.scheme=="https" and re.fullmatch(r"[a-zA-Z0-9.-]+(:[0-9]+)?",url.netloc)
            and url.path in ("","/") and not url.query and not url.fragment)
    context=ssl.create_default_context(cadata=regular(ca,1048576).decode())
    bearer=private(token).decode().strip()
    require(re.fullmatch("[A-Za-z0-9._~-]{16,4096}",bearer))

    def fetch(path):
        client=http.client.HTTPSConnection(url.hostname,url.port,context=context,timeout=6)
        try:
            client.request("GET",path,headers={"Authorization":"Bearer "+bearer,"Accept":"application/json"})
            reply=client.getresponse()
            require(reply.status==200 and reply.headers.get_content_type()=="application/json")
            data=reply.read(1048577)
            require(len(data)<=1048576)
            return json.loads(data,object_pairs_hook=unique)
        finally:
            client.close()
    return fetch


def collect(fetch,scope,values,event):
    domain=scope["domain"]
    profile=values["aevp_profile"]
    subject=digest(scope)
    selector=dict(subject=subject,account=scope["account"],region=values["region"],cluster=scope["name"],
                  domain=domain,owner=profile["owner"])
    if domain=="apsara":
        selector.update(organization=profile["organization"],group=profile["group"])
    pages=[]
    snapshot=None
    now=int(time.time())
    cycle=datetime.fromtimestamp(now,timezone.utc).strftime("%Y-%m")

    def rows(kind):
        nonlocal snapshot
        seen=set()
        cursor=""
        count=0
        total=None
        while True:
            require(cursor not in seen and len(seen)<64)
            seen.add(cursor)
            query=dict(selector,cycle=cycle,cursor=cursor)
            if snapshot:
                query["snapshot"]=snapshot[0]
            page=fetch("/v1/"+domain+"/"+kind+"?"+urlencode(query))
            require(page["selector"]==selector and page["cycle"]==cycle and page["currency"]=="CNY")
            stamp=(page["snapshot"],page["captured"])
            require(re.fullmatch("[A-Za-z0-9_-]{1,96}",stamp[0]) and type(stamp[1]) is int
                    and event["issued"]<=stamp[1]<=now and now-stamp[1]<900)
            snapshot=snapshot or stamp
            require(snapshot==stamp and page["complete"] is True)
            pages.append(digest(page))
            if total is None:
                total=page["total"]
            require(type(page["total"]) is int and 0<=page["total"]==total<=50000 and type(page["items"]) is list)
            for row in page["items"]:
                require(row["subject"]==subject and row["owner"]==selector["owner"]
                        and re.fullmatch("[A-Za-z0-9_-]{1,128}",row["id"]))
                count+=1
                require(count<=total)
                yield row
            cursor=page["next"]
            if cursor is None:
                require(count==total)
                return
            require(re.fullmatch("[A-Za-z0-9_-]{1,160}",cursor))

    demand=[0]*6
    zones=[values[k] for k in ("zone","zone2","zone3")][:values["worker_zone_count"]]
    workers=[0]*len(zones)
    objects=set()
    for row in rows("resources"):
        require(row["id"] not in objects)
        objects.add(row["id"])
        kind=row["kind"]
        if kind=="ecs":
            require(row["role"] in ("master","worker","mirror","jump"))
            demand[0]+=1
            for index,key in ((1,"cpu"),(2,"memoryGiB")):
                require(type(row[key]) is int and row[key]>0)
                demand[index]+=row[key]
            if row["role"]=="worker":
                workers[zones.index(row["zone"])]+=1
        elif kind=="disk":
            require(type(row["sizeGiB"]) is int and row["sizeGiB"]>0)
            demand[3]+=row["sizeGiB"]
        else:
            demand[{"loadbalancer":4,"snapshot":5}[kind]]+=1
    charges={}
    for row in rows("charges"):
        ident=row["id"]
        require(ident in objects and ident not in charges)
        if domain=="public":
            require(re.fullmatch(r"[0-9]{1,10}\.\d{2}",row["amountCNY"]))
            amount=int(Decimal(row["amountCNY"])*100)
        else:
            amount=row["amountFen"]
        require(type(amount) is int and amount>=0)
        charges[ident]=amount
    require(objects==charges.keys() and sum(charges.values())<=10**12 and max(demand)<=10**9)
    return dict(captured=snapshot[1],demand=demand,workers=workers,monthlyFen=sum(charges.values()),
                evidence=digest(pages),meter=dict(domain=domain,cycle=cycle,resources=len(objects),pages=len(pages)))


if __name__=="__main__":
    try:
        args=sys.argv[1:13]
        scope,values,event=verify(*args)
        output=Path(sys.argv[-1])
        require(output.is_absolute() and output.parent.resolve(strict=True)==output.parent)
        if len(sys.argv)==18 and sys.argv[13]=="native":
            from cloud_rpc import read_native
            report=read_native(scope,values,event,args,*sys.argv[-4:-1])
        else:
            require(len(sys.argv)==17)
            report=collect(reader(*sys.argv[-4:-1]),scope,values,event)
        with os.fdopen(os.open(output,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),"wb") as stream:
            stream.write(encode(report))
        print(digest([args[-1],report]))
    except Exception:
        sys.exit("Usage collection rejected")
