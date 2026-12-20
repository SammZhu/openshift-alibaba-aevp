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


def verify_deployment(bundle, trust, frozen, execution, attempt, return_receipt=False):
    key = serialization.load_pem_public_key(read(trust, 4096))
    require(isinstance(key, Ed25519PublicKey))
    entry = json.loads(read(bundle, 524288), object_pairs_hook=unique)
    require(set(entry) == {"receipt","digest","proof"})
    receipt = check_signature(key, dict(body=entry["receipt"], signature=entry["proof"]))
    require(receipt["format"] == "aevp-receipt/v1" and digest(receipt) == entry["digest"])
    require(receipt["mode"] == "Simulation" and receipt["verdict"] == "NOT_TESTED")
    require((receipt["frozen"], receipt["execution"], str(receipt["attempt"])) == (frozen, execution, attempt))
    require(receipt["outcome"] == "Succeeded" and receipt["reviewer"] not in (receipt["author"],receipt["actor"]))
    if "gate" in receipt:
        gate = receipt["gate"]
        require(gate["live"] is False and gate["rehearsal"] is True
                and gate["material"]["status"] in ("Verified","Fixture") and gate["reasons"])
    require(1 <= len(receipt["deployment"]) <= 4)
    for target in receipt["deployment"]:
        require(target["state"] == "Succeeded" and target["completed"] == 6)
        if target["provider"] == "Local":
            require(target["workflow"] is None and not target["jobs"])
        else:
            require(target["provider"] == "AAP" and target["workflow"] > 0 and len(target["jobs"]) == 6)
    return receipt if return_receipt else entry["digest"]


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
        if sys.argv[1] == "--deployment":
            print("NOT_TESTED", verify_deployment(*sys.argv[2:]))
        else:
            print("NOT_TESTED", verify(*sys.argv[1:]))
    except Exception:
        sys.exit("Linked evidence rejected")
