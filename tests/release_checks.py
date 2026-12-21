"""Synthetic multi-layer ImageStream; fake companion pins exist only inside the test process."""
import io
import json
import os
from pathlib import Path
import sys
import subprocess
import tarfile
import tempfile
from unittest.mock import patch
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.exceptions import InvalidSignature

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"backend"),str(ROOT/"integration")]
import payload
import probe
import readiness as r
import install_guard
pins=json.loads(r.LOCK.read_bytes())


def reject(fn,*args):
    try:
        fn(*args)
    except (ValueError,KeyError,InvalidSignature,OSError):
        return
    raise AssertionError(fn)


def image(directory, layers, revision=""):
    directory.mkdir(parents=True)
    def write(raw):
        key=r.sha256(raw).hexdigest()
        (directory/key).write_bytes(raw)
        return dict(size=len(raw),digest="sha256:"+key)
    cfg=write(r.encode(dict(architecture="amd64",os="linux",config=dict(Labels={"org.opencontainers.image.revision":revision}))))
    manifest=r.encode(dict(schemaVersion=2,config=cfg,layers=[write(data) for data in layers]))
    (directory/"manifest.json").write_bytes(manifest)
    return "sha256:"+r.sha256(manifest).hexdigest()


def layer(name,data):
    stream=io.BytesIO()
    with tarfile.open(fileobj=stream,mode="w:gz") as archive:
        entry=tarfile.TarInfo("./release-manifests/"+name)
        raw=r.encode(data)
        entry.size=len(raw)
        archive.addfile(entry,io.BytesIO(raw))
    return stream.getvalue()


