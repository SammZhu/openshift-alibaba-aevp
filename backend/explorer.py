"""Tenant-local, read-only projections. Never index request bodies, credentials or raw logs."""
import datetime as dt
import json
import time

import page_query
import bootstrap
import group_review
import deploy_plan
import review_log
from ledger import connect

COMMON = "fleet clusters multi jobs queue planning media backups reports deploy management capacity platform".split()
FACETS = "cloud region cluster namespace app state".split()
COLUMNS = FACETS + ["name", "time", "type", "detail", "ref"]


def stamp(value):
    if isinstance(value, (int, float)):
        value = dt.datetime.fromtimestamp(value, dt.timezone.utc)
    return str(value or "")[:19].replace("T", " ")


def records(space, fleet, actor, role, server, security, *, scope=""):
    engineer = role == "engineer"
    modules = COMMON + ("health runs scanCenter alertCenter repository performanceCenter".split() if engineer else ["inbox","decisions","risks"])
    if security:
        modules.append("security")
    rows = []
    locations = {}

    def add(module, ref, name, kind, state, when="", cluster="", namespace="", app="", detail="", region="", cloud=""):
        domain, zone = locations.get(cluster, ("", ""))
        row = dict(module=module, ref=str(ref), name=str(name), type=kind, state=str(state),
                   time=stamp(when), cloud=cloud or domain, region=region or zone,
                   cluster=cluster, namespace=namespace, app=app, detail=str(detail))
        row["id"] = json.dumps([module,kind,str(ref),cluster,app,row["time"] if module=="decisions" else ""],ensure_ascii=False)
        rows.append(row)

    with connect(space.database) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        row=db.execute("SELECT record FROM bootstrap WHERE account=%s",(space.account,)).fetchone()
        plan=(row[0].get("plan") if row else None) or {}
        for key,item in (plan.get("selection") or bootstrap.native.defaults()).items():
            add("platform",plan.get("digest",key),item["provider"],key,plan.get("phase","默认配置"),detail=item["strategy"])
        groups = group_review.process(db,fleet,actor)
        labels = groups["history"][-1]["labels"]
        for target in deploy_plan.SAMPLES["targets"]:
            locations[target["name"]] = ("",target["config"]["region"])
        for hub in fleet["shared"]:
            for item in hub["items"]:
                if item["kind"] != "ManagedCluster":
                    continue
                meta=item["metadata"]
                name=meta["name"]
                locations[name]=(meta["labels"].get("provider",""),locations.get(name,("",""))[1])
                if meta["uid"] in labels:
                    add("fleet",meta["uid"],name,"共享分组",labels[meta["uid"]] or "未分组",cluster=name,detail=hub["id"])
        for name,uid,source,version,at in db.execute("SELECT name,uid,source,version,checked_at FROM registrations"):
            add("clusters",uid,name,"注册",source,at,name,detail=version)
        if scope in ("","queue"):
            for ident,kind,target,phase,created in db.execute("SELECT id,kind,target,phase,created_at FROM executions"):
                add("queue",ident,target,kind,phase,created,target if target in locations else "")
        if scope in ("","jobs"):
            for sample,namespace,job,phase in db.execute("""SELECT sample,namespace,job_id,j.phase FROM runs r
                JOIN jobs j USING(tenant,namespace,run_uid) WHERE tenant='retail' AND namespace='retail-demo'"""):
                add("jobs",job,sample,"发布任务",phase,namespace=namespace,app=sample)
        if engineer and scope in ("","runs"):
            for ident,event,phase,at,ns in db.execute("""SELECT id,event,phase,recorded_at,namespace FROM events
                    WHERE tenant='retail' AND namespace='retail-demo'"""):
                add("runs",ident,event,"执行事件",phase,at,namespace=ns)
        for digest,manifest,decision,at in db.execute("SELECT digest,manifest,decision,submitted_at FROM frozen_plans"):
            for target in manifest["result"].get("deployment",{}).get("items",[]) or [{}]:
                name=target.get("name","")
                add("planning",digest,name or digest[:12],"冻结计划",decision or "待复核",at,name,region=target.get("region",""))
        for ident,phase,at in db.execute("SELECT id,phase,updated FROM media_batches"):
            add("media",ident,ident,"同步批次",phase,at)
        for store,digest,phase,size,at in db.execute("SELECT store,digest,phase,size_bytes,observed FROM media_objects"):
            add("media",digest,digest[:16],store,phase,at,detail=str(size or 0)+" B")
        for ident,name,provider,state,done,at in db.execute("SELECT execution,name,provider,state,completed,updated FROM deployment_targets"):
            add("deploy",ident,name,provider,state,at,name,detail=f"{done}/6")
        for ticket,state,at in db.execute("SELECT ticket,phase,created FROM workspace_repairs"):
            add("management",ticket,ticket,"工作区修复",state,at)
        for ident,attempt,at,released in db.execute("SELECT execution,attempt,acquired,released FROM installation_attempts"):
            add("capacity",ident,ident,"预留 #"+str(attempt),"已释放" if released else "占用中",at,detail=stamp(released))
        for slot,version,state in db.execute("""SELECT DISTINCT ON (slot) slot,version,
            CASE WHEN revoked THEN 'Revoked' WHEN valid_until<=now() THEN 'Expired' ELSE 'Active' END
            FROM credential_versions ORDER BY slot,version DESC"""):
            add("planning",slot,slot,"模拟授权",state,cluster=slot.split("/")[0],detail="v"+str(version))
        for digest,verified in db.execute("SELECT inventory,verified FROM media_transfers"):
            add("media",digest,digest[:16],"双域交接","已核验",verified)
    data=space.multi.read()
    for ref,c in data["cells"].items():
        app=c["app"]
        add("multi",ref,app,"应用实例","离线" if not c["online"] else "就绪" if c["ready"] else "未就绪",
            "",c["target"],data["apps"][app]["namespace"],app,c["v"])
    for plan in data["plans"]:
        for key,item in plan["items"].items():
            app,cluster=key.split("/",1)
            add("reports",plan["id"],app,"发布计划",plan["state"],"",cluster,item["source"]["namespace"],app,item["status"])
    for path in space.folder.glob("*.record"):
        entry=json.loads(path.read_text())
        add("backups",entry["id"],entry["id"],"数据库",entry["state"],entry["created"],detail=str(entry["bytes"])+" B")
    if space.account=="north":
        path=space.folder/"custody-v1.json"
        for entry in json.loads(path.read_text()) if path.exists() else []:
            add("backups",entry["id"],entry["id"],"演练保管" if entry["demo"] else "正式保管",entry["state"])
        if getattr(server,"monitor_enabled",False):
            import ops_alerts
            live=ops_alerts.process()["live"]
            if engineer:
                from server import repository_view
                from pathlib import Path
                status=Path("/tmp/ops09.json")
                if status.is_file():
                    for node in json.loads(status.read_text()).get("nodes",[]):
                        for name,state,*_ in node.get("containers",[]):
                            add("health",str(node["port"])+"-"+name,name,"实例 "+str(node["port"]),state)
                path=Path("/tmp/ae-perf-900.json")
                if path.is_file():
                    for sample in json.loads(path.read_text()).get("samples",[]):
                        t=sample["t"]
                        add("performanceCenter",t,"节点采样","15 分钟窗口","历史样本" if time.time()-t>45 else "近期样本",t,
                            detail=f"CPU {sample.get('cpu')}% · 内存 {sample.get('mem')}%")
                if space.account=="north":
                    snapshot=repository_view(space,role)
                    for store,target in snapshot["stores"].items():
                        for ref,item in target["items"].items():
                            add("repository",store+"-"+ref,ref,store+" 归档",
                                item.get("state","待归档") if snapshot["fresh"] and target["online"] else "待更新",item.get("at"))
                for i,event in enumerate(live["logs"]):
                    add("alertCenter",str(event["t"])+"-"+str(i),live["rules"][event["i"]][0],"告警",event["type"],event["t"])
            else:
                for item in review_log.alert_summary(live,time.time())["issues"]:
                    add("risks",item["name"],item["name"],"风险",item["phase"])
    if engineer and hasattr(space,"scans"):
        for job in space.scans.view()["jobs"]:
            add("scanCenter",job["batch"],job["name"],job["mode"],job["state"],job.get("start"),job["name"])
    if not engineer:
        reviews=review_log.read(space)
        for ref,item in reviews["open"].items():
            add("inbox",ref,ref,item["kind"],"待复核",item["at"])
        for item in reviews["history"]:
            add("decisions",item["ref"],item["ref"],item["kind"],item["action"],item["at"])
    if security:
        for i,(at,event) in enumerate(security["events"]):
            add("security",str(at)+"-"+str(i),role,"本身份",event,at)
    return modules,rows


