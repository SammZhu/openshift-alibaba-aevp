"""Readiness observations are not authority to advance a field event."""
import re
import time

from psycopg.types.json import Jsonb
from receipts import digest,require,check_signature
from repository import Conflict


def ticket(scope,event,anchor):
    return dict(format="aevp-ticket/v1",subject=digest(scope),grant=anchor,config=event["config"],
                execution=scope["execution"],attempt=scope["attempt"],name=scope["name"],
                executor=scope["executor"],domain=scope["domain"],expires=event["expires"],live=False)


def validate(packet,grant,key):
    event=grant["body"]
    scope=event["scope"]
    now=time.time()
    report=check_signature(key,packet)
    require(event["state"] in ("Authorized","Renewed") and event["completed"]==0)
    require(set(report)=={"ticket","seal","pricing","flow","inventory","issued","expires","count","stages","verdict"})
    require(digest(report["ticket"])==digest(ticket(scope,event,digest(grant))) and report["verdict"]=="NOT_TESTED")
    require(all(re.fullmatch("[a-f0-9]{64}",report[k]) for k in ("seal","inventory")))
    require(re.fullmatch("[a-f0-9]{64}",report["flow"]) if scope["executor"]=="AAP" else report["flow"] is None)
    require(type(report["count"]) is int and 0<=report["count"]<=10000 and digest(report["stages"])==digest(list(range(6))))
    require(type(report["issued"]) is int and type(report["expires"]) is int
            and event["issued"]<=report["issued"]<=now<report["expires"]<=min(event["expires"],report["issued"]+900))
    price=report["pricing"]
    require(set(price)=={"steadyFen","peakHourlyFen","smokeGiB","capacity","tasks","monthlyFen","deltaFen","estimateFen","expires","demand","version","verdict"}
            and price["verdict"]=="NOT_TESTED" and set(price["demand"])=={"ecs","cpu","GiB","diskGiB","lb","snapshot","nasGiB"}
            and all(type(n) is int and 0<=n<=10**12 for n in price["demand"].values())
            and all(re.fullmatch("[a-f0-9]{64}",price[k]) for k in ("tasks","capacity"))
            and all(type(price[k]) is int and 0<price[k]<=10**12 for k in ("estimateFen","monthlyFen","version","expires"))
            and all(type(price[k]) is int and price[k]>0 for k in ("steadyFen","peakHourlyFen"))
            and price["monthlyFen"]==price["steadyFen"]+720*price["peakHourlyFen"]
            and type(price["smokeGiB"]) is int and price["smokeGiB"] in (0,60)
            and price["demand"]["nasGiB"] in (0,20)
            and type(price["deltaFen"]) is int and price["deltaFen"]==price["monthlyFen"]-price["estimateFen"]
            and report["expires"]<=price["expires"]<=event["expires"])
    return dict(digest=digest(packet),pricing=price,count=report["count"],expires=report["expires"],seal=report["seal"])


def ingest(db,space,packet,actor):
    try:
        from site_control import identity
        anchor=packet["body"]["ticket"]["grant"]
        require(re.fullmatch("[a-f0-9]{64}",anchor))
        # Resolve only in this tenant's database and recheck the latest event.
        job=packet["body"]["ticket"]
        require(re.fullmatch("[a-f0-9]{24}",job["execution"]) and type(job["attempt"]) is int
                and 0<job["attempt"]<2**31 and re.fullmatch("[a-z][a-z0-9-]{0,22}[a-z0-9]",job["name"]))
        ref=(job["execution"],job["attempt"],job["name"])
        receipt,target,grant,trust=identity(db,space,*ref)
        require(receipt["actor"]==actor and receipt["reviewer"]!=actor)
        from task_graph import compile_nodes
        price=validate(packet,grant,trust[1])["pricing"]
        require(price["smokeGiB"]==60*int(target["diskTest"]) and
                price["demand"]["nasGiB"]==20*int(target["diskTest"] and target["variables"]["csi_nas_enabled"]))
        require(price["monthlyFen"]<=target["budgetFen"] and all(
            price["demand"][k]==target["footprint"][k] for k in ("ecs","diskGiB","lb","snapshot","nasGiB")))
        require(price["tasks"]==digest(compile_nodes(target)) and price["estimateFen"]==target["estimateFen"])
        require(db.execute("""INSERT INTO site_agent_reports(anchor,packet,imported_by) VALUES (%s,%s,%s)
                               ON CONFLICT DO NOTHING""",(anchor,Jsonb(packet),actor)).rowcount==1)
    except (ValueError,KeyError,TypeError,OSError,IndexError,OverflowError) as exc:
        raise Conflict() from exc
