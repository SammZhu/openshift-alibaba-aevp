"""Tenant-local review index. Source systems remain authoritative."""
import json
import time

REQUESTS = {"propose":"git","rollback":"git","discover":"platform","request-restore":"restore"}
DECISIONS = {"approve":"git","reject":"git","accept-plan":"platform","reject-plan":"platform",
             "verify-restore":"restore","reject-restore":"restore","approve-install":"install","reject-install":"install"}


def read(space):
    path = space.folder / "review-index.json"
    return json.loads(path.read_text()) if path.exists() else {"open":{}, "history":[]}


def decide(space, action, data, actor, execute, write):
    if action == "multi" and data.get("op") in ("approve","reject"):
        index = read(space)
        note = data.pop("opinion", "")
        if not isinstance(note,str) or len(note)>200 or not note.isprintable():
            raise ValueError("invalid opinion")
        result = execute()
        ref = "B"+str(space.multi.view()["plans"][-1]["id"])
        index["history"].insert(0,dict(kind="multi",ref=ref,action=data["op"],at=int(time.time()),reviewer=actor[:12],opinion=note))
        del index["history"][100:]
        write(space.folder / "review-index.json",index)
        return result
    kind = REQUESTS.get(action) or DECISIONS.get(action)
    if not kind:
        return execute()
    index = read(space)
    now = int(time.time())
    if action in REQUESTS:
        result = execute()
        if kind == "git":
            ref = space.repository.view()["proposal"]
        elif kind == "platform":
            ref = result["digest"]
        else:
            ref = data["id"]
        if kind in ("git","platform"):
            index["open"] = {k:v for k,v in index["open"].items() if v["kind"] != kind}
        index["open"][ref] = dict(kind=kind, author=actor, at=now)
    else:
        ref = data.get({"git":"proposal","restore":"id"}.get(kind,"digest"))
        if not isinstance(ref,str):
            return execute()
        entry = index["open"].get(ref)
        if entry and entry["author"] == actor:
            raise PermissionError()
        note = data.pop("opinion","")
        if not isinstance(note,str) or len(note)>200 or not note.isprintable():
            raise ValueError("invalid opinion")
        result = execute()
        index["open"].pop(ref,None)
        index["history"].insert(0,dict(kind=kind,ref=ref,action=action,at=now,reviewer=actor[:12],opinion=note))
        del index["history"][100:]
    write(space.folder / "review-index.json", index)
    return result


def alert_summary(live, now):
    """Expose only current major notices, never raw node details or drill data."""
    if not 0 <= now - live.get("heartbeat", 0) <= 60:
        return dict(status="监控心跳过期，告警待核实", issues=[])
    issues = [dict(name=live["rules"][a["i"]][0], phase=a["phase"])
              for a in live["active"].values() if a.get("fired") and a["l"] >= 2]
    return dict(status="巡检数据过期" if live.get("opsStale",True) else "监控心跳正常", issues=issues)
