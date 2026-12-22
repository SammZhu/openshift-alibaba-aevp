"""A receiver-side monotonic record kept outside the PostgreSQL backup lifecycle."""
import fcntl
import hashlib
import os
from pathlib import Path
import re
import sys
import tempfile

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

import releases as r


def validate(cfg):
    r.fields(cfg, "directory trust")
    root = Path(cfg["directory"])
    r.check(root.is_absolute() and root.resolve(strict=True)==root and root.is_dir()
            and root.stat().st_uid==os.getuid() and not root.stat().st_mode & 0o077)
    return root


def current(account, cfg):
    root = validate(cfg)
    files = list(root.iterdir())
    r.check(files and all(re.fullmatch("[0-9]{19}[.]json",p.name) for p in files))
    latest = max(files)
    return verify_record(account,cfg,latest,r.read(latest,4096,private=True))


def verify_record(account,cfg,latest,data):
    packet = r.parse(data)
    r.fields(packet,"record signature")
    record = packet["record"]
    r.fields(record,"format tenant revision stamp")
    r.check(record["format"]=="aevp-watermark/v1" and record["tenant"]==account
            and type(record["revision"]) is int and 0<int(latest.stem)==record["revision"]<2**63 and re.fullmatch(r.SHA,record["stamp"]))
    key = serialization.load_pem_public_key(r.read(cfg["trust"],8192))
    r.check(isinstance(key,Ed25519PublicKey))
    import media_continuity as flow
    reader = serialization.load_pem_public_key(r.read(flow.settings(account)["feed"]["trust"],8192))
    r.check(isinstance(reader,Ed25519PublicKey) and key.public_bytes_raw()!=reader.public_bytes_raw())
    key.verify(bytes.fromhex(packet["signature"]),r.encode(record))
    return record["revision"],record["stamp"]


def advance(account, key_path, approved, checksum):
    import media_continuity as flow
    row = flow.settings(account)
    cfg = row["checkpoint"]
    root = validate(cfg)
    private = serialization.load_pem_private_key(r.read(key_path,8192,True), password=None)
    reader = serialization.load_pem_public_key(r.read(row["feed"]["trust"],8192))
    verifier = serialization.load_pem_public_key(r.read(cfg["trust"],8192))
    r.check(isinstance(verifier,Ed25519PublicKey) and private.public_key().public_bytes_raw()==verifier.public_bytes_raw()
            and reader.public_bytes_raw()!=verifier.public_bytes_raw())
    data = r.read(row["feed"]["path"],8*1024**2)
    r.check(hashlib.sha256(data).hexdigest()==checksum)
    revision,stamp = flow.verify(account,row["feed"],r.parse(data))[:2]
    r.check(revision==int(approved))
    record = dict(format="aevp-watermark/v1",tenant=account,revision=revision,stamp=stamp)
    data = r.encode(dict(record=record,signature=private.sign(r.encode(record)).hex()))
    fd = os.open(root,os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX)
        if any(root.iterdir()):
            previous = current(account,cfg)
            if previous==(revision,stamp):
                return
            r.check(previous[0]<revision)
        # An interrupted write blocks all reads until independently repaired.
        path = root/f"{revision:019d}.json"
        with os.fdopen(os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),"wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.fsync(fd)
    finally:
        os.close(fd)


def snapshot(account,cfg):
    root = validate(cfg)
    files = sorted(root.iterdir())
    r.check(files)
    h = hashlib.sha256()
    for path in files:
        r.check(re.fullmatch("[0-9]{19}[.]json",path.name))
        data = r.read(path,4096,private=True)
        revision,_ = verify_record(account,cfg,path,data)
        h.update(path.name.encode()+hashlib.sha256(data).digest())
    r.check(files==sorted(root.iterdir()))
    return dict(tenant=account,revision=revision,records=len(files),sha256=h.hexdigest())


def fingerprint(cfg):
    return r.digest([cfg.get(k) for k in ("feed","checkpoint","offsite","historyDigest")])


