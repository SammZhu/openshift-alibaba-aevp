"""Verify a deployment receipt and return only the selected review projection to Ansible."""
from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"backend"))
from verify_linked import verify_deployment
from handoff import INVENTORY, render, scope
from delivery import LOCK, regular, require
from readiness import encode, fingerprint
from src.evidence import unique


def material(bundle,trust,frozen,execution,attempt,name,placement,inventory):
    receipt = verify_deployment(bundle,trust,frozen,execution,attempt,return_receipt=True)
    target, = [t for t in receipt["handoff"] if t["name"]==name]
    require(name in {row["name"] for row in receipt["deployment"]})
    require(target["source"]==json.loads(LOCK.read_bytes())["source"])
    raw = regular(inventory,65536)
    require(sha256(raw).hexdigest()==target["inventory"]==INVENTORY)
    location = json.loads(regular(placement,8192),object_pairs_hook=unique)
    variables = render(target,location)
    require("aevp_profile" in variables)
    request = dict(scope=scope(receipt,target),config=fingerprint([scope(receipt,target),INVENTORY,variables]),
                   playbooks=target["playbooks"],source=target["source"],live=False,verdict="NOT_TESTED")
    return dict(request=request, variables=variables, inventory=INVENTORY,subject=fingerprint(request["scope"]))


if __name__=="__main__":
    try:
        print(encode(material(*sys.argv[1:])).decode())
    except Exception:
        sys.exit("Review projection rejected")
