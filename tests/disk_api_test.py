import tempfile
import time
import unittest
from pathlib import Path
import disk_api
from disk_guard import publish, operate


class GuardTests(unittest.TestCase):
    def test_inventory(self):
        import runpy
        aggregate = runpy.run_path("lite/disk/inventory.py")["aggregate"]
        with tempfile.TemporaryDirectory() as root:
            base = Path(root).resolve()
            folder = base/'sample-pre.1'
            folder.mkdir()
            (folder/'before.tar').write_bytes(b'fixture')
            volumes = [dict(Name='demo-'+suffix, Mountpoint=str(folder))
                       for suffix in ['database','portal-data']]
            self.assertEqual(aggregate(base,['demo'],volumes,lambda p: 1)[1][0],1)
            with self.assertRaises(RuntimeError):
                aggregate(base,['other'],volumes)
            (base/'link-pre.2').symlink_to(folder)
            with self.assertRaises(ValueError):
                aggregate(base,['demo'],volumes,lambda p: 1)

    def test_gate(self):
        with tempfile.TemporaryDirectory() as root:
            status=Path(root)/'status'
            publish(status,dict(heartbeat=time.time(),enabled=True))
            def send(body,mirror=True):
                return disk_api.dispatch(root,mirror,'engineer','one',body)[0]
            self.assertEqual(send({'op':'plan'}),403)
            self.assertEqual(send({'op':'run','id':'a'}),403)
            self.assertEqual(send({'op':'plan','path':'/pool/backups'},False),400)
            self.assertEqual(send({'op':'delete'},False),400)
            self.assertFalse((Path(root)/'request').exists())
            publish(status,dict(heartbeat=time.time()-60,enabled=True))
            self.assertEqual(send({'op':'plan'},False),503)

    def test_approval(self):
        state=dict(enabled=True,plan=dict(author='same',approved=False,id='a',until=time.time()+300))
        request=dict(op='approve',role='reviewer',id='a',actor='same')
        with self.assertRaises(ValueError):
            operate(state,request)
        state['plan']['until']=time.time()-1
        with self.assertRaises(ValueError):
            operate(state,dict(request,actor='different'))
        self.assertFalse(state['plan']['approved'])
        with self.assertRaises(ValueError):
            operate(state,dict(op='policy',role='reviewer',values=[95,75,300]))


if __name__=='__main__':
    unittest.main()
