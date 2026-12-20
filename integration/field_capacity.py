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
    zones=[v[k] for k in ("zone","zone2","zone3") if v[k]]
    workers={k:v["replicas_per_zone"] for k in zones[:v["worker_zone_count"]]}
    require(len(workers)==v["worker_zone_count"] and set(zones)<=stock["workers"].keys())
    networks=stock["reserved"]
    require(type(networks) is list and not any(IPv4Network(v["vpc_cidr"]).overlaps(IPv4Network(x)) for x in networks))
    roles=[(v["control_plane_type"],v["control_plane_count"]),(v["worker_instance_type"],sum(workers.values()))]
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
    smoke=int(target["diskTest"])
    disk=hosts*v["system_disk_size"]+int(v["mirror_enabled"])*v["mirror_data_disk_size"]+3*v["install_disk_size"]+20*smoke
    demand=dict(ecs=hosts,cpu=cpu,GiB=memory,diskGiB=disk,lb=2,snapshot=1+smoke)
    for key in ("diskGiB","lb","snapshot"):
        cost+=demand[key]*amount(stock["rates"][key],1)
    cost+=amount(stock["rates"]["other"])
    monthly=amount(cost*720,1)
    return dict(pool=digest([target["domain"],stock["owner"],stock["region"]]),workers=workers,demand=demand,
                network=v["vpc_cidr"],monthlyFen=monthly,estimateFen=amount(target["estimateFen"],1))


def check_limits(row,stock,others):
    require(all(not IPv4Network(r["network"]).overlaps(IPv4Network(row["network"])) for r in others))
    all_rows=[row,*others]
    for field,limit in (("workers","workers"),("demand","available")):
        for k in set().union(*(r[field] for r in all_rows)):
            require(sum(r[field].get(k,0) for r in all_rows)<=amount(stock[limit][k]))
    require(sum(r["monthlyFen"] for r in all_rows)<=amount(stock["budgetFen"],1))


def ledger(folder):
    root=Path(folder)
    require(root.is_absolute() and root.resolve(strict=True)==root and root.is_dir()
            and root.stat().st_uid==os.getuid() and root.stat().st_mode & 0o777==0o700)
    db=root/"field.sqlite"
    if db.exists() or db.is_symlink():
        require(db.is_file() and not db.is_symlink() and db.stat().st_nlink==1)
    conn=sqlite3.connect(db,timeout=10)
    conn.execute("BEGIN IMMEDIATE")
    conn.execute("CREATE TABLE IF NOT EXISTS holds(subject TEXT PRIMARY KEY,pool TEXT,rowdata TEXT,released TEXT)")
    conn.execute("CREATE TABLE IF NOT EXISTS epochs(pool TEXT PRIMARY KEY,version INTEGER,hash TEXT)")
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
            require(not saved[1] and prior["pool"]==pool and prior["seal"]==row["seal"] and
                    (prior==row or (write and row["sequence"]>=prior["sequence"] and row["captured"]>=prior["captured"]
                     and (row["sequence"]>prior["sequence"] or version>prior["version"]))))
        else:
            require(write)
        others=[json.loads(x) for x, in db.execute("SELECT rowdata FROM holds WHERE pool=? AND subject<>? AND released IS NULL",
                                                     (pool,row["subject"]))]
        check_limits(row,stock,others)
        require(time.time()<row["expires"])
        if write:
            db.execute("INSERT OR REPLACE INTO epochs VALUES(?,?,?)",(pool,version,feed))
            db.execute("INSERT OR REPLACE INTO holds VALUES(?,?,?,NULL)",(row["subject"],pool,encode(row).decode()))


def release(args,scope,event,folder,path):
    packet=read(path)
    body=packet["body"]
    for i,role in ((8,"approval"),(9,"signature")):
        check_signature(load_pem_public_key(regular(args[i],4096)),dict(body=body,signature=packet[role]))
    require(set(packet)=={"body","approval","signature"} and event["state"] in ("Abandoned","Completed","Revoked") and body["format"]=="aevp-usage/v1"
            and body["event"]==args[-1] and digest(scope)==digest(body["scope"]) and body["released"] is True
            and re.fullmatch("[a-f0-9]{64}",body["previous"]) and re.fullmatch("[a-f0-9]{64}",body["evidence"])
            and event["issued"]<=amount(body["captured"])<=time.time()<body["captured"]+900
            and len(body["demand"])==6 and 1<=len(body["workers"])<=3 and amount(body["sequence"])>1
            and all(amount(n)==0 for n in body["demand"]+body["workers"]+[body["monthlyFen"]]))
    with closing(ledger(folder)) as db,db:
        require(db.execute("UPDATE holds SET released=? WHERE subject=? AND released IS NULL",
                           (digest(packet),digest(scope))).rowcount==1)
    return dict(released=True,verdict="NOT_TESTED")


def run(args,mode,seal,expiry,current,authority,snapshot,folder,approval,key,expected,release_file):
    scope,v,event=verify(*args)
    require(private(current).decode().strip()==args[-1])
    if mode=="release-hold":
        return release(args,scope,event,folder,release_file)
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
    row=calculate(target,v,stock)
    check_limits(row,stock,[])
    row.update(subject=digest(scope),config=args[7],grant=args[-1],seal=seal,tasks=digest(compile_nodes(target)),
               version=amount(stock["version"],1),snapshot=digest(quote),sequence=event["sequence"],
               captured=quote["captured"],expires=min(int(expiry),event["expires"],quote["expires"]))
    require(time.time()<row["expires"] and private(current).decode().strip()==args[-1])
    result=dict(capacity=digest(row),monthlyFen=row["monthlyFen"],estimateFen=row["estimateFen"],
                deltaFen=row["monthlyFen"]-row["estimateFen"],expires=row["expires"],tasks=row["tasks"],
                demand=row["demand"],version=row["version"],verdict="NOT_TESTED")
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
