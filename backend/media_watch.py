"""Heartbeat producer and detached, ordered notification journal. No DB on the reader."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import time

import media_journal as j
import releases as r

FAULTS = ("Backlog","Checkpoint","Feed","Water")
ISSUES = FAULTS + ("Missing","Invalid","Stale")


def pulse(db,account,root,backlog,feed):
    import media_continuity
    r.check(media_continuity.tenant(db)==account)
    import media_checkpoint
    cfg = media_continuity.settings(account)
    patrol = media_checkpoint.health(db,cfg)["state"]
    water = db.execute("SELECT detail FROM media_alerts WHERE kind='Water' ORDER BY id DESC LIMIT 1").fetchone()
    faults = [name for name,bad in zip(FAULTS,(backlog!="Clear",patrol not in ("Healthy","Disabled"),
              feed not in ("Verified","Disabled"),bool(water and water[0]!="Normal"))) if bad]
    j.store(root/(account+".pulse"),dict(format="aevp-pulse/v1",tenant=account,
                                         observed=int(time.time()),faults=faults))


def read_pulse(account,root):
    try:
        data = j.load(root/(account+".pulse"),account,"pulse")
        r.fields(data,"format tenant observed faults")
        faults = data["faults"]
        r.check(type(faults) is list and len(faults)==len(set(faults)) and set(faults)<=set(FAULTS))
        stamp = data["observed"]
        r.check(type(stamp) is int and stamp<=time.time())
        return faults if time.time()-stamp<=120 else ["Stale"]
    except FileNotFoundError:
        return ["Missing"]
    except (ValueError,OSError,KeyError,TypeError,RuntimeError,RecursionError):
        return ["Invalid"]


OBSERVER = ("ObserverMissing","ObserverInvalid","ObserverStale","ObserverPending")


def read_observer(account,root):
    try:
        row = j.load(root/(account+".watch"),account,"watch")
        r.check(row.get("subscription","watch")=="watch" and type(row["checked"]) is int)
        if time.time()-row["checked"]>120:
            return ["ObserverStale"]
        return ["ObserverPending"] if view(row)["pending"] else []
    except FileNotFoundError:
        return ["ObserverMissing"]
    except (ValueError,OSError,KeyError,TypeError,RuntimeError,RecursionError):
        return ["ObserverInvalid"]


def view(data,subscription="watch"):
    r.check(data.get("subscription","watch")==subscription)
    allowed = OBSERVER if subscription=="sentinel" else ISSUES
    pending = data["sequence"]-data["sent"]
    r.check(all(type(data[k]) is int for k in ("sent","sequence")) and 0<=pending<=data["sequence"]<2**53
            and type(data["checked"]) is int and 0<=time.time()-data["checked"]<=120
            and type(data["faults"]) is list and set(data["faults"])<=set(allowed))
    purged = data.get("purged",0)
    r.check(type(purged) is int and 0<=purged<=data["sent"])
    return dict(pending=pending,faults=data["faults"],checked=data["checked"],
                retained=data["sequence"]-purged,purged=purged)


def inspect(account,source,out,gate,mode="pulse"):
    r.check(mode in ("pulse","observer"))
    subscription = "sentinel" if mode=="observer" else "watch"
    import media_gateway
    r.check(account in ("north","south") and source.is_absolute()
            and not source.is_relative_to(out) and not out.is_relative_to(source))
    r.check(type(gate) is dict)
    if gate:
        media_gateway.validate(gate)
    target = r.digest(gate["origin"] if gate else "offline")
    with j.locked(out):
        path = out/(account+".watch")
        state = (j.load(path,account,"watch") if os.path.lexists(path) else
                 dict(format="aevp-watch/v1",tenant=account,sequence=0,sent=0,faults=[],target=target,subscription=subscription))
        r.check(state["target"]==target and state.get("subscription","watch")==subscription)
        state["subscription"] = subscription
        # Recover a notification durable just before a crash updating the cursor.
        def event(n):
            return out/f"{account}-{n}.event"
        if os.path.lexists(event(state["sequence"]+1)):
            packet = j.load(event(state["sequence"]+1),account,"event")
            r.check(packet["id"]==state["sequence"]+1 and packet["subscription"]==subscription)
            state.update(sequence=packet["id"],faults=packet["detail"])
        faults = (read_observer if mode=="observer" else read_pulse)(account,source)
        if faults!=state["faults"]:
            n = state["sequence"]+1
            packet = dict(format="aevp-event/v1",tenant=account,subscription=subscription,id=n,
                          kind="Incident" if faults else "Recovery",detail=faults,
                          created=datetime.now(timezone.utc).isoformat())
            r.check(not os.path.lexists(event(n)))
            j.store(event(n),packet)
            state.update(sequence=n,faults=faults)
        if not gate:
            state["sent"] = state["sequence"]
        state.update(checked=int(time.time()))
        j.store(path,state)
        return view(state,subscription)


def notify(account,out,gate,mode="pulse"):
    subscription = "sentinel" if mode=="observer" else "watch"
    import media_dispatch
    with j.locked(out):
        path = out/(account+".watch")
        state = j.load(path,account,"watch")
        r.check(gate and state["target"]==r.digest(gate["origin"]))
        for _ in range(min(8,view(state,subscription)["pending"])):
            n = state["sent"]+1
            packet = j.load(out/f"{account}-{n}.event",account,"event")
            r.check(packet["id"]==n and packet["subscription"]==subscription)
            if media_dispatch.transmit(gate,packet):
                break
            j.store(out/f"{account}-{n}.ack",dict(format="aevp-ack/v1",tenant=account,id=n,
                    event=r.digest(packet),target=state["target"],consumed=int(time.time())))
            state["sent"] = n
            j.store(path,state)
        return view(state,subscription)


if __name__=="__main__":
    action,account,source,out,mode = sys.argv[1:]
    gate = r.parse(sys.stdin.buffer.read())
    if action=="inspect":
        result = inspect(account,Path(source),Path(out),gate,mode)
    else:
        r.check(action=="notify")
        result = notify(account,Path(out),gate,mode)
    print(json.dumps(result))
