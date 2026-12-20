"""Site pricing and reservations on one trusted, shared admission host."""
from contextlib import closing
from ipaddress import IPv4Network
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import time

from cryptography.hazmat.primitives.serialization import load_pem_private_key,load_pem_public_key
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from field import verify,verify_deployment
from onsite import read,store
from delivery import require,regular
from probe import private
from receipts import check_signature,digest,encode,signed
from task_graph import compile_nodes


def amount(value,minimum=0):
    require(type(value) is int and minimum<=value<=10**12)
    return value


def calculate(target,v,stock):
    require(stock["currency"]=="CNY" and stock["owner"]==v["aevp_profile"]["owner"]
            and stock["region"]==v["region"] and stock["domain"]==target["domain"]
            and stock["diskCategory"]==v["system_disk_category"])
    zones=list(dict.fromkeys(v[k] for k in ("zone","zone2","zone3") if v[k]))
    workers={k:v["replicas_per_zone"] for k in zones[:v["worker_zone_count"]]}
    require(len(workers)==v["worker_zone_count"] and set(zones)<=stock["workers"].keys())
    workers[zones[0]]+=1
    require(workers==v["aevp_worker_peak"])
    networks=stock["reserved"]
    require(type(networks) is list and not any(IPv4Network(v["vpc_cidr"]).overlaps(IPv4Network(x)) for x in networks))
    roles=[(v["control_plane_type"],v["control_plane_count"]),(v["worker_instance_type"],sum(workers.values())-1)]
    if v["mirror_enabled"]:
        roles.append((v["mirror_instance_type"] or v["mirror_instance_type_fresh"],1))
    if v["enable_jump_host"]:
        roles.append((v["jump_host_type"],1))
    hosts=cpu=memory=cost=0
    for name,count in roles:
        sku=stock["catalog"][name]
        hosts+=count
        cpu+=count*amount(sku["cpu"],1)
        memory+=count*amount(sku["GiB"],1)
        cost+=count*amount(sku["hourlyFen"],1)
    from pilot_capacity import footprint
    sizing=footprint(len(workers),v["replicas_per_zone"],v["system_disk_size"],v["install_disk_size"],
                     v["mirror_data_disk_size"],v["enable_jump_host"],target["diskTest"],v.get("csi_nas_enabled",False))
    require(v["mirror_enabled"] and v.get("worker_system_disk_size",40)==40 and list(workers.values())==sizing["workers"])
    if "footprint" in target:
        require(target["footprint"]==sizing and hosts+1==sizing["ecs"])
    smoke=int(target["diskTest"])
    worker=stock["catalog"][v["worker_instance_type"]]
    disk=sizing["base"]
    # Scale-down precedes CSI tests. Require headroom by resource, price by concurrent phase.
    scale=sizing["scale"]
    claims=sizing["claims"]
    nas=sizing["nasGiB"]
    demand=dict(ecs=hosts+1,cpu=cpu+worker["cpu"],GiB=memory+worker["GiB"],
                diskGiB=disk+max(scale,claims),lb=2,snapshot=1+smoke)
    rates=stock["rates"]
    if nas:
        require(amount(stock["available"]["nasGiB"])>=nas)
    demand.update(nasGiB=nas)
    cost+=disk*amount(rates["diskGiB"],1)+2*amount(rates["lb"],1)+amount(rates["snapshot"],1)+amount(rates["other"])
    scale_cost=worker["hourlyFen"]+scale*rates["diskGiB"]
    smoke_cost=claims*rates["diskGiB"]+smoke*rates["snapshot"]+(nas*amount(rates["nasGiB"],1) if nas else 0)
    peak=max(scale_cost,smoke_cost)
    monthly=amount((cost+peak)*720,1)
    return dict(domain=target["domain"],shared=target.get("hubMode")!="isolated",pool=digest([target["domain"],stock["owner"],stock["region"]]),workers=workers,demand=demand,
                steadyFen=cost*720,peakHourlyFen=peak,smokeGiB=claims,network=v["vpc_cidr"],monthlyFen=monthly,estimateFen=amount(target["estimateFen"],1))


def check_limits(row,stock,others):
    require(all(not IPv4Network(r["network"]).overlaps(IPv4Network(row["network"])) for r in others))
    all_rows=[row,*others]
    for field,limit in (("workers","workers"),("demand","available")):
        for k in set().union(*(r[field] for r in all_rows)):
            require(sum(r[field].get(k,0) for r in all_rows)<=amount(stock[limit].get(k,0)))
    require(sum(r["monthlyFen"] for r in all_rows)<=amount(stock["budgetFen"],1))


