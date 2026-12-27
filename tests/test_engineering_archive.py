import hashlib
import io
import json
from pathlib import Path
import sys
import unittest
import zipfile
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"backend"))
import engineering_archive as archive
import receipts


class EngineeringArchive(unittest.TestCase):
    def setUp(self):
        self.key = Ed25519PrivateKey.generate()
        item = dict(name="sample", route=dict(executor="Local"))
        self.doc = dict(result=dict(deployment=dict(items=[item]), monthlyFen=100))
        self.body = dict(frozen=receipts.digest([self.doc, "author"]), execution="a"*24,
                         attempt=1, deployment=[dict(name="sample", provider="Local")],
                         verdict="NOT_TESTED", monthlyFen=100)
        self.proof = receipts.signed(self.key, self.body)["signature"]

    def bundle(self, index=0):
        return archive.build(self.key, self.body, self.proof, self.doc, "author", "test", index)

    def test_complete(self):
        with zipfile.ZipFile(io.BytesIO(self.bundle())) as z:
            manifest = z.read("SHA256SUMS")
            self.key.public_key().verify(z.read("manifest.sig"), manifest)
            entries = dict(line.split("  ")[::-1] for line in manifest.decode().splitlines())
            self.assertEqual(set(entries), {f"{k}.json" for k in
                             ("summary", "comparison", "execution", "checks", "receipt", "frozen")})
            for name, digest in entries.items():
                self.assertEqual(hashlib.sha256(z.read(name)).hexdigest(), digest)
            self.assertEqual(json.loads(z.read("receipt.json"))["proof"], self.proof)

    def test_refuse(self):
        with self.assertRaises(FileNotFoundError):
            self.bundle(1)
        self.doc["result"]["monthlyFen"] = 200
        with self.assertRaises(archive.Conflict):
            self.bundle()
        self.doc["result"]["monthlyFen"] = 100
        self.body["attempt"] = 2
        with self.assertRaises(archive.Conflict):
            self.bundle()
