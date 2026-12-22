"""Measure physical files in a new disposable directory, never a customer volume."""
import hashlib
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0,str(Path("backend").resolve()))
import media_pool
import media_worker

lab = Path(sys.argv[1]).resolve()
assert lab.parent==Path.cwd()/"artifacts" and lab.name.startswith("media-regression-")
count = int(sys.argv[2])
assert 10000<=count<=100000
root = lab/"file-benchmark"
cache = root/"sha256"
cache.mkdir(parents=True)
links = root/"restored"
links.mkdir()
start = time.monotonic()
for i in range(count):
    data = hashlib.sha256(i.to_bytes(8,"big")).digest()*128
    path = cache/hashlib.sha256(data).hexdigest()
    with path.open("xb") as file:
        file.write(data)
    if i%10==0:
        os.link(path,links/path.name)
write = time.monotonic()-start
start = time.monotonic()
usage = media_pool.usage(root)
scan = time.monotonic()-start
assert usage["sha256"]==count*4096 and usage["restored"]==0
start = time.monotonic()
verified = sum(media_worker.verify_file(path,path.name,lambda:None) for path in cache.iterdir())
elapsed = time.monotonic()-start
assert verified==usage["sha256"]
result = dict(files=count,bytes=verified,hardlinks=(count+9)//10,writeSeconds=round(write,4),
              scanSeconds=round(scan,4),verifySeconds=round(elapsed,4))
(lab/"measurements.json").write_text(json.dumps(result))

# Fixed-size synthetic objects, with a deterministic order and hardlink layout.
# No SQL dumps, installation files, keys or external paths enter this stream.
h = hashlib.sha256()
with (lab/"inventory.pack").open("xb") as out:
    for i in range(count):
        key = hashlib.sha256(hashlib.sha256(i.to_bytes(8,"big")).digest()*128).hexdigest()
        data = (cache/key).read_bytes()
        assert len(data)==4096 and hashlib.sha256(data).hexdigest()==key
        if i%10==0:
            assert (links/key).samefile(cache/key)
        h.update(data)
        out.write(data)
    out.flush()
    os.fsync(out.fileno())
(lab/"pack.sha256").write_text(h.hexdigest())
print(json.dumps(dict(result,packDigest=h.hexdigest())))
