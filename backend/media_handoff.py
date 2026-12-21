"""Bounded file primitives for the Ansible dual-domain handoff. No database access."""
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
from releases import check, encode, fields, parse, read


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


def verify(source, trust, body, graph):
    directory(source)
    directory(source/"objects")
    check({p.name for p in source.iterdir()}=={"objects","transfer.json"})
    check({p.name for p in (source/"objects").iterdir()}==set(graph))
    packet = parse(read(source/"transfer.json"))
    fields(packet,"body signature")
    check(encode(packet["body"])==encode(body))
    public = serialization.load_pem_public_key(read(trust,4096))
    check(isinstance(public,Ed25519PublicKey))
    anchor = serialization.load_pem_public_key(read(os.environ["AEVP_READINESS_TRUST"],4096))
    check(isinstance(anchor,Ed25519PublicKey) and anchor.public_bytes_raw()!=public.public_bytes_raw())
    public.verify(bytes.fromhex(packet["signature"]),encode(body))
    for key,(size,_) in graph.items():
        check(worker.verify_file(source/"objects"/key,key,lambda: None)==size)


def operate(action,tenant,domain,source,trust,output=None,signer=None):
    body,graph,layout = contract(tenant,domain)
    directory(source)
    if action in ("verify","rebuild"):
        verify(source,trust,body,graph)
        if action=="verify":
            return body
    check(action in ("export","rebuild"))
    directory(output.parent)
    check(output.name not in ("",".","..") and output.is_absolute() and output.resolve()==output)
    check(output.parent.stat().st_uid==os.getuid() and not os.path.lexists(output)
          and not output.is_relative_to(source) and not source.is_relative_to(output)
          and shutil.disk_usage(output.parent).free > body["bytes"])
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        staging = Path(tmp)
        if action=="export":
            check(not signer.is_relative_to(source) and not signer.is_relative_to(output))
            private = serialization.load_pem_private_key(read(signer,8192,private=True),password=None)
            check(isinstance(private,Ed25519PrivateKey) and signer.stat().st_mode & 0o077 == 0)
            (staging/"objects").mkdir(mode=0o700)
            for key,(size,name) in graph.items():
                clone(source/name,staging/"objects"/key,key,size)
            packet = dict(body=body,signature=private.sign(encode(body)).hex())
            (staging/"transfer.json").write_bytes(encode(packet))
            verify(staging,trust,body,graph)
        else:
            first = {}
            for name,key in layout.items():
                dest = staging/name
                dest.parent.mkdir(parents=True,mode=0o700,exist_ok=True)
                if key in first:
                    os.link(first[key],dest)
                else:
                    clone(source/"objects"/key,dest,key,graph[key][0])
                    first[key]=dest
            # The requested final directory is itself public or apsara.
            staging = staging/domain
        check(contract(tenant,domain)[0]==body and not os.path.lexists(output))
        staging.rename(output)
    return body


def publish(src,dest):
    directory(src)
    directory(dest.parent)
    check(dest.parent.stat().st_uid==os.getuid() and src.parent==dest.parent and src.name.startswith(".aevp-restore-")
          and {f.name for f in src.iterdir()}==set(readiness.DOMAINS)
          and not os.path.lexists(dest) and dest.name not in (".",".."))
    src.rename(dest)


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
        if sys.argv[1]=="publish":
            publish(*map(Path,sys.argv[2:]))
            sys.exit(0)
        if sys.argv[1]=="attest":
            attest(sys.argv[2],*map(Path,sys.argv[3:]))
            sys.exit(0)
        mode,tenant,domain,src,trust,dest,private = sys.argv[1:]
        print(json.dumps(operate(mode,tenant,domain,Path(src),Path(trust),Path(dest),Path(private))))
    except Exception:
        sys.exit("Rejected handoff. Check trust, domain, tenant, freshness, capacity and immutable paths.")
