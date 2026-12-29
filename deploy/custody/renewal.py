"""Offline operator rotation. Management authority never belongs to the issuer."""
import json
import os
import time
from probe_agent import HERE, require, api
from issuer_setup import PATH


def remaining(path, now):
    days = (path.stat().st_mtime + 30*86400 - now) / 86400
    if days <= 7:
        print('WARNING issuer rotation due', int(days), 'days')
    require(0 < days <= 30)
    return days


def replace(root, path, verify, call=api):
    old = json.loads(path.read_text())
    pending = path.with_suffix('.pending')
    retired = path.with_suffix('.retired')
    require(not retired.exists() and not pending.exists())
    with pending.open('x') as out:
        os.fchmod(out.fileno(), 0o600)
        data = call(PATH+'/secret-id', root, {})['data']
        require(data['secret_id_ttl'] == 2592000)
        new = dict(old, secret_id=data['secret_id'])
        json.dump(new, out)
        out.flush()
        os.fsync(out.fileno())
    verify(new)
    os.link(path, retired)
    os.replace(pending, path)
    fd = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    call(PATH+'/secret-id/destroy', root, {'secret_id':old['secret_id']})
    retired.unlink()


if __name__ == '__main__':
    import fcntl, sys
    from dispatch import issue, consume
    from rotate import capacity
    os.umask(0o077)
    with (HERE/'dispatch.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        capacity()
        replace(sys.stdin.read().strip(), HERE/'issuer.private', lambda m: consume(issue(m)))
        print('rotation verified')
