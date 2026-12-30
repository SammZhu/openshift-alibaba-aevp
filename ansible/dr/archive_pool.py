"""Publish immutable, encrypted DR bundles only. Never mount the DR workspace."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

MOUNT = '/opt/aevp-archives'


def mounted(portal):
    mounts = json.loads(subprocess.check_output(
        ['podman','inspect','--format','{{json .Mounts}}',portal]))
    for item in mounts:
        if item['Destination'] == MOUNT:
            path = Path(item['Source'])
            if item['RW'] or item['Type'] != 'bind' or not (path/'policy.json').is_file():
                raise ValueError('invalid archive mount')
            return path
    return None


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1048576), b''):
            h.update(block)
    return h.hexdigest()


def publish(pool, source, batch, expected=None, reserve=0):
    if not re.fullmatch('dr-[a-f0-9]{24}',batch):
        raise ValueError('invalid batch')
    if source.is_symlink() or source.parent.is_symlink() or not source.is_file():
        raise ValueError('invalid source')
    dest = pool/(batch+'.zip')
    if dest.is_symlink():
        raise ValueError('invalid target')
    if dest.exists() and expected is None:
        return 0  # dispatch checks the served digest before enabling download
    checksum = digest(source)
    if expected is not None and expected != checksum:
        raise ValueError('source integrity')
    if dest.exists():
        if digest(dest) != checksum:
            raise ValueError('archive conflict')
        return 0
    size = source.stat().st_size
    if not size or shutil.disk_usage(pool).free < size + reserve:
        raise ValueError('empty source or insufficient space')
    with tempfile.NamedTemporaryFile(dir=pool) as tmp:
        with source.open('rb') as stream:
            shutil.copyfileobj(stream,tmp,1048576)
        tmp.flush()
        os.fsync(tmp.fileno())
        if digest(Path(tmp.name)) != checksum:
            raise ValueError('copy integrity')
        os.fchmod(tmp.fileno(),0o444)
        os.link(tmp.name,dest)
    return size


def migrate(exports,pool,manifest,keep,reserve):
    if not 1 <= keep <= 20 or reserve < 0 or pool.is_symlink() or exports.is_symlink():
        raise ValueError('invalid policy')
    rows = json.loads(manifest.read_text())
    if not rows or set(rows) != {p.parent.name for p in exports.glob('*/portable.zip')}:
        raise ValueError('inventory mismatch')
    if any(p.name != 'policy.json' and p.name not in {b+'.zip' for b in rows}
           or p.is_symlink() or not p.is_file() for p in pool.iterdir()):
        raise ValueError('unexpected volume contents')
    total = 0
    for b,h in rows.items():
        if not re.fullmatch('[0-9a-f]{64}',h):
            raise ValueError('invalid checksum')
        total += publish(pool,exports/b/'portable.zip',b,h,reserve)
    with tempfile.NamedTemporaryFile(dir=pool,delete=False,mode='w') as tmp:
        json.dump(dict(keep=keep,reserve=reserve),tmp)
        tmp.flush()
        os.fsync(tmp.fileno())
        os.fchmod(tmp.fileno(),0o444)
    os.replace(tmp.name,pool/'policy.json')
    print(json.dumps(dict(copied=total,verified=len(rows))))


if __name__ == '__main__':
    migrate(*map(Path,sys.argv[1:4]),*map(int,sys.argv[4:6]))
