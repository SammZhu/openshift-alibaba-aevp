"""Read only the three pinned Git trees. Never stage a working tree or its untracked files."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"backend"))
import delivery
from delivery import require


def build(root):
    pins = json.loads(delivery.LOCK.read_bytes())
    commits = {"alibaba-openshift":pins["source"]}
    commits.update({pins[k]["repo"]:pins[k]["commit"] for k in ("capa","csi")})
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w", format=tarfile.PAX_FORMAT) as dest:
        for repo, commit in commits.items():
            commit_body=subprocess.check_output(["git","-C",str(Path(root)/repo),"--no-replace-objects",
                                                 "cat-file","commit",commit],timeout=30)
            header=tarfile.TarInfo("revisions/"+repo)
            header.size=len(commit_body)
            dest.addfile(header,io.BytesIO(commit_body))
            raw = subprocess.check_output(["git", "-C", str(Path(root)/repo), "--no-replace-objects",
                                           "archive", "--format=tar", commit], timeout=60)
            with tarfile.open(fileobj=io.BytesIO(raw),mode="r:") as src:
                for item in src:
                    if item.isdir():
                        continue
                    require(item.isfile())
                    info = tarfile.TarInfo(repo+"/"+item.name)
                    info.size = item.size
                    info.mode = 0o755 if item.mode & 0o111 else 0o644
                    dest.addfile(info, src.extractfile(item))
    return output.getvalue()


def write(path, data):
    with Path(path).open("xb") as stream:
        stream.write(data)


def main(action, *args):
    if action == "build":
        root, output = args
        data = build(root)
        require(delivery.fingerprint(data) == json.loads(delivery.INDEX.read_bytes()))
        write(output, data)
    elif action == "sign":
        package, private, signature = args
        require(not Path(private).stat().st_mode & 0o077 and Path(private).stat().st_uid == os.getuid())
        key = serialization.load_pem_private_key(delivery.regular(private,4096), password=None)
        require(isinstance(key,Ed25519PrivateKey))
        data = delivery.regular(package,delivery.LIMIT)
        require(delivery.fingerprint(data) == json.loads(delivery.INDEX.read_bytes()))
        write(signature,key.sign(data))
    elif action == "verify":
        print(json.dumps(delivery.verify(*args),sort_keys=True))
    else:
        raise ValueError("unknown material operation")


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except Exception:
        sys.exit("Installation delivery rejected. Check pinned sources, permissions, signature and output paths.")
