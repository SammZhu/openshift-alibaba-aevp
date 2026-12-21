"""File-descriptor operations on the fixed, private deployment directory only."""
import hashlib
import json
import os
from pathlib import Path
import stat
import sys

ROOT = Path("/opt/aevp/artifacts/web")
FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def require(valid):
    if not valid:
        raise ValueError("unsafe workspace")


def inspect(account, operation="plan", expected=None):
    require(account in ("north", "south") and operation in ("plan", "init", "repair"))
    require(ROOT.resolve(strict=True) == ROOT)
    parent = os.open(ROOT, FLAGS)
    try:
        tenant = os.open(account, FLAGS, dir_fd=parent)
        try:
            for fd in (parent, tenant):
                info = os.fstat(fd)
                require(info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700)
            return directory(tenant, account, operation, expected)
        finally:
            os.close(tenant)
    finally:
        os.close(parent)


def directory(tenant, account, operation, expected, name="deployments"):
    owner = os.fstat(tenant)
    try:
        fd = os.open(name, FLAGS, dir_fd=tenant)
    except FileNotFoundError:
        fd = None
    try:
        fingerprint = [account, name, owner.st_dev, owner.st_ino, owner.st_mtime_ns if account == 'host' else owner.st_ctime_ns]
        state = "Missing"
        if fd is not None:
            info = os.fstat(fd)
            require(info.st_uid == os.getuid() and info.st_dev == owner.st_dev)
            mode = stat.S_IMODE(info.st_mode)
            require(mode & 0o700 == 0o700 and not mode & 0o7000)
            fingerprint.extend([info.st_ino, info.st_mtime_ns if account == 'host' else info.st_ctime_ns, mode])
            state = "Ready" if mode == 0o700 else "Permissions"
        token = hashlib.sha256(json.dumps(fingerprint).encode()).hexdigest()
        if operation == "repair":
            require(token == expected and state != "Ready")
            if fd is not None:
                os.fchmod(fd, 0o700)
        if fd is None and operation in ("init", "repair"):
            os.mkdir(name, mode=0o700, dir_fd=tenant)
        return dict(state=state, digest=token)
    finally:
        if fd is not None:
            os.close(fd)


def report(account):
    try:
        return inspect(account)
    except (OSError, ValueError):
        return dict(state="Blocked", digest=None)


if __name__ == "__main__":
    account, operation, *params = sys.argv[1:]
    before = inspect(account, operation, *params)
    after = inspect(account)
    require(operation != "repair" or after["state"] == "Ready")
    print(json.dumps(dict(changed=before != after, state=after["state"])))
