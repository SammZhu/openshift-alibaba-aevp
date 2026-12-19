"""Independent verifier. No portal session, private key or database access."""
import json
from pathlib import Path
import sys
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.evidence import unique
from receipts import check_report, check_signature, require, digest


def read(name, limit):
    path = Path(name)
    require(path.is_absolute() and not path.is_symlink() and path.is_file())
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    require(0 < len(raw) <= limit)
    return raw


def verify(bundle, trust, frozen, execution, attempt):
    key = serialization.load_pem_public_key(read(trust, 4096))
    require(isinstance(key, Ed25519PublicKey))
    envelope = json.loads(read(bundle, 524288), object_pairs_hook=unique)
    body = check_signature(key, envelope)
    require(set(body) == {"format", "receipt", "reviewer", "proof", "report"})
    require(body["format"] == "aevp-linked/v1")
    receipt = check_signature(key, dict(body=body["receipt"], signature=body["proof"]))
    require(receipt["format"] == "aevp-receipt/v1")
    require((receipt["frozen"], receipt["execution"], str(receipt["attempt"])) == (frozen, execution, attempt))
    for reviewer in (body["reviewer"], receipt["reviewer"]):
        require(reviewer and reviewer not in (receipt["actor"], receipt["author"]))
    check_report(body["report"], receipt)
    return digest(body)


if __name__ == "__main__":
    try:
        print("NOT_TESTED", verify(*sys.argv[1:]))
    except Exception:
        sys.exit("Linked evidence rejected")
