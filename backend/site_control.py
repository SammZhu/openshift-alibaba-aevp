"""Worker admission for offline transport checks, separate from signed field observations."""
import os
from pathlib import Path
import re
import secrets
import time

from psycopg.types.json import Jsonb
import yaml

import capacity
import handoff
import install_transport as transport
import planning
import site_events
from receipts import require, check_signature, digest, signed
from repository import Conflict
from secret_store import SyntheticGateway, StageBroker


def reviewed(subject,target,config):
    root=Path(os.environ["AEVP_SITE_REVIEWS"])
    folder=root/subject
    from site_package import verify_directory
    return verify_directory(folder,subject,target,config)


def resources(db,receipt,name):
    row=db.execute("""SELECT reservation,manifest FROM installation_attempts a JOIN frozen_plans f ON f.digest=a.frozen
                    WHERE execution=%s AND attempt=%s""",(receipt["execution"],receipt["attempt"])).fetchone()
    require(row and digest(row[0])==receipt["reservation"])
    target,=[t for t in row[0]["targets"] if t["target"]==name]
    estimate,=[t for t in row[1]["result"]["targets"] if t["name"]==name]
    return dict(targets=[target],monthlyFen=estimate["hourlyFen"]*720),estimate["binding"]


def identity(db,space,execution,attempt,name):
    row=db.execute("SELECT receipt,proof FROM installation_attempts WHERE execution=%s AND attempt=%s",
                   (execution,attempt)).fetchone()
    require(row and row[1])
    public=space.signer.public_key()
    receipt=check_signature(public,dict(body=row[0],signature=row[1]))
    require(receipt["outcome"]=="Succeeded" and receipt["mode"]=="Simulation")
    target,=[t for t in receipt["handoff"] if t["name"]==name and t["account"]==space.account]
    trust=site_events.keys(public)
    previous=site_events.history(db,receipt,target,trust)
    require(previous)
    return receipt,target,previous,trust


def check(db,space,actor,ref,active=False,preview_only=False):
    import install_gate
    try:
        receipt,target,packet,_=identity(db,space,*ref)
        event=packet["body"]
        require(event["state"]=="Authorized" and event["completed"]==0 and event["expires"]>time.time() and actor==receipt["actor"])
        require(receipt["reviewer"]!=actor and "diskTest" in target and "estimateFen" in target)
        subject=digest(event["scope"])
        variables=reviewed(subject,target,event["config"])
        doc,_=install_gate.recheck(db,space,receipt["frozen"],"Approved",lock=not preview_only)
        hold,binding=resources(db,receipt,target["name"])
        attrs=doc["result"]["deployment"]
        require(digest(attrs)==receipt["workflowDigest"] and attrs["mode"]=="Simulation" and attrs["gate"]["live"] is False)
        require(binding["reference"].startswith("fixture://") and binding["state"]=="Active")
        summary,errors=capacity.totals(capacity.active(db)+([] if active else [hold]))
        require(not errors and not capacity.issues(summary,planning.latest(db)[2],doc["budget"]["monthlyFen"]))
        auth=digest(packet)
        preview=digest([subject,auth,actor,hold,binding,doc["budget"],"Offline"])
        return dict(preview=preview,authorization=auth,hold=hold,binding=binding,target=target,
                    variables=variables,config=event["config"],expires=event["expires"])
    except (KeyError,ValueError,TypeError,OSError,yaml.YAMLError) as error:
        raise Conflict() from error


def start(db,space,data,actor):
    planning.fields(data,"execution attempt name preview")
    planning.integer(data["attempt"],1,2**31-1)
    planning.require(re.fullmatch("[a-f0-9]{24}",data["execution"]) and
                     re.fullmatch("[a-z][a-z0-9-]{0,22}[a-z0-9]",data["name"]))
    ref=(data["execution"],data["attempt"],data["name"])
    context=check(db,space,actor,ref)
    require(context["preview"]==data["preview"])
    row=db.execute("""INSERT INTO site_runs(id,execution,attempt,target,grant_digest,actor,state,reservation)
        VALUES(%s,%s,%s,%s,%s,%s,'Queued',%s) ON CONFLICT DO NOTHING RETURNING id""",
        (secrets.token_hex(12),*ref,context["authorization"],actor,Jsonb(context["hold"]))).fetchone()
    require(row)


