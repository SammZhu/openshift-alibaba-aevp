"""Tenant-wide paced, ordered outbox delivery outside maintenance and DB transactions."""
from pathlib import Path
import secrets
import subprocess
import sys
import threading
from datetime import timezone

import media_continuity as flow
import releases as r


def claim(db, account):
    r.check(flow.tenant(db)==account)
    cfg = flow.settings(account)
    gate = cfg["gateway"]
    rate = cfg.get("perSecond",2)
    r.check(type(rate) is int and 1<=rate<=10)
    pairs = [(sub,topic) for sub,topics in cfg["subscriptions"].items() for topic in topics]
    # The singleton row is shared by every service replica for this tenant.
    if not db.execute("""SELECT 1 FROM media_dispatch WHERE next_slot<=clock_timestamp()
                         FOR UPDATE SKIP LOCKED""").fetchone():
        return
    row = db.execute("""WITH heads AS (
        SELECT DISTINCT ON (subscription) subscription,alert FROM media_outbox
        WHERE delivered IS NULL ORDER BY subscription,alert
    )
    SELECT o.alert,o.subscription,a.kind,a.detail,a.created
    FROM heads h JOIN media_outbox o USING(alert,subscription)
    JOIN media_alerts a ON a.id=o.alert
    JOIN unnest(%s::text[],%s::text[]) s(name,topic) ON (o.subscription,a.kind)=(s.name,s.topic)
    WHERE o.gateway=%s AND o.due<=clock_timestamp() AND o.delivered IS NULL
    ORDER BY o.due,o.alert,o.subscription LIMIT 1 FOR UPDATE OF o SKIP LOCKED""",
    (*map(list,zip(*pairs)),r.digest(gate["origin"]))).fetchone()
    if not row:
        return
    ident,sub,kind,detail,created = row
    token = secrets.token_hex(16)
    db.execute("""UPDATE media_dispatch SET next_slot=clock_timestamp()+interval '1 second'/%s""",
               (rate,))
    db.execute("""UPDATE media_outbox SET lease=%s,claimed=clock_timestamp(),
        attempts=attempts+1,due=clock_timestamp()+interval '20 seconds'
        WHERE alert=%s AND subscription=%s""",(token,ident,sub))
    return token,dict(format="aevp-event/v1",tenant=account,subscription=sub,id=ident,
                      kind=kind,detail=detail,created=created.astimezone(timezone.utc).isoformat())


def complete(db, job, failure=None):
    db.execute("SELECT singleton FROM media_dispatch FOR UPDATE")
    lease,packet = job
    r.check(flow.tenant(db)==packet["tenant"])
    row = db.execute("""UPDATE media_outbox SET lease=NULL,failure=%s,
        acknowledgement=%s,delivered=CASE WHEN %s THEN clock_timestamp() END,
        due=clock_timestamp()+interval '5 seconds'*power(2,least(6,attempts-1))
        WHERE alert=%s AND subscription=%s AND delivered IS NULL AND lease=%s
        AND due>clock_timestamp() RETURNING alert""",
        (failure,None if failure else r.digest(packet),failure is None,packet["id"],packet["subscription"],lease))
    return bool(row.fetchone())


def transmit(cfg,packet):
    # A separate process gives DNS, TLS and slow streams a single wall-clock deadline.
    try:
        proc = subprocess.run([sys.executable,"-E","-B",str(Path(__file__).with_name("media_gateway.py"))],
            input=r.encode([cfg,packet]),capture_output=True,timeout=8)
        if proc.returncode or proc.stdout.strip()!=r.digest(packet).encode():
            return {2:"Transport",3:"Timeout"}.get(proc.returncode,"Receipt")
    except subprocess.TimeoutExpired:
        return "Timeout"
    except OSError:
        return "Transport"


class Dispatcher(threading.Thread):
    def __init__(self,space):
        super().__init__(daemon=True)
        self.space = space
        self.shutdown = threading.Event()

    def run(self):
        from ledger import connect
        account = self.space.account
        while not self.shutdown.is_set():
            try:
                with connect(self.space.database) as db:
                    job = claim(db,account)
                if job:
                    error = transmit(flow.settings(account)["gateway"],job[1])
                    with connect(self.space.database) as db:
                        complete(db,job,error)
                    continue
            except Exception as error:
                print("Media dispatch unavailable:",type(error).__name__,flush=True)
            self.shutdown.wait(0.4)


def monitor(db):
    rows = db.execute("""SELECT DISTINCT ON (subscription) subscription,attempts,failure,
        lease IS NOT NULL AND due>now(), greatest(0,ceil(extract(epoch FROM due-now())))::bigint,
        count(*) OVER (PARTITION BY subscription),lease IS NOT NULL AND due<=now()
        FROM media_outbox WHERE delivered IS NULL AND gateway IS NOT NULL
        ORDER BY subscription,alert LIMIT 16""")
    return [dict(subscription=name,attempts=n,failure="Expired" if expired else failure,
                 active=active,waitSeconds=wait,pending=count)
            for name,n,failure,active,wait,count,expired in rows]
