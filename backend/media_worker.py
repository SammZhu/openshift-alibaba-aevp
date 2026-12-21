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
from media_db import connect, DATABASES, projected
from media_store import claim, finish, renew, require
from releases import check, fields, parse, read, SHA
import release_io
import media_pool

LIMIT = 16 * 1024**3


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


def verify_stream(source,digest,pulse):
    sha=hashlib.sha256()
    last=time.monotonic()
    while chunk:=source.read(1024**2):
        sha.update(chunk)
        if time.monotonic()-last>10:
            pulse()
            last=time.monotonic()
    check(sha.hexdigest()==digest)


def verify_file(path, digest, pulse):
    check(path.is_absolute() and path.resolve(strict=True) == path)
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),"rb") as source:
        st = os.fstat(source.fileno())
        check(stat.S_ISREG(st.st_mode) and not st.st_mode & 0o022 and 0 < st.st_size <= LIMIT)
        return copy(source,digest,pulse)


class ExpiredTicket(Exception):
    pass


def object_get(spec, ticket, ca, output, pulse, partial):
    if not os.getenv("AEVP_MEDIA_DATABASE_FILE"):
        return transfer(spec,read(ticket,16384,True),ca,output,pulse,partial)
    for attempt in range(2):
        value=read(projected(ticket),16384)
        try:
            return transfer(spec,value,ca,output,pulse,partial)
        except ExpiredTicket:
            check(not attempt and read(projected(ticket),16384)!=value)


