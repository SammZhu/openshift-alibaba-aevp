"""One POSIX archive or reference transaction for ocp-media.yml, never a cluster-wide lock."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
from http.client import HTTPException
import re
import shutil
import ssl
import stat
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPSHandler, HTTPRedirectHandler, Request

from ansible.module_utils.basic import AnsibleModule

SHA = r"[0-9a-f]{64}"
VERSION = r"4\.[1-9][0-9]?\.(?:0|[1-9][0-9]{0,3})"
OWNER = r"[a-z][a-z0-9-]{0,62}"
LIMIT = 512 * 1024**2
CHUNK = 1024**2
KINDS = ("client", "install")


def require(ok, error):
    if not ok:
        raise ValueError(error)


def directory(path, create=True):
    require(path != Path("/") and path.is_absolute() and path.resolve() == path, "Use an absolute physical path")
    if create:
        path.mkdir(mode=0o755, parents=True, exist_ok=True)
    st = path.lstat()
    require(stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid() and not st.st_mode & 0o022,
            "Use an owner-controlled directory without shared write access")


def regular(path):
    mode = path.lstat().st_mode
    require(stat.S_ISREG(mode) and not mode & 0o022, "Unsafe file")
    return path.stat().st_size


def stream(source, expected, out=None, length=None, budget=LIMIT):
    size = 0
    checksum = hashlib.sha256()
    while data := source.read(CHUNK):
        size += len(data)
        require(size <= min(LIMIT, budget), "Archive exceeds the allowed space")
        checksum.update(data)
        if out:
            out.write(data)
    require(size and (length is None or size == length) and checksum.hexdigest() == expected,
            "Archive length or SHA-256 mismatch")
    return size


def verify(path, expected):
    require(0 < regular(path) <= LIMIT, "Invalid archive size")
    with path.open("rb") as source:
        return stream(source, expected)


def https(url):
    parsed = urlsplit(url)
    require(parsed.scheme == "https" and parsed.hostname and not parsed.username and
            "@" not in parsed.netloc and not parsed.fragment, "HTTPS without embedded credentials required")


class SecureRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        https(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, ca):
    https(url)
    require(not urlsplit(url).query, "Use a mirror path without a query")
    client = build_opener(HTTPSHandler(context=ssl.create_default_context(cafile=ca or None)), SecureRedirect())
    return client.open(Request(url, headers={"Accept-Encoding": "identity"}), timeout=150)


def sync_dir(path):
    fd = os.open(path, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_verified(cache, target, source, length, budget):
    require(length is None or 0 < length <= min(LIMIT, budget), "Insufficient cache budget or invalid length")
    with tempfile.NamedTemporaryFile(dir=cache, prefix="partial-", delete=False) as out:
        try:
            size = stream(source, target.name, out, length, budget)
            out.flush()
            os.fchmod(out.fileno(), 0o444)
            os.fsync(out.fileno())
            os.link(out.name, target)
            sync_dir(target.parent)
            return size
        finally:
            os.unlink(out.name)


def archive(root, cache, blobs, args):
    body = reference(args)
    version, arch, kind = args["version"], args["arch"], args["kind"]
    require(kind in KINDS and re.fullmatch(OWNER, args["owner"]), "Bad archive identity")
    digest = body["hashes"][kind]
    existing_ref = cache / "refs" / args["owner"]
    if os.path.lexists(existing_ref):
        require(regular(existing_ref) <= 1024 and json.loads(existing_ref.read_bytes()) == body,
                "Reference already pins another set")
    target = blobs / digest
    folder = root / "ocp" / version / arch
    for path in (root/"ocp", folder.parent, folder):
        directory(path)
    filename = f"openshift-{kind}-linux-{version}.tar.gz"
    output = folder / filename
    exists = os.path.lexists(output)
    if exists:
        verify(output, digest)  # Never replace foreign, corrupt or conflicting output.
    changed = False
    if os.path.lexists(target):
        size = verify(target, digest)
        how = "CacheHit"
    else:
        budget = shutil.disk_usage(cache).free - args["reserve_bytes"]
        if args["limit_bytes"]:
            budget = min(budget, args["limit_bytes"] - sum(regular(p) for p in blobs.iterdir())
                         - sum(regular(p) for p in cache.glob("partial-*")))
        require(budget > 0, "Cache quota or free-space reserve reached")
        candidate = output
        if not exists and args["seed"]:
            candidate = Path(args["seed"]) / version / arch / filename
            require(candidate.is_absolute() and candidate.resolve() == candidate, "Unsafe seed path")
        if os.path.lexists(candidate):
            length = regular(candidate)
            with candidate.open("rb") as source:
                size = write_verified(cache, target, source, length, budget)
            how = "Imported"
        else:
            require(args["network"], "Missing archive and network disabled")
            with fetch(args["mirror"].rstrip("/") + "/" + filename, args["ca"]) as source:
                require(source.status == 200 and source.headers.get("Content-Encoding", "identity") == "identity",
                        "Unexpected archive response")
                length = source.headers.get("Content-Length")
                size = write_verified(cache, target, source, int(length) if length else None, budget)
            how = "Downloaded"
        changed = True
    if not exists:
        os.link(target, output)
        sync_dir(folder)
        changed = True
    return dict(changed=changed, origin=how, digest=digest, size=size, kind=kind)


def reference(args):
    version, arch = args["version"], args["arch"]
    require(re.fullmatch(VERSION, version) and arch in ("amd64", "arm64"), "Invalid media set")
    hashes = args["hashes"]
    require(set(hashes) == set(KINDS) and all(re.fullmatch(SHA, x) for x in hashes.values()),
            "Invalid media pins")
    return dict(format="aevp-media-set/v1", version=version, arch=arch, hashes=hashes)


def bind(root, cache, blobs, refs, args):
    body = reference(args)
    owner = args["owner"]
    require(re.fullmatch(OWNER, owner), "Invalid reference name")
    ref = refs / owner
    encoded = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    for folder in (root/"ocp", root/"ocp"/body["version"], root/"ocp"/body["version"]/body["arch"]):
        directory(folder, create=False)
    for kind, digest in body["hashes"].items():
        verify(blobs / digest, digest)
        verify(root / "ocp" / body["version"] / body["arch"] /
               f"openshift-{kind}-linux-{body['version']}.tar.gz", digest)
    if os.path.lexists(ref):
        require(regular(ref) == len(encoded) and ref.read_bytes() == encoded, "Reference already pins another set")
        return dict(changed=False, reference=owner)
    with tempfile.NamedTemporaryFile(dir=cache, prefix="partial-", delete=False) as out:
        try:
            out.write(encoded)
            out.flush()
            os.fsync(out.fileno())
            os.link(out.name, ref)
            sync_dir(refs)
        finally:
            os.unlink(out.name)
    return dict(changed=True, reference=owner)


def inventory(blobs, refs, args):
    objects = {}
    for path in blobs.iterdir():
        require(re.fullmatch(SHA, path.name), "Unknown object")
        objects[path.name] = dict(size=verify(path, path.name), references=[], links=path.stat().st_nlink)
    for path in refs.iterdir():
        require(re.fullmatch(OWNER, path.name) and regular(path) <= 1024, "Invalid reference")
        doc = json.loads(path.read_bytes())
        require(doc == reference(doc), "Invalid media set")
        for digest in set(doc["hashes"].values()):
            require(digest in objects, "Dangling reference")
            objects[digest]["references"].append(path.name)
    used = sum(x["size"] for x in objects.values())
    partial = sum(regular(p) for p in blobs.parent.glob("partial-*"))
    return dict(changed=False, objects=objects, usedBytes=used, partialBytes=partial, limitBytes=args["limit_bytes"],
                freeBytes=shutil.disk_usage(blobs).free,
                unreferencedBytes=sum(x["size"] for x in objects.values() if not x["references"] and x["links"] == 1))


def run(args):
    root = Path(args["root"])
    cache = root / "media-cache"
    blobs, refs = cache / "sha256", cache / "refs"
    require(args["limit_bytes"] >= 0 and args["reserve_bytes"] >= 0, "Invalid space policy")
    inspect = args["action"] == "inventory"
    for path in (root, cache, blobs, refs):
        directory(path, create=not inspect)
    flags = os.O_RDONLY if inspect else os.O_RDWR | os.O_CREAT
    fd = os.open(cache/".lock", flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, "r" if inspect else "r+") as lock:
        st = os.fstat(fd)
        require(stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and st.st_nlink == 1, "Unsafe lock")
        end = time.monotonic() + 600
        while True:
            try:
                fcntl.flock(lock, (fcntl.LOCK_SH if inspect else fcntl.LOCK_EX) | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                require(time.monotonic() < end, "Media store busy")
                time.sleep(.2)
        if args["action"] == "inventory":
            return inventory(blobs, refs, args)
        if args["action"] == "bind":
            return bind(root, cache, blobs, refs, args)
        return archive(root, cache, blobs, args)


def main():
    module = AnsibleModule(argument_spec=dict(
        action=dict(choices=["ensure", "bind", "inventory"], required=True),
        root=dict(required=True), version=dict(default=""), arch=dict(choices=["amd64", "arm64"]),
        kind=dict(choices=list(KINDS)), network=dict(type="bool", default=False),
        mirror=dict(default=""), ca=dict(default=""), seed=dict(default=""),
        hashes=dict(type="dict", default={}), owner=dict(default=""),
        limit_bytes=dict(type="int", default=0), reserve_bytes=dict(type="int", default=0)))
    try:
        result = run(module.params)
    except ValueError as error:
        module.fail_json(msg=str(error))
    except (OSError, KeyError, TypeError, EOFError, HTTPException):
        module.fail_json(msg="Media operation failed. Check POSIX storage, trusted pins, TLS and connectivity.")
    module.exit_json(**result)


if __name__ == "__main__":
    main()
