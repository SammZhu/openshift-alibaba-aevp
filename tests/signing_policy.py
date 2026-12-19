"""Exercise both production profiles without contacting a registry, signer or issuer."""
import json
from pathlib import Path
import subprocess
import sys

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"packaging"))
from plan import plan

policy = yaml.safe_load(Path(sys.argv[1]).read_text())
result = json.loads(Path(sys.argv[2]).read_text())
subjects = result["subjects"]
assert plan(policy, subjects) == result and result["releaseAuthorized"] is False
help_text = {}
for mode, profile in result["alternatives"].items():
    assert len(profile["commands"]) == 8
    for cmd in profile["commands"]:
        _, action, *options, ref = cmd
        if action not in help_text:
            help_text[action] = subprocess.check_output([sys.argv[3],action,"--help"],text=True)
        assert all(flag in help_text[action] for flag in options if flag.startswith("--"))
        assert ref.startswith("registry.example.invalid/aevp/") and ref.split("@")[1] in subjects.values()
        assert not any("threshold" in s or "insecure" in s for s in options)
        if mode == "kms":
            assert options[:2] == ["--key", policy["kms"]]
        elif action.startswith("verify"):
            assert options[:4] == ["--certificate-identity",
                "https://github.com/SammZhu/openshift-alibaba-aevp/.github/workflows/release.yml@refs/tags/v0.0.0",
                "--certificate-oidc-issuer", "https://token.actions.githubusercontent.com"]
        else:
            assert "--key" not in options
for override, replacements in [
    ({"tag":"main"},{}), ({"workflow":"pull_request.yml"},{}), ({"issuer":"https://other.invalid"},{}),
    ({"repository":"other/repo"},{}), ({"kms":"file:///tmp/test"},{}), ({"kms":"hashivault://id?token=a"},{}),
    ({"registry":"quay.io/real"},{}), ({},{"bundle":"latest"}), ({},{"manager":subjects["bundle"]})]:
    try:
        plan({**policy, **override}, {**subjects, **replacements})
    except ValueError:
        continue
    raise AssertionError("accepted invalid policy")
print("PASS: KMS and workflow identity, Cosign flags, nine negative policy cases")
