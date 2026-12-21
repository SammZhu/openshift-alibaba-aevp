"""Offline-only install admission and per-target workspace ownership."""
from contextlib import contextmanager
import fcntl
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import stat
import sys
import tempfile

import delivery
import field_tools
import releases
import readiness
from bootstrap import digest
from repository import Conflict

ROOT = delivery.ROOT
ARCH = json.loads((ROOT/"src/architecture.json").read_bytes())
PACKAGES = ("ansible-core","cryptography","cffi","pycparser","packaging","resolvelib","PyYAML","Jinja2","MarkupSafe")
LAUNCHER = ROOT/"backend/isolated.py"


def check(ok):
    if not ok:
        raise Conflict()


def runtime():
    packages = {}
    for name in PACKAGES:
        dist = importlib.metadata.distribution(name)
        record = dist.read_text("RECORD")
        check(record)
        packages[name] = [dist.version, digest(record)]
    arch = ARCH["aliases"].get(platform.machine().lower())
    check(arch in ARCH["supported"] and packages["ansible-core"][0] == "2.18.20")
    image = os.environ.get("AEVP_EE_IMAGE")
    if image is not None:
        import ee
        ee.inspect(image,arch)
    if os.environ.get("AEVP_APPLIANCE") == "1":
        import appliance
        check(not image)
        linked = appliance.probe()
        return dict(image=None, arch=arch, core=packages["ansible-core"][0], python=platform.python_version(),
                    appliance=linked, digest=digest([packages, arch, linked, sys.version]))
    return dict(image=image, arch=arch, core=packages["ansible-core"][0], python=platform.python_version(),
                launcher=digest(LAUNCHER.read_text()), digest=digest([packages, arch, image, sys.version, LAUNCHER.read_text()]))


def baseline():
    source = delivery.inspect()
    try:
        env = runtime()
    except Exception:
        env = None
    reasons = ["NoLiveAdapter", "NoDispatchAuthorization", "NoCloudIdentity", "NoVendorSignature"]
    if source["status"] != "Verified":
        reasons.append("NoTrustedDelivery")
    if not env:
        reasons.append("InvalidEnvironment")
    reports = readiness.reports()
    if all(reports[k]["status"]=="Verified" for k in ("images","payload")):
        # Two independently supplied media policies may describe different content.
        reports["payload"] = dict(status="Rejected")
    rejected = any(r["status"] == "Rejected" for r in reports.values())
    if rejected:
        reasons.append("InvalidReadinessReport")
    return dict(reports=reports, material=source, environment=env, live=False, reasons=reasons,
                rehearsal=bool(env and not rejected and source["status"] != "Rejected"))


def admit(mode, gate):
    check(mode == "Simulation" and gate["live"] is False and gate["rehearsal"] is True)
    check(digest(gate) == digest(baseline()))


def compatibility(gate, version, target, domain, method, executor):
    try:
        return releases.decision(releases.center(), version, target, domain, method, executor, gate["reports"])
    except (ValueError, KeyError, TypeError) as err:
        raise Conflict() from err


def current(item, gate):
    try:
        return (item.get("compatibility") == compatibility(gate, item["version"], item["targetArch"],
                item["route"]["domain"], item["method"], item["route"]["executor"]))
    except (Conflict, KeyError):
        return False


def catalog(gate):
    versions = releases.center()["matrix"]
    env = gate["environment"]
    if not env:
        return dict.fromkeys(versions, "Unavailable")
    if "appliance" not in env:
        if env.get("image") and releases.center()["sequence"] != 0:
            return dict.fromkeys(versions, "Unavailable")
        return dict.fromkeys(versions, "CatalogOnly")
    import appliance
    try:
        observed = appliance.exchange(appliance.ENGINE, {"op":"catalog"}, timeout=45)
        check(observed.keys() == versions.keys() and all(
            v in ("Ready","Missing","Invalid") for v in observed.values()))
        return observed
    except (OSError, ValueError, Conflict):
        return dict.fromkeys(versions, "Unavailable")


