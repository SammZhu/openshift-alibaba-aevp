import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"backend"))
import review_log


class ReviewTest(unittest.TestCase):
    def test_self_review_and_bad_note(self):
        with tempfile.TemporaryDirectory() as tmp:
            space=SimpleNamespace(folder=Path(tmp))
            execute=Mock()
            (space.folder/"review-index.json").write_text('{"open":{"p":{"author":"a"}},"history":[]}')
            for role,note,error in [('a','',PermissionError),('b','a'*201,ValueError)]:
                with self.assertRaises(error):
                    review_log.decide(space,"approve",dict(proposal="p",opinion=note),role,execute,Mock())
            execute.assert_not_called()

    def test_stale_and_major(self):
        state=dict(heartbeat=100,rules=[["CPU"]],active={"0":dict(i=0,l=2,phase="告警中",fired=99)})
        self.assertEqual(review_log.alert_summary(state,105)["issues"],[dict(name="CPU",phase="告警中")])
        self.assertFalse(review_log.alert_summary(state,200)["issues"])
