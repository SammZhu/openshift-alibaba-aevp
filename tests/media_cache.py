"""Two real Ansible clients contend for one synthetic signed release on loopback."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import ssl
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0, str(Path("backend").resolve()))
import releases as r

version = "4.20.50"
arch = "amd64"
parts = {"client": b"synthetic client", "install": b"synthetic installer"}
calls = Counter()


def name(kind, release=version):
    return f"openshift-{kind}-linux-{release}.tar.gz"


def digest(kind):
    return sha256(parts[kind]).hexdigest()


class Mirror(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        calls[self.path] += 1
        kind, = [k for k in parts if self.path == "/" + name(k)]
        time.sleep(.25)
        raw = parts[kind]
        self.send_response(200)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def play(ok=True, **kwargs):
    settings = dict(defaults, **kwargs)
    result = subprocess.run([str(Path(sys.executable).with_name("ansible-playbook")), "-i", "localhost,",
                             "ocp-media.yml", "-e", json.dumps(settings, default=str)],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=100)
    assert (result.returncode == 0) == ok, result.stdout[-2000:]
    return result.stdout


with TemporaryDirectory() as folder:
    root = Path(folder).resolve()
    tools = deepcopy(r.BUILTIN)
    for row in tools.values():
        for kind, key in [("client", "oc"), ("install", "openshift-install")]:
            row[arch][key][0] = digest(kind)
    now = int(time.time())
    body = dict(format="aevp-releases/v1", sequence=1, issued=now, expires=now+3600, tools=tools,
                policy=r.POLICY, discoveries=[], mirrors=[])
    key = Ed25519PrivateKey.generate()
    pk = root/"trust.pem"
    pk.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    packet = root/"catalog.json"
    packet.write_bytes(r.encode(dict(body=body, signature=key.sign(r.encode(body)).hex())))
    store = root/"store"
    defaults = dict(ocp=version, tool_arch=arch, media_root=store, release_packet=packet, release_trust=pk)
    cache = store/"media-cache"
    blobs, refs = cache/"sha256", cache/"refs"
    view = store/"ocp"/version/arch
    subprocess.run([sys.executable, "enterprise/cert.py", root], check=True)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(root/"tls.pem", root/"tls.key")
    with ThreadingHTTPServer(("127.0.0.1", 0), Mirror) as server:
        server.socket = ctx.wrap_socket(server.socket, server_side=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        defaults.update(mirror=f"https://127.0.0.1:{server.server_port}", media_ca=root/"tls.pem")
        assert "network disabled" in play(False)
        assert not calls
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda ref: play(fetch_tools=True, media_ref=ref), ["job-a", "job-b"]))
        assert calls == {"/"+name(k): 1 for k in parts}, calls
        server.shutdown()
    for kind in parts:
        assert (view/name(kind)).samefile(blobs/digest(kind))
    assert "changed=0" in play(media_ref="job-b", fetch_tools=True)
    # Remove only a disposable export, then repair it from content storage with no network.
    (view/name("client")).unlink()
    assert "CacheHit" in play(media_ref="job-a")
    assert "CacheHit" in play(ocp="4.20.49", media_ref="job-c", media_limit_bytes=1)
    assert len(list(blobs.iterdir())) == 2
    assert "another set" in play(False, ocp="4.20.49", media_ref="job-a")
    assert json.loads((refs/"job-a").read_bytes())["version"] == version
    report = play(media_action="inventory")
    assert all(x in report for x in ['"unreferencedBytes": 0', '"usedBytes": 35', 'job-a', 'job-b', 'job-c'])
    # Test a separate cache with an existing customer-provided copy.
    another = root/"another"
    seed = root/"seed"/version/arch
    seed.mkdir(parents=True)
    defaults.update(media_root=another, media_seed=root/"seed")
    for kind, data in parts.items():
        (seed/name(kind)).write_bytes(data)
    assert "quota" in play(False, media_limit_bytes=len(parts["client"]))
    assert not list((another/"media-cache"/"refs").iterdir())
    assert not list((another/"media-cache").glob("partial-*"))
    (seed/name("install")).write_bytes(b"incomplete")
    assert "mismatch" in play(False)
    assert not list((another/"media-cache"/"refs").iterdir())
    assert not list((another/"media-cache").glob("partial-*"))
    (seed/name("install")).write_bytes(parts["install"])
    assert "Imported" in play()
    assert (seed/name("client")).stat().st_nlink == 1
    poison = another/"media-cache"/"sha256"/digest("client")
    poison.chmod(0o600)
    poison.write_bytes(b"bad")
    assert "mismatch" in play(False, media_action="inventory")
    assert "mismatch" in play(False)
    assert (seed/name("client")).read_bytes() == parts["client"]
    (seed/name("install")).unlink()
    (seed/name("install")).symlink_to(seed/name("client"))
    assert "Unsafe seed" in play(False, media_root=root/"unsafe")
    assert "reserve" in play(False, media_root=root/"reserved", media_reserve_bytes=2**60)
    assert "changed=0" in play(media_action="inventory", media_root=store)
    missing = root/"missing"
    play(False, media_root=missing, media_action="inventory")
    assert not missing.exists()
    # A cached object may go missing even if another file still links the same bytes.
    (blobs/digest("install")).unlink()
    assert "Dangling reference" in play(False, media_action="inventory", media_root=store)
    assert "Imported" in play(media_root=store, media_ref="job-b")
print("PASS: concurrent misses fetched once, reuse, immutable pins, space limits, corruption and isolation")
