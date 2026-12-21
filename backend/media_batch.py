"""Administrator-defined offline sources. Portal requests carry only reviewed fingerprints."""
from pathlib import Path
import os
import re
import secrets
import shutil

from psycopg.types.json import Jsonb
import media_pool
import readiness
import releases
from media_store import require

ENGINEER=["request-media","cancel-media"]
REVIEWER=["approve-media","reject-media"]


def configured(account):
    return os.environ.get("AEVP_MEDIA_BATCH_"+account.upper())


def add(graph,key,size):
    require(re.fullmatch(releases.SHA,key) and type(size) is int and 0<size<=16*1024**3
            and graph.setdefault(key,size)==size)


def compile_batch(account,layout=None,dependencies=None):
    """Bind approval to the exact archive order, policy, target union and signed evidence."""
    cfg=releases.parse(releases.read(configured(account)))
    releases.fields(cfg,"tenant archives targets tools capacity reserve")
    require(account in ("north","south"))
    require(cfg["tenant"]==account and 0<len(cfg["targets"])<=64 and 0<len(cfg["archives"])<=256)
    require(type(cfg["tools"]) is dict and type(cfg["targets"]) is list and type(cfg["archives"]) is list)
    for field in ("capacity","reserve"):
        require(type(cfg[field]) is int and 0<=cfg[field]<2**53)
    require(cfg["capacity"]>cfg["reserve"])
    archives=set()
    for item in cfg["archives"]:
        releases.fields(item,"path sha256")
        path=Path(item["path"])
        require(path.is_absolute() and path not in archives and re.fullmatch(releases.SHA,item["sha256"]))
        archives.add(path)
    report=readiness.reports()["payload"]
    require("inventory" in report)
    paths={}
    _,graphs=readiness.inventory(report,paths)
    catalog=releases.snapshot()
    center=releases.center()
    require(center["revision"]==releases.digest(catalog))
    graph={}
    names=set()
    tools=set()
    logical=0
    for target in cfg["targets"]:
        releases.fields(target,"name domain version arch executionArch")
        name,domain,version,arch,runner=(target[k] for k in ("name","domain","version","arch","executionArch"))
        require(re.fullmatch("[a-z][a-z0-9-]{0,61}",name) and name not in names and runner in releases.ARCHES)
        names.add(name)
        releases.decision(center,version,arch,domain,"Agent-based","Local",dict(payload=report))
        if domain=="apsara":
            require("apsara/provenance/capa.json" in paths)
        if layout is not None:
            layout.update({path:key for path,key in paths.items() if path.startswith(domain+"/")})
        if dependencies is not None:
            dependencies[name,domain] = set(graphs[domain])
        for key,(size,_) in graphs[domain].items():
            add(graph,key,size)
            logical+=size
        for tool,(key,_) in catalog["tools"][version][runner].items():
            if layout is not None:
                kind="client" if tool=="oc" else "install"
                layout[f"tools/{version}/{runner}/openshift-{kind}-linux-{version}.tar.gz"]=key
            if dependencies is not None:
                dependencies[name,domain].add(key)
            tools.add(key)
            add(graph,key,cfg["tools"][key])
            logical+=graph[key]
    require(tools==cfg["tools"].keys())
    basis=[cfg,report["digest"],center["revision"]]
    pool=media_pool.policy()
    if pool:
        basis.append(pool)
    stamp=readiness.fingerprint(basis)
    summary=dict(targets=cfg["targets"],objects=len(graph),total=sum(graph.values()),
                 saved=logical-sum(graph.values()),tools=len(tools),archives=len(archives))
    return cfg,graph,stamp,summary,report["expires"]


def budget(db,root,cfg,graph):
    ready=dict(db.execute("""SELECT digest,size_bytes FROM media_objects WHERE store='PVC'
        AND phase='Ready' AND observed>clock_timestamp()-interval '1 hour'"""))
    cache=root/cfg["tenant"]/"sha256"
    require(cache.resolve()==cache)
    used=0
    missing=dict(graph)
    if cache.exists():
        for path in cache.iterdir():
            st=path.lstat()
            used+=st.st_size
            if (path.name in graph and not path.is_symlink() and path.is_file()
                    and ready.get(path.name)==graph[path.name]==st.st_size):
                missing.pop(path.name)
    free=shutil.disk_usage(root if root.exists() else root.parent).free
    available=max(0,min(cfg["capacity"]-used,free)-cfg["reserve"])
    pool=media_pool.policy()
    if pool:
        limits=media_pool.capacity(db,root,cfg["tenant"],pool,include_self=False)
        available=min(available,limits["available"])
    scratch=max(missing.values(),default=0)
    peak=sum(missing.values())+scratch
    return dict(missing=len(missing),download=sum(missing.values()),scratch=scratch,peak=peak,
                available=available,shortfall=max(0,peak-available))


