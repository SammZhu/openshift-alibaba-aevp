"""Real Ansible ceremony in a disposable Git checkout with synthetic image and host data."""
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
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization as pem
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0,str(Path.cwd()/"backend"))
import appliance
import demo_evidence as ev
import demo_kit
import delivery
import field_tools
import media_continuity
import releases as r


def call(action,ok=True,**extra):
    args = dict(evidence_action=action,media_tenant="north",evidence=cfg)
    args.update(extra)
    proc = subprocess.run([Path(sys.executable).with_name("ansible-playbook"),"-i","localhost,",
        "demo-evidence.yml","-e",json.dumps(args)],cwd=repo,text=True,capture_output=True,timeout=60)
    assert (proc.returncode==0)==ok,proc.stdout[-950:]+proc.stderr[-300:]
    return proc.stdout


def keys(name):
    key = Ed25519PrivateKey.generate()
    secret,public = root/(name+".key"),root/(name+".pub")
    secret.write_bytes(key.private_bytes(pem.Encoding.PEM,pem.PrivateFormat.PKCS8,pem.NoEncryption()))
    secret.chmod(0o600)
    public.write_bytes(key.public_key().public_bytes(pem.Encoding.PEM,pem.PublicFormat.SubjectPublicKeyInfo))
    return str(public),str(secret)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def layer(name,content):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream,mode="w") as archive:
        member = tarfile.TarInfo(name)
        member.size = len(content)
        archive.addfile(member,io.BytesIO(content))
    return stream.getvalue()


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp).resolve()
    repo = root/"repo"
    repo.mkdir()
    for name in ("backend","lite","standalone","fixtures"):
        shutil.copytree(name,repo/name,ignore=shutil.ignore_patterns("__pycache__","*.pyc"))
    for name in ("demo-evidence.yml",".gitignore"):
        shutil.copyfile(name,repo/name)
    # No product switch for fake source pins. Modify only this isolated fixture.
    source = layer("app/README.md",b"fixture")
    index = delivery.fingerprint(source)
    (repo/"fixtures/delivery-index.json").write_bytes(r.encode(index))
    def git(*args):
        return subprocess.check_output(["git","-c","user.name=Fixture","-c","user.email=fixture@example.invalid",
            "-c","commit.gpgsign=false",*args],cwd=repo,text=True).strip()
    git("init","-q")
    git("add",".")
    git("commit","-qm","fixture")
    revision = git("rev-parse","HEAD")
    kit = root/"export"
    kit.mkdir(mode=0o700)
    for name in demo_kit.FILES[:2]:
        shutil.copyfile(Path("lite")/name,kit/name)
    def export(payload):
        with tarfile.open(kit/"lite.tar","w") as archive:
            def add(name,data):
                member = tarfile.TarInfo(name)
                member.size = len(data)
                archive.addfile(member,io.BytesIO(data))
            manifest = []
            layers = [layer("app",b"portal"),layer("opt/lite/source.tar",payload)]
            for n,data in enumerate(layers):
                add(str(n)+".tar",data)
            for n,tag in enumerate(sorted(demo_kit.TAGS)):
                size = 2 if "automation" in tag else 1
                config = dict(architecture="amd64",os="linux",config={"Labels":{"io.aevp.revision":revision}},
                    rootfs=dict(type="layers",diff_ids=["sha256:"+digest(data) for data in layers[:size]]))
                name = str(n)+".json"
                add(name,r.encode(config))
                manifest.append(dict(Config=name,RepoTags=[tag],Layers=[str(i)+".tar" for i in range(size)]))
            add("manifest.json",r.encode(manifest))
        sums = "".join(digest((kit/k).read_bytes())+"  "+k+"\n" for k in demo_kit.FILES).encode()
        (kit/"SHA256SUMS").write_bytes(sums)
        return digest(sums)

    builder,secret = keys("builder")
    witness,attest = keys("witness")
    cfg = dict(arch="amd64",kit=export(layer("app/README.md",b"wrong")),revision=revision,
               builder=builder,proof=str(root/"proof"))
    call("attest",False,kit_directory=str(kit),evidence_signer=secret)
    assert not (root/"proof").exists()
    cfg["kit"] = export(source)
    call("attest",kit_directory=str(kit),evidence_signer=secret)
    call("verify",kit_directory=str(kit))
    call("verify",False,kit_directory=str(kit),evidence=dict(cfg,builder=witness))
    call("verify",False,kit_directory=str(kit),media_tenant="south")
    cfg.update(witness=witness,before=str(root/"before"))
    engine = dict(appliance.binding(),index=index,machine="x86_64",toolchain=field_tools.expected("amd64"),
                  tools={name:True for name in appliance.TOOLS})
    now = int(time.time())-120
    host = dict(arch="amd64",version="5.3.0",observed=now,cpus=8,memoryMiB=16384)
    raw = dict(format="aevp-lite-readiness/v2",tenant="north",mode="Podman",live=False,verdict="NOT_TESTED",
               workspace="Ready",observed=now,installation="b"*32,revision=revision,host=host,engine=engine,
               postgres=160004,workspaceMiB=8192,pins=r.parse(delivery.LOCK.read_bytes()))
    def capture(phase,ok=True,**changes):
        report = root/"report"
        data = r.encode(dict(raw,**changes))
        report.write_bytes(data)
        report.chmod(0o600)
        call(phase,ok,readiness_report=str(report),approved_report=digest(data),evidence_signer=attest)
    capture("before",False,mode="Development")
    capture("before")
    cfg.update(baseline=r.digest(ev.read(cfg["before"],"north",witness)),after=str(root/"after"))
    raw["observed"] += 30
    capture("after",False)
    assert not (root/"after").exists()
    raw["installation"] = "d"*32
    capture("after")
    def pin():
        cfg["observation"] = r.digest(ev.read(cfg["after"],"north",witness))
    pin()
    assert "Consistent" in call("compare")
    with patch.object(delivery,"INDEX",repo/"fixtures/delivery-index.json"):
        def status():
            return media_continuity.operations("north",dict(evidence=cfg))["evidence"]
        assert status()["status"]=="Consistent"
        cfg["after"] = str(root/"smaller")
        capture("after",False,host=dict(host,cpus=4))
        assert status()==dict(rejected=True)
        pin()
        assert status()["status"]=="Review" and status()["delta"]["cpus"]==-4
        cfg["after"] = str(root/"broken")
        capture("after",False,engine=None,postgres=150001)
        pin()
        assert set(status()["blockers"])=={"engine","database"}
        record = r.parse((root/"broken").read_bytes())
        record["proof"]["body"]["checks"]["engine"]=True
        (root/"broken").write_bytes(r.encode(record))
        assert status()==dict(rejected=True)
        call("compare",False)
print("PASS: origin and tenant binding, different installations, resource regression and signature rejection")
