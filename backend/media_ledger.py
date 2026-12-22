"""Reconcile a dedicated, externally mounted append-only ledger with signed archive records."""
import json
import os
from pathlib import Path
import re
import sys

import media_custody as custody
import media_journal as j
import releases as r


def records(directory,tenant):
    j.private(directory)
    names = sorted(p.name for p in directory.iterdir() if p.name.endswith(".entry"))
    r.check(len(names)<=101000)
    entries = []
    previous = None
    for n,name in enumerate(names,1):
        r.check(name==f"{n:06}.entry")
        row = j.load(directory/name,tenant,"ledger")
        r.fields(row,"format tenant index previous anchor key")
        r.check(type(row["index"]) is int and row["index"]==n and row["previous"]==previous
                and all(re.fullmatch(r.SHA,row[k]) for k in ("anchor","key")))
        previous = r.digest(row)
        entries.append(row)
    return entries


def state(directory,tenant,anchor,public):
    entries = records(directory,tenant)
    r.check(entries and entries[-1]["anchor"]==anchor and entries[-1]["key"]==public)
    return len(entries)


def reconcile(root,directory,tenant,trust,previous,action,approved):
    r.check(tenant in ("north","south") and action in ("preview","register","recover")
            and (previous=="first" or re.fullmatch(r.SHA,previous))
            and not root.is_relative_to(directory) and not directory.is_relative_to(root))
    with j.locked(root),j.locked(directory):
        rows = records(directory,tenant)
        last = rows[-1]["anchor"] if rows else "first"
        path = root/(tenant+".latest")
        local = r.digest(j.load(path,tenant,"anchor")) if os.path.lexists(path) else "first"
        # A crash after persisting a seal may leave the publication pointer behind.
        heads = set()
        parents = set()
        for seal in root.glob("*.seal"):
            packet = j.load(seal,tenant,"anchor")
            r.check(seal.stem==r.digest(packet))
            heads.add(seal.stem)
            parents.add(packet["proof"]["body"]["previous"])
        r.check(len(heads-parents)==1)
        target, = heads-parents
        chain = []
        checked = custody.archive_view(root,tenant,trust,target,chain=chain,candidate=True)
        replay = last==target
        if replay:
            r.check(previous in (target,rows[-2]["anchor"] if len(rows)>1 else "first"))
        else:
            r.check(previous==last)
        # The first entry adopts an independently approved snapshot. No gaps thereafter.
        offset = 0 if replay else 1
        r.check(len(rows)+offset<=len(chain) and
                all((row["anchor"],row["key"])==chain[i+offset] for i,row in enumerate(reversed(rows))))
        parent = chain[1][0] if len(chain)>1 else "first"
        r.check(local==target or (local==parent and previous==parent and not replay))
        result = dict(checked,registered=replay,sequence=len(rows),pointerPending=local!=target)
        if action=="preview":
            return result
        r.check(approved==target)
        if action=="register":
            r.check(local==target)
        if local!=target:
            j.store(path,j.load(root/(target+".seal"),tenant,"anchor"))
        if not replay:
            n = len(rows)+1
            row = dict(format="aevp-ledger/v1",tenant=tenant,index=n,anchor=target,key=chain[0][1],
                       previous=r.digest(rows[-1]) if rows else None)
            dest = directory/f"{n:06}.entry"
            r.check(not os.path.lexists(dest))
            j.store(dest,row)
        return dict(result,sequence=state(directory,tenant,target,chain[0][1]),
                    registered=True,pointerPending=False,changed=not replay)


if __name__=="__main__":
    root,directory,tenant,trust,previous,action,approved = sys.argv[1:]
    print(json.dumps(reconcile(Path(root),Path(directory),tenant,trust,previous,action,approved)))
