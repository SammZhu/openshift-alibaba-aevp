"""Ansible module helper. No arbitrary URLs from the portal, no private fields on stdout."""
import json
import os
from pathlib import Path
import stat
import sys
from cryptography.hazmat.primitives.serialization import load_pem_private_key
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"backend"))
from delivery import LOCK, regular, require
from readiness import DOMAINS, record, verify, fingerprint
import controller_probe
import images


def private(path):
    data = regular(path,8192)
    info = Path(path).stat()
    require(info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode)==0o600)
    return data


def run(action, policy, output, key, token, ca, media, trust, build_trust='', builder=''):
    if action=="verify":
        print(json.dumps({k:verify(k,output,trust) for k in [policy]}))
        return
    config = json.loads(regular(policy,65536),object_pairs_hook=images.transfer.unique)
    platform, domains = config["platform"],config["domains"]
    require(domains and domains.keys() <= set(DOMAINS))
    pins = json.loads(LOCK.read_bytes())
    signer = load_pem_private_key(private(key),password=None)
    require(isinstance(signer,Ed25519PrivateKey))
    if action=="payload":
        import payload
        require(set(config)=={"platform","domains"} and not Path(policy).is_relative_to(media))
        require(not build_trust or not Path(build_trust).is_relative_to(media))
        domains = payload.verify(Path(media),platform,domains,pins,build_trust,signer.public_key(),builder)
    elif action=="images":
        require(set(config)=={"platform","domains"} and not Path(policy).is_relative_to(media))
        images.verify(Path(media),platform,domains,pins)
    else:
        require(action=="aap" and set(config)=={"platform","domains","origin"})
        controller_probe.discover(config["origin"],platform,private(token).decode().strip(),ca,domains,pins)
        domains = {k:dict(v,controller=fingerprint(config["origin"])) for k,v in domains.items()}
    packet = record(action,domains,platform,signer)
    require(Path(output).is_absolute() and Path(output).parent.resolve(strict=True)==Path(output).parent)
    with os.fdopen(os.open(output,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as f:
        f.write(packet)


if __name__=="__main__":
    try:
        run(*sys.argv[1:])
    except Exception:
        sys.exit("Readiness check failed. Check policy, inputs, permissions and output location.")
