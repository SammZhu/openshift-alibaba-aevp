"""Synthetic pack primitives. Ansible selects phases, transport, retries and destination."""
import hashlib
import json
import os
from pathlib import Path
import sys
import time

CHUNK = 16*1024**2
BLOCK = 256*1024


def split(lab,root,digest):
    pack = lab/"inventory.pack"
    assert pack.is_file() and not pack.is_symlink() and 40960000<=pack.stat().st_size<=409600000
    sha = hashlib.sha256()
    parts = []
    (root/"parts").mkdir()
    with pack.open("rb") as source:
        while data:=source.read(CHUNK):
            sha.update(data)
            name = f"{len(parts):03d}.part"
            with (root/"parts"/name).open("xb") as out:
                out.write(data)
            parts.append(dict(name=name,sha256=hashlib.sha256(data).hexdigest(),size=len(data)))
    assert sha.hexdigest()==digest
    (root/"chunks.json").write_text(json.dumps(parts))
    print(json.dumps(parts))


def receive(root,part,rate,interrupt):
    index = int(part)
    chunk = json.loads((root/"chunks.json").read_text())[index]
    name = chunk["name"]
    assert name==f"{index:03d}.part" and 1<=rate<=512
    src = root/"parts"/name
    dest = root/"inventory.partial"
    offset = index*CHUNK
    assert src.is_file() and not src.is_symlink()
    assert not dest.is_symlink()
    with src.open("rb") as source, dest.open("r+b" if dest.exists() else "xb+") as output:
        size = output.seek(0,2)
        assert offset<=size<=offset+chunk["size"]
        # Compare the existing prefix with the authenticated source, even after an unclean exit.
        output.seek(offset)
        start = time.monotonic()
        copied = 0
        while output.tell()<size:
            buf = output.read(min(BLOCK,size-output.tell()))
            assert buf and buf==source.read(len(buf))
        while buf:=source.read(BLOCK):
            copied += len(buf)
            time.sleep(max(0,start+copied/(rate*1024**2)-time.monotonic()))
            output.write(buf)
            if interrupt and copied>=CHUNK//2:
                output.flush()
                os.fsync(output.fileno())
                os._exit(75)
        output.flush()
        os.fsync(output.fileno())
        assert output.tell()==offset+chunk["size"]
    print(size-offset)


def finish(root,digest,rate,transport,resumed):
    parts = json.loads((root/"chunks.json").read_text())
    path = root/"inventory.partial"
    if transport=="ssh":
        with path.open("xb") as out:
            for part in parts:
                data = (root/"returned"/part["name"]).read_bytes()
                assert len(data)==part["size"] and hashlib.sha256(data).hexdigest()==part["sha256"]
                out.write(data)
            out.flush()
            os.fsync(out.fileno())
    assert not path.is_symlink()
    with path.open("rb") as stream:
        sha = hashlib.sha256()
        for part in parts:
            data = stream.read(part["size"])
            assert hashlib.sha256(data).hexdigest()==part["sha256"]
            sha.update(data)
        assert not stream.read(1) and sha.hexdigest()==digest
    os.link(path,root/"incoming.pack")
    path.unlink()
    (root/"stream.json").write_text(json.dumps(dict(rateMiB=int(rate),parts=len(parts),resumedBytes=int(resumed))))


if __name__=="__main__":
    mode,location,*args = sys.argv[1:]
    os.umask(0o077)
    root = Path(location).resolve(strict=True)
    assert root==Path(os.environ["PGHOST"]).resolve() and root.name.startswith("aevp-recovery-")
    if mode=="split":
        lab = Path(args[0]).resolve()
        assert lab.parent==Path.cwd()/"artifacts" and lab.name.startswith("media-regression-")
        split(lab,root,args[1])
    elif mode=="receive":
        receive(root,args[0],int(args[1]),args[2]=="cut")
    else:
        assert mode=="finish"
        finish(root,*args)
