"""Single region, tenant scoped, durable read queue. No bearer material in Portal."""
import json
import threading
import hashlib
import secrets
import logging
import os
import re
import socket
import subprocess
import time

from psycopg.types.json import Jsonb
from ledger import connect
import maintenance
from repository import Conflict

KINDS = {"ECS", "VPC", "VSwitch", "SLB"}
OPS = {"reviewer": {"bind", "approve", "reject", "revoke"}, "engineer": {"check", "submit", "sync", "cancel", "retry", "schedule", "plan"}}
BRIDGE = """import sys,socket
s=socket.socket(socket.AF_UNIX)
s.connect('/run/read/ee.sock')
s.sendall(sys.stdin.buffer.readline(512))
sys.stdout.buffer.write(s.makefile('rb').readline(1400000))
"""


FIXTURE_SOCKET = "/opt/aevp/artifacts/.wlc-fixture/ee.sock"


def enabled(mode):
    fixture = os.getenv("AEVP_READ_FIXTURE") == "1" or os.path.exists(FIXTURE_SOCKET)
    live = os.getenv("AEVP_WLC_READ") == "yes"
    return fixture != live and mode == ("fixture" if fixture else "live")


def intake(mode):
    return mode=="live" and os.getenv("AEVP_WLC_INTAKE")=="yes"


def sealed(mode):
    if intake(mode):
        return True
    return mode == "live" and enabled(mode) and os.getenv("AEVP_WLC_BAO") == "yes"


def load(db, mode):
    row = db.execute("SELECT state FROM public_reads WHERE mode=%s", (mode,)).fetchone()
    return row[0] if row else dict(rev=0, version=0, stage="off", checks={}, counts={}, expires=0)


def snapshot(db):
    result = {}
    for mode in ("fixture", "live"):
        s = load(db, mode)
        s.pop("items", None)
        for field in ("ref","reviewer","garbage"):
            s.pop(field, None)
        s["sealed"] = sealed(mode)
        s["intake"] = intake(mode)
        s.pop("applicant", None)
        s["enabled"] = enabled(mode)
        s["expired"] = bool(s["expires"] and s["expires"] <= time.time()+30)
        s.pop("scenario",None)
        s["events"] = [dict(rev=n, at=int(t.timestamp()), who=hashlib.sha256(a.encode()).hexdigest()[:8],
                            op=o, result=r, **meta)
                       for n,t,a,o,r,meta in db.execute(
                           "SELECT revision,happened,actor,operation,outcome,context FROM public_read_events WHERE mode=%s ORDER BY revision DESC LIMIT 100",(mode,))]
        result[mode] = s
    return result


def probe(mode, op, version, scenario, slot="primary", auth="sts", ref=None, task=None):
    message = json.dumps(dict(mode=mode, op=op, version=version, scenario=scenario, slot=slot, auth=auth, **({"ref":ref,"task":task} if ref else {}))).encode()+b"\n"
    try:
        if mode == "fixture" and os.getenv("AEVP_READ_FIXTURE") == "1":
            raw = subprocess.run(["podman","exec","-i","aevp-wlc-read-preview","/opt/ee/bin/python",
                                  "-I","-B","-c",BRIDGE], input=message, timeout=100,
                                 stdout=subprocess.PIPE, check=True).stdout
        else:
            with socket.socket(socket.AF_UNIX) as conn:
                conn.settimeout(100)
                conn.connect(FIXTURE_SOCKET if mode=="fixture" else "/run/aevp-public/ee.sock")
                conn.sendall(message)
                raw = conn.makefile("rb").readline(1400000)
        r = json.loads(raw)
        if r.get("auth","sts") != auth or r["mode"] != mode or r["version"] != version:
            raise ValueError
        checks = r["checks"]
        if not set(checks) <= KINDS | {"STS"} or not set(checks.values()) <= {"ok","denied"}:
            raise ValueError
        status = r["status"]
        if status not in ("ok","denied","expired","mismatch","failed"):
            raise ValueError
        if status != "ok":
            return dict(status=status, checks=checks)
        if checks != dict.fromkeys(KINDS | {"STS"}, "ok") or int(r["expires"]) <= time.time()+30:
            raise ValueError
        items = r["items"]
        if set(items) != (KINDS if op=="sync" else set()):
            raise ValueError
        for rows in items.values():
            if (not isinstance(rows,list) or len(rows)>500 or len(set(rows))!=len(rows)
                    or any(not re.fullmatch("[0-9a-f]{64}", x) for x in rows)):
                raise ValueError
        details=r["details"]
        if set(details)!=set(items):
            raise ValueError
        for k,rows in details.items():
            if sorted(row["id"] for row in rows)!=items[k]:
                raise ValueError
            for row in rows:
                if set(row)!={"id","vpc","switch","zone","state","cidr"}:
                    raise ValueError
                for key,value in row.items():
                    pattern=r"(?:[0-9a-f]{64})?" if key in ("id","switch","vpc") else r"[a-zA-Z0-9:./-]{0,50}"
                    if not re.fullmatch(pattern,value):
                        raise ValueError
        return dict(status=status, checks=checks, expires=int(r["expires"]), items=items,details=details)
    except Exception:
        return dict(status="failed", checks={})


