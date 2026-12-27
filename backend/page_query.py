"""Bound values only. Project large operational tables before filtering and paging."""
import json
from ledger import connect
import deploy_plan

SOURCES = {
    "queue": """SELECT e.id AS ref,target AS name,kind AS type,phase AS state,
        to_char(created_at AT TIME ZONE 'UTC','YYYY-MM-DD HH24:MI:SS') AS time,
        coalesce(l.cloud,'') AS cloud,coalesce(l.region,'') AS region,coalesce(l.cluster,'') AS cluster,
        '' AS namespace,'' AS app,'' AS detail FROM executions e
        LEFT JOIN jsonb_to_recordset(%s::jsonb) AS l(cluster text,cloud text,region text) ON target=l.cluster""",
    "runs": """SELECT id::text AS ref,event AS name,'执行事件' AS type,phase AS state,
        to_char(recorded_at AT TIME ZONE 'UTC','YYYY-MM-DD HH24:MI:SS') AS time,
        '' AS cloud,'' AS region,'' AS cluster,namespace,'' AS app,'' AS detail
        FROM events WHERE tenant='retail' AND namespace='retail-demo'""",
    "jobs": """SELECT job_id AS ref,sample AS name,'发布任务' AS type,j.phase AS state,'' AS time,
        '' AS cloud,'' AS region,'' AS cluster,namespace,sample AS app,'' AS detail
        FROM runs r JOIN jobs j USING(tenant,namespace,run_uid)
        WHERE tenant='retail' AND namespace='retail-demo'"""
}


def page(body, space, fleet, facets, columns):
    module = body["module"]
    size = body.get("size",20)
    args = []
    if module == "queue":
        zones = {t["name"]:t["config"]["region"] for t in deploy_plan.SAMPLES["targets"]}
        providers = {i["metadata"]["name"]:i["metadata"]["labels"].get("provider","")
                     for h in fleet["shared"] for i in h["items"] if i["kind"]=="ManagedCluster"}
        args.append(json.dumps([dict(cluster=k,cloud=providers.get(k,""),region=zones.get(k,""))
                                for k in providers.keys() | zones.keys()]))
    base = " WITH src AS ("+SOURCES[module]+") "
    conditions = ["true"]
    if body.get("ref"):
        conditions.append("ref=%s")
        args.append(body["ref"])
    for term in body.get("q","").split():
        conditions.append("strpos(lower(concat_ws(' ',"+",".join(columns)+")),lower(%s))>0")
        args.append(term)
    options = {}
    with connect(space.database) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        def fetch(fields, suffix=""):
            return db.execute(base+"SELECT "+fields+" FROM src WHERE "+" AND ".join(conditions)+suffix,args)

        # A facet depends only on preceding choices. Group adjacent unconstrained facets.
        pending = []
        for k in facets:
            pending.append(k)
            if not body.get(k) and k!="state":
                continue
            if k=="state":
                states=dict(fetch("state,count(*)"," GROUP BY state ORDER BY state").fetchall())
                options[k]=[v for v in states if v]
                pending.pop()
            if pending:
                values=fetch(",".join(f"array_agg(DISTINCT {field})" for field in pending)).fetchone()
                options.update({field:[x for x in val or [] if x] for field,val in zip(pending,values)})
                pending=[]
            if body.get(k):
                conditions.append(k+"=%s")
                args.append(body[k])
        total=states.get(body["state"],0) if body.get("state") else sum(states.values())
        number=min(body.get("page",1),max(1,(total+size-1)//size))
        direction=" DESC" if body.get("desc",True) else " ASC"
        sort=body.get("sort","time")
        assert sort in columns
        args.extend([size,(number-1)*size])
        result=fetch(",".join(columns)," ORDER BY lower("+sort+")"+direction+",ref"+direction+" LIMIT %s OFFSET %s")
        rows=[]
        for record in result:
            row=dict(zip(columns,record),module=module)
            row["id"]=json.dumps([module,row["type"],row["ref"],row["cluster"],row["app"],""],ensure_ascii=False)
            rows.append(row)
    return dict(counts={module:total},total=total,page=number,options=options,states=states,rows=rows)
