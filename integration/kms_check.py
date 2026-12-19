"""Ephemeral KMS test double. No key material is loaded from the caller or exported."""
from base64 import b64decode, b64encode
import hashlib
from pathlib import Path
import sys
from unittest.mock import patch
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa, utils

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from enterprise.kms import sign, ALGORITHM
from src.evidence import read


class LabKMS:
    def __init__(self):
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=3072)

    def asymmetric_sign(self, KeyId, KeyVersionId, Algorithm, Digest):
        assert (KeyId, KeyVersionId, Algorithm) == ("lab-kms", "lab-v2", ALGORITHM)
        signature = self.key.sign(b64decode(Digest, validate=True), padding.PKCS1v15(), utils.Prehashed(hashes.SHA256()))
        return dict(KeyId=KeyId, KeyVersionId=KeyVersionId, RequestId="offline", Value=b64encode(signature).decode())


def test(source, folder):
    raw = read(source)
    client = LabKMS()
    public = client.key.public_key()
    def issue():
        return sign(client, raw, "lab-kms", "lab-v2", public)
    method = client.asymmetric_sign
    for invalid in (dict(KeyVersionId="lab-v1"), dict(KeyId="other"), dict(Algorithm="other"), dict(Value="AA==")):
        with patch.object(client, "asymmetric_sign", side_effect=lambda **kw: dict(method(**kw), **invalid)):
            try:
                issue()
            except (ValueError, InvalidSignature):
                continue
            raise AssertionError("accepted invalid KMS response")
    signature = issue()
    (folder/"sealed").mkdir(mode=0o700)
    (folder/"sealed/report.json").write_bytes(raw)
    (folder/"sealed/report.sig").write_bytes(signature)
    (folder/"trust.pem").write_bytes(public.public_bytes(serialization.Encoding.PEM,
                                                        serialization.PublicFormat.SubjectPublicKeyInfo))
    print(hashlib.sha256(raw).hexdigest())


if __name__ == "__main__":
    test(Path(sys.argv[1]), Path(sys.argv[2]))
