"""Synthetic, offline history contract."""
import json
from pathlib import Path
import tempfile
import unittest
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
import ee_history


class History(unittest.TestCase):
    def test_projection(self):
        data = json.loads(Path(__file__).with_name("ee_history_fixture.json").read_text())
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "ee-history-v1.json"
            self.assertIsNone(ee_history.read(folder))
            for change in ({"extra": 1}, {"owner": "synthetic"}, {"counts": {}},
                           {"zones": {"a": [1, 2]}}, {"region": "elsewhere"}):
                path.write_text(json.dumps({**data, **change}))
                self.assertIsNone(ee_history.read(folder))
            path.write_text(json.dumps(data))
            self.assertEqual(ee_history.read(folder), data)
            path.unlink()
            path.symlink_to(Path(__file__).with_name("ee_history_fixture.json").resolve())
            self.assertIsNone(ee_history.read(folder))


if __name__ == "__main__":
    unittest.main()