def ledger(folder,readonly=False):
    root=Path(folder)
    require(root.is_absolute() and root.resolve(strict=True)==root and root.is_dir()
            and root.stat().st_uid==os.getuid() and root.stat().st_mode & 0o777==0o700)
    db=root/"field.sqlite"
    if db.exists() or db.is_symlink():
        require(db.is_file() and not db.is_symlink() and db.stat().st_nlink==1)
    if readonly:
        return sqlite3.connect(db.as_uri()+"?mode=ro",uri=True,timeout=10)
    conn=sqlite3.connect(db,timeout=10)
    conn.execute("BEGIN IMMEDIATE")
    conn.execute("CREATE TABLE IF NOT EXISTS holds(subject TEXT PRIMARY KEY,pool TEXT,rowdata TEXT,released TEXT)")
    conn.execute("CREATE TABLE IF NOT EXISTS epochs(pool TEXT PRIMARY KEY,version INTEGER,hash TEXT)")
    conn.execute("CREATE TABLE IF NOT EXISTS job_bindings(subject TEXT PRIMARY KEY,ordinal INTEGER,capacity TEXT,approval TEXT)")
    conn.execute("CREATE TABLE IF NOT EXISTS leases(subject TEXT PRIMARY KEY,ordinal INTEGER,grant_id TEXT,workspace TEXT)")
    conn.execute("CREATE TABLE IF NOT EXISTS checkpoints(subject TEXT,ordinal INTEGER,packet TEXT,PRIMARY KEY(subject,ordinal))")
    return conn


def reserve(folder,row,stock,write):
    pool=row["pool"]
    version=amount(stock["version"],1)
    feed=digest(stock)
    with closing(ledger(folder)) as db,db:
        old=db.execute("SELECT version,hash FROM epochs WHERE pool=?",(pool,)).fetchone()
        require((write and (not old or version>old[0])) or (version,feed)==old)
        saved=db.execute("SELECT rowdata,released FROM holds WHERE subject=?",(row["subject"],)).fetchone()
        if saved:
            prior=json.loads(saved[0])
            require(not saved[1] and prior.get("authority")==row.get("authority") and prior["pool"]==pool and prior["seal"]==row["seal"] and
                    (prior==row or (write and row["sequence"]>=prior["sequence"] and row["captured"]>=prior["captured"]
                     and (row["sequence"]>prior["sequence"] or version>prior["version"]))))
        else:
            require(write)
        others=[json.loads(x) for x, in db.execute("SELECT rowdata FROM holds WHERE pool=? AND subject<>? AND released IS NULL",
                                                     (pool,row["subject"]))]
        # Network scope spans cloud accounts and regions. The project cap spans its resource pools.
        active=[json.loads(x) for x, in db.execute("SELECT rowdata FROM holds WHERE subject<>? AND released IS NULL",
                                                   (row["subject"],))]
        for sibling in active:
            if row["shared"] or sibling.get("shared",True) or row["domain"]==sibling["domain"]:
                require(not IPv4Network(row["network"]).overlaps(IPv4Network(sibling["network"])))
        if "account" in row:
            require(all("account" in r for r in active))
            project=[r for r in active if r["account"]==row["account"]]+[row]
            require(sum(r["monthlyFen"] for r in project)<=min(r["budgetFen"] for r in project))
        check_limits(row,stock,others)
        require(time.time()<row["expires"])
        if write:
            db.execute("INSERT OR REPLACE INTO epochs VALUES(?,?,?)",(pool,version,feed))
            db.execute("INSERT OR REPLACE INTO holds VALUES(?,?,?,NULL)",(row["subject"],pool,encode(row).decode()))


def check_release(args,scope,event,packet,previous,ack,fresh):
    body=packet["body"]
    for i,role in ((8,"approval"),(9,"signature")):
        check_signature(load_pem_public_key(regular(args[i],4096)),dict(body=body,signature=packet[role]))
    require(set(packet)=={"body","approval","signature"} and event["state"] in ("Abandoned","Completed","Revoked") and body["format"]=="aevp-usage/v1"
            and body["event"]==args[-1] and digest(scope)==digest(body["scope"]) and body["released"] is True
            and re.fullmatch("[a-f0-9]{64}",body["previous"]) and re.fullmatch("[a-f0-9]{64}",body["evidence"])
            and event["issued"]<=amount(body["captured"])<=time.time() and (not fresh or time.time()<body["captured"]+900)
            and len(body["demand"])==6 and 1<=len(body["workers"])<=3 and amount(body["sequence"])>1
            and all(amount(n)==0 for n in body["demand"]+body["workers"]+[body["monthlyFen"]]))
    prior=read(previous)
    old=check_signature(load_pem_public_key(regular(args[9],4096)),prior)
    require(old["format"]=="aevp-usage/v1" and old["released"] is False and digest(old["scope"])==digest(scope)
            and old["event"]==args[-1] and digest(prior)==body["previous"] and old["sequence"]+1==body["sequence"] and old["captured"]<=body["captured"])
    subject=digest(scope)
    require(check_signature(load_pem_public_key(regular(args[1],4096)),read(ack))==
            dict(format="aevp-release-ack/v1",subject=subject,event=args[-1],release=digest(packet),sequence=body["sequence"]))
    require(len(old["workers"])==len(body["workers"]) and len(old["demand"])==6 and
            all(amount(n)>=0 for n in old["demand"]+old["workers"]+[old["monthlyFen"]])
            and event["issued"]<=old["captured"])


