"""Immutable create and verified retrieval for independently signed engineering reports."""
import base64
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

if __package__:
    from .vault import LocalBucket, require, retention
else:
    from vault import LocalBucket, require, retention
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from evidence import validate, unique

FILES = ("report.json", "report.sig")


def verify(bundle, digest, public):
    require(set(bundle) == set(FILES))
    data = bundle["report.json"]
    require(hashlib.sha256(data).hexdigest() == digest)
    doc = validate(data)
    with tempfile.TemporaryDirectory() as tmp:
        sig = Path(tmp) / "report.sig"
        sig.write_bytes(bundle["report.sig"])
        subprocess.run(["openssl", "dgst", "-sha256", "-verify", str(public), "-signature", str(sig)],
                       input=data, check=True, stdout=subprocess.PIPE)
    return doc["format"]


def transfer(bucket, action, digest, folder, public, policy):
    require(re.fullmatch("[0-9a-f]{64}", digest))
    require(public.is_file() and public.resolve() == public and folder.resolve() == folder)
    key = digest + ".json"
    period = retention(bucket.get_bucket_worm(), policy, 365)
    if action == "store":
        for name in FILES:
            path = folder / name
            require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 2097152)
        bundle = {name: (folder / name).read_bytes() for name in FILES}
        verify(bundle, digest, public)
        body = json.dumps({name: base64.b64encode(data).decode() for name, data in bundle.items()},
                          sort_keys=True, separators=(",", ":")).encode()
        try:
            bucket.put_object(key, body, {"x-oss-forbid-overwrite":"true"})
        except FileExistsError:
            pass
        require(bucket.get_object(key) == body)
    else:
        require(action == "restore" and not folder.exists())
        body = bucket.get_object(key)
    require(len(body) < 3000000)
    encoded = json.loads(body, object_pairs_hook=unique)
    require(set(encoded) == set(FILES))
    bundle = {name: base64.b64decode(data, validate=True) for name, data in encoded.items()}
    version = verify(bundle, digest, public)
    require(retention(bucket.get_bucket_worm(), policy, 365) >= period)
    if action == "restore":
        folder.mkdir(mode=0o700)
        for name in FILES:
            with (folder / name).open("xb") as stream:
                stream.write(bundle[name])
    return version


if __name__ == "__main__":
    action, digest, root, folder, public = sys.argv[1:]
    root, folder, public = map(Path, (root, folder, public))
    checkout = Path(__file__).resolve().parents[1]
    require(root.resolve() == root and root.is_dir() and not root.is_relative_to(checkout))
    require(not public.is_relative_to(root) and not public.is_relative_to(folder))
    require(not folder.is_relative_to(root) and not root.is_relative_to(folder))
    require(not (root / (digest + ".json")).is_symlink())
    policy = root / "locked.xml"
    require(policy.is_file() and not policy.is_symlink() and policy.stat().st_size < 4096)
    print(transfer(LocalBucket(root, policy), action, digest, folder, public, "AEVP-LAB"), "NOT_TESTED")
