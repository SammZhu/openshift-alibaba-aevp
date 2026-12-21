"""Bounded read-only sources and fenced publication to the offline Operator file store."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import ssl
import stat
import sys
import tempfile
import time
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"persistence"))
from ledger import connect
from media_store import claim, finish, renew, require
from releases import check, fields, parse, read, SHA
import release_io

LIMIT = 512 * 1024**2
DATABASES = {"north":"aevp_a1","south":"aevp_b2"}


def directory(path):
    check(path.is_absolute() and path.resolve() == path and path != Path("/"))
    path.mkdir(exist_ok=True, mode=0o750)
    info = path.lstat()
    check(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o022)


def copy(source, digest, pulse, output=None):
    sha = hashlib.sha256()
    size = 0
    while chunk := source.read(1024*1024):
        pulse()
        size += len(chunk)
        check(size <= LIMIT)
        sha.update(chunk)
        if output:
            output.write(chunk)
    check(size > 0 and sha.hexdigest() == digest)
    return size


def verify_file(path, digest, pulse):
    check(path.is_absolute() and path.resolve(strict=True) == path)
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),"rb") as source:
        st = os.fstat(source.fileno())
        check(stat.S_ISREG(st.st_mode) and not st.st_mode & 0o022 and 0 < st.st_size <= LIMIT)
        return copy(source,digest,pulse)


def object_get(spec, ticket, ca, output, pulse):
    # The issuer supplies a short-lived GET URL. Preserve its exact request target.
    fields(spec,"store origin path digest")
    origin = urlsplit(spec["origin"])
    check(origin.scheme=="https" and origin.hostname and re.fullmatch("[A-Za-z0-9.-]+",origin.hostname)
          and "@" not in origin.netloc and spec["origin"]=="https://"+origin.netloc)
    path = spec["path"]
    check(re.fullmatch(r"/[A-Za-z0-9._/-]{1,1024}",path) and
          not {"",".",".."}.intersection(path[1:].split("/")))
    url = urlsplit(read(ticket,16384,True).decode().strip())
    check(url.scheme=="https" and url.netloc==origin.netloc and url.path==path and not url.fragment and url.query)
    tls = ssl.create_default_context(cadata=read(ca,131072).decode() if ca else None)
    conn = http.client.HTTPSConnection(origin.hostname,origin.port or 443,context=tls,timeout=20)
    try:
        conn.request("GET",url.path+"?"+url.query,headers={"Accept-Encoding":"identity"})
        response = conn.getresponse()
        check(response.status==200 and response.getheader("Content-Encoding","identity")=="identity"
              and not response.getheader("Content-Range"))
        length = response.getheader("Content-Length")
        check(not length or 0 < int(length) <= LIMIT)
        size = copy(response,spec["digest"],pulse,output)
        check(not length or size == int(length))
        return size
    finally:
        conn.close()


def execute(account, folder, spec, worker, network=False, ticket="", ca=""):
    database = DATABASES[account]
    store, digest = spec["store"], spec["digest"]
    check(re.fullmatch(SHA,digest) and store in ("PVC","OSS","S3","OCI"))
    if store == "PVC":
        fields(spec,"store digest source")
    elif store in ("OSS","S3"):
        fields(spec,"store origin path digest")
    else:
        fields(spec,"store origin repository domain version arch digest")
        check(network)
    root = Path(folder)
    volume = root/account
    for path in (root,volume,volume/"sha256",volume/"staging"):
        directory(path)
    dest = volume/"sha256"/digest
    backend = "OCI" if store == "OCI" else "PVC"
    def acquire(key, refresh=False):
        with connect(database) as db:
            return claim(db,key,digest,worker,refresh)

    token = acquire(backend, refresh=backend=="OCI" or not os.path.lexists(dest))
    if not token:
        with connect(database) as db:
            row = db.execute("""SELECT phase,generation FROM media_objects WHERE store=%s AND digest=%s
                                AND observed>clock_timestamp()-interval '1 hour'""",(backend,digest)).fetchone()
        if backend!="PVC" or not row or row[0]!="Ready":
            return "Busy"
        try:
            verify_file(dest,digest,lambda: None)
        except Exception:
            # Do not report a locally corrupted replica as verified.
            with connect(database) as db:
                db.execute("""UPDATE media_objects SET phase='Failed',observed=NULL,size_bytes=NULL
                              WHERE store='PVC' AND digest=%s AND generation=%s AND phase='Ready'""",(digest,row[1]))
            raise
        return "Reused"

    leases = [token]
    last = time.monotonic()

    def pulse():
        nonlocal last
        if time.monotonic()-last >= 20:
            with connect(database) as db:
                for active in leases:
                    renew(db,active)
            last = time.monotonic()

    tmp = None
    try:
        publish = None
        if store=="OCI":
            config = {k:v for k,v in spec.items() if k!="store"}
            config["digest"] = "sha256:"+digest
            release_io.mirror(config,ca,ticket)
            size = None
            result = "ManifestVerified"
        elif os.path.lexists(dest):
            size = verify_file(dest,digest,pulse)
            result = "Reused"
        else:
            if store=="PVC":
                candidate = Path(spec["source"])
                check(candidate.is_absolute() and candidate.resolve(strict=True)==candidate)
            else:
                check(network)
                # One PVC lease covers all object sources for the same content.
                with connect(database) as db:
                    remote = claim(db,store,digest,worker,refresh=True)
                    require(remote)
                leases.append(remote)
            with tempfile.NamedTemporaryFile(dir=volume/"staging",delete=False) as out:
                tmp = Path(out.name)
                if store=="PVC":
                    with os.fdopen(os.open(candidate,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),"rb") as source:
                        st = os.fstat(source.fileno())
                        check(stat.S_ISREG(st.st_mode) and not st.st_mode & 0o022 and 0 < st.st_size <= LIMIT)
                        size = copy(source,digest,pulse,out)
                else:
                    size = object_get(spec,ticket,ca,out,pulse)
                out.flush()
                os.fchmod(out.fileno(),0o440)
                os.fsync(out.fileno())
            def publish():
                os.link(tmp,dest)
                fd = os.open(dest.parent,os.O_DIRECTORY|os.O_RDONLY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
            result = "Published"
        with connect(database) as db:
            finish(db,token,size,publish,manifest=store=="OCI")
            for active in leases[1:]:
                finish(db,active,size)
        return result
    except Exception:
        from repository import Conflict
        for active in leases:
            try:
                with connect(database) as db:
                    finish(db,active)
            except Conflict:
                pass
        raise
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


if __name__=="__main__":
    try:
        account, folder, config, worker, network, ticket, ca = sys.argv[1:]
        status = execute(account,folder,parse(read(config)),worker,network=="yes",ticket,ca)
        print(json.dumps(dict(status=status)))
    except Exception:
        sys.exit("Media verification failed. Check access, pinned digest, shared volume and lease.")
