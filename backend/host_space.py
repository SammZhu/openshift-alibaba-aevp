"""Restricted primitive used only by the local Podman management play."""
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import fcntl
import time
import re

from workspace_guard import directory, FLAGS, require

ROOT = Path("/mnt/aevp")
NAMES = ("media", "cache", "work")
MARKER = ".aevp-lite-v1"


def manage(action, approval=""):
    require(action in ("initialize", "plan", "repair"))
    fd = os.open(ROOT, FLAGS)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        info = os.fstat(fd)
        require(info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700)
        files = set(os.listdir(fd))
        if not files and action == "initialize":
            marker = os.open(MARKER, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600, dir_fd=fd)
            with os.fdopen(marker, "wb") as out:
                out.write(os.urandom(32))
            for name in NAMES:
                directory(fd, "host", "init", None, name)
            return dict(changed=True, initialized=True)
        require(MARKER in files and files <= set(NAMES) | {MARKER})
        marker = os.open(MARKER, os.O_NOFOLLOW | os.O_RDONLY | os.O_NONBLOCK, dir_fd=fd)
        with os.fdopen(marker, "rb") as src:
            meta = os.fstat(marker)
            require(stat.S_ISREG(meta.st_mode) and meta.st_uid == info.st_uid and meta.st_nlink == 1
                    and stat.S_IMODE(meta.st_mode) == 0o600 and meta.st_size == 32)
            secret = src.read(32)
        items = {name: directory(fd, "host", "plan", None, name) for name in NAMES}
        now = int(time.time())
        if action == "repair":
            require(re.fullmatch(r"[0-9]{10}-[a-f0-9]{64}", approval))
            issued = int(approval.split("-")[0])
            require(0 <= now-issued < 600)
        else:
            issued = now
        token = str(issued) + "-" + hashlib.sha256(secret + json.dumps([issued, items], sort_keys=True).encode()).hexdigest()
        drift = {name: row["state"] for name, row in items.items() if row["state"] != "Ready"}
        if action == "repair":
            require(drift and approval == token)
            # chmod before mkdir, as mkdir invalidates the parent metadata.
            for name in drift:
                if drift[name] == "Permissions":
                    directory(fd, "host", "repair", items[name]["digest"], name)
            for name in drift:
                if drift[name] == "Missing":
                    os.mkdir(name, 0o700, dir_fd=fd)
            require(all(directory(fd, "host", "plan", None, name)["state"] == "Ready" for name in NAMES))
            # Rotate the marker so the approval cannot be reused if identical drift recurs.
            marker = os.open(MARKER, os.O_NOFOLLOW | os.O_WRONLY | os.O_NONBLOCK, dir_fd=fd)
            try:
                new = os.fstat(marker)
                require(new.st_ino == meta.st_ino and new.st_dev == meta.st_dev and new.st_nlink == 1)
                require(os.write(marker, os.urandom(32)) == 32)
            finally:
                os.close(marker)
            return dict(changed=True, repaired=list(drift))
        require(action != "initialize" or not drift)
        return dict(changed=False, changes=drift, approval=token if drift else None)
    finally:
        os.close(fd)


if __name__ == "__main__":
    print(json.dumps(manage(*sys.argv[1:])))
