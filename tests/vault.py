"""Exercise the OSS contract against isolated storage after database shutdown."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from enterprise.vault import LocalBucket, store, restore

def refuse(action):
    try:
        action()
    except (ValueError, FileExistsError, subprocess.CalledProcessError):
        return
    raise AssertionError("invalid storage operation accepted")


source = Path(sys.argv[1])
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    xml = root/"policy.xml"
    template = Path("enterprise/locked.xml").read_text()
    key = root/"trusted.pem"
    shutil.copyfile(source/"archive.pem",key)
    bucket = LocalBucket(root,xml)
    save = lambda:store(bucket,source,key,"AEVP-LAB",365)
    for invalid in ["InProgress","Unknown"]:
        xml.write_text(template.replace("Locked",invalid))
        refuse(save)
    for bad in [template.replace("365","364"),template.replace("AEVP-LAB","wrong"),
                template.replace("</WormConfiguration>","<State>Locked</State></WormConfiguration>")]:
        xml.write_text(bad)
        refuse(save)
    assert not list(root.glob("*.json"))
    xml.write_text(template)
    digest = save()
    archive = root/(digest+".json")
    inode = archive.stat().st_ino
    assert save() == digest and archive.stat().st_ino == inode
    xml.write_text(template.replace("Locked","InProgress"))
    restore(bucket,digest,key,root/"restored")
    assert (root/"restored/audit.json").read_bytes() == (source/"audit.json").read_bytes()
    refuse(lambda:restore(bucket,digest,key,root/"restored"))
    key.write_bytes(b"untrusted")
    refuse(lambda:restore(bucket,digest,key,root/"untrusted"))
    shutil.copyfile(source/"archive.pem",key)
    xml.write_text(template)
    archive.unlink()  # simulate loss of host integrity in this temporary fixture
    archive.write_bytes(b'{}')
    refuse(save)
    refuse(lambda:restore(bucket,digest,key,root/"tampered"))
    assert not (root/"tampered").exists()
print("PASS: locked policy, no overwrite, idempotent replay, independent restore and tamper denial")
