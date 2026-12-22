"""Exercise prefix, per-segment and whole-pack guards without using the active lab."""
import hashlib
import json
from pathlib import Path
import tempfile
import time

from media_stream import receive, finish


def reject(fn):
    try:
        fn()
    except (AssertionError,FileExistsError):
        return
    raise AssertionError("accepted changed bytes or reused a published destination")


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    (root/"parts").mkdir()
    data = b"a"*524288
    sha = hashlib.sha256(data).hexdigest()
    (root/"parts/000.part").write_bytes(data)
    (root/"chunks.json").write_text(json.dumps([dict(name="000.part",sha256=sha,size=len(data))]))
    partial = root/"inventory.partial"
    partial.write_bytes(b"wrong")
    reject(lambda: receive(root,0,2,False))
    assert partial.read_bytes()==b"wrong"
    partial.write_bytes(data[:262144])
    start = time.monotonic()
    receive(root,0,2,False)
    assert time.monotonic()-start>=0.12
    reject(lambda: finish(root,"0"*64,2,"local",262144))
    partial.write_bytes(data[:-1]+b"b")
    reject(lambda: finish(root,sha,2,"local",262144))
    assert not (root/"incoming.pack").exists()
    partial.write_bytes(data)
    finish(root,sha,2,"local",262144)
    assert (root/"incoming.pack").read_bytes()==data
    partial.write_bytes(data)
    reject(lambda: finish(root,sha,2,"local",0))
print("PASS: paced prefix recovery, changed prefix, segment and pack rejection, no overwrite")
