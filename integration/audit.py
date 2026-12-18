"""Project a bounded, private audit log into a shareable namespace snapshot."""
import hashlib
import json


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


def snapshot(log, records, namespace):
    events = {}
    updates = []
    previous, origins = {}, {}
    source_uid = None
    for line in log.read_text().splitlines():
        event = json.loads(line)
        ref = event.get("objectRef", {})
        if (event["stage"] != "ResponseComplete" or event["verb"] != "update"
                or ref.get("namespace") != namespace or ref.get("resource") != "configmaps"
                or ref.get("name") != "aevp-approvals" or event["responseStatus"]["code"] != 200):
            continue
        obj = event["responseObject"]
        meta = obj["metadata"]
        key = (meta["uid"], meta["resourceVersion"])
        if key in events:
            raise ValueError("ambiguous API audit event")
        actor = event["user"]["username"]
        row = dict(actor=actor, effective=event.get("impersonatedUser", event["user"])["username"],
                   auditID=event["auditID"], time=event["stageTimestamp"], sourceUID=key[0],
                   sourceVersion=key[1], dataHash=digest(obj.get("data", {})))
        if source_uid != key[0]:
            previous, origins = {}, {}
            source_uid = key[0]
        current = obj.get("data", {})
        origins = {uid: origins[uid] if previous.get(uid) == text and uid in origins else row
                   for uid, text in current.items()}
        previous = current
        events[key] = row, current, origins
        updates.append(row)
    observations = []
    for record in sorted(records, key=lambda r: r["metadata"]["name"]):
        spec, meta = record["spec"], record["metadata"]
        if meta["namespace"] != namespace or meta["name"] != "review-" + digest([namespace, spec]):
            raise ValueError("unbound observation")
        change, data, authors = events[spec["sourceUID"], spec["sourceVersion"]]
        if digest(data.get(spec["targetUID"])) != spec["entryHash"]:
            raise ValueError("approval bytes differ")
        row = authors.get(spec['targetUID'], change)
        reviewer = spec.get("reviewer")
        observations.append(dict(spec, record=meta["name"], time=meta["creationTimestamp"],
                                 actor=row["actor"], reviewer=reviewer, auditID=row["auditID"],
                                 sameIdentity=bool(reviewer and reviewer == row["actor"] == row["effective"])))
    if not observations:
        raise ValueError("no observations")
    return dict(schema="aevp.audit.v1", namespace=namespace, updates=updates, observations=observations)
