"""Offline direct inventory, explicit delivery and a fixed, local Ansible task."""
import json
import os
from pathlib import Path
import sys

from repository import Conflict

ROOT = Path(__file__).resolve().parents[1]
RUNNER = Path(sys.executable).parent / "ansible-playbook"
PLAY = ROOT / "backend/local-check.yml"


class Direct:
    name = "Direct"
    capabilities = ["inventory", "identity", "readiness"]

    @staticmethod
    def inventory():
        targets = json.loads((ROOT / "fixtures/direct.json").read_text())
        if set(targets) != {"public-lab", "apsara-lab"}:
            raise Conflict()
        for index, sample in enumerate(("public-lab", "apsara-lab")):
            if targets[sample] != dict(uid="direct-"+sample, clusterID="sample-"+sample, cloud=index, ready=True):
                raise Conflict()
        return targets

    @classmethod
    def available(cls):
        return bool(cls.inventory())


def installation_targets():
    # Extra lab identities are only for installation, never for GitOps or live registration.
    targets = Direct.inventory()
    for cloud, name in enumerate(("public-east", "apsara-east")):
        targets[name] = dict(uid="direct-"+name, cloud=cloud, ready=True, clusterID="sample-"+name)
    return targets


class Manual:
    name = "Manual"
    capabilities = ["overlay", "manual-release"]

    @staticmethod
    def available():
        return (ROOT / "gitops/storefront.json").is_file()

    @staticmethod
    def render(repository, sample, revision):
        if sample not in ("public-lab", "apsara-lab") or revision != repository.head():
            raise Conflict()
        base = revision+":overlays/"+sample+"/"
        overlay = json.loads(repository.git("show", base+"kustomization.yaml"))
        manifest = json.loads(repository.git("show", base+"deployment.json"))
        patch, = overlay["replicas"]
        count = patch["count"]
        if (overlay["resources"] != ["deployment.json"] or patch["name"] != "storefront"
                or type(count) is not int or not 1 <= count <= 10
                or manifest["kind"] != "Deployment" or manifest["metadata"]["name"] != "storefront"):
            raise Conflict()
        manifest["spec"]["replicas"] = count
        return manifest


class Local:
    name = "Local"
    capabilities = ["local-check", "local-receipt"]

    @staticmethod
    def available():
        return RUNNER.is_file() and os.access(RUNNER, os.X_OK) and PLAY.is_file()


NATIVE = {"fleet": Direct, "delivery": Manual, "automation": Local}


def defaults():
    return {c: dict(provider=adapter.name, strategy="Native") for c, adapter in NATIVE.items()}


def discover(component):
    adapter = NATIVE[component]
    try:
        healthy = adapter.available()
    except (OSError, ValueError, Conflict):
        healthy = False
    return dict(provider=adapter.name, version="local", path="local", healthy=healthy,
                capabilities=adapter.capabilities if healthy else [])
