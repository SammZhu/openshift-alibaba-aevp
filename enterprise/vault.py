"""Offline OSS WORM adapter and a filesystem fixture with no delete API."""
import argparse
import base64
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from xml.etree import ElementTree

FILES = ("audit.json","audit.sig","archive.pem")


def require(ok):
    if not ok:
        raise ValueError("invalid audit evidence or OSS policy")


def retention(raw, expected_id, days):
    require(len(raw) < 4096 and b"<!" not in raw and raw.isascii())
    root = ElementTree.fromstring(raw)
    expected = {"WormId","State","RetentionPeriodInDays","CreationDate"}
    require(root.tag == "WormConfiguration" and len(root) == len(expected)
            and {node.tag for node in root} == expected and all(len(node)==0 for node in root))
    require(root.findtext("State") == "Locked" and root.findtext("WormId") == expected_id)
    period = root.findtext("RetentionPeriodInDays")
    require(period.isdecimal() and 1 <= days <= int(period) <= 25550)
    datetime.fromisoformat(root.findtext("CreationDate"))
    return int(period)


def check(bundle, trusted):
    require(set(bundle) == set(FILES) and bundle["archive.pem"] == trusted.read_bytes())
    with tempfile.TemporaryDirectory() as tmp:
        sig = Path(tmp)/"audit.sig"
        sig.write_bytes(bundle["audit.sig"])
        subprocess.run(["openssl","dgst","-sha256","-verify",str(trusted),"-signature",str(sig)],
                       input=bundle["audit.json"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    snapshot = json.loads(bundle["audit.json"])
    head = "0"*64
    require(snapshot["updates"] and snapshot["namespace"] == "operator-lab")
    for index, row in enumerate(snapshot["updates"],1):
        # Flat ASCII projection keys ordered as PostgreSQL 16 jsonb::text.
        payload = json.dumps(dict(sorted(row.items(),key=lambda pair:(len(pair[0]),pair[0]))),
                             ensure_ascii=False)
        head = hashlib.sha256(f"{head}:{index}:{payload}".encode()).hexdigest()
    require(snapshot["stream"] == {"count":len(snapshot["updates"]),"head":head})
    return hashlib.sha256(bundle["audit.json"]).hexdigest()


class LocalBucket:
    """One non-versioned bucket. Atomic create only, even under concurrent replay."""
    def __init__(self, root, xml):
        self.root, self.xml = root, xml

    def get_bucket_worm(self):
        return self.xml.read_bytes()

    def put_object(self, key, body, headers):
        require(headers == {"x-oss-forbid-overwrite":"true"})
        with tempfile.NamedTemporaryFile(dir=self.root) as tmp:
            tmp.write(body)
            tmp.flush()
            os.fsync(tmp.fileno())
            os.chmod(tmp.name,0o400)
            os.link(tmp.name,self.root/key)

    def get_object(self,key):
        return (self.root/key).read_bytes()


def store(bucket, source, trusted, policy, days):
    bundle = {name:(source/name).read_bytes() for name in FILES}
    digest = check(bundle,trusted)
    body = json.dumps({k:base64.b64encode(v).decode() for k,v in bundle.items()},
                      sort_keys=True, separators=(",",":")).encode()
    key = digest+".json"
    period = retention(bucket.get_bucket_worm(),policy,days)
    try:
        bucket.put_object(key,body,{"x-oss-forbid-overwrite":"true"})
    except FileExistsError:
        pass
    require(bucket.get_object(key) == body)
    require(retention(bucket.get_bucket_worm(),policy,days) >= period)
    return digest


def restore(bucket, digest, trusted, target):
    require(re.fullmatch("[a-f0-9]{64}",digest))
    raw = json.loads(bucket.get_object(digest+".json"))
    bundle = {k:base64.b64decode(v,validate=True) for k,v in raw.items()}
    require(check(bundle,trusted) == digest)
    target.mkdir(mode=0o700)
    for k,v in bundle.items():
        (target/k).write_bytes(v)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["store","restore"])
    parser.add_argument("vault",type=Path)
    parser.add_argument("trusted",type=Path)
    parser.add_argument("directory",type=Path)
    parser.add_argument("--digest")
    parser.add_argument("--days",type=int,default=365)
    args = parser.parse_args()
    bucket = LocalBucket(args.vault,Path(__file__).with_name("locked.xml"))
    if args.action == "store":
        print(store(bucket,args.directory,args.trusted,"AEVP-LAB",args.days))
    else:
        restore(bucket,args.digest,args.trusted,args.directory)