def stop(db,data,actor):
    planning.fields(data,"id")
    require(isinstance(data["id"],str) and re.fullmatch("[a-f0-9]{24}",data["id"]))
    require(db.execute("""UPDATE site_runs SET stop_requested=true,
            state=CASE WHEN state='Queued' THEN 'Stopped' ELSE state END,updated=clock_timestamp()
            WHERE id=%s AND actor=%s AND state IN ('Queued','Running')""",(data["id"],actor)).rowcount==1)


def describe(db,space,rows,actor):
    for row in rows:
        scope=row["scope"]
        ref=(scope["execution"],scope["attempt"],scope["name"])
        run=db.execute("""SELECT id,state,completed,logs,reservation,released,grant_digest,stop_requested FROM site_runs
                 WHERE execution=%s AND attempt=%s AND target=%s ORDER BY created DESC LIMIT 1""",ref).fetchone()
        if run:
            row["run"]=dict(id=run[0],stopRequested=run[7],state=run[1],completed=run[2],logs=run[3],
                            heldFen=0 if run[5] else run[4]["monthlyFen"])
        row["subject"]=digest(scope)
        usage=db.execute("""SELECT packet,reservation,released FROM site_usage
            WHERE subject=%s ORDER BY sequence DESC LIMIT 1""",(row["subject"],)).fetchone()
        if usage:
            row["usage"]=dict(observation=usage[0]["body"],latest=digest(usage[0]),
                              heldFen=0 if usage[2] else usage[1]["monthlyFen"])
            if (usage[2] and usage[0]["body"]["released"] and usage[0]["body"]["event"]==row.get("latestDigest")
                    and row["state"] in site_events.TERMINAL and (not run or run[1] not in ("Queued","Running"))):
                row["usage"]["ack"]=signed(space.signer,dict(format="aevp-release-ack/v1",subject=row["subject"],
                    event=row["latestDigest"],release=digest(usage[0]),sequence=usage[0]["body"]["sequence"]))
        if row["state"] in ("Authorized","Renewed") and not row["completed"]:
            import agent_report
            row["ticket"]=agent_report.ticket(scope,row,row["latestDigest"])
            agent=db.execute("SELECT packet FROM site_agent_reports WHERE anchor=%s",(row["latestDigest"],)).fetchone()
            if agent:
                try:
                    _,_,grant,trust=identity(db,space,*ref)
                    row["agent"]=agent_report.validate(agent[0],grant,trust[1])
                except (Conflict,KeyError,TypeError,ValueError,OSError):
                    row["agentStale"]=True
        if row["state"]=="Completed" and usage:
            import field_review
            report=db.execute("SELECT packet FROM field_reviews WHERE subject=%s",(row["subject"],)).fetchone()
            if report:
                try:
                    receipt,target,terminal,trust=identity(db,space,*ref)
                    row["review"]=field_review.validate_saved(db,report[0],trust,scope,terminal,usage[0],target,receipt)
                except (Conflict,KeyError,TypeError,ValueError,OSError):
                    row["reviewStale"]=True
        if row["state"]!="Authorized" or row["completed"] or (run and run[6]==row.get("latestDigest")):
            continue
        try:
            # Snapshot transaction is read-only. Actual admission repeats all checks under lock.
            ctx=check(db,space,actor,ref,preview_only=True)
            row["preview"]=ctx["preview"]
            row["estimate"]=ctx["hold"]["monthlyFen"]
            row["parameterCount"]=len(ctx["variables"])
        except Conflict:
            row["blocked"]=True


def recover(db):
    db.execute("""UPDATE site_runs SET state='Unknown',updated=clock_timestamp(),claim=NULL
                  WHERE state='Running'""")


