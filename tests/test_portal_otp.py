"""Synthetic teaching identities only."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"backend"))
import portal_otp as auth


class OTPTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.lab = Path(temp.name)
        self.store = auth.TeachingOTP(self.lab)
        self.now = 1800000000
        clock = patch.object(auth.time, "time", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)

    def start(self):
        self.store.act("engineer", "start", "test-session")
        return self.store.pending["engineer"][1]

    def verify(self, seed):
        value = auth.code(seed, self.now//30).decode()
        self.assertEqual(self.store.act("engineer","confirm","test-session",value)[0],200)

    def test_restart_replay_and_rotation(self):
        seed = self.start()
        self.verify(seed)
        self.assertNotIn(seed.hex().encode(), self.store.file.read_bytes())
        self.now += 30
        value = auth.code(seed,self.now//30).decode()
        self.assertEqual(self.store.act("engineer","login",value=value)[0],200)
        self.store = auth.TeachingOTP(self.lab)
        self.assertEqual(self.store.act("engineer","login",value=value)[0],401)
        self.assertEqual(self.store.act("reviewer","login",value=value)[0],401)
        self.verify(self.start())
        self.now += 60
        self.assertEqual(self.store.act("engineer","login",value=auth.code(seed,self.now//30).decode())[0],401)

    def test_lock_and_expiry(self):
        for attempt in range(5):
            status,_ = self.store.act("engineer","login",value="000000")
            self.assertEqual(status,429 if attempt == 4 else 401)
        self.assertEqual(auth.TeachingOTP(self.lab).act("engineer","start")[0],429)
        self.assertEqual(self.store.act("reviewer","start")[0],200)
        self.now += 301
        seed = self.start()
        code = auth.code(seed,self.now//30).decode()
        self.assertEqual(self.store.act("engineer","confirm","other",code)[0],410)
        self.now += 300
        self.assertEqual(self.store.act("engineer","confirm","test-session",code)[0],410)
        self.assertFalse(self.store.view("engineer",True)["bound"])

    def test_audit_limit(self):
        for _ in range(25):
            self.store.act("engineer","token")
        self.assertEqual(len(self.store.view("engineer",True)["events"]),20)
        self.assertFalse(self.store.view("reviewer",True)["events"])

    def test_cancel_and_unbind(self):
        self.verify(self.start())
        self.start()
        self.store.act("engineer","cancel","test-session")
        self.assertTrue(self.store.view("engineer",True)["bound"])
        self.assertNotIn("engineer",self.store.pending)
        self.store.act("engineer","remove")
        self.assertFalse(self.store.view("engineer",True)["bound"])
        self.assertEqual(self.store.act("viewer","start")[0],403)
