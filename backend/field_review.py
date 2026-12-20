"""A completed event is necessary but insufficient for a field evidence review."""
import json
import re
import time

from psycopg.types.json import Jsonb
from delivery import LOCK
from receipts import digest,require,check_signature
from repository import Conflict

CHECKS=json.loads(LOCK.with_name("first-install.json").read_bytes())["accept"]


def validate(packet,trust,scope,terminal,usage):
    require(set(packet)=={"body","signature","approval"})
    body=packet["body"]
    for key,role in zip(trust,("approval","signature"),strict=True):
        check_signature(key,dict(body=body,signature=packet[role]))
    require(set(body)=={"format","subject","event","usage","config","checks","issued","mode"}
            and body["format"]=="aevp-review/v1" and body["mode"]=="EvidenceOnly"
            and body["subject"]==digest(scope) and body["event"]==digest(terminal)
            and body["usage"]==digest(usage) and body["config"]==terminal["body"]["config"])
    event=terminal["body"]
    require(event["state"]=="Completed" and event["completed"]==6 and digest(event["scope"])==digest(scope))
    release=usage["body"]
    require(set(usage)=={"body","signature","approval"} and
            set(release)=={"format","scope","event","sequence","previous","captured","demand","workers","monthlyFen","evidence","released"})
    require(type(release["sequence"]) is int and release["sequence"]>=2 and type(release["captured"]) is int
            and all(re.fullmatch("[a-f0-9]{64}",release[k]) for k in ("previous","evidence"))
            and type(release["demand"]) is list and len(release["demand"])==6
            and type(release["workers"]) is list and 1<=len(release["workers"])<=3
            and all(type(n) is int and n==0 for n in release["demand"]+release["workers"]+[release["monthlyFen"]]))
    require(release["format"]=="aevp-usage/v1" and release["released"] is True
            and digest(release["scope"])==digest(scope) and release["event"]==body["event"])
    for key,role in zip(trust,("approval","signature"),strict=True):
        check_signature(key,dict(body=release,signature=usage[role]))
    require(type(body["issued"]) is int and event["issued"]<=release["captured"]<=body["issued"]<=time.time())
    checks=body["checks"]
    require(type(checks) is dict and set(checks)==set(CHECKS) and checks["dual-sign-release"]==digest(usage))
    require(all(re.fullmatch("[a-f0-9]{64}",v) for v in checks.values()) and len(set(checks.values()))==len(CHECKS))
    require(event["evidence"]==digest({k:v for k,v in checks.items() if k!="dual-sign-release"}))
    return dict(digest=digest(packet),issued=body["issued"],count=len(checks),mode="EvidenceOnly")


def review(db,space,packet,actor):
    import site_control
    try:
        subject=packet["body"]["subject"]
        require(re.fullmatch("[a-f0-9]{64}",subject))
        usage=db.execute("SELECT packet FROM site_usage WHERE subject=%s ORDER BY sequence DESC LIMIT 1",(subject,)).fetchone()
        require(usage)
        scope=usage[0]["body"]["scope"]
        receipt,_,terminal,trust=site_control.identity(db,space,scope["execution"],scope["attempt"],scope["name"])
        require(receipt["reviewer"]==actor and actor!=receipt["actor"])
        validate(packet,trust,terminal["body"]["scope"],terminal,usage[0])
        require(db.execute("""INSERT INTO field_reviews(subject,terminal,packet,imported_by) VALUES (%s,%s,%s,%s)
            ON CONFLICT DO NOTHING""",(subject,digest(terminal),Jsonb(packet),actor)).rowcount==1)
    except (KeyError,IndexError,TypeError,ValueError,OSError,OverflowError) as exc:
        raise Conflict() from exc
