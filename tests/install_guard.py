"""Offline delivery, workspace, isolated runtime and AAP negative tests."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT),str(ROOT/"backend"),str(ROOT/"persistence")]
import delivery
import deploy_plan
import install_guard as guard
import workflow
from repository import Conflict


def refused(action,*args):
    try:
        action(*args)
    except (Conflict,OSError,ValueError):
        return
    raise AssertionError(action.__name__)


def archive(name="site.yml", mode=0o644, kind=tarfile.REGTYPE, duplicate=False, content=b"---"):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream,mode="w") as tar:
        entry = tarfile.TarInfo(name)
        entry.size,entry.mode,entry.type = len(content),mode,kind
        for _ in range(1+int(duplicate)):
            tar.addfile(entry,io.BytesIO(content))
    return stream.getvalue()


def materials(folder):
    key = Ed25519PrivateKey.generate()
    package,sig,trust,index = [folder/name for name in ("source.tar","test.sig","test.pem","index")]
    def write(raw):
        package.write_bytes(raw)
        sig.write_bytes(key.sign(raw))
    write(archive())
    trust.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,
                                                   serialization.PublicFormat.SubjectPublicKeyInfo))
    index.write_text(json.dumps(delivery.fingerprint(archive())))
    env = dict(AEVP_DELIVERY_TAR=str(package),AEVP_DELIVERY_SIG=str(sig),AEVP_DELIVERY_TRUST=str(trust))
    with patch.dict(os.environ,env):
        assert delivery.inspect()["status"] == "Rejected"  # cannot supply the trust index with the archive
        with patch.object(delivery,"INDEX",index):
            gate = guard.baseline()
            assert gate["material"]["status"] == "Verified" and gate["rehearsal"] and not gate["live"]
            refused(guard.admit,"Live",gate)
            refused(guard.admit,"Simulation",dict(gate, live=True))
            for raw in (archive("../site.yml"),archive("/site.yml"),archive("a/./b"),
                        archive(kind=tarfile.SYMTYPE),archive(kind=tarfile.LNKTYPE),
                        archive(duplicate=True),archive(mode=0o755),archive(content=b"modified"),
                        archive()+archive()):
                write(raw)
                assert delivery.inspect()["status"] == "Rejected"
                refused(guard.admit,"Simulation",gate)
            write(archive())
            sig.write_bytes(Ed25519PrivateKey.generate().sign(package.read_bytes()))
            assert not guard.baseline()["rehearsal"]
            write(archive())
            link = folder/"link"
            link.symlink_to(package)
            os.environ["AEVP_DELIVERY_TAR"] = str(link)
            assert not guard.baseline()["rehearsal"]
            del os.environ["AEVP_DELIVERY_TAR"]
            assert not guard.baseline()["rehearsal"]


def directories(folder):
    def context(account="north", domain="public", name="test"):
        space = SimpleNamespace(folder=folder/account, account=account)
        space.folder.mkdir(mode=0o700, exist_ok=True)
        return guard.workspace(space,dict(route=dict(domain=domain),name=name),"freeze","operation")
    with context() as work:
        assert work.stat().st_mode & 0o777 == 0o700
        root = work.parent
        (work/"ephemeral").write_bytes(b"test")
        refused(context().__enter__)
        with context("south") as other, context(domain="apsara") as private, context(name="two") as second:
            assert len({w.parent for w in (work,other,private,second)}) == 4
    assert not work.exists()
    with context() as again:
        assert again.parent == root and not (again/"ephemeral").exists()
    root.chmod(0o755)
    refused(context().__enter__)
    root.chmod(0o700)
    marker = root/"owner.json"
    marker.write_text("{}")
    refused(context().__enter__)
    marker.unlink()
    marker.symlink_to(folder/"test.pem")
    refused(context().__enter__)
    root.rename(folder/"saved")
    root.symlink_to(folder/"saved",target_is_directory=True)
    refused(context().__enter__)


def scheduling():
    gate = guard.baseline()
    pins = deploy_plan.capabilities()["pins"]
    for domain,region in (("public","cn-wulanchabu"),("apsara","apsara-lab")):
        attrs = guard.binding(domain,pins,gate["environment"])
        route = dict(domain=domain,template=attrs["template"],inventory=attrs["inventory"],
                     executor="AAP",constraints=attrs)
        item = dict(route=route,region=region,version="4.20.50",targetArch="amd64",
                    method="Agent-based",compatibility=guard.compatibility(gate,"4.20.50","amd64",domain,"Agent-based","AAP"),
                    toolchain=guard.select(gate, "4.20.50", "amd64", domain))
        guard.validate_route(item,gate,pins)
        refused(guard.validate_route,dict(item,version="4.20.49"),gate,pins)
        report = dict(status="Verified",platform="amd64",versions={domain:"4.20.50"})
        signed = dict(gate,reports=dict(gate["reports"],payload=report))
        refused(guard.select,signed,"4.20.49","amd64",domain)
        refused(guard.select,signed,"4.20.50","arm64",domain)
        assert guard.select(signed,"4.20.50","amd64",domain) == item["toolchain"]
        refused(guard.validate_route,dict(item,toolchain=dict(item["toolchain"],digest="0"*64)),gate,pins)
        client = SimpleNamespace(call=lambda path:workflow.describe(attrs["template"]))
        workflow.check_template(client,route)
        for k in attrs:
            bad = dict(route,constraints=dict(attrs,**{k:None}))
            refused(guard.validate_route,dict(item,route=bad),gate,pins)
            refused(workflow.check_template,client,bad)
        refused(guard.validate_route,dict(item,route=dict(route,executor="Local")),gate,pins)
    refused(guard.isolated_command,Path("."),dict(gate["environment"],digest="wrong"))


def environment(folder):
    home = folder/"job"
    home.mkdir(mode=0o700)
    command = guard.isolated_command(home,guard.runtime())
    assert command[1:4] == ["-I","-S","-B"]
    assert not (home/"packages"/"psycopg").exists()
    (folder/"ansible.py").write_text("raise AssertionError()")
    result = subprocess.run(command+["--version"], cwd=home, env=dict(HOME=str(home),PYTHONPATH=str(folder),
                            PATH="/usr/bin:/bin",LANG="en_US.UTF-8" if sys.platform=="darwin" else "C.UTF-8"),
                            capture_output=True,text=True,timeout=30,check=True)
    assert str(home/"packages"/"ansible") in result.stdout


with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp).resolve()
    materials(folder)
    directories(folder)
    scheduling()
    environment(folder)
print("PASS: signed archive, isolation, runtime, AAP constraints and closed live gate")
