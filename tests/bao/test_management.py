import unittest
from unittest.mock import patch
from management import Review


class GateTest(unittest.TestCase):
    def test_cancel_expiry_replay(self):
        r=Review()
        def op(seat,action,i=''):
            return r.handle(seat,dict(op=action,step=0,id=i),lambda n:None)
        i=op('1','request')['id']
        with self.assertRaises(PermissionError):
            op('1','confirm',i)
        op('1','cancel',i)
        with self.assertRaises(PermissionError):
            op('2','confirm',i)
        with patch('management.time.monotonic',return_value=1):
            j=op('1','request')['id']
        with patch('management.time.monotonic',return_value=122):
            with self.assertRaises(PermissionError):
                op('2','confirm',j)
        k=op('1','request')['id']
        op('2','confirm',k)
        with self.assertRaises(PermissionError):
            op('2','confirm',k)

    def test_execution_error(self):
        r=Review()
        i=r.handle('1',dict(op='request',step=0),None)['id']
        with self.assertRaises(RuntimeError):
            r.handle('2',dict(op='confirm',step=0,id=i),unittest.mock.Mock(side_effect=RuntimeError))
        self.assertTrue(r.failed)
        self.assertEqual(r.index,0)
        with self.assertRaises(PermissionError):
            r.handle('1',dict(op='request',step=0),None)
