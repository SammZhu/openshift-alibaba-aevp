"""Bounded file primitives for the Ansible dual-domain handoff. No database access."""
from collections import Counter
import fcntl
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

import media_worker as worker
import readiness
from releases import digest, check, encode, fields, parse, read


def contract(tenant, domain):
    check(tenant in worker.DATABASES and domain in readiness.DOMAINS)
    report = readiness.reports()["payload"]
    paths = {}
    stamp, graphs = readiness.inventory(report, paths)
    check(set(graphs)==set(readiness.DOMAINS) and "apsara/provenance/capa.json" in paths)
    graph = graphs[domain]
    check(all(0 < size <= worker.LIMIT for size,_ in graph.values()))
    body = dict(format="aevp-transfer/v1",tenant=tenant,domain=domain,inventory=stamp,
                arch=report["platform"],release=report["releases"][domain],
                version=report["versions"][domain],objects=len(graph),
                bytes=sum(size for size,_ in graph.values()))
    return body,graph,{name:key for name,key in paths.items() if name.startswith(domain+"/")}


def directory(path):
    check(path.is_absolute() and path.resolve(strict=True)==path and path.is_dir()
          and not path.stat().st_mode & 0o022)


def clone(src, dest, key, size):
    check(src.resolve(strict=True)==src and not dest.exists())
    fd = os.open(src,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as source, dest.open("xb") as target:
        st = os.fstat(fd)
        check(stat.S_ISREG(st.st_mode) and not st.st_mode & 0o022 and st.st_size==size)
        check(worker.copy(source,key,lambda: None,target)==size)
        target.flush()
        os.fchmod(target.fileno(),0o440)
        os.fsync(target.fileno())


def authenticate(source, trust, body):
    directory(source)
    directory(source/"objects")
    check({p.name for p in source.iterdir()}=={"objects","transfer.json"})
    packet = parse(read(source/"transfer.json"))
    fields(packet,"body signature")
    check(encode(packet["body"])==encode(body))
    public = serialization.load_pem_public_key(read(trust,4096))
    check(isinstance(public,Ed25519PublicKey))
    anchor = serialization.load_pem_public_key(read(os.environ["AEVP_READINESS_TRUST"],4096))
    check(isinstance(anchor,Ed25519PublicKey) and anchor.public_bytes_raw()!=public.public_bytes_raw())
    public.verify(bytes.fromhex(packet["signature"]),encode(body))


def verify(source, trust, body, graph):
    authenticate(source,trust,body)
    check({p.name for p in (source/"objects").iterdir()}==set(graph))
    for key,(size,_) in graph.items():
        check(worker.verify_file(source/"objects"/key,key,lambda: None)==size)


def operate(action,tenant,domain,source,trust,output=None,signer=None):
    body,graph,layout = contract(tenant,domain)
    directory(source)
    if action=="verify":
        verify(source,trust,body,graph)
        return body
    check(action=="export")
    directory(output.parent)
    check(output.name not in ("",".","..") and output.is_absolute() and output.resolve()==output)
    check(output.parent.stat().st_uid==os.getuid() and not os.path.lexists(output)
          and not output.is_relative_to(source) and not source.is_relative_to(output)
          and shutil.disk_usage(output.parent).free > body["bytes"])
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        staging = Path(tmp)
        check(not signer.is_relative_to(source) and not signer.is_relative_to(output))
        private = serialization.load_pem_private_key(read(signer,8192,private=True),password=None)
        check(isinstance(private,Ed25519PrivateKey) and signer.stat().st_mode & 0o077 == 0)
        (staging/"objects").mkdir(mode=0o700)
        for key,(size,name) in graph.items():
            clone(source/name,staging/"objects"/key,key,size)
        packet = dict(body=body,signature=private.sign(encode(body)).hex())
        (staging/"transfer.json").write_bytes(encode(packet))
        verify(staging,trust,body,graph)
        check(contract(tenant,domain)[0]==body and not os.path.lexists(output))
        staging.rename(output)
    return body


def sync_dir(folder):
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def inspect_tree(root, layout, graph, complete):
    expected = {root/name for name in layout}
    dirs = {parent for p in expected for parent in p.parents if root in parent.parents}
    found = set()
    links = Counter()
    expected_links = {}
    for path in root.rglob("*"):
        st = path.lstat()
        check(st.st_uid == os.getuid() and not path.is_symlink())
        if path.is_dir():
            check(path in dirs)
            directory(path)
        else:
            check(path in expected and stat.S_ISREG(st.st_mode) and stat.S_IMODE(st.st_mode)==0o440)
            key = layout[str(path.relative_to(root))]
            check(worker.verify_file(path,key,lambda: None)==graph[key][0])
            found.add(path)
            node = (st.st_dev,st.st_ino)
            links[node] += 1
            expected_links[node] = st.st_nlink
    check(links == expected_links)
    if complete:
        check(found==expected)
        for folder in sorted(dirs, key=lambda p: -len(p.parts)):
            sync_dir(folder)
        sync_dir(root)


def receive(action,tenant,domain,source,trust,dest,stamp):
    directory(dest.parent)
    check(dest.parent.stat().st_uid==os.getuid() and not os.path.lexists(dest) and dest.name not in ("",".","..")
          and dest.resolve()==dest and not dest.is_relative_to(source))
    stage = dest.parent/(".aevp-restore-"+digest([tenant,stamp,dest.name]))
    lock = os.open(dest.parent,os.O_DIRECTORY | os.O_RDONLY)
    try:
        fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
        check(not os.path.lexists(dest))
        check(not stage.is_relative_to(source) and not source.is_relative_to(stage))
        stage.mkdir(mode=0o700,exist_ok=True)
        directory(stage)
        check(stage.stat().st_uid==os.getuid() and not stage.stat().st_mode & 0o077)
        if action=="publish":
            check({p.name for p in stage.iterdir()}==set(readiness.DOMAINS))
            for name in readiness.DOMAINS:
                body,graph,layout = contract(tenant,name)
                check(body["inventory"]==stamp)
                directory(stage/name)
                inspect_tree(stage/name,{k.split("/",1)[1]:v for k,v in layout.items()},graph,True)
            check(not os.path.lexists(dest))
            sync_dir(stage)
            stage.rename(dest)
            sync_dir(dest.parent)
            return {}
        check(action=="rebuild")
        body,graph,layout = contract(tenant,domain)
        check(body["inventory"]==stamp)
        verify(source,trust,body,graph)
        root = stage/domain
        root.mkdir(mode=0o700,exist_ok=True)
        directory(root)
        layout = {k.split("/",1)[1]:v for k,v in layout.items()}
        # A crash may leave exactly one unpublished copy. Never follow or truncate it.
        tmp = stage/".partial"
        if os.path.lexists(tmp):
            st = tmp.lstat()
            check(stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and st.st_nlink==1)
            tmp.unlink()
        inspect_tree(root,layout,graph,False)
        first = {key:root/name for name,key in layout.items() if (root/name).exists()}
        check(shutil.disk_usage(stage).free > sum(graph[k][0] for k in graph if k not in first))
        for name,key in layout.items():
            path = root/name
            if path.exists():
                continue
            path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
            if key in first:
                os.link(first[key],path)
            else:
                clone(source/"objects"/key,tmp,key,graph[key][0])
                tmp.rename(path)
                first[key]=path
            sync_dir(path.parent)
        inspect_tree(root,layout,graph,True)
        check(contract(tenant,domain)[0]==body)
        return body
    finally:
        os.close(lock)


def attest(tenant, public, apsara, trust):
    from ledger import connect
    from psycopg.types.json import Jsonb
    rows = [operate("verify",tenant,domain,src,trust)
            for domain,src in (("public",public),("apsara",apsara))]
    check(rows[0]["inventory"]==rows[1]["inventory"])
    with connect(worker.DATABASES[tenant]) as db:
        db.execute("""INSERT INTO media_transfers(inventory,receipt) VALUES (%s,%s)
            ON CONFLICT(inventory) DO UPDATE SET verified=clock_timestamp(),receipt=excluded.receipt""",
            (rows[0]["inventory"],Jsonb(rows)))


if __name__=="__main__":
    try:
        if sys.argv[1] in ("publish","rebuild"):
            mode,tenant,domain,src,trust,dest,stamp = sys.argv[1:]
            print(json.dumps(receive(mode,tenant,domain,Path(src),Path(trust),Path(dest),stamp)))
            sys.exit(0)
        if sys.argv[1]=="attest":
            attest(sys.argv[2],*map(Path,sys.argv[3:]))
            sys.exit(0)
        mode,tenant,domain,src,trust,dest,private = sys.argv[1:]
        print(json.dumps(operate(mode,tenant,domain,Path(src),Path(trust),Path(dest),Path(private))))
    except Exception:
        sys.exit("Rejected handoff. Check trust, domain, tenant, freshness, capacity and immutable paths.")
