"""Offline, synthetic-only PostgreSQL evidence and transfer checks."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "standalone"))
from evidence import combine
from transfer import portal, postgres

LOCK = (ROOT / "standalone/postgresql.yml").read_bytes()
FIXTURE = yaml.safe_load((ROOT / "standalone/fixture.yml").read_bytes())["fixture_image"]
REV = "f" * 40
TAG = "localhost/aevp-lite:ubi10-dev"
BASE = "sha256:" + "a" * 64


def blob(data):
    return json.dumps(data).encode()


def descriptor(data):
    return dict(size=len(data), digest="sha256:" + hashlib.sha256(data).hexdigest())


class Offline(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def pair(self, source="redhat"):
        return combine(self.root, source, "replay", REV, LOCK, FIXTURE)

    def test_reports(self):
        for source in ("redhat", "fixture"):
            for n, arch in enumerate(("amd64", "arm64")):
                path = self.root / f"{source}-{arch}.json"
                official = source == "redhat"
                digest = yaml.safe_load(LOCK)["platforms"][arch] if official else FIXTURE.split("@")[1]
                row = dict(format="aevp-pg16/v2", source=source, revision=REV, batch="replay",
                           architecture=arch, manifest=digest, version="postgres (PostgreSQL) 16.12",
                           image_id=str(n)*64, portal_id=str(n+2)*64, restart_restore="PASS",
                           lock_sha256=hashlib.sha256(LOCK).hexdigest(), official_runtime="PASS" if official else "NOT_RUN",
                           checks=dict(task_identity="PASS", backup_restore="PASS", shutdown="PASS"))
                path.write_bytes(blob(row))
                if not n:
                    with self.assertRaises(ValueError):
                        self.pair(source)
            result = self.pair(source)
            self.assertEqual(result["official_runtime"], row["official_runtime"])
            self.assertEqual(result["cloud_acceptance"], "NOT_TESTED")
            for change in [dict(batch="other"), dict(revision="e"*40), dict(architecture="amd64"),
                           dict(source="mixed"), dict(version="postgres (PostgreSQL) 16.11"),
                           dict(manifest=BASE), dict(lock_sha256="0"*64), dict(image_id="0"*64),
                           dict(secret="forbidden"), dict(checks={}), dict(checks={**row["checks"],"shutdown":"FAIL"}),
                           dict(official_runtime="NOT_RUN" if official else "PASS")]:
                path.write_bytes(blob({**row, **change}))
                with self.subTest(change=change), self.assertRaises(ValueError):
                    self.pair(source)
            path.write_bytes(b'{"extra":1,"extra":2}')
            with self.assertRaises(ValueError):
                self.pair(source)
            path.write_bytes(blob(row))
            if official:
                with self.assertRaises(ValueError):
                    self.pair("fixture")
            path.unlink()
            path.symlink_to(self.root / f"{source}-amd64.json")
            with self.assertRaises(ValueError):
                self.pair(source)

    def test_database(self):
        config = blob(dict(os="linux", architecture="arm64",
                           config={"Labels":{"name":"rhel9/postgresql-16","com.redhat.component":"postgresql-16-container"},
                                   "Env":["POSTGRESQL_VERSION=16"]}))
        layer = b"mock data"
        data = blob(dict(schemaVersion=2, config=descriptor(config), layers=[descriptor(layer)]))
        lock = descriptor(data)["digest"]
        (self.root / "manifest.json").write_bytes(data)
        for value in (config, layer):
            path = self.root / descriptor(value)["digest"][7:]
            path.write_bytes(value)
        postgres(self.root, "arm64", lock)
        for arch, digest in [("amd64", lock), ("arm64", BASE)]:
            with self.assertRaises(ValueError):
                postgres(self.root, arch, digest)
        path.write_bytes(b"mock edit")
        with self.assertRaises(ValueError):
            postgres(self.root, "arm64", lock)
        path.unlink()
        path.symlink_to(self.root / "manifest.json")
        with self.assertRaises(ValueError):
            postgres(self.root, "arm64", lock)

    def test_portal(self):
        config = blob(dict(os="linux", architecture="amd64", config={"User":"1001:1001","Labels":{
            "name":"aevp/standalone", "org.opencontainers.image.base.name":"registry.access.redhat.com/ubi10/ubi",
            "org.opencontainers.image.base.digest":BASE}}))
        layer = b"mock layer"
        manifest = blob(dict(schemaVersion=2, config=descriptor(config), layers=[descriptor(layer)]))
        ref = dict(descriptor(manifest), annotations={"org.opencontainers.image.ref.name":TAG})
        index = blob(dict(schemaVersion=2, manifests=[ref]))
        files = [("index.json", index), ("oci-layout", blob({"imageLayoutVersion":"1.0.0"}))]
        files += [("blobs/sha256/"+descriptor(v)["digest"][7:], v) for v in (manifest,config,layer)]
        path = self.root / "portal.oci"

        def pack(entries):
            with tarfile.open(path, "w") as archive:
                for name, value in entries:
                    info = tarfile.TarInfo(name)
                    info.size = len(value)
                    archive.addfile(info, io.BytesIO(value))

        pack(files)
        portal(path, "amd64", TAG, BASE)
        for arch, tag in [("arm64", TAG), ("amd64", TAG+"-other")]:
            with self.assertRaises(ValueError):
                portal(path, arch, tag, BASE)
        for bad in [files+[files[0]], files+[("../layer", layer)], files[:-1]+[(files[-1][0], b"mock other")]]:
            pack(bad)
            with self.assertRaises(ValueError):
                portal(path, "amd64", TAG, BASE)


if __name__ == "__main__":
    unittest.main()
