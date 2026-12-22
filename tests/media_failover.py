"""Synthetic offline checks across playbook and process boundaries."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

sys.path.insert(0,str(Path.cwd()/"backend"))
import media_transfer as copy


def play(book,success,**options):
    run = subprocess.run([Path(sys.executable).with_name("ansible-playbook"),"-i","localhost,",book,
                          "-e",json.dumps(dict(media_tenant="north",**options))],
                         text=True,capture_output=True,timeout=75)
    assert (run.returncode==0)==success,run.stdout[-900:]+run.stderr[-400:]
    return run.stdout


def reject(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("unfenced operation")


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp).resolve()
    beats,out = root/"beats",root/"out"
    beats.mkdir(mode=0o700)
    out.mkdir(mode=0o700)
    def check(success=False):
        play("media-watch.yml",success,heartbeat=str(beats),watch_directory=str(out))
        return json.loads((out/"north.watch").read_bytes())
    assert check()["faults"]==["Missing"] and check()["sequence"]==1
    def pulse(tenant,stamp):
        p = beats/"north.pulse"
        p.write_text(json.dumps(dict(format="aevp-pulse/v1",tenant=tenant,observed=stamp,faults=[])))
        p.chmod(0o600)
    pulse("south",int(time.time()))
    assert check()["faults"]==["Invalid"]
    pulse("north",int(time.time())-150)
    assert check()["faults"]==["Stale"]
    pulse("north",int(time.time()))
    assert check(True)["sequence"]==4 and check(True)["sent"]==4
    assert json.loads((out/"north-4.event").read_bytes())["kind"]=="Recovery"

    source = root/"source"
    data = b"x"*copy.CHUNK+b"tail"
    source.write_bytes(data)
    sha = hashlib.sha256(data).hexdigest()
    cfg = dict(transfer_source=str(source),transfer_id="pilot",transfer_root=str(root),
               transfer_sha256=sha,transfer_bytes=len(data),transfer_chunks=1)
    def transfer(host,epoch=0,success=True):
        return play("media-transfer.yml",success,transfer_host=host,transfer_epoch=epoch,**cfg)
    transfer("one")
    folder = root/"north-pilot"
    part,progress = folder/"partial",folder/"progress"
    assert len(part.read_bytes())==copy.CHUNK and not (folder/"pack").exists()
    args = ["north","pilot","one",str(root),str(source),len(data),sha,1,64,1]
    rival = [*args[:2],"two",*args[3:]]
    part.write_bytes(b"z"*copy.CHUNK)
    reject(lambda:copy.run("claim",rival))
    part.write_bytes(data[:copy.CHUNK])
    claim = copy.run("claim",args)
    assert claim["epoch"]==2 and claim["token"] not in progress.read_text()
    transfer("two",2,False)
    state = json.loads(progress.read_bytes())
    progress.write_text(json.dumps(dict(state,until=int(time.time())-1)))
    with part.open("ab") as f:
        f.write(b"t")
    transfer("two",1,False)
    assert str(copy.CHUNK) in transfer("two",2)
    assert (folder/"pack").read_bytes()==data
    reject(lambda:copy.run("copy",args,claim["token"]))
    transfer("two")
    (folder/"pack").write_bytes(b"broken")
    transfer("two",success=False)
    cfg.update(transfer_sha256="0"*64,transfer_id="wrong",transfer_chunks=2)
    transfer("one",success=False)
    assert not (root/"north-wrong/pack").exists()
    print("PASS: isolated health transitions, bounded resume, changed prefix, lease fencing and pinned publication")