def query(body, check, *args):
    check(isinstance(body,dict) and set(body)<=set(FACETS+["module","q","sort","desc","page","size","ids","ref","inline"]))
    size=body.get("size",20)
    page=body.get("page",1)
    sort=body.get("sort","time")
    ids=body.get("ids",[])
    check(type(size) is int and 1 <= size <= 100 and type(page) is int and page>0)
    check(sort in COLUMNS and type(body.get("desc",True)) is bool)
    check(isinstance(ids,list) and len(ids)<=500 and all(isinstance(x,str) for x in ids))
    check(all(isinstance(body.get(k,""),str) and len(body.get(k,""))<=256 for k in FACETS+["module","q","ref"]))
    check(type(body.get("inline",False)) is bool)
    if body.get("inline") and body.get("module") in page_query.SOURCES and not ids:
        space,fleet,actor,role,server,security=args
        if role!="engineer" and (role!="reviewer" or body["module"]=="runs"):
            raise PermissionError()
        return page_query.page(body,space,fleet,FACETS,COLUMNS)
    modules,rows=records(*args,scope=body.get("module","") if body.get("inline") or ids else "")
    module=body.get("module")
    if module and module not in modules:
        raise PermissionError()
    if ids:
        selected=set(ids)
        result=[r for r in rows if r["id"] in selected and (not module or r["module"]==module)]
        if {r["id"] for r in result}!=selected or len(result)!=len(selected):
            raise PermissionError()
        return dict(rows=result)
    terms=body.get("q","").casefold().split()
    if terms:
        def matches(row):
            text=" ".join(row[k] for k in COLUMNS).casefold()
            return all(term in text for term in terms)
        rows=[r for r in rows if matches(r)]
    if body.get("ref"):
        rows=[r for r in rows if r["ref"]==body["ref"]]
    counts=dict.fromkeys(modules,0)
    for r in rows:
        counts[r["module"]]+=1
    if module:
        rows=[r for r in rows if r["module"]==module]
    options={}
    for k in FACETS:
        if k=="state":
            from collections import Counter
            states=dict(Counter(r[k] for r in rows))
        options[k]=sorted({r[k] for r in rows if r[k]})
        if body.get(k):
            rows=[r for r in rows if r[k]==body[k]]
    rows.sort(key=lambda r:(r[sort].casefold(),r["id"]),reverse=body.get("desc",True))
    page=min(page,max(1,(len(rows)+size-1)//size))
    return dict(states=states,counts=counts,options=options,total=len(rows),page=page,rows=rows[(page-1)*size:page*size])
