"""Read only four fixed Kubernetes/OpenShift resources over an operator-provisioned mTLS profile."""
import json
from pathlib import Path
import re
import ssl
from urllib.request import build_opener, HTTPSHandler, ProxyHandler

from delivery import regular,require
from probe import private
from receipts import digest
from src.evidence import unique
from registration import NoRedirect

VERSION="/apis/config.openshift.io/v1/clusterversions/version"
OPERATORS="/apis/config.openshift.io/v1/clusteroperators"
NODES="/api/v1/nodes"
TOKEN="/api/v1/namespaces/capa-system/serviceaccounts/caworkers-client"


def condition(obj,kind,expected):
    value,=[x for x in obj["status"]["conditions"] if x["type"]==kind]
    require(value["status"]==expected)


def stable(obj):
    require(not obj["metadata"].get("deletionTimestamp"))
    for k,v in (("Available","True"),("Progressing","False"),("Degraded","False")):
        condition(obj,k,v)


def rows(doc,kind):
    items=doc["items"]
    require(doc["kind"]==kind+"List" and not doc["metadata"].get("continue") and items
            and len(items)==len({x["metadata"]["name"] for x in items})
            and all(x["metadata"]["uid"] and not x["metadata"].get("deletionTimestamp") for x in items))
    return items


def observe(get,v,proof):
    cv=get(VERSION)
    require(cv["kind"]=="ClusterVersion" and cv["metadata"]["name"]=="version"
            and digest(cv["spec"]["clusterID"])==proof["cluster"]
            and cv["status"]["desired"]["version"]==v["openshift_version"])
    require(not cv["metadata"].get("deletionTimestamp"))
    for k,x in (("Available","True"),("Progressing","False"),("Failing","False")):
        condition(cv,k,x)
    newest=cv["status"]["history"][0]
    require(newest["state"]=="Completed" and newest["version"]==v["openshift_version"])
    operators=rows(get(OPERATORS),"ClusterOperator")
    required={"authentication","dns","ingress","network","storage","kube-apiserver","etcd","machine-config"}
    require(required<={x["metadata"]["name"] for x in operators})
    for op in operators:
        stable(op)
    nodes=rows(get(NODES),"Node")
    masters=0
    workers=[]
    for node in nodes:
        condition(node,"Ready","True")
        require(not node["spec"].get("unschedulable"))
        labels=node["metadata"]["labels"]
        if "node-role.kubernetes.io/master" in labels or "node-role.kubernetes.io/control-plane" in labels:
            masters+=1
        else:
            match=re.fullmatch("alicloud://"+re.escape(v["region"])+r"[./](i-[a-zA-Z0-9-]+)",node["spec"]["providerID"])
            require(match and "node-role.kubernetes.io/worker" in labels)
            workers.append(digest(match[1]))
    require(masters==3 and sorted(workers)==proof["workers"])
    sa=get(TOKEN)
    require(sa["kind"]=="ServiceAccount" and sa["metadata"]["namespace"]=="capa-system"
            and sa["metadata"]["name"]=="caworkers-client" and not sa["metadata"].get("deletionTimestamp")
            and digest(sa["metadata"]["uid"])==proof["serviceAccount"])
    require(get(VERSION)["metadata"]["resourceVersion"]==cv["metadata"]["resourceVersion"])
    return dict(cluster=proof["cluster"],version=v["openshift_version"],masters=masters,workers=len(workers),
                operators=len(operators),ready=True,account=proof["serviceAccount"])


def collect(profile,v,proof,guard):
    path=Path(profile)
    require(path.is_absolute() and path.resolve(strict=True)==path and path.is_dir() and not path.stat().st_mode & 0o077)
    host="api."+v["cluster_name"]+"."+v["base_domain"]
    require(re.fullmatch("[a-z0-9.-]+",host))
    context=ssl.create_default_context(cadata=regular(path/"ca.pem",1048576).decode())
    private(path/"client.key")
    regular(path/"client.pem",65536)
    context.load_cert_chain(path/"client.pem",path/"client.key",password=b"")
    client=build_opener(ProxyHandler({}),NoRedirect,HTTPSHandler(context=context))
    def get(route):
        guard()
        require(route in (VERSION,OPERATORS,NODES,TOKEN))
        with client.open("https://"+host+":6443"+route,timeout=8) as response:
            raw=response.read(8388609)
            require(response.status==200 and len(raw)<=8388608)
            return json.loads(raw,object_pairs_hook=unique)
    return observe(get,v,proof)
