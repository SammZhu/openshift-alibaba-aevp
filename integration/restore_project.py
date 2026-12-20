"""Restore a signed shallow Git snapshot into a fresh, private, offline directory."""
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"backend"))
from delivery import INDEX, LIMIT, LOCK, fingerprint, regular, require, verify


def restore(raw, destination):
    require(fingerprint(raw)==json.loads(INDEX.read_bytes()))
    pins=json.loads(LOCK.read_bytes())
    expected={"alibaba-openshift":pins["source"],**{pins[k]["repo"]:pins[k]["commit"] for k in ("capa","csi")}}
    root=Path(destination)
    require(root.is_absolute() and root.resolve()==root and root.parent.stat().st_uid==os.getuid()
            and not root.parent.stat().st_mode & 0o077)
    root.mkdir(mode=0o700)
    env=dict(PATH=os.environ["PATH"],HOME=str(root),GIT_CONFIG_NOSYSTEM="1",GIT_CONFIG_GLOBAL=os.devnull,
             GIT_TERMINAL_PROMPT="0",GIT_NO_REPLACE_OBJECTS="1",GIT_CEILING_DIRECTORIES=str(root))
    with tarfile.open(fileobj=io.BytesIO(raw),mode="r:") as archive:
        for member in archive:
            parts=member.name.split("/")
            if parts[0]=="revisions":
                require(len(parts)==2 and parts[1] in expected)
                continue
            require(parts[0] in expected and all(x.lower()!=".git" for x in parts))
            path=root/member.name
            path.parent.mkdir(parents=True,exist_ok=True)
            with path.open("xb") as f:
                f.write(archive.extractfile(member).read())
            path.chmod(member.mode)
        for repo,commit in expected.items():
            path=root/repo
            def git(*args,data=None):
                return subprocess.check_output(["git",*args],cwd=path,input=data,env=env,timeout=60).strip()
            git("init","--quiet","--template=","--object-format=sha1")
            git("add","-f","--all")
            body=archive.extractfile("revisions/"+repo).read()
            require(body.splitlines()[0]==b"tree "+git("write-tree"))
            require(git("hash-object","-w","-t","commit","--stdin",data=body).decode()==commit)
            (path/".git/shallow").write_text(commit+"\n")
            git("update-ref","--no-deref","HEAD",commit)
            require(not git("status","--porcelain","--untracked-files=all"))
    return expected


if __name__=="__main__":
    archive,signature,trust,destination=sys.argv[1:]
    receipt=verify(archive,signature,trust)
    raw=regular(archive,LIMIT)
    require(sha256(raw).hexdigest()==receipt["archive"])
    print(json.dumps(restore(raw,destination)))
