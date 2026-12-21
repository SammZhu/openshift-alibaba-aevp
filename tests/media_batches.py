"""Two clusters share one signed set and two incremental tar files."""
from copy import deepcopy
import io
import os
from pathlib import Path
import tarfile
import subprocess
import sys
import json
from types import SimpleNamespace
import threading
import time
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization

import media_batch as batch
import media_restore as restore
import media_worker as worker
from media_db import connect
from repository import Conflict
from releases import BUILTIN, POLICY, encode, install
from hashlib import sha256


def deny(call,*args):
    try:
        call(*args)
    except (Conflict,ValueError,OSError):
        return
    raise AssertionError("accepted invalid media action")


def fixture(media,report,graph,callback):
    base=media.parent
    version=report["versions"]["apsara"]
    catalog=deepcopy(BUILTIN)
    sizes={}
    blobs={k:(media/path).read_bytes() for k,(_,path) in graph.items()}
    for tool,pair in catalog[version]["amd64"].items():
        data=("fixture-"+tool).encode()
        pair[0]=key=sha256(data).hexdigest()
        blobs[key]=data
        sizes[key]=len(data)
    now=int(time.time())
    body=dict(format="aevp-releases/v1",sequence=2,issued=now-10,expires=now+1800,
              tools=catalog,policy=POLICY,discoveries=[],mirrors=[])
    signer=Ed25519PrivateKey.generate()
    home=base/"catalog"
    home.mkdir()
    install(home,encode(dict(body=body,signature=signer.sign(encode(body)).hex())),
            signer.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    archives=[]
    for i in (0,1):
        path=base/f"mirror-{i}.tar"
        with tarfile.open(path,"w") as tar:
            for k in list(graph)[i::2]:
                entry=tarfile.TarInfo("docker/registry/v2/blobs/sha256/"+k[:2]+"/"+k+"/data")
                entry.size=len(blobs[k])
                tar.addfile(entry,io.BytesIO(blobs[k]))
        archives.append(dict(path=str(path),sha256=sha256(path.read_bytes()).hexdigest()))
    for k in sizes:
        path=base/(k+".tar.gz")
        path.write_bytes(blobs[k])
        archives.append(dict(path=str(path),sha256=k))
    targets=[dict(name=n,domain="apsara",version=version,arch="amd64",executionArch="amd64")
             for n in ["cluster-a","cluster-b"]]
    cfg=dict(tenant="north",targets=targets,tools=sizes,capacity=1024**3,reserve=1024,archives=archives)
    source=base/"batch.json"
    source.write_bytes(encode(cfg))
    with patch.dict(os.environ,AEVP_MEDIA_BATCH_NORTH=str(source),AEVP_RELEASE_HOME=str(home)):
        callback(cfg,source,blobs)


def exercise(lab,media,report,graph):
    def check(cfg,source,blobs):
        destination=lab/"approved.json"
        policy={"media_"+k:v for k,v in cfg.items()}
        policy["media_output"]=str(destination)
        cmd=[str(Path(sys.executable).with_name("ansible-playbook")),"-i","localhost,","media-batch.yml",
             "-e",json.dumps(policy)]
        result=subprocess.run(cmd,text=True,capture_output=True,env=dict(os.environ,LC_ALL="C.UTF-8"),timeout=60)
        assert result.returncode==0,result.stdout[-800:]
        assert json.loads(destination.read_bytes())==cfg
        assert subprocess.run(cmd,capture_output=True,env=dict(os.environ,LC_ALL="C.UTF-8"),timeout=60).returncode
        database=worker.DATABASES["north"]
        space=SimpleNamespace(account="north",lab=lab,database=database,mirror=None)
        node="a"*16
        mock=SimpleNamespace(space=space,node=node,shutdown=threading.Event())
        def act(action,data,actor="alice"):
            with connect(database) as db:
                batch.handle(db,space,action,data,actor)
        def state():
            with connect(database) as db:
                return batch.snapshot(db,space)
        def request():
            snap=state()
            act("request-media",dict(revision=snap["revision"]))
            return dict(id=state()["tasks"][0]["id"])
        def claim():
            with connect(database) as db:
                return batch.take(db,node)[0]
        snap=state()
        assert snap["status"]=="Ready",snap
        assert snap["summary"]["saved"]==snap["summary"]["total"]==sum(map(len,blobs.values()))
        assert snap["need"]["scratch"]==max(map(len,blobs.values()))
        ref=request()
        deny(act,"approve-media",ref)
        deny(act,"approve-media",dict(ref,worker="x"),"bob")
        deny(request)
        source.write_bytes(encode(dict(cfg,capacity=2048)))
        deny(act,"approve-media",ref,"bob")
        act("reject-media",ref,"bob")
        small=request()
        deny(act,"approve-media",small,"bob")
        act("cancel-media",small)
        source.write_bytes(encode(cfg))
        ref=request()
        act("approve-media",ref,"bob")
        assert state()["tasks"][0]["reserved"]==snap["need"]["peak"]
        task=claim()
        act("cancel-media",ref)
        deny(restore.process,"validate","north",lab/"media",task,node)
        with connect(database) as db:
            batch.settle(db,task,node,False)
        assert state()["tasks"][0]["phase"]=="Cancelled"
        ref=request()
        act("approve-media",ref,"bob")
        task=claim()
        args=("north",lab/"media",task,node)
        wrong=Path(cfg["archives"][1]["path"])
        original=wrong.read_bytes()
        wrong.write_bytes(original+b"!")
        deny(restore.process,"validate",*args)
        wrong.write_bytes(original)
        with connect(database) as db:
            assert batch.take(db,"b"*16) is None
        assert state()["tasks"][0]["phase"]=="Failed"
        deny(restore.process,"restore",*args)
        source.write_bytes(encode(dict(cfg,archives=cfg["archives"][:1])))
        ref=request()
        act("approve-media",ref,"bob")
        task=claim()
        deny(restore.process,"restore","north",lab/"media",task,node)
        restore.process("validate","north",lab/"media",task,node)
        deny(restore.process,"restore","north",lab/"media",task,node)
        with connect(database) as db:
            batch.settle(db,task,node,False)
        assert 0<state()["need"]["missing"]<len(blobs)
        source.write_bytes(encode(cfg))
        ref=request()
        act("approve-media",ref,"bob")
        task=claim()
        with connect(database) as db,patch.dict(os.environ,LC_ALL="C.UTF-8"):
            db.autocommit=True
            batch.run(mock,task,db)
        snap=state()
        row=snap["tasks"][0]
        assert row["phase"]=="Succeeded" and row["completed"]==len(blobs) and row["reserved"]==0,snap
        assert snap["need"]["peak"]==0
        restored=lab/"media"/"north"/"restored"/task
        for entry in media.rglob("*"):
            if entry.is_file():
                assert (restored/entry.relative_to(media)).read_bytes()==entry.read_bytes()
        for tool,kind in [("oc","client"),("openshift-install","install")]:
            name=f"openshift-{kind}-linux-4.20.50.tar.gz"
            assert (restored/"tools"/"4.20.50"/"amd64"/name).read_bytes()==("fixture-"+tool).encode()
        assert not any(term in str(snap) for term in ("batch.json","mirror-0.tar","alice","bob"))
        ref=request()
        with connect(database) as db:
            db.execute("UPDATE media_batches SET expires=now()-interval '1 second' WHERE id=%s",(ref["id"],))
            batch.expire(db)
        assert state()["tasks"][0]["phase"]=="Expired"
    fixture(media,report,graph,check)
    for name,kind in [("../outside",tarfile.REGTYPE),("/private",tarfile.REGTYPE),("redirect",tarfile.SYMTYPE)]:
        buf=io.BytesIO()
        with tarfile.open(fileobj=buf,mode="w") as tar:
            info=tarfile.TarInfo(name)
            info.type=kind
            tar.addfile(info)
        buf.seek(0)
        deny(list,restore.members(buf))
    print("PASS: batch approval, deduplication, incremental restore, cancellation, capacity, expiry and recovery")
