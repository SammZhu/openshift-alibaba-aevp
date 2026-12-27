"""Rootless DR transport. EE may issue one fixed request at a time."""
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import subprocess as sp
import sys
import tempfile
import time
import urllib.request

root = Path(__file__).resolve().parent
os.chdir(root)
os.umask(0o077)
operation = sys.argv[1]
image = os.environ['AEVP_PROBE_IMAGE']
if not re.fullmatch('[a-f0-9]{64}', image):
    raise ValueError('EE image ID')
if operation == 'preflight':
    play = 'recover'
    steps = 'pin signature checksums platform decrypt'.split()
else:
    operation, batch = sys.argv[1:]
    pod = Path('source').read_text().strip()
    if not (re.fullmatch('dr-[0-9a-f]{24}', batch) and re.fullmatch('aevp-n-[a-f0-9]{12}', pod)
            and re.fullmatch('[a-f0-9]{64}', image)):
        raise ValueError('invalid scope')
    lock = open('.dr.lock', 'a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    store = root.parent / batch / pod
    unit = root / (batch + '.unit')
    clone = 'verify-' + batch
    play = dict(backup='job', start='manage', stop='manage', scan='portable', pack='portable')[operation]
    steps = dict(job='prepare check stage stop save start health recover test',
                 manage='identity ' + operation,
                 portable='inspect verify validate' + (' keys portal engine ee pg16 images encrypt sign publish'
                                                        if operation == 'pack' else ''))[play].split()


def scope():
    row, = [r for r in json.loads(Path('catalog.json').read_text())['rows'] if r['batch'] == batch]
    if store.resolve() != store or Path('source').read_text().strip() != pod:
        raise ValueError('scope changed')
    if play != 'portable' and (row['locked'] or row['pinned'] or row['clone'] != clone
                               or row['port'] not in range(61270, 61470)):
        raise ValueError('protected clone')
    if operation == 'pack' and (row['locked'] or Path('exports', batch, 'portable.zip').exists()):
        raise ValueError('protected export')
    return row


def run(*args, **kw):
    sp.run(args, check=True, timeout=800, **kw)


def power(*args):
    # Keep Podman helpers out of the dispatcher's stop group.
    run('systemd-run', '--user', '--scope', '--quiet', '--', *args)


def prepare(row):
    if store.exists() or sp.run(['podman','pod','exists',clone]).returncode != 1:
        raise ValueError('collision')
    src = (root.parent / 'unit').read_text()
    for name, value in [('clone', clone), ('portno', row['port'])]:
        src, count = re.subn('^'+name+'=.*', f'{name}={value}', src, flags=re.M)
        if count != 1:
            raise ValueError('unit schema')
    old = '--exclude=./web/sessions.json -cf - .'
    new = '--exclude=./web/sessions.json --exclude=./web/.login -cf - .'
    src = src.replace(old, new)
    if new not in src:
        raise ValueError('login exclusion')
    with unit.open('x') as out:
        out.write(src)
    run('bash', '-n', unit)
    unit.chmod(0o700)


def health():
    port = int(os.environ.get('AEVP_DR_PORT', '58769'))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(30):
        try:
            req = urllib.request.Request(f'http://127.0.0.1:{port}/auth-mode', headers={'Host':'127.0.0.1:58769'})
            with opener.open(req, timeout=3) as response:
                if response.status == 200:
                    return
        except OSError:
            pass
        time.sleep(2)
    raise RuntimeError('readiness')


def execute(key, tmp):
    if play == 'recover':
        from preflight import inspect_package
        return inspect_package(key, *sys.argv[2:])
    row = scope()
    if play == 'manage':
        import batches
        batches.verify(row)
        if key != 'identity':
            power('podman','pod',key,(store/'test-id').read_text().strip())
    elif play == 'portable':
        from export_steps import handle
        handle(key, tmp, store, pod)
    elif key == 'prepare':
        prepare(row)
    elif key == 'health':
        health()
    else:
        run(sys.executable, 'dispatch.py', key)
        if key in ('recover', 'start'):
            power(unit, key, pod, store)
        else:
            run(unit, key, pod, store)
        run(sys.executable, 'dispatch.py', 'done')


def serve(folder, tmp):
    cmd = ['podman','run','--rm','--pull=never','--network=none','--cap-drop=ALL',
           '--security-opt=no-new-privileges','--userns=keep-id:uid=1001,gid=1001','-e','HOME=/tmp',
           '-v',str(folder)+':/bridge:rw,Z','--entrypoint','/opt/venv/bin/ansible-playbook']
    for file in (root.parent/'node-ee/probe.py', root/'step.yml', root/(play+'.yml')):
        cmd += ['-v',str(file)+':/job/'+file.name+':ro,z']
    cmd += [image,'-i','localhost,','/job/'+play+'.yml','-e','operation='+operation]
    request = folder/'request'
    restart = False
    failed = False
    try:
        with sp.Popen(cmd) as process:
            while process.poll() is None:
                if not request.exists():
                    time.sleep(.1)
                    continue
                try:
                    with os.fdopen(os.open(request,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as stream:
                        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                            raise ValueError('request')
                        key, = json.loads(stream.read(256))
                    if not steps or key != steps[0]:
                        raise ValueError('sequence')
                    if play == 'job' and key == 'stop':
                        restart = True
                    execute(key, tmp)
                    steps.pop(0)
                    if key == 'start':
                        restart = False
                    answer = {'value': key}
                except Exception as exc:
                    failed = True
                    steps[:] = ['start'] if restart else []
                    answer = {'error': type(exc).__name__}
                request.unlink()
                with tempfile.NamedTemporaryFile(dir=folder,delete=False) as reply:
                    reply.write(json.dumps(answer).encode())
                os.replace(reply.name,folder/'reply')
        if process.returncode or failed or steps:
            raise SystemExit(1)
    finally:
        if restart:
            power(unit,'start',pod,store)
            health()


if play != "recover":
    scope()
with tempfile.TemporaryDirectory() as bridge, tempfile.TemporaryDirectory(dir=root if play == "portable" else None) as scratch:
    serve(Path(bridge), Path(scratch))
