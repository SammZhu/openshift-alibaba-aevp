"""Isolated capacity sampler. Only a kernel compare-and-share ioctl mutates extents."""
import fcntl
import hashlib
import json
import os
import secrets
import stat
import struct
import sys
import tarfile
import time
from contextlib import ExitStack
from pathlib import Path

POOL = Path('/pool')
IPC = Path('/ipc')
STATE = Path('/state/guard.json')
MIB = 1024**2
INTERVALS = (0, 300, 900, 3600)


def require(ok):
    if not ok:
        raise ValueError()


def publish(path, obj):
    tmp = path.with_name('.' + secrets.token_hex(16))
    with tmp.open('x') as out:
        json.dump(obj, out)
        out.flush()
        os.fsync(out.fileno())
    os.replace(tmp, path)


def capacity():
    v = os.statvfs(POOL)
    return dict(total=v.f_blocks*v.f_frsize, free=v.f_bavail*v.f_frsize,
                used=v.f_frsize*(v.f_blocks-v.f_bfree))


def digest(f):
    f.seek(0)
    return hashlib.file_digest(f, 'sha256').hexdigest()


def inspect_cache(stack, writable=False):
    # Deployment supplies a dedicated flat cache mount. Never follow nested paths.
    folder = stack.enter_context(Directory(POOL/'cache'))
    files, matches, seen, identity = [], [], {}, []
    for name in sorted(os.listdir(folder)):
        if not name.endswith('.tar'):
            continue
        mode = os.O_RDWR if writable else os.O_RDONLY
        fd = os.open(name, mode | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
        f = stack.enter_context(os.fdopen(fd, 'r+b' if writable else 'rb'))
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        s = os.fstat(fd)
        require(stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and
                s.st_dev == POOL.stat().st_dev and s.st_uid == os.geteuid())
        files.append(f)
        identity.append((name,s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,digest(f)))
        f.seek(0)
        with tarfile.open(fileobj=f, mode='r:') as archive:
            for m in archive:
                if not m.isfile() or not m.name.endswith('.zip') or m.sparse:
                    continue
                pos = (m.offset_data+4095)//4096*4096
                end = (m.offset_data+m.size)//4096*4096
                require(end <= s.st_size)
                while pos < end:
                    length = min(16*MIB,end-pos)
                    f.seek(pos)
                    block = f.read(length)
                    require(len(block)==length)
                    key = (pos,length,hashlib.sha256(block).digest())
                    src = seen.setdefault(key,f)
                    if src is not f:
                        matches.append((src,f,pos,length))
                    pos += length
    stamp = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    return files, identity, matches, stamp


class Directory:
    def __init__(self,path):
        self.path = path

    def __enter__(self):
        self.fd = os.open(self.path,os.O_NOFOLLOW|os.O_DIRECTORY|os.O_RDONLY)
        return self.fd

    def __exit__(self,*args):
        os.close(self.fd)


def measure(name):
    return count_tree(POOL/name)


def count_tree(path):
    with Directory(path) as fd:
        names=os.listdir(fd)
        size=0
        for n in names:
            meta=os.stat(n,dir_fd=fd,follow_symlinks=False)
            if stat.S_ISREG(meta.st_mode):
                size+=meta.st_size
            elif stat.S_ISDIR(meta.st_mode):
                size+=count_tree(Path('/proc/self/fd')/str(fd)/n)[1]
        return [len(names),size]


def event(s,msg):
    s['events'] = [[int(time.time()),msg]] + s['events'][:29]


def sample(s):
    v = capacity()
    percent = 100*v['used']/v['total']
    warn,critical,_ = s['policy']
    level = '严重' if percent >= critical else '预警' if percent >= warn else '正常'
    if level != s.get('level'):
        event(s,'容量状态 · '+level)
    if s['fixture']:
        groups=[measure(d) for d in ('cache','backups','replicas')]
    else:
        inventory=Path('/inventory/counts')
        require(time.time()-inventory.stat().st_mtime < 900)
        groups=[measure('cache'),*json.loads(inventory.read_bytes())]
    s.update(v,level=level,at=int(time.time()),groups=groups)


def operate(s,r):
    op = r['op']
    require(r['role']=={'policy':'reviewer','approve':'reviewer','scan':'engineer',
                         'plan':'engineer','run':'engineer'}[op])
    if op=='policy':
        a,b,c = r['values']
        require(all(type(x)==int for x in (a,b,c)) and 1<=a<b<=100 and
                (c in INTERVALS or (s['fixture'] and c==10)))
        s.update(policy=[a,b,c])
        event(s,'复核员更新巡检策略')
    elif op=='scan':
        event(s,'工程师手动巡检')
    else:
        require(s['enabled'])
        p = s.get('plan')
        if op!='plan':
            require(p and p['id']==r['id'] and p['until']>time.time())
        if op=='approve':
            require(not p['approved'] and p['author']!=r['actor'])
            p.update(approved=True)
            event(s,'复核员批准 · '+p['id'])
        else:
            if op=='run':
                require(p['approved'] and p['author']==r['actor'])
                s['plan']=None
                publish(STATE,s)
            with ExitStack() as stack:
                files,identity,matches,stamp = inspect_cache(stack,op=='run')
                if op=='plan':
                    size = sum(m[-1] for m in matches) if s.get('done')!=stamp else 0
                    s['plan']=dict(id=secrets.token_hex(6),author=r['actor'],stamp=stamp,
                                   size=size,approved=False,until=int(time.time())+900) if size else None
                    event(s,'工程师提交回收计划' if size else '没有新增可合并范围')
                else:
                    require(p['stamp']==stamp and p['until']>time.time())
                    before = capacity()['free']
                    for src,dst,pos,length in matches:
                        arg=bytearray(struct.pack('=QQHHIqQQiI',pos,length,1,0,0,dst.fileno(),pos,0,0,0))
                        fcntl.ioctl(src.fileno(),0xc0189436,arg,True)
                        require(struct.unpack_from('=Qi',arg,40)==(length,0))
                    for f,meta in zip(files,identity):
                        os.fsync(f.fileno())
                        require(digest(f)==meta[-1])
                    time.sleep(1)
                    s.update(done=stamp,result=dict(before=before,after=capacity()['free'],
                             size=p['size'],count=len(files),id=p['id']))
                    event(s,'工程师回收完成 · '+p['id'])
    sample(s)


def serve(fixture):
    s=json.loads(STATE.read_text()) if STATE.exists() else dict(policy=[75,90,300],events=[])
    s.update(fixture=fixture,enabled=fixture or '--share-cache' in sys.argv)
    due=0
    tick=0
    while True:
        request=IPC/'request'
        pending=request.exists()
        if pending or time.monotonic()>=due:
            try:
                if pending:
                    r=json.loads(request.read_bytes())
                    s.update(reply=r['nonce'],ok=False)
                    operate(s,r)
                    s['ok']=True
                else:
                    sample(s)
                s['fault']=False
            except Exception:
                s.update(fault=True,ok=False,plan=None)
                event(s,'检查或操作失败 · 请核对挂载、文件锁及共享能力')
            publish(STATE,s)
            tick=0
            view={k:v for k,v in s.items() if k!='done'}
            if s.get('plan'):
                view['plan']={k:v for k,v in s['plan'].items() if k not in ('stamp','author')}
            if pending:
                request.unlink()
            due=time.monotonic()+(s['policy'][2] or float('inf'))
        if pending or time.monotonic()>=tick:
            tick=time.monotonic()+4
            publish(IPC/'status',dict(view,heartbeat=int(time.time())))
        time.sleep(1)


if __name__=='__main__':
    serve('--fixture' in sys.argv)