def release(args,scope,event,folder,path,previous,ack,current):
    packet=read(path)
    check_release(args,scope,event,packet,previous,ack,True)
    subject=digest(scope)
    body=packet["body"]
    with closing(ledger(folder)) as db,db:
        require(private(current).decode().strip()==args[-1] and not db.execute(
            "SELECT 1 FROM leases WHERE subject=? UNION ALL SELECT 1 FROM job_bindings WHERE subject=?",
            (subject,subject)).fetchone())
        held,done=db.execute("SELECT rowdata,released FROM holds WHERE subject=?",(subject,)).fetchone()
        require(len(body["workers"])==len(json.loads(held)["workers"]) and done in (None,digest(packet)))
        if not done:
            db.execute("UPDATE holds SET released=? WHERE subject=?",(digest(packet),subject))
    return dict(released=True,verdict="NOT_TESTED")


def run(args,mode,seal,expiry,current,authority,snapshot,folder,approval,key,expected,release_file,previous="",ack=""):
    scope,v,event=verify(*args)
    require(private(current).decode().strip()==args[-1])
    if mode=="release-hold":
        return release(args,scope,event,folder,release_file,previous,ack,current)
    receipt=verify_deployment(*args[:5],return_receipt=True)
    require(digest(receipt)==scope["receipt"])
    target,=[t for t in receipt["handoff"] if t["name"]==scope["name"]]
    auditor=load_pem_public_key(regular(authority,4096))
    reviewer=load_pem_public_key(regular(args[8],4096))
    require(isinstance(auditor,Ed25519PublicKey) and all(auditor!=load_pem_public_key(regular(args[i],4096)) for i in (1,8,9)))
    quote=check_signature(auditor,read(snapshot,1048576))
    require(quote["format"]=="aevp-capacity/v1" and quote["subject"]==digest(scope)
            and quote["grant"]==args[-1] and quote["config"]==args[7] and event["state"] in ("Authorized","Renewed","Running")
            and event["issued"]<=amount(quote["captured"])<=time.time()<amount(quote["expires"])<=quote["captured"]+900)
    stock=quote["stock"]
    require(target["hubMode"] in ("isolated","shared") and "footprint" in target)
    row=calculate(target,v,stock)
    row.update(authority=digest(auditor.public_bytes_raw().hex()),account=scope["account"],budgetFen=amount(target["budgetFen"],1))
    require(row["monthlyFen"]<=row["budgetFen"])
    check_limits(row,stock,[])
    row.update(subject=digest(scope),config=args[7],grant=args[-1],seal=seal,tasks=digest(compile_nodes(target)),
               version=amount(stock["version"],1),snapshot=digest(quote),sequence=event["sequence"],
               captured=quote["captured"],expires=min(int(expiry),event["expires"],quote["expires"]))
    require(time.time()<row["expires"] and private(current).decode().strip()==args[-1])
    result=dict(capacity=digest(row),monthlyFen=row["monthlyFen"],estimateFen=row["estimateFen"],
                deltaFen=row["monthlyFen"]-row["estimateFen"],expires=row["expires"],tasks=row["tasks"],
                demand=row["demand"],version=row["version"],verdict="NOT_TESTED")
    result.update({k:row[k] for k in ("steadyFen","peakHourlyFen","smokeGiB")})
    if mode=="price":
        return result
    body=dict(action="reserve/v1",capacity=digest(row),expires=row["expires"])
    if mode=="approve-capacity":
        require(expected==digest(row))
        packet=signed(load_pem_private_key(private(key),None),body)
        check_signature(reviewer,packet)
        store(approval,packet)
    else:
        require(check_signature(reviewer,read(approval))==body and mode in ("reserve","check","review"))
        if mode!="review":
            reserve(folder,row,stock,mode=="reserve")
    return result


if __name__=="__main__":
    try:
        print(json.dumps(run(sys.argv[1:13],*sys.argv[13:])))
    except Exception:
        sys.exit("Field quote, independent approval, budget or hold rejected")
