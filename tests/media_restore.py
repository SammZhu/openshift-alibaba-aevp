"""Unpack only the fixed-size synthetic stream into a fresh regression instance."""
import hashlib
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0,str(Path("backend").resolve()))
import media_pool
import media_worker

source,root = map(lambda name: Path(name).resolve(),sys.argv[1:3])
assert source.parent==Path.cwd()/"artifacts" and source.name.startswith("media-regression-")
assert root==Path(os.environ["PGHOST"]).resolve() and root.name.startswith("aevp-recovery-")
assert not (source/"data/postmaster.pid").exists()
mode = sys.argv[3]
assert mode in ("local","ssh")
metrics = json.loads((source/"measurements.json").read_bytes())
transfer = time.monotonic_ns()
start = int((source/"transfer-start").read_text())
assert start>int((source/"outage").read_text()) and transfer>start
pack = root/"incoming.pack"
count = metrics["files"]
assert 10000<=count<=100000 and pack.stat().st_size==4096*count
assert not pack.samefile(source/"inventory.pack")
os.umask(0o077)
stage = root/"pending-inventory"
cache,links = stage/"sha256",stage/"restored"
cache.mkdir(parents=True)
links.mkdir()
h = hashlib.sha256()
with pack.open("rb") as stream:
    for i in range(count):
        data = stream.read(4096)
        key = hashlib.sha256(data).hexdigest()
        assert data==hashlib.sha256(i.to_bytes(8,"big")).digest()*128
        h.update(data)
        with (cache/key).open("xb") as out:
            out.write(data)
        if i%10==0:
            os.link(cache/key,links/key)
    assert not stream.read(1)
assert h.hexdigest()==(source/"pack.sha256").read_text()
unpacked = time.monotonic_ns()
assert media_pool.usage(stage)["sha256"]==metrics["bytes"]
assert len(list(links.iterdir()))==metrics["hardlinks"]
for file in links.iterdir():
    assert file.samefile(cache/file.name)
assert sum(media_worker.verify_file(p,p.name,lambda:None) for p in cache.iterdir())==metrics["bytes"]
stage.rename(root/"recovered-inventory")
done = time.monotonic_ns()
metrics.update(json.loads((root/"stream.json").read_text()),transport=mode,transferSeconds=round((transfer-start)/1e9,4),
               restoreSeconds=round((unpacked-transfer)/1e9,4),rehashSeconds=round((done-unpacked)/1e9,4),
               restoredFiles=count)
(root/"full.json").write_text(json.dumps(metrics))
print(json.dumps(metrics))
