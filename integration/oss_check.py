"""Use the actual SDK serializer, signing and response parser against loopback only."""
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import sys
import tempfile
from threading import Thread
from urllib.parse import urlsplit
import requests
import alibabacloud_oss_v2 as oss
from alibabacloud_oss_v2.transport.requests_client import RequestsHttpClient

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from enterprise.oss import SDKBucket, grant_provider
from enterprise.vault import store, restore
from enterprise.evidence_store import transfer
engineering = len(sys.argv) == 4
reviewing = engineering and sys.argv[2] == "restore"
access = "STS.review" if reviewing else "STS.fixture"
token = "readonly-fixture" if reviewing else "temporary-fixture"

source, target = "1"*16, "2"*16
role = f"acs:ram::{target}:role/aevp-archive"
session = "aevp-audit"
grant = {"AssumedRoleUser":{"Arn":f"{role}/{session}"},
         "Credentials":{"AccessKeyId":"STS.fixture","AccessKeySecret":"synthetic-only",
                        "SecurityToken":"temporary-fixture","Expiration":(datetime.now(timezone.utc)+timedelta(minutes=5)).isoformat()}}
objects = {}
owner, version = target, ""
writes = 0


class Fixture(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def response(self, body, status=200):
        self.send_response(status)
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Content-Type","application/xml")
        self.send_header("x-oss-request-id","fixture")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        global writes
        url = urlsplit(self.path)
        if (not self.headers.get("Authorization","").startswith(f"OSS4-HMAC-SHA256 Credential={access}/")
                or self.headers.get("x-oss-security-token") != token or (reviewing and self.command != "GET")):
            return self.response(b"",403)
        if url.path.rstrip("/") == "/audit-lab" and self.command == "GET":
            if url.query == "acl=":
                return self.response(f"<AccessControlPolicy><Owner><ID>{owner}</ID></Owner><AccessControlList><Grant>private</Grant></AccessControlList></AccessControlPolicy>".encode())
            if url.query == "versioning=":
                return self.response(f"<VersioningConfiguration>{version}</VersioningConfiguration>".encode())
            if url.query == "worm=":
                return self.response(Path("enterprise/locked.xml").read_bytes())
        if url.path.startswith("/audit-lab/engineering/" if engineering else "/audit-lab/audit/"):
            if self.command == "GET" and url.path in objects:
                return self.response(objects[url.path])
            if self.command == "PUT" and self.headers.get("x-oss-forbid-overwrite") == "true":
                if url.path in objects:
                    return self.response(b"<Error><Code>FileAlreadyExists</Code><Message>exists</Message></Error>",409)
                objects[url.path] = self.rfile.read(int(self.headers["Content-Length"]))
                writes += 1
                return self.response(b"")
        return self.response(b"",400)

    do_PUT = do_GET


def refuse(action):
    try:
        action()
    except ValueError:
        return
    raise AssertionError("unsafe OSS policy accepted")


refuse(lambda:grant_provider(target,target,role,session,grant))
refuse(lambda:grant_provider(source,target,role,session,{**grant,"AssumedRoleUser":{"Arn":role+"/foreign"}}))
refuse(lambda:grant_provider(source,target,role+"x",session,grant))
for invalid in [{"Expiration":"2020-01-01T00:00:00Z"},{"SecurityToken":""}]:
    refuse(lambda:grant_provider(source,target,role,session,{**grant,"Credentials":{**grant["Credentials"],**invalid}}))
with HTTPServer(("127.0.0.1",0),Fixture) as server, requests.Session() as transport:
    transport.trust_env = False
    cfg = oss.config.load_default()
    cfg.region = "cn-hangzhou"
    cfg.credentials_provider = grant_provider(source,target,role,session,grant)
    if reviewing:
        cfg.credentials_provider = oss.credentials.StaticCredentialsProvider(access, "readonly-test", token)
    cfg.endpoint = f"http://127.0.0.1:{server.server_port}"
    cfg.use_path_style = True
    cfg.retry_max_attempts = 1
    cfg.http_client = RequestsHttpClient(session=transport)
    bucket = SDKBucket(oss.Client(cfg),"audit-lab",target)
    path = Path(sys.argv[1])
    def save():
        return store(bucket,path,path/"archive.pem","AEVP-LAB",365)
    thread = Thread(target=server.serve_forever,daemon=True)
    thread.start()
    try:
        if engineering:
            digest = sys.argv[3]
            key = "/audit-lab/engineering/"+digest+".json"
            archive = path/"offline-object"
            client = SDKBucket(oss.Client(cfg), "audit-lab", target, prefix="engineering", readonly=reviewing)
            def operation():
                return transfer(client, sys.argv[2], digest, path/("recovered" if reviewing else "sealed"),
                                path/"trust.pem", "AEVP-LAB")
            if reviewing:
                refuse(lambda:client.put_object(digest+".json",b"x",{"x-oss-forbid-overwrite":"true"}))
                objects[key] = b"{}"
                refuse(operation)
                assert not (path/"recovered").exists()
                objects[key] = archive.read_bytes()
                operation()
                assert writes == 0
            else:
                owner = source
                refuse(operation)
                owner = target
                assert operation() == operation() and writes == 1
                archive.write_bytes(objects[key])
                objects[key] = b"{}"
                refuse(operation)
                assert writes == 1
            sys.exit(0)
        owner = source
        refuse(save)
        owner = target
        version = "<Status>Suspended</Status>"
        refuse(save)
        version = ""
        assert writes == 0
        digest = save()
        assert save() == digest and writes == 1
        with tempfile.TemporaryDirectory() as tmp:
            restore(bucket,digest,path/"archive.pem",Path(tmp)/"recovery")
            assert (Path(tmp)/"recovery/audit.json").read_bytes() == (path/"audit.json").read_bytes()
        print("PASS: OSS SDK, synthetic cross-account grant, owner, WORM, one write and recovery")
    finally:
        server.shutdown()
        thread.join()
