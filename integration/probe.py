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


def run(action, policy, output, key, token, ca, media, trust, build_trust='', builder='', media_index=''):
    if action=="verify":
        result=verify(policy,output,trust)
        if media_index:
            import readiness
            require(policy=="payload")
            os.environ.update(AEVP_MEDIA_INDEX=media_index,AEVP_READINESS_TRUST=trust)
            stamp,graph=readiness.inventory(result)
            result.update(inventory=stamp,objects={d:len(g) for d,g in graph.items()})
        print(json.dumps({policy:result}))
        return
    config = json.loads(regular(policy,65536),object_pairs_hook=images.transfer.unique)
    platform, domains = config["platform"],config["domains"]
    require(domains and domains.keys() <= set(DOMAINS))
    pins = json.loads(LOCK.read_bytes())
    signer = load_pem_private_key(private(key),password=None)
    require(isinstance(signer,Ed25519PrivateKey))
    inventory = {} if media_index else None
    require(not media_index or action=="payload")
    if action=="payload":
        import payload
        require(set(config)=={"platform","domains"} and not Path(policy).is_relative_to(media))
        require(not build_trust or not Path(build_trust).is_relative_to(media))
        domains = payload.verify(Path(media),platform,domains,pins,build_trust,signer.public_key(),builder,inventory)
    elif action=="images":
        require(set(config)=={"platform","domains"} and not Path(policy).is_relative_to(media))
        images.verify(Path(media),platform,domains,pins)
    else:
        require(action=="aap" and set(config)=={"platform","domains","origin"})
        controller_probe.discover(config["origin"],platform,private(token).decode().strip(),ca,domains,pins)
        domains = {k:dict(v,controller=fingerprint(config["origin"])) for k,v in domains.items()}
    packet = record(action,domains,platform,signer,inventory)
    if media_index:
        from readiness import encode
        body = dict(format="aevp-media/v1", report=fingerprint(json.loads(packet)), files=inventory)
        raw = encode(dict(body=body,signature=signer.sign(encode(body)).hex()))
        require(len(raw)<=16*1024**2 and not Path(media_index).is_relative_to(media))
        write(media_index,raw)
    write(output,packet)


def write(output,packet):
    require(Path(output).is_absolute() and Path(output).parent.resolve(strict=True)==Path(output).parent)
    with os.fdopen(os.open(output,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as f:
        f.write(packet)


if __name__=="__main__":
    try:
        run(*sys.argv[1:])
    except Exception:
        sys.exit("Readiness check failed. Check policy, inputs, permissions and output location.")
