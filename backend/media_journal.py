"""Small crash-safe records on a trusted POSIX volume with coherent advisory locks."""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import stat
import tempfile

import releases as r


def private(path):
    st = path.lstat()
    r.check(path.is_absolute() and path.resolve(strict=True)==path and stat.S_ISDIR(st.st_mode)
            and st.st_uid==os.getuid() and stat.S_IMODE(st.st_mode)==0o700)
    return path


def sync(path):
    fd = os.open(path,os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


@contextmanager
def locked(path):
    fd = os.open(private(path),os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def load(path,account,kind):
    private(path.parent)
    record = r.parse(r.read(path,65536,private=True))
    r.check(record["tenant"]==account and record["format"]=="aevp-"+kind+"/v1")
    return record


def store(path,record):
    private(path.parent)
    data = r.encode(record)
    r.check(len(data)<=65536)
    if os.path.lexists(path):
        prior = r.parse(r.read(path,65536,private=True))
        r.check(prior["tenant"]==record["tenant"] and prior["format"]==record["format"])
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as out:
        tmp = Path(out.name)
        try:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
            os.replace(tmp,path)
            sync(path.parent)
        finally:
            tmp.unlink(missing_ok=True)
