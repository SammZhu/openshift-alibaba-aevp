"""Offline fault injection. Only disposable tenant databases and a loopback TLS server."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import ssl
import subprocess
import sys
import threading
import time

import os
from unittest.mock import patch
import psycopg
sys.path.insert(0,str(Path("backend").resolve()))
import media_worker as worker
import media_store as store
from ledger import connect
from repository import Conflict
from releases import encode
from release_io import MANIFEST

lab = Path(sys.argv[1]).resolve()
assert lab.name.startswith("media-regression-")
db_name = worker.DATABASES["north"]
volume = lab/"media"
calls = Counter()
payload = b"private fixture"
objects = {"/oss/cli":payload, "/bucket/cache":b"s3 archive", "/bad":b"wrong bytes"}


def digest(data):
    return sha256(data).hexdigest()


def deny(call,*args):
    try:
        call(*args)
    except (Conflict, ValueError, OSError, psycopg.errors.RaiseException):
        return
    raise AssertionError("unexpected admission")


def ref(data):
    return dict(digest="sha256:"+digest(data),size=len(data))


config=encode(dict(architecture="amd64",os="linux",config={}))
manifest=encode(dict(schemaVersion=2,config=ref(config),layers=[ref(b"layer")]))
oci={"/v2/ocp/install/manifests/"+ref(manifest)["digest"]:(manifest,MANIFEST[0]),
     "/v2/ocp/install/blobs/"+ref(config)["digest"]:(config,"application/octet-stream")}


class Source(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_GET(self):
        path,_,query=self.path.partition("?")
        calls[path]+=1
        if path=="/rotate" and query=="expired":
            ticket(origin+"/rotate?signature=private-fixture")
            self.send_response(403)
            self.end_headers()
            return
        if path in oci and self.headers.get("Authorization")=="Bearer fixture":
            data,kind=oci[path]
        elif path in objects and query=="signature=private-fixture" and not self.headers.get("Authorization"):
            time.sleep(1)
            data,kind=objects[path],"application/octet-stream"
        else:
            self.send_response(302)
            self.send_header("Location","/denied")
            self.end_headers()
            return
        if path.startswith("/resume"):
            if calls[path]==1:
                self.send_response(200)
                self.send_header("Content-Length",str(len(data)))
                self.end_headers()
                self.wfile.write(data[:5])
                return
            assert self.headers["Range"]=="bytes=5-"
            if path!="/resume-full":
                self.send_response(206)
                self.send_header("Content-Range",f"bytes {6 if path=='/resume-bad' else 5}-{len(data)-1}/{len(data)}")
                data=data[5:]
            else:
                self.send_response(200)
        else:
            self.send_response(200)
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Content-Type",kind)
        self.end_headers()
        self.wfile.write(data)


def ticket(value):
    secret.write_text(value)
    secret.chmod(0o600)


def execute(spec,identity="test",online=True):
    return worker.execute("north",volume,spec,identity,online,secret,ca)


def task(identity):
    result=subprocess.run([sys.executable,"-E","-B","backend/media_worker.py","north",volume,lab/"oss.json",
                           identity,"yes",secret,ca],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                          timeout=45,text=True)
    assert "private-fixture" not in result.stdout and not result.returncode,result.stdout
    return json.loads(result.stdout)["status"]


subprocess.run([sys.executable,"enterprise/cert.py",lab],check=True)
ca,secret=lab/"tls.pem",lab/"ticket"
tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
tls.load_cert_chain(ca,lab/"tls.key")
with ThreadingHTTPServer(("127.0.0.1",0),Source) as server:
    server.socket=tls.wrap_socket(server.socket,server_side=True)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    origin="https://127.0.0.1:"+str(server.server_port)
    spec=dict(store="OSS",origin=origin,path="/oss/cli",digest=digest(payload))
    (lab/"oss.json").write_bytes(encode(spec))
    ticket(origin+"/oss/cli?signature=private-fixture")
    deny(execute,spec,"blocked",False)
    assert not calls
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes=list(pool.map(task,["pod-a","pod-b"]))
    assert sorted(outcomes) in (["Busy","Published"],["Published","Reused"]),outcomes
    assert task("pod-c")=="Reused" and calls["/oss/cli"]==1
    assert (volume/"north"/"sha256"/digest(payload)).read_bytes()==payload
    s3=dict(spec,store="S3",path="/bucket/cache",digest=digest(objects["/bucket/cache"]))
    deny(execute,s3)  # wrong signed URL path
    ticket(origin+s3["path"]+"?signature=private-fixture")
    assert execute(s3)=="Published"
    ticket(origin+"/bad?signature=private-fixture")
    deny(execute,dict(s3,path="/bad",digest=digest(b"expected")))
    assert not list((volume/"north"/"staging").iterdir())
    ticket(origin+"/redirect?signature=private-fixture")
    deny(execute,dict(s3,path="/redirect",digest=digest(b"redirect")))
    assert "/denied" not in calls
    ticket("fixture")
    image=dict(store="OCI",origin=origin,repository="ocp/install",domain="public",arch="amd64",
               version="4.20.50",digest=digest(manifest))
    assert execute(image)=="ManifestVerified"
    deny(execute,dict(image,arch="arm64"))
    assert execute(image)=="ManifestVerified"
    for path in ("/resume","/resume-full","/resume-bad"):
        objects[path]=path.encode()+b" fixture"
        key=digest(objects[path])
        spec=dict(s3,path=path,digest=key)
        ticket(origin+path+"?signature=private-fixture")
        deny(execute,spec)
        part=volume/"north"/"partial"/key
        assert part.read_bytes()==objects[path][:5]
        if path=="/resume-bad":
            deny(execute,spec)
            assert not (volume/"north"/"sha256"/key).exists()
        else:
            assert execute(spec,"new-worker")=="Published" and not part.exists()
            assert (volume/"north"/"sha256"/key).read_bytes()==objects[path]
    objects["/rotate"]=b"new credential"
    ticket(origin+"/rotate?expired")
    with patch.dict(os.environ,AEVP_MEDIA_DATABASE_FILE="mounted"):
        with (lab/"rotation.out").open("w+b") as out:
            worker.object_get(dict(s3,path="/rotate",digest=digest(objects["/rotate"])),secret,ca,out,
                              lambda:None,lab/"rotate.partial")
            assert calls["/rotate"]==2
    server.shutdown()

local=lab/"local"
local.write_bytes(b"customer archive")
spec=dict(store="PVC",digest=digest(local.read_bytes()),source=str(local))
(lab/"local.json").write_bytes(encode(spec))
assert execute(spec)=="Published"
local.unlink()
assert execute(spec)=="Reused"
cached=volume/"north"/"sha256"/spec["digest"]
baseline=worker.reconcile("north",volume,"audit")["Failed"]
cached.chmod(0o600)
cached.write_bytes(b"corrupt")
deny(execute,spec)
with connect(db_name) as db:
    assert store.snapshot(db)["stores"]["PVC"]["failed"] >= 1
assert worker.reconcile("north",volume,"audit")["Failed"]==baseline+1
cached.unlink()
assert worker.reconcile("north",volume,"audit")["Failed"]==baseline+1
orphan=volume/"north"/"sha256"/digest(b"orphan")
orphan.write_bytes(b"orphan")
assert worker.reconcile("north",volume,"audit")["Verified"]>=1
with connect(db_name) as db:
    graph={orphan.name:(6,"public/a/config"),spec["digest"]:(16,"public/b/config")}
    need=store.estimate(db,graph,12)
    assert need["missing"]==1 and need["bytes"]==16 and need["shortfall"]==20
    assert store.estimate(db,{orphan.name:(7,"p")},0)["missing"]==1
profile=lab/"profile.json"
profile.write_bytes(encode(dict(host="db.example.test",port=5432,tenant="north",password="fixture")))
with patch.dict(os.environ,AEVP_MEDIA_DATABASE_FILE=str(profile)),patch("media_db.psycopg.connect") as db:
    deny(worker.connect,worker.DATABASES["south"])
    assert not db.called
    worker.connect(db_name)
    profile.write_bytes(encode(dict(host="db.example.test",port=5432,tenant="north",password="rotated")))
    worker.connect(db_name)
    assert db.call_args.kwargs["password"]=="rotated"
    assert db.call_args.kwargs["sslmode"]=="verify-full" and db.call_args.kwargs["user"]=="aevp_a1_media"
local.write_bytes(b"customer archive")
assert execute(spec)=="Published"
with connect(worker.DATABASES["south"]) as db:
    assert not any(s["total"] for s in store.snapshot(db)["stores"].values())
with connect(db_name) as db:
    snap=store.snapshot(db)
    for name in store.STORES:
        assert snap["stores"][name]["ready"]>0
    assert "private-fixture" not in str(snap)
    key=digest(b"recovery")
    old=store.claim(db,"PVC",key,"pod-a")
    store.renew(db,old)
    assert not store.claim(db,"PVC",key,"pod-b")
    db.execute("UPDATE media_objects SET deadline=now()-interval '1 second' WHERE digest=%s",(key,))
with connect(db_name) as db:
    new=store.claim(db,"PVC",key,"pod-b")
    assert new[3]==old[3]+1
    callbacks=[]
    deny(store.finish,db,old,123,lambda: callbacks.append(1))
    deny(store.renew,db,old)
    assert not callbacks
    store.finish(db,new,123)
    assert not store.claim(db,"PVC",key,"pod-c")
    db.execute("UPDATE media_objects SET observed=now()-interval '2 hours' WHERE digest=%s",(key,))
    assert store.snapshot(db)["stores"]["PVC"]["stale"]>=1
    assert store.claim(db,"PVC",key,"pod-c")[3]==3
    with db.transaction(force_rollback=True):
        deny(db.execute,"DELETE FROM media_objects WHERE digest=%s",(key,))
    db.execute("UPDATE media_objects SET phase='Failed',holder=NULL,deadline=NULL WHERE digest=%s",(key,))
print("PASS: tenant PVC, HTTPS OCI/OSS/S3 reads, concurrent workers, reuse, expiry, fencing and recovery")

# Recreate an older installation manifest in a private schema and replay the actual migration.
from psycopg.types.json import Jsonb
with connect(db_name) as db, db.transaction(force_rollback=True):
    db.execute("CREATE SCHEMA migration_test")
    db.execute("SET LOCAL search_path TO migration_test")
    db.execute("CREATE TABLE frozen_plans(digest text PRIMARY KEY,manifest jsonb)")
    archive, release, mirrored = (digest(x) for x in (b"client",b"payload",b"mirror"))
    item = dict(route=dict(domain="public"),toolchain=dict(archives=dict(oc=[archive,"0"*64])),
                compatibility=dict(mirror="sha256:"+mirrored))
    report = dict(payload=dict(releases=dict(public="sha256:"+release)))
    doc = dict(result=dict(deployment=dict(items=[item],gate=dict(reports=report))))
    db.execute("INSERT INTO frozen_plans VALUES ('test',%s)",(Jsonb(doc),))
    db.execute(Path("persistence/migrations/015.sql").read_text())
    store.verify_pins(db,"test",doc)
    store.pin(db,"test",doc)
    assert store.snapshot(db)["protected"] == 3
    frozen = store.claim(db,"PVC",archive,"writer")
    store.finish(db,frozen,100)
    for statement in ["DELETE FROM media_objects","UPDATE media_objects SET store='OSS'",
                      "DELETE FROM media_pins","UPDATE media_pins SET digest=repeat('a',64)"]:
        with db.transaction(force_rollback=True):
            deny(db.execute,statement)
    store.verify_pins(db,"test",doc)
print("PASS: migrated pre-existing plan, protected mirror, payload and tool archives")


from release_checks import test as release_fixture


def import_check(media,report,graph):
    from media_batches import exercise
    exercise(lab,media,report,graph)
    wizard=dict(gate=dict(reports=dict(payload=report)))
    def need():
        with connect(worker.DATABASES["south"]) as db:
            return store.preflight(db,wizard,volume)["domains"]["apsara"]
    before=need()
    assert before["missing"]==len(graph) and before["bytes"]==sum(size for size,_ in graph.values())
    assert worker.reconcile("south",volume,"load",media,"apsara")==dict(Verified=len(graph),Failed=0,Busy=0)
    assert not need()["missing"]
    cache=volume/"south"/"sha256"
    key=next(iter(graph))
    (cache/key).unlink()
    assert worker.reconcile("south",volume,"audit")["Failed"]==1 and need()["missing"]==1
    assert worker.reconcile("south",volume,"resume",media,"apsara")["Verified"]==len(graph)
    assert not need()["missing"]


(lab/"fixture").mkdir()
release_fixture(lab/"fixture",import_check)
print("PASS: verified graph import, missing file, single-object repair and wizard preflight")
