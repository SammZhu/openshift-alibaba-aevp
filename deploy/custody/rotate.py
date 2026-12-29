"""No deletion. Fail closed on low capacity or an incomplete reopen."""
import os, time, subprocess, shutil, fcntl
from pathlib import Path
from probe_agent import HERE,require
folder=Path('audit')
log=folder/'aevp.jsonl'
def capacity():
    free=shutil.disk_usage(folder).free
    total=sum(p.stat().st_size for p in folder.iterdir() if p.is_file())
    require(free>=4*1024**3 and total<1024**3 and not (HERE/'rotate.pending').exists())
    if free<8*1024**3 or total>=768*1024**2:
        print('WARNING audit capacity')
def reopen():
    subprocess.run(['podman','kill','--signal','HUP','aevp-bao'],check=True,stdout=subprocess.DEVNULL)
    for _ in range(20):
        time.sleep(.5)
        if log.exists() and log.stat().st_mode&0o777==0o600:
            return
    raise RuntimeError('audit reopen')
def rotate(now,signal=reopen,limit=32*1024**2):
    pending=HERE/'rotate.pending'
    if pending.exists():
        signal()
        pending.unlink()
    require(log.is_file() and not log.is_symlink())
    stamp=HERE/'audit-start'
    if not stamp.exists(): stamp.touch()
    if log.stat().st_size>=limit or (log.stat().st_size and now-stamp.stat().st_mtime>=86400):
        target=folder/('aevp-'+str(time.time_ns())+'.jsonl')
        pending.touch(exist_ok=False)
        log.rename(target)
        stamp.touch()
        signal()
        pending.unlink()
    capacity()
if __name__=='__main__':
    with (HERE/'rotate.lock').open('a') as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        rotate(time.time())