BUSY = ("queued","running")


def save(db,mode,s,actor,op,outcome,role):
    s["rev"]+=1
    meta=dict(role=role,auth=s.get("auth","sts"),version=s["version"],slot=s.get("slot","primary"),
              job=s.get("job",{}).get("id",""),interval=s.get("interval",0))
    db.execute("INSERT INTO public_reads VALUES (%s,%s) ON CONFLICT(mode) DO UPDATE SET state=excluded.state",
               (mode,Jsonb(s)))
    db.execute("INSERT INTO public_read_events(mode,revision,actor,operation,outcome,context) VALUES (%s,%s,%s,%s,%s,%s)",
               (mode,s["rev"],actor,op,outcome,Jsonb(meta)))


def fresh(s):
    return s["expires"]>time.time()+30


def enqueue(s,op,scenario="normal"):
    s.update(job=dict(id=secrets.token_hex(5),op=op,state="queued",at=int(time.time())),scenario=scenario)


def plan(s,data):
    if not (s.get("details") and s["stage"]=="approved" and fresh(s)
            and s.get("source")==s["version"] and s.get("status")=="ok"
            and s["synced"]>time.time()-3600):
        raise Conflict
    vpc=data.get("vpc")
    if not any(row["id"]==vpc for row in s["details"]["VPC"]):
        raise Conflict
    switch=next((row for row in s["details"]["VSwitch"]
                 if row["id"]==data.get("switch") and row["vpc"]==vpc),None)
    if not switch or switch["state"].lower()!="available":
        raise Conflict
    s["plan"]=dict(vpc=vpc,switch=switch["id"],zone=switch["zone"],cidr=switch["cidr"],
                   snapshot=s["snapshot"],version=s["version"])


def handle(workspace,role,actor,data, *, envelope=None):
    mode,op=data.get("mode"),data.get("op")
    scenario=data.get("scenario","normal")
    extras={"bind":{"slot","auth"},"schedule":{"interval"},"plan":{"switch","vpc"}}
    if intake(mode) and (op not in ("bind","revoke") or op=="bind" and envelope is None):
        raise PermissionError
    if (workspace.account!="north" or not (enabled(mode) or intake(mode)) or not isinstance(op,str)
            or op not in OPS.get(role,()) or type(data.get("rev"))!=int
            or set(data)-{"mode","op","rev","scenario"}-extras.get(op,set())
            or scenario!="normal" and (mode!="fixture" or op not in ("check","sync")
                                       or scenario not in ("denied","wrong","expired","delta","broken"))):
        raise PermissionError
    with connect(workspace.database) as db:
        maintenance.authorize(db,workspace,"public-read")
        db.execute("SELECT pg_advisory_xact_lock(721025)")
        s=load(db,mode)
        job=s.get("job",{})
        busy=job.get("state") in BUSY
        stage=s["stage"]
        approved=stage=="approved" and fresh(s)
        if s["rev"]!=data["rev"] or busy and op not in ("cancel","revoke","bind"):
            raise Conflict
        if op in ("bind","revoke"):
            auth=data.get("auth",s.get("auth","sts"))
            if auth not in ("ak","sts"):
                raise PermissionError
            slot=data.get("slot",s.get("slot","primary"))
            if slot not in ("primary","standby") or op=="revoke" and stage=="off":
                raise Conflict
            if intake(mode) and op=="bind" and (stage!="off" or s.get("garbage")):
                raise Conflict
            if s.get("ref"):
                s.setdefault("garbage", []).append({k:s[k] for k in ("slot","version","ref")})
            s.pop("reviewer", None)
            s.pop("deadline", None)
            if op == "bind" and auth == "ak" and sealed(mode):
                from public_read import sealed as vault
                if not envelope or busy:
                    raise PermissionError
                ref, box = envelope
                vault.store(slot, s["version"]+1, ref, box)
                s["ref"] = ref
                s["deadline"] = int(time.time()) + 3600
            else:
                if envelope is not None:
                    raise PermissionError
                s.pop("ref", None)
            s.update(stage="bound" if op=="bind" else "off",version=s["version"]+int(op=="bind"),
                     checks={},auth=auth,slot=slot,expires=0,applicant=None,status="",interval=0,due=0,job={},plan=None)
        elif op=="submit" and stage=="checked" and fresh(s):
            s.update(stage="pending",applicant=actor)
        elif op in ("approve","reject") and stage=="pending" and actor!=s.get("applicant") and (fresh(s) or op=="reject"):
            s["reviewer"]=actor
            s["stage"]="approved" if op=="approve" else "rejected"
        elif op=="check" and stage in ("bound","checked","rejected"):
            enqueue(s,op,scenario)
        elif op=="sync" and approved:
            enqueue(s,op,scenario)
        elif op=="cancel" and busy:
            job["state"]="cancelled"
        elif op=="retry" and job.get("state") in ("failed","cancelled") and (job["op"]=="check" or approved):
            enqueue(s,job["op"])
        elif op=="schedule" and (approved or data.get("interval")==0):
            interval=data.get("interval")
            if type(interval)!=int or interval not in (0,300,900,1800,3600) and not (mode=="fixture" and interval==30):
                raise Conflict
            s.update(interval=interval,due=int(time.time())+interval if interval else 0)
        elif op=="plan":
            plan(s,data)
        else:
            raise Conflict
        save(db,mode,s,actor,op,"queued" if s["job"].get("state")=="queued" else "ok",role)
    wake.set()


