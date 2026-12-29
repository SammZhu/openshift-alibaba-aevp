import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from cryptography.exceptions import InvalidTag
import first

class Ceremony(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.file=Path(d.name)/'test'
        p=patch.object(first,'state',self.file)
        p.start()
        self.addCleanup(p.stop)
        self.password='synthetic-only-1234'

    def test_wrong_seat_password_and_damage(self):
        packet=first.pack('1',self.password,'fixture')
        for seat,pw,blob in [('2',self.password,packet),('1',self.password+'!',packet),
                             ('1',self.password,packet[:-4])]:
            with self.assertRaises(InvalidTag):
                first.pack(seat,pw,blob=blob)

    def test_wrong_initiator(self):
        with self.assertRaises(PermissionError):
            first.handle(dict(op='generate',seat='2'))

    def test_resume_duplicate(self):
        self.file.write_text(json.dumps(dict(done=True)))
        with patch.object(first,'api',side_effect=[dict(sealed=True,progress=0),
               dict(sealed=True),dict(sealed=True,progress=1)]) as api:
            q=dict(op='resume',seat='1',password=self.password,packet=first.pack('1',self.password,'fixture'))
            first.handle(q)
            with self.assertRaises(PermissionError):
                first.handle(q)
            self.assertEqual(api.call_count,3)

if __name__=='__main__':
    unittest.main()
