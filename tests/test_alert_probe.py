"""Regression for a failed auth-mode probe on one teaching replica."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import sys,time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
import ops_alerts as alerts

def test_missing_http():
    now=int(time.time())
    node=dict(containers=[['portal','running',0,'false']]*4,issues=[],git={},http=200)
    failed=dict(node,issues=['http'])
    del failed['http']
    snapshot=dict(nodes=[node,failed,failed],host=dict(cpu=10,disk=20),at=now)
    original=alerts.read
    def read(path,default):
        if path=='/tmp/ops09.json':
            return snapshot
        return original(path,default) if isinstance(path,Path) else default
    with TemporaryDirectory() as tmp, patch.object(alerts,'PATH',Path(tmp)/'db.json'),patch.object(alerts,'read',read):
        live=alerts.process(tick=True)['live']
        assert live['heartbeat']==live['clock'] and live['values'][6:]==[2,0]
        assert live['ops']['nodes'][1][0] is None
        snapshot.update(at=now+1,nodes=[node]*3)
        with patch.object(time,'time',return_value=now+2):
            assert alerts.process(tick=True)['live']['values'][6:]==[0,0]

if __name__=='__main__':
    test_missing_http()