def transfer(spec, ticket, ca, output, pulse, partial):
    # The issuer supplies a short-lived GET URL. Preserve its exact request target.
    fields(spec,"store origin path digest")
    origin = urlsplit(spec["origin"])
    check(origin.scheme=="https" and origin.hostname and re.fullmatch("[A-Za-z0-9.-]+",origin.hostname)
          and "@" not in origin.netloc and spec["origin"]=="https://"+origin.netloc)
    path = spec["path"]
    check(re.fullmatch(r"/[A-Za-z0-9._/-]{1,1024}",path) and
          not {"",".",".."}.intersection(path[1:].split("/")))
    url = urlsplit(ticket.decode().strip())
    check(url.scheme=="https" and url.netloc==origin.netloc and url.path==path and not url.fragment and url.query)
    tls = ssl.create_default_context(cadata=read(ca,131072).decode() if ca else None)
    conn = http.client.HTTPSConnection(origin.hostname,origin.port or 443,context=tls,timeout=20)
    # A digest identifies the immutable bytes, including after ticket rotation.
    # Hold a non-blocking file lock across the transfer, never a database row lock.
    from fcntl import flock, LOCK_EX, LOCK_NB
    fd=os.open(partial,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    with os.fdopen(fd,"r+b") as stream:
        st=os.fstat(fd)
        check(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and st.st_uid==os.getuid()
              and not st.st_mode & 0o077)
        flock(fd,LOCK_EX|LOCK_NB)
        offset=stream.seek(0,2)
        check(offset<=LIMIT)
        headers={"Accept-Encoding":"identity"}
        if offset:
            headers["Range"]=f"bytes={offset}-"
        try:
            conn.request("GET",url.path+"?"+url.query,headers=headers)
            response=conn.getresponse()
            if response.status in (401,403) and os.getenv("AEVP_MEDIA_DATABASE_FILE"):
                raise ExpiredTicket()
            check(response.getheader("Content-Encoding","identity")=="identity"
                  and not response.getheader("Transfer-Encoding"))
            if response.status==416 and offset:
                # Crash between the final write and publication.
                stream.seek(0)
                try:
                    return copy(stream,spec["digest"],pulse,output)
                finally:
                    stream.truncate(0)
            length=int(response.getheader("Content-Length","0"))
            check(0<length<=LIMIT)
            if response.status==200:
                check(not response.getheader("Content-Range"))
                stream.seek(0)
                stream.truncate()
                offset=0
            else:
                total=offset+length
                check(response.status==206 and offset and total<=LIMIT
                      and response.getheader("Content-Range")==f"bytes {offset}-{total-1}/{total}")
            remaining=length
            while remaining:
                chunk=response.read(min(1024**2,remaining))
                if not chunk:
                    raise OSError("interrupted transfer")
                pulse()
                stream.write(chunk)
                remaining-=len(chunk)
            stream.flush()
            os.fsync(fd)
            stream.seek(0)
            try:
                return copy(stream,spec["digest"],pulse,output)
            except ValueError:
                stream.truncate(0)
                raise
        finally:
            conn.close()


def execute(account, folder, spec, worker, network=False, ticket="", ca="", refresh=False, fence=None, audit=False):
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
    for path in (root,volume,volume/"sha256",volume/"staging",volume/"partial"):
        directory(path)
    dest = volume/"sha256"/digest
    partial=volume/"partial"/digest
    backend = "OCI" if store == "OCI" else "PVC"
    def acquire(key, refresh=False):
        with connect(database) as db:
            return claim(db,key,digest,worker,refresh)

    token = acquire(backend, refresh=refresh or backend=="OCI" or not os.path.lexists(dest))
    if not token:
        with connect(database) as db:
            row = db.execute("""SELECT phase,generation FROM media_objects WHERE store=%s AND digest=%s
                                AND observed>clock_timestamp()-interval '1 hour'""",(backend,digest)).fetchone()
        if backend!="PVC" or not row or row[0]!="Ready":
            return "Busy"
        try:
            with connect(database) as db:
                if not db.execute("""SELECT 1 FROM media_objects WHERE store='PVC' AND digest=%s
                        AND phase='Ready' AND generation=%s FOR SHARE""",(digest,row[1])).fetchone():
                    return "Busy"
                verify_file(dest,digest,lambda: None)
                if not audit:
                    media_pool.record(db,dest,False)
        except (OSError, ValueError):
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
            # Only an approved batch may add bytes to a governed volume.
            check(not os.getenv("AEVP_MEDIA_POOL") or fence)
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
                    size = object_get(spec,ticket,ca,out,pulse,partial)
                out.flush()
                os.fchmod(out.fileno(),0o440)
                os.fsync(out.fileno())
            def publish():
                os.link(tmp,dest)
                partial.unlink(missing_ok=True)
                fd = os.open(dest.parent,os.O_DIRECTORY|os.O_RDONLY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
            result = "Published"
        with connect(database) as db:
            if fence:
                fence(db)
            finish(db,token,size,publish,manifest=store=="OCI")
            if not audit and backend == "PVC":
                media_pool.record(db,dest,result=="Published")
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


def rebuild(account, folder):
    """Relink missing content only from verified, tenant-local batch outputs."""
    database = DATABASES[account]
    root = Path(folder)
    volume = root/account
    cache = volume/"sha256"
    for path in (root,volume,cache):
        directory(path)
    restored = volume/"restored"
    count = 0
    if not os.path.lexists(restored):
        return count
    directory(restored)
    with connect(database) as db:
        db.execute("LOCK TABLE media_batches,media_objects IN SHARE ROW EXCLUSIVE MODE")
        require(not db.execute("""SELECT 1 FROM media_batches WHERE phase IN ('Queued','Running','Cancelling')
            UNION ALL SELECT 1 FROM media_objects WHERE phase='Claimed' AND deadline>clock_timestamp()""").fetchone())
        for ident, in db.execute("SELECT id FROM media_batches WHERE phase='Succeeded'"):
            tree = restored/ident
            if not os.path.lexists(tree):
                continue
            check(tree.resolve(strict=True)==tree and tree.is_dir())
            for path in tree.rglob("*"):
                check(not path.is_symlink())
                if path.is_dir():
                    continue
                st = path.lstat()
                check(path.resolve(strict=True)==path and stat.S_ISREG(st.st_mode)
                      and st.st_uid==os.getuid() and stat.S_IMODE(st.st_mode)==0o440 and 0<st.st_size<=LIMIT)
                with path.open("rb") as src:
                    h = hashlib.sha256()
                    while chunk:=src.read(1024**2):
                        h.update(chunk)
                key = h.hexdigest()
                dest = cache/key
                if not os.path.lexists(dest) and db.execute(
                        "SELECT 1 FROM media_objects WHERE store='PVC' AND digest=%s", (key,)).fetchone():
                    verify_file(path,key,lambda: None)
                    os.link(path,dest,follow_symlinks=False)
                    count += 1
    return count


def reconcile(account,folder,worker,source=None,domain=None):
    """Audit all published replicas or import one verified graph. Never delete bytes."""
    database=DATABASES[account]
    root=Path(folder)
    volume=root/account
    cache=volume/"sha256"
    for path in (root,volume,cache):
        directory(path)
    if source:
        import readiness
        report=readiness.reports()["payload"]
        stamp,graphs=readiness.inventory(report)
        check(stamp==report["inventory"] and source.is_absolute() and source.resolve(strict=True)==source)
        wanted={key:source/path for key,(_,path) in graphs[domain].items()}
    else:
        with connect(database) as db:
            wanted={key:cache/key for key, in db.execute("SELECT digest FROM media_objects WHERE store='PVC'")}
        wanted.update({p.name:p for p in cache.iterdir() if re.fullmatch(SHA,p.name)})
    counts=dict(Verified=0,Busy=0,Failed=0)
    for key,candidate in sorted(wanted.items()):
        try:
            status=execute(account,root,dict(store="PVC",digest=key,source=str(candidate)),worker,refresh=True,audit=not source)
            counts["Busy" if status=="Busy" else "Verified"]+=1
        except (ValueError,OSError):
            counts["Failed"]+=1
    return counts


if __name__=="__main__":
    try:
        if sys.argv[1] in ("audit","import","rebuild"):
            mode,account,folder,worker,source,domain=sys.argv[1:]
            repaired=rebuild(account,folder) if mode=="rebuild" else 0
            counts=reconcile(account,folder,worker,Path(source) if mode=="import" else None,domain)
            counts["Relinked"]=repaired
            print(json.dumps(counts))
            sys.exit(1 if counts["Failed"] or counts["Busy"] else 0)
        account, folder, config, worker, network, ticket, ca = sys.argv[1:]
        policy=parse(read(config))
        if os.environ.get("AEVP_MEDIA_DATABASE_FILE"):
            check((network=="yes")==(policy["store"]!="PVC"))
            if policy["store"]=="PVC":
                check(Path(policy["source"]).resolve(strict=True).is_relative_to("/media/source"))
            if network=="yes" and policy["store"]=="OCI":
                with tempfile.NamedTemporaryFile() as private:
                    private.write(read(projected(ticket),16384))
                    private.flush()
                    status=execute(account,folder,policy,worker,True,Path(private.name).resolve(),ca)
            else:
                status=execute(account,folder,policy,worker,network=="yes",ticket,ca)
        else:
            status=execute(account,folder,policy,worker,network=="yes",ticket,ca)
        print(json.dumps(dict(status=status)))
    except Exception:
        sys.exit("Media verification failed. Check access, pinned digest, shared volume and lease.")
