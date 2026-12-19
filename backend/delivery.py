"""Verify a detached signature and every pinned file. No archive extraction or execution."""
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import stat
import tarfile

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "fixtures/deployment-lock.json"
INDEX = ROOT / "fixtures/delivery-index.json"
LIMIT = 12 * 1024 * 1024


def require(condition):
    if not condition:
        raise ValueError("installation material rejected")


def regular(path, limit):
    path = Path(path)
    require(path.is_absolute() and path.resolve(strict=True) == path)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        info = os.fstat(f.fileno())
        require(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= limit and not info.st_mode & 0o022)
        raw = f.read(limit + 1)
        require(len(raw) == info.st_size)
        return raw


def fingerprint(data):
    require(len(data) <= LIMIT)
    files = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as archive:
        for member in archive:
            name = member.name
            require(member.type in (tarfile.REGTYPE, tarfile.AREGTYPE) and set(member.pax_headers) <= {'path'}
                    and not member.sparse and member.mode in (0o644, 0o755)
                    and 0 <= member.size <= 2_000_000 and len(files) < 800
                    and name not in files and len(name) <= 250 and "\\" not in name
                    and not set(name.split("/")) & {"", ".", ".."})
            raw = archive.extractfile(member).read()
            require(len(raw) == member.size)
            files[name] = [member.mode, sha256(raw).hexdigest()]
        require(len(data) >= archive.offset + 1024 and not any(data[archive.offset:]))
    require(files)
    return dict(files=len(files), tree=sha256(json.dumps(files, sort_keys=True).encode()).hexdigest(),
                lock=sha256(LOCK.read_bytes()).hexdigest())


def verify(package, signature, trust):
    key_bytes = regular(trust, 4096)
    key = serialization.load_pem_public_key(key_bytes)
    require(isinstance(key, Ed25519PublicKey))
    data = regular(package, LIMIT)
    key.verify(regular(signature, 64), data)
    index = fingerprint(data)
    require(index == json.loads(INDEX.read_bytes()))
    return dict(index, status="Verified", archive=sha256(data).hexdigest(),
                signer=sha256(key_bytes).hexdigest())


def inspect():
    paths = [os.environ.get("AEVP_DELIVERY_"+key) for key in ("TAR", "SIG", "TRUST")]
    if all(value is None for value in paths):
        return dict(status="Fixture", files=0)
    try:
        return verify(*paths)
    except Exception:
        return dict(status="Rejected", files=0)
