"""Fenced, resumable copy of a pinned pack between two mounted filesystems."""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import time

import media_journal as j
import media_share
import releases as r

CHUNK = 8*1024**2
LEASE = 120
LABEL = r"[a-z0-9][a-z0-9-]{0,47}"


def view(state):
    size,offset,epoch = (state[k] for k in ("size","offset","epoch"))
    r.check(all(type(n) is int for n in (size,offset,epoch,state["until"]))
            and 0<=offset<=size<2**53 and 0<epoch<2**53
            and state["status"] in ("Running","Paused","Complete"))
    return dict(size=size,offset=offset,epoch=epoch,status=state["status"],
                expired=state["status"]=="Running" and time.time()>=state["until"])


def regular(path,expected=None):
    st = path.lstat()
    r.check(path.is_absolute() and path.resolve(strict=True)==path and stat.S_ISREG(st.st_mode)
            and not st.st_mode & 0o022)
    if expected is None:
        r.check(st.st_uid==os.getuid() and st.st_nlink==1 and not st.st_mode & 0o077)
    else:
        r.check(st.st_size==expected)


def verify(file,state,source=None):
    regular(file)
    size = state["size"] if source is None else state["offset"]
    r.check(file.stat().st_size>=size and file.stat().st_size<=state["size"])
    digest = hashlib.sha256()
    with file.open("rb") as stream:
        for pos in range(0,size,CHUNK):
            n = min(CHUNK,size-pos)
            data = stream.read(n)
            r.check(len(data)==n)
            if source is None:
                digest.update(data)
            else:
                r.check(data==source.read(n))
    if source is None:
        r.check(digest.hexdigest()==state["sha"])


def run(action,params,token="",receipt=""):
    tenant,name,host,base,src,size,sha,expected,rate,batch = params
    r.check(tenant in ("north","south") and re.fullmatch(LABEL,name) and re.fullmatch(LABEL,host)
            and re.fullmatch(r.SHA,sha))
    size,expected,rate,batch = map(int,(size,expected,rate,batch))
    r.check(0<size<2**53 and 1<=rate<=512 and 1<=batch<=1024)
    root = j.private(Path(base))/(tenant+"-"+name)
    source = Path(src)
    r.check(source.is_absolute() and not source.is_relative_to(root))
    if action=="claim":
        root.mkdir(mode=0o700,exist_ok=True)
        j.sync(root.parent)
    journal,part,final = root/"progress",root/"partial",root/"pack"
    scope = r.digest([tenant,name,src,size,sha])
    def authorize_peer():
        media_share.check_receipt(Path(receipt),tenant,media_share.scope(tenant,name,base,src,size,sha),state.get("node"))
    with j.locked(root):
        if not os.path.lexists(journal):
            r.check(action=="claim" and not any(root.iterdir()) and not expected)
            regular(source,size)
            state = dict(format="aevp-copy/v1",tenant=tenant,size=size,sha=sha,
                         scope=scope,offset=0,epoch=0,until=0,host=host)
        else:
            state = j.load(journal,tenant,"copy")
            view(state)
            r.check(state["scope"]==scope and state["size"]==size and state["sha"]==sha)
        if action=="claim":
            node = media_share.probe.node()
            if receipt or state.get("shared") or host!=state["host"] or (state["epoch"] and state.get("node")!=node):
                authorize_peer()
                state["shared"] = True
            if state.get("status")=="Complete":
                verify(final,state)
                return view(state)
            r.check(time.time()>=state["until"] and (expected==state["epoch"] or
                    (expected==0 and host==state["host"] and state.get("status")=="Paused")))
            if os.path.lexists(final):
                r.check(state["offset"]==size and not os.path.lexists(part))
                verify(final,state)
                state.update(status="Complete",until=0)
                j.store(journal,state)
                return view(state)
            regular(source,size)
            if os.path.lexists(part):
                with source.open("rb") as stream:
                    verify(part,state,stream)
            else:
                r.check(state["offset"]==0)
            capability = secrets.token_hex(24)
            state.update(host=host,node=node,epoch=state["epoch"]+1,token=r.digest(capability),
                         until=int(time.time())+LEASE,status="Running")
            j.store(journal,state)
            return dict(view(state),token=capability)

        def fence():
            r.check(state["status"]=="Running" and state["host"]==host and state["token"]==r.digest(token)
                    and state["node"]==media_share.probe.node()
                    and time.time()<state["until"])
        fence()
        if action=="finish":
            if state["offset"]==size:
                verify(part,state)
                # This lock excludes takeover throughout verification and publication.
                r.check(not os.path.lexists(final))
                part.rename(final)
                j.sync(root)
                state["status"]="Complete"
            else:
                state["status"]="Paused"
            state.update(until=0)
            j.store(journal,state)
            return view(state)
        r.check(action=="copy")
    for _ in range(batch):
        with j.locked(root):
            state = j.load(journal,tenant,"copy")
            r.check(state["scope"]==scope)
            fence()
            pos = state["offset"]
            if pos==size:
                break
            regular(source,size)
            with source.open("rb") as stream:
                stream.seek(pos)
                data = stream.read(min(CHUNK,size-pos))
                r.check(len(data)==min(CHUNK,size-pos))
            if not os.path.lexists(part):
                r.check(pos==0)
                os.close(os.open(part,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600))
                j.sync(root)
            regular(part)
            r.check(pos<=part.stat().st_size<=pos+len(data))
            with part.open("r+b") as out:
                out.seek(pos)
                start = time.monotonic()
                for index in range(0,len(data),262144):
                    chunk = data[index:index+262144]
                    r.check(out.write(chunk)==len(chunk))
                    time.sleep(max(0,(out.tell()-pos)/(rate*1024**2)-(time.monotonic()-start)))
                out.flush()
                os.fsync(out.fileno())
            fence()
            state.update(offset=pos+len(data),until=int(time.time())+LEASE)
            j.store(journal,state)
    return view(state)


if __name__=="__main__":
    print(json.dumps(run(sys.argv[1],sys.argv[2:],sys.stdin.read().strip(),os.getenv("AEVP_SHARE_RECEIPT",""))))
