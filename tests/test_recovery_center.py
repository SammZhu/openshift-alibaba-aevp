import io,json,sys,unittest,zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
root=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root/'backend'),str(root/'persistence')]
import recovery as r

class Recovery(unittest.TestCase):
    def test_export(self):
        data=dict(backup=dict(verdict='一致'),tables=[dict(name='x',source=1,restored=1,equal=True)],
                  lifecycle={},timeline=[],scope=[])
        space=SimpleNamespace(account='north',signer=Ed25519PrivateKey.generate())
        with patch.object(r,'compare',return_value=data):
            with zipfile.ZipFile(io.BytesIO(r.report(space,'sample'))) as z:
                space.signer.public_key().verify(z.read('manifest.sig'),z.read('SHA256SUMS'))
                self.assertEqual(len(z.read('SHA256SUMS').splitlines()),6)

    def test_lifecycle(self):
        rec=dict(id='sample',state='Verified')
        def act(name,actor='engineer'):
            r.retention(None,rec,dict(days=7),actor,name)
        act('retain-db')
        self.assertEqual(rec['days'],7)
        for legacy,connections,until in [(True,0,1),(False,1,1),(False,0,rec['until'])]:
            with patch.object(r,'compare',return_value=dict(lifecycle=dict(legacy=legacy,connections=connections,until=until))):
                self.assertRaises(r.Conflict,act,'request-retirement')
        with patch.object(r,'compare',side_effect=lambda *_:dict(lifecycle=dict(legacy=False,connections=0,until=1,review=rec['review']))):
            act('request-retirement')
            self.assertRaises(r.Conflict,act,'approve-retirement')
            act('approve-retirement','reviewer')
            self.assertEqual(rec['review'],'批准待运维处理')
