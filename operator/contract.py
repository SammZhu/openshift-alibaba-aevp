"""Validate CRDs and simulation documents. All schemas resolve locally."""
import json
import sys
from copy import deepcopy
from pathlib import Path

import yaml
from jsonschema import Draft7Validator, FormatChecker
from kubernetes_validate import validate

ROOT = Path(__file__).resolve().parents[1]
KINDS = ("Assessment", "InstallationPlan", "ValidationRun", "EvidenceReport")
PLATFORM_KINDS = {"AEVPPlatform", "PlatformIntegration", "PlatformInitialization",
                  "PlatformHealthCheck", "CredentialBinding"}
API = "aevp.sammzhu.github.io/v1alpha1"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def restrict(schema):
    # Reject unknown fields in offline fixtures before Kubernetes could prune them.
    if schema["type"] == "object" and "properties" in schema:
        schema["additionalProperties"] = False
        for child in schema["properties"].values():
            restrict(child)
    if schema["type"] == "array":
        restrict(schema["items"])


def contracts():
    validators = {}
    for path in sorted((ROOT / "config/crd").glob("*.yaml")):
        crd = yaml.safe_load(path.read_text())
        validate(crd, "1.33.0", strict=True)
        spec = crd["spec"]
        kind = spec["names"]["kind"]
        version, = spec["versions"]
        require(crd["kind"] == "CustomResourceDefinition" and spec["scope"] == "Namespaced"
                and crd["metadata"]["name"] == path.stem + "." + spec["group"]
                and spec["names"]["plural"] == path.stem
                and spec["group"] + "/" + version["name"] == API
                and version["served"] and version["storage"]
                and version["subresources"] == {"status": {}}, path.name)
        schema = version["schema"]["openAPIV3Schema"]
        require(schema["properties"]["spec"]["x-kubernetes-validations"], "missing update rule")
        restrict(schema)
        Draft7Validator.check_schema(schema)
        require(kind not in validators, "duplicate kind")
        validators[kind] = Draft7Validator(schema, format_checker=FormatChecker())
    require(set(validators) == set(KINDS) | PLATFORM_KINDS | {"ApplicationDelivery", "ApplicationRelease"}, "incomplete CRD set")
    return validators


def check(validators, documents, inputs=False):
    require(tuple(d["kind"] for d in documents) == KINDS, "unexpected resource chain")
    for doc in documents:
        meta = doc["metadata"]
        require(doc["apiVersion"] == API and meta["namespace"] == "retail-demo"
                and meta["name"] in {"public-lab", "apsara-lab"}, "unsupported fixture")
        if inputs:
            require(set(meta) == {"name", "namespace"} and "status" not in doc,
                    "status and identity are assigned by the mock server")
        validators[doc["kind"]].validate(doc)


def load_sample(validators, name):
    require(name in ("public-lab", "apsara-lab"), "unsupported sample")
    path = ROOT / "config/samples" / (name + ".yaml")
    docs = list(yaml.safe_load_all(path.read_text()))
    check(validators, docs, inputs=True)
    for doc in docs:
        require(doc["metadata"]["name"] == name, "wrong sample name")
    return docs


def negative_tests(validators, docs):
    for index, fields in [(0, {"mode": "Live"}), (0, {"tenant": ""}),
                          (1, {"workers": 0}), (1, {"workers": 31}),
                          (1, {"catalogRevision": "main"}), (1, {"extraVars": {}}),
                          (2, {"cancel": "yes"}), (2, {"approved": True}),
                          (3, {"runRef": "../foreign"})]:
        bad = deepcopy(docs[index])
        bad["spec"].update(fields)
        require(not validators[bad["kind"]].is_valid(bad), "invalid spec accepted")
    for doc in docs:
        bad = deepcopy(doc)
        del bad["spec"]
        require(not validators[bad["kind"]].is_valid(bad), "missing spec accepted")


if __name__ == "__main__":
    validators = contracts()
    if sys.argv[1] == "sample":
        documents = load_sample(validators, sys.argv[2])
        negative_tests(validators, documents)
        print(json.dumps(documents))
    elif sys.argv[1] == "trace":
        trace = json.load(sys.stdin)
        for frame in trace:
            check(validators, frame)
        final = trace[-1][-1]
        require(final["status"]["phase"] == "Available", "report missing")
        for fields in [{"liveEvidence": True}, {"verdict": "PASS"}, {"outcome": "Running"}]:
            bad = deepcopy(final)
            bad["status"].update(fields)
            require(not validators["EvidenceReport"].is_valid(bad), "invalid evidence accepted")
        print("Validated eleven CRDs, resource samples and all recorded states")
    else:
        raise ValueError("unsupported operation")
