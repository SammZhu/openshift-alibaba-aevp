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

    config = root/"watch.json"
    config.write_text(json.dumps(dict(media_tenant="north",heartbeat=str(beats),watch_directory=str(out))))
    config.chmod(0o600)
    units = play("media-schedule.yml",True,schedule_action="render",watch_config=str(config))
    assert "OnUnitInactiveSec=30s" in units and "media-watch.yml" in units
    play("media-notifications.yml",False,watch_directory=str(out),notification_action="preview",retention_days=1)
    import media_retention
    import releases
    from unittest.mock import patch
    # Drive the HTTPS path using the same strict receiver contract, without external traffic.
    import media_watch
    sentinel = root/"sentinel"
    sentinel.mkdir(mode=0o700)
    inputs = dict(heartbeat=str(out),watch_directory=str(sentinel))
    config.write_text(json.dumps(dict(media_tenant="north",**inputs)))
    assert "watch_mode=observer" in play("media-schedule.yml",True,watch_mode="observer",
                                         schedule_action="render",watch_config=str(config))
    play("media-watch.yml",True,watch_mode="observer",**inputs)
    reject(lambda: media_watch.inspect("north",out,sentinel,{}))
    reject(lambda: media_watch.inspect("north",out,out,{},"observer"))
    original = out/"north.watch"
    stamp = json.loads(original.read_bytes())
    def sample():
        return media_watch.inspect("north",out,sentinel,{},"observer")["faults"]
    with patch("time.time",return_value=stamp["checked"]+120):
        assert not sample()
    with patch("time.time",return_value=stamp["checked"]+120.01):
        assert sample()==sample()==["ObserverStale"]
    original.rename(root/"removed")
    assert sample()==["ObserverMissing"]
    (root/"removed").rename(original)
    original.write_bytes(releases.encode(dict(stamp,checked=stamp["checked"]+3600)))
    assert sample()==["ObserverInvalid"]
    original.write_bytes(releases.encode(dict(stamp,sent=0)))
    assert sample()==["ObserverPending"]
    original.write_bytes(releases.encode(stamp))
    assert not sample()
    restored = json.loads((sentinel/"north-5.event").read_bytes())
    assert restored["kind"]=="Recovery" and restored["subscription"]=="sentinel"
    remote = root/"private"
    remote.mkdir(mode=0o700)
    gateway = dict(origin="https://gateway.invalid",ca="/never",token="/never")
    with patch("media_dispatch.transmit",return_value=None):
        for ts in (0,int(time.time()),0):
            pulse("north",ts)
            media_watch.inspect("north",beats,remote,gateway)
            if ts or not (remote/"north-2.event").exists():
                media_watch.notify("north",remote,gateway)
    assert media_retention.review(remote,"north",1)["eligible"]==0
    ack = remote/"north-1.ack"
    record = json.loads(ack.read_bytes())
    ack.write_bytes(releases.encode(dict(record,consumed=int(time.time())-172800)))
    first = media_retention.review(remote,"north",1)
    assert first["eligible"]==1
    opts = dict(watch_directory=str(remote),retention_days=1)
    assert first["digest"] in play("media-notifications.yml",True,notification_action="preview",**opts)
    play("media-notifications.yml",False,notification_action="prune",approved_retention="b"*64,**opts)
    with patch.object(media_retention,"finish",side_effect=OSError("simulated lost disk")):
        try:
            media_retention.review(remote,"north",1,first["digest"])
        except OSError:
            pass
        else:
            raise AssertionError("expected interrupt")
    play("media-notifications.yml",True,notification_action="prune",approved_retention=first["digest"],**opts)
    assert not ack.exists() and not (remote/"north-1.event").exists()
    assert (remote/"north-2.event").exists() and (remote/"north-3.event").exists()
    play("media-notifications.yml",False,notification_action="prune",approved_retention=first["digest"],**opts)
    source = root/"source"
    data = b"x"*copy.CHUNK+b"tail"
    source.write_bytes(data)
    sha = hashlib.sha256(data).hexdigest()
    cfg = dict(transfer_source=str(source),transfer_id="pilot",transfer_root=str(root),
               transfer_sha256=sha,transfer_bytes=len(data),transfer_chunks=1)
    def transfer(host,epoch=0,success=True):
        return play("media-transfer.yml",success,transfer_host=host,transfer_epoch=epoch,**cfg)
    receipt = root/"receipt"
    play("media-share.yml",True,share_peer="localhost",share_mode="Simulation",share_receipt=str(receipt),**cfg)
    assert json.loads(receipt.read_bytes())["mode"]=="Simulation"
    play("media-transfer.yml",False,transfer_host="one",share_receipt=str(receipt),**cfg)
    transfer("one")
    folder = root/"north-pilot"
    part,progress = folder/"partial",folder/"progress"
    assert len(part.read_bytes())==copy.CHUNK and not (folder/"pack").exists()
    args = ["north","pilot","one",str(root),str(source),len(data),sha,1,64,1]
    part.write_bytes(b"z"*copy.CHUNK)
    reject(lambda:copy.run("claim",args))
    part.write_bytes(data[:copy.CHUNK])
    claim = copy.run("claim",args)
    assert claim["epoch"]==2 and claim["token"] not in progress.read_text()
    transfer("one",2,False)
    state = json.loads(progress.read_bytes())
    progress.write_text(json.dumps(dict(state,until=int(time.time())-1)))
    with part.open("ab") as f:
        f.write(b"t")
    transfer("two",2,False)
    transfer("one",1,False)
    import media_share
    import share_probe
    from media_journal import store
    pair = root/"synthetic-pair"
    test_pair = dict(json.loads(receipt.read_bytes()),mode="Pair",nodes=[share_probe.node(),"a"*64])
    store(pair,dict(test_pair,checked=int(time.time())-3601))
    reject(lambda:media_share.check_receipt(pair,"north",test_pair["scope"]))
    store(pair,test_pair)
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization
    signer = Ed25519PrivateKey.generate()
    key,trust = root/"peer.key",root/"peer.pem"
    key.write_bytes(signer.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,
                                         serialization.NoEncryption()))
    key.chmod(0o600)
    trust.write_bytes(signer.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    cfg["share_trust"]=str(trust)
    os.environ["AEVP_SHARE_TRUST"]=str(trust)
    reject(lambda:media_share.check_receipt(pair,"north",test_pair["scope"]))
    params = dict(custody_trust=str(trust),custody_expected=releases.digest(test_pair))
    attested = root/"signed"
    play("media-custody.yml",True,custody_action="sign",share_receipt=str(pair),custody_signer=str(key),
         signed_receipt=str(attested),**params)
    play("media-custody.yml",True,custody_action="verify",share_receipt=str(attested),**params)
    with patch("time.time",return_value=test_pair["checked"]+3600):
        reject(lambda:media_share.check_receipt(attested,"north",test_pair["scope"]))
    original = attested.read_bytes()
    attested.write_bytes(releases.encode(dict(json.loads(original),uid=777777)))
    play("media-custody.yml",False,custody_action="verify",share_receipt=str(attested),**params)
    attested.write_bytes(original)
    pair = attested
    reject(lambda:media_share.check_receipt(pair,"north","b"*64))
    reject(lambda:media_share.check_receipt(pair,"north",test_pair["scope"],"b"*64))
    with patch.object(share_probe,"node",return_value="other"):
        reject(lambda:media_share.check_receipt(pair,"north",json.loads(pair.read_bytes())["scope"]))
    cfg["share_receipt"]=str(pair)
    assert str(copy.CHUNK) in transfer("two",2)
    assert (folder/"pack").read_bytes()==data
    reject(lambda:copy.run("copy",args,claim["token"]))
    transfer("two")
    (folder/"pack").write_bytes(b"broken")
    transfer("two",success=False)
    cfg.pop("share_receipt")
    cfg.update(transfer_sha256="0"*64,transfer_id="wrong",transfer_chunks=2)
    transfer("one",success=False)
    assert not (root/"north-wrong/pack").exists()
    print("PASS: isolated health transitions, bounded resume, changed prefix, lease fencing and pinned publication")
