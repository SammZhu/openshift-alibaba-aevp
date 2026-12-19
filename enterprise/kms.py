"""KMS AsymmetricSign contract. Only a digest is sent to an injected signing client."""
from base64 import b64decode, b64encode
from hashlib import sha256
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from enterprise.vault import require
from src.evidence import validate

ALGORITHM = "RSA_PKCS1_SHA_256"


def sign(client, report, key_id, key_version, public):
    validate(report)
    require(isinstance(public, rsa.RSAPublicKey) and public.key_size >= 2048)
    response = client.asymmetric_sign(KeyId=key_id, KeyVersionId=key_version, Algorithm=ALGORITHM,
                                      Digest=b64encode(sha256(report).digest()).decode("ascii"))
    require(response["KeyId"] == key_id and response["KeyVersionId"] == key_version
            and response.get("Algorithm", ALGORITHM) == ALGORITHM)
    signature = b64decode(response["Value"], validate=True)
    public.verify(signature, report, padding.PKCS1v15(), hashes.SHA256())
    return signature
