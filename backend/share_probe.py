"""Standard-library peer probe for Ansible. Never opens a customer pack for writing."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import time


def check(condition):
    if not condition:
        raise ValueError("shared volume check failed")


def node():
    path = Path("/etc/machine-id")
    if path.is_file():
        value = path.read_text().strip()
        check(re.fullmatch("[0-9a-f]{32}",value))
    else:
        value = os.uname().nodename
    return hashlib.sha256(value.encode()).hexdigest()


def facts(root,source,size):
    st = root.lstat()
    check(root.is_absolute() and root.resolve(strict=True)==root and stat.S_ISDIR(st.st_mode)
          and st.st_uid==os.getuid() and stat.S_IMODE(st.st_mode)==0o700)
    st = source.lstat()
    check(source.is_absolute() and source.resolve(strict=True)==source and stat.S_ISREG(st.st_mode)
          and not st.st_mode & 0o022 and st.st_size==size>0 and shutil.disk_usage(root).free>=size)
    with source.open("rb") as pack:
        first = pack.read(65536)
        pack.seek(max(0,size-65536))
        return hashlib.sha256(first+pack.read(65536)).hexdigest()


def wait(path):
    deadline = time.monotonic()+60
    while not path.exists():
        check(time.monotonic()<deadline)
        time.sleep(.15)


def run(side,base,src,size,nonce):
    check(re.fullmatch("[a-f0-9]{32}",nonce) and side in ("primary","peer"))
    root = Path(base)
    fingerprint = facts(root,Path(src),int(size))
    folder = root/(".probe-"+nonce)
    if side=="primary":
        folder.mkdir(mode=0o700)
    else:
        wait(folder)
    check(folder.resolve()==folder and folder.lstat().st_uid==os.getuid()
          and stat.S_IMODE(folder.lstat().st_mode)==0o700)
    fd = os.open(folder,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    def put(name):
        tmp = folder/(name+".tmp")
        with os.fdopen(os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as f:
            f.write((nonce+fingerprint).encode())
            f.flush()
            os.fsync(f.fileno())
        tmp.rename(folder/name)
        os.fsync(fd)
    def see(name):
        path = folder/name
        wait(path)
        check(path.resolve()==path and path.is_file() and path.read_bytes()==(nonce+fingerprint).encode())
    try:
        if side=="primary":
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            put("held")
            see("blocked")
            fcntl.flock(fd,fcntl.LOCK_UN)
            put("released")
            see("acquired")
        else:
            see("held")
            try:
                fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:
                put("blocked")
            else:
                raise ValueError("lock is not shared")
            see("released")
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            put("acquired")
    finally:
        os.close(fd)
    print(json.dumps(dict(node=node(),uid=os.getuid(),sample=fingerprint,nonce=nonce,checked=int(time.time()))))


if __name__=="__main__":
    run(*sys.argv[1:])
