"""Drive two-key changes and interrupted publication through the operational playbooks."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization as pem
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0,str(Path.cwd()/"backend"))
import media_custody as c
import media_journal as j
import media_ledger as ledger
import media_switch_log as log
import releases as r


def play(action,ok=True,**opts):
    book = "media-ledger.yml" if action in ("preview","register","recover") else "media-custody.yml"
    args = dict(media_tenant="north",custody_root=str(vault),**opts)
    if book=="media-ledger.yml":
        args.update(ledger_action=action,ledger_root=str(external))
    else:
        args.update(custody_action=action)
    proc = subprocess.run([Path(sys.executable).with_name("ansible-playbook"),"-i","localhost,",book,
                           "-e",json.dumps(args)],capture_output=True,text=True,timeout=60)
    assert (proc.returncode==0)==ok,proc.stdout[-700:]+proc.stderr[-300:]
    return proc.stdout


def keys(name):
    signer = Ed25519PrivateKey.generate()
    private,public = root/(name+".key"),root/(name+".pub")
    private.write_bytes(signer.private_bytes(pem.Encoding.PEM,pem.PrivateFormat.PKCS8,pem.NoEncryption()))
    private.chmod(0o600)
    public.write_bytes(signer.public_key().public_bytes(pem.Encoding.PEM,pem.PublicFormat.SubjectPublicKeyInfo))
    return str(public),str(private)


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp).resolve()
    vault,external,source = (root/n for n in ("vault","ledger","source"))
    for folder in (vault,external,source):
        folder.mkdir(mode=0o700)
    old,a = keys("old")
    new,b = keys("new")
    approval,_ = keys("approval")
    trust,_ = keys("handoff")
    route = dict(format="aevp-route/v1",tenant="north",generation=1,status="Testing",trust=trust,
                 request="a"*64,inventory="b"*64,candidate=["A","B"],fallback=["C","D"])
    log.record(source/"route",route,"Begin","c"*64)
    first = c.preserve(vault,"north",old,"first",source,route["head"],approval,a)["anchor"]
    play("register",custody_trust=old,ledger_previous="first",approved_anchor=first)
    initial = (vault/"north.latest").read_bytes()
    params = dict(custody_trust=old,custody_signer=a,custody_expected=first,next_trust=new,next_signer=b)
    play("rotate",False,**dict(params,next_signer=a))
    play("rotate",**params)
    changed = r.digest(j.load(vault/"north.latest","north","anchor"))
    play("inspect",False,custody_trust=old,custody_expected=changed)
    play("rotate",False,custody_trust=new,custody_signer=b,custody_expected=changed,next_trust=old,next_signer=a)
    # Loss after seal persistence, before the local pointer and external entry.
    (vault/"north.latest").write_bytes(initial)
    options = dict(custody_trust=new,ledger_previous=first)
    assert changed in play("preview",**options)
    play("recover",False,approved_anchor="0"*64,**options)
    play("register",False,approved_anchor=changed,**options)
    assert (vault/"north.latest").read_bytes()==initial
    original = j.store
    def fail_entry(path,data):
        if path.parent==external:
            raise OSError("disk offline")
        original(path,data)
    with patch.object(j,"store",side_effect=fail_entry):
        try:
            ledger.reconcile(vault,external,"north",new,first,"recover",changed)
            raise AssertionError("missing interruption")
        except OSError:
            assert len(ledger.records(external,"north"))==1
    play("recover",approved_anchor=changed,**options)
    play("recover",approved_anchor=changed,**options)
    assert len(ledger.records(external,"north"))==2
    route["status"]="Active"
    log.record(source/"route",route,"Commit","d"*64)
    final = c.preserve(vault,"north",new,changed,source,route["head"],approval,b)
    assert final["rotations"]==1 and final["events"]==2
    play("register",False,approved_anchor=final["anchor"],**options)
    play("register",custody_trust=new,ledger_previous=changed,approved_anchor=final["anchor"])
    (external/"000002.entry").write_bytes((external/"000001.entry").read_bytes())
    play("preview",False,custody_trust=new,ledger_previous=final["anchor"])
print("PASS: key retirement, historical validation, interrupted pointer and ledger, replay and corruption")
