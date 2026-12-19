"""Evaluate synthetic protected-tag, approval and registry observations. Never publish."""
import hashlib
import json
from pathlib import Path
import re
import sys

import yaml

from plan import plan, require


def sha(data):
    return "sha256:"+hashlib.sha256(data).hexdigest()


def candidate(output, policy, revision):
    require(re.fullmatch("[a-f0-9]{40}",revision))
    folder = output/"release"
    encoded = (folder/"signing-plan.json").read_bytes()
    subjects = {role:sha((folder/(role+".manifest.json")).read_bytes()) for role in ("manager","bundle")}
    require(json.loads(encoded) == plan(policy,subjects))
    return dict(repository=policy["repository"],ref="refs/tags/"+policy["tag"],revision=revision,
                plan=sha(encoded),subjects=subjects,spdx={role:sha((output/"supply-chain"/(role+".spdx.json")).read_bytes())
                                                      for role in subjects})


def evaluate(candidate, event, review, registry):
    require(event["repository"] == candidate["repository"] and event["ref"] == candidate["ref"]
            and event["revision"] == candidate["revision"] and event["protected"] is True
            and event["type"] == "push" and event["environment"] == "operator-release")
    require(review["reviewer"] == "fixture-reviewer" and event["actor"] == "fixture-builder"
            and event["actor"] != review["reviewer"] and review["decision"] == "Approved"
            and review["candidate"] == candidate and review["environment"] == event["environment"])
    require(set(registry) == set(candidate["subjects"]))
    for role, (manifest, spdx) in registry.items():
        require(sha(manifest) == candidate["subjects"][role] and sha(spdx) == candidate["spdx"][role])
    return dict(candidate=candidate, simulatedChecks=["protectedTag","independentApproval","registryBytes"],
                published=False,releaseAuthorized=False,environment="OFFLINE_FIXTURE")


def fixtures(output, policy, revision):
    item = candidate(output, policy, revision)
    event = dict(repository=policy["repository"],ref=item["ref"],revision=revision,protected=True,
                 actor="fixture-builder",type="push",environment="operator-release")
    review = dict(reviewer="fixture-reviewer",environment=event["environment"],candidate=item,decision="Approved")
    registry = {role:((output/"release"/(role+".manifest.json")).read_bytes(),
                      (output/"supply-chain"/(role+".spdx.json")).read_bytes()) for role in item["subjects"]}
    return item,event,review,registry


if __name__ == "__main__":
    output, policy, revision = sys.argv[1:]
    data = fixtures(Path(output),yaml.safe_load(Path(policy).read_text()),revision)
    print(json.dumps(evaluate(*data),sort_keys=True))