wake=threading.Event()


def cycle(workspace,mode):
    now=int(time.time())
    if (workspace.folder/".maintenance").exists():
        return
    with connect(workspace.database) as db:
        s=load(db,mode)
        if mode == "live" and s.get("ref") and min(s.get("deadline",0),s.get("expires") or float("inf")) <= now+30:
            db.execute("SELECT pg_advisory_xact_lock(721025)")
            if load(db,mode)["rev"] != s["rev"]:
                return
            s.setdefault("garbage", []).append({k:s[k] for k in ("slot","version","ref")})
            s.pop("ref")
            s.update(stage="off",status="expired",interval=0,due=0,job={},plan=None,checks={},expires=now)
            save(db,mode,s,"worker","revoke","expired","system")
            return
        j=s.get("job",{})
        if intake(mode):
            if s.get("garbage"):
                from public_read import grants, sealed as vault
                def remove(method,path):
                    item=s["garbage"][0]
                    if not vault.ingress({"remove":item}).get("bound"):
                        raise PermissionError
                grants.cleanup(db,remove)
            return
        if j.get("state")=="running" and now-j["started"]<120:
            return
        if j.get("state") not in BUSY and not s.get("due"):
            return
        if j.get("state") not in BUSY and s["due"]>now and fresh(s):
            return
        db.execute("SELECT pg_advisory_xact_lock(721025)")
        if load(db,mode)["rev"]!=s["rev"]:
            return
        if j.get("state")=="running":
            j.update(state="failed")
            save(db,mode,s,"worker","timeout","failed","system")
            return
        if j.get("state")!="queued":
            if not fresh(s) or s["stage"]!="approved":
                s.update(interval=0,due=0)
                save(db,mode,s,"worker","schedule","expired","system")
                return
            enqueue(s,"sync")
            j=s["job"]
            s["due"]=now+s["interval"]
            save(db,mode,s,"worker","timer","queued","system")
        if j["op"]=="sync" and (not fresh(s) or s["stage"]!="approved"):
            j["state"]="failed"
            s.update(interval=0,due=0)
            save(db,mode,s,"worker","sync","expired","system")
            return
        j.update(state="running",started=now)
        save(db,mode,s,"worker",j["op"],"running","system")
    args = (mode,j["op"],s["version"],s["scenario"],s["slot"],s.get("auth","sts"))
    r = probe(*args, ref=s["ref"], task=j["id"]) if s.get("ref") else probe(*args)
    with connect(workspace.database) as db:
        db.execute("SELECT pg_advisory_xact_lock(721025)")
        if load(db,mode)["rev"]!=s["rev"] or not enabled(mode):
            return
        if (workspace.folder/".maintenance").exists():
            return
        if j["op"]=="sync" and not fresh(s):
            r=dict(status="expired",checks={})
        outcome=r["status"]
        j.update(state="done" if outcome=="ok" else "failed",ended=int(time.time()))
        s.update(status=outcome,checks=r["checks"],checked=j["ended"])
        if outcome!="ok":
            s.update(interval=0,due=0,plan=None)
            if outcome!="failed" or j["op"]=="check":
                s["stage"]="bound"
        elif j["op"]=="check":
            expiry=r["expires"]
            if s.get("auth")=="ak":
                expiry=min(expiry,j["ended"]+3600)
            s.update(stage="checked",expires=expiry)
        else:
            old=s.get("items",{})
            items=r["items"]
            diff={k:[len(set(v)-set(old.get(k,[]))),len(set(old.get(k,[]))-set(v))] for k,v in items.items()}
            s.update(items=items,counts={k:len(v) for k,v in items.items()},diff=diff,
                     expires=min(s["expires"],r["expires"]),details=r["details"],snapshot=j["id"],
                     synced=j["ended"],source=s["version"],plan=None)
        save(db,mode,s,"worker",j["op"],outcome,"system")


def start(workspace):
    def worker():
        while not workspace.worker.shutdown.is_set():
            try:
                for mode in ("fixture","live"):
                    if enabled(mode) or intake(mode):
                        cycle(workspace,mode)
            except Exception:
                logging.warning("Public inventory worker unavailable")
            wake.wait(3)
            wake.clear()
    threading.Thread(target=worker,name="inventory",daemon=True).start()
