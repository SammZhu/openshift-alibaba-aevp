"""Preview and remove only the reviewed, contiguous prefix of acknowledged HTTPS events."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys

import media_journal as j
import releases as r


def review(out,tenant,days,approved=None):
    r.check(tenant in ("north","south") and 1<=days<=3650)
    with j.locked(out):
        path = out/(tenant+".watch")
        state = j.load(path,tenant,"watch")
        r.check(state["target"]!=r.digest("offline"))
        if state.get("pruning"):
            r.check(approved and approved==state.get("approval"))
            finish(out,path,state)
            return dict(resumed=True,purged=state["purged"])
        stop = state.get("purged",0)
        r.check(0<=stop<=state["sent"]<=state["sequence"])
        rows = []
        # The receipt timestamps consumption, never the creation of the alert.
        for n in range(stop+1,min(stop+200,state["sent"]-1)+1):
            event = out/f"{tenant}-{n}.event"
            ack = out/f"{tenant}-{n}.ack"
            if not os.path.lexists(ack):
                break
            packet = j.load(event,tenant,"event")
            receipt = j.load(ack,tenant,"ack")
            r.check(packet["id"]==n and receipt["id"]==n and receipt["event"]==r.digest(packet)
                    and receipt["target"]==state["target"] and type(receipt["consumed"]) is int
                    and receipt["consumed"]>0)
            if datetime.now(timezone.utc).timestamp()-receipt["consumed"]<days*86400:
                break
            rows.append((n,r.digest(packet),r.digest(receipt)))
        digest = r.digest([tenant,str(out),state["target"],days,stop,rows])
        if approved:
            r.check(rows and re.fullmatch(r.SHA,approved) and digest==approved)
            state.update(purged=rows[-1][0],pruning=rows,approval=approved)
            j.store(path,state)
            finish(out,path,state)
        return dict(eligible=len(rows),digest=digest,purged=state.get("purged",0))


def finish(out,path,state):
    if "pruning" not in state:
        return
    tenant = state["tenant"]
    for n,event,ack in state["pruning"]:
        r.check(type(n) is int and 0<n<=state["purged"]<state["sent"])
        for suffix,kind,digest in (("event","event",event),("ack","ack",ack)):
            src = out/f"{tenant}-{n}.{suffix}"
            if os.path.lexists(src):
                r.check(r.digest(j.load(src,tenant,kind))==digest and src.lstat().st_nlink==1)
                src.unlink()
    j.sync(out)
    del state["pruning"]
    j.store(path,state)


if __name__=="__main__":
    tenant,out,days,*approval = sys.argv[1:]
    print(json.dumps(review(Path(out),tenant,int(days),*approval)))
