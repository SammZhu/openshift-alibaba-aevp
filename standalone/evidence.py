"""Check two local PG16 reports. Never infer official results from catalog or public tests."""
import hashlib
import json
from pathlib import Path
import re
import sys

import yaml


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate field")
    return result


def combine(folder, source, batch, revision, lock_bytes, fixture):
    require(source in ("fixture", "redhat"), "unknown source")
    require(re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,63}", batch) and batch != "unpaired", "invalid batch")
    require(re.fullmatch("[0-9a-f]{40}", revision), "invalid checkout")
    lock = yaml.safe_load(lock_bytes)
    require(lock["repository"] == "registry.redhat.io/rhel9/postgresql-16", "unexpected repository")
    require(set(lock["platforms"]) == {"amd64", "arm64"} and
            len(set(lock["platforms"].values())) == 2, "invalid platform lock")
    official = "PASS" if source == "redhat" else "NOT_RUN"
    fixed = dict(format="aevp-pg16/v2", source=source, batch=batch, revision=revision,
                 lock_sha256=hashlib.sha256(lock_bytes).hexdigest(), official_runtime=official,
                 restart_restore="PASS", checks=dict(task_identity="PASS", backup_restore="PASS", shutdown="PASS"))
    seen, reports, versions = set(), {}, set()
    for arch in ("amd64", "arm64"):
        path = folder / f"{source}-{arch}.json"
        require(not path.is_symlink() and path.is_file() and path.stat().st_size <= 4096, "missing or invalid report")
        raw = path.read_bytes()
        row = json.loads(raw, object_pairs_hook=unique)
        digest = lock["platforms"][arch] if source == "redhat" else fixture.split("@")[1]
        expected = dict(fixed, architecture=arch, manifest=digest)
        require(type(row) is dict and set(row) == expected.keys() | {"version", "image_id", "portal_id"},
                "unexpected report schema")
        for key, val in expected.items():
            require(row[key] == val, f"{arch} mismatched {key}")
        for key in ("image_id", "portal_id"):
            ident = row[key]
            require(re.fullmatch("[0-9a-f]{64}", ident) and ident not in seen, "invalid or repeated image")
            seen.add(ident)
        version = re.fullmatch(r"postgres \(PostgreSQL\) (16\.[0-9]+)(?: \([A-Za-z0-9.+~: _/-]+\))?", row["version"])
        require(version, "invalid version")
        versions.add(version[1])
        reports[arch] = dict(manifest=digest, report_sha256=hashlib.sha256(raw).hexdigest())
    require(len(versions) == 1, "different PostgreSQL patch versions")
    return dict(fixed, format="aevp-pg16-pair/v1", platforms=reports, version=versions.pop(),
                cloud_acceptance="NOT_TESTED", certification="NOT_SUBMITTED")


if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    try:
        print(json.dumps(combine(root.parent / "artifacts/postgresql", *sys.argv[1:],
                                 (root / "postgresql.yml").read_bytes(),
                                 yaml.safe_load((root / "fixture.yml").read_bytes())["fixture_image"])))
    except (ValueError, KeyError, TypeError, OSError, IndexError, RecursionError) as exc:
        sys.exit(str(exc) if type(exc) is ValueError else "Invalid or missing PostgreSQL evidence")