def select(gate, version, target, domain, available=None):
    env = gate["environment"]
    rule = releases.center()["matrix"].get(version)
    check(env and rule and rule["state"] in ("Active","Deprecated")
          and target in rule["targets"] and domain in rule["domains"])
    mode = "Cache" if "appliance" in env else "CatalogOnly"
    state = (catalog(gate) if available is None else available)[version]
    check(state == ("Ready" if mode == "Cache" else "CatalogOnly"))
    for kind in ("payload", "images"):
        report = gate["reports"][kind]
        if report["status"] == "Verified":
            check(report["platform"] == target and report["versions"].get(domain) == version)
    return field_tools.selection(version, env["arch"], mode)


def binding(domain, pins, env):
    check(domain in ("public","apsara"))
    return dict(template=41 if domain == "public" else 42, inventory=domain+"-lab",
                project=pins["source"], credential=domain+"-simulation", domain=domain,
                instanceGroup=domain+"-isolated", environment=env["digest"],
                jobSlicing=1, concurrent=False, schedules=False, prompts=False, approval=True)


def validate_route(item, gate, pins):
    admit("Simulation", gate)
    route = item["route"]
    domain = "apsara" if item["region"] == "apsara-lab" else "public"
    expected = binding(domain, pins, gate["environment"])
    provider = route["executor"]
    check(provider in ("Local","AAP") and readiness.covers(gate,domain,provider))
    wanted = dict(executor=provider, domain=domain, inventory=expected["inventory"],
                  template=expected["template"] if provider == "AAP" else None)
    if provider == "AAP":
        wanted["constraints"] = expected
    check(digest(route) == digest(wanted))
    check(current(item, gate))
    check(item["toolchain"] == select(gate, item["version"], item["targetArch"], domain))


def private(path):
    path.mkdir(mode=0o700,exist_ok=True)
    info = path.lstat()
    check(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700)


@contextmanager
def workspace(space, item, frozen, execution):
    # All path segments are server constants or digests, never supplied cluster names.
    owner = dict(account=space.account, domain=item["route"]["domain"], name=item["name"])
    base = space.folder/"deployments"
    check(not space.folder.is_symlink())
    if os.environ.get("AEVP_APPLIANCE") == "1":
        import workspace_guard
        check(workspace_guard.report(space.account)["state"] == "Ready")
    private(base)
    folder = base/digest(owner)
    try:
        folder.mkdir(mode=0o700)
        fresh = True
    except FileExistsError:
        fresh = False
    private(folder)
    fd = os.open(folder, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        marker = folder/"owner.json"
        content = json.dumps(owner, sort_keys=True).encode()
        if fresh:
            with os.fdopen(os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),"wb") as out:
                out.write(content)
        info = marker.lstat()
        check(stat.S_ISREG(info.st_mode) and info.st_size == len(content)
              and info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o600
              and marker.read_bytes() == content)
        with tempfile.TemporaryDirectory(prefix=digest([execution,frozen])[:16]+"-", dir=folder) as work:
            yield Path(work)
    finally:
        os.close(fd)


def isolated_command(home, env):
    """Populate a new import root from only approved distributions, verifying RECORD bytes."""
    import base64
    check(runtime() == env)
    root = Path(home)/"packages"
    root.mkdir(mode=0o700)
    for name in PACKAGES:
        for entry in importlib.metadata.distribution(name).files:
            if (".." in entry.parts or entry.is_absolute() or "__pycache__" in entry.parts or
                    (entry.parts[0].endswith(".dist-info") and entry.name != "METADATA") or entry.parts[0] == "ansible_test"):
                continue
            check(entry.hash and entry.hash.mode == "sha256")
            data = entry.locate().read_bytes()
            check(base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("=") == entry.hash.value)
            dst = root/entry
            dst.parent.mkdir(parents=True,exist_ok=True)
            with dst.open("xb") as stream:
                stream.write(data)
    launcher = LAUNCHER.read_text()
    check(digest(launcher) == env["launcher"])
    isolated = Path(home)/"isolated.py"
    isolated.write_text(launcher)
    return [sys.executable, "-I", "-S", "-B", str(isolated)]
