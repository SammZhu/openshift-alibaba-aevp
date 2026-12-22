"""Run the real playbook in a disposable checkout with synthetic public pins only."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from unittest.mock import patch
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from release_checks import test, image, r, probe
import images

repo = Path.cwd()


def exercise(media, report, graph):
    lab = media.parent
    # Public release digests cannot be derived from artificial blobs. Change only
    # the isolated copy's pins, never expose a test switch in product code.
    for name in ("backend","persistence","fixtures","operator"):
        shutil.copytree(repo/name,lab/name,ignore=shutil.ignore_patterns("__pycache__","*.pyc"))
    for name in ("media-handoff.yml","media-reconcile.yml","media-remedy.yml","media-cutover.yml","media-custody.yml"):
        shutil.copyfile(repo/name,lab/name)
    policy = json.loads((lab/"policy").read_text())
    public = dict(policy["domains"]["apsara"])
    policy["domains"]["public"] = public
    shutil.copytree(media/"apsara",media/"public",ignore=shutil.ignore_patterns("provenance","ccm","csi","capa"))
    for name in ("capa","csi","ccm"):
        ref = image(media/"public"/name,[(name+"-public").encode()])
        public[name] = dict(public[name],digest=ref)
    lock = lab/"fixtures/deployment-lock.json"
    data = json.loads(lock.read_bytes())
    for name in ("capa","csi"):
        data[name]["image"] = public[name]["digest"]
    lock.write_bytes(r.encode(data))
    module = lab/"backend/readiness.py"
    ccm = public["ccm"]["digest"]
    module.write_text(module.read_text().replace(r.CCM_IMAGE,ccm))
    (lab/"dual").write_bytes(r.encode(policy))
    with patch.object(r,"LOCK",lock),patch.object(probe,"LOCK",lock),patch.object(images,"CCM_IMAGE",ccm):
        probe.run("payload",str(lab/"dual"),str(lab/"receipt"),str(lab/"private"),"","",str(media),
                  str(lab/"report"),str(lab/"build"),"lab-builder",str(lab/"index"))
    signer = Ed25519PrivateKey.generate()
    key,trust = lab/"key",lab/"trust"
    key.write_bytes(signer.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,
                                         serialization.NoEncryption()))
    key.chmod(0o600)
    trust.write_bytes(signer.public_key().public_bytes(serialization.Encoding.PEM,
                                                      serialization.PublicFormat.SubjectPublicKeyInfo))
    config = dict(media_tenant="north",public_replica=str(lab/"one"),apsara_replica=str(lab/"two"),
                handoff_trust=str(trust),handoff_destination=str(lab/"rebuilt"))
    env = dict(os.environ,AEVP_PAYLOAD_REPORT=str(lab/"receipt"),AEVP_MEDIA_INDEX=str(lab/"index"),
               AEVP_READINESS_TRUST=str(lab/"report"),LC_ALL="C.UTF-8")
    def play(action,success=True,**options):
        args = dict(config,handoff_action=action,**options)
        if "media_route" in args and action!="cutover":
            args.pop("public_replica")
            args.pop("apsara_replica")
        if action=="export":
            args.update(image_media=str(media),handoff_key=str(key))
        cli = Path(sys.executable).with_name("ansible-playbook")
        run = subprocess.run([cli,"-i","localhost,","media-custody.yml" if action=="custody" else "media-cutover.yml" if action=="cutover" else "media-remedy.yml" if action=="repair" else "media-reconcile.yml" if action=="compare" else "media-handoff.yml","-e",json.dumps(args)],
                             env=env,cwd=lab,text=True,capture_output=True,timeout=110)
        assert (run.returncode==0)==success,run.stdout[-1300:]+run.stderr[-400:]
    import media_acm_contract
    media_acm_contract.exercise(lab,env)
    play("export")
    key.unlink()
    media.rename(lab/"disconnected")
    play("verify")
    play("compare",reconciliation_report=str(lab/"good.json"))
    good = json.loads((lab/"good.json").read_text())
    assert good["consistent"] and good["common"]==good["both"]>0
    assert good["public"]["expected"]!=good["apsara"]["expected"]
    play("compare",False,media_tenant="south")
    play("compare",False,reconciliation_report=str(lab/"good.json"))
    if os.getenv("PGHOST","").startswith("/tmp/aevp-"):
        subprocess.run([sys.executable,"-E","-B","backend/media_handoff.py","attest","north",
                        str(lab/"one"),str(lab/"two"),str(trust)],cwd=lab,env=env,check=True,timeout=60)
        import media_worker
        from ledger import connect
        from media_service import summary
        with connect(media_worker.DATABASES["north"]) as db:
            assert [x["domain"] for x in summary(db)["handoff"]["domains"]]==["public","apsara"]
        with connect(media_worker.DATABASES["south"]) as db:
            assert summary(db)["handoff"] is None
    play("verify",False,media_tenant="south")
    play("verify",False,public_replica=str(lab/"two"),apsara_replica=str(lab/"one"))
    play("verify",False,handoff_trust=str(lab/"report"))
    for item in ("one","two"):
        shutil.copytree(lab/item,lab/(item+"-spare"))
    obj = next((lab/"two"/"objects").iterdir())
    old = obj.read_bytes()
    obj.chmod(0o600)
    obj.write_bytes(b"corrupt")
    missing = next((lab/"one"/"objects").iterdir())
    extra = missing.with_name("unexpected")
    missing.rename(extra)
    play("compare",False,reconciliation_report=str(lab/"bad.json"))
    bad = json.loads((lab/"bad.json").read_text())
    assert bad["public"]["missing"]==bad["public"]["extra"]==bad["apsara"]["corrupt"]==1
    assert not bad["consistent"] and extra.exists()
    assert bad["differences"]["public"]["missing"]==[missing.name]
    assert bad["differences"]["apsara"]["corrupt"]==[obj.name]
    assert "unexpected" not in str(bad)
    request = lab/"remedy.json"
    params = dict(public_donor=str(lab/"one-spare"),apsara_donor=str(lab/"two-spare"),
                  remedy_destination=str(lab/"healed"),remedy_request=str(request),
                  remedy_approval=str(lab/"approved"),remedy_trust=str(lab/"witness.pem"))
    play("repair",remedy_action="plan",**params)
    play("repair",False,remedy_action="apply",**params)
    approved = r.fingerprint(json.loads(request.read_bytes()))
    play("repair",False,remedy_action="approve",approved_plan="a"*64,remedy_signer=str(lab/"witness.key"),**params)
    play("repair",False,remedy_action="approve",approved_plan=approved,remedy_signer=str(lab/"witness.key"),
         **dict(params,remedy_destination=str(lab/"wrong")))
    play("repair",remedy_action="approve",approved_plan=approved,remedy_signer=str(lab/"witness.key"),**params)
    extra.rename(missing)
    play("repair",False,remedy_action="apply",**params)
    missing.rename(extra)
    play("repair",remedy_action="apply",**params)
    assert json.loads((lab/"healed/verified.json").read_bytes())["consistent"]
    route = lab/"routes"
    route.mkdir(mode=0o700)
    def trial(n):
        req = lab/f"switch-{n}.json"
        options = dict(media_route=str(route),switch_request=str(req),switch_approval=str(lab/f"grant-{n}"),
                       fallback_public=params["public_donor"],fallback_apsara=params["apsara_donor"],
                       remedy_destination=params["remedy_destination"],switch_trust=params["remedy_trust"],
                       switch_probe=str(lab/f"trial-{n}"))
        play("cutover",switch_action="plan",**options)
        options["approved_plan"] = r.fingerprint(json.loads(req.read_bytes()))
        play("cutover",switch_action="approve",switch_signer=str(lab/"witness.key"),**options)
        return options
    def status():
        return json.loads((route/"route").read_bytes())["status"]
    first = trial(1)
    play("cutover",False,switch_action="switch",**dict(first,switch_probe=str(lab/"other")))
    assert not (route/"route").exists()
    play("cutover",switch_action="switch",**first)
    assert status()=="Active" and (lab/"trial-1/public").is_dir()
    play("verify",media_route=str(route))
    play("cutover",switch_action="rollback",**first)
    assert status()=="Reverted"
    play("cutover",False,switch_action="switch",**first)
    second = trial(2)
    consumer = lab/"media-handoff.yml"
    original = consumer.read_bytes()
    consumer.write_text("---\n- hosts: localhost\n  gather_facts: false\n  tasks:\n    - ansible.builtin.fail: {}\n")
    play("cutover",False,switch_action="switch",**second)
    consumer.write_bytes(original)
    assert status()=="Reverted"
    play("verify",media_route=str(route))
    third = trial(3)
    cli = [sys.executable,"-E","-B","backend/media_route.py","begin","north",str(route),str(trust),
           third["switch_trust"],third["switch_request"],third["switch_approval"],third["fallback_public"],
           third["fallback_apsara"],third["remedy_destination"],third["switch_probe"],third["approved_plan"]]
    subprocess.run(cli,cwd=lab,env=env,check=True,capture_output=True,timeout=60)
    assert status()=="Testing"
    play("verify",False,media_route=str(route))
    play("cutover",False,switch_action="recover",**second)
    backup = lab/"two-spare"
    backup.rename(lab/"quarantined")
    play("cutover",False,switch_action="recover",**third)
    assert status()=="Testing"
    (lab/"quarantined").rename(backup)
    play("cutover",switch_action="recover",**third)
    assert status()=="Reverted"
    fourth = trial(4)
    play("cutover",switch_action="stage",**fourth)
    assert status()=="Testing"
    challenge = lab/"extension-request"
    packet = lab/"extension"
    play("cutover",switch_action="challenge",switch_challenge=str(challenge),**fourth)
    renewal = dict(fourth,switch_challenge=str(challenge),switch_extension=str(packet),
                   extension_seconds=7200,challenge_digest=r.fingerprint(json.loads(challenge.read_bytes())),
                   switch_signer=str(lab/"witness.key"))
    play("cutover",False,switch_action="renew",**dict(renewal,extension_seconds=86401))
    play("cutover",switch_action="renew",**renewal)
    grant = json.loads(packet.read_bytes())
    import media_route
    import media_switch_log as audit_log
    row = json.loads((route/"route").read_bytes())
    pub = serialization.load_pem_public_key(Path(fourth["switch_trust"]).read_bytes())
    issued,expires = (grant["grant"][k] for k in ("issued","expires"))
    for instant,ok in ((issued-1,False),(issued,True),(expires-.01,True),(expires,False)):
        with patch("time.time",return_value=instant):
            try:
                audit_log.authorize(row,grant["grant"]["body"]["scope"],pub,grant)
                assert ok
            except ValueError:
                assert not ok
    # Simulate a slow verification finishing exactly at expiry, with real grant checks.
    authorize = audit_log.authorize
    ticks = iter([issued,expires])
    def timed(*args):
        with patch("time.time",return_value=next(ticks)):
            authorize(*args)
    with patch.dict(os.environ,env),patch.object(media_route,"recheck_probe"),patch.object(
            media_route,"verify_pair") as verify,patch.object(audit_log,"authorize",side_effect=timed):
        try:
            media_route.change("activate","north",route,trust,Path(fourth["switch_trust"]),
                Path(fourth["switch_request"]),Path(fourth["switch_approval"]),
                [Path(fourth[k]) for k in ("fallback_public","fallback_apsara")],
                Path(fourth["remedy_destination"]),Path(fourth["switch_probe"]),[row["request"],str(packet)])
            raise AssertionError("expired during verification")
        except ValueError:
            assert verify.call_count==2 and json.loads((route/"route").read_bytes())==row
    vault = lab/"vault"
    vault.mkdir(mode=0o700)
    custodian = Ed25519PrivateKey.generate()
    secret = lab/"archive.key"
    secret.write_bytes(custodian.private_bytes(
        serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    secret.chmod(0o600)
    cert = lab/"archive.pub"
    cert.write_bytes(custodian.public_key().public_bytes(serialization.Encoding.PEM,
                                                         serialization.PublicFormat.SubjectPublicKeyInfo))
    archive = dict(custody_root=str(vault),custody_trust=str(cert))
    save = dict(archive,custody_action="preserve",media_route=str(route),switch_trust=fourth["switch_trust"],
                custody_signer=str(secret))
    play("custody",custody_expected="first",audit_head=row["head"],**save)
    def anchor():
        return r.fingerprint(json.loads((vault/"north.latest").read_bytes()))
    previous = anchor()
    damaged = dict(grant,signature="00"*64)
    packet.write_bytes(r.encode(damaged))
    play("cutover",False,switch_action="activate",switch_extension=str(packet),**fourth)
    assert status()=="Testing"
    packet.write_bytes(r.encode(grant))
    play("cutover",switch_action="activate",switch_extension=str(packet),**fourth)
    assert status()=="Active"
    play("cutover",False,switch_action="activate",switch_extension=str(packet),**fourth)
    head = json.loads((route/"route").read_bytes())["head"]
    play("cutover",switch_action="audit",audit_head=head,**fourth)
    play("cutover",False,switch_action="audit",audit_head="a"*64,**fourth)
    play("custody",False,custody_expected="first",audit_head=head,**save)
    play("custody",custody_expected=previous,audit_head=head,**save)
    inspection = dict(archive,custody_action="inspect")
    route.rename(lab/"detached")
    play("custody",custody_expected=anchor(),**inspection)
    play("custody",False,custody_expected=previous,**inspection)
    from media_custody import archive_view
    old_seal = vault/(previous+".seal")
    orphan = vault/("a"*64+".seal")
    orphan.write_bytes(old_seal.read_bytes())
    try:
        archive_view(vault,"north",cert,anchor())
        raise AssertionError("unpublished anchor")
    except ValueError:
        pass
    orphan.unlink()
    old_seal.rename(lab/"lost")
    play("custody",False,custody_expected=anchor(),**inspection)
    (lab/"lost").rename(old_seal)
    (lab/"detached").rename(route)
    audit = route/(head+".audit")
    raw = audit.read_bytes()
    audit.write_bytes(r.encode(dict(json.loads(raw),event="Fake")))
    play("cutover",False,switch_action="audit",audit_head=head,**fourth)
    play("verify",False,media_route=str(route))
    audit.write_bytes(raw)
    play("verify",media_route=str(route))
    assert extra.exists() and obj.read_bytes()==b"corrupt"
    play("repair",False,remedy_action="apply",**params)
    extra.rename(missing)
    play("rebuild",False)
    assert not (lab/"rebuilt").exists()
    obj.write_bytes(old)
    # Kill only a disposable copy after one durable object and a torn write.
    helper = lab/"backend/media_handoff.py"
    clean = helper.read_text()
    helper.write_text(clean.replace("            sync_dir(path.parent)",
        "            sync_dir(path.parent)\n            tmp.write_bytes(b'torn')\n            os._exit(71)"))
    play("rebuild",False)
    helper.write_text(clean)
    stage, = lab.glob(".aevp-restore-*")
    retained, = [p for p in (stage/"public").rglob("*") if p.is_file()]
    original = retained.read_bytes()
    inode = retained.stat().st_ino
    assert (stage/".partial").read_bytes()==b"torn" and not (lab/"rebuilt").exists()
    retained.chmod(0o600)
    retained.write_bytes(b"damaged")
    retained.chmod(0o440)
    play("rebuild",False)
    assert not (lab/"rebuilt").exists()
    retained.chmod(0o600)
    retained.write_bytes(original)
    retained.chmod(0o440)
    play("rebuild")
    assert (lab/"rebuilt"/retained.relative_to(stage)).stat().st_ino==inode and not stage.exists()
    play("rebuild",False)
    (lab/"disconnected").rename(media)
    for src in media.rglob("*"):
        if src.is_file():
            dest = lab/"rebuilt"/src.relative_to(media)
            assert dest.read_bytes()==src.read_bytes() and not src.samefile(dest)
    print("PASS: signed dual replicas, offline recovery, tenant and domain isolation, wrong trust, tamper and replay")


with tempfile.TemporaryDirectory() as folder:
    test(Path(folder).resolve(),exercise)
