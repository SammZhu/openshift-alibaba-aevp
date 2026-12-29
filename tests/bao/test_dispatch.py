from dispatch import dispatch
from unittest.mock import patch
from pathlib import Path
import tempfile,os,rotate
from types import SimpleNamespace

issued=[]
history={}
for second in range(0,10800,15):
    history=dispatch(history,second,lambda:{'a'},lambda:second,issued.append)
assert len(issued)==240
assert dispatch(history,10800,set,lambda:None,issued.append)=={}
seq=iter([{'a'},{'a'},set()])
assert dispatch({},0,lambda:next(seq),lambda:'ticket',issued.append)=={} and len(issued)==240
with tempfile.TemporaryDirectory() as d:
    root=Path(d)
    rotate.HERE=root
    rotate.folder=root
    rotate.log=root/'audit'
    rotate.log.write_bytes(b'record')
    with patch('shutil.disk_usage',return_value=SimpleNamespace(free=10*1024**3)):
        rotate.rotate(0,lambda:rotate.log.touch(),limit=2)
        assert next(root.glob('*.jsonl')).read_bytes()==b'record'
    with patch('shutil.disk_usage',return_value=SimpleNamespace(free=1024)):
        try:rotate.capacity()
        except RuntimeError:pass
        else:raise AssertionError
print('PASS 3h, 240 deadlines, cancel, rotation, capacity')
