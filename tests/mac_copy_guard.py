"""Desktop credentials and destructive commands have no place in the node queue."""
import json, os, sys, tempfile, time, types
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
import server as api

with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,AEVP_VAULT_DIR=tmp):
    space=types.SimpleNamespace(folder=Path(tmp),account='north')
    target=dict(configured=True,online=True)
    snap=dict(protocol=1,at=time.time(),stores=dict(lab=target),sizes=dict(A=1234))
    path=Path(tmp)/'vault.json'
    q=Path(tmp)/'vault-request'
    req=dict(op='copy',batch='A',store='lab')
    def reject(role,cmd):
        path.write_text(json.dumps(snap))
        try:api.repository_view(space,role,cmd)
        except (PermissionError,api.Conflict,ValueError):return
        raise AssertionError(cmd)
    reject('reviewer',req)
    for change in (dict(op='purge'),dict(op='clean'),dict(store='../'),dict(batch='B')):
        reject('engineer',{**req,**change})
    target.update(online=False)
    reject('engineer',req)
    target.update(online=True)
    snap.update(at=0)
    reject('engineer',req)
    assert not q.exists()
    snap.update(at=time.time())
    path.write_text(json.dumps(snap))
    result=api.repository_view(space,'engineer',dict(req,path='untrusted'))
    reject('engineer',dict(req,op='pause'))
    assert json.loads(q.read_text())==dict(req,id=result['id'],protocol=1)
    print('Node queue isolation OK')
