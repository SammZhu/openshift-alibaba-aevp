"""Small signed execution facts safe to carry in a tenant review."""
import re
from receipts import require,digest,check_signature
from task_graph import compile_nodes


def validate(proof,target,scope,config,anchor,runner):
    body=check_signature(runner,proof)
    graph=compile_nodes(target)
    jobs=[j for j in graph if j["kind"]=="job"]
    v=target["variables"]
    require(target["diskTest"] is True and v["csi_disk_enabled"] is True
            and target["footprint"]["claims"]==60)
    require(set(body)=={"format","subject","config","grant","tasks","seal","boundaries","jobs","cluster",
                        "workers","serviceAccount","installation","components","authority","issued","verdict"})
    require(body["format"]=="aevp-checkpoints/v1" and body["verdict"]=="NOT_TESTED"
            and body["grant"]==anchor and body["subject"]==digest(scope) and body["config"]==config
            and body["tasks"]==digest(graph) and type(body["jobs"]) is int and body["jobs"]==len(jobs)
            and type(body["issued"]) is int and len(body["boundaries"])==len(set(body["boundaries"]))==6
            and type(body["boundaries"]) is list and type(body["workers"]) is list
            and len(set(body["workers"]))==len(body["workers"])==v["worker_zone_count"]*v["replicas_per_zone"])
    require(all(re.fullmatch("[a-f0-9]{64}",x) for x in
                [body[k] for k in ("seal","cluster","serviceAccount","installation","authority")]+body["boundaries"]+body["workers"]))
    require(set(body["components"])=={"capa","csi","ccm"} and
            all(re.fullmatch("sha256:[a-f0-9]{64}",x) for x in body["components"].values()))
    return body
