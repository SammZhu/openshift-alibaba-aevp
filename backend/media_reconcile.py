"""Read-only comparison against each domain of the same authenticated file graph."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time

import media_handoff as handoff
import media_worker
from releases import check


def scan(tenant,domain,source,trust):
    body,graph,_ = handoff.contract(tenant,domain)
    handoff.authenticate(source,trust,body)
    root = source/"objects"
    actual = {path.name for path in root.iterdir()}
    missing = graph.keys()-actual
    extra = actual-graph.keys()
    bad = set()
    verified = set()
    stamps = {}
    for key in graph.keys() & actual:
        path = root/key
        try:
            before = path.lstat()
            check(media_worker.verify_file(path,key,lambda:None)==graph[key][0])
            stamps[key] = before.st_dev,before.st_ino,before.st_ctime_ns
            verified.add(key)
        except (OSError,ValueError):
            bad.add(key)
    for key,stamp in stamps.items():
        st = (root/key).lstat()
        check(stamp==(st.st_dev,st.st_ino,st.st_ctime_ns))
    check(actual=={path.name for path in root.iterdir()})
    handoff.authenticate(source,trust,body)
    check(handoff.contract(tenant,domain)[0]==body)
    counts = dict(expected=len(graph),valid=len(verified),missing=len(missing),extra=len(extra),corrupt=len(bad))
    # Unexpected names are untrusted. Emit a stable identifier, never a path.
    diff = dict(missing=sorted(missing),corrupt=sorted(bad),
                extra=sorted(name if re.fullmatch("[0-9a-f]{64}",name) else
                             "name:"+hashlib.sha256(os.fsencode(name)).hexdigest() for name in extra))
    return body["inventory"],counts,set(graph),verified,diff


def compare(tenant,public,apsara,trust):
    check(not public.samefile(apsara) and not (public/"objects").samefile(apsara/"objects"))
    checked = int(time.time())
    a,left,keys1,valid1,diff1 = scan(tenant,"public",public,trust)
    b,right,keys2,valid2,diff2 = scan(tenant,"apsara",apsara,trust)
    check(a==b)
    common = keys1 & keys2
    return dict(format="aevp-reconcile/v2",differences=dict(public=diff1,apsara=diff2),tenant=tenant,inventory=a,checked=checked,
                public=left,apsara=right,common=len(common),both=len(valid1 & valid2),
                consistent=all(not (r["missing"]+r["extra"]+r["corrupt"]) for r in (left,right)))


if __name__=="__main__" and sys.argv[1]=="save":
    dest,public,apsara = map(Path,sys.argv[2:])
    check(dest.is_absolute() and dest.resolve()==dest and dest.parent.stat().st_uid==os.getuid()
          and not dest.parent.stat().st_mode & 0o022 and not any(dest.is_relative_to(p) for p in (public,apsara)))
    data = base64.b64decode(sys.stdin.buffer.read(24*1024**2).strip(),validate=True)
    check(len(data)<=16*1024**2 and json.loads(data)["format"]=="aevp-reconcile/v2")
    with os.fdopen(os.open(dest,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),"wb") as out:
        out.write(data)
elif __name__=="__main__":
    print(json.dumps(compare(sys.argv[1],*map(Path,sys.argv[2:]))))