def take(db):
    row=db.execute("""SELECT id,execution,attempt,target,actor,grant_digest,reservation
                    FROM site_runs WHERE state='Queued' ORDER BY created LIMIT 1 FOR UPDATE""").fetchone()
    if row:
        claim=secrets.token_hex(16)
        db.execute("UPDATE site_runs SET state='Running',claim=%s WHERE id=%s",(claim,row[0]))
        return row,claim


def run(worker,job):
    from ledger import connect
    row,claim=job
    ident,execution,attempt,name,actor,authorization,hold=row
    space=worker.space
    ref=(execution,attempt,name)

    def stopping():
        with connect(space.database) as db:
            result=db.execute("SELECT stop_requested FROM site_runs WHERE id=%s AND claim=%s",
                              (ident,claim)).fetchone()
            return not result or result[0]

    def authorize(full=False):
        require(not worker.shutdown.is_set())
        with connect(space.database) as db:
            require(db.execute("SELECT 1 FROM site_runs WHERE id=%s AND claim=%s AND state='Running'",
                               (ident,claim)).fetchone())
            if full:
                require(not stopping())
                capacity.lock(db)
                ctx=check(db,space,actor,ref,True)
                require(ctx["authorization"]==authorization and ctx["hold"]==hold)
                return ctx
            _,_,packet,_=identity(db,space,*ref)
            require(digest(packet)==authorization and packet["body"]["expires"]>time.time())
            valid=db.execute("""SELECT version,NOT revoked AND valid_until>clock_timestamp()
                FROM credential_versions WHERE slot=%s ORDER BY version DESC LIMIT 1""",(binding["slot"],)).fetchone()
            require(valid==(binding["version"],True))

    def emit(status,operation,remote):
        authorize()
        require(status in ("Started","Accepted","Succeeded","Checkpoint","Recovered","Renewed","Cancelling","Cancelled") and
                re.fullmatch("[a-z0-9.-]{1,70}",operation) and (remote is None or type(remote) is int))
        item=dict(stage=stage+1,status=status,operation=operation,remote=remote,at=int(time.time()))
        with connect(space.database) as db:
            require(db.execute("""UPDATE site_runs SET logs=logs||%s,updated=clock_timestamp(),completed=%s
                      WHERE id=%s AND claim=%s AND state='Running'""",
                      (Jsonb([item]),stage+int(status=="Checkpoint"),ident,claim)).rowcount==1)

    state="Unknown"
    try:
        ctx=authorize(True)
        binding=ctx["binding"]
        broker=StageBroker(SyntheticGateway(space.account,[binding]),space.account,binding,authorization)
        for stage in range(6):
            ctx=authorize(True)
            def guard():
                authorize()
                if ctx["target"]["executor"]=="Local":
                    require(not stopping())
            lease=transport.Lease(broker,binding,authorization,stage,guard)
            lease.on_rotate=lambda:emit("Renewed","lease",None)
            try:
                transport.rehearse(ctx,stage,lease,emit,stopping)
                lease.check()
            finally:
                lease.close()
            emit("Checkpoint","stage",None)
        authorize(True)
        state="Passed"
    except Conflict:
        state="Stopped"
    except ValueError:
        state="Failed"
    except Exception:
        state="Unknown"
    with connect(space.database) as db:
        capacity.lock(db)
        if state=="Passed":
            try:
                require(not stopping())
                require(check(db,space,actor,ref,True)["authorization"]==authorization)
            except Conflict:
                state="Stopped"
        db.execute("""UPDATE site_runs SET state=%s,claim=NULL,updated=clock_timestamp(),
                   logs=logs||jsonb_build_array(jsonb_build_object('stage',LEAST(completed+1,6),
                      'status',%s::text,'operation','dispatch','remote',NULL,'at',extract(epoch from clock_timestamp())::bigint)),
                   released=CASE WHEN %s='Passed' THEN clock_timestamp() ELSE NULL END
                   WHERE id=%s AND claim=%s AND state='Running'""",(state,state,state,ident,claim))


