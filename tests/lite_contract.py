"""Negative tests without Podman, registry credentials or cloud calls."""
from pathlib import Path
import json
from types import SimpleNamespace
import platform
import socket
import sys
import tempfile
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "backend"))
import appliance as a
import engine

with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)
    (folder / "artifacts").mkdir()
    (folder / "src").mkdir()
    (folder / "src/architecture.json").write_bytes((root / "src/architecture.json").read_bytes())
    with patch.object(a, "ROOT", folder), patch.object(platform, "machine", return_value="aarch64"):
        from io import BytesIO
        def inject(line):
            with patch("sys.stdin") as inp:
                inp.buffer = BytesIO(line)
                a.record_host()
        good = b"linux arm64 5 2033872896 true 5.0.0"
        inject(good)
        for bad in [good+b" token", good.replace(b"true", b"false"), good.replace(b"arm64", b"amd64"),
                    good.replace(b"5.0", b"4.9"), b"x"*257]:
            try:
                inject(bad)
                raise AssertionError()
            except ValueError:
                pass
        assert json.loads((folder/"artifacts/host.json").read_text())["cpus"] == 5

        db = SimpleNamespace(info=SimpleNamespace(server_version=160001))
        with patch.dict(a.os.environ, AEVP_APPLIANCE="1"):
            assert a.readiness(db, {"environment":None})["host"]["arch"] == "arm64"
            with patch.object(a.time, "time", return_value=a.time.time()+3601):
                assert a.readiness(db, {"environment":None})["host"] is None

with patch.object(a, "exchange", return_value=dict(a.binding(), live=True, tools=dict.fromkeys(a.TOOLS, True))):
    try:
        a.probe()
        raise AssertionError()
    except ValueError:
        pass
with patch.object(a, "exchange", return_value=dict(completed=6, intent="other", simulation=True)):
    assert a.dispatch({"intent":"one"}, lambda: False, None, {}) == "Playbook failed"
assert a.dispatch({}, lambda: True, None, {}) == "Cancelled"
with socket.socket(socket.AF_UNIX) as conn:
    try:
        a.send(conn, {"payload":"x"*65537})
        raise AssertionError()
    except ValueError:
        pass
try:
    engine.handle(None, dict(op="run", fields={"simulation":False}))
    raise AssertionError()
except ValueError:
    pass
with patch.object(engine, "IS_EE", True), patch.object(engine, "checked_tools", return_value={}), patch.object(engine, "identity", return_value={}), \
        patch.object(engine.shutil, "which", side_effect=lambda name, path: name if path.split(":")[0] == "/opt/ee/bin" else None):
    a.tools_ok(engine.handle(None, {"op": "probe"})["tools"])

# Each acknowledged stage is committed once, with the same intent on retry.
seen = []
def reply(path, request, **kwargs):
    count = request["fields"]["checkpoint"]
    return dict(intent="one", completed=count+1, simulation=True)

with patch.object(a, "exchange", side_effect=reply):
    assert a.dispatch(dict(intent="one",checkpoint=2), lambda:False,
                      lambda _,n,state: seen.append(n), {})=="Passed"
    assert seen==[3,4,5,6]
with patch.object(a, "exchange", return_value=dict(intent="one",completed=6,simulation=True)):
    assert a.dispatch(dict(intent="one",checkpoint=1),lambda:False,None,{})=="Playbook failed"
