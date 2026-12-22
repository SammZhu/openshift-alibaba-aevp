"""Read individual ManagedClusters and resolve their two independently signed file graphs."""
from pathlib import Path
import os
import re
import sys

import readiness
import release_io
import releases as r
from field_tools import catalog

PREFIX = "aevp.sammzhu.github.io/"
API = "cluster.open-cluster-management.io/v1"


def mapping(cfg):
    r.fields(cfg, "trust bindings")
    r.check(Path(cfg["trust"]).is_absolute() and type(cfg["bindings"]) is dict)
    seen = set()
    for binding in cfg["bindings"].values():
        r.fields(binding, "uid arch maintenance rollback")
        r.check(re.fullmatch("[A-Za-z0-9-]{1,128}",binding["uid"]) and binding["uid"] not in seen)
        seen.add(binding["uid"])
        r.check(binding["arch"] in r.ARCHES)
        for role in ("maintenance","rollback"):
            pair = binding[role]
            r.fields(pair, "report index")
            r.check(all(Path(p).is_absolute() for p in pair.values()))


def expected(cfg):
    # Only administrator configuration selects paths. ACM cannot name local files.
    mapping(cfg)
    tools = catalog()
    graphs = {}
    result = {}
    for cluster,binding in cfg["bindings"].items():
        domain = cluster.split("/")[0]
        result[cluster] = {}
        for role in ("maintenance","rollback"):
            pair = binding[role]
            ref = pair["report"],pair["index"]
            if ref not in graphs:
                report = readiness.verify("payload",pair["report"],cfg["trust"])
                paths = {}
                stamp,objects = readiness.inventory(report,paths,index=pair["index"],trust=cfg["trust"])
                r.check(stamp==report["inventory"])
                graphs[ref] = report,objects,paths
            report,objects,paths = graphs[ref]
            arch = binding["arch"]
            version = report["versions"][domain]
            r.check(arch==report["platform"] and domain in objects)
            if domain=="apsara":
                r.check("apsara/provenance/capa.json" in paths)
            archives = {values[0] for values in tools[version][arch].values()}
            result[cluster][role] = dict(version=version, digests=sorted(archives | set(objects[domain])),
                                          inventory=report["inventory"],release=report["releases"][domain])
    return result


def collect(account, cfg, connection):
    r.fields(connection,"origin ca token")
    entries = expected(cfg)
    result = {}
    for cluster,row in entries.items():
        domain,name = cluster.split("/")
        r.check(re.fullmatch("[a-z0-9][a-z0-9.-]{0,127}",name) and ".." not in name)
        raw,_,_ = release_io.get(connection["origin"],"/apis/"+API+"/managedclusters/"+name,
                                ["application/json"],connection["ca"],connection["token"],1048576)
        obj = r.parse(raw)
        meta = obj["metadata"]
        labels = meta["labels"]
        binding = cfg["bindings"][cluster]
        r.check(obj["kind"]=="ManagedCluster" and obj["apiVersion"]==API and meta["name"]==name
                and meta["uid"]==binding["uid"] and not meta.get("deletionTimestamp")
                and obj["spec"]["hubAcceptsClient"] is True)
        r.check(labels[PREFIX+"tenant"]==account and labels[PREFIX+"domain"]==domain
                and labels[PREFIX+"arch"]==binding["arch"])
        for kind in ("ManagedClusterJoined","ManagedClusterConditionAvailable"):
            r.check([c["status"] for c in obj["status"]["conditions"] if c["type"]==kind]==["True"])
        notes = meta["annotations"]
        for role in ("maintenance","rollback"):
            r.check(notes[PREFIX+role+"-release"]==row[role]["release"])
        versions = [c["value"] for c in obj["status"]["clusterClaims"] if c["name"]=="version.openshift.io"]
        r.check(versions==[row["maintenance"]["version"]])
        result[cluster] = dict(uid=meta["uid"],arch=binding["arch"],**row)
    return result


def compare(cfg, clusters):
    r.check(set(cfg["bindings"])==set(clusters))
    for name,roles in expected(cfg).items():
        binding = cfg["bindings"][name]
        r.check(clusters[name]==dict(uid=binding["uid"],arch=binding["arch"],**roles))


if __name__=="__main__":
    account,dest = sys.argv[1:]
    row = r.parse(os.environ["AEVP_CONTINUITY"])[account]
    r.check(set(row["feed"]["clusters"])==set(row["acm"]["bindings"]))
    client = r.parse(os.environ["AEVP_ACM_READER"])
    r.check(client["token"] and client["ca"])
    result = collect(account,row["acm"],client)
    with Path(dest).open("xb") as output:
        output.write(r.encode(result))
