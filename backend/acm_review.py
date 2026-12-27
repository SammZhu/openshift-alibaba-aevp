"""Tenant-local ACM fixture replay. Only built-in observations may be signed."""
import hashlib
import html
import json
from datetime import datetime, timezone
from pathlib import Path

from multi_delivery import signed_archive
from repository import Conflict

ROOT = Path(__file__).resolve().parents[1]
PACK = json.loads(Path(__file__).with_name("acm_cases.json").read_text())
if hashlib.sha256((ROOT / "fixtures/acm.json").read_bytes()).hexdigest() != PACK["sha"]:
    raise RuntimeError("ACM fixture changed; regenerate offline projections")


def load(space, mode):
    if mode not in ("shared", "isolated"):
        raise ValueError()
    path = space.folder / ("acm-review-v2-" + mode + ".json")
    state = json.loads(path.read_text()) if path.exists() else dict(
        revision=0, scene=0, n=0, events=[], snapshots={}, source=PACK["sha"])
    if state["source"] != PACK["sha"]:
        raise Conflict()
    return path, state


def advance(space, mode, data, write):
    path, state = load(space, mode)
    if not isinstance(data, dict) or set(data) != {"scene","revision","n","confirmed"}:
        raise ValueError()
    scene, n = data["scene"], data["n"]
    if (any(type(data[k]) is not int for k in ("scene","revision","n"))
            or not 0 <= scene < 7 or data["confirmed"] is not (n == 4)):
        raise ValueError()
    if (state["revision"] != data["revision"] or n != state["n"] % 6 + 1
            or (n != 1 and state["scene"] != scene)):
        raise Conflict()
    cases = PACK[mode]["cases"]
    index = scene + 1 if n < 4 else 0
    snapshots = state["snapshots"]
    snapshots.setdefault("0", cases[0])
    snapshots.setdefault(str(index), cases[index])
    if n == 6 and (snapshots["0"] != cases[0] or state["events"][0]["f"] != -1):
        raise Conflict()
    state.update(revision=state["revision"]+1, scene=scene, n=n)
    state["events"].insert(0, dict(time=datetime.now(timezone.utc).isoformat(),
        scene=scene, n=n, f=index-1, revision=state["revision"]))
    write(path, state)
    return state


def export(space, mode, state):
    pack = PACK[mode]
    baseline = state["snapshots"].get("0", pack["cases"][0])
    meta = dict(format="acm-review-v2", project=space.account, mode=mode,
                scope=pack["scope"], source=state["source"], revision=state["revision"],
                exported=datetime.now(timezone.utc).isoformat(), verdict="NOT_TESTED",
                candidates=[x["name"] for x in baseline if x["verdict"] == 0])
    events = [dict(e, scenario=pack["faults"][e["scene"]], step=pack["steps"][e["n"]-1],
                   snapshot=str(e["f"]+1)) for e in state["events"]]
    def table(headers, rows):
        return "<table border=1 cellpadding=8>" + "".join(
            "<tr>"+"".join("<td>"+html.escape(str(v))+"</td>" for v in row)+"</tr>"
            for row in [headers]+rows)+"</table>"
    summary = ('<!DOCTYPE html><meta charset=utf-8><title>ACM 离线评审</title>'
               '<h1>ACM 离线评审 · '+html.escape(space.account)+' / '+mode+'</h1>'
               '<p>storefront · '+pack["scope"]["asOf"]+' · 现场未实测 · NOT_TESTED</p>'
               + table(["集群","管理域","原始评审","依据"],[
                   [x["name"],x["hub"],["候选","排除","仅展示"][x["verdict"]],
                    "、".join(x["reasons"]) or "模拟条件通过"] for x in baseline])
               + '<h2>演练时间线</h2>'+table(["UTC","场景","步骤","快照索引"],
                   [[e["time"],e["scenario"],e["step"],e["snapshot"]] for e in events]))
    docs = {"acm.json":meta, "baseline.json":baseline, "snapshots.json":{"0":baseline,**state["snapshots"]},
            "events.json":events, "dimensions.json":dict(dimensions=pack["dims"],legend=["候选","排除","仅展示"])}
    files = {k:json.dumps(v,ensure_ascii=False,indent=2).encode() for k,v in docs.items()}
    files["summary.html"] = summary.encode()
    return signed_archive(files, space.signer, "ACM 离线评审。events.json 按 snapshot 引用 snapshots.json。")
