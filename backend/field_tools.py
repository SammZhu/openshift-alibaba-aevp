"""Allowlisted Linux binaries from independently pinned archives. No tar extraction."""
import hashlib
import json
import os
from pathlib import Path
import platform
import stat
import subprocess
import sys
import tarfile
import tempfile

LOCK = json.loads(Path(__file__).with_name("field-tools.json").read_text())
ARCH = {"x86_64": "amd64", "aarch64": "arm64", "arm64": "arm64"}
MACHINE = {"amd64": 62, "arm64": 183}
BIN = Path("/opt/ee/bin")
NAMES = ("aliyun", "oc", "kubectl", "openshift-install")


def require(ok):
    if not ok:
        raise ValueError("field tool validation failed")


def checksum(stream, dest=None, arch=None):
    h = hashlib.sha256()
    for data in iter(lambda: stream.read(1024*1024), b""):
        if arch:
            require(data[:6] == b"\x7fELF\x02\x01" and int.from_bytes(data[18:20], "little") == MACHINE[arch])
            arch = None
        h.update(data)
        if dest:
            dest.write(data)
    return h.hexdigest()


def stage(arch, name, path, out):
    archive_hash, binary_hash = LOCK[arch][name]
    wanted = {name}
    if name != "aliyun":
        wanted.add("README.md")
    if name == "oc":
        wanted.add("kubectl")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as src:
        info = os.fstat(src.fileno())
        require(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= 512*1024**2 and checksum(src) == archive_hash)
        src.seek(0)
        with tarfile.open(fileobj=src, mode="r|gz") as tar:
            for entry in tar:
                require(entry.name in wanted and not entry.sparse)
                wanted.remove(entry.name)
                if entry.name == "kubectl":
                    require(entry.islnk() and entry.linkname == "oc")
                elif entry.name == "README.md":
                    require(entry.isfile() and entry.size <= 4096)
                else:
                    require(entry.isfile() and 0 < entry.size < 768*1024**2)
                    with (out/name).open("xb") as dest:
                        require(checksum(tar.extractfile(entry), dest, arch) == binary_hash)
                    (out/name).chmod(0o555)
        require(not wanted)
    if name == "oc":
        os.link(out/name, out/"kubectl")


def expected(arch):
    return dict(arch=arch, versions=LOCK["version"], kubectl="oc",
                sha256={name: hashes[1] for name, hashes in LOCK[arch].items()}, live=False)


def verify():
    arch = ARCH[platform.machine()]
    for name in NAMES:
        file = BIN/name
        info = file.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022
                and os.access(file, os.X_OK))
        with file.open("rb") as src:
            require(checksum(src, arch=arch) == LOCK[arch]["oc" if name == "kubectl" else name][1])
    commands = {"aliyun": ["version"], "oc": ["version", "--client"],
                "kubectl": ["version", "--client"], "openshift-install": ["version"]}
    with tempfile.TemporaryDirectory() as home:
        for name, args in commands.items():
            text = subprocess.check_output([BIN/name, *args], env=dict(HOME=home, PATH="/opt/ee/bin:/usr/bin:/bin",
                                           KUBECONFIG="/dev/null"), text=True, timeout=20,
                                           stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
            prefix = {"aliyun":"", "oc":"Client Version: ", "kubectl":"Client Version: ",
                      "openshift-install":str(BIN/name)+" "}[name]
            require(prefix + LOCK["version"][name] in text.splitlines())
            if name == "openshift-install":
                require("release architecture " + arch in text.splitlines())
    return expected(arch)


if __name__ == "__main__":
    if sys.argv[1:] == ["verify"]:
        print(json.dumps(verify()))
    else:
        arch, name, path, out = sys.argv[1:]
        stage(arch, name, path, Path(out))