def usage(db,space,packet,actor,release):
    """Runner signs observations; removing a retained allocation requires a separate approval."""
    try:
        item=packet["body"]
        require(set(packet)==({"body","signature","approval"} if release else {"body","signature"}))
        extra={"meter"} if not release and "meter" in item else set()
        require(type(item) is dict and set(item)==extra|{"format","scope","event","sequence","previous","captured",
                "demand","workers","monthlyFen","evidence","released"})
        scope=item["scope"]
        require(type(scope) is dict and type(scope["attempt"]) is int and 0<scope["attempt"]<2**31
                and re.fullmatch("[a-f0-9]{24}",scope["execution"]) and isinstance(scope["name"],str))
        ref=(scope["execution"],scope["attempt"],scope["name"])
        receipt,target,event,trust=identity(db,space,*ref)
        require(actor==receipt["reviewer" if release else "actor"])
        require(item["format"]=="aevp-usage/v1" and item["released"] is release
                and digest(scope)==digest(handoff.scope(receipt,target)) and item["event"]==digest(event))
        check_signature(trust[1],dict(body=item,signature=packet["signature"]))
        if release:
            check_signature(trust[0],dict(body=item,signature=packet["approval"]))
        subject=digest(scope)
        previous=db.execute("SELECT packet,reservation FROM site_usage WHERE subject=%s ORDER BY sequence DESC LIMIT 1",
                            (subject,)).fetchone()
        require(type(item["sequence"]) is int and item["sequence"]==(previous[0]["body"]["sequence"]+1 if previous else 1))
        require(item["previous"]==(digest(previous[0]) if previous else None))
        require(type(item["captured"]) is int and 0<=time.time()-item["captured"]<900
                and item["captured"]>=event["body"]["issued"] and re.fullmatch("[a-f0-9]{64}",item["evidence"]))
        if extra:
            handoff.validate_meter(item["meter"],scope,item["captured"],item["demand"])
        if previous:
            require(previous[0]["body"]["captured"]<=item["captured"])
        hold,_=resources(db,receipt,target["name"])
        row=hold["targets"][0]
        for k,n in (("demand",6),("workers",len(row["workers"]))):
            require(type(item[k]) is list and len(item[k])==n and
                    all(type(x) is int and 0<=x<=10**9 for x in item[k]))
        require(type(item["monthlyFen"]) is int and 0<=item["monthlyFen"]<=10**12)
        require(not db.execute("""SELECT 1 FROM site_runs WHERE execution=%s AND attempt=%s AND target=%s
                               AND state IN ('Queued','Running')""",ref).fetchone())
        if release:
            require(not any(item["demand"]+item["workers"]+[item["monthlyFen"]]))
            require(event["body"]["state"] in site_events.TERMINAL)
            require(previous and not previous[0]["body"]["released"] and previous[0]["body"]["event"]==digest(event))
        else:
            # Observed overruns are accepted, even above the cap, so new admissions stop.
            old=previous[1] if previous and not previous[0]["body"]["released"] else hold
            for k in ("demand","workers"):
                row[k]=[max(x,y,z) for x,y,z in zip(row[k],item[k],old["targets"][0][k],strict=True)]
            hold["monthlyFen"]=max(hold["monthlyFen"],item["monthlyFen"],old["monthlyFen"])
        db.execute("""UPDATE site_runs SET released=clock_timestamp()
                   WHERE execution=%s AND attempt=%s AND target=%s AND released IS NULL""",ref)
        db.execute("UPDATE site_usage SET released=clock_timestamp() WHERE subject=%s AND released IS NULL",(subject,))
        db.execute("""INSERT INTO site_usage(subject,sequence,packet,reservation,imported_by,released)
                      VALUES (%s,%s,%s,%s,%s,CASE WHEN %s THEN clock_timestamp() END)""",
                   (subject,item["sequence"],Jsonb(packet),Jsonb(hold),actor,release))
    except (KeyError,ValueError,TypeError,OSError,OverflowError) as exc:
        raise Conflict() from exc
