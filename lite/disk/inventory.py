"""Emit aggregate logical bytes only, under rootless podman unshare."""
import json
import os
import subprocess
import tempfile
from pathlib import Path


def size(path):
    return int(subprocess.check_output(['du', '-sx', '--apparent-size', '-B1', '--', path]).split()[0])


def aggregate(base, prefixes, volumes, measure=size):
    if not base.is_absolute() or base.resolve(strict=True) != base or base == Path('/'):
        raise ValueError('invalid archive root')
    if not prefixes or len(set(prefixes)) != len(prefixes):
        raise ValueError('explicit replica identifiers required')
    expected = {prefix + suffix for prefix in prefixes for suffix in ('-database', '-portal-data')}
    items = [Path(v['Mountpoint']) for v in volumes if v['Name'] in expected]
    backups = [p.parent for p in base.glob('*-pre.*/before.tar') if p.is_file()]
    caches = list(base.glob('release*/cache.*/cache.tar'))
    if len(items) != len(expected) or not backups:
        raise RuntimeError('inventory incomplete')
    for path in items + backups + caches:
        if path.resolve(strict=True) != path or path == Path('/'):
            raise ValueError('unexpected link or root')
    return [[len(backups), sum(map(measure, backups))],
            [len(prefixes), sum(map(measure, items))],
            [len(caches), sum(map(measure, caches))]]


if __name__ == '__main__':
    home = Path(__file__).parent
    config = json.loads((home / 'sources.json').read_bytes())
    volumes = json.loads(subprocess.check_output(['podman', 'volume', 'ls', '--format', 'json']))
    view = aggregate(Path(config['archive_root']), config['replicas'], volumes)
    target = home / 'inventory'
    with tempfile.NamedTemporaryFile(dir=target, delete=False, mode='w') as out:
        json.dump(view, out)
        out.flush()
        os.fchmod(out.fileno(), 0o644)
    os.replace(out.name, target / 'counts')
