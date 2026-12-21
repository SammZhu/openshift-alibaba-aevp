"""No network or real system changes. Test both Linux architectures and fixed workspaces."""
from hashlib import sha256
import io
from pathlib import Path
import sys
import tarfile
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"backend"))
import field_tools as tools
import workspace_guard as guard
import host_space as host
import engine
import json


def deny(fn, *args):
    try:
        fn(*args)
    except (OSError, ValueError):
        return
    raise AssertionError(fn.__name__)


def archive(arch, variant):
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        path = folder/"client.tar.gz"
        data = b"\x7fELF\x02\x01"+bytes(12)+bytes([tools.MACHINE[arch], 0])
        with tarfile.open(path, "w:gz") as output:
            for name in ["oc", "README.md", "kubectl"] + (["../escape"] if variant == "escape" else []):
                entry = tarfile.TarInfo(name)
                if name == "kubectl":
                    entry.type = tarfile.SYMTYPE if variant == "link" else tarfile.LNKTYPE
                    entry.linkname = "other" if variant == "target" else "oc"
                else:
                    entry.size = len(data)
                output.addfile(entry, io.BytesIO(data))
        archive_sha = sha256(path.read_bytes()).hexdigest()
        tool_sha = sha256(data).hexdigest()
        target = ("arm64" if arch == "amd64" else "amd64") if variant == "arch" else arch
        lock = ["0"*64 if variant == "archive" else archive_sha, "0"*64 if variant == "tool" else tool_sha]
        with patch.dict(tools.LOCK[target], oc=lock):
            if variant:
                deny(tools.stage, target, "oc", path, folder)
            else:
                tools.stage(target, "oc", path, folder)
                assert (folder/"kubectl").samefile(folder/"oc")
                assert (folder/"oc").read_bytes() == data


assert set(tools.OCP) == set(json.loads(Path("src/plan-options.json").read_text())["config"]["openshift_version"])
assert len(tools.OCP) >= 2
for architecture in tools.MACHINE:
    assert set(tools.LOCK[architecture]) == {"aliyun"}
    for release in tools.OCP:
        selected = tools.selection(release, architecture, "Cache")
        assert tools.directory(release, architecture) == tools.CACHE/release/architecture/selected["digest"]
        assert selected["versions"]["oc"] == selected["versions"]["openshift-install"] == release
        assert set(selected["archives"]) == {"oc", "openshift-install"}
        assert tools.selection(release, architecture, "CatalogOnly")["digest"] != selected["digest"]
    deny(tools.selection,"../bad",architecture,"Cache")
    for failure in ["", "archive", "arch", "escape", "link", "target", "tool"]:
        archive(architecture, failure)

with tempfile.TemporaryDirectory() as tmp, patch.object(tools, "BIN", Path(tmp)):
    for binary in tools.NAMES:
        (tools.BIN/binary).touch()
    with patch.object(engine, "FIELD", (engine.stamp(), "initial")):
        assert engine.checked_tools() == "initial"
        (tools.BIN/"aliyun").write_bytes(b"changed")
        deny(engine.checked_tools)

with tempfile.TemporaryDirectory() as tmp, patch.object(guard, "ROOT", Path(tmp).resolve()):
    folder = guard.ROOT/"north"
    folder.mkdir(mode=0o700)
    path = folder/"deployments"
    assert guard.report("north")["state"] == "Missing"
    guard.inspect("north", "init")
    assert guard.inspect("north", "init")["state"] == "Ready"
    path.chmod(0o755)
    stale = guard.inspect("north", "init")["digest"]
    path.chmod(0o750)
    deny(guard.inspect, "north", "repair", stale)
    guard.inspect("north", "repair", guard.inspect("north")["digest"])
    path.rmdir()
    path.symlink_to(folder)
    assert guard.report("north")["state"] == guard.report("../north")["state"] == "Blocked"
    deny(guard.inspect, "north", "repair", stale)

with tempfile.TemporaryDirectory() as tmp, patch.object(host, "ROOT", Path(tmp)):
    work = host.ROOT/"work"
    work.mkdir()
    deny(host.manage, "initialize")
    work.rmdir()
    assert host.manage("initialize")["changed"] and not host.manage("initialize")["changed"]
    work.chmod(0o755)
    (host.ROOT/"cache").rmdir()
    plan = host.manage("plan")
    assert plan["changes"] == {"work":"Permissions", "cache":"Missing"}
    deny(host.manage, "initialize")
    deny(host.manage, "repair", "0"*64)
    token = plan["approval"]
    with patch.object(host.time, "time", return_value=int(token[:10])+600):
        deny(host.manage, "repair", token)
    host.manage("repair", token)
    assert not host.manage("plan")["changes"]
    work.chmod(0o755)
    deny(host.manage, "repair", token)
    work.rmdir()
    work.symlink_to(host.ROOT/"media")
    deny(host.manage, "plan")
    deny(host.manage, "repair", token)
