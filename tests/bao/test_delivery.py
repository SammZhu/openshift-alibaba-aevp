import json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'deploy/custody'))
from delivery import deliver,SEATS

class TestDelivery(unittest.TestCase):
    def test_lost_response(self):
        keys={i:i for i in SEATS}
        with tempfile.TemporaryDirectory() as t:
            api=Mock(side_effect=[{'initialized':False},TimeoutError()])
            with self.assertRaises(TimeoutError):
                deliver(Path(t),keys,api)
            with self.assertRaises(RuntimeError):
                deliver(Path(t),keys,api)
            self.assertEqual(api.call_count,2)

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            deliver(None,dict.fromkeys(SEATS,'duplicate'),None)
