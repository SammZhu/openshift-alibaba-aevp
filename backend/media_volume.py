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