def health(db,cfg):
    if "checkpoint" not in cfg:
        return dict(state="Disabled")
    row = db.execute("""SELECT state,revision,inspected,inspected BETWEEN now()-interval '120 seconds'
                        AND clock_timestamp() FROM media_patrol WHERE config=%s""",(fingerprint(cfg),)).fetchone()
    if not row:
        return dict(state="Pending")
    return dict(state=row[0] if row[3] else "Stale",revision=row[1],checked=row[2].isoformat())


def patrol(db,account,transition):
    import media_continuity as flow
    cfg = flow.settings(account)
    if "checkpoint" not in cfg:
        return
    checkpoint = cfg["checkpoint"]
    revision = 0
    state = "PrimaryFault"
    try:
        proof = snapshot(account,checkpoint)
        revision = proof["revision"]
        if "offsite" in cfg:
            state = "ReplicaFault"
            mirror = dict(checkpoint,directory=cfg["offsite"])
            r.check(not Path(cfg["offsite"]).samefile(checkpoint["directory"]))
            r.check(snapshot(account,mirror)==proof)
        state = "HistoryFault"
        r.check(proof["sha256"]==cfg.get("historyDigest",proof["sha256"]))
        state = "Healthy"
    except flow.REJECT:
        pass
    db.execute("""INSERT INTO media_patrol(config,state,revision) VALUES (%s,%s,%s)
        ON CONFLICT(singleton) DO UPDATE SET config=excluded.config,state=excluded.state,
        revision=excluded.revision,inspected=clock_timestamp()""",(fingerprint(cfg),state,revision))
    transition(db,"Checkpoint",state,"Healthy")


def protect(account,action,offsite,revision,approved,target):
    import media_continuity as flow
    cfg = flow.settings(account)["checkpoint"]
    primary = Path(cfg["directory"])
    r.check(primary.is_absolute() and primary.resolve()==primary and Path(offsite)!=primary)
    source = primary if action=="archive" else Path(offsite)
    src = dict(cfg,directory=str(source))
    proof = snapshot(account,src)
    r.check(proof["revision"]==int(revision))
    if action=="inspect":
        return proof
    dest = Path(offsite if action=="archive" else target)
    r.check(action in ("archive","recover") and dest.is_absolute() and dest.resolve()==dest
            and not dest.is_relative_to(source) and not source.is_relative_to(dest)
            and not os.path.lexists(dest) and dest.parent.stat().st_uid==os.getuid()
            and not dest.parent.stat().st_mode & 0o022)
    if action=="recover":
        r.check(proof["sha256"]==approved and dest!=primary and not dest.is_relative_to(primary))
        if os.path.lexists(primary):
            # Never replace or downgrade an accessible newer witness.
            r.check(primary.resolve(strict=True)==primary and primary.is_dir())
            r.check(all(re.fullmatch("[0-9]{19}[.]json",p.name) and int(p.stem)<=proof["revision"]
                        for p in primary.iterdir()))
    fd = os.open(dest.parent,os.O_RDONLY|os.O_DIRECTORY)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX)
        with tempfile.TemporaryDirectory(dir=dest.parent) as workspace:
            stage = Path(workspace)/"records"
            stage.mkdir(mode=0o700)
            for path in source.iterdir():
                data = r.read(path,4096,private=True)
                with os.fdopen(os.open(stage/path.name,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),"wb") as out:
                    out.write(data)
                    out.flush()
                    os.fsync(out.fileno())
            r.check(snapshot(account,dict(cfg,directory=str(stage)))==proof==snapshot(account,src))
            directory = os.open(stage,os.O_RDONLY|os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
            r.check(not os.path.lexists(dest))
            stage.rename(dest)
            os.fsync(fd)
    finally:
        os.close(fd)
    r.check(snapshot(account,dict(cfg,directory=str(dest)))==proof)
    return proof


if __name__=="__main__" and sys.argv[1]=="protect":
    print(r.encode(protect(*sys.argv[2:])).decode())
elif __name__=="__main__":
    advance(*sys.argv[1:])