def snapshot(db,space,actor=None):
    rows=db.execute("""SELECT id,phase,summary,reserved,completed,expires,job_uid,updated,revision,requester,stage
        FROM media_batches ORDER BY (phase IN ('Running','Queued','Cancelling')) DESC,created DESC LIMIT 12""")
    tasks=[dict(id=i,phase=p,summary=s,reserved=n,completed=c,expires=e.isoformat(),
                admitted=bool(uid),updated=u.isoformat(),revision=r,mine=actor==a,stage=stage) for i,p,s,n,c,e,uid,u,r,a,stage in rows]
    result=dict(status="Missing",tasks=tasks)
    if configured(space.account):
        try:
            cfg,graph,stamp,summary,_=compile_batch(space.account)
            need=budget(db,space.lab/"media",cfg,graph)
            result.update(status="Ready",revision=stamp,summary=summary,need=need)
        except media_pool.ERRORS:
            result.update(status="Rejected")
    return result


def expire(db):
    db.execute("""UPDATE media_batches SET phase='Expired',reserved=0,updated=clock_timestamp()
        WHERE phase IN ('Requested','Queued') AND expires<=clock_timestamp()""")


def handle(db,space,action,data,actor):
    db.execute("LOCK TABLE media_batches IN SHARE ROW EXCLUSIVE MODE")
    expire(db)
    if action=="request-media":
        require(configured(space.account))
        cfg,graph,stamp,summary,expires=compile_batch(space.account)
        require(data==dict(revision=stamp))
        need=budget(db,space.lab/"media",cfg,graph)
        require(not db.execute("""SELECT 1 FROM media_batches WHERE revision=%s
            AND phase IN ('Requested','Queued','Running','Cancelling')""",(stamp,)).fetchone())
        db.execute("""INSERT INTO media_batches(id,revision,requester,phase,summary,expires)
            VALUES (%s,%s,%s,'Requested',%s,least(to_timestamp(%s),clock_timestamp()+interval '30 min'))""",
            (secrets.token_hex(12),stamp,actor,Jsonb(dict(summary,estimate=need)),expires))
        return
    require(data.keys()=={"id"} and re.fullmatch("[a-f0-9]{24}",data["id"]))
    ident=data["id"]
    row=db.execute("SELECT revision,requester,phase,summary FROM media_batches WHERE id=%s FOR UPDATE",(ident,)).fetchone()
    require(row)
    stamp,owner,phase,summary=row
    if action=="cancel-media":
        require(owner==actor and phase in ("Requested","Queued","Running"))
        db.execute("""UPDATE media_batches SET phase=CASE WHEN phase='Running' THEN 'Cancelling' ELSE 'Cancelled' END,
            reserved=CASE WHEN phase='Running' THEN reserved ELSE 0 END,updated=clock_timestamp() WHERE id=%s""",(ident,))
        return
    require(action in REVIEWER and phase=="Requested" and owner!=actor)
    peak=0
    if action=="approve-media":
        require(configured(space.account))
        cfg,graph,current,_,_=compile_batch(space.account)
        require(current==stamp and not db.execute("""SELECT 1 FROM media_batches
            WHERE phase IN ('Queued','Running','Cancelling')""").fetchone())
        need=budget(db,space.lab/"media",cfg,graph)
        peak=need["peak"]
        require(not need["shortfall"] and peak<=summary["estimate"]["peak"])
    db.execute("""UPDATE media_batches SET phase=%s,reviewer=%s,reserved=%s,updated=clock_timestamp()
        WHERE id=%s""",("Queued" if action=="approve-media" else "Rejected",actor,peak,ident))


