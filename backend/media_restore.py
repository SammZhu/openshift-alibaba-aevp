"""Read ordinary tar records by content. Never extract archive paths or trust member names."""
import contextlib
import hashlib
import os
from pathlib import Path
import stat
import sys
import tarfile
import tempfile

import media_worker as worker
import media_batch as batch
from media_store import require


@contextlib.contextmanager
def archive(item):
    path=Path(item["path"])
    require(path.resolve(strict=True)==path)
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NONBLOCK|os.O_NOFOLLOW),"rb") as stream:
        st=os.fstat(stream.fileno())
        require(stat.S_ISREG(st.st_mode) and not st.st_mode & 0o022)
        yield stream
        after=os.fstat(stream.fileno())
        require((st.st_size,st.st_mtime_ns,st.st_ctime_ns)==(after.st_size,after.st_mtime_ns,after.st_ctime_ns))


def members(stream):
    with tarfile.open(fileobj=stream,mode="r|") as tar:
        for number,entry in enumerate(tar):
            require(number<500000 and not entry.name.startswith("/") and ".." not in entry.name.split("/")
                    and not entry.sparse and len(entry.name)<4096)
            if entry.isdir():
                continue
            require(entry.isfile() and 0<=entry.size<=worker.LIMIT)
            yield entry.size,tar.extractfile(entry)


def process(mode,account,root,ident,node):
    require(mode in ("validate","restore","verify"))
    database=worker.DATABASES[account]
    layout={}
    dependencies={}
    cfg,graph,stamp,_,_=batch.compile_batch(account,layout,dependencies)
    def fence(db):
        batch.checkpoint(db,ident,node,lock=True)
    def progress(count=None):
        with worker.connect(database) as db:
            return batch.checkpoint(db,ident,node,count)
    with worker.connect(database) as db:
        revision,reserved,done,_=batch.checkpoint(db,ident,node)
        require(revision==stamp)
        stages={"validate":("Dispatch","Validate"),"restore":("Validated","Restore"),"verify":("Restored","Verify")}
        batch.transition(db,ident,node,*stages[mode])
        need=batch.budget(db,root,cfg,graph)
        if mode=="verify":
            require(done==len(graph) and not need["missing"])
            volume=root/account
            restored=volume/"restored"
            worker.directory(restored)
            # Layout is derived solely from signed keys and the validated tool catalog.
            with tempfile.TemporaryDirectory(dir=restored) as tmp:
                staging=Path(tmp)
                for relative,key in layout.items():
                    source=volume/"sha256"/key
                    require(source.resolve(strict=True)==source and source.is_file())
                    target=staging/relative
                    target.parent.mkdir(mode=0o750,parents=True,exist_ok=True)
                    os.link(source,target,follow_symlinks=False)
                fence(db)
                require(not os.path.lexists(restored/ident))
                with db.cursor() as cursor:
                    cursor.executemany("INSERT INTO media_dependencies VALUES (%s,%s,%s,%s)",
                        ((ident,name,domain,key) for (name,domain),keys in dependencies.items() for key in keys))
                staging.rename(restored/ident)
                batch.transition(db,ident,node,"Verify","Complete")
            return
        require(need["peak"]<=reserved and not need["shortfall"])
    if mode=="validate":
        for item in cfg["archives"]:
            with archive(item) as stream:
                worker.verify_stream(stream,item["sha256"],progress)
                if item["sha256"] in graph:
                    require(stream.tell()==graph[item["sha256"]])
                    continue
                stream.seek(0)
                for _ in members(stream):
                    pass
        with worker.connect(database) as db:
            batch.transition(db,ident,node,"Validate","Validated")
        return
    require(mode=="restore" and done==0)
    volume=root/account
    for path in (root,volume,volume/"sha256",volume/"staging"):
        worker.directory(path)
    left=dict(graph)

    def publish(key,path):
        progress()
        outcome=worker.execute(account,root,dict(store="PVC",digest=key,source=str(path)),node,
                               refresh=True,fence=fence)
        require(outcome in ("Published","Reused"))
        left.pop(key)
        progress(len(graph)-len(left))

    for key in list(left):
        cached=volume/"sha256"/key
        if os.path.lexists(cached):
            publish(key,cached)
    for item in cfg["archives"]:
        if not left:
            break
        if item["sha256"] in graph:
            if item["sha256"] in left:
                publish(item["sha256"],Path(item["path"]))
            continue
        sizes=set(left.values())
        with archive(item) as stream:
            worker.verify_stream(stream,item["sha256"],progress)
            stream.seek(0)
            for size,source in members(stream):
                if not left:
                    break
                if size not in sizes:
                    continue
                h=hashlib.sha256()
                progress()
                with tempfile.NamedTemporaryFile(dir=volume/"staging") as temp:
                    while chunk:=source.read(1024**2):
                        h.update(chunk)
                        temp.write(chunk)
                    temp.flush()
                    key=h.hexdigest()
                    if key in left:
                        require(left[key]==size)
                        publish(key,Path(temp.name))
    require(not left)
    with worker.connect(database) as db:
        batch.transition(db,ident,node,"Restore","Restored")


if __name__=="__main__":
    try:
        mode,tenant,folder,task,owner=sys.argv[1:]
        process(mode,tenant,Path(folder),task,owner)
    except Exception:
        sys.exit("Media checkpoint failed. Recheck approval, archive chain, inventory and capacity.")
