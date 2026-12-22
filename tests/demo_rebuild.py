"""Run the documented preparation steps against a synthetic, disconnected export."""
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

sys.path.insert(0,str(Path.cwd()/"backend"))
import demo_kit


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp).resolve()
    kit = root/"kit"
    kit.mkdir(mode=0o700)
    outside = root/"external"
    outside.mkdir(mode=0o700)
    def run(action,name,success=True,**opts):
        report = root/name
        args = dict(media_tenant="north",demo_action=action,demo_arch="amd64",demo_report=str(report))
        args.update(opts)
        result = subprocess.run([Path(sys.executable).with_name("ansible-playbook"),"-i","localhost,",
                                 "demo-rebuild.yml","-e",json.dumps(args)],capture_output=True,text=True,timeout=90)
        assert (result.returncode==0)==success,result.stdout[-1000:]+result.stderr[-300:]
        if success:
            data = json.loads(report.read_bytes())
            assert data["live"] is False and demo_kit.view(data)["action"]==action
            return data
        assert not report.exists()

    plan = run("plan","plan")
    assert plan["kit"] is None and plan["lock"]==sha(Path("fixtures/deployment-lock.json"))
    for file in demo_kit.FILES[:2]:
        shutil.copyfile(Path("lite")/file,kit/file)
    with tarfile.open(kit/"lite.tar","w") as archive:
        def add(name,value):
            raw = json.dumps(value).encode()
            member = tarfile.TarInfo(name)
            member.size = len(raw)
            archive.addfile(member,io.BytesIO(raw))
        items = []
        for n,tag in enumerate(sorted(demo_kit.TAGS)):
            config = f"{n}.json"
            layer = f"{n:064x}.tar"
            add(config,dict(os="linux",architecture="amd64"))
            add(layer,["synthetic"])
            alias = tarfile.TarInfo(f"{n:064x}/layer.tar")
            alias.type = tarfile.SYMTYPE
            alias.linkname = "../"+layer
            archive.addfile(alias)
            items.append(dict(RepoTags=[tag],Config=config,Layers=[layer]))
        add("manifest.json",items)
    bad = io.BytesIO()
    with tarfile.open(fileobj=bad,mode="w") as archive:
        alias.linkname = "../../"+layer
        archive.addfile(alias)
    bad.seek(0)
    try:
        demo_kit.images(bad,"amd64")
        raise AssertionError("escaping layer alias")
    except ValueError:
        pass
    sums = kit/"SHA256SUMS"
    sums.write_text("".join(sha(kit/k)+"  "+k+"\n" for k in demo_kit.FILES))
    digest = sha(sums)
    source = dict(kit_directory=str(kit),kit_sha256=digest,kit_parent=str(outside))
    run("stage","wrong",False,demo_arch="arm64",**source)
    assert not list(outside.iterdir())
    assert run("stage","staged",**source)["kit"]==digest
    kit.rename(root/"detached")
    restored, = outside.iterdir()
    args = dict(kit_directory=str(restored),kit_sha256=digest)
    record = run("verify","restored",**args)
    assert record["kit"]==digest
    run("verify","untrusted",False,**dict(args,kit_sha256="f"*64))
    (restored/"lite.tar").write_bytes(b"damaged")
    run("verify","invalid",False,**args)
    try:
        demo_kit.view(dict(record,checked=int(time.time())-86400))
        raise AssertionError("stale report")
    except ValueError:
        pass
    assert json.loads((root/"restored").read_bytes())==record
print("PASS: offline RH Demo plan, architecture and digest pins, independent kit and damaged return")
