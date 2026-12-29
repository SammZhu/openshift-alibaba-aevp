"""Negative checks with no network access."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import time
from cryptography.exceptions import InvalidTag
import desk


class TestDesk(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d=desk.Desk(Path(tmp.name),{'1':b'x'*32,'2':b'y'*32})

    def test_session_isolation(self):
        with self.assertRaises(KeyError):
            self.d.request('portal',{'op':'backup'})
        self.d.sessions['expired']=('1',0)
        with self.assertRaises(PermissionError):
            self.d.request('expired',{'op':'restore'})

    def test_other_identity_and_throttle(self):
        with patch('desk.time.time',return_value=100000):
            otp=desk.code(self.d.seeds['1'],100000//30).decode()
            with self.assertRaises(PermissionError):
                self.d.login('2',otp)
            for _ in range(5):
                with self.assertRaises(PermissionError):
                    self.d.login('1','bad')
            with self.assertRaises(PermissionError):
                self.d.login('1',otp)

    def test_archive_integrity(self):
        iv=b'x'*12
        obj=iv+self.d.box.encrypt(iv,b'fixture',b'archive')
        with patch('desk.run',return_value=obj):
            self.assertEqual(self.d.decode('archive'),b'fixture')
            with self.assertRaises(InvalidTag):
                self.d.decode('other')
        with patch('desk.run',return_value=obj[:-1]):
            with self.assertRaises(InvalidTag):
                self.d.decode('archive')

    def test_duplicate_or_expired_confirmation(self):
        self.d.file.write_text('{"name":"archive"}')
        self.d.sessions['a']=('1',time.monotonic()+30)
        with patch('desk.archive',return_value=b'{"sealed":false}'):
            for entry in [('1','archive',time.monotonic()+30),('2','archive',0)]:
                self.d.pending=entry
                with self.assertRaises(PermissionError):
                    self.d.request('a',{'op':'restore'})


if __name__=='__main__':
    unittest.main()
