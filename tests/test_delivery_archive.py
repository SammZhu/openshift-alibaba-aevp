import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
import zipfile
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.exceptions import InvalidSignature
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
import multi_delivery as m


class DeliveryArchive(unittest.TestCase):
    def test_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=m.Store(SimpleNamespace(folder=Path(tmp),account="sample"))
            def run(op,role="engineer",**data):
                store.handle(role,role,dict(op=op,revision=store.read()["revision"],**data))
            target='inventory/public-lab'
            run('propose',changes={target:'3.0.1'})
            run('approve','reviewer')
            run('fault',key=target,action='ready')
            run('advance')
            run('fault',key=target,action='ready')
            run('advance')
            run('propose',changes={target:'3.0.2'})
            run('reject','reviewer')
            self.assertEqual(store.acceptance(7)['frames'][-1]['state'],'已驳回')
            with self.assertRaises(FileNotFoundError):
                store.acceptance(16)
            r=store.acceptance(1)
            self.assertEqual(len(r['frames']),6)
            self.assertEqual(r['frames'][-1]['diff'],[])
            signer=Ed25519PrivateKey.generate()
            with zipfile.ZipFile(io.BytesIO(m.archive(r,signer))) as z:
                manifest=z.read('SHA256SUMS')
                key=signer.public_key()
                key.verify(z.read('manifest.sig'),manifest)
                with self.assertRaises(InvalidSignature):
                    key.verify(z.read('manifest.sig'),manifest+b'x')
                for line in manifest.decode().splitlines():
                    h,k=line.split()
                    self.assertEqual(h,hashlib.sha256(z.read(k)).hexdigest())
                self.assertEqual(json.loads(z.read('timeline.json')),r['frames'])
                self.assertNotIn(b'PRIVATE KEY',z.read('summary.html'))

if __name__=='__main__':
    unittest.main()
