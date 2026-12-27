"""Boundary tests for portal lease expiry without waiting eight hours."""
import unittest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'backend'))
from server import BrowserSessions


class LeaseTests(unittest.TestCase):
    def test_idle_and_absolute(self):
        pool = BrowserSessions()
        identity = ('north','engineer')
        active = 'Bearer '+pool.issue(identity, 0)
        idle = 'Bearer '+pool.issue(identity, 0)
        for t in range(0, 28800, 15):
            self.assertEqual(pool.lookup(active, t, t % 60 == 0), identity)
            self.assertEqual(pool.lookup(idle, t), identity if t < 1800 else None)
        self.assertIsNone(pool.lookup(active, 28800, True))
        self.assertIsNone(pool.lookup(idle, 28801, True))