def take(db,node):
    # Caller holds the same advisory lock as installation dispatch. A previous
    # process can no longer checkpoint or publish once its generation is fenced.
    db.execute("LOCK TABLE media_batches IN SHARE ROW EXCLUSIVE MODE")
    expire(db)
    db.execute("""UPDATE media_batches SET phase=CASE WHEN phase='Cancelling' THEN 'Cancelled' ELSE 'Failed' END,
        reserved=0,updated=clock_timestamp() WHERE phase IN ('Running','Cancelling')""")
    return db.execute("""UPDATE media_batches SET phase='Running',stage='Dispatch',worker=%s,updated=clock_timestamp()
        WHERE phase='Queued' AND expires>clock_timestamp() RETURNING id""",(node,)).fetchone()


def checkpoint(db,ident,node,count=None,lock=False):
    row=db.execute("""SELECT revision,reserved,completed,summary FROM media_batches WHERE id=%s AND worker=%s
        AND phase='Running' AND expires>clock_timestamp()""" + (" FOR UPDATE" if lock else ""),(ident,node)).fetchone()
    require(row)
    if count is not None:
        require(row[2]<=count<=row[3]["objects"])
        require(db.execute("""UPDATE media_batches SET completed=%s,updated=clock_timestamp()
            WHERE id=%s AND worker=%s AND phase='Running' AND expires>clock_timestamp() RETURNING id""",
            (count,ident,node)).fetchone())
    return row


def transition(db,ident,node,before,after):
    require(db.execute("""UPDATE media_batches SET stage=%s,updated=clock_timestamp()
        WHERE id=%s AND worker=%s AND phase='Running' AND stage=%s
        AND expires>clock_timestamp() RETURNING id""",(after,ident,node,before)).fetchone())


def settle(db,ident,node,success):
    db.execute("""UPDATE media_batches SET phase=CASE WHEN phase='Cancelling' THEN 'Cancelled'
        WHEN expires<=clock_timestamp() THEN 'Expired'
        WHEN %s AND stage='Complete' AND completed=(summary->>'objects')::integer THEN 'Succeeded' ELSE 'Failed' END,
        reserved=0,updated=clock_timestamp() WHERE id=%s AND worker=%s AND phase IN ('Running','Cancelling')""",
        (success,ident,node))


def run(worker,ident,db):
    import subprocess
    import sys
    import json
    space=worker.space
    node=worker.node
    success=False
    proc=None
    try:
        checkpoint(db,ident,node)
        if space.mirror:
            uid=space.mirror.admit_media(space.account,ident,node)
            db.execute("UPDATE media_batches SET job_uid=%s WHERE id=%s AND worker=%s",(uid,ident,node))
        variables=dict(media_tenant=space.account,media_batch_id=ident,media_node=node,
                       media_volume=str(space.lab/"media"))
        cli=Path(sys.executable).with_name("ansible-playbook")
        proc=subprocess.Popen([str(cli),"-i","localhost,","backend/media-restore.yml","-e",json.dumps(variables)],
                              cwd=Path(__file__).resolve().parents[1],start_new_session=True,
                              stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        while proc.poll() is None:
            if worker.shutdown.wait(0.5):
                break
            checkpoint(db,ident,node)
        success=proc.poll()==0
    finally:
        if proc is not None and proc.poll() is None:
            import signal
            try:
                os.killpg(proc.pid,signal.SIGTERM)
                proc.wait(timeout=5)
            except ProcessLookupError:
                pass
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid,signal.SIGKILL)
                proc.wait()
        settle(db,ident,node,success)


if __name__=="__main__":
    import sys
    import tempfile
    try:
        tenant,path=sys.argv[1:]
        output=Path(path)
        require(tenant in ("north","south") and output.is_absolute() and
                output.parent.resolve(strict=True)==output.parent)
        data=releases.parse(sys.stdin.buffer.read())
        for k in ("capacity","reserve"):
            data[k]=int(data[k])
        with tempfile.NamedTemporaryFile(dir=output.parent) as candidate:
            candidate.write(releases.encode(data))
            candidate.flush()
            os.environ["AEVP_MEDIA_BATCH_"+tenant.upper()]=candidate.name
            _,_,stamp,summary,_=compile_batch(tenant)
            os.fsync(candidate.fileno())
            os.link(candidate.name,output)
        print(releases.encode(dict(revision=stamp,summary=summary)).decode())
    except Exception:
        sys.exit("Invalid batch, existing output or missing trusted inventory.")
