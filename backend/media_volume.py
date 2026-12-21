"""Only the disposable, local API server is used. Never adopt a same-name claim."""
from controlplane import request
from repository import Conflict

NAME = "aevp-media"
CAPACITY = "20Gi"
STORAGE_CLASS = "aevp-rwx-lab"


def claim(namespace):
    return dict(apiVersion="v1", kind="PersistentVolumeClaim",
                metadata=dict(name=NAME, namespace=namespace, labels={"app.kubernetes.io/managed-by":"aevp"}),
                spec=dict(accessModes=["ReadWriteMany"], volumeMode="Filesystem", storageClassName=STORAGE_CLASS,
                          resources=dict(requests=dict(storage=CAPACITY))))


def pod(namespace, writer):
    role = "import" if writer else "reader"
    security = dict(allowPrivilegeEscalation=False, readOnlyRootFilesystem=True, capabilities=dict(drop=["ALL"]))
    return dict(apiVersion="v1",kind="Pod",metadata=dict(name=NAME+"-"+role,namespace=namespace),
                spec=dict(automountServiceAccountToken=False,serviceAccountName=NAME+"-"+role,
                          restartPolicy="Never",securityContext=dict(runAsNonRoot=True,seccompProfile=dict(type="RuntimeDefault")),
                          volumes=[dict(name="media",persistentVolumeClaim=dict(claimName=NAME,readOnly=not writer)),
                                   dict(name="scratch",emptyDir=dict(sizeLimit="1Gi"))],
                          containers=[dict(name=role,image="example.invalid/aevp/media:simulation",imagePullPolicy="Never",
                              securityContext=security,volumeMounts=[dict(name="media", mountPath="/media",readOnly=not writer),
                                                                    dict(name="scratch",mountPath="/tmp")])]))


def provision(admin, namespace):
    path = f"/api/v1/namespaces/{namespace}/persistentvolumeclaims"
    item = request(admin, path, "POST", claim(namespace), 201)
    uid = item["metadata"]["uid"]
    for writer in (True, False):
        # Admission test only. Do not schedule an importer or mount a host path.
        spec = pod(namespace, writer)
        result = request(admin, f"/api/v1/namespaces/{namespace}/pods?dryRun=All", "POST", spec, 201)
        actual = result["spec"]
        if (actual.get("automountServiceAccountToken") is not False or
            actual["volumes"][0]["persistentVolumeClaim"]["claimName"] != NAME or
            actual["volumes"][1]["emptyDir"].get("sizeLimit") != "1Gi" or
            actual["containers"][0]["volumeMounts"][0]["mountPath"] != "/media" or
            actual["volumes"][0]["persistentVolumeClaim"].get("readOnly",False) != (not writer) or
            actual["containers"][0]["volumeMounts"][0].get("readOnly",False) != (not writer)):
            raise Conflict()
    return uid


def inspect(admin, namespace, uid):
    item = request(admin, f"/api/v1/namespaces/{namespace}/persistentvolumeclaims/{NAME}")
    want = claim(namespace)
    if (item["metadata"]["uid"] != uid or item["metadata"].get("deletionTimestamp")
            or item["metadata"]["labels"] != want["metadata"]["labels"]
            or any(item["spec"].get(k)!=v for k,v in want["spec"].items())):
        raise Conflict()
    return dict(mode="ReadWriteMany", capacity=CAPACITY, scratch="1Gi",
                phase=item.get("status",{}).get("phase","Pending"), admission="DryRun")


def job(namespace, account, image, name, action, network=False, domain="public"):
    """Render for administrator review. No token, no API permissions, no inline credentials."""
    import re
    if (account not in ("north","south") or domain not in ("public","apsara") or action not in ("audit","fetch","import")
            or not all(re.fullmatch("[a-z][a-z0-9-]{0,48}[a-z0-9]",s) for s in (namespace,name))
            or not re.fullmatch(r"[a-z0-9.-]+(:[0-9]+)?/[a-z0-9._/-]+@sha256:[0-9a-f]{64}",image)
            or (network and action!="fetch")):
        raise ValueError("invalid media job")
    template=pod(namespace,True)
    spec=template["spec"]
    c=spec["containers"][0]
    spec.update(activeDeadlineSeconds=14400)
    c.update(name="worker",image=image,imagePullPolicy="IfNotPresent",
             resources=dict(requests=dict(cpu="100m",memory="128Mi"),limits=dict(cpu="2",memory="1Gi")),
             command=["/opt/venv/bin/python","-E","-B","/opt/aevp/backend/media_worker.py"])
    c["env"]=[dict(name="AEVP_MEDIA_DATABASE_FILE",value="/run/media-db/db.json")]
    def secret(label,secret_name,files):
        spec["volumes"].append(dict(name=label,secret=dict(secretName=secret_name,defaultMode=0o440)))
        for file in files:
            c["volumeMounts"].append(dict(name=label,subPath=file,mountPath="/run/"+label+"/"+file,readOnly=True))
    def rotating(label,secret_name,keys):
        spec["volumes"].append(dict(name=label,secret=dict(secretName=secret_name,defaultMode=0o440,
            items=[dict(key=key,path=key) for key in keys])))
        c["volumeMounts"].append(dict(name=label,mountPath="/run/"+label,readOnly=True))
    rotating("media-db","aevp-media-db-"+account,["db.json","ca.pem"])
    base="/media/data"
    c["volumeMounts"][0].update(mountPath=base,subPath="data")
    if action=="import" or (action=="fetch" and not network):
        c["volumeMounts"].append(dict(name="media",mountPath="/media/source",subPath="source",readOnly=True))
    if action=="fetch":
        secret("media-input",name+"-input",["policy.json"]+(["ca.pem"] if network else []))
        if network:
            rotating("media-auth",name+"-auth",["ticket"])
        c["args"]=[account,base,"/run/media-input/policy.json",name,"yes" if network else "no",
                   "/run/media-auth/ticket" if network else "","/run/media-input/ca.pem" if network else ""]
    elif action=="import":
        secret("media-input",name+"-input",["report","trust.pem"])
        for var,file in [("AEVP_MEDIA_INDEX","index"),("AEVP_PAYLOAD_REPORT","report"),("AEVP_READINESS_TRUST","trust.pem")]:
            c["env"].append(dict(name=var,value="/media/source/index" if file=="index" else "/run/media-input/"+file))
        c["args"]=["import",account,base,name,"/media/source",domain]
    else:
        c["args"]=["audit",account,base,name,"",""]
    return dict(apiVersion="batch/v1",kind="Job",metadata=dict(name=name,namespace=namespace),
                spec=dict(backoffLimit=0,template=dict(spec=spec)))
