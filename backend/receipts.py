"""Tenant-local offline signatures. Only redacted fields leave the installation ledger."""
import base64
import hashlib
import json
import os
import re
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from psycopg.types.json import Jsonb

from repository import Conflict
from src.evidence import validate


def require(condition):
    if not condition:
        raise Conflict()


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def digest(value):
    return hashlib.sha256(encode(value)).hexdigest()


def signer(folder, db):
    # Never silently replace a signing identity after a partial restore.
    previous = db.execute("""SELECT receipt,proof FROM installation_attempts WHERE proof IS NOT NULL
                             ORDER BY released DESC LIMIT 1""").fetchone()
    require(not folder.is_symlink())
    private, public = folder/"preflight.key", folder/"preflight.pem"
    require(not private.is_symlink() and not public.is_symlink())
    if not private.exists() and not public.exists():
        require(not previous)
        key = Ed25519PrivateKey.generate()
        with os.fdopen(os.open(private, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as f:
            f.write(key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                      serialization.NoEncryption()))
        with public.open("xb") as f:
            f.write(key.public_key().public_bytes(serialization.Encoding.PEM,
                                                 serialization.PublicFormat.SubjectPublicKeyInfo))
    require(private.is_file() and public.is_file() and not private.stat().st_mode & 0o077)
    key = Ed25519PrivateKey.from_private_bytes(private.read_bytes())
    require(public.read_bytes() == key.public_key().public_bytes(serialization.Encoding.PEM,
                                                                 serialization.PublicFormat.SubjectPublicKeyInfo))
    if previous:
        check_signature(key.public_key(), dict(body=previous[0], signature=previous[1]))
    return key


def signed(key, body):
    return dict(body=body, signature=base64.b64encode(key.sign(encode(body))).decode())


def check_signature(public, envelope):
    require(set(envelope) == {"body","signature"})
    try:
        public.verify(base64.b64decode(envelope["signature"], validate=True), encode(envelope["body"]))
    except (InvalidSignature, ValueError, TypeError):
        raise Conflict() from None
    return envelope["body"]


def projection(doc):
    return [dict(cloud=row["pool"].split("/")[0], demand=row["demand"], peak=row["peak"],
                 workers=row["target"] if any(t["stage"] == 4 for t in row["tasks"]) else None,
                 tasks=row["tasks"]) for row in doc["result"]["targets"]]


def close(db, ident, phase, signer=None):
    row = db.execute("""SELECT a.attempt,a.frozen,a.actor,a.reservation,a.acquired,
                         f.manifest,f.author,f.reviewer,clock_timestamp()
                         FROM installation_attempts a JOIN frozen_plans f ON a.frozen=f.digest
                         WHERE a.execution=%s AND released IS NULL FOR UPDATE OF a""", (ident,)).fetchone()
    if not row:
        return
    attempt, frozen, actor, hold, start, doc, author, reviewer, end = row
    body = dict(format="aevp-receipt/v1", frozen=frozen, execution=ident, attempt=attempt, actor=actor,
                author=author, reviewer=reviewer, revision=doc["revision"], play=doc["play"],
                inputDigest=digest(doc["request"]), taskDigest=digest(projection(doc)),
                hubMode=doc["request"]["hubMode"], reservation=digest(hold), monthlyFen=hold["monthlyFen"],
                acquired=start.isoformat(), finished=end.isoformat(), outcome=phase, verdict="NOT_TESTED")
    if "deployment" in doc["result"]:
        from deployment import results
        body["deployment"] = results(db, ident)
        body["mode"] = "Simulation"
        confirmed = db.execute("""SELECT preview,confirmed FROM deployment_confirmations
                    WHERE frozen=%s AND attempt=%s AND actor=%s AND consumed IS NOT NULL""",
                    (frozen,attempt,actor)).fetchone()
        if confirmed:
            body["confirmation"] = dict(preview=confirmed[0], time=confirmed[1].isoformat())
        require(phase != "Succeeded" or confirmed)
        if "gate" in doc["result"]["deployment"]:
            body["gate"] = doc["result"]["deployment"]["gate"]
        body["workflowDigest"] = digest(doc["result"]["deployment"])
        items = doc["result"]["deployment"]["items"]
        if all("toolchain" in i for i in items):
            body["toolchains"] = {i["name"]:dict(targetArch=i["targetArch"], tools=i["toolchain"], compatibility=i.get("compatibility")) for i in items}
        if phase == "Succeeded":
            from handoff import project
            body["handoff"] = project(doc)
            require({t["name"] for t in body["deployment"]} == {t["name"] for t in doc["result"]["targets"]})
            require(all(t["state"] == "Succeeded" and t["completed"] == 6 for t in body["deployment"]))
    require(phase != "Succeeded" or signer is not None)
    proof = signed(signer, body)["signature"] if signer else None
    db.execute("""UPDATE installation_attempts SET released=%s,receipt=%s,proof=%s
                  WHERE execution=%s AND attempt=%s""", (end, Jsonb(body), proof, ident, attempt))


def check_report(report, receipt):
    validate(encode(report))
    require(report["format"] == "aevp-evidence/v3" and report["quota"] == 0 and report["state"] == "passed")
    require("deployment" not in receipt)
    require(receipt["outcome"] == "Succeeded" and receipt["verdict"] == "NOT_TESTED")
    require(report["receiptDigest"] == digest(receipt) and report["inputDigest"] == receipt["inputDigest"])
    require(report["hubMode"] == receipt["hubMode"])
    rows = [dict(cloud=t["cloud"], demand=t["demand"], peak=t["peak"], workers=t["workers"],
                 tasks=[dict(stage=k["stage"],kind=k["kind"]) for k in t["tasks"]]) for t in report["targets"]]
    require(digest(rows) == receipt["taskDigest"])


def link(db, space, data, actor):
    if set(data) != {"frozen", "report"} or not re.fullmatch("[0-9a-f]{64}", data["frozen"]):
        raise ValueError()
    row = db.execute("""SELECT a.execution,a.attempt,a.receipt,f.manifest,f.author,f.reviewer,a.reservation,
                         a.actor,e.request_key,e.payload,a.proof
                         FROM installation_attempts a JOIN frozen_plans f ON f.digest=a.frozen
                         JOIN executions e ON a.execution=e.id
                         WHERE a.frozen=%s AND f.decision='Approved' AND e.phase='Succeeded'
                         ORDER BY attempt DESC LIMIT 1 FOR UPDATE OF a""", (data["frozen"],)).fetchone()
    require(row)
    ident, attempt, receipt, doc, author, reviewer, hold, operator, request_key, payload, proof = row
    check_signature(space.signer.public_key(), dict(body=receipt, signature=proof))
    require(doc["account"] == space.account and data["frozen"] == digest([doc, author]) == receipt["frozen"])
    require(request_key == "install-"+data["frozen"] and payload == {"frozen":data["frozen"]})
    require((receipt["execution"], receipt["attempt"], receipt["actor"], receipt["reviewer"], receipt["author"])
            == (ident, attempt, operator, reviewer, author))
    require(receipt["inputDigest"] == digest(doc["request"]) and receipt["taskDigest"] == digest(projection(doc))
            and receipt["reservation"] == digest(hold) and receipt["revision"] == doc["revision"]
            and receipt["play"] == doc["play"] and receipt["monthlyFen"] == doc["result"]["monthlyFen"])
    require(reviewer not in (operator, author) and actor not in (operator, author))
    check_report(data["report"], receipt)
    body = dict(format="aevp-linked/v1", receipt=receipt, report=data["report"], reviewer=actor, proof=proof)
    old = db.execute("SELECT bundle FROM linked_evidence WHERE execution=%s AND attempt=%s",
                     (ident, attempt)).fetchone()
    if old:
        require(old[0]["body"] == body)
        return
    db.execute("INSERT INTO linked_evidence VALUES (%s,%s,%s)",
               (ident, attempt, Jsonb(signed(space.signer, body))))


def history(db, limit=40):
    # Keep recovery controls reachable even when the simulation falls out of the recent list.
    return [dict(frozen=frozen, receipt=receipt, digest=digest(receipt), proof=proof, bundle=bundle)
            for frozen, receipt, proof, bundle in db.execute("""
              WITH visible AS (
                (SELECT execution,attempt FROM installation_attempts WHERE released IS NOT NULL
                 ORDER BY released DESC LIMIT %s)
                UNION SELECT execution,attempt FROM site_runs WHERE released IS NULL
                UNION SELECT packet#>>'{body,scope,execution}',(packet#>>'{body,scope,attempt}')::integer
                      FROM site_usage WHERE released IS NULL
              )
              SELECT frozen,receipt,proof,bundle FROM installation_attempts JOIN visible USING(execution,attempt)
              LEFT JOIN linked_evidence USING(execution,attempt)
              WHERE released IS NOT NULL ORDER BY released DESC""",(limit,))]
