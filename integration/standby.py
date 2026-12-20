"""Independent lab worker. Only reconcile a previously recorded, fenced job."""
import json
import os
from pathlib import Path

from enterprise_check import Controller
from executor.shared import writable_pair, Worker


def reconcile():
    root=Path(os.environ["PGHOST"])
    hosts=[str(root),str(root/"secondary")]
    data=json.loads((root/"handoff.json").read_bytes())
    item,run=data["item"],data["run"]
    key=item["spec"]["jobID"]
    worker=Worker(lambda:writable_pair(hosts,lab=True),key,"host-b")
    with worker.takeover(data["epoch"],data["intent"]):
        pass
    api=Controller(None,data["port"],shared=worker)
    get=api.call
    def readonly(path,body=None):
        if body is not None:
            raise ValueError("takeover forbids remote mutations")
        return get(path)
    api.call=readonly
    for _ in range(2):
        receipt=api.step(item,lambda:run)
        assert receipt["outcome"]=="Succeeded" and worker.epoch==2
    (root/"reconciled").touch()
    print(json.dumps(dict(worker=worker.actor,epoch=worker.epoch,pid=os.getpid(),job=key)))


if __name__=="__main__":
    reconcile()
