"""Tenant-local Git operations. No remotes, user-supplied paths or hooks."""
import json
import os
import subprocess


class Conflict(Exception):
    pass


class Repository:
    def __init__(self, directory):
        self.directory = directory
        directory.mkdir(mode=0o700, exist_ok=True)
        if not (directory / ".git").exists():
            self.git("init", "-b", "main")
            self.commit(2, "Initialize " + directory.parent.name + " cloud overlays")

    def git(self, *args, stdin=None):
        env = {"PATH": os.environ["PATH"], "HOME": str(self.directory), "GIT_CONFIG_NOSYSTEM": "1"}
        return subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "-c", "user.name=AEVP",
                               "-c", "user.email=offline@example.invalid", *args],
                              cwd=self.directory, env=env, input=stdin, text=True,
                              capture_output=True, check=True, timeout=10).stdout.strip()

    def commit(self, replicas, title):
        for sample in ("public-lab", "apsara-lab"):
            folder = self.directory / "overlays" / sample
            folder.mkdir(parents=True, exist_ok=True)
            doc = {"apiVersion": "kustomize.config.k8s.io/v1beta1", "kind": "Kustomization",
                   "resources": ["deployment.json"], "replicas": [{"name": "storefront", "count": replicas}]}
            deployment = {"apiVersion": "apps/v1", "kind": "Deployment", "metadata": {"name": "storefront"},
                          "spec": {"selector": {"matchLabels": {"app": "storefront"}},
                                   "template": {"metadata": {"labels": {"app": "storefront"}},
                                                "spec": {"containers": [{"name": "storefront",
                                                                         "image": "storefront"}]}}}}
            for name, content in [("kustomization.yaml", doc), ("deployment.json", deployment)]:
                (folder / name).write_text(json.dumps(content, indent=2) + "\n")
        self.git("add", "overlays")
        self.git("commit", "-m", title)
        return self.head()

    def head(self):
        return self.git("rev-parse", "main")

    def pending(self):
        return self.git("branch", "--list", "proposal") != ""

    def view(self):
        head = self.head()
        history = self.git("log", "-10", "--format=%H %s", "main").splitlines()
        result = {"head": head, "history": history, "proposal": None, "diff": ""}
        if self.pending():
            result.update(proposal=self.git("rev-parse", "proposal"),
                          diff=self.git("diff", "main..proposal", "--", "overlays"))
        return result

    def propose(self, head, replicas=None):
        if self.pending() or head != self.head() or self.git("status", "--porcelain"):
            raise Conflict()
        previous = self.git("rev-list", "--max-count=2", "main").splitlines()
        if replicas is None and len(previous) < 2:
            raise Conflict()
        if replicas is not None:
            current = json.loads(self.git("show", "main:overlays/public-lab/kustomization.yaml"))
            if replicas == current["replicas"][0]["count"]:
                raise Conflict()
        self.git("checkout", "-b", "proposal")
        try:
            if replicas is None:
                self.git("restore", "--source="+previous[1], "--staged", "--worktree", "overlays")
                self.git("commit", "-m", "Restore " + previous[1][:12])
            else:
                self.commit(replicas, f"Set storefront replicas to {replicas}")
        finally:
            self.git("checkout", "main")

    def review(self, head, proposal, approve):
        view = self.view()
        if head != view["head"] or not proposal or proposal != view["proposal"]:
            raise Conflict()
        if approve:
            self.git("merge", "--ff-only", "proposal")
        self.git("branch", "-D", "proposal")