def test(folder,importer=None):
    media=folder/"media"
    domain=media/"apsara"
    signer,builder=Ed25519PrivateKey.generate(),Ed25519PrivateKey.generate()
    for name,key in (("report",signer),("build",builder)):
        (folder/name).write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    key=folder/"private"
    key.write_bytes(signer.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    key.chmod(0o600)
    entries={}
    versions=dict(payload.COMPANIONS["sidecars"],core=pins["core"],plugin=pins["plugin"],capa=pins["capa"]["tag"],
                  ccm=pins["ccm"],csi=pins["csi"]["tag"],bundle=pins["csi"]["tag"],catalog=pins["csi"]["tag"])
    proof=domain/"provenance"
    proof.mkdir(parents=True)
    for name,version in versions.items():
        revision=pins[name]["commit"] if name in ("capa","csi") else r.CCM_REVISION
        digest=image(domain/name,[name.encode()],revision)
        entries[name]=dict(version=version,digest=digest)
        if name in ("capa","csi","ccm"):
            repo="cloud-provider-alibaba-cloud" if name=="ccm" else pins[name]["repo"]
            body=dict(format="aevp-rebuild/v1",builder="lab-builder",domain="apsara",component=name,repository=repo,
                      revision=revision,platform="amd64",version=version,digest=digest)
            (proof/(name+".json")).write_bytes(r.encode(dict(body=body,signature=builder.sign(r.encode(body)).hex())))
    refs=[]
    for name in ("cli","installer","cluster-version-operator"):
        ref=image(domain/"payload"/name,[name.encode()])
        refs.append({"name":name,"from":dict(kind="DockerImage",name="example.test/ocp@"+ref)})
    stream=dict(kind="ImageStream",apiVersion="image.openshift.io/v1",metadata=dict(name="4.20.50"),spec=dict(tags=refs))
    layers=[layer("release-metadata",dict(version="4.20.50")),layer("image-references",stream)]
    entries["ocp"]=dict(version="4.20.50",digest=image(domain/"ocp",layers))
    policy=folder/"policy"
    policy.write_bytes(r.encode(dict(platform="amd64",domains=dict(apsara=entries))))
    args=("payload",str(policy),str(folder/"signed"),str(key),"","",str(media),str(folder/"report"),str(folder/"build"),"lab-builder")
    # The real lock must reject a synthetic bundle/catalog through both entry points.
    rejected=dict(readiness_kind="payload",readiness_action="payload",readiness_report=args[2],readiness_trust=args[7],
                  readiness_policy=args[1],readiness_key=args[3],image_media=args[6],build_trust=args[8],build_identity=args[9])
    if importer is None:
        run=subprocess.run([str(Path(sys.executable).with_name("ansible-playbook")),"-i","localhost,","readiness.yml",
                            "-e",json.dumps(rejected)],capture_output=True,text=True)
        assert run.returncode and "Check local images" in run.stdout and not Path(args[2]).exists()
    reject(probe.run,*args)
    with patch.dict(payload.COMPANIONS,{k:entries[k]["digest"] for k in ("bundle","catalog")}):
        index=folder/"media-index"
        probe.run(*args,str(index))
        if importer is None:
            cli=[str(Path(sys.executable).with_name("ansible-playbook")),"-i","localhost,","readiness.yml","-e"]
            params=dict(media_index=str(index),readiness_kind="payload",readiness_action="verify",readiness_report=args[2],readiness_trust=args[7])
            checked=subprocess.run(cli+[json.dumps(params)],capture_output=True,text=True)
            assert checked.returncode==0 and "Verified" in checked.stdout and "objects" in checked.stdout,checked.stdout[-600:]
        report=r.verify("payload",args[2],args[7])
        assert report["versions"] == {"apsara":"4.20.50"}
        assert report["summary"]["apsara"]["images"]==3 and report["summary"]["apsara"]["provenance"]
        with patch.dict(os.environ,AEVP_READINESS_TRUST=args[7],AEVP_PAYLOAD_REPORT=args[2],AEVP_MEDIA_INDEX=""):
            assert r.reports()["payload"]["status"]=="Rejected"
        with patch.dict(os.environ,AEVP_READINESS_TRUST=args[7],AEVP_PAYLOAD_REPORT=args[2],AEVP_MEDIA_INDEX=str(index)):
            guard=install_guard.baseline()
            assert guard["rehearsal"] and not guard["live"]
            assert r.covers(guard,"apsara","Local") and not r.covers(guard,"public","Local")
        with patch.dict(os.environ,AEVP_READINESS_TRUST=args[7],AEVP_PAYLOAD_REPORT=args[2],AEVP_MEDIA_INDEX=str(index)):
            from media_store import digests
            actual=r.reports()["payload"]
            stamp,graph=r.inventory(actual)
            assert actual==report  # field freeze independently verifies the report without a Portal workspace
            files=json.loads(index.read_bytes())["body"]["files"]
            renewal=folder/"renewed"
            with patch("readiness.time.time",return_value=report["expires"]-3500):
                renewal.write_bytes(r.record("payload",report["summary"],"amd64",signer,files))
                fresh=r.verify("payload",renewal,args[7])
                assert fresh["expires"]>actual["expires"]
                assert dict(fresh,digest=actual["digest"],expires=actual["expires"])==actual
                reject(r.inventory,fresh)
            assert actual["inventory"]==stamp and len(graph["apsara"])>30
            for sha,(size,path) in graph["apsara"].items():
                data=(media/path).read_bytes()
                assert len(data)==size and r.sha256(data).hexdigest()==sha
            item=dict(toolchain=dict(archives={}),compatibility=dict(mirror=None),route=dict(domain="apsara"))
            deployment=dict(items=[item],gate=dict(reports=dict(payload=actual)))
            assert digests(dict(result=dict(deployment=deployment)))==graph["apsara"].keys()
            if importer:
                importer(media,actual,graph["apsara"])
            packet=json.loads(index.read_bytes())
            packet["body"]["files"]["apsara"]["ocp"]["manifest.json"][1]+=1
            index.write_bytes(r.encode(packet))
            assert r.reports()["payload"]["status"]=="Rejected"
        check=(media,"amd64",dict(apsara=entries),pins,args[8],signer.public_key(),args[9])
        # A catalogued but different release cannot attest the same metadata.
        changed = dict(entries, ocp=dict(entries["ocp"], version="4.20.49"))
        reject(payload.verify,media,"amd64",dict(apsara=changed),*check[3:])
        reject(payload.verify,*check[:-1],"unknown")
        reject(payload.verify,*check[:4],args[7],*check[5:])
        for name in ("payload/cli","payload/installer","provenance/ccm.json","csi-resizer","catalog"):
            path=domain/name
            path.rename(folder/"moved")
            reject(payload.verify,*check)
            (folder/"moved").rename(path)
        path=proof/"csi.json"
        original=path.read_bytes()
        data=json.loads(original)
        data["body"]["revision"]="0"*40
        path.write_bytes(r.encode(data))
        reject(payload.verify,*check)
        data["signature"]=builder.sign(r.encode(data["body"])).hex()
        path.write_bytes(r.encode(data))
        reject(payload.verify,*check)
        path.write_bytes(original)
        blob=domain/"payload"/"installer"/r.sha256(b"installer").hexdigest()
        blob.write_bytes(b"corrupted")
        reject(payload.verify,*check)


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        test(Path(tmp).resolve())
    print("PASS: release references, companion pins, distinct rebuild attestations and tamper cases")
