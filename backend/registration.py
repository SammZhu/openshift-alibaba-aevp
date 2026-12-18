"""Only locally provisioned mTLS profiles may initiate read-only requests."""
import http.client
import json
import os
from pathlib import Path
import re
import ssl
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, HTTPSHandler, ProxyHandler

from native import Direct
from repository import Conflict


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def read(client, endpoint, path):
    if path not in ("/version", "/api/v1/namespaces/kube-system"):
        raise ValueError("unapproved resource")
    with client.open(endpoint + path, timeout=4) as response:
        raw = response.read(65537)
        if len(raw) > 65536 or response.status != 200:
            raise Conflict()
        return json.loads(raw)


def inspect(client, endpoint):
    version = read(client, endpoint, "/version")["gitVersion"]
    namespace = read(client, endpoint, "/api/v1/namespaces/kube-system")
    meta = namespace["metadata"]
    if (namespace["kind"] != "Namespace" or meta["name"] != "kube-system"
            or meta.get("deletionTimestamp") or namespace["status"]["phase"] != "Active"
            or not re.fullmatch(r"[a-z0-9-]{8,64}", meta["uid"])
            or not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+[.a-zA-Z0-9+-]{0,64}", version)):
        raise Conflict()
    return dict(uid=meta["uid"], version=version, source="Kubernetes")


def root(account):
    return Path(os.environ.get("AEVP_PROFILES", Path(__file__).resolve().parents[1]/"secrets")) / account


def approved(account):
    folder = root(account)
    return sorted(set(Direct.inventory()) | {
        d.name for d in (folder.iterdir() if folder.is_dir() else [])
        if d.is_dir() and not d.is_symlink() and re.fullmatch("[a-z][a-z0-9-]{0,39}", d.name)
        and (d/"server").is_file()})


def probe(account, name):
    if not isinstance(name, str) or name not in approved(account):
        raise ValueError("unknown profile")
    if name in Direct.inventory():
        return dict(uid=Direct.inventory()[name]["uid"], source="Fixture", version="offline")
    folder = root(account) / name
    try:
        files = [folder / n for n in ("server", "ca.pem", "client.pem", "client.key")]
        if any(f.is_symlink() or not f.is_file() for f in files) or files[-1].stat().st_mode & 0o077:
            raise Conflict()
        endpoint = files[0].read_text().strip()
        url = urlsplit(endpoint)
        if (url.scheme != "https" or not url.hostname or url.username is not None or url.password is not None
                or url.path or url.query or url.fragment or not url.port):
            raise Conflict()
        ctx = ssl.create_default_context(cafile=str(files[1]))
        ctx.load_cert_chain(files[2], files[3], password=b"")
        client = build_opener(ProxyHandler({}), NoRedirect, HTTPSHandler(context=ctx))
        return inspect(client, endpoint)
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException) as exc:
        raise Conflict() from exc


def register(db, account, name):
    info = probe(account, name)
    if db.execute("SELECT 1 FROM registrations WHERE uid=%s AND name<>%s", (info["uid"], name)).fetchone():
        raise Conflict()
    changed = db.execute("""
        INSERT INTO registrations (name,uid,source,version) VALUES (%s,%s,%s,%s)
        ON CONFLICT (name) DO UPDATE SET version=excluded.version,checked_at=now()
        WHERE registrations.uid=excluded.uid AND registrations.source=excluded.source
        RETURNING uid""", (name, info["uid"], info["source"], info["version"]))
    if not changed.fetchone():
        raise Conflict()


def inventory(db, account):
    rows = db.execute("SELECT name,uid,source,version,checked_at FROM registrations ORDER BY name")
    return dict(profiles=approved(account), clusters=[
        dict(name=n, uid=u, source=s, version=v, checked=t.isoformat()) for n,u,s,v,t in rows])
