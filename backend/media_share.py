"""Scope a fresh two-node preflight to one immutable transfer."""
import json
import os
from pathlib import Path
import re
import sys
import time

import media_journal as j
import media_custody
import releases as r
import share_probe as probe


def view(row):
    r.check(row["mode"] in ("Pair","Simulation") and type(row["checked"]) is int
            and 0<=time.time()-row["checked"]<3600)
    return dict(mode=row["mode"],checked=row["checked"])


def check_receipt(path,tenant,scope,previous=None):
    trust = os.getenv("AEVP_SHARE_TRUST")
    r.check(trust)
    data = media_custody.pair(path,tenant,trust)
    r.check(view(data)["mode"]=="Pair" and data["scope"]==scope
            and type(data["nodes"]) is list and all(re.fullmatch(r.SHA,n) for n in data["nodes"])
            and probe.node() in data["nodes"] and len(data["nodes"])==len(set(data["nodes"]))==2
            and (not previous or previous in data["nodes"])
            and os.getuid()==data["uid"])


def scope(tenant,name,base,source,size,sha):
    return r.digest([tenant,name,str(base),str(source),int(size),sha])


if __name__=="__main__":
    tenant,name,base,source,size,sha,mode,nonce,dest = sys.argv[1:]
    a,b = r.parse(sys.stdin.buffer.read())
    root = j.private(Path(base))
    folder = root/(".probe-"+nonce)
    r.check(re.fullmatch("[a-f0-9]{32}",nonce) and tenant in ("north","south")
            and re.fullmatch(r.SHA,sha) and mode in ("Pair","Simulation")
            and a["nonce"]==b["nonce"]==nonce and a["uid"]==b["uid"]==os.getuid()
            and re.fullmatch(r.SHA,b["node"]) and a["node"]==probe.node() and (mode=="Simulation" or a["node"]!=b["node"])
            and a["sample"]==b["sample"] and all(abs(time.time()-v["checked"])<=30 for v in (a,b)))
    j.private(folder)
    for label in ("held","blocked","released","acquired"):
        marker = folder/label
        r.check(r.read(marker,128)==(nonce+a["sample"]).encode() and marker.lstat().st_nlink==1)
    for label in ("held","blocked","released","acquired"):
        (folder/label).unlink()
    folder.rmdir()
    receipt = dict(tenant=tenant,format="aevp-shared/v1",mode=mode,checked=int(time.time()),
                   scope=scope(tenant,name,base,source,size,sha),nodes=[a["node"],b["node"]],uid=os.getuid())
    output = Path(dest)
    r.check(not os.path.lexists(output))
    j.store(output,receipt)
    print(json.dumps(dict(view(receipt),digest=r.digest(receipt))))
