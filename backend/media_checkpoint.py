"""A receiver-side monotonic record kept outside the PostgreSQL backup lifecycle."""
import fcntl
import hashlib
import os
from pathlib import Path
import re
import sys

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
    packet = r.parse(r.read(latest, 4096, private=True))
    r.fields(packet,"record signature")
    record = packet["record"]
    r.fields(record,"format tenant revision stamp")
    r.check(record["format"]=="aevp-watermark/v1" and record["tenant"]==account
            and int(latest.stem)==record["revision"] and re.fullmatch(r.SHA,record["stamp"]))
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


if __name__=="__main__":
    advance(*sys.argv[1:])
