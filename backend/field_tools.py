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
NAMES = ("aliyun",)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import releases
OCP = releases.BUILTIN


def catalog():
    return releases.snapshot()["tools"]


CACHE = Path("/opt/ocp")
CLIENTS = ("oc", "kubectl", "openshift-install")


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


def stage(arch, name, path, out, release=None):
    archive_hash, binary_hash = (catalog()[release] if release else LOCK)[arch][name]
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
    return dict(arch=arch, versions=LOCK["version"],
                sha256={name: hashes[1] for name, hashes in LOCK[arch].items()}, live=False)


def selection(release, arch, mode):
    tools = catalog()
    require(type(release) is str and release in tools and arch in MACHINE and mode in ("Cache", "CatalogOnly"))
    row = tools[release]
    versions = dict(oc=release, kubectl=row["kubectl"], **{"openshift-install":release})
    data = dict(release=release, arch=arch, versions=versions, archives=row[arch], mode=mode)
    data["digest"] = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    return data


def directory(release, arch):
    lock = selection(release, arch, "Cache")
    return CACHE / release / arch / lock["digest"]


def verify(release=None, folder=None):
    arch = ARCH[platform.machine()]
    result = selection(release, arch, "Cache") if release else expected(arch)
    folder = folder or (directory(release, arch) if release else BIN)
    names = CLIENTS if release else NAMES
    if release:
        require(folder.resolve(strict=True) == folder and set(os.listdir(folder)) == set(CLIENTS))
        require(folder.stat().st_uid == 1001 and not folder.stat().st_mode & 0o022)
    for name in names:
        file = folder/name
        info = file.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_uid == (1001 if release else 0)
                and not info.st_mode & 0o022 and os.access(file, os.X_OK))
        key = "oc" if name == "kubectl" else name
        with file.open("rb") as src:
            require(checksum(src, arch=arch) == (catalog()[release] if release else LOCK)[arch][key][1])
    commands = {"aliyun": ["version"], "oc": ["version", "--client"],
                "kubectl": ["version", "--client"], "openshift-install": ["version"]}
    with tempfile.TemporaryDirectory() as home:
        for name in names:
            args = commands[name]
            text = subprocess.check_output([folder/name, *args], env=dict(HOME=home, PATH="/opt/ee/bin:/usr/bin:/bin",
                                           KUBECONFIG="/dev/null"), text=True, timeout=20,
                                           stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
            prefix = {"aliyun":"", "oc":"Client Version: ", "kubectl":"Client Version: ",
                      "openshift-install":str(folder/name)+" "}[name]
            require(prefix + result["versions"][name] in text.splitlines())
            if name == "openshift-install":
                require("release architecture " + arch in text.splitlines())
    return result


def publish(release, media):
    arch = ARCH[platform.machine()]
    dest = directory(release, arch)
    require(CACHE.resolve(strict=True) == CACHE and os.getuid() == 1001)
    for path in (dest.parent.parent, dest.parent):
        path.mkdir(exist_ok=True, mode=0o755)
        require(path.resolve(strict=True) == path and path.is_dir() and path.stat().st_uid == os.getuid())
    require(not dest.is_symlink())
    if dest.exists():
        verify(release)
        return False
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        candidate = Path(tmp)
        for tool, prefix in [("oc", "client"), ("openshift-install", "install")]:
            stage(arch, tool, media/f"openshift-{prefix}-linux-{release}.tar.gz", candidate, release)
        verify(release, candidate)
        candidate.rename(dest)
    return True


if __name__ == "__main__":
    if sys.argv[1:] == ["catalog"]:
        print(json.dumps(catalog()))
    elif sys.argv[1] == "publish":
        print(json.dumps(dict(changed=publish(sys.argv[2], Path("/media")))))
    elif sys.argv[1] == "check":
        print(json.dumps(verify(sys.argv[2])))
    elif sys.argv[1:] == ["verify"]:
        print(json.dumps(verify()))
    else:
        arch, name, path, out = sys.argv[1:]
        stage(arch, name, path, Path(out))
