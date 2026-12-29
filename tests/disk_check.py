import hashlib, json, os, runpy, time
from pathlib import Path
from contextlib import ExitStack
root=Path('/pool')
def status():
    return json.loads(Path('/ipc/status').read_text())
s=status()
assert s['fixture'] and s['result']['after']>s['result']['before']
assert Path('/state/check').read_text()==''.join(hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.glob('*/*')))
print('all hashes match',s['result'])
api=runpy.run_path('/guard.py')
for method in (os.symlink,os.link):
    test=root/'cache/bad.tar'
    method(root/'backups/0',test)
    try:
        with ExitStack() as stack:
            api['inspect_cache'](stack,True)
    except (OSError,ValueError):
        pass
    else:
        raise AssertionError()
    finally:
        test.unlink()
print('both links blocked')
time.sleep(12)
assert status()['at']>s['at']
print('timer passed')
