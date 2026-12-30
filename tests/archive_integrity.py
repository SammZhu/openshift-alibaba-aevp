from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest.mock import patch
base=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(base/'ansible/dr'),str(base/'deploy/sts')]
import archive_pool as a
import switch

class Integrity(unittest.TestCase):
    def test_migration(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            pool=root/'pool'
            pool.mkdir()
            b='dr-'+'a'*24
            src=root/'exports'/b/'portable.zip'
            src.parent.mkdir(parents=True)
            src.write_bytes(b'encrypted fixture')
            manifest=root/'manifest'
            manifest.write_text(json.dumps({b:a.digest(src)}))
            def run(reserve=0):
                a.migrate(root/'exports',pool,manifest,2,reserve)
            with self.assertRaises(ValueError):
                run(2**63)
            self.assertFalse(list(pool.iterdir()))
            run()
            dest=pool/(b+'.zip')
            src.write_bytes(b'changed')
            with self.assertRaises(ValueError):
                run()
            self.assertEqual(dest.read_bytes(),b'encrypted fixture')
            src.write_bytes(dest.read_bytes())
            dest.chmod(0o600)
            dest.write_bytes(b'damaged')
            with self.assertRaises(ValueError):
                run()
            dest.unlink()
            dest.symlink_to(src)
            with self.assertRaises(ValueError):
                run()

    def test_retention(self):
        rows=['demo-portal-rollback-'+str(10**18+i) for i in range(4)]
        with patch.object(switch,'call',return_value='\n'.join(rows+['other-portal-rollback-1000000000000000000'])):
            self.assertEqual(switch.retention('demo',2),dict(protected=rows[:1:-1],review=rows[1::-1]))

if __name__=='__main__':
    unittest.main()
